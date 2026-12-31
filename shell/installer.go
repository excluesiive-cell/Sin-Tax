package main

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

//go:embed installer.html
var installerPage []byte

// installer actions, chosen in the GUI window.
type installAction int

const (
	actCancel          installAction = iota // close, do nothing
	actRunOnce                              // run from the current location this time
	actInstalledLaunch                      // installed, and open it now
	actInstalledQuiet                       // installed, don't open (window closed after a successful install)
)

var pGetSystemMetrics = user32.NewProc("GetSystemMetrics")

func systemMetric(i int) int {
	r, _, _ := pGetSystemMetrics.Call(uintptr(i))
	return int(r)
}

// openInstallerWebView (10.67, stage 4 of WEBVIEW2-PLAN.md) shows the installer in Sin Tax's own kind of window
// (WebView2), so a PC without Chrome or Edge can install too. Fixed size, dark title bar. It uses the app's own
// WebView2 folder: one process can only use one, and "just run it once" opens the main window in this same process
// right after (10.68; a separate folder crashed that). Its page is on another local address, so its storage stays apart.
// 0 = WebView2 isn't there.
func openInstallerWebView(u string) uintptr {
	h := wvOpenAt(wvDataDir(), u, "Install "+appName, 560, 800, true, nil)
	if h == 0 {
		return 0
	}
	const gwlStyle = ^uintptr(15) // -16
	st, _, _ := pGetWindowLongPtrW.Call(h, gwlStyle)
	pSetWindowLongPtrW.Call(h, gwlStyle, st&^(0x40000|0x10000))       // no resizing, no maximise (WS_THICKFRAME, WS_MAXIMIZEBOX)
	pSetWindowPos.Call(h, 0, 0, 0, 0, 0, 0x0001|0x0002|0x0004|0x0020) // NOSIZE|NOMOVE|NOZORDER|FRAMECHANGED
	wvBar.Lock()
	wvBar.dark, wvBar.bg, wvBar.text = true, 0x110d0e, 0xf6f1f2 // the installer's own colours
	wvBar.Unlock()
	wvStyleBar(h)
	pSetForegroundWindow.Call(h)
	return h
}

// runInstallerGUI shows the graphical installer and carries out the chosen
// action. The second return is false when no window can be shown (no WebView2,
// Edge or Chrome), so the caller can fall back to the plain prompt.
func runInstallerGUI(self string, isUpdate bool) (installAction, bool) {
	if wvVersion() == "" {
		return actCancel, false
	}
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return actCancel, false
	}
	port := ln.Addr().(*net.TCPAddr).Port
	base := fmt.Sprintf("http://127.0.0.1:%d/", port)

	done := make(chan installAction, 1)
	finish := func(a installAction) {
		select {
		case done <- a:
		default:
		}
	}
	var installedOK bool

	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		w.Write(installerPage)
	})
	mux.HandleFunc("/opts", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, map[string]any{
			"version":  appVersion,
			"display":  appVersion,
			"dir":      installDir(),
			"default":  defaultInstallDir(),
			"isUpdate": isUpdate,
		})
	})
	// Windows' folder picker; the answer is the folder Sin Tax would go in (its own "Sin Tax" folder inside)
	mux.HandleFunc("/pickdir", func(w http.ResponseWriter, r *http.Request) {
		start := r.URL.Query().Get("from")
		if start == "" {
			start = installDir()
		}
		for start != "" && !fileExists(start) && filepath.Dir(start) != start { // the picker opens at the nearest folder that exists
			start = filepath.Dir(start)
		}
		p := pickInstallFolder("Choose where to install Sin Tax. A \"Sin Tax\" folder is made inside the one you pick.", start)
		if p == "" {
			writeJSON(w, map[string]any{"cancelled": true})
			return
		}
		d := installFolderFor(p)
		if err := checkInstallFolder(d); err != nil {
			writeJSON(w, map[string]any{"error": err.Error()})
			return
		}
		writeJSON(w, map[string]any{"dir": d})
	})
	mux.HandleFunc("/install", func(w http.ResponseWriter, r *http.Request) {
		desktop := r.URL.Query().Get("desktop") != "0"
		startMenu := r.URL.Query().Get("startmenu") != "0"
		dir := r.URL.Query().Get("dir")
		if dir != "" {
			dir = installFolderFor(dir)
		}
		if err := installWithOpts(self, dir, desktop, startMenu); err != nil {
			writeJSON(w, map[string]any{"ok": false, "error": installerError(err)})
			return
		}
		installedOK = true
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/launch", func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte("ok"))
		finish(actInstalledLaunch)
	})
	mux.HandleFunc("/runonce", func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte("ok"))
		finish(actRunOnce)
	})
	mux.HandleFunc("/cancel", func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte("ok"))
		if installedOK {
			finish(actInstalledQuiet)
		} else {
			finish(actCancel)
		}
	})

	srv := &http.Server{Handler: mux}
	go srv.Serve(ln)

	wvh := openInstallerWebView(base)
	if wvh == 0 {
		srv.Close()
		return actCancel, false
	}
	gone := func() bool { r, _, _ := pIsWindow.Call(wvh); return r == 0 }
	// If the person closes the window with the frame's X before choosing in-page,
	// treat it as cancel (or quiet-installed if the copy already landed).
	go func() {
		for !gone() {
			time.Sleep(250 * time.Millisecond)
		}
		if installedOK {
			finish(actInstalledQuiet)
		} else {
			finish(actCancel)
		}
	}()

	act := <-done
	time.Sleep(250 * time.Millisecond)     // let the page's fetch return and window.close() fire
	pPostMessageW.Call(wvh, wmClose, 0, 0) // the page's window.close() does nothing in WebView2: close it here
	for i := 0; i < 20 && !gone(); i++ {
		time.Sleep(100 * time.Millisecond)
	}
	srv.Close()
	return act, true
}

// pickInstallFolder shows Windows' folder picker (folders only, with "Make New Folder"). "" = cancelled.
func pickInstallFolder(title, start string) string {
	browseMu.Lock()
	defer browseMu.Unlock()
	browseStart = start
	var picked string
	onComThread(func() {
		owner, _, _ := pGetForegroundWindow.Call() // the installer window, so the picker opens on top of it
		name := make([]uint16, 260)
		bi := browseInfo{hwndOwner: owner, pszDisplayName: &name[0], lpszTitle: u16(title),
			ulFlags: 0x1 | 0x10 | 0x40 /*RETURNONLYFSDIRS | EDITBOX | NEWDIALOGSTYLE*/, lpfn: browseCB}
		pidl, _, _ := pSHBrowseForFolderW.Call(uintptr(unsafe.Pointer(&bi)))
		if pidl == 0 {
			return
		}
		defer pCoTaskMemFree.Call(pidl)
		buf := make([]uint16, 1024)
		if r, _, _ := pSHGetPathFromIDListW.Call(pidl, uintptr(unsafe.Pointer(&buf[0]))); r != 0 {
			picked = syscall.UTF16ToString(buf)
		}
	})
	return picked
}

func writeJSON(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	json.NewEncoder(w).Encode(v)
}

// installerError turns a raw error into a short line for the installer window.
func installerError(err error) string {
	m := err.Error()
	if strings.Contains(strings.ToLower(m), "being used") || strings.Contains(strings.ToLower(m), "access is denied") {
		return "Sin Tax looks like it's still open. Close it and try again."
	}
	return "The install didn't finish: " + m
}

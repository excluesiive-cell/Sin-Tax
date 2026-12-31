// Sin Tax — Windows launcher for the crafting planner.
//
// It serves the embedded page on 127.0.0.1 and opens it in an app-style
// Microsoft Edge (or Chrome) window, then watches that window:
//   - closing it (X) ends Sin Tax right away, including the Edge process;
//   - minimizing it hides the window and puts an icon in the system tray.
//
// First launch offers to install it with Start Menu and Desktop shortcuts.
package main

import (
	"bytes"
	"crypto/sha256"
	_ "embed"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"runtime/debug"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"
)

//go:embed icon32.png
var trayPNG []byte

//go:embed icon16.png
var icon16 []byte

//go:embed icon48.png
var icon48 []byte

//go:embed icon256.png
var icon256 []byte

// appIcon builds a Windows .ico (PNG entries) from the embedded logo images.
func appIcon() []byte {
	imgs := []struct {
		size int
		b    []byte
	}{{16, icon16}, {32, trayPNG}, {48, icon48}, {256, icon256}}
	var buf bytes.Buffer
	binary.Write(&buf, binary.LittleEndian, [3]uint16{0, 1, uint16(len(imgs))})
	off := 6 + 16*len(imgs)
	for _, im := range imgs {
		w := byte(im.size)
		if im.size >= 256 {
			w = 0
		}
		buf.Write([]byte{w, w, 0, 0})
		binary.Write(&buf, binary.LittleEndian, [2]uint16{1, 32})
		binary.Write(&buf, binary.LittleEndian, [2]uint32{uint32(len(im.b)), uint32(off)})
		off += len(im.b)
	}
	for _, im := range imgs {
		buf.Write(im.b)
	}
	return buf.Bytes()
}

// iconPath is named after the icon's contents, so a new logo gets a new file path and
// Windows can't keep showing a cached old icon on the shortcuts.
func iconPath() string {
	h := sha256.Sum256(appIcon())
	return filepath.Join(installDir(), "sin-tax-"+hex.EncodeToString(h[:4])+".ico")
}

func ensureIcon() string {
	p := iconPath()
	if _, err := os.Stat(p); err != nil {
		old, _ := filepath.Glob(filepath.Join(installDir(), "sin-tax-*.ico"))
		for _, o := range old {
			os.Remove(o)
		}
		os.WriteFile(p, appIcon(), 0o644)
	}
	return p
}

func sameFile(a, b string) bool {
	ha, ea := fileHash(a)
	hb, eb := fileHash(b)
	return ea == nil && eb == nil && ha == hb
}

func fileHash(p string) (string, error) {
	f, err := os.Open(p)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

const (
	appName    = "Sin Tax"
	appVersion = "2.2"
)

var (
	addr = "127.0.0.1:47841" // fixed, so the sign-in and settings kept by the page persist between runs (testhooks.go can move it for a test copy)
	url  = "http://" + addr + "/"
)

func init() { runtime.LockOSThread() } // the tray's message loop must stay on one thread

// ---------- Win32 ----------

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	shell32  = syscall.NewLazyDLL("shell32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")

	pMessageBoxW              = user32.NewProc("MessageBoxW")
	pMessageBoxIndirectW      = user32.NewProc("MessageBoxIndirectW")
	pRegisterClassExW         = user32.NewProc("RegisterClassExW")
	pCreateWindowExW          = user32.NewProc("CreateWindowExW")
	pDefWindowProcW           = user32.NewProc("DefWindowProcW")
	pGetMessageW              = user32.NewProc("GetMessageW")
	pTranslateMessage         = user32.NewProc("TranslateMessage")
	pDispatchMessageW         = user32.NewProc("DispatchMessageW")
	pPostQuitMessage          = user32.NewProc("PostQuitMessage")
	pSetTimer                 = user32.NewProc("SetTimer")
	pIsIconic                 = user32.NewProc("IsIconic")
	pIsWindowVisible          = user32.NewProc("IsWindowVisible")
	pIsWindow                 = user32.NewProc("IsWindow")
	pShowWindow               = user32.NewProc("ShowWindow")
	pSetForegroundWindow      = user32.NewProc("SetForegroundWindow")
	pCreatePopupMenu          = user32.NewProc("CreatePopupMenu")
	pAppendMenuW              = user32.NewProc("AppendMenuW")
	pTrackPopupMenu           = user32.NewProc("TrackPopupMenu")
	pDestroyMenu              = user32.NewProc("DestroyMenu")
	pGetCursorPos             = user32.NewProc("GetCursorPos")
	pPostMessageW             = user32.NewProc("PostMessageW")
	pSendMessageW             = user32.NewProc("SendMessageW") // (lived in rsoverlay.go until the native RS window was retired in 10.76)
	pCreateIconFromResourceEx = user32.NewProc("CreateIconFromResourceEx")
	pLoadIconW                = user32.NewProc("LoadIconW")
	pRegisterWindowMessageW   = user32.NewProc("RegisterWindowMessageW")
	pShellNotifyIconW         = shell32.NewProc("Shell_NotifyIconW")
	pGetModuleHandleW         = kernel32.NewProc("GetModuleHandleW")
)

const (
	mbOK          = 0x0
	mbYesNoCancel = 0x3
	mbIconInfo    = 0x40
	mbUserIcon    = 0x80
	mbIconQ       = 0x20
	mbIconErr     = 0x10
	idYes         = 6
	idNo          = 7
	noWindow      = 0x08000000

	wmDestroy    = 0x0002
	wmClose      = 0x0010
	wmTimer      = 0x0113
	wmLButtonUp  = 0x0202
	wmLButtonDbl = 0x0203
	wmRButtonUp  = 0x0205
	wmApp        = 0x8000
	wmTray       = wmApp + 1
	swHide       = 0
	swRestore    = 9
	swMaximize   = 3
	nimAdd       = 0
	nimModify    = 1
	nimDelete    = 2
	nifMessage   = 0x1
	nifIcon      = 0x2
	nifTip       = 0x4
	nifInfo      = 0x10
	niifUser     = 0x4
	mfString     = 0x0
	mfSeparator  = 0x800
	tpmReturnCmd = 0x100
	tpmRightBtn  = 0x2
	cmdOpen      = 1
	cmdExit      = 2
	cmdOverlay   = 3
	timerID      = 1
	pollMillis   = 250
)

type wndClassEx struct {
	cbSize        uint32
	style         uint32
	lpfnWndProc   uintptr
	cbClsExtra    int32
	cbWndExtra    int32
	hInstance     uintptr
	hIcon         uintptr
	hCursor       uintptr
	hbrBackground uintptr
	lpszMenuName  *uint16
	lpszClassName *uint16
	hIconSm       uintptr
}

type msgT struct {
	hwnd    uintptr
	message uint32
	wParam  uintptr
	lParam  uintptr
	time    uint32
	x, y    int32
	private uint32
}

type notifyIconData struct {
	cbSize           uint32
	hWnd             uintptr
	uID              uint32
	uFlags           uint32
	uCallbackMessage uint32
	hIcon            uintptr
	szTip            [128]uint16
	dwState          uint32
	dwStateMask      uint32
	szInfo           [256]uint16
	uVersion         uint32
	szInfoTitle      [64]uint16
	dwInfoFlags      uint32
	guidItem         [16]byte
	hBalloonIcon     uintptr
}

func u16(s string) *uint16 { p, _ := syscall.UTF16PtrFromString(s); return p }

func copyU16(dst []uint16, s string) {
	r, _ := syscall.UTF16FromString(s)
	if len(r) > len(dst) {
		r = append(r[:len(dst)-1], 0)
	}
	copy(dst, r)
}

// msgBox shows a Windows message box. Question and info boxes use the Sin Tax logo
// (icon resource 1 in the .exe) instead of Windows' generic icons; errors keep the red X.
type msgBoxParams struct {
	cbSize    uint32
	hwndOwner uintptr
	hInstance uintptr
	text      *uint16
	caption   *uint16
	style     uint32
	icon      uintptr
	helpID    uintptr
	callback  uintptr
	lang      uint32
}

func msgBox(text string, flags uintptr) int {
	if flags&mbIconErr == 0 {
		hInst, _, _ := pGetModuleHandleW.Call(0)
		p := msgBoxParams{hInstance: hInst, text: u16(text), caption: u16(appName),
			style: uint32(flags&^(mbIconQ|mbIconInfo)) | mbUserIcon, icon: 1}
		p.cbSize = uint32(unsafe.Sizeof(p))
		if r, _, _ := pMessageBoxIndirectW.Call(uintptr(unsafe.Pointer(&p))); r != 0 {
			return int(r)
		}
	}
	r, _, _ := pMessageBoxW.Call(0, uintptr(unsafe.Pointer(u16(text))), uintptr(unsafe.Pointer(u16(appName))), flags)
	return int(r)
}

// ---------- paths, install, uninstall ----------

func localAppData() string {
	if d := os.Getenv("LOCALAPPDATA"); d != "" {
		return d
	}
	h, _ := os.UserHomeDir()
	return filepath.Join(h, "AppData", "Local")
}

func dataDir() string { return filepath.Join(localAppData(), appName) }

// Where Sin Tax is installed (10.60): the folder picked in the installer, else the usual one in the user folder.
// The choice is kept in the data folder, so the updater, shortcuts and uninstall all follow it.
func defaultInstallDir() string { return filepath.Join(localAppData(), "Programs", appName) }
func installDirFile() string    { return filepath.Join(dataDir(), "install-folder.txt") }
func installDir() string {
	if b, err := os.ReadFile(installDirFile()); err == nil {
		if d := strings.TrimSpace(string(b)); d != "" && filepath.IsAbs(d) {
			return filepath.Clean(d)
		}
	}
	return defaultInstallDir()
}

// installFolderFor: the folder Sin Tax goes in when someone picks a place ("D:\Games" → "D:\Games\Sin Tax"),
// so uninstall only ever removes a folder of its own.
func installFolderFor(picked string) string {
	picked = filepath.Clean(picked)
	if strings.EqualFold(filepath.Base(picked), appName) {
		return picked
	}
	return filepath.Join(picked, appName)
}

// checkInstallFolder makes sure Sin Tax can write there (Program Files needs admin, so it can't).
func checkInstallFolder(dir string) error {
	if !filepath.IsAbs(dir) {
		return errors.New("pick a full folder path")
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return fmt.Errorf("Windows won't let Sin Tax write to %s. Pick a folder you own, like D:\\Games", dir)
	}
	t := filepath.Join(dir, ".sin-tax-write-test")
	if err := os.WriteFile(t, []byte("ok"), 0o644); err != nil {
		return fmt.Errorf("Windows won't let Sin Tax write to %s. Pick a folder you own, like D:\\Games", dir)
	}
	os.Remove(t)
	return nil
}
func installedExe() string { return filepath.Join(installDir(), appName+".exe") }

func shortcutPaths() (startMenu, uninstall, desktop string) {
	programs := filepath.Join(os.Getenv("APPDATA"), "Microsoft", "Windows", "Start Menu", "Programs")
	h, _ := os.UserHomeDir()
	desk := filepath.Join(h, "Desktop")
	if od := os.Getenv("OneDrive"); od != "" {
		if _, err := os.Stat(filepath.Join(od, "Desktop")); err == nil {
			desk = filepath.Join(od, "Desktop")
		}
	}
	return filepath.Join(programs, appName+".lnk"),
		filepath.Join(programs, "Uninstall "+appName+".lnk"),
		filepath.Join(desk, appName+".lnk")
}

func makeShortcuts(target string) error { return makeShortcutsOpts(target, true, true) }

// makeShortcutsOpts creates the shortcuts the person asked for. The uninstall
// entry rides along with the Start Menu shortcut.
func makeShortcutsOpts(target string, desktop, startMenu bool) error {
	sm, un, dk := shortcutPaths()
	ico := ensureIcon()
	for _, l := range []string{sm, un, dk} { // recreate, so Windows re-reads the icon
		os.Remove(l)
	}
	dir := filepath.Dir(target)
	var err error
	if startMenu {
		err = createShortcut(sm, target, "", dir, ico, appName+" - Path of Exile 2 price helper")
		if e := createShortcut(un, target, "--uninstall", dir, ico, "Remove "+appName); err == nil {
			err = e
		}
	}
	if desktop {
		if e := createShortcut(dk, target, "", dir, ico, appName+" - Path of Exile 2 price helper"); err == nil {
			err = e
		}
	}
	refreshShellIcons()
	return err
}

func copyFile(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	out, err := os.Create(dst)
	if err != nil {
		return err
	}
	if _, err = io.Copy(out, in); err != nil {
		out.Close()
		return err
	}
	return out.Close()
}

// stopInstalledCopy ends a Sin Tax that's running from the install folder
// (an older version may linger for a couple of minutes after its window closes).
func stopInstalledCopy() {
	// politely first: a running copy answers on the local port and closes itself
	cl := http.Client{Timeout: 2 * time.Second}
	req, _ := http.NewRequest("GET", "http://"+addr+"/quit", nil)
	req.Header.Set("X-Sin-Tax", "update")
	if resp, err := cl.Do(req); err == nil {
		resp.Body.Close()
		time.Sleep(1500 * time.Millisecond)
	}
	all := listProcs()
	set := map[uint32]bool{}
	for _, p := range all {
		if p.exe == strings.ToLower(appName+".exe") && strings.EqualFold(procPath(p.pid), installedExe()) {
			set[p.pid] = true
		}
	}
	for pid := range withChildren(all, set) {
		endProc(pid)
	}
}

func install(self string) error { return installWithOpts(self, "", true, true) }

// installWithOpts copies Sin Tax into dir ("" = where it's installed now). Picking a new folder moves the install:
// the old copy is removed and the shortcuts point at the new one. Settings and saved data stay in the data folder.
func installWithOpts(self, dir string, desktop, startMenu bool) error {
	oldDir, oldExe := installDir(), installedExe()
	if dir == "" {
		dir = oldDir
	}
	dir = filepath.Clean(dir)
	if err := checkInstallFolder(dir); err != nil {
		return err
	}
	exe := filepath.Join(dir, appName+".exe")
	moving := !strings.EqualFold(oldDir, dir)
	_, hadOld := os.Stat(oldExe)
	var err error
	for try := 0; try < 10; try++ {
		if err = copyFile(self, exe); err == nil {
			break
		}
		if try == 0 {
			stopInstalledCopy()
		}
		time.Sleep(700 * time.Millisecond)
	}
	if err != nil {
		return err
	}
	if moving && hadOld == nil {
		stopInstalledCopy() // the old copy may still be running
	}
	// remember the folder (the usual one needs no note)
	os.MkdirAll(dataDir(), 0o755)
	if strings.EqualFold(dir, defaultInstallDir()) {
		os.Remove(installDirFile())
	} else if err := os.WriteFile(installDirFile(), []byte(dir), 0o644); err != nil {
		return err
	}
	if moving && hadOld == nil {
		removeInstallFolder(oldDir)
	}
	registerUninstall(exe)
	return makeShortcutsOpts(exe, desktop, startMenu)
}

// ---------- local server ----------

var (
	lastPing atomic.Int64 // unix nanos of the page's last check-in
	showReq  atomic.Bool  // another launch asked us to bring the window back
	quitReq  atomic.Bool  // an installer/updater asked this copy to close
)

// ---------- window watching + tray ----------

var (
	trayHwnd    uintptr
	trayIcon    uintptr
	trayShown   bool
	toldAboutIt bool
	seenWindow  bool
	missing     int
	hiddenWins  = map[uintptr]bool{}
	maxedWins   = map[uintptr]bool{}
	wndProcCB   = syscall.NewCallback(wndProc)
)

// knownWins are the main windows, followed by handle.
var knownWins = map[uintptr]bool{}

func appWindows() []uintptr {
	out := []uintptr{}
	for h := range knownWins {
		if r, _, _ := pIsWindow.Call(h); r == 0 {
			delete(knownWins, h)
			delete(hiddenWins, h)
			continue
		}
		out = append(out, h)
	}
	return out
}

func trayData() *notifyIconData {
	nid := &notifyIconData{hWnd: trayHwnd, uID: 1}
	nid.cbSize = uint32(unsafe.Sizeof(*nid))
	return nid
}

func showTray() {
	if trayShown {
		return
	}
	nid := trayData()
	nid.uFlags = nifMessage | nifIcon | nifTip
	nid.uCallbackMessage = wmTray
	nid.hIcon = trayIcon
	copyU16(nid.szTip[:], appName+" — click to open")
	pShellNotifyIconW.Call(nimAdd, uintptr(unsafe.Pointer(nid)))
	trayShown = true
	if !toldAboutIt {
		toldAboutIt = true
		b := trayData()
		b.uFlags = nifInfo
		b.dwInfoFlags = niifUser
		copyU16(b.szInfoTitle[:], appName)
		copyU16(b.szInfo[:], "Still running here in the tray. Click the icon to open it again.")
		pShellNotifyIconW.Call(nimModify, uintptr(unsafe.Pointer(b)))
	}
}

// showTrayQuiet adds the tray icon without the "still running" message (used for notifications).
func showTrayQuiet() {
	if trayShown {
		return
	}
	toldBefore := toldAboutIt
	toldAboutIt = true
	showTray()
	toldAboutIt = toldBefore
}

func hideTray() {
	if !trayShown {
		return
	}
	pShellNotifyIconW.Call(nimDelete, uintptr(unsafe.Pointer(trayData())))
	trayShown = false
}

func restoreWindows() {
	wins := appWindows()
	if len(wins) == 0 {
		openWindow()
		return
	}
	for _, h := range wins {
		pShowWindow.Call(h, swRestore)
		pSetForegroundWindow.Call(h)
		delete(hiddenWins, h)
	}
	hideTray()
}

func exitApp() {
	// Close the window(s) the normal way; the timer sees them gone and quits.
	wins := appWindows()
	for _, h := range wins {
		pPostMessageW.Call(h, wmClose, 0, 0)
	}
	if len(wins) == 0 {
		quit()
	}
}

func trayMenu() {
	m, _, _ := pCreatePopupMenu.Call()
	pAppendMenuW.Call(m, mfString, cmdOpen, uintptr(unsafe.Pointer(u16("Open "+appName))))
	pAppendMenuW.Call(m, mfString, cmdOverlay, uintptr(unsafe.Pointer(u16("Show the overlay"))))
	pAppendMenuW.Call(m, mfSeparator, 0, 0)
	pAppendMenuW.Call(m, mfString, cmdExit, uintptr(unsafe.Pointer(u16("Exit"))))
	var pt struct{ x, y int32 }
	pGetCursorPos.Call(uintptr(unsafe.Pointer(&pt)))
	pSetForegroundWindow.Call(trayHwnd)
	cmd, _, _ := pTrackPopupMenu.Call(m, tpmReturnCmd|tpmRightBtn, uintptr(pt.x), uintptr(pt.y), 0, trayHwnd, 0)
	pDestroyMenu.Call(m)
	switch cmd {
	case cmdOpen:
		restoreWindows()
	case cmdOverlay:
		openMini("overlay")
	case cmdExit:
		exitApp()
	}
}

var taskbarCreated uintptr

func wndProc(hwnd, msg, wParam, lParam uintptr) uintptr {
	switch {
	case msg == wmTimer:
		tick()
		return 0
	case msg == wmTray:
		switch lParam & 0xffff {
		case wmLButtonUp, wmLButtonDbl:
			restoreWindows()
		case wmRButtonUp:
			trayMenu()
		}
		return 0
	case msg == taskbarCreated && taskbarCreated != 0: // Explorer restarted: put the icon back
		if trayShown {
			trayShown = false
			showTray()
		}
		return 0
	case msg == wmDestroy:
		quit()
		return 0
	}
	r, _, _ := pDefWindowProcW.Call(hwnd, msg, wParam, lParam)
	return r
}

func loadTrayIcon() uintptr {
	if len(trayPNG) > 0 {
		h, _, _ := pCreateIconFromResourceEx.Call(uintptr(unsafe.Pointer(&trayPNG[0])), uintptr(len(trayPNG)),
			1, 0x00030000, 32, 32, 0)
		if h != 0 {
			return h
		}
	}
	h, _, _ := pLoadIconW.Call(0, 32512) // IDI_APPLICATION
	return h
}

func runWatcher() {
	hInst, _, _ := pGetModuleHandleW.Call(0)
	cls := u16("SinTaxTray")
	wc := wndClassEx{lpfnWndProc: wndProcCB, hInstance: hInst, lpszClassName: cls}
	wc.cbSize = uint32(unsafe.Sizeof(wc))
	pRegisterClassExW.Call(uintptr(unsafe.Pointer(&wc)))
	trayHwnd, _, _ = pCreateWindowExW.Call(0, uintptr(unsafe.Pointer(cls)), uintptr(unsafe.Pointer(u16(appName))),
		0, 0, 0, 0, 0, 0, 0, hInst, 0)
	trayIcon = loadTrayIcon()
	taskbarCreated, _, _ = pRegisterWindowMessageW.Call(uintptr(unsafe.Pointer(u16("TaskbarCreated"))))
	pSetTimer.Call(trayHwnd, timerID, pollMillis, 0)

	var m msgT
	for {
		r, _, _ := pGetMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if r == 0 || int32(r) == -1 {
			return
		}
		pTranslateMessage.Call(uintptr(unsafe.Pointer(&m)))
		pDispatchMessageW.Call(uintptr(unsafe.Pointer(&m)))
	}
}

// ---------- main ----------

// removeInstallFolder deletes only the files the installer made, then the folder if nothing else is in it. (The old
// Sin Tax was a folder people unzipped themselves, also called "Sin Tax", with their sales inside: never wipe one.)
func removeInstallFolder(dir string) {
	for try := 0; try < 6; try++ { // a copy that was just closed can hold its file for a moment
		if err := os.Remove(filepath.Join(dir, appName+".exe")); err == nil || errors.Is(err, os.ErrNotExist) {
			break
		}
		time.Sleep(500 * time.Millisecond)
	}
	os.Remove(filepath.Join(dir, appName+".exe.old"))
	old, _ := filepath.Glob(filepath.Join(dir, "sin-tax-*.ico"))
	for _, f := range old {
		os.Remove(f)
	}
	os.Remove(dir) // fails when something else is in there, which is what we want
}

func uninstall() {
	if msgBox("Remove "+appName+" and its shortcuts from this PC?\n\nYour items and sales stay in\n"+userDir()+"\nin case you come back. Delete that folder yourself if you don't want them.",
		mbYesNoCancel|mbIconQ) != idYes {
		return
	}
	stopInstalledCopy()
	dir := installDir()
	sm, un, dk := shortcutPaths()
	for _, p := range []string{sm, un, dk} {
		os.Remove(p)
	}
	time.Sleep(time.Second)
	os.RemoveAll(engineRoot())
	regDelete(uninstallRegPath)
	// A running program can't delete itself, but Windows lets it move itself out of the way
	if self, err := os.Executable(); err == nil && strings.EqualFold(filepath.Dir(self), dir) {
		os.Rename(self, filepath.Join(os.TempDir(), fmt.Sprintf("SinTax-removed-%d.exe", time.Now().Unix())))
	}
	removeInstallFolder(dir)
	os.Remove(installDirFile())
	refreshShellIcons()
	msgBox(appName+" has been removed.", mbOK|mbIconInfo)
}

// ---------- local server ----------

//go:embed index.release.html
var page []byte

// srvHTTP is the page server. At an update hand-over its keep-alive connections are dropped too, so the new window's
// page comes from the new copy.
var srvHTTP *http.Server

func serve(ln net.Listener) {
	srvLn = ln
	mux := http.NewServeMux()
	engineHandlers(mux)
	miniHandlers(mux)
	updateHandlers(mux)
	wvHandlers(mux)
	wvHandoffHandlers(mux)
	errLogHandlers(mux)
	mux.HandleFunc("/quit", func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Sin-Tax") != "update" { // only another copy of Sin Tax may ask (web pages can't send this header)
			http.Error(w, "forbidden", 403)
			return
		}
		quitReq.Store(true)
		w.Write([]byte("ok"))
	})
	mux.HandleFunc("/show", func(w http.ResponseWriter, r *http.Request) {
		showReq.Store(true)
		w.Write([]byte("ok"))
	})
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		w.Write(page)
	})
	srvHTTP = &http.Server{Handler: onlyHere(mux)}
	srvHTTP.Serve(ln)
}

// onlyHere answers requests made to this PC's own address only, so a website can't reach the app through a made-up name.
func onlyHere(h http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != addr {
			http.Error(w, "forbidden", 403)
			return
		}
		h.ServeHTTP(w, r)
	})
}

func openWindow() {
	if testNoWindow() {
		return
	}
	if !openWebViewWindow() {
		msgBox("Sin Tax needs Microsoft's WebView2, which comes with Windows 11 and Edge. Install the \"WebView2 Runtime\" from Microsoft, then open Sin Tax again.", mbOK|mbIconErr)
		quit()
	}
}

func quit() {
	updLog("ending (%s)", quitReason())
	hideTray()
	for h, k := range miniWindows() {
		miniPlaceSave(k, h)
		pPostMessageW.Call(h, wmClose, 0, 0)
	}
	stopEngine()
	pPostQuitMessage.Call(0)
}

func tick() {
	if handoffReq.Swap(false) {
		handOffToUpdate()
		return
	}
	if quitReq.Swap(false) {
		exitApp()
		return
	}
	if showReq.Swap(false) {
		restoreWindows()
	}
	wins := appWindows()
	miniTick()
	anyHidden := false
	for _, h := range wins {
		seenWindow, missing = true, 0
		placeRemember(h)
		vis, _, _ := pIsWindowVisible.Call(h)
		ico, _, _ := pIsIconic.Call(h)
		if vis != 0 && ico != 0 { // just minimized: send it to the tray
			pShowWindow.Call(h, swHide)
			hiddenWins[h] = true
		}
		if hiddenWins[h] {
			anyHidden = true
		}
	}
	if anyHidden {
		showTray()
	} else {
		hideTray()
	}
	if seenWindow && len(wins) == 0 { // the X on the main window closes everything, the overlay too
		if missing++; missing >= 2 {
			quit()
		}
	}
}

// ---------- main ----------

func main() {
	defer func() { // a crash of the main thread goes in the error log (errlog.go) before it ends the app as before
		if r := recover(); r != nil {
			errLogWrite(errEntry{Where: "launcher", Ctx: "crash", Msg: fmt.Sprint(r), Stack: string(debug.Stack())})
			panic(r)
		}
	}()
	args := os.Args[1:]
	dpiAware()
	afterUpdate := len(args) > 0 && args[0] == "--after-update"
	if afterUpdate {
		args = []string{"--portable"} // just start; the files were already swapped
		updLog("after update: the new copy started")
		safeGo("cleanup", cleanupAfterUpdate)
	}
	if len(args) > 0 && args[0] == "--uninstall" {
		uninstall()
		return
	}

	self, _ := os.Executable()
	self, _ = filepath.Abs(self)
	runningInstalled := strings.EqualFold(filepath.Clean(self), filepath.Clean(installedExe()))
	skipMarker := filepath.Join(dataDir(), "skip-install-prompt")

	if !runningInstalled && !(len(args) > 0 && args[0] == "--portable") {
		_, skipErr := os.Stat(skipMarker)
		_, haveInstalled := os.Stat(installedExe())
		outdated := haveInstalled == nil && !sameFile(self, installedExe())
		if errors.Is(skipErr, os.ErrNotExist) || outdated {
			isUpdate := haveInstalled == nil
			// The graphical installer (an app-style window matching Sin Tax). Falls
			// back to the plain prompt without WebView2.
			if act, shown := runInstallerGUI(self, isUpdate); shown {
				switch act {
				case actInstalledLaunch:
					exec.Command(installedExe()).Start()
					return
				case actInstalledQuiet:
					return
				case actRunOnce:
					os.MkdirAll(dataDir(), 0o755)
					os.WriteFile(skipMarker, []byte("1"), 0o644)
				default: // actCancel
					return
				}
			} else {
				prompt := "Install " + appName + " on this PC?\n\n" +
					"Yes  –  install it and add Start Menu and Desktop shortcuts\n" +
					"No  –  just run it from here this time\n" +
					"Cancel  –  close"
				if isUpdate {
					prompt = appName + " is already installed. Update the installed copy with this version?\n\n" +
						"Yes  –  update it\nNo  –  just run this copy\nCancel  –  close"
				}
				switch msgBox(prompt, mbYesNoCancel|mbIconQ) {
				case idYes:
					if err := install(self); err != nil {
						msgBox("Install failed:\n"+err.Error()+"\n\nIf "+appName+" is open, close it and try again.", mbOK|mbIconErr)
						return
					}
					msgBox(appName+" is installed. You'll find it in the Start Menu and on your Desktop.", mbOK|mbIconInfo)
					exec.Command(installedExe()).Start()
					return
				case idNo:
					os.MkdirAll(dataDir(), 0o755)
					os.WriteFile(skipMarker, []byte("1"), 0o644)
				default:
					return
				}
			}
		}
	}

	if runningInstalled {
		if _, err := os.Stat(iconPath()); err != nil {
			safeGo("shortcuts", func() { makeShortcuts(installedExe()) }) // logo changed since the shortcuts were made
		}
		safeGo("register", func() { registerUninstall(installedExe()) }) // keeps the Settings → Apps entry and version up to date
	}

	var ln net.Listener
	var err error
	if afterUpdate {
		ln, err = listenAfterUpdate()
	} else {
		ln, err = net.Listen("tcp", addr)
	}
	if err != nil {
		// Already running (maybe hidden in the tray): ask that copy to show itself.
		cl := http.Client{Timeout: 2 * time.Second}
		ask := "/show"
		if resp, gerr := cl.Get("http://" + addr + ask); gerr == nil {
			resp.Body.Close()
			return
		}
		msgBox("Couldn't start "+appName+": port 47841 is in use by another program.", mbOK|mbIconErr)
		return
	}
	startEngine()
	go serve(ln)
	safeGo("update check", updateLoop)
	if afterUpdate && wvReopenNoted() {
		// the old copy's own windows, reopened in the same places (wvhandoff.go); it closes its own once ours is up
	} else {
		if afterUpdate {
			updLog("after update: opening the main window")
		}
		openWindow()
	}
	testHandoff() // test-only (testhooks.go): nothing unless SINTAX_TEST_HANDOFF is set
	runWatcher()
}

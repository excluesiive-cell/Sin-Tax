package main

// Sin Tax's windows: WebView2 (the web engine that comes with Windows 11), each on its own thread. The page is served
// from this PC only. The main window's handle goes into knownWins, so the watcher sends it to the tray when minimised
// and quits when it's closed. The overlay is the same page without a frame, always on top.

import (
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"

	webview2 "github.com/jchv/go-webview2"
	"github.com/jchv/go-webview2/webviewloader"
)

func wvDataDir() string { return filepath.Join(dataDir(), "webview2") }

// wvVersion: the WebView2 runtime on this PC ("" = none).
func wvVersion() string {
	v, err := webviewloader.GetInstalledVersion()
	if err != nil {
		return ""
	}
	return v
}

// links that leave Sin Tax open in the person's own browser (a WebView2 window would otherwise open them itself)
const wvLinkJS = `(function(){
  var ext = function(u){ try { var x = new URL(u, location.href); return (x.protocol === 'http:' || x.protocol === 'https:') && x.origin !== location.origin; } catch (e) { return false; } };
  var open0 = window.open;
  window.open = function(u){ if (u && ext(u)) { saOpenExternal(new URL(u, location.href).href); return null; } return open0.apply(window, arguments); };
  document.addEventListener('click', function(e){ var a = e.target && e.target.closest && e.target.closest('a[href]');
    if (a && ext(a.href)) { e.preventDefault(); saOpenExternal(a.href); } }, true);
  window.SA_WEBVIEW2 = true;
  document.addEventListener('DOMContentLoaded', function(){ if (location.search.indexOf('mini=') < 0) try { saLoaded(); } catch (e) {} });
})();`

// wvVersionJS: right after an update the window's browser can still be connected to the old copy, which then
// serves the new window the old page. A page whose version isn't this copy's reloads (1.5 s apart, 6 tries at most;
// the old copy is gone about 1.3 s after the new window is up).
func wvVersionJS() string {
	return `(function(){ var want = ` + strconv.Quote(appVersion) + `, k = 'sa.verReload';
  document.addEventListener('DOMContentLoaded', function(){ var v; try { v = APP_VERSION; } catch (e) { return; }
    var n = +(sessionStorage.getItem(k) || 0);
    if (v === want) { sessionStorage.removeItem(k); return; }
    if (n >= 6) return;
    sessionStorage.setItem(k, n + 1); setTimeout(function(){ location.reload(); }, 1500); });
})();`
}

// wvAt: where a new own window should appear (screen pixels, outer size). The library shows its window the moment it
// makes it, so this is put on the window as it's being created (wvAttempt): it never shows anywhere else first.
type wvAt struct {
	X, Y, W, H int32
	Max        bool
}

var (
	pSetWindowsHookExW   = user32.NewProc("SetWindowsHookExW")
	pUnhookWindowsHookEx = user32.NewProc("UnhookWindowsHookEx")
	pCallNextHookEx      = user32.NewProc("CallNextHookEx")
	pGetCurrentThreadId  = syscall.NewLazyDLL("kernel32.dll").NewProc("GetCurrentThreadId")
	wvAtMu               sync.Mutex
	wvAtWant             = map[uint32]*wvAt{} // thread → where its window goes
	wvCBT                = syscall.NewCallback(wvCBTProc)
)

type createStruct struct {
	lpCreateParams, hInstance, hMenu, hwndParent uintptr
	cy, cx, y, x                                 int32
	style                                        int32
	lpszName, lpszClass                          uintptr
	dwExStyle                                    uint32
}

// osPtr: an address Windows handed us in a callback (memory Windows owns, not Go's), as a pointer.
func osPtr(a uintptr) unsafe.Pointer { return *(*unsafe.Pointer)(unsafe.Pointer(&a)) }

// wvCBTProc: a window is about to be created on a thread that asked for a place: give it that place.
func wvCBTProc(code int32, wParam, lParam uintptr) uintptr {
	if code == 3 /*HCBT_CREATEWND*/ {
		tid, _, _ := pGetCurrentThreadId.Call()
		wvAtMu.Lock()
		at := wvAtWant[uint32(tid)]
		delete(wvAtWant, uint32(tid)) // only the first (top-level) window
		wvAtMu.Unlock()
		if at != nil {
			cs := *(**createStruct)(osPtr(lParam)) // CBT_CREATEWND.lpcs
			cs.x, cs.y, cs.cx, cs.cy = at.X, at.Y, at.W, at.H
			if at.Max {
				cs.style |= 0x01000000 // WS_MAXIMIZE
			}
		}
	}
	r, _, _ := pCallNextHookEx.Call(0, uintptr(code), wParam, lParam)
	return r
}

// wvOpenAt is wvOpenIn with the place the window should appear at (nil = its size, centred or default).
func wvOpenAt(dataPath string, u, title string, width, height int, center bool, at *wvAt) uintptr {
	if wvVersion() == "" {
		return 0
	}
	// sizes are given at 100% (like Chrome's --window-size); Sin Tax is DPI aware, so scale them to the screen
	if dpi := sysDPI(); dpi > 96 {
		width, height = width*dpi/96, height*dpi/96
	}
	// WebView2 refuses a new window while the last one on the same folder is still shutting down (closing and reopening
	// the overlay quickly, switching windows): Microsoft's advice is to try again, so it does, for up to about 4 seconds.
	for try := 0; ; try++ {
		if h := wvAttempt(dataPath, u, title, width, height, center, at); h != 0 || try >= 8 {
			return h
		}
		time.Sleep(500 * time.Millisecond)
	}
}

// wvAttempt makes one try at opening the window. 0 = it didn't start. signIn: a sign-in window (see wvOpenSignIn).
func wvAttempt(dataPath string, u, title string, width, height int, center bool, at *wvAt) uintptr {
	ready := make(chan uintptr, 1)
	go func() {
		// the window lives on this thread; when it's closed the goroutine ends while still locked, which ends the
		// thread too (and anything left of the window with it)
		runtime.LockOSThread()
		if at != nil { // put the window in its place as it's created (wvCBTProc), then stop watching
			tid, _, _ := pGetCurrentThreadId.Call()
			wvAtMu.Lock()
			wvAtWant[uint32(tid)] = at
			wvAtMu.Unlock()
			if hk, _, _ := pSetWindowsHookExW.Call(5 /*WH_CBT*/, wvCBT, 0, tid); hk != 0 {
				defer pUnhookWindowsHookEx.Call(hk)
			}
		}
		// WebView2 can refuse to start (another storage folder already in use in this process, a broken runtime…), and
		// the library then crashes on a missing object instead of reporting it: catch that and say "couldn't", so the
		// caller falls back to the browser window. Ending this goroutine still locked also ends the thread, which takes
		// the half-made window with it.
		defer func() {
			if r := recover(); r != nil {
				ready <- 0
			}
		}()
		os.MkdirAll(dataPath, 0o755)
		os.Setenv("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--autoplay-policy=no-user-gesture-required")
		w := webview2.NewWithOptions(webview2.WebViewOptions{DataPath: dataPath, AutoFocus: true,
			WindowOptions: webview2.WindowOptions{Title: title, Width: uint(width), Height: uint(height), Center: center}})
		if w == nil {
			ready <- 0
			return
		}
		self := uintptr(w.Window())
		w.Bind("saOpenExternal", func(u string) {
			if strings.HasPrefix(u, "https://") || strings.HasPrefix(u, "http://") {
				openURL(u)
			}
		})
		w.Bind("saLoaded", func() { // the main window's page is up (wvhandoff.go)
			if wvMainLoaded.Swap(time.Now().UnixNano()) == 0 {
				updLog("main window page loaded")
			}
		})
		// the overlay has no frame of its own: its page starts moving or resizing the window
		w.Bind("saDrag", func(corner bool) {
			hit := uintptr(2) // HTCAPTION
			if corner {
				hit = 17 // HTBOTTOMRIGHT
			}
			pReleaseCapture.Call()
			pPostMessageW.Call(self, 0x00A1 /*WM_NCLBUTTONDOWN*/, hit, 0)
		})
		w.Init(wvLinkJS)
		w.Init(wvVersionJS())
		w.Navigate(u)
		ready <- uintptr(w.Window())
		if at != nil {
			tid, _, _ := pGetCurrentThreadId.Call()
			wvAtMu.Lock()
			delete(wvAtWant, uint32(tid))
			wvAtMu.Unlock()
		}
		w.Run()
	}()
	h := <-ready
	if h != 0 {
		if ico := loadTrayIcon(); ico != 0 { // the app's icon on the window and the taskbar
			pSendMessageW.Call(h, 0x80 /*WM_SETICON*/, 1 /*ICON_BIG*/, ico)
			pSendMessageW.Call(h, 0x80, 0 /*ICON_SMALL*/, ico)
		}
	}
	return h
}

var pGetDpiForSystem = user32.NewProc("GetDpiForSystem")

// sysDPI: the main screen's scale (96 = 100%, 154 = 160%).
func sysDPI() int {
	if pGetDpiForSystem.Find() == nil {
		if v, _, _ := pGetDpiForSystem.Call(); v >= 96 && v <= 960 {
			return int(v)
		}
	}
	return 96
}

// openWebViewWindow opens the main window in WebView2. false = it couldn't (use the browser). Window thread.
func openWebViewWindow() bool {
	h := wvOpenAt(wvDataDir(), url, appName, 1400, 900, true, placeSaved()) // appears where it was last time
	if h == 0 {
		return false
	}
	wvStyleBar(h)         // dark, in the app's colours, from the start (the page updates it when the theme changes)
	if !placeRestore(h) { // straight to where it was last time (no flash at the default size)
		pShowWindow.Call(h, swMaximize)
	}
	maxedWins[h] = true
	knownWins[h] = true
	wvWins[h] = true
	return true
}

// openWebViewMini opens a mini window in WebView2. Its handle goes into knownMini,
// so pinning, see-through, the overlay's size, cut and drag all work on it as on the browser one. Window thread.
func openWebViewMini(kind string, m *miniKind) bool {
	at := wvMiniAt[kind] // set when reopening after an update (wvhandoff.go): appear in the old window's spot
	delete(wvMiniAt, kind)
	if at == nil {
		at = miniPlaceAt(kind, m) // where it was dragged to last time
	}
	h := wvOpenAt(wvDataDir(), url+"?mini="+kind, m.title, m.w, m.h, false, at)
	if h == 0 {
		return false
	}
	wvMakeBorderless(h)
	knownMini[h] = kind
	return true
}

// wvMakeBorderless turns a WebView2 window into a plain borderless one: the page fills it edge to edge, there's no
// grey strip from a title bar, and the overlay's own top bar is what you drag.
func wvMakeBorderless(h uintptr) {
	const gwlStyle = ^uintptr(15)                                            // -16
	pSetWindowLongPtrW.Call(h, gwlStyle, 0x80000000|0x10000000|0x02000000)   // WS_POPUP | WS_VISIBLE | WS_CLIPCHILDREN
	pSetWindowPos.Call(h, 0, 0, 0, 0, 0, 0x0001|0x0002|0x0004|0x0010|0x0020) // NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED
	var r rect32
	pGetWindowRect.Call(h, uintptr(unsafe.Pointer(&r)))
	w, hh := uintptr(r.R-r.L), uintptr(r.B-r.T)
	pSendMessageW.Call(h, 0x0005 /*WM_SIZE*/, 0, w&0xffff|(hh&0xffff)<<16) // the page now gets the whole window
	wvDwm(h, 33 /*DWMWA_WINDOW_CORNER_PREFERENCE*/, 2)                     // rounded, by Windows 11 itself
}

var wvWins = map[uintptr]bool{} // own windows with a title bar: the main one and the orders pop-out (window thread only)

var wvMiniAt = map[string]*wvAt{} // kind → where the next such own window should appear (window thread only)

// ---- the own window's title bar in the app's colours (10.65) ----
// Windows draws the title bar; DWM can make it dark and tint it (Windows 11 for the colours, Windows 10 for dark only).
// The page sends its theme's panel and text colours (/app/titlebar) whenever the theme or look changes.

var (
	pDwmSetWindowAttribute = syscall.NewLazyDLL("dwmapi.dll").NewProc("DwmSetWindowAttribute")
	wvBar                  struct {
		sync.Mutex
		dark     bool
		bg, text uint32 // COLORREF (0x00BBGGRR); 0xFFFFFFFF = Windows' own
	}
)

func init() { wvBar.dark, wvBar.bg, wvBar.text = true, 0xFFFFFFFF, 0xFFFFFFFF }

func wvDwm(h uintptr, attr uintptr, v uint32) {
	pDwmSetWindowAttribute.Call(h, attr, uintptr(unsafe.Pointer(&v)), 4)
}

// wvStyleBar colours one own window's title bar (any thread).
func wvStyleBar(h uintptr) {
	wvBar.Lock()
	dark, bg, text := wvBar.dark, wvBar.bg, wvBar.text
	wvBar.Unlock()
	d := uint32(0)
	if dark {
		d = 1
	}
	wvDwm(h, 20 /*DWMWA_USE_IMMERSIVE_DARK_MODE*/, d)
	wvDwm(h, 35 /*DWMWA_CAPTION_COLOR*/, bg)
	wvDwm(h, 36 /*DWMWA_TEXT_COLOR*/, text)
	wvDwm(h, 34 /*DWMWA_BORDER_COLOR*/, bg)
}

// barColor turns "#15181d" into a COLORREF. ok=false if it isn't one.
func barColor(s string) (uint32, bool) {
	s = strings.TrimPrefix(strings.TrimSpace(s), "#")
	if len(s) != 6 {
		return 0, false
	}
	v, err := strconv.ParseUint(s, 16, 32)
	if err != nil {
		return 0, false
	}
	r, g, b := uint32(v>>16)&0xff, uint32(v>>8)&0xff, uint32(v)&0xff
	return r | g<<8 | b<<16, true
}

func wvHandlers(mux *http.ServeMux) {
	// /app/titlebar?bg=%2315181d&text=%23e6edf3&dark=1   (POST from the page): the own windows' title bar colours
	mux.HandleFunc("/app/titlebar", func(w http.ResponseWriter, r *http.Request) {
		if !uiRequest(r) {
			http.Error(w, "forbidden", 403)
			return
		}
		q := r.URL.Query()
		wvBar.Lock()
		wvBar.dark = q.Get("dark") != "0"
		wvBar.bg, wvBar.text = 0xFFFFFFFF, 0xFFFFFFFF
		if c, ok := barColor(q.Get("bg")); ok {
			wvBar.bg = c
		}
		if c, ok := barColor(q.Get("text")); ok {
			wvBar.text = c
		}
		wvBar.Unlock()
		miniQueue(func() { // window thread: the list of own main windows lives there
			for h := range wvWins {
				wvStyleBar(h)
			}
		})
		w.Write([]byte("ok"))
	})
}

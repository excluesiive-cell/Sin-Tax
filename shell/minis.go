package main

// The overlay: the same page opened as a small window (?mini=overlay) that stays on top of the game.

import (
	"net/http"
	"strconv"
	"sync"
)

type miniKind struct {
	title  string
	w, h   int
	pinned bool
	alpha  int // 40..255
}

var (
	pSetWindowPos               = user32.NewProc("SetWindowPos")
	pGetWindowLongPtrW          = user32.NewProc("GetWindowLongPtrW")
	pSetWindowLongPtrW          = user32.NewProc("SetWindowLongPtrW")
	pSetLayeredWindowAttributes = user32.NewProc("SetLayeredWindowAttributes")
	pGetWindowRect              = user32.NewProc("GetWindowRect")
	pSetWindowRgn               = user32.NewProc("SetWindowRgn")
	pCreateRoundRectRgn         = gdi32.NewProc("CreateRoundRectRgn")

	miniKinds = map[string]*miniKind{"overlay": {title: appName + " overlay", w: 400, h: 700, pinned: true, alpha: 245}}
	knownMini = map[uintptr]string{} // window -> kind
	miniMu    sync.Mutex
	miniQ     []func() // work for the window thread, queued by the web server
)

// miniWindows lists open mini windows (followed by handle, like the main window).
func miniWindows() map[uintptr]string {
	for h := range knownMini {
		if r, _, _ := pIsWindow.Call(h); r == 0 {
			delete(knownMini, h)
		}
	}
	return knownMini
}

func miniQueue(f func()) { miniMu.Lock(); miniQ = append(miniQ, f); miniMu.Unlock() }

// miniTick runs on the window thread every timer tick.
func miniTick() {
	miniMu.Lock()
	q := miniQ
	miniQ = nil
	miniMu.Unlock()
	for _, f := range q {
		f()
	}
	for h, k := range miniWindows() {
		styleMini(h, miniKinds[k])
	}
}

func openMini(kind string) {
	m := miniKinds[kind]
	if m == nil || testNoWindow() {
		return
	}
	for h, k := range miniWindows() {
		if k == kind {
			pShowWindow.Call(h, swRestore)
			pSetForegroundWindow.Call(h)
			return
		}
	}
	openWebViewMini(kind, m)
}

var styled = map[uintptr][2]int{} // what we last applied: pinned, alpha

func styleMini(h uintptr, m *miniKind) {
	pin := 0
	if m.pinned {
		pin = 1
	}
	if s, ok := styled[h]; ok && s == [2]int{pin, m.alpha} {
		if m.pinned { // games that grab "topmost" can push us back down: keep re-asserting
			pSetWindowPos.Call(h, ^uintptr(0), 0, 0, 0, 0, 0x0001|0x0002|0x0010)
		}
		return
	}
	styled[h] = [2]int{pin, m.alpha}
	after := ^uintptr(1) // HWND_NOTOPMOST
	if m.pinned {
		after = ^uintptr(0) // HWND_TOPMOST
	}
	pSetWindowPos.Call(h, after, 0, 0, 0, 0, 0x0001|0x0002|0x0010) // NOSIZE|NOMOVE|NOACTIVATE
	const gwlExStyle = ^uintptr(19)                                // -20
	ex, _, _ := pGetWindowLongPtrW.Call(h, gwlExStyle)
	if m.alpha < 255 {
		pSetWindowLongPtrW.Call(h, gwlExStyle, ex|0x80000) // WS_EX_LAYERED
		pSetLayeredWindowAttributes.Call(h, 0, uintptr(m.alpha), 2)
	} else if ex&0x80000 != 0 {
		pSetLayeredWindowAttributes.Call(h, 0, 255, 2)
		pSetWindowLongPtrW.Call(h, gwlExStyle, ex&^0x80000)
	}
}

// /mini?kind=overlay            open (or raise) that window
// /mini?kind=overlay&alpha=180  see-through (90..255)
// /mini?kind=overlay&close=1    close it
func miniHandlers(mux *http.ServeMux) {
	mux.HandleFunc("/mini", func(w http.ResponseWriter, r *http.Request) {
		q := r.URL.Query()
		kind := q.Get("kind")
		if !uiRequest(r) || miniKinds[kind] == nil {
			http.Error(w, "forbidden", 403)
			return
		}
		a, _ := strconv.Atoi(q.Get("alpha"))
		miniQueue(func() {
			if a > 0 {
				miniKinds[kind].alpha = min(255, max(90, a))
			}
			switch {
			case q.Get("close") == "1":
				for h, k := range miniWindows() {
					if k == kind {
						miniPlaceSave(kind, h)
						pPostMessageW.Call(h, wmClose, 0, 0)
					}
				}
			case q.Get("alpha") == "" || q.Get("open") == "1":
				openMini(kind)
			}
		})
		w.Write([]byte("ok"))
	})
}

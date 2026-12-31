package main

// Updating without losing the own windows (10.69).
//
// A browser window belongs to Chrome, so it outlived the old copy of Sin Tax and the new copy just took it over
// (adoptWindows). An own window belongs to the Sin Tax process itself, so it would close with the old copy. Windows
// can't be handed from one process to another, so the swap is made seamless instead:
//   - the old copy writes down which own windows are open and where (handoff-windows.json), starts the new copy and
//     keeps its windows open;
//   - the new copy opens the same windows in the same places (the main window from window-place.json), on top;
//   - when the new main window's page has loaded (/app/handoffready), the old copy closes its windows and exits.
// The page also comes back on the same tab, without the start-up splash (resumeView in index.html).

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"sync/atomic"
	"time"
	"unsafe"
)

type wvHandoffWin struct {
	Kind       string `json:"kind"` // "main", "overlay"
	X, Y, W, H int32
	Hidden     bool `json:"hidden,omitempty"` // the main window was in the tray
}

type wvHandoffNote struct {
	At   int64          `json:"at"`
	Wins []wvHandoffWin `json:"wins"`
}

func wvHandoffFile() string { return filepath.Join(dataDir(), "handoff-windows.json") }

// wvMainLoaded: when this copy's own main window last finished loading its page (unix nanos). Set by the page through
// the saLoaded binding, which only this copy's windows have (an old window that reloads into the new version doesn't).
var wvMainLoaded atomic.Int64

// wvNoteWindows (old copy, window thread) writes down the own windows that are open. false = there are none.
func wvNoteWindows() bool {
	n := wvHandoffNote{At: time.Now().Unix()}
	add := func(h uintptr, kind string, hidden bool) {
		if r, _, _ := pIsWindow.Call(h); r == 0 {
			return
		}
		var r rect32
		pGetWindowRect.Call(h, uintptr(unsafe.Pointer(&r)))
		n.Wins = append(n.Wins, wvHandoffWin{Kind: kind, X: r.L, Y: r.T, W: r.R - r.L, H: r.B - r.T, Hidden: hidden})
	}
	for h := range wvWins {
		if knownWins[h] {
			add(h, "main", hiddenWins[h])
		}
	}
	for h, k := range knownMini {
		add(h, k, false)
	}
	if len(n.Wins) == 0 {
		os.Remove(wvHandoffFile())
		return false
	}
	b, _ := json.Marshal(n)
	os.MkdirAll(dataDir(), 0o755)
	return os.WriteFile(wvHandoffFile(), b, 0o644) == nil
}

// wvWaitForNewCopy (old copy) keeps the own windows up until the new copy's main window has loaded, then closes them
// and ends this copy. Gives up waiting after 25 s.
func wvWaitForNewCopy() {
	cl := http.Client{Timeout: time.Second}
	start, ready := time.Now(), false
	for end := time.Now().Add(25 * time.Second); time.Now().Before(end); time.Sleep(250 * time.Millisecond) {
		resp, err := cl.Get("http://" + addr + "/app/handoffready")
		if err != nil {
			continue
		}
		var j struct{ Ready bool }
		json.NewDecoder(resp.Body).Decode(&j)
		resp.Body.Close()
		if j.Ready {
			ready = true
			break
		}
	}
	if ready {
		updLog("handover: the new copy's window is up after %.1f s, closing this copy", time.Since(start).Seconds())
	} else {
		updLog("handover: the new copy's window didn't report in 25 s, closing this copy anyway")
	}
	pPostMessageW.Call(trayHwnd, wmClose, 0, 0) // window thread: closes the windows and quits (wmDestroy → quit)
}

// wvReopenNoted (new copy, before the watcher starts) opens the own windows the old copy had open, in the same places.
// false = there was nothing to reopen (open the main window the usual way).
func wvReopenNoted() bool {
	b, err := os.ReadFile(wvHandoffFile())
	os.Remove(wvHandoffFile())
	var n wvHandoffNote
	if err != nil || json.Unmarshal(b, &n) != nil || time.Since(time.Unix(n.At, 0)) > 2*time.Minute {
		if err == nil {
			updLog("after update: the window note couldn't be used (old, unreadable, or own windows are off)")
		}
		return false
	}
	opened := false
	for _, w := range n.Wins {
		if w.Kind != "main" || !openWebViewWindow() { // where it was: openWebViewWindow takes window-place.json
			continue
		}
		opened = true
		if w.Hidden { // it was in the tray: stays there
			for h := range wvWins {
				if knownWins[h] {
					pShowWindow.Call(h, swHide)
					hiddenWins[h] = true
				}
			}
		}
	}
	if !opened {
		updLog("after update: couldn't reopen the main window in place")
		return false
	}
	for h := range wvWins { // 10.81: on top, so it doesn't open behind the old window or the game
		if knownWins[h] && !hiddenWins[h] {
			pSetForegroundWindow.Call(h)
		}
	}
	for _, w := range n.Wins {
		if w.Kind == "main" || miniKinds[w.Kind] == nil {
			continue
		}
		wvMiniAt[w.Kind] = &wvAt{X: w.X, Y: w.Y, W: w.W, H: w.H} // appears exactly where the old one is
		openMini(w.Kind)
	}
	updLog("after update: reopened %d window(s) in place", len(n.Wins))
	return true
}

func wvHandoffHandlers(mux *http.ServeMux) {
	// the old copy asks whether this copy's main window is up (loaded a moment ago, so it has drawn)
	mux.HandleFunc("/app/handoffready", func(w http.ResponseWriter, r *http.Request) {
		t := wvMainLoaded.Load()
		writeJSON(w, map[string]any{"ready": t != 0 && time.Since(time.Unix(0, t)) > 600*time.Millisecond})
	})
}

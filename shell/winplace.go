package main

// The main window opens where you last left it (10.65): the same size and place, maximised if it was. The watcher
// notes the window's placement as it changes (skipping minimised/tray), and a new main window takes it back. With
// nothing saved yet (or a monitor that's gone) it opens maximised, as before. Works for the browser window and the
// own window alike, since both are just a window handle here.

import (
	"encoding/json"
	"os"
	"path/filepath"
	"unsafe"
)

type windowPlacement struct {
	length, flags, showCmd uint32
	minPos, maxPos         struct{ X, Y int32 }
	normal                 rect32
}

type savedPlace struct {
	L, T, R, B int32
	Max        bool
}

var (
	pGetWindowPlacement = user32.NewProc("GetWindowPlacement")
	pSetWindowPlacement = user32.NewProc("SetWindowPlacement")
	pMonitorFromRect    = user32.NewProc("MonitorFromRect")
	lastPlace           string // what's in the file (window thread only)
)

func placeFile() string { return filepath.Join(dataDir(), "window-place.json") }

func placeOK(s savedPlace) bool { return s.R-s.L >= 400 && s.B-s.T >= 300 }

// placeRemember notes where the main window is (called every tick, window thread). Only writes when it changed.
func placeRemember(h uintptr) {
	if vis, _, _ := pIsWindowVisible.Call(h); vis == 0 {
		return // in the tray
	}
	if ico, _, _ := pIsIconic.Call(h); ico != 0 {
		return // minimised
	}
	wp := windowPlacement{}
	wp.length = uint32(unsafe.Sizeof(wp))
	if r, _, _ := pGetWindowPlacement.Call(h, uintptr(unsafe.Pointer(&wp))); r == 0 {
		return
	}
	s := savedPlace{wp.normal.L, wp.normal.T, wp.normal.R, wp.normal.B, wp.showCmd == swMaximize}
	if !placeOK(s) {
		return
	}
	b, _ := json.Marshal(s)
	if string(b) == lastPlace {
		return
	}
	lastPlace = string(b)
	os.MkdirAll(dataDir(), 0o755)
	os.WriteFile(placeFile(), b, 0o644)
}

// placeSaved: where the main window was last time, for a new own window to appear there straight away. nil = nothing
// usable (first run, or that monitor is gone).
func placeSaved() *wvAt {
	b, err := os.ReadFile(placeFile())
	if err != nil {
		return nil
	}
	var s savedPlace
	if json.Unmarshal(b, &s) != nil || !placeOK(s) {
		return nil
	}
	r := rect32{s.L, s.T, s.R, s.B}
	if m, _, _ := pMonitorFromRect.Call(uintptr(unsafe.Pointer(&r)), 0); m == 0 {
		return nil
	}
	return &wvAt{X: s.L, Y: s.T, W: s.R - s.L, H: s.B - s.T, Max: s.Max}
}

// placeRestore puts a new main window where the last one was. false = nothing usable saved: the caller maximises it.
func placeRestore(h uintptr) bool {
	b, err := os.ReadFile(placeFile())
	if err != nil {
		return false
	}
	var s savedPlace
	if json.Unmarshal(b, &s) != nil || !placeOK(s) {
		return false
	}
	r := rect32{s.L, s.T, s.R, s.B}
	if m, _, _ := pMonitorFromRect.Call(uintptr(unsafe.Pointer(&r)), 0 /*MONITOR_DEFAULTTONULL*/); m == 0 {
		return false // that monitor isn't connected any more
	}
	wp := windowPlacement{showCmd: 1 /*SW_SHOWNORMAL*/, normal: r}
	wp.length = uint32(unsafe.Sizeof(wp))
	if s.Max {
		wp.showCmd = swMaximize
	}
	if ok, _, _ := pSetWindowPlacement.Call(h, uintptr(unsafe.Pointer(&wp))); ok == 0 {
		return false
	}
	lastPlace = string(b)
	return true
}

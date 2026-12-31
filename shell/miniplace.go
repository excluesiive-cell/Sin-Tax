package main

// Where the overlay was last dragged to, so it opens there again. Kept in dataDir()\mini-place.json.

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sync"
	"unsafe"
)

type miniPlace struct{ X, Y, W, H int32 }

var (
	miniPlaceMu       sync.Mutex
	pMonitorFromPoint = user32.NewProc("MonitorFromPoint")
)

func miniPlaceFile() string { return filepath.Join(dataDir(), "mini-place.json") }

func miniPlaceLoad() map[string]miniPlace {
	out := map[string]miniPlace{}
	if b, err := os.ReadFile(miniPlaceFile()); err == nil {
		json.Unmarshal(b, &out)
	}
	return out
}

// miniPlaceSave remembers where a window is and how big.
func miniPlaceSave(kind string, h uintptr) {
	if h == 0 {
		return
	}
	var r rect32
	if ok, _, _ := pGetWindowRect.Call(h, uintptr(unsafe.Pointer(&r))); ok == 0 {
		return
	}
	miniPlaceMu.Lock()
	defer miniPlaceMu.Unlock()
	all := miniPlaceLoad()
	all[kind] = miniPlace{r.L, r.T, r.R - r.L, r.B - r.T}
	b, _ := json.Marshal(all)
	os.MkdirAll(dataDir(), 0o755)
	os.WriteFile(miniPlaceFile(), b, 0o644)
}

// miniPlaceAt: where a new window of this kind should appear, or nil to let Windows choose.
func miniPlaceAt(kind string, m *miniKind) *wvAt {
	s := float64(sysDPI()) / 96
	w, h := int32(float64(m.w)*s), int32(float64(m.h)*s)
	miniPlaceMu.Lock()
	p, ok := miniPlaceLoad()[kind]
	miniPlaceMu.Unlock()
	var mon uintptr
	if ok { // only if that spot is still on a screen (a monitor may have been unplugged)
		mon, _, _ = pMonitorFromPoint.Call(uintptr(uint32(p.X+20))|uintptr(uint32(p.Y+10))<<32, 0) // MONITOR_DEFAULTTONULL
		if mon == 0 {
			ok = false
		}
	}
	if ok {
		if p.W >= 200 && p.H >= 200 {
			w, h = p.W, p.H
		}
		return &wvAt{X: p.X, Y: p.Y, W: w, H: h}
	}
	return &wvAt{X: int32(24 * s), Y: int32(40 * s), W: w, H: h}
}

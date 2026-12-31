package main

// Small pieces of Windows and COM shared by the rest.

import (
	"os"
	"path/filepath"
	"syscall"
	"unsafe"
)

type guid struct {
	a    uint32
	b, c uint16
	d    [8]byte
}

type rect32 struct{ L, T, R, B int32 }

var (
	gdi32                = syscall.NewLazyDLL("gdi32.dll")
	ole32                = syscall.NewLazyDLL("ole32.dll")
	pCoInitializeEx      = ole32.NewProc("CoInitializeEx")
	pCoCreateInstance    = ole32.NewProc("CoCreateInstance")
	pGetForegroundWindow = user32.NewProc("GetForegroundWindow")
	pSetDpiAwarenessCtx  = user32.NewProc("SetProcessDpiAwarenessContext")
	pSetProcessDPIAware  = user32.NewProc("SetProcessDPIAware")
	pReleaseCapture      = user32.NewProc("ReleaseCapture")
)

func dpiAware() {
	if pSetDpiAwarenessCtx.Find() == nil {
		if r, _, _ := pSetDpiAwarenessCtx.Call(^uintptr(3)); r != 0 { // -4 = PER_MONITOR_AWARE_V2
			return
		}
	}
	pSetProcessDPIAware.Call()
}

// A COM object starts with a pointer to its table of methods.
type comObj struct{ vtbl *[64]uintptr }

// comCall calls method number idx of a COM object (its vtable slot).
func comCall(obj uintptr, idx int, args ...uintptr) uintptr {
	o := *(**comObj)(unsafe.Pointer(&obj))
	r, _, _ := syscall.SyscallN(o.vtbl[idx], append([]uintptr{obj}, args...)...)
	return r
}

func comRelease(obj uintptr) {
	if obj != 0 {
		comCall(obj, 2)
	}
}

func fileExists(p string) bool { st, err := os.Stat(p); return err == nil && !st.IsDir() }

// userDir is where your items, sales and settings live. Updates and uninstalling never touch it.
func userDir() string { return filepath.Join(dataDir(), "data") }

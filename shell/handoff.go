package main

// Handing over to a freshly installed update: the old copy starts the new exe and lets go of the local port at once,
// and the new copy opens the same windows in the same places (wvhandoff.go) before the old ones close.

import (
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"
)

var (
	srvLn      net.Listener
	handoffReq atomic.Bool // an update is installed: hand over to the new exe
	handoffExe string      // path of the new exe

	pAllowSetForegroundWindow = syscall.NewLazyDLL("user32.dll").NewProc("AllowSetForegroundWindow")
)

// handOffToUpdate runs on the window thread in the old copy.
func handOffToUpdate() {
	own := wvNoteWindows()                     // own windows open: the new copy reopens them in place (wvhandoff.go)
	pAllowSetForegroundWindow.Call(0xFFFFFFFF) // 10.81: the new copy may bring its window to the front (else it can open behind)
	cmd := exec.Command(handoffExe, "--after-update")
	if err := cmd.Start(); err != nil {
		updLog("handover: couldn't start the new copy: %v", err)
		os.Remove(wvHandoffFile())
		upd.Lock()
		upd.State, upd.Err = "available", "the new version is installed but didn't start — close Sin Tax and open it again"
		upd.Unlock()
		return
	}
	updLog("handover: started the new copy (pid %d), own windows: %v", cmd.Process.Pid, own)
	if srvLn != nil {
		srvLn.Close() // free the port right away; the new copy is already waiting for it
	}
	if srvHTTP != nil {
		srvHTTP.SetKeepAlivesEnabled(false) // and drop kept connections, so the new window's page comes from the new copy (10.98)
	}
	stopEngine() // saves and lets go of the add-on's port, so the new copy starts with everything
	hideTray()
	if own { // keep the own windows up until the new copy's are, then close them and end (wvhandoff.go)
		go wvWaitForNewCopy()
		return
	}
	pPostQuitMessage.Call(0) // leave the Edge windows open for the new copy
}

// listenAfterUpdate (new copy) waits for the old copy to let go of the port.
// An old copy can hang on to the
// port (a window that won't close),
// so after a few seconds it asks them to quit, and after a while longer it ends them.
func listenAfterUpdate() (net.Listener, error) {
	start := time.Now()
	var asked time.Time
	ended := false
	for {
		ln, err := net.Listen("tcp", addr)
		if err == nil {
			updLog("after update: got the port after %.1f s", time.Since(start).Seconds())
			return ln, nil
		}
		waited := time.Since(start)
		if waited > 3*time.Second && time.Since(asked) > 3*time.Second {
			asked = time.Now()
			askOldCopyToQuit()
		}
		if waited > 12*time.Second && !ended {
			ended = true
			endOtherCopies()
		}
		if waited > 45*time.Second {
			updLog("after update: the port stayed busy for 45 s: %v", err)
			return nil, err
		}
		time.Sleep(250 * time.Millisecond)
	}
}

func askOldCopyToQuit() {
	cl := http.Client{Timeout: 2 * time.Second}
	req, _ := http.NewRequest("POST", "http://"+addr+"/quit", nil)
	req.Header.Set("X-Sin-Tax", "update")
	if resp, err := cl.Do(req); err == nil {
		resp.Body.Close()
	}
}

// endOtherCopies ends any other running Sin Tax process (the old copy).
func endOtherCopies() {
	self, _ := os.Executable()
	names := map[string]bool{strings.ToLower(filepath.Base(self)): true}
	snap, err := syscall.CreateToolhelp32Snapshot(syscall.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return
	}
	defer syscall.CloseHandle(snap)
	me := uint32(os.Getpid())
	var e syscall.ProcessEntry32
	e.Size = uint32(unsafe.Sizeof(e))
	for err = syscall.Process32First(snap, &e); err == nil; err = syscall.Process32Next(snap, &e) {
		if e.ProcessID != me && names[strings.ToLower(syscall.UTF16ToString(e.ExeFile[:]))] {
			endProc(e.ProcessID)
		}
	}
}

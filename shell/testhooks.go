package main

// Test-only switches, used by the update hand-over test (10.69). They do nothing unless these are set:
//   SINTAX_TEST_ADDR=127.0.0.1:47899    run on another local address, so a test copy can run next to the real one
//   SINTAX_TEST_HANDOFF=<exe>            after a few seconds, act as if an update to <exe> had just been installed
// (Run the test copy with its own LOCALAPPDATA too, so it has its own data folder.)

import (
	"os"
	"strings"
	"time"
)

func init() {
	if a := os.Getenv("SINTAX_TEST_ADDR"); strings.HasPrefix(a, "127.0.0.1:") && a != addr {
		addr = a
		url = "http://" + addr + "/"
		testCopy = true
		testTitles() // runs after hud.go's init (files are initialised in name order), so every kind is there
	}
}

// testNoWindow: a test copy that opens no windows at all; its page is looked at in a browser. End it with /quit.
//
//	SINTAX_TEST_NOWINDOW=1
func testNoWindow() bool { return testCopy && os.Getenv("SINTAX_TEST_NOWINDOW") == "1" }

// testCopy: running as a test copy, next to the real one.
var testCopy bool

func testTitles() {
	if !testCopy {
		return
	}
	for _, m := range miniKinds {
		if !strings.HasSuffix(m.title, " (test)") {
			m.title += " (test)"
		}
	}
}

// testHandoff starts the pretend update (called once the watcher runs).
func testHandoff() {
	exe := os.Getenv("SINTAX_TEST_HANDOFF")
	if exe == "" || !fileExists(exe) {
		return
	}
	os.Unsetenv("SINTAX_TEST_HANDOFF") // the new copy mustn't do it again
	go func() {
		time.Sleep(8 * time.Second)
		handoffExe = exe
		handoffReq.Store(true) // the window thread hands over on its next tick, exactly as after a real update
	}()
}

package main

// The update log (10.81): every step of an update and its hand-over, from both the old and the new copy, plus why the
// app ended, goes into dataDir()\update.log. When an update doesn't come up as it should, this file says which step
// stopped. Kept small: it starts over at 256 KB.
//
// safeGo runs a background task and writes a crash to the error log (errlog.go) before it ends the app, as main()
// does for the main thread. A crash in a background task used to end the app without a trace.

import (
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"runtime/debug"
	"strings"
	"sync"
	"time"
)

var updLogMu sync.Mutex

func updLogFile() string { return filepath.Join(dataDir(), "update.log") }

func updLog(format string, a ...any) {
	updLogMu.Lock()
	defer updLogMu.Unlock()
	p := updLogFile()
	os.MkdirAll(filepath.Dir(p), 0o755)
	if st, err := os.Stat(p); err == nil && st.Size() > 256<<10 {
		os.Remove(p)
	}
	f, err := os.OpenFile(p, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)
	if err != nil {
		return
	}
	defer f.Close()
	fmt.Fprintf(f, "%s  pid %d  v%s  %s\n", time.Now().Format("2006-01-02 15:04:05.000"), os.Getpid(), appVersion, fmt.Sprintf(format, a...))
}

// quitReason names the function that asked the app to end (for the update log).
func quitReason() string {
	pc, _, _, ok := runtime.Caller(2)
	if !ok {
		return "?"
	}
	n := runtime.FuncForPC(pc).Name()
	return strings.TrimPrefix(n, "main.")
}

func safeGo(name string, fn func()) {
	go func() {
		defer func() {
			if r := recover(); r != nil {
				errLogWrite(errEntry{Where: "launcher", Ctx: "crash in " + name, Msg: fmt.Sprint(r), Stack: string(debug.Stack())})
				updLog("crash in %s: %v", name, r)
				panic(r)
			}
		}()
		fn()
	}()
}

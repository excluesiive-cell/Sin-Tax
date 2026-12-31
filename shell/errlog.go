package main

// Error log (10.71). Every Sin Tax window sends the errors it hits (saErr in index.html) to /app/errlog, and the
// launcher keeps the latest 200 in errors.jsonl in the data folder, each with the version. A crash of the launcher's
// main thread is written there too. It's local only: nothing is sent anywhere unless the person posts a bug report.

import (
	"bufio"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sync"
	"time"
)

func errLogFile() string { return filepath.Join(dataDir(), "errors.jsonl") }

var errLogMu sync.Mutex

type errEntry struct {
	At    string `json:"at"`
	V     string `json:"v"`
	Where string `json:"where"`
	Ctx   string `json:"ctx,omitempty"`
	Msg   string `json:"msg"`
	Src   string `json:"src,omitempty"`
	Stack string `json:"stack,omitempty"`
}

func clip(s string, n int) string {
	if len(s) > n {
		return s[:n]
	}
	return s
}

// errLogWrite appends one entry and keeps the file to the latest 200.
func errLogWrite(e errEntry) {
	e.At, e.V = time.Now().Format(time.RFC3339), appVersion
	e.Where, e.Ctx, e.Msg, e.Src, e.Stack = clip(e.Where, 40), clip(e.Ctx, 200), clip(e.Msg, 600), clip(e.Src, 200), clip(e.Stack, 2000)
	b, err := json.Marshal(e)
	if err != nil {
		return
	}
	errLogMu.Lock()
	defer errLogMu.Unlock()
	os.MkdirAll(dataDir(), 0o755)
	var lines []string
	if f, err := os.Open(errLogFile()); err == nil {
		sc := bufio.NewScanner(f)
		sc.Buffer(make([]byte, 64<<10), 64<<10)
		for sc.Scan() {
			lines = append(lines, sc.Text())
		}
		f.Close()
	}
	lines = append(lines, string(b))
	if len(lines) > 200 {
		lines = lines[len(lines)-200:]
	}
	out := ""
	for _, l := range lines {
		out += l + "\n"
	}
	tmp := errLogFile() + ".tmp"
	if os.WriteFile(tmp, []byte(out), 0o644) == nil {
		os.Rename(tmp, errLogFile())
	}
}

func errLogHandlers(mux *http.ServeMux) {
	mux.HandleFunc("/app/errlog", func(w http.ResponseWriter, r *http.Request) {
		if !uiRequest(r) {
			http.Error(w, "forbidden", 403)
			return
		}
		var e errEntry
		if json.NewDecoder(io.LimitReader(r.Body, 16<<10)).Decode(&e) != nil || e.Msg == "" {
			http.Error(w, "bad", 400)
			return
		}
		errLogWrite(e)
		w.Write([]byte("ok"))
	})
}

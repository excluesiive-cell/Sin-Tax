package main

// The pricing engine. Everything that decides a price is Python (engine/ in the source): it is packed into this exe
// together with its own Python, unpacked once per version, and run in the background without a window. The page asks for
// things at /api/..., which are passed on to the engine with a key only this run knows.

import (
	"archive/zip"
	"bufio"
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httputil"
	neturl "net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
)

//go:embed engine.zip
var engineZip []byte

func engineRoot() string { return filepath.Join(dataDir(), "engine") }

// unpackEngine puts this version's engine in place (only the first time) and returns its folder.
func unpackEngine() (string, error) {
	sum := sha256.Sum256(engineZip)
	name := hex.EncodeToString(sum[:6])
	dir := filepath.Join(engineRoot(), name)
	if !fileExists(filepath.Join(dir, "complete")) {
		zr, err := zip.NewReader(bytes.NewReader(engineZip), int64(len(engineZip)))
		if err != nil {
			return "", err
		}
		os.RemoveAll(dir) // a half-unpacked one
		for _, f := range zr.File {
			p := filepath.Join(dir, filepath.FromSlash(f.Name))
			if !strings.HasPrefix(p, dir+string(filepath.Separator)) {
				return "", errors.New("bad name in the engine package")
			}
			if f.FileInfo().IsDir() {
				continue
			}
			if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
				return "", err
			}
			r, err := f.Open()
			if err != nil {
				return "", err
			}
			out, err := os.Create(p)
			if err == nil {
				_, err = io.Copy(out, r)
				if e := out.Close(); err == nil {
					err = e
				}
			}
			r.Close()
			if err != nil {
				return "", err
			}
		}
		if err := os.WriteFile(filepath.Join(dir, "complete"), []byte(appVersion), 0o644); err != nil {
			return "", err
		}
	}
	if all, err := os.ReadDir(engineRoot()); err == nil { // older versions' engines
		for _, e := range all {
			if e.IsDir() && e.Name() != name {
				os.RemoveAll(filepath.Join(engineRoot(), e.Name()))
			}
		}
	}
	return dir, nil
}

// The Chrome add-on is loaded from a folder that has to stay in one place, so it doesn't live with the engine.
func addonDir() string { return filepath.Join(dataDir(), "Chrome add-on") }

func unpackAddon(from string) {
	src := filepath.Join(from, "addon")
	filepath.Walk(src, func(p string, st os.FileInfo, err error) error {
		if err != nil || st.IsDir() {
			return nil
		}
		rel, _ := filepath.Rel(src, p)
		dst := filepath.Join(addonDir(), rel)
		a, _ := os.ReadFile(p)
		if b, err := os.ReadFile(dst); err != nil || !bytes.Equal(a, b) {
			os.MkdirAll(filepath.Dir(dst), 0o755)
			os.WriteFile(dst, a, 0o644)
		}
		return nil
	})
}

var eng struct {
	sync.Mutex
	key, base, err string
	stdin          io.WriteCloser
	cmd            *exec.Cmd
	stopping       bool
}

func engineFail(msg string) {
	updLog("engine: %s", msg)
	eng.Lock()
	eng.err = msg
	eng.Unlock()
}

// startEngine keeps the engine running in the background, and starts it again if it ever stops by itself.
func startEngine() {
	b := make([]byte, 24)
	rand.Read(b)
	eng.key = hex.EncodeToString(b)
	safeGo("engine", func() {
		dir, err := unpackEngine()
		if err != nil {
			engineFail("The pricing part couldn't be unpacked: " + err.Error())
			return
		}
		unpackAddon(dir)
		for try := 0; try < 6; try++ {
			began := time.Now()
			runEngine(dir)
			eng.Lock()
			stop := eng.stopping
			eng.base = ""
			eng.Unlock()
			if stop {
				return
			}
			if time.Since(began) > 10*time.Minute {
				try = 0
			}
			updLog("engine: stopped by itself after %.0f s, starting it again", time.Since(began).Seconds())
			time.Sleep(time.Duration(1+try*2) * time.Second)
		}
		engineFail("The pricing part keeps stopping. The reason is in engine.log in the data folder.")
	})
}

func runEngine(dir string) {
	os.MkdirAll(userDir(), 0o755)
	cmd := exec.Command(filepath.Join(dir, "python", "python.exe"), "-E", "-s", "-u", filepath.Join(dir, "engine", "api.py"))
	cmd.Env = append(os.Environ(), "SINTAX_HOME="+userDir(), "SINTAX_KEY="+eng.key, "SINTAX_ADDON="+addonDir(), "PYTHONUTF8=1")
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: noWindow}
	in, _ := cmd.StdinPipe() // the engine saves and ends when this closes, so it can't outlive the app
	out, _ := cmd.StdoutPipe()
	if f, err := os.Create(filepath.Join(dataDir(), "engine.log")); err == nil {
		cmd.Stderr = f
		defer f.Close()
	}
	if err := cmd.Start(); err != nil {
		updLog("engine: couldn't start: %v", err)
		return
	}
	eng.Lock()
	eng.stdin, eng.cmd = in, cmd
	stopped := eng.stopping
	eng.Unlock()
	if stopped {
		in.Close()
	}
	sc := bufio.NewScanner(out)
	for sc.Scan() {
		if p, ok := strings.CutPrefix(sc.Text(), "PORT "); ok {
			eng.Lock()
			eng.base, eng.err = "http://127.0.0.1:"+strings.TrimSpace(p), ""
			eng.Unlock()
		}
	}
	cmd.Wait()
}

// stopEngine lets the engine save and end; a stuck one is ended after a few seconds.
func stopEngine() {
	eng.Lock()
	eng.stopping = true
	in, cmd := eng.stdin, eng.cmd
	eng.Unlock()
	if in == nil || cmd == nil {
		return
	}
	in.Close()
	for i := 0; i < 40; i++ {
		if h := procPath(uint32(cmd.Process.Pid)); h == "" {
			return
		}
		eng.Lock()
		gone := eng.base == ""
		eng.Unlock()
		if gone {
			return
		}
		time.Sleep(100 * time.Millisecond)
	}
	cmd.Process.Kill()
}

// fromPage: only Sin Tax's own page sends this header; other websites can't, not even to this local address.
func fromPage(r *http.Request) bool {
	o := r.Header.Get("Origin")
	return r.Header.Get("X-Sin-Tax") == "ui" && (o == "" || o == "http://"+addr)
}

func engineHandlers(mux *http.ServeMux) {
	proxy := &httputil.ReverseProxy{
		Director: func(r *http.Request) {
			eng.Lock()
			u, _ := neturl.Parse(eng.base)
			key := eng.key
			eng.Unlock()
			if u != nil {
				r.URL.Scheme, r.URL.Host = "http", u.Host
			}
			r.Host = r.URL.Host
			r.URL.Path = strings.TrimPrefix(r.URL.Path, "/api")
			r.Header.Set("X-Sin-Tax-Key", key)
		},
		ErrorHandler: func(w http.ResponseWriter, r *http.Request, err error) { http.Error(w, "engine", 502) },
	}
	mux.HandleFunc("/api/", func(w http.ResponseWriter, r *http.Request) {
		if !fromPage(r) {
			http.Error(w, "forbidden", 403)
			return
		}
		eng.Lock()
		up, msg := eng.base != "", eng.err
		eng.Unlock()
		if !up {
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(503)
			json.NewEncoder(w).Encode(map[string]string{"error": msg})
			return
		}
		proxy.ServeHTTP(w, r)
	})
	// a folder on this PC: where the Chrome add-on is, or the data folder
	mux.HandleFunc("/app/folder", func(w http.ResponseWriter, r *http.Request) {
		if !uiRequest(r) {
			http.Error(w, "forbidden", 403)
			return
		}
		p := map[string]string{"addon": addonDir(), "data": userDir()}[r.URL.Query().Get("which")]
		if p == "" {
			http.Error(w, "unknown", 400)
			return
		}
		openURL(p)
		w.Write([]byte("ok"))
	})
	// pick the folder of an older Sin Tax, to bring its items and sales over
	mux.HandleFunc("/app/pickold", func(w http.ResponseWriter, r *http.Request) {
		if !uiRequest(r) {
			http.Error(w, "forbidden", 403)
			return
		}
		writeJSON(w, map[string]string{"dir": pickInstallFolder("Pick the folder of your old Sin Tax.", "")})
	})
}

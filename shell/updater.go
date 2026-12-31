package main

// Automatic updates from GitHub Releases.
//
// Every release has two files: Sin-Tax.exe and latest.json. latest.json says which version it is,
// where the exe is, its SHA-256 and size, and carries an Ed25519 signature made with the publisher's
// private key (kept on the publisher's PC by the release tool). The app only accepts a manifest whose
// signature checks out against the public key below, and only installs an exe whose size and hash
// match the signed manifest — so nobody else can push an update even if they get hold of the link.

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	updateRepo   = "excluesiive-cell/Sin-Tax"                     // GitHub "user/repo" that hosts the releases; OWNER/ = automatic updates are off
	updatePubKey = "9TK2P+et7nHIk7vdpH1VWfgQR5KHgp9sbz8qp7Gt4us=" // made when the repo exists
	versionTag   = "SINTAX-VERSION[" + appVersion + "]"           // the release tool reads the version from this
)

func updateFeed() string {
	return "https://github.com/" + updateRepo + "/releases/latest/download/latest.json"
}

type manifest struct {
	App     string `json:"app"`
	Version string `json:"version"`
	URL     string `json:"url"`
	SHA256  string `json:"sha256"`
	Size    int64  `json:"size"`
	Notes   string `json:"notes"`
	Sig     string `json:"sig"`
}

// signedText is exactly what the release tool signs.
func (m manifest) signedText() string {
	return strings.Join([]string{"SinTax", m.Version, strings.ToLower(m.SHA256), strconv.FormatInt(m.Size, 10), m.URL, m.Notes}, "\n")
}

var upd struct {
	sync.Mutex
	State    string // idle, checking, available, downloading, ready, error
	Latest   *manifest
	Got, Of  int64
	Err      string
	Checked  time.Time
	Disabled bool
}

// newer reports whether version a is higher than b ("4.10" > "4.9").
func newer(a, b string) bool {
	pa, pb := strings.Split(a, "."), strings.Split(b, ".")
	for i := 0; i < len(pa) || i < len(pb); i++ {
		var x, y int
		if i < len(pa) {
			x, _ = strconv.Atoi(pa[i])
		}
		if i < len(pb) {
			y, _ = strconv.Atoi(pb[i])
		}
		if x != y {
			return x > y
		}
	}
	return false
}

func verifyManifest(m *manifest) error {
	if m.App != "SinTax" || m.Version == "" || m.Size <= 0 || m.Size > 200<<20 || len(m.SHA256) != 64 {
		return errors.New("update info is incomplete")
	}
	if !strings.HasPrefix(m.URL, "https://github.com/"+updateRepo+"/releases/download/") {
		return errors.New("update points somewhere unexpected")
	}
	pub, _ := base64.StdEncoding.DecodeString(updatePubKey)
	sig, err := base64.StdEncoding.DecodeString(m.Sig)
	if err != nil || len(pub) != ed25519.PublicKeySize || !ed25519.Verify(pub, []byte(m.signedText()), sig) {
		return errors.New("update signature doesn't match — ignored")
	}
	return nil
}

func checkForUpdate() {
	if strings.HasPrefix(updateRepo, "OWNER/") {
		upd.Lock()
		upd.Disabled = true
		upd.Unlock()
		return
	}
	upd.Lock()
	if upd.State == "downloading" || upd.State == "ready" {
		upd.Unlock()
		return
	}
	upd.State, upd.Err = "checking", ""
	upd.Unlock()

	m, err := fetchManifest()
	upd.Lock()
	defer upd.Unlock()
	upd.Checked = time.Now()
	switch {
	case err != nil:
		upd.State, upd.Err = "error", err.Error()
	case newer(m.Version, appVersion):
		upd.State, upd.Latest = "available", m
	default:
		upd.State, upd.Latest = "idle", nil
	}
}

// latestManifestURL asks GitHub's API for the newest release and returns its latest.json link. The plain
// ".../releases/latest/download/latest.json" link is cached and can still hand out the previous release for a minute or
// more after a new one is published (seen with 10.77). Falls back to that link when the API can't be reached.
func latestManifestURL() string {
	cl := http.Client{Timeout: 10 * time.Second}
	req, _ := http.NewRequest("GET", "https://api.github.com/repos/"+updateRepo+"/releases/latest", nil)
	req.Header.Set("Accept", "application/vnd.github+json")
	req.Header.Set("User-Agent", "SinTax/"+appVersion)
	resp, err := cl.Do(req)
	if err != nil {
		return updateFeed()
	}
	defer resp.Body.Close()
	var rel struct {
		Assets []struct {
			Name string `json:"name"`
			URL  string `json:"browser_download_url"`
		} `json:"assets"`
	}
	if resp.StatusCode != 200 || json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&rel) != nil {
		return updateFeed()
	}
	for _, a := range rel.Assets {
		if a.Name == "latest.json" && strings.HasPrefix(a.URL, "https://github.com/"+updateRepo+"/releases/download/") {
			return a.URL
		}
	}
	return updateFeed()
}

func fetchManifest() (*manifest, error) {
	cl := http.Client{Timeout: 20 * time.Second}
	req, _ := http.NewRequest("GET", latestManifestURL(), nil)
	req.Header.Set("User-Agent", "SinTax/"+appVersion)
	resp, err := cl.Do(req)
	if err != nil {
		return nil, errors.New("couldn't reach the update server")
	}
	defer resp.Body.Close()
	if resp.StatusCode == 404 {
		return nil, errors.New("no release with latest.json found at github.com/" + updateRepo)
	}
	if resp.StatusCode != 200 {
		return nil, fmt.Errorf("update server answered %d", resp.StatusCode)
	}
	var m manifest
	if err := json.NewDecoder(io.LimitReader(resp.Body, 64<<10)).Decode(&m); err != nil {
		return nil, errors.New("update info couldn't be read")
	}
	if err := verifyManifest(&m); err != nil {
		return nil, err
	}
	return &m, nil
}

func updateLoop() {
	time.Sleep(15 * time.Second)
	for {
		checkForUpdate()
		time.Sleep(5 * time.Minute) // new releases reach everyone within about 5 minutes
	}
}

// installUpdate downloads the new exe next to the running one, checks it, swaps the files and restarts.
func installUpdate() {
	upd.Lock()
	m := upd.Latest
	if m == nil || upd.State == "downloading" || upd.State == "ready" {
		upd.Unlock()
		return
	}
	upd.State, upd.Got, upd.Of, upd.Err = "downloading", 0, m.Size, ""
	upd.Unlock()
	updLog("update: downloading v%s (%d bytes)", m.Version, m.Size)

	fail := func(msg string) {
		updLog("update: failed: %s", msg)
		upd.Lock()
		upd.State, upd.Err = "available", msg
		upd.Unlock()
	}
	self, err := os.Executable()
	if err != nil {
		fail("couldn't find the running app")
		return
	}
	self, _ = filepath.Abs(self)
	tmp := self + ".download"
	old := self + ".old"
	os.Remove(tmp)

	cl := http.Client{Timeout: 10 * time.Minute}
	req, _ := http.NewRequest("GET", m.URL, nil)
	req.Header.Set("User-Agent", "SinTax/"+appVersion)
	resp, err := cl.Do(req)
	if err != nil {
		fail("download failed — check your connection")
		return
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		fail(fmt.Sprintf("download failed (%d)", resp.StatusCode))
		return
	}
	f, err := os.Create(tmp)
	if err != nil {
		fail("couldn't save the update next to the app")
		return
	}
	h := sha256.New()
	buf := make([]byte, 64<<10)
	var got int64
	for {
		n, rerr := resp.Body.Read(buf)
		if n > 0 {
			got += int64(n)
			if got > m.Size {
				break
			}
			h.Write(buf[:n])
			if _, werr := f.Write(buf[:n]); werr != nil {
				f.Close()
				os.Remove(tmp)
				fail("couldn't save the update")
				return
			}
			upd.Lock()
			upd.Got = got
			upd.Unlock()
		}
		if rerr != nil {
			break
		}
	}
	f.Close()
	if got != m.Size || !strings.EqualFold(hex.EncodeToString(h.Sum(nil)), m.SHA256) {
		os.Remove(tmp)
		fail("the download didn't match the signed update — not installed")
		return
	}
	// Windows lets a running exe be renamed (not deleted): move this one aside, put the new one in its place.
	os.Remove(old)
	if err := os.Rename(self, old); err != nil {
		os.Remove(tmp)
		fail("couldn't replace the app file")
		return
	}
	if err := os.Rename(tmp, self); err != nil {
		os.Rename(old, self)
		os.Remove(tmp)
		fail("couldn't replace the app file")
		return
	}
	upd.Lock()
	upd.State = "ready"
	upd.Unlock()
	if strings.EqualFold(filepath.Clean(self), filepath.Clean(installedExe())) {
		go registerUninstall(self) // Settings → Apps shows the new version
	}
	updLog("update: v%s installed at %s, handing over", m.Version, self)
	handoffExe = self
	handoffReq.Store(true) // the window thread starts the new copy and steps aside
}

// cleanupAfterUpdate removes the previous exe left behind by an update.
func cleanupAfterUpdate() {
	if self, err := os.Executable(); err == nil {
		for i := 0; i < 20; i++ {
			if err := os.Remove(self + ".old"); err == nil || errors.Is(err, os.ErrNotExist) {
				break
			}
			time.Sleep(time.Second)
		}
		os.Remove(self + ".download")
	}
}

func uiRequest(r *http.Request) bool {
	if r.Method != "POST" || r.Header.Get("X-Sin-Tax") != "ui" {
		return false // custom header: other websites can't send it to this local server
	}
	o := r.Header.Get("Origin")
	return o == "" || o == "http://"+addr
}

func updateHandlers(mux *http.ServeMux) {
	mux.HandleFunc("/update/status", func(w http.ResponseWriter, r *http.Request) {
		upd.Lock()
		out := map[string]any{"current": appVersion, "state": upd.State, "got": upd.Got, "of": upd.Of, "error": upd.Err,
			"disabled": upd.Disabled, "checked": upd.Checked.Unix(), "tag": versionTag}
		if upd.Latest != nil {
			out["version"], out["notes"], out["size"] = upd.Latest.Version, upd.Latest.Notes, upd.Latest.Size
		}
		upd.Unlock()
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("Cache-Control", "no-store")
		json.NewEncoder(w).Encode(out)
	})
	mux.HandleFunc("/update/check", func(w http.ResponseWriter, r *http.Request) {
		if !uiRequest(r) {
			http.Error(w, "forbidden", 403)
			return
		}
		checkForUpdate()
		w.Write([]byte("ok"))
	})
	mux.HandleFunc("/update/install", func(w http.ResponseWriter, r *http.Request) {
		if !uiRequest(r) {
			http.Error(w, "forbidden", 403)
			return
		}
		safeGo("update", installUpdate)
		w.Write([]byte("ok"))
	})
}

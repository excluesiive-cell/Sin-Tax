// The release tool.   release key <file>   makes the signing key (never overwrites) and prints the public half
//                     release sign <key> <exe> <repo> <notes> <out folder>   makes Sin-Tax.exe and a signed latest.json
package main

import (
	"bytes"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
)

func must(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, "stopped:", err)
		os.Exit(1)
	}
}

func main() {
	a := os.Args[1:]
	switch {
	case len(a) == 2 && a[0] == "key":
		pub, priv, err := ed25519.GenerateKey(rand.Reader)
		must(err)
		f, err := os.OpenFile(a[1], os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
		must(err)
		_, err = f.WriteString(base64.StdEncoding.EncodeToString(priv.Seed()) + "\n")
		must(err)
		must(f.Close())
		fmt.Println(base64.StdEncoding.EncodeToString(pub))
	case len(a) == 6 && a[0] == "sign":
		raw, err := os.ReadFile(a[1])
		must(err)
		seed, err := base64.StdEncoding.DecodeString(strings.TrimSpace(string(raw)))
		must(err)
		if len(seed) != ed25519.SeedSize {
			must(fmt.Errorf("that isn't a Sin Tax signing key"))
		}
		priv := ed25519.NewKeyFromSeed(seed)
		pub := base64.StdEncoding.EncodeToString(priv.Public().(ed25519.PublicKey))
		exe, err := os.ReadFile(a[2])
		must(err)
		m := regexp.MustCompile(`SINTAX-VERSION\[([\d.]+)\]`).FindSubmatch(exe)
		if m == nil {
			must(fmt.Errorf("no version inside that exe"))
		}
		if !bytes.Contains(exe, []byte(pub)) || !bytes.Contains(exe, []byte(a[3])) {
			must(fmt.Errorf("that exe looks for updates with another key or in another place"))
		}
		v, notes := string(m[1]), a[4]
		sum := sha256.Sum256(exe)
		hash, size := hex.EncodeToString(sum[:]), int64(len(exe))
		link := "https://github.com/" + a[3] + "/releases/download/v" + v + "/Sin-Tax.exe"
		text := strings.Join([]string{"SinTax", v, hash, strconv.FormatInt(size, 10), link, notes}, "\n")
		out, err := json.MarshalIndent(map[string]any{"app": "SinTax", "version": v, "url": link, "sha256": hash, "size": size, "notes": notes,
			"sig": base64.StdEncoding.EncodeToString(ed25519.Sign(priv, []byte(text)))}, "", "  ")
		must(err)
		must(os.MkdirAll(a[5], 0o755))
		must(os.WriteFile(filepath.Join(a[5], "Sin-Tax.exe"), exe, 0o755))
		must(os.WriteFile(filepath.Join(a[5], "latest.json"), out, 0o644))
		fmt.Println("signed", v, size, "bytes")
	default:
		must(fmt.Errorf("see the top of tools/release/main.go"))
	}
}

package main

import (
	"archive/zip"
	"crypto/ed25519"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"flag"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"example.com/erp/wc-update/internal/wcu"
)

// The settings that are out name the keys A and B, and the published list is signed with A. The next release names B and a
// new C, and is signed with B: a planned change, or A is lost. Then the settings of the release no longer know A.
func TestAKeyIsReplaced(t *testing.T) {
	dir := t.TempDir()
	public, private, file := map[string]string{}, map[string]ed25519.PrivateKey{}, map[string]string{}
	for _, k := range []string{"A", "B", "C"} {
		pub, key, _ := ed25519.GenerateKey(nil)
		der, _ := x509.MarshalPKCS8PrivateKey(key)
		public[k], private[k], file[k] = base64.StdEncoding.EncodeToString(pub), key, filepath.Join(dir, k)
		os.WriteFile(file[k], pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: der}), 0o600)
	}
	settings := func(first, spare string) []byte {
		all := map[string]any{}
		if err := json.Unmarshal([]byte(settingsFor(public[first])), &all); err != nil {
			t.Fatal(err)
		}
		all["update_key_spare"] = public[spare]
		data, _ := json.Marshal(all)
		return data
	}
	pack := func(name string, settings []byte, engine string) string {
		path := filepath.Join(t.TempDir(), name)
		f, _ := os.Create(path)
		z := zip.NewWriter(f)
		for name, data := range map[string][]byte{"wc.exe": []byte("x"), "update.exe": []byte("x"), "config.json": settings, "libcef.dll": library(3, engine)} {
			w, _ := z.Create(name)
			w.Write(data)
		}
		z.Close()
		f.Close()
		return path
	}
	run := func(job func(*flag.FlagSet, []string) error, args ...string) error {
		old := os.Stdout
		os.Stdout, _ = os.Open(os.DevNull)
		defer func() { os.Stdout = old }()
		return job(flag.NewFlagSet("x", flag.ContinueOnError), args)
	}
	const good, flawed, lock = "999.0.0.1", "156.0.8078.149", "../../../app/cef.lock.json"
	out := settings("A", "B")
	outFile := filepath.Join(dir, "config.json")
	os.WriteFile(outFile, out, 0o600)
	onPC, err := wcu.ParseConfig(out)
	if err != nil {
		t.Fatal(err)
	}
	next := pack("wc-1.3.0.zip", settings("B", "C"), good)

	for _, c := range []struct {
		what, engine string
		paused       bool
		below        string // in the list of the new version
	}{
		{"the engine is good", good, false, "1.1.0"},
		{"the engine is too old", flawed, false, "1.1.0"},
		{"paused", good, true, "1.3.0"},
		{"paused, and the engine is too old", flawed, true, "1.3.0"},
	} {
		published := pack("wc-1.2.0.zip", out, c.engine)
		p, _, err := describe(published)
		if err != nil {
			t.Fatal(err)
		}
		now := time.Now().UTC().Truncate(time.Second)
		l := wcu.List{V: 1, Product: onPC.Product, Channel: onPC.Channel, Serial: now.Unix() - 9, Version: "1.2.0", Issued: now.AddDate(0, 0, -70),
			Expires: now.AddDate(0, 0, -10), Paused: c.paused, PausedBelow: "1.1.0", Package: p} // its date may be over, too
		data, _ := wcu.SignList(l, private["A"])
		last := filepath.Join(t.TempDir(), "updates.list")
		os.WriteFile(last, data, 0o600)

		release := func(more ...string) error {
			to := t.TempDir()
			err := run(sign, append([]string{"--package", next, "--key", file["B"], "--engine", lock, "--out", to}, more...)...)
			if err != nil {
				if left, _ := os.ReadDir(to); len(left) > 0 {
					t.Errorf("%s: refused, and files are left", c.what)
				}
				return err
			}
			data, _ := os.ReadFile(filepath.Join(to, "updates.list"))
			if got, err := wcu.ReadList(data, onPC, time.Now()); err != nil || got.Paused || got.PausedBelow != c.below || got.Serial <= l.Serial {
				t.Errorf("%s: a PC with the old settings reads %+v %v", c.what, got, err)
			}
			return nil
		}
		if release("--last", last) == nil {
			t.Errorf("%s: a list signed with a key nobody named is taken", c.what)
		}

		// One way: sign the published version again with the key that stays.
		to := t.TempDir()
		again := run(sign, "--package", published, "--key", file["B"], "--engine", lock, "--out", to, "--last", last)
		if (again == nil) != (c.engine == good && !c.paused) {
			t.Errorf("%s: signed again: %v", c.what, again)
		}
		if c.paused {
			again = run(pause, "--list", last, "--config", outFile, "--key", file["B"], "--out", to)
		}
		if again == nil {
			if err := release("--last", filepath.Join(to, "updates.list")); err != nil {
				t.Errorf("%s: after the list signed again: %v", c.what, err)
			}
		} else if c.paused {
			t.Errorf("%s: paused again: %v", c.what, again)
		}

		// The other, which always works: name the old key, for the last list only.
		if err := release("--last", last, "--last-key", public["A"]); err != nil {
			t.Errorf("%s: with the old key named: %v", c.what, err)
		}
		for what, wrong := range map[string][]string{
			"another key":       {"--last", last, "--last-key", public["C"]},
			"no key":            {"--last", last, "--last-key", "AAAA"},
			"without a list":    {"--last-key", public["A"]},
			"the first list":    {"--first", "--last-key", public["A"]},
			"the old key signs": {"--last", last, "--last-key", public["A"], "--key", file["A"]},
		} {
			if release(wrong...) == nil {
				t.Errorf("%s: %s is taken", c.what, what)
			}
		}

		// A is stolen, and the "published" list comes from the thief: newer, or an old one, and without a pause.
		for what, serial := range map[string]int64{"a newer list": l.Serial + 1, "an older list": l.Serial - 1, "the same serial": l.Serial} {
			forged := l
			forged.Serial, forged.Paused, forged.PausedBelow = serial, false, ""
			fake, _ := wcu.SignList(forged, private["A"])
			theirs, to := filepath.Join(t.TempDir(), "updates.list"), t.TempDir()
			os.WriteFile(theirs, fake, 0o600)
			own := filepath.Join(to, "updates.list")
			args := []string{"--package", next, "--key", file["B"], "--engine", lock, "--out", to, "--last-key", public["A"]}
			for name, ours := range map[string][]byte{"our copy": data, "a damaged copy": []byte("x")} {
				os.WriteFile(own, ours, 0o600)
				if run(sign, append(args, "--last", theirs)...) == nil {
					t.Errorf("%s: %s is taken beside %s", c.what, what, name)
				}
				if now, _ := os.ReadFile(own); string(now) != string(ours) {
					t.Errorf("%s: refused, and %s is changed", c.what, name)
				}
			}
			if err := run(sign, append(args, "--last", theirs, "--last-differs")...); err != nil {
				t.Errorf("%s: %s, as told: %v", c.what, what, err)
			}
			os.WriteFile(own, data, 0o600)
			if err := run(sign, append(args, "--last", last)...); err != nil {
				t.Errorf("%s: the same list as our copy: %v", c.what, err)
			}
			os.WriteFile(own, data, 0o600)
			if err := run(sign, args...); err != nil {
				t.Errorf("%s: our copy itself: %v", c.what, err)
			}
		}
	}

	// The spare is lost or replaced: the first key stays, and nothing is needed.
	published := pack("wc-1.2.0.zip", out, good)
	to := t.TempDir()
	if err := run(sign, "--package", published, "--key", file["A"], "--engine", lock, "--out", to, "--first", "--paused-below", "1.1.0"); err != nil {
		t.Fatal(err)
	}
	if err := run(sign, "--package", pack("wc-1.3.0.zip", settings("A", "C"), good), "--key", file["A"], "--engine", lock, "--out", to); err != nil {
		t.Error("another spare:", err)
	}
}

func settingsFor(key string) string {
	return strings.Replace(strings.Replace(release, "KEY", key, 1), "%s", "", 1)
}

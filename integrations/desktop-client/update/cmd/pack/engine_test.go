package main

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"flag"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"example.com/erp/wc-update/internal/wcu"
)

func library(before int, versions ...string) []byte {
	b := make([]byte, before)
	for _, v := range versions {
		for _, c := range []byte("0+chromium-" + v) {
			b = append(b, c, 0)
		}
		b = append(b, 0, 0, 1, 1)
	}
	return b
}

func TestTheEngineSaysItsVersion(t *testing.T) {
	const v = "156.0.8078.159"
	for _, before := range []int{0, 1, 7, 1<<20 - 200, 1<<20 - 128, 1<<20 - 60, 1<<20 - 21, 1 << 20, 2<<20 - 150} { // across two pieces too
		if got, err := engineVersion(bytes.NewReader(library(before, v))); got != v || err != nil {
			t.Errorf("after %d bytes: %q %v", before, got, err)
		}
	}
	if got, _ := engineVersion(bytes.NewReader(library(5, v, "156.0.8078.149", v))); got != "156.0.8078.149" {
		t.Errorf("not the oldest: %s", got)
	}
	for _, data := range [][]byte{nil, []byte("chromium-" + v), library(0, "156.0"), library(0, "x")} {
		if got, err := engineVersion(bytes.NewReader(data)); err == nil {
			t.Errorf("%q out of nothing", got)
		}
	}
}

func TestAReleaseNeedsANewEnoughEngine(t *testing.T) {
	const lock = "../../../app/cef.lock.json"
	var pin struct {
		Min string `json:"chromium_min"`
	}
	data, _ := os.ReadFile(lock)
	if json.Unmarshal(data, &pin) != nil || wcu.Compare(pin.Min, "156.0.8078.159") < 0 {
		t.Fatalf("chromium_min in cef.lock.json is %q", pin.Min)
	}
	bad := filepath.Join(t.TempDir(), "lock.json")
	os.WriteFile(bad, []byte(`{"version":"x"}`), 0o600)
	for _, c := range []struct {
		have, lock string
		trial, ok  bool
	}{
		{pin.Min, lock, false, true},
		{"999.0.1.2", lock, false, true},
		{"156.0.8078.149", lock, false, false},
		{"99.0.9999.999", lock, false, false}, // by number, not by letter
		{"", lock, false, false},
		{"156.0.8078.149", lock, true, true},
		{pin.Min, bad, false, false},
		{pin.Min, bad + "x", false, false},
	} {
		if err := checkEngine(bytes.NewReader(library(9, c.have)), c.lock, c.trial); (err == nil) != c.ok {
			t.Errorf("%+v: %v", c, err)
		}
	}
}

const release = `{"product":"stand-in","name":"Stand-in","publisher":"Test","update_url":"https://updates.example.com/wc/updates.list",
"update_key":"KEY","desk":"https://erp.example.com/app","approval_url":"https://erp.example.com/api/method/x.y",
"sign_in_site":"https://erp.example.com","hosts":["erp.example.com:443=100.64.0.1:443"]%s}`

func TestChannels(t *testing.T) {
	c := wcu.Config{UpdateURL: "https://updates.example.com/wc/updates.list", Channel: "stable"}
	if got, err := forChannel([]byte("{}"), c, false); string(got) != "{}" || err != nil {
		t.Error("a release's settings are changed")
	}
	got, err := forChannel([]byte("\ufeff"+`{"desk":"x","UPDATE_CHANNEL":"stable","update_channel":"stable","Update_URL":"y"}`), c, true)
	all := map[string]string{}
	if json.Unmarshal(got, &all); err != nil || len(all) != 3 || all["update_channel"] != "trial" || all["desk"] != "x" ||
		all["update_url"] != "https://updates.example.com/wc/updates-trial.list" {
		t.Errorf("%s %v", got, err)
	}
	c.Channel = "trial"
	if _, err := forChannel([]byte("{}"), c, false); err == nil {
		t.Error("a release on the trial's channel")
	}
}

// Signing looks again: a package that was built long ago, or elsewhere, is not signed because it is there.
func TestSigningLooksAgain(t *testing.T) {
	dir, out := t.TempDir(), t.TempDir()
	run := func(job func(*flag.FlagSet, []string) error, args ...string) (string, error) {
		r, w, _ := os.Pipe()
		old := os.Stdout
		os.Stdout = w
		err := job(flag.NewFlagSet("x", flag.ContinueOnError), args)
		os.Stdout = old
		w.Close()
		said, _ := io.ReadAll(r)
		return string(said), err
	}
	said, err := run(keygen, "--out", dir)
	if err != nil {
		t.Fatal(err)
	}
	public := regexp.MustCompile(`"([^"]+)"\s*$`).FindStringSubmatch(said)[1]
	pack := func(name, channel, engine string) string {
		path := filepath.Join(dir, name)
		file, _ := os.Create(path)
		z := zip.NewWriter(file)
		conf := strings.Replace(strings.Replace(release, "KEY", public, 1), "%s", channel, 1)
		for name, data := range map[string][]byte{"wc.exe": []byte("x"), "update.exe": []byte("x"), "config.json": []byte(conf), "libcef.dll": library(3, engine)} {
			w, _ := z.Create(name)
			w.Write(data)
		}
		z.Close()
		file.Close()
		return path
	}
	const good, old, trial = "999.0.0.1", "156.0.8078.149", `,"update_channel":"trial"`
	for _, c := range []struct {
		name, channel, engine string
		more                  []string
		ok                    bool
	}{
		{"wc-1.0.0.zip", "", good, nil, true},
		{"wc-1.0.1.zip", "", old, nil, false},
		{"wc-1.0.2.zip", "", old, []string{"--trial"}, false}, // a release does not become a trial at the signature
		{"wc-trial-1.0.3.zip", "", good, []string{"--trial"}, false},
		{"wc-trial-1.0.4.zip", trial, good, nil, false}, // nor a trial a release
		{"wc-1.0.5.zip", trial, good, nil, false},
		{"wc-1.0.6.zip", trial, good, []string{"--trial"}, false},
		{"wc-trial-1.0.7.zip", trial, old, []string{"--trial"}, true},
	} {
		args := append([]string{"--package", pack(c.name, c.channel, c.engine), "--key", filepath.Join(dir, "wc-update.pem"),
			"--out", out, "--engine", "../../../app/cef.lock.json"}, c.more...)
		if _, err := os.Stat(filepath.Join(out, listName(len(c.more) > 0))); err != nil {
			if _, err := run(sign, args...); err == nil {
				t.Errorf("%s: signed without the last list, and without a word that there is none", c.name)
			}
			args = append(args, "--first")
		}
		if _, err := run(sign, args...); (err == nil) != c.ok {
			t.Errorf("%s: %v", c.name, err)
		}
	}
	if _, err := run(sign, "--package", filepath.Join(dir, "wc-1.0.0.zip"), "--key", filepath.Join(dir, "wc-update.pem"), "--out", out); err == nil {
		t.Error("signed without a look at the engine")
	}
	// The version that is out has too old an engine by now: it cannot be signed again, but it can be paused.
	conf := filepath.Join(dir, "config.json")
	os.WriteFile(conf, []byte(strings.Replace(strings.Replace(release, "KEY", public, 1), "%s", "", 1)), 0o600)
	c, _ := wcu.ParseConfig([]byte(strings.Replace(strings.Replace(release, "KEY", public, 1), "%s", "", 1)))
	key, _ := readKey(filepath.Join(dir, "wc-update.pem"))
	published := filepath.Join(out, "updates.list")
	data, _ := os.ReadFile(published)
	before, err := wcu.ReadKept(data, c)
	if err != nil || before.Paused {
		t.Fatal("no list to begin with", err)
	}
	was := before
	was.Issued, was.Expires, was.TooOldAfter = was.Issued.AddDate(0, 0, -90), was.Issued.AddDate(0, 0, -30), "2027-01-31"
	data, _ = wcu.SignList(was, key) // even past its date
	os.WriteFile(published, data, 0o600)
	keyArgs := []string{"--key", filepath.Join(dir, "wc-update.pem"), "--config", conf, "--out", out}
	if _, err := run(pause, append(keyArgs, "--list", published)...); err != nil {
		t.Fatal(err)
	}
	data, _ = os.ReadFile(published)
	l, err := wcu.ReadList(data, c, time.Now())
	if err != nil || !l.Paused || l.Serial <= was.Serial || l.Package != was.Package || l.Version != was.Version || l.TooOldAfter != was.TooOldAfter ||
		time.Until(l.Expires) < 59*24*time.Hour {
		t.Errorf("%+v %v", l, err)
	}
	for what, args := range map[string][]string{
		"the trial's list":      {"--list", filepath.Join(out, "updates-trial.list")},
		"the release's as such": {"--list", published, "--trial"},
		"no list of ours":       {"--list", conf},
		"400 days":              {"--list", published, "--expires-days", "400"},
	} {
		if _, err := run(pause, append(append([]string{}, keyArgs...), args...)...); err == nil {
			t.Errorf("%s is taken", what)
		}
	}
	if _, err := run(pause, append(keyArgs, "--list", filepath.Join(out, "updates-trial.list"), "--trial")...); err != nil {
		t.Error("a trial's pause:", err)
	}
	again := []string{"--package", filepath.Join(dir, "wc-1.0.0.zip"), "--key", filepath.Join(dir, "wc-update.pem"),
		"--engine", "../../../app/cef.lock.json"}
	if _, err := run(sign, append(again, "--out", out)...); err == nil {
		t.Error("the paused version is free again without a word")
	}
	// The fix, and a version after it, each made in a folder of its own.
	dirs := []string{t.TempDir(), t.TempDir(), t.TempDir()}
	lastOne := published
	for i, version := range []string{"1.1.0", "1.2.0"} {
		args := []string{"--package", pack("wc-"+version+".zip", "", good), "--key", filepath.Join(dir, "wc-update.pem"),
			"--engine", "../../../app/cef.lock.json", "--out", dirs[i]}
		if _, err := run(sign, args...); err == nil {
			t.Error(version, "signed without the last list")
		}
		for what, wrong := range map[string]string{"the trial's list": filepath.Join(out, "updates-trial.list"), "no list": conf} {
			if _, err := run(sign, append(args, "--last", wrong)...); err == nil {
				t.Error(version, "signed after", what)
			}
		}
		if _, err := run(sign, append(args, "--last", lastOne, "--serial", "5")...); err == nil {
			t.Error(version, "signed with a lower serial")
		}
		said, err := run(sign, append(args, "--last", lastOne)...)
		if err != nil {
			t.Fatal(version, err)
		}
		lastOne = filepath.Join(dirs[i], "updates.list")
		data, _ = os.ReadFile(lastOne)
		if l, err := wcu.ReadList(data, c, time.Now()); err != nil || l.Paused || l.PausedBelow != "1.1.0" || !strings.Contains(said, "older than 1.1.0") {
			t.Errorf("%s: %+v %v %s", version, l, err, said)
		}
	}
	// A pause keeps it too.
	if _, err := run(pause, "--key", filepath.Join(dir, "wc-update.pem"), "--config", conf, "--out", dirs[2], "--list", lastOne); err != nil {
		t.Fatal(err)
	}
	data, _ = os.ReadFile(filepath.Join(dirs[2], "updates.list"))
	if l, err := wcu.ReadList(data, c, time.Now()); err != nil || !l.Paused || l.PausedBelow != "1.1.0" {
		t.Errorf("%+v %v", l, err)
	}
	if _, err := run(sign, append(again, "--out", out, "--false-alarm")...); err != nil {
		t.Fatal(err)
	}
	data, _ = os.ReadFile(published)
	if l, err := wcu.ReadList(data, c, time.Now()); err != nil || l.Paused || l.PausedBelow != "" {
		t.Errorf("a false alarm: %+v %v", l, err)
	}
	made, _ := os.ReadDir(out)
	var names []string
	for _, e := range made {
		names = append(names, e.Name())
	}
	if got := strings.Join(names, " "); got != "setup-1.0.0.exe setup-trial-1.0.7.exe updates-trial.list updates.list" {
		t.Error(got)
	}
}

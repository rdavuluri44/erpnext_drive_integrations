package main

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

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
		if _, err := checkEngine(bytes.NewReader(library(9, c.have)), c.lock, c.trial); (err == nil) != c.ok {
			t.Errorf("%+v: %v", c, err)
		}
	}
}

const release = `{"product":"stand-in","name":"Stand-in","publisher":"Test","update_url":"https://updates.example.com/wc/updates.list",
"trusted_phones":PHONES,"desk":"https://erp.example.com/app","approval_url":"https://erp.example.com/api/method/x.y",
"sign_in_site":"https://erp.example.com","hosts":["erp.example.com:443=100.64.0.1:443"]%s}`

func TestChannels(t *testing.T) {
	phones := filepath.Join(t.TempDir(), "phones.json")
	os.WriteFile(phones, []byte(`"ours"`), 0o600)
	c := wcu.Config{UpdateURL: "https://updates.example.com/wc/updates.list", Channel: "stable"}
	if got, err := forChannel([]byte("{}"), c, false, ""); string(got) != "{}" || err != nil {
		t.Error("a release's settings are changed")
	}
	got, err := forChannel([]byte("\ufeff"+`{"desk":"x","UPDATE_CHANNEL":"stable","update_channel":"stable","Update_URL":"y","Trusted_phones":"z"}`), c, true, phones)
	all := map[string]string{}
	if json.Unmarshal(got, &all); err != nil || len(all) != 4 || all["trusted_phones"] != "ours" || all["update_channel"] != "trial" || all["desk"] != "x" ||
		all["update_url"] != "https://updates.example.com/wc/updates-trial.list" {
		t.Errorf("%s %v", got, err)
	}
	if _, err := forChannel([]byte("{}"), c, true, ""); err == nil {
		t.Error("a trial with the release's phones")
	}
	if _, err := forChannel([]byte("{}"), c, false, phones); err == nil {
		t.Error("a release with the trial's phones")
	}
	c.Channel = "trial"
	if _, err := forChannel([]byte("{}"), c, false, ""); err == nil {
		t.Error("a release on the trial's channel")
	}
}

func settingsFor(t *testing.T, c wcu.Phones) string {
	data, _ := json.Marshal(c)
	return strings.Replace(strings.Replace(release, "PHONES", string(data), 1), "%s", "", 1)
}

// The setup file is whole for a PC, says nothing of an approval, and is refused when a byte of it changed.
func TestTheSetupFile(t *testing.T) {
	c, err := wcu.ParseConfig([]byte(settingsFor(t, wcu.TrustedPhones("stand-in", "stable", 1, wcu.NewPhone()))))
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	pack := filepath.Join(dir, "wc-1.0.0.zip")
	file, _ := os.Create(pack)
	z := zip.NewWriter(file)
	conf := settingsFor(t, c.Phones)
	for name, data := range map[string]string{"wc.exe": "x", "update.exe": "the program", "config.json": conf} {
		w, _ := z.Create(name)
		w.Write([]byte(data))
	}
	z.Close()
	file.Close()
	program := filepath.Join(dir, "update.exe")
	os.WriteFile(program, []byte("the program"), 0o600)
	p, _, err := describe(pack)
	if err != nil {
		t.Fatal(err)
	}
	setup := filepath.Join(dir, "setup.exe")
	if err := makeSetup(setup, program, pack, c, "1.0.0", p); err != nil {
		t.Fatal(err)
	}
	data, _ := os.ReadFile(setup)
	for _, at := range []int{len("the program") + 40, len(data) - 60} {
		bad := bytes.Clone(data)
		bad[at] ^= 1
		os.WriteFile(setup, bad, 0o600)
		if checkSetup(setup) == nil {
			t.Errorf("a changed byte at %d is not seen", at)
		}
	}
	other := p
	other.SHA256 = strings.Repeat("0", 64)
	if makeSetup(setup, program, pack, c, "1.0.0", other) == nil {
		t.Error("a list that names another package")
	}
}

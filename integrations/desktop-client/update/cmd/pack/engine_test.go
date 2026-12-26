package main

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"example.com/erp/wc-update/internal/pe"
	"example.com/erp/wc-update/internal/wcu"
)

const pinned = "156.0.8078.159"

// program is what stands around the versions in a real Electron.
func program(chromium ...string) []byte {
	b := []byte("Chrome/%s\x00Chrome/\x00.0.0.0\x00Electron/\x00")
	for _, v := range chromium {
		b = append(b, "Enabled\x00Chrome/"+v+" Electron/45.8.2\x00"...)
	}
	return b
}

func TestTheEngineSaysItsVersion(t *testing.T) {
	if e, c, err := engineVersion(program(pinned)); e != "45.8.2" || c != pinned || err != nil {
		t.Errorf("%q %q %v", e, c, err)
	}
	if _, got, _ := engineVersion(program(pinned, "156.0.8078.149", pinned)); got != "156.0.8078.149" {
		t.Errorf("not the oldest: %s", got)
	}
	for _, data := range [][]byte{nil, program(), program("156.0"), program("x"), []byte("Chrome/" + pinned), []byte("Electron/45.8.2")} {
		if e, c, err := engineVersion(data); err == nil {
			t.Errorf("%q %q out of nothing", e, c)
		}
	}
}

func TestAReleaseNeedsANewEnoughEngine(t *testing.T) {
	lock, bad := filepath.Join(t.TempDir(), "electron.lock.json"), filepath.Join(t.TempDir(), "lock.json")
	os.WriteFile(lock, []byte(`{"version":"45.8.2","chromium_min":"`+pinned+`"}`), 0o600)
	os.WriteFile(bad, []byte(`{"version":"x"}`), 0o600)
	for _, c := range []struct {
		have, lock string
		trial      bool
		want       string
	}{
		{pinned, lock, false, "45.8.2/" + pinned},
		{"999.0.1.2", lock, false, "45.8.2/999.0.1.2"},
		{"156.0.8078.149", lock, false, ""},
		{"99.0.9999.999", lock, false, ""}, // by number, not by letter
		{"", lock, false, ""},
		{"156.0.8078.149", lock, true, "45.8.2/156.0.8078.149"},
		{"", lock, true, "unknown"},
		{pinned, bad, false, ""},
		{pinned, bad + "x", false, ""},
	} {
		if got, err := checkEngine(program(c.have), c.lock, c.trial); got != c.want || (err == nil) != (c.want != "") {
			t.Errorf("%+v: %q %v", c, got, err)
		}
	}
}

// The real lock file: chromium_min never goes back.
func TestTheLockFile(t *testing.T) {
	data, err := os.ReadFile("../../../app/electron.lock.json")
	if os.IsNotExist(err) {
		t.Skip("app/electron.lock.json is not on this branch yet: it comes with the app")
	}
	var pin struct{ Version, Chromium string }
	var least struct {
		Min string `json:"chromium_min"`
	}
	if errors.Join(json.Unmarshal(data, &pin), json.Unmarshal(data, &least)) != nil || wcu.Compare(least.Min, pinned) < 0 || wcu.Compare(pin.Chromium, least.Min) < 0 {
		t.Errorf("electron.lock.json: %+v %+v", pin, least)
	}
}

func TestTheAppsFolder(t *testing.T) {
	whole := func(more ...string) map[string]string {
		m := map[string]string{}
		for _, n := range append([]string{"wc.exe", "resources/app.asar", "pages/start.html", "pages/logo.svg", "resources.pak", "locales/en-US.pak", "ffmpeg.dll"}, more...) {
			m[n] = n
		}
		return m
	}
	if err := checkApp(whole()); err != nil {
		t.Error(err)
	}
	for _, name := range []string{"wc.exe", "resources/app.asar", "pages/start.html", "pages/logo.svg"} {
		files := whole()
		delete(files, name)
		if checkApp(files) == nil {
			t.Errorf("without %s", name)
		}
	}
	for _, name := range []string{"libcef.dll", "wc.dll", "electron.exe", "Electron.exe", "resources/default_app.asar", "resources/app/main.js", "wc.exe.pdb", "resources/main.js.map"} {
		if checkApp(whole(name)) == nil {
			t.Errorf("with %s", name)
		}
	}
}

// A stand-in for Electron, made as the app's build makes the real one, keeps its switches and its fingerprint of app.asar
// when our names are written into it; and every way in which they can be wrong is refused.
func TestTheProgramIsClosed(t *testing.T) {
	dir := t.TempDir()
	run := func(args ...string) {
		if out, err := exec.Command("go", args...).CombinedOutput(); err != nil {
			t.Fatalf("%v %s", err, out)
		}
	}
	raw, out := filepath.Join(dir, "electron.exe"), filepath.Join(dir, "app")
	run("build", "-ldflags", "-H=windowsgui -X 'main.engine=Chrome/"+pinned+" Electron/45.8.2 '", "-o", raw, "../standin")
	run("run", "../testapp", "--exe", raw, "--out", out)
	exe, asar := filepath.Join(out, "wc.exe"), filepath.Join(out, "resources", "app.asar")
	c := wcu.Config{Name: "ERP Desktop", Publisher: "Example Publisher Ltd."}
	if err := errors.Join(property(exe, c, "1.2.3"), checkProgram(exe, asar)); err != nil {
		t.Fatal(err)
	}
	data, _ := os.ReadFile(exe)
	if e, v, err := engineVersion(data); e != "45.8.2" || v != pinned || err != nil {
		t.Error(e, v, err)
	}
	untouched, _ := os.ReadFile(raw)
	if pe.CheckFuses(untouched) == nil {
		t.Error("the fuses as Electron is delivered are taken")
	}
	at := bytes.Index(data, []byte("dL7pKGdnNz796PbbjQWNKmHXBZaB9tsX")) + 34
	for i := range 6 {
		for _, to := range []byte{data[at+i] ^ 1, 'r'} { // the other way, and removed
			bad := bytes.Clone(data)
			bad[at+i] = to
			if pe.CheckFuses(bad) == nil {
				t.Errorf("fuse %d is %q", i, to)
			}
		}
	}
	if pe.CheckFuses(append(bytes.Clone(data), data[at-34:at+9]...)) == nil {
		t.Error("two sets of fuses")
	}
	if pe.CheckSeal(raw, asar) == nil {
		t.Error("a program without a fingerprint")
	}
	other, _ := os.ReadFile(asar)
	os.WriteFile(asar, bytes.Replace(other, []byte("files"), []byte("filez"), 1), 0o600)
	if checkProgram(exe, asar) == nil {
		t.Error("another app.asar")
	}
	os.WriteFile(asar, []byte("no asar at all, only text"), 0o600)
	if checkProgram(exe, asar) == nil {
		t.Error("no asar")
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

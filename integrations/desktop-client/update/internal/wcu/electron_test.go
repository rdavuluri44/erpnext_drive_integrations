package wcu

import (
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"
)

// Electron's helpers are the same wc.exe as the app. Real programs (this test's own file under that name), no window.
func TestHelpers(t *testing.T) {
	dir := t.TempDir()
	data, err := os.ReadFile(os.Args[0])
	if err != nil {
		t.Fatal(err)
	}
	folder := filepath.Join(dir, "versions", "1.0.0")
	os.MkdirAll(folder, 0o700)
	for _, name := range []string{"wc.exe", "wc-node.exe"} {
		if err := os.WriteFile(filepath.Join(folder, name), data, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	start := func(name string, args ...string) {
		c := exec.Command(filepath.Join(folder, name), args...)
		c.Env = append(os.Environ(), "WC_SLEEP=1")
		if err := c.Start(); err != nil {
			t.Fatal(err)
		}
		go c.Wait()
		t.Cleanup(func() { c.Process.Kill() })
	}
	h, versions := Windows{}, filepath.Join(dir, "versions")
	start("wc.exe", "--type=gpu-process", "--user-data-dir=C:\\a b\\c")
	start("wc.exe", "--no-sandbox", `--type=renderer`)
	start("wc-node.exe")
	if n, all := h.Running(versions), len(programsFrom(versions)); n != 0 || all != 3 {
		t.Errorf("what an app left behind: %d of %d count as the app", n, all)
	}
	start("wc.exe", "--autostart", "a --type=b", "type=c") // words, but not that one
	start("wc.exe")
	if n := h.Running(versions); n != 2 {
		t.Errorf("%d apps, not 2", n)
	}
	if n := h.Running(filepath.Join(dir, "versions", "1.0")); n != 0 {
		t.Error("another version's folder")
	}
	begin := time.Now()
	if !h.Stop(versions, 300*time.Millisecond) || len(programsFrom(versions)) != 0 {
		t.Error("something still runs")
	}
	if d := time.Since(begin); d < 300*time.Millisecond || d > 20*time.Second {
		t.Error("the time to end by itself:", d)
	}
	if err := os.RemoveAll(folder); err != nil {
		t.Error("a file is still held:", err)
	}
}

// An app that crashed leaves helpers and a node. The next start ends them before it switches, not while the app runs.
func TestAWaitingUpdateEndsWhatWasLeft(t *testing.T) {
	w := installed(t)
	stopped := filepath.Join(w.dir, "stopped")
	w.publish("1.1.0", "good")
	w.must("check")
	w.appRuns()
	os.Remove(stopped)
	w.must("launch")
	if _, err := os.Stat(stopped); err == nil || w.current().Current != "1.0.0" {
		t.Fatal("a second click ended the running app")
	}
	os.Remove(filepath.Join(w.dir, "runs"))
	w.must("launch")
	if grace, err := os.ReadFile(stopped); err != nil || string(grace) != "3s" || w.current().Current != "1.1.0" {
		t.Fatalf("switched beside what was left, or without time to end: %s", grace)
	}
	os.Remove(stopped)
	w.must("launch")
	if _, err := os.Stat(stopped); err == nil {
		t.Error("an ordinary start ends something")
	}
}

// From the last version with CEF to Electron: another set of files, nothing of the one in the other's folder, the old one
// kept as the way back, and gone with the version after that.
func TestFromCEFToElectron(t *testing.T) {
	w := installed(t)
	old := w.contentsOf("1.1.0", "good")
	old["wc.dll"], old["libcef.dll"], old["chrome_elf.dll"] = "ours", "a big one", "x"
	pack := zipOf(t, old)
	w.offer(w.list("1.1.0", pack), pack)
	w.must("check", "launch")
	electron := func(v, app string) {
		files := w.contentsOf(v, app)
		files["resources/app.asar"], files["ffmpeg.dll"], files["resources.pak"] = "asar "+v, "x", "y"
		pack := zipOf(t, files)
		w.offer(w.list(v, pack), pack)
		w.must("check", "launch")
	}
	there := func(v, name string) bool {
		_, err := os.Stat(filepath.Join(w.store.version(v), name))
		return err == nil
	}
	electron("2.0.0", "bad")
	if p := w.current(); p.Current != "1.1.0" || !there("1.1.0", "libcef.dll") {
		t.Fatalf("no way back: %+v", p)
	}
	electron("2.0.1", "good")
	if p := w.current(); p != (pointer{Current: "2.0.1", Previous: "1.1.0"}) || there("2.0.1", "libcef.dll") || there("2.0.1", "wc.dll") || !there("2.0.1", "resources/app.asar") {
		t.Fatalf("%+v", p)
	}
	w.must("check")
	if got := w.store.versions(); len(got) != 2 {
		t.Errorf("the one that did not come up stays: %v", got)
	}
	electron("2.0.2", "good")
	w.must("check")
	if got := w.store.versions(); len(got) != 2 || there("1.1.0", "libcef.dll") {
		t.Errorf("CEF's files stay: %v", got)
	}
}

// A changed byte in any of Electron's files keeps the version from being switched on.
func TestEveryFileIsReadBeforeTheSwitch(t *testing.T) {
	names := []string{"wc.exe", "resources/app.asar", "ffmpeg.dll", "locales/en-US.pak", "wc-node.exe"}
	for _, name := range names {
		w := installed(t)
		files := w.contentsOf("1.1.0", "good")
		files["resources/app.asar"], files["ffmpeg.dll"], files["wc-node.exe"] = "asar", "x", "node"
		pack := zipOf(t, files)
		w.offer(w.list("1.1.0", pack), pack)
		w.must("check")
		path := filepath.Join(w.store.version("1.1.0"), filepath.FromSlash(name))
		data, _ := os.ReadFile(path)
		data[len(data)-1] ^= 1
		os.WriteFile(path, data, 0o600)
		code(t, name, do(w.store, w.fetch, "apply"), "version_damaged")
		if w.current().Current != "1.0.0" {
			t.Errorf("%s: switched", name)
		}
	}
}

// The end of a pause that was a false alarm: the paused version goes on, one that is older stays paused, and no old list
// changes either.
func TestAFalseAlarm(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check", "launch")
	before := w.say("1.1.0", false, "1.1.0") // 1.0.0 has a flaw
	pack := zipOf(t, w.contentsOf("1.1.0", "good"))
	w.must("check")
	w.say("1.1.0", true, "1.1.0")
	w.must("check")
	if !w.has(pausedIn) {
		t.Fatal("not paused")
	}
	w.offer(before, pack)
	code(t, "the list from before the pause", do(w.store, w.fetch, "check"), "list_serial")
	if !w.has(pausedIn) {
		t.Fatal("an old list ended the pause")
	}
	w.say("1.1.0", false, "1.1.0") // the false alarm: what the ERP publishes
	w.must("check")
	if st := w.store.state(); w.has(pausedIn) || st.pausedFor("1.1.0") || !st.pausedFor("1.0.0") {
		t.Fatalf("after the false alarm: %+v", st)
	}
	w.offer(before, pack)
	code(t, "an old list after it", do(w.store, w.fetch, "check"), "list_serial")
}

// A PC that was still on the version before when a false alarm was paused: nothing is wrong with what it runs, so it goes on
// when the pause ends, also when the version that is out does not start there.
func TestAFalseAlarmOnAPCThatIsBehind(t *testing.T) {
	for _, app := range []string{"not fetched yet", "good", "bad"} {
		w := installed(t)
		pack := zipOf(t, w.contentsOf("1.1.0", app))
		say := func(on bool) {
			l := w.list("1.1.0", pack)
			l.Paused = on
			w.offer(l, pack)
		}
		if app == "bad" {
			say(false)
			w.must("check", "launch") // two starts that did not come up
			if w.current().Current != "1.0.0" {
				t.Fatal("not back")
			}
		}
		say(true)
		w.must("check")
		if !w.has(pausedIn) || !w.status().Paused {
			t.Fatalf("%s: not paused", app)
		}
		say(false) // the ERP names no lowest good version: none is known to be bad
		w.must("check")
		if st := w.store.state(); w.has(pausedIn) || w.status().Paused || st.PausedBelow != "" {
			t.Errorf("%s: still paused after the false alarm: %+v", app, st)
		}
		w.must("launch", "check")
		if w.has(pausedIn) {
			t.Errorf("%s: paused again", app)
		}
	}
}

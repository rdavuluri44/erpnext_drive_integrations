package wcu

import (
	"context"
	"crypto/tls"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"

	"golang.org/x/sys/windows"
)

func TestTheCauses(t *testing.T) {
	file := func(n syscall.Errno) error { return &fs.PathError{Op: "write", Path: "x", Err: n} }
	for _, c := range []struct {
		err           error
		update, start string
		exit          int
	}{
		{disk(file(112)), "The disk is full. Nothing was changed.", "The disk is full. Free some space.", 10},
		{disk(file(39)), TextDiskFull, TextFreeSpace, 10},
		{Error("network"), "No connection. Nothing was changed.", TextNotStart, 11},
		{Error("package_checksum"), "The file is damaged. Nothing was changed.", TextNotStart, 12},
		{Error("approval_unknown"), TextDamaged, TextNotStart, 12},
		{disk(file(32)), "The program is still open. Restart the PC.", TextNotStart, 13},
		{Error("still_running"), TextStillOpen, TextNotStart, 13},
		{Error("busy"), "An update is running. Try again in a minute.", "An update is running. Try again in a minute.", 14},
		{Error("windows_too_old"), "This Windows is too old.", TextNotStart, 1},
		{Error("version_failed"), "The update did not work. The earlier version is back.", TextNotStart, 1},
		// Not known for certain: the sentences of before.
		{disk(file(5)), "It did not work. Nothing was changed.", "The program could not start. Restart the PC. If it happens again, ask your administrator.", 1},
		{Error("server_wrong"), TextFailed, TextNotStart, 1},
		{Error("list_expired"), TextFailed, TextNotStart, 1},
		{errors.New("the disk is full"), TextFailed, TextNotStart, 1}, // never by the words of an error
		// After something was changed no text says that nothing was.
		{changed{Error("disk_full")}, TextFreeSpace, TextFreeSpace, 10},
		{changed{Error("start")}, TextNotStart, TextNotStart, 1},
		{changed{Error("package_checksum")}, TextNotStart, TextNotStart, 12},
	} {
		if u, s, x := UpdateText(c.err), StartText(c.err), ExitCode(c.err); u != c.update || s != c.start || x != c.exit {
			t.Errorf("%s: %q, %q, %d", Code(c.err), u, s, x)
		}
	}
	if ExitCode(nil) != 0 || KnownText(nil) != "" || KnownText(Error("disk")) != "" {
		t.Error("a cause without one")
	}
}

// The app shows some of these texts by itself. Go cannot read its files at build time, so this compares them.
func TestTheTextsAreTheSameEverywhere(t *testing.T) {
	read := func(path string) string {
		data, err := os.ReadFile(filepath.FromSlash("../../../" + path))
		if err != nil {
			t.Fatal(err)
		}
		return string(data)
	}
	page, core := read("app/pages/too-old.html"), read("app/src/core.js")
	for word, c := range map[string]struct {
		exit int
		text string
	}{"failed": {0, TextFailed}, "disk": {exitDiskFull, TextDiskFull}, "network": {exitNoNetwork, TextNoNetwork}, "damaged": {exitDamaged, TextDamaged},
		"open": {exitStillOpen, TextStillOpen}, "busy": {exitUpdateRuns, TextUpdateRuns}} {
		if !strings.Contains(page, fmt.Sprintf(`data-when="%s" hidden>%s</p>`, word, c.text)) {
			t.Errorf("too-old.html: %s", word)
		}
		if c.exit != 0 && !strings.Contains(core, fmt.Sprintf("%d: '%s'", c.exit, word)) {
			t.Errorf("core.js: %s", word)
		}
	}
	for _, word := range []string{"WC_UPDATE_ANSWER", `"result":"yes"`} { // how the app asks for a yes, and the yes
		if !strings.Contains(read("app/src/win.js"), word) {
			t.Errorf("win.js: %s", word)
		}
	}
	if !strings.Contains(read("update/cmd/update/main.go"), `"WC_UPDATE_ANSWER"`) {
		t.Error("main.go")
	}
	main := read("app/src/main.js")
	for _, text := range []string{TextNotStart, TextFreeSpace} {
		if !strings.Contains(main, "'"+text+"'") {
			t.Errorf("main.js: %s", text)
		}
	}
	guide := read("../../docs/guides/desktop-client.md")
	for _, text := range []string{TextFailed, TextNotStart, TextDiskFull, TextFreeSpace, TextNoNetwork, TextDamaged, TextStillOpen, TextUpdateRuns, TextWindows, TextEarlierBack} {
		if !strings.Contains(guide, `"`+text+`"`) {
			t.Errorf("the guide: %s", text)
		}
	}
}

func held(t *testing.T, path string) func() {
	t.Helper()
	name, _ := windows.UTF16PtrFromString(path)
	h, err := windows.CreateFile(name, windows.GENERIC_READ, 0, nil, windows.OPEN_EXISTING, 0, 0)
	if err != nil {
		t.Fatal(err)
	}
	return func() { windows.CloseHandle(h) }
}

func TestAFileInUse(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check")
	free := held(t, w.store.program("1.1.0"))
	code(t, "held at the switch", do(w.store, w.fetch, "apply"), "file_in_use")
	if w.current().Current != "1.0.0" || !w.has(readyIn) {
		t.Error("switched, or the waiting update is gone")
	}
	for name, asked := range map[string]string{w.store.path(offerIn): "apply", filepath.Join(w.store.version("1.1.0"), manifest): "apply",
		filepath.Join(w.store.version("1.0.0"), "config.json"): "apply", w.store.path(readyIn): "apply"} {
		alsoFree := held(t, name)
		code(t, "held: "+name, do(w.store, w.fetch, asked), "file_in_use")
		alsoFree()
		if !w.has(readyIn) {
			t.Errorf("the waiting update is gone: %s", name)
		}
	}
	os.Remove(w.store.path(readyIn))
	code(t, "held at a check", do(w.store, w.fetch, "check"), "file_in_use")
	alsoFree := held(t, filepath.Join(w.store.version("1.0.0"), "config.json"))
	code(t, "the settings held at a check", do(w.store, w.fetch, "check"), "file_in_use")
	alsoFree()
	if w.status().Reason != "file_in_use" {
		t.Errorf("the status: %s", w.status().Reason)
	}
	free()
	w.must("check")
	free = held(t, w.store.program("1.1.0")) // a virus scanner, for a moment
	time.AfterFunc(500*time.Millisecond, free)
	w.must("apply", "launch")

	free = held(t, w.store.program("1.1.0")) // the version that runs, repaired by its setup file
	err := do(w.store, w.fetch, "setup "+w.setupFile("1.1.0", "good"))
	free()
	if Code(err) != "file_in_use" || UpdateText(err) != TextStillOpen || !w.whole("1.1.0") {
		t.Errorf("%v: %s", err, UpdateText(err))
	}
}

// The app ends itself only after a yes: it stays open however long a no takes, and is started again when it was told yes.
func TestTheAppHearsYesOrNo(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check")
	w.starts()
	w.appRuns()
	old := slowAnswer
	defer func() { slowAnswer = old }()
	slowAnswer = -1
	said := 0
	yes := func() {
		said++
		if !w.store.Host.(interface{ runs() bool }).runs() {
			t.Error("ended before the yes")
		}
	}
	free := held(t, w.store.program("1.1.0"))
	code(t, "held", w.store.Apply(0, yes), "file_in_use")
	free()
	if said != 0 || w.starts() != "" || w.store.Left != nil || !w.has(readyIn) || w.store.Host.Running("") != 1 {
		t.Errorf("a no: said %d, left %v", said, w.store.Left)
	}
	real := w.store.Host.(standin)
	w.store.Host = stubborn{real}
	time.AfterFunc(time.Second, func() { os.Remove(filepath.Join(w.dir, "runs")) }) // the app ends itself after the yes
	code(t, "a helper does not end", w.store.Apply(0, yes), "still_running")
	if said != 1 || w.starts() != "starter" {
		t.Errorf("a no after the yes: said %d", said)
	}
	w.store.Host = real
	w.appRuns()
	if err := w.store.Apply(0, yes); err != nil || said != 2 || w.current().Current != "1.1.0" || w.starts() != "starter" {
		t.Errorf("a yes: %v, said %d", err, said)
	}
}

func TestHeldOrDamaged(t *testing.T) {
	dir := t.TempDir()
	for _, c := range []struct {
		n    syscall.Errno
		path string
		want Error
	}{{5, "x", "file_in_use"}, {32, "x", "file_in_use"}, {33, "x", "file_in_use"}, {2, "x", "version_damaged"}, {3, "x", "version_damaged"},
		{23, "x", "version_damaged"}, {5, dir, "version_damaged"}} {
		if got := heldOr(&fs.PathError{Op: "read", Path: c.path, Err: c.n}, "version_damaged"); got != c.want {
			t.Errorf("%d %s: %v", c.n, c.path, got)
		}
	}
	// A read that breaks off: another program has locked the bytes, and the file can still be opened.
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check")
	f, err := os.OpenFile(w.store.program("1.1.0"), os.O_RDWR, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	if err := windows.LockFileEx(windows.Handle(f.Fd()), windows.LOCKFILE_EXCLUSIVE_LOCK, 0, 1<<20, 0, &windows.Overlapped{}); err != nil {
		t.Fatal(err)
	}
	code(t, "locked", do(w.store, w.fetch, "apply"), "file_in_use")
	if !w.has(readyIn) {
		t.Error("the waiting update is gone")
	}
}

type stubborn struct{ standin } // a program that does not end

func (stubborn) Stop(string, time.Duration) bool { return false }

func TestAProgramThatDoesNotEnd(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check")
	w.appRuns()
	real := w.store.Host.(standin)
	w.store.Host = stubborn{real}
	code(t, "apply", do(w.store, w.fetch, "apply"), "still_running")
	if w.store.Left != nil {
		t.Error("the app still listens: it says it itself")
	}
	os.Remove(filepath.Join(w.dir, "runs"))
	w.must("launch") // what is left has no window; the version that is there starts
	if KnownText(w.store.Left) != TextStillOpen || w.current().Current != "1.0.0" {
		t.Errorf("left: %v", w.store.Left)
	}
}

func TestTheEarlierVersionIsBack(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "bad")
	w.must("check", "launch")
	if KnownText(w.store.Left) != TextEarlierBack || w.current().Current != "1.0.0" {
		t.Errorf("left: %v", w.store.Left)
	}
	w.store.Left = nil
	w.must("launch")
	if w.store.Left != nil {
		t.Error("said again")
	}
}

// checked is a PC where an update check runs until the setup ends it; a disk without room before that, or from then on.
type checked struct {
	standin
	free      func()
	full      bool
	stopped   *bool
	fullAfter bool
}

func (h checked) Stop(dir string, grace time.Duration) bool {
	*h.stopped = true
	h.free()
	return h.standin.Stop(dir, grace)
}

func (h checked) Free(string) uint64 {
	if h.full || h.fullAfter && *h.stopped {
		return 0
	}
	return 1 << 40
}

func TestASetupDuringACheck(t *testing.T) {
	for _, before := range []bool{true, false} {
		w := installed(t)
		setup := w.setupFile("1.1.0", "good")
		w.appRuns()
		free, err := w.store.lock(checkIn, 0)
		if err != nil {
			t.Fatal(err)
		}
		stopped, real := false, w.store.Host.(standin)
		w.store.Host = checked{real, free, before, &stopped, !before}
		err = do(w.store, w.fetch, "setup "+setup)
		if Code(err) != "disk_full" || stopped == before || w.current().Current != "1.0.0" {
			t.Errorf("full before: %v, stopped %v: %v", before, stopped, err)
		}
		if said := strings.Contains(UpdateText(err), "Nothing was changed"); said != before { // the program was closed
			t.Errorf("full before: %v: %s", before, UpdateText(err))
		}
		if before {
			free()
		}
	}
}

func TestTheStartersPlace(t *testing.T) {
	root, err := ProgramRoot("wc-place-test")
	if err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(root, 0o700); err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(root)
	other := t.TempDir()
	if LooksInstalled(filepath.Join(other, "wc.exe")) {
		t.Error("a file alone looks installed")
	}
	os.Mkdir(filepath.Join(other, "versions"), 0o700)
	if !LooksInstalled(filepath.Join(other, "wc.exe")) || LooksInstalled(filepath.Join(other, "setup.exe")) {
		t.Error("the program of another Windows user does not look installed, or a setup file does")
	}
	for file, want := range map[string]bool{filepath.Join(root, "wc.exe"): true, filepath.Join(root, "WC.EXE"): true,
		filepath.Join(root, "setup.exe"): false, filepath.Join(other, "wc.exe"): false,
		filepath.Join(filepath.Dir(root), "wc.exe"): false} {
		if StarterPlace(file) != want {
			t.Errorf("%s: %v", file, !want)
		}
	}
}

type unregistered struct{ standin }

func (unregistered) Register(Config, string, string, bool) error { return errors.New("no") }

func TestAFailureAfterTheSwitch(t *testing.T) {
	w := installed(t)
	setup := w.setupFile("1.1.0", "good")
	w.store.Host = unregistered{w.store.Host.(standin)}
	err := do(w.store, w.fetch, "setup "+setup)
	if w.current().Current != "1.1.0" || Code(err) != "register" || strings.Contains(UpdateText(err), "Nothing was changed") {
		t.Errorf("%v: %s", err, UpdateText(err))
	}
}

// A setup file with newer phones, and a switch that fails: the phones are the very file of before, or there is none.
func TestThePhonesOfASetupThatFailed(t *testing.T) {
	for _, known := range []bool{true, false} {
		w := installed(t)
		path := w.store.path(phonesIn)
		if known {
			w.publish("1.0.0", "good")
			w.must("check")
		} else {
			os.Remove(path)
		}
		before := w.text(phonesIn)
		was, _ := os.Stat(path)
		if known != (was != nil) {
			t.Fatalf("phones there: %v", !known)
		}
		w.conf["trusted_phones"] = TrustedPhones("stand-in", "stable", 9, NewPhone(), NewPhone())
		setup := w.setupFile("1.1.0", "good")
		taken, free := false, func() {}
		w.store.Step = func(what string) {
			switch what {
			case "wrote " + phonesIn:
				taken = w.text(phonesIn) != before
			case "write " + pointerIn: // another program holds the pointer: it cannot be replaced
				free = held(t, w.store.path(pointerIn))
			}
		}
		err := do(w.store, w.fetch, "setup "+setup)
		free()
		w.store.Step = nil
		if !taken || err == nil || w.current().Current != "1.0.0" {
			t.Fatalf("taken %v, %v: %s", taken, err, UpdateText(err))
		}
		is, _ := os.Stat(path)
		if w.text(phonesIn) != before || (known && !os.SameFile(was, is)) || (!known && is != nil) {
			t.Errorf("known before: %v, and the phones are not as they were", known)
		}
		if left, _ := filepath.Glob(path + partMark + "*"); len(left) != 0 {
			t.Errorf("left: %v", left)
		}
		w.must("setup " + setup)
		if w.current().Current != "1.1.0" || w.text(phonesIn) == before {
			t.Error("the same setup again did not bring its version and its phones")
		}
		if left, _ := filepath.Glob(path + partMark + "*"); len(left) != 0 {
			t.Errorf("left: %v", left)
		}
	}
}

func TestAStartDuringAnUpdate(t *testing.T) {
	w := installed(t)
	free, err := w.store.lock(lockIn, 0)
	if err != nil {
		t.Fatal(err)
	}
	_, err = w.store.lock(lockIn, 0)
	free()
	if StartText(err) != TextUpdateRuns {
		t.Errorf("%v", err)
	}
	os.Mkdir(w.store.path("a folder"), 0o700)
	if _, err = w.store.lock("a folder", 0); Code(err) != "disk" { // no lock, and nobody holds it
		t.Errorf("%v", err)
	}
}

func TestNoConnection(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	stranger := Fetcher{TLS: &tls.Config{}}
	code(t, "another certificate", do(w.store, stranger, "check"), "server_wrong")
	code(t, "no such name", second(Fetcher{}.List(context.Background(), "https://updates.invalid/x")), "network")
	w.files["updates.list"] = nil
	w.server.Close()
	code(t, "nobody answers", do(w.store, w.fetch, "check"), "network")
}

func TestAFileThatIsTooShortOnTheServer(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	for name, data := range w.files {
		if strings.HasSuffix(name, ".zip") {
			w.files[name] = data[:len(data)/2]
		}
	}
	err := do(w.store, w.fetch, "check")
	if Code(err) != "package_size" || UpdateText(err) != TextDamaged {
		t.Errorf("%v", err)
	}
}

// On a small disk that is really full. The build machine makes one (tests/disk.ps1); nowhere else.
func TestAFullDisk(t *testing.T) {
	small := os.Getenv("WC_SMALL_DISK")
	if small == "" {
		t.Skip("no small disk")
	}
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check", "apply") // on trial: the next start writes current.json
	root := filepath.Join(small, "pc")
	if err := os.CopyFS(root, os.DirFS(w.store.Root)); err != nil {
		t.Fatal(err)
	}
	s := &Store{Root: root, Host: w.store.Host}
	fill, err := os.Create(filepath.Join(small, "fill"))
	if err != nil {
		t.Fatal(err)
	}
	for size := 1 << 20; size >= 512; {
		if _, err := fill.Write(make([]byte, size)); err != nil {
			size /= 2
		}
	}
	defer func() { fill.Close(); os.Remove(fill.Name()) }()
	if free := (Windows{}).Free(small); free != 0 {
		t.Fatalf("%d bytes are free", free)
	}
	err = s.Launch(nil)
	if Code(err) != "disk_full" || StartText(err) != TextFreeSpace {
		t.Errorf("a start: %v", err)
	}
	err = s.write(s.path("x"), make([]byte, 100000))
	if UpdateText(err) != TextDiskFull {
		t.Errorf("a write: %v", err)
	}
	if left, _ := filepath.Glob(filepath.Join(root, "*"+partMark+"*")); len(left) != 0 {
		t.Errorf("left: %v", left)
	}
	if p, _ := s.pointer(); p.Current != "1.1.0" || p.Starts != 0 {
		t.Errorf("%+v", p)
	}
}

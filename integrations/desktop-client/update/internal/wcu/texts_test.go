package wcu

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"os/exec"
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
		if !strings.Contains(core, fmt.Sprintf("%s: '%s'", word, c.text)) {
			t.Errorf("core.js, the box: %s", word)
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
	yes := func() error {
		said++
		if !w.store.Host.(interface{ runs() bool }).runs() {
			t.Error("ended before the yes")
		}
		return nil
	}
	free := held(t, w.store.program("1.1.0"))
	code(t, "held", w.store.Apply(0, yes), "file_in_use")
	free()
	if said != 0 || w.starts() != "" || w.store.Left != nil || !w.has(readyIn) || w.store.Host.Running("") != 1 {
		t.Errorf("a no: said %d, left %v", said, w.store.Left)
	}
	// The app has ended by itself meanwhile: the yes reaches nobody.
	r, out, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	r.Close()
	nobody := func() error { return json.NewEncoder(out).Encode("yes") }
	code(t, "nobody hears the yes", w.store.Apply(0, nobody), "app_gone")
	out.Close()
	if w.starts() != "" || w.store.Left != nil || !w.has(readyIn) || w.current().Current != "1.0.0" || w.store.Host.Running("") != 1 {
		t.Errorf("nobody hears the yes, and something was done: %v", w.store.Left)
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
	for n := syscall.Errno(1); n < 2000; n++ {
		want := Error("version_damaged")
		if n == 5 || n == 32 || n == 33 {
			want = "file_in_use"
		}
		if got := heldOr(&fs.PathError{Op: "read", Path: "x", Err: n}, "version_damaged"); got != want {
			t.Errorf("%d: %v", n, got)
		}
	}
	if got := heldOr(io.ErrUnexpectedEOF, "version_damaged"); got != Error("version_damaged") {
		t.Errorf("not from Windows: %v", got)
	}
	dir := t.TempDir()
	if _, err := read(dir, "version_damaged"); err != Error("version_damaged") {
		t.Errorf("a folder in the place of a file: %v", err)
	}
	// Held files one after the other: 2 seconds in all, not for each.
	var names []string
	wait := heldTries
	for _, name := range []string{"a", "b", "c"} {
		name = filepath.Join(dir, name)
		if err := os.WriteFile(name, nil, 0o600); err != nil {
			t.Fatal(err)
		}
		defer held(t, name)()
		names = append(names, name)
	}
	for _, name := range names {
		if _, _, err := wait.sumOf(name); !isHeld(err) {
			t.Errorf("%s: %v", name, err)
		}
	}
	if wait != 0 {
		t.Errorf("%d tries are left", wait)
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
	wait = heldTries
	if _, _, err := wait.sumOf(w.store.program("1.1.0")); !isHeld(err) || wait != heldTries {
		t.Errorf("a read that broke off was tried again: %v, %d left", err, wait)
	}
	code(t, "locked", do(w.store, w.fetch, "apply"), "file_in_use")
	if !w.has(readyIn) {
		t.Error("the waiting update is gone")
	}
}

// A file that Windows never gives: after a day of it the version is fetched again, and once a day at most.
func TestAFileHeldForADay(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check")
	fetched := 0
	w.store.Step = func(what string) {
		if what == "download" {
			fetched++
		}
	}
	at := func(after time.Duration) error {
		_, err := w.store.Check(context.Background(), w.fetch, day.Add(after))
		return err
	}
	file := w.store.program("1.1.0")
	free := held(t, file)
	unlock, err := w.store.lock(lockIn, 0)
	if err != nil {
		t.Fatal(err)
	}
	w.store.stillHeld("1.1.0", day) // as at a "Restart now"
	unlock()
	code(t, "4 hours", at(4*time.Hour), "file_in_use")
	code(t, "a start or a press in between begins no new day", do(w.store, w.fetch, "apply"), "file_in_use")
	code(t, "20 hours", at(20*time.Hour), "file_in_use")
	if fetched != 0 {
		t.Fatal("fetched before the day was over")
	}
	code(t, "a day, and still held", at(25*time.Hour), "file_in_use")
	code(t, "4 hours later", at(29*time.Hour), "file_in_use")
	if fetched != 1 || !w.has(readyIn) {
		t.Fatalf("fetched %d times", fetched)
	}
	free()
	// Nobody has it open, but Windows does not let us read it: its folder can be moved away, and a new one comes.
	if out, err := exec.Command("icacls", file, "/deny", "*S-1-1-0:(RD)").CombinedOutput(); err != nil {
		t.Fatalf("%v %s", err, out)
	}
	defer exec.Command("icacls", w.store.path("versions"), "/reset", "/t", "/c").Run()
	code(t, "not readable", at(30*time.Hour), "file_in_use")
	if err := at(50 * time.Hour); err != nil || fetched != 2 || !w.whole("1.1.0") || w.store.state().Held != (heldFile{}) {
		t.Fatalf("not repaired: %v, fetched %d times", err, fetched)
	}
	w.must("apply")
	if w.current().Current != "1.1.0" {
		t.Error("not installed")
	}

	w = installed(t) // held for a moment only: the next check finds it whole and forgets it
	w.publish("1.1.0", "good")
	w.must("check")
	free = held(t, w.store.program("1.1.0"))
	code(t, "held at the switch", do(w.store, w.fetch, "apply"), "file_in_use")
	free()
	if w.store.state().Held.Version != "1.1.0" {
		t.Error("not noted")
	}
	w.must("check")
	if w.store.state().Held != (heldFile{}) || !w.has(readyIn) {
		t.Error("not forgotten")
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
	w.must("check")
	waits := filepath.Join(small, "waits")
	if err := os.CopyFS(waits, os.DirFS(w.store.Root)); err != nil {
		t.Fatal(err)
	}
	w.must("apply") // on trial: the next start writes current.json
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
	was := &Store{Root: waits, Host: w.store.Host} // an update waits: the version that is there starts
	err = was.Launch(nil)
	if p, _ := was.pointer(); err != nil || KnownText(was.Left) != TextDiskFull || p.Current != "1.0.0" || !was.exists(readyIn) {
		t.Errorf("a start with a waiting update: %v, left %v, %+v", err, was.Left, p)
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

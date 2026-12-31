package wcu

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"

	"golang.org/x/sys/windows"
)

// Store is the program's folder of one Windows user:
//
//	wc.exe             the starter: reads current.json and starts that version
//	current.json       the pointer; the only thing an update switches
//	versions\1.2.3\    a whole version, never written to again; its files.json comes last
//	state.json         the newest list's serial, and the versions that did not come up
//	update-ready.json  a checked version waits for a restart (for the app)
//	waiting.list       the signed list that offered it: read again before the switch
//	update-status.json what runs, when the last good check was, and why the last one failed (for the app and the Desk)
//	paused.json        is there while we have paused the program (for the app)
//	too-old.json       from which date the running version stops (for the app)
//	download\          the package being fetched
//	data\              the app's and the node's own files
type Store struct {
	Root string
	Host Host
	Step func(string) // tests stop the work here, as a power cut would
	// Left is why an update did not come although the program runs: for the starter's box (Launch), or for update.exe's own
	// when the app has ended and can say nothing any more (Apply).
	Left error
}

// Host is what the updater needs from Windows; tests give a stand-in, so that no test changes this PC.
type Host interface {
	Start(exe string, args ...string) (Process, error)
	Running(dir string) int                    // how many apps run from this folder, their helpers not counted
	Stop(dir string, grace time.Duration) bool // waits for every program from there to end, then ends it
	Register(c Config, root, version string, first bool) error
	Unregister(c Config, last bool) error
	Free(dir string) uint64
	Uptime() time.Duration // since Windows started, sleep counted; nobody can set it
}

// Process is a started app: CameUp waits until its window has shown and stayed, or it ended, or the time is over.
type Process interface{ CameUp() bool }

type pointer struct {
	Current  string `json:"current"`
	Previous string `json:"previous,omitempty"`
	Trial    bool   `json:"trial,omitempty"`  // Current has not come up yet
	Starts   int    `json:"starts,omitempty"` // how often it was started on trial
}

type state struct {
	Serial int64    `json:"serial"`
	Failed []string `json:"failed,omitempty"`
	// What the newest list said about a pause, and that list's serial. Only a check decides this: a setup file may carry a
	// list that is past its date.
	Paused      bool   `json:"paused,omitempty"`       // every version
	PausedBelow string `json:"paused_below,omitempty"` // every version older than this one
	PauseSerial int64  `json:"pause_serial,omitempty"`
	// Held is the waiting version of which a file could not be read, because another program held it.
	Held heldFile `json:"held,omitzero"`
}

type heldFile struct {
	Version string `json:"version"`
	Since   string `json:"since"`
}

// pausedFor says whether this version may not go on. It depends on the version alone, so no way back to an old one escapes.
func (st state) pausedFor(v string) bool {
	return st.Paused || (st.PausedBelow != "" && Compare(v, st.PausedBelow) < 0)
}

type ready struct {
	Version string `json:"version"`
	Setup   bool   `json:"setup,omitempty"` // from a setup file, so its list has no approval
}

type tooOld struct {
	Version string `json:"version"` // versions older than this one stop
	After   string `json:"after"`   // after this day
}

// paused is paused.json. For the app only its being there counts; the rest is a second copy for the day state.json is lost.
type paused struct {
	Paused bool   `json:"paused"`
	All    bool   `json:"all"`
	Below  string `json:"below,omitempty"`
	Serial int64  `json:"serial"`
}

const (
	starter    = "wc.exe"
	pointerIn  = "current.json"
	stateIn    = "state.json"
	readyIn    = "update-ready.json"
	offerIn    = "waiting.list"
	statusIn   = "update-status.json"
	tooOldIn   = "too-old.json"
	pausedIn   = "paused.json"
	phonesIn   = "phones.json"
	downloadIn = "download"
	partMark   = ".part-"
	trashMark  = ".old-"
)

func (s *Store) step(what string) {
	if s.Step != nil {
		s.Step(what)
	}
}

func (s *Store) path(name string) string { return filepath.Join(s.Root, name) }
func (s *Store) version(v string) string { return filepath.Join(s.Root, "versions", v) }
func (s *Store) program(v string) string { return filepath.Join(s.version(v), "wc.exe") }
func (s *Store) removeFile(name string) {
	s.step("remove " + name)
	retry(func() error { return gone(os.Remove(s.path(name))) })
}
func gone(err error) error {
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	return err
}

// retry: a virus scanner may hold a new file for a moment.
func retry(f func() error) (err error) {
	for i := 0; i < 20; i++ {
		if err = f(); err == nil || errors.Is(err, os.ErrNotExist) {
			return err
		}
		time.Sleep(100 * time.Millisecond)
	}
	return err
}

func move(from, to string) error {
	a, err := windows.UTF16PtrFromString(from)
	if err != nil {
		return err
	}
	b, err := windows.UTF16PtrFromString(to)
	if err != nil {
		return err
	}
	return retry(func() error {
		return windows.MoveFileEx(a, b, windows.MOVEFILE_REPLACE_EXISTING|windows.MOVEFILE_WRITE_THROUGH)
	})
}

func mark() string {
	b := make([]byte, 6)
	rand.Read(b)
	return hex.EncodeToString(b)
}

// write replaces a file as one step: it is the old one or the new one, never half of it.
func (s *Store) write(path string, data []byte) error {
	tmp := path + partMark + mark()
	f, err := os.OpenFile(tmp, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return disk(err)
	}
	_, err = f.Write(data)
	err = errors.Join(err, f.Sync(), f.Close())
	s.step("write " + filepath.Base(path))
	if err == nil {
		err = move(tmp, path)
	}
	if err != nil {
		os.Remove(tmp)
		return disk(err)
	}
	s.step("wrote " + filepath.Base(path))
	return nil
}

func (s *Store) writeJSON(name string, v any) error {
	data, err := json.Marshal(v)
	if err != nil {
		return err
	}
	return s.write(s.path(name), data)
}

func (s *Store) readJSON(name string, v any) bool {
	data, err := read(s.path(name), "not_there")
	return err == nil && json.Unmarshal(data, v) == nil
}

func (s *Store) exists(name string) bool { _, err := os.Stat(s.path(name)); return err == nil }

func (s *Store) state() state {
	var st state
	if !s.readJSON(stateIn, &st) {
		st = state{}
	}
	if !s.exists(pausedIn) {
		return st
	}
	// Lost, or put back from an old copy: the pause stands, and so does the serial, or an old list could end it.
	var f paused
	if !s.readJSON(pausedIn, &f) {
		f = paused{All: true}
	}
	if f.Serial > st.Serial || st.Serial == 0 {
		st.Serial, st.PauseSerial = f.Serial, 0
		st.Paused, st.PausedBelow = f.All || f.Below == "", f.Below
	}
	return st
}

// stillHeld notes that a file of the waiting version is held, and tells whether it has been so for a day. Then the version is
// fetched again, and the next day begins: a file that stays held costs one download a day at most. It needs the lock.
func (s *Store) stillHeld(v string, now time.Time) bool {
	st := s.state()
	since, err := time.Parse(time.RFC3339, st.Held.Since)
	known := err == nil && st.Held.Version == v && !since.After(now)
	if known && now.Sub(since) < 24*time.Hour {
		return false
	}
	st.Held = heldFile{v, stamp(now)}
	return s.writeJSON(stateIn, st) == nil && known
}

// notHeld needs the lock.
func (s *Store) notHeld() {
	if st := s.state(); st.Held != (heldFile{}) {
		st.Held = heldFile{}
		s.writeJSON(stateIn, st)
	}
}

// cameUp is the version that is known to work here: not one that is still on trial.
func (p pointer) cameUp() string {
	if p.Trial && p.Previous != "" {
		return p.Previous
	}
	return p.Current
}

// showPause makes paused.json follow the state, which is written first: after a power cut the next start does the rest.
// A good version starts without the file, already on trial: the app reads it at its start. If that version does not come
// up, the file is back before the old one starts.
func (s *Store) showPause() error {
	st := s.state()
	p, _ := s.pointer()
	if !st.pausedFor(p.Current) {
		if s.exists(pausedIn) {
			s.removeFile(pausedIn)
		}
		return nil
	}
	var is paused
	if want := (paused{true, st.Paused, st.PausedBelow, st.Serial}); !s.readJSON(pausedIn, &is) || is != want {
		return s.writeJSON(pausedIn, want)
	}
	return nil
}

// usable: a version whose files were all written (they are not read again here).
func (s *Store) usable(v string) bool {
	if !versionRE.MatchString(v) {
		return false
	}
	for _, name := range []string{manifest, "wc.exe"} {
		if info, err := os.Stat(filepath.Join(s.version(v), name)); err != nil || !info.Mode().IsRegular() {
			return false
		}
	}
	return true
}

// pointer reads current.json. If it is damaged or names a version that is not there, the kept previous version is
// used, then the newest whole one, so an accident with one small file does not cost the installation.
func (s *Store) pointer() (p pointer, ok bool) {
	if s.readJSON(pointerIn, &p) {
		if s.usable(p.Current) {
			if !s.usable(p.Previous) {
				p.Previous = ""
			}
			return p, true
		}
		if s.usable(p.Previous) {
			return pointer{Current: p.Previous}, true
		}
	} else if _, err := os.Stat(s.path(pointerIn)); err != nil {
		return pointer{}, false // nothing was ever switched on here
	}
	best := ""
	for _, v := range s.versions() {
		if s.usable(v) && (best == "" || Compare(v, best) > 0) {
			best = v
		}
	}
	return pointer{Current: best}, best != ""
}

func (s *Store) versions() (out []string) {
	entries, _ := os.ReadDir(s.path("versions"))
	for _, e := range entries {
		if e.IsDir() && versionRE.MatchString(e.Name()) {
			out = append(out, e.Name())
		}
	}
	return out
}

func (s *Store) config(v string) (Config, error) {
	data, err := read(filepath.Join(s.version(v), "config.json"), "config_missing")
	if err != nil {
		return Config{}, err
	}
	return ParseConfig(data)
}

func (s *Store) room(total uint64) error {
	if s.Host.Free(s.Root) < total+100<<20 {
		return Error("disk_full")
	}
	return nil
}

// stage unpacks a checked package beside the running version and gives it its name at the end.
// ours, when given, says whether the package's phones are ones this PC knows.
func (s *Store) stage(file io.ReaderAt, l List, c Config, ours func(Config) error) error {
	z, total, err := CheckZip(file, l.Package.Size)
	if err != nil {
		return err
	}
	if s.verify(l.Version, l.Package.SHA256) == nil {
		return nil // an earlier try had finished this part
	}
	if err := s.room(total); err != nil {
		return err
	}
	dir := s.version(l.Version)
	if err := os.MkdirAll(filepath.Dir(dir), 0o700); err != nil {
		return disk(err)
	}
	part := dir + partMark + mark()
	if err := s.unpack(z, l.Version, l.Package.SHA256, part); err != nil {
		os.RemoveAll(part)
		return err
	}
	data, err := read(filepath.Join(part, "config.json"), "config_missing")
	if err == nil {
		var in Config
		if in, err = ParseConfig(data); err == nil && in.Product != c.Product {
			err = Error("package_product")
		} else if err == nil && in.Channel != c.Channel { // a trial never comes to a PC of a release, whoever signed it
			err = Error("package_channel")
		} else if err == nil && ours != nil {
			err = ours(in)
		}
	}
	if err != nil {
		os.RemoveAll(part)
		return err
	}
	if _, err := os.Stat(dir); err == nil { // a damaged copy of the same version, or one from another package
		ended := s.Host.Stop(dir, 0) // also what is left of an app that has ended: it holds the files
		s.step("move a damaged version away")
		if err := move(dir, dir+trashMark+mark()); err != nil { // of a folder with an open file Windows says only "access denied"
			os.RemoveAll(part)
			if !ended {
				return Error("still_running")
			}
			return heldOr(err, "disk")
		}
	}
	s.step("name the version")
	if err := move(part, dir); err != nil {
		os.RemoveAll(part)
		return disk(err)
	}
	s.step("named the version")
	return nil
}

// switchTo makes a staged version the current one. Every file of it is read again first; sum is the package's SHA-256
// in the signed list.
func (s *Store) switchTo(v, sum string) error {
	if err := s.verify(v, sum); err != nil {
		return err
	}
	old, had := s.pointer()
	if had && Compare(v, old.Current) < 0 {
		return Error("older")
	}
	if st := s.state(); contains(st.Failed, v) { // asked for again: it gets its two starts again
		st.Failed = without(st.Failed, v)
		if err := s.writeJSON(stateIn, st); err != nil {
			return err
		}
	}
	if err := s.setStarter(v, !had); err != nil {
		return err
	}
	next := pointer{Current: v}
	switch {
	case had && old.Current == v:
		next.Previous, next.Trial = old.Previous, old.Trial
	case had:
		next.Previous, next.Trial = old.Current, true
		if old.Trial && old.Previous != "" { // the one before never came up: keep the last one that did
			next.Previous = old.Previous
		}
	}
	if err := s.writeJSON(pointerIn, next); err != nil {
		return err
	}
	s.removeFile(readyIn)
	var t tooOld
	if s.readJSON(tooOldIn, &t) && Compare(v, t.Version) >= 0 {
		s.removeFile(tooOldIn)
	}
	return nil
}

// setStarter copies the version's own starter to the fixed place. An old starter starts new versions too, so a copy
// that cannot be replaced right now is no failure, unless there is none.
func (s *Store) setStarter(v string, must bool) error {
	data, err := read(filepath.Join(s.version(v), "update.exe"), "version_damaged")
	if err != nil {
		return err
	}
	if err := s.write(s.path(starter), data); err != nil && must {
		return err
	}
	return nil
}

// goBack returns to the kept previous version after two starts that did not come up.
func (s *Store) goBack(p pointer) error {
	if st := s.state(); !contains(st.Failed, p.Current) {
		st.Failed = append(st.Failed, p.Current)
		if len(st.Failed) > 10 {
			st.Failed = st.Failed[1:]
		}
		if err := s.writeJSON(stateIn, st); err != nil {
			return err
		}
	}
	return s.writeJSON(pointerIn, pointer{Current: p.Previous})
}

// clean removes what no version needs any more. It never touches the current, the previous or a waiting version.
func (s *Store) clean(keepPackage string) {
	p, ok := s.pointer()
	if !ok {
		return
	}
	var r ready
	if !s.readJSON(readyIn, &r) {
		if _, err := os.Stat(s.path(offerIn)); err == nil {
			s.removeFile(offerIn)
		}
	}
	entries, _ := os.ReadDir(s.path("versions"))
	for _, e := range entries {
		v, dir := e.Name(), filepath.Join(s.path("versions"), e.Name())
		if v == p.Current || v == p.Previous || v == r.Version || s.Host.Running(dir) > 0 {
			continue
		}
		s.step("clean a version")
		if os.Remove(filepath.Join(dir, manifest)) == nil { // half of it gone never counts as a version
			s.step("clean its files")
		}
		os.RemoveAll(dir)
	}
	files, _ := os.ReadDir(s.path(downloadIn))
	for _, e := range files {
		if keepPackage == "" || e.Name() != keepPackage+".part" {
			s.step("clean a package")
			os.Remove(filepath.Join(s.path(downloadIn), e.Name()))
		}
	}
	files, _ = os.ReadDir(s.Root)
	for _, e := range files {
		if strings.Contains(e.Name(), partMark) && !e.IsDir() {
			os.Remove(s.path(e.Name()))
		}
	}
}

func contains(list []string, v string) bool { return len(without(list, v)) != len(list) }

func without(list []string, v string) (out []string) {
	for _, x := range list {
		if x != v {
			out = append(out, x)
		}
	}
	return out
}

// lock lets one program at a time change the folder; Windows gives it back when that program ends, however it ends.
func (s *Store) lock(name string, wait time.Duration) (func(), error) {
	if err := os.MkdirAll(s.Root, 0o700); err != nil {
		return nil, disk(err)
	}
	path, err := windows.UTF16PtrFromString(s.path(name))
	if err != nil {
		return nil, Error("disk")
	}
	for end := time.Now().Add(wait); ; time.Sleep(100 * time.Millisecond) {
		h, err := windows.CreateFile(path, windows.GENERIC_WRITE, 0, nil, windows.OPEN_ALWAYS, windows.FILE_ATTRIBUTE_NORMAL|windows.FILE_FLAG_DELETE_ON_CLOSE, 0)
		if err == nil {
			return func() { windows.CloseHandle(h) }, nil
		}
		if time.Now().After(end) {
			if errors.Is(err, windows.ERROR_SHARING_VIOLATION) {
				return nil, Error("busy")
			}
			return nil, disk(err)
		}
	}
}

// Log adds one line of codes to update.log, which is started again at 256 KB. Never an address, a name or a secret.
func (s *Store) Log(what string, err error) {
	path := s.path("update.log")
	if info, e := os.Stat(path); e == nil && info.Size() > 256<<10 {
		os.Remove(path)
	}
	f, e := os.OpenFile(path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
	if e != nil {
		return
	}
	defer f.Close()
	fmt.Fprintf(f, "%s %s %s\n", time.Now().UTC().Format(time.RFC3339), what, Code(err))
}

// Code is the fixed code of an error, "ok" for none.
func Code(err error) string {
	var e Error
	switch {
	case err == nil:
		return "ok"
	case errors.As(err, &e):
		return string(e)
	}
	return "unexpected"
}

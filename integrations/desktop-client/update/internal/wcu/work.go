package wcu

import (
	"context"
	"encoding/binary"
	"io"
	"os"
	"path/filepath"
	"time"
)

const (
	lockIn  = "lock"
	checkIn = "check.lock"
	setupID = "WCSETUP1"
)

// Check looks for a newer version, downloads and unpacks it beside the running one, and says so in update-ready.json.
// It gives the version that waits, or "".
func (s *Store) Check(ctx context.Context, f Fetcher, now time.Time) (string, error) {
	free, err := s.lock(checkIn, 0)
	if err != nil {
		return "", err
	}
	defer free()
	p, ok := s.pointer()
	if !ok {
		return "", Error("not_installed")
	}
	c, err := s.config(p.Current)
	if err != nil {
		return "", err
	}
	data, err := f.List(ctx, c.UpdateURL)
	if err != nil {
		return "", err
	}
	l, err := ReadList(data, c, now)
	if err != nil {
		return "", err
	}
	want, err := s.note(l, now)
	if err != nil {
		return "", err
	}
	if !want {
		s.tidy("")
		return "", nil
	}
	var r ready
	if s.readJSON(readyIn, &r) && r.Version == l.Version && s.usable(l.Version) {
		return l.Version, nil
	}
	if s.verify(l.Version) != nil {
		if s.Host.Free(s.Root) < uint64(l.Package.Size)*4 {
			return "", Error("disk_full")
		}
		s.step("download")
		file, err := f.Package(ctx, c.UpdateURL, l.Package, s.path(downloadIn))
		if err != nil {
			return "", err
		}
		err = s.stage(file, l, c)
		file.Close()
		if err != nil {
			return "", err
		}
	}
	unlock, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return "", err
	}
	if p, ok := s.pointer(); ok && Compare(l.Version, p.Current) > 0 { // a setup may have been faster
		err = s.writeJSON(readyIn, ready{l.Version})
	}
	unlock()
	if err != nil {
		return "", err
	}
	s.tidy("")
	return l.Version, nil
}

// note keeps what a good list says about this PC, and tells whether its version is wanted here.
func (s *Store) note(l List, now time.Time) (bool, error) {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return false, err
	}
	defer free()
	st := s.state()
	if l.Serial < st.Serial {
		return false, Error("list_serial")
	}
	if l.Serial > st.Serial {
		st.Serial = l.Serial
		if err := s.writeJSON(stateIn, st); err != nil {
			return false, err
		}
	}
	p, _ := s.pointer()
	newer := Compare(l.Version, p.Current) > 0
	if newer && l.TooOldAfter != "" {
		if err := s.writeJSON(tooOldIn, tooOld{l.Version, l.TooOldAfter}); err != nil {
			return false, err
		}
	} else if _, err := os.Stat(s.path(tooOldIn)); err == nil {
		s.removeFile(tooOldIn)
	}
	// A version that did not come up here is offered again only when the running one may not go on.
	want := newer && (!contains(st.Failed, l.Version) || l.TooOld(p.Current, now))
	var r ready
	if s.readJSON(readyIn, &r) && (!want || r.Version != l.Version) { // taken back, or replaced by a newer one
		s.removeFile(readyIn)
	}
	return want, nil
}

func (s *Store) tidy(keepPackage string) {
	if free, err := s.lock(lockIn, 0); err == nil {
		s.clean(keepPackage)
		free()
	}
}

// Apply ends the app, switches to the waiting version and starts it. Nothing is ended before the waiting version is
// known to be whole.
func (s *Store) Apply(grace time.Duration) error {
	begin := time.Now()
	err := s.apply(grace)
	if err != nil && time.Since(begin) > slowAnswer { // the app no longer waits for a "no": it must not stay away
		for end := time.Now().Add(15 * time.Second); s.Host.Running(s.path("versions")) > 0 && time.Now().Before(end); {
			time.Sleep(200 * time.Millisecond)
		}
		if s.Host.Running(s.path("versions")) == 0 {
			s.Host.Start(s.path(starter))
		}
	}
	return err
}

// slowAnswer: the app ends itself when it has heard nothing for 2 seconds after it asked for the switch.
var slowAnswer = 1500 * time.Millisecond

func (s *Store) apply(grace time.Duration) error {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return err
	}
	v, err := s.waiting()
	if err != nil {
		free()
		return err
	}
	if !s.Host.Stop(s.path("versions"), grace) {
		free()
		return Error("still_running")
	}
	if err = s.switchTo(v); err != nil {
		s.Log("apply", err) // the version that is there starts again
	}
	free()
	if _, err := s.Host.Start(s.path(starter)); err != nil {
		return Error("start")
	}
	return nil
}

func (s *Store) waiting() (string, error) {
	var r ready
	if !s.readJSON(readyIn, &r) || !versionRE.MatchString(r.Version) {
		return "", Error("nothing_ready")
	}
	if p, ok := s.pointer(); ok && Compare(r.Version, p.Current) <= 0 {
		s.removeFile(readyIn)
		return "", Error("older")
	}
	if err := s.verify(r.Version); err != nil { // the next check fetches it again
		s.removeFile(readyIn)
		return "", err
	}
	return r.Version, nil
}

// Launch is the starter: it finishes a waiting update, starts the current version and, while that one is on trial,
// watches it. Two starts that do not come up, and the previous version is back.
func (s *Store) Launch(args []string) error {
	for {
		again, err := s.launchOnce(args)
		if err != nil || !again {
			return err
		}
	}
}

func (s *Store) launchOnce(args []string) (again bool, err error) {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return false, err
	}
	defer func() { free() }()
	running := s.Host.Running(s.path("versions")) > 0
	if !running {
		if v, err := s.waiting(); err == nil {
			if err := s.switchTo(v); err != nil {
				s.Log("finish", err) // the version that is there still starts
			}
		}
	}
	p, ok := s.pointer()
	if !ok {
		return false, Error("not_installed")
	}
	watch := p.Trial && p.Previous != "" && !running
	if watch {
		if p.Starts >= 2 {
			if err := s.goBack(p); err != nil {
				return false, err
			}
			s.registerAgain(p.Previous)
			s.Log("went back", nil)
			return true, nil
		}
		if p.Starts == 0 {
			s.registerAgain(p.Current) // Windows' list shows the new version
		}
		p.Starts++
		if err := s.writeJSON(pointerIn, p); err != nil {
			return false, err
		}
	}
	s.step("start the app")
	proc, err := s.Host.Start(s.program(p.Current), args...)
	if err != nil && !watch {
		return false, Error("start")
	}
	if !watch {
		return false, nil
	}
	free()
	up := err == nil && proc.CameUp()
	if !up {
		s.Host.Stop(s.version(p.Current), 0)
	}
	free, err = s.lock(lockIn, 30*time.Second)
	if err != nil {
		free = func() {}
		return false, err
	}
	if !up {
		return true, nil
	}
	if now, ok := s.pointer(); ok && now.Current == p.Current && now.Trial {
		now.Trial, now.Starts = false, 0
		return false, s.writeJSON(pointerIn, now)
	}
	return false, nil
}

func (s *Store) registerAgain(v string) {
	if c, err := s.config(v); err == nil {
		s.Log("register", s.Host.Register(c, s.Root, v, false))
	}
}

// Payload is what a setup file carries behind the program: the package and its signed list.
type Payload struct {
	Zip  *io.SectionReader
	List []byte
}

// ReadPayload finds it: [program][package][list][sizes][mark].
func ReadPayload(f io.ReaderAt, size int64) (Payload, bool) {
	tail := make([]byte, 24)
	if size < 24 {
		return Payload{}, false
	}
	if _, err := f.ReadAt(tail, size-24); err != nil || string(tail[16:]) != setupID {
		return Payload{}, false
	}
	z, l := int64(binary.LittleEndian.Uint64(tail)), int64(binary.LittleEndian.Uint64(tail[8:]))
	if z <= 0 || z > packageMax || l <= 0 || l > listMax || z+l+24 >= size {
		return Payload{}, false
	}
	list := make([]byte, l)
	if _, err := f.ReadAt(list, size-24-l); err != nil {
		return Payload{}, false
	}
	return Payload{io.NewSectionReader(f, size-24-l-z, z), list}, true
}

// Tail is what WriteSetup puts at the end of a setup file.
func Tail(zipSize, listSize int) []byte {
	b := binary.LittleEndian.AppendUint64(nil, uint64(zipSize))
	return append(binary.LittleEndian.AppendUint64(b, uint64(listSize)), setupID...)
}

// Open reads the package's settings and checks the package against its own signed list: a setup file that was damaged
// or put together wrongly installs nothing. (Whether the setup file is ours is decided by where it came from.)
func (p Payload) Open() (Config, List, error) {
	z, _, err := CheckZip(p.Zip, p.Zip.Size())
	if err != nil {
		return Config{}, List{}, err
	}
	in, err := z.Open("config.json")
	if err != nil {
		return Config{}, List{}, Error("package_incomplete")
	}
	defer in.Close()
	data, err := io.ReadAll(io.LimitReader(in, 1<<20))
	if err != nil {
		return Config{}, List{}, Error("package_damaged")
	}
	c, err := ParseConfig(data)
	if err != nil {
		return c, List{}, err
	}
	issued, err := listIssued(p.List)
	if err != nil {
		return c, List{}, err
	}
	l, err := ReadList(p.List, c, issued) // a setup file may be older than its list allows; the first check goes on from there
	if err != nil {
		return c, l, err
	}
	return c, l, sameSum(p.Zip, l.Package)
}

// Setup installs, updates or repairs from a setup file, and starts the app.
func (s *Store) Setup(p Payload, c Config, l List) error {
	checking, err := s.lock(checkIn, time.Second)
	if err != nil { // an update check is under way: this replaces it
		s.Host.Stop(s.Root, 0)
		if checking, err = s.lock(checkIn, 30*time.Second); err != nil {
			return err
		}
	}
	defer checking()
	old, had := s.pointer()
	if !had || Compare(l.Version, old.Current) >= 0 {
		if err := s.stage(p.Zip, l, c); err != nil {
			return err
		}
		if err := s.install(l, had); err != nil {
			return err
		}
	} // an older setup file changes nothing: it starts what is there
	now, ok := s.pointer()
	if !ok {
		return Error("not_installed")
	}
	inUse, err := s.config(now.Current)
	if err != nil {
		return err
	}
	s.step("register")
	if err := s.Host.Register(inUse, s.Root, now.Current, true); err != nil {
		return Error("register")
	}
	s.step("registered")
	if _, err := s.Host.Start(s.path(starter)); err != nil {
		return Error("start")
	}
	return nil
}

func (s *Store) install(l List, had bool) error {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return err
	}
	defer free()
	if st := s.state(); l.Serial > st.Serial {
		st.Serial = l.Serial
		if err := s.writeJSON(stateIn, st); err != nil {
			return err
		}
	}
	if p, _ := s.pointer(); had && s.Host.Running(s.path("versions")) > 0 {
		if Compare(l.Version, p.Current) == 0 {
			return s.setStarter(p.Current, false)
		}
		return s.writeJSON(readyIn, ready{l.Version}) // the person is working: the app says that an update is ready
	}
	if err := s.switchTo(l.Version); err != nil {
		return err
	}
	s.clean("")
	return nil
}

// Remove takes everything away that Setup and the app made; received files are in the person's Downloads and stay.
// The starter goes last but one and Windows' entry last, so a removal that was cut off can be asked for again.
func (s *Store) Remove() error {
	p, ok := s.pointer()
	c, err := s.config(p.Current)
	if !ok || err != nil {
		c = Config{Product: filepath.Base(s.Root)}
	}
	s.step("unregister")
	if s.Host.Unregister(c, false) != nil {
		return Error("register")
	}
	s.Host.Stop(s.Root, 0)
	entries, err := os.ReadDir(s.Root)
	if gone(err) != nil {
		return Error("disk")
	}
	for _, e := range entries {
		if e.Name() != starter {
			s.step("remove " + e.Name())
			if retry(func() error { return os.RemoveAll(s.path(e.Name())) }) != nil {
				return Error("disk")
			}
		}
	}
	s.step("remove the starter")
	if retry(func() error { return os.RemoveAll(s.Root) }) != nil {
		return Error("disk")
	}
	s.step("remove Windows' entry")
	if s.Host.Unregister(c, true) != nil {
		return Error("register")
	}
	return nil
}

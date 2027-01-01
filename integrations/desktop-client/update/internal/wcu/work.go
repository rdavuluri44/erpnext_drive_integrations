package wcu

import (
	"context"
	"encoding/binary"
	"encoding/json"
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
// It gives the version that waits, or "". How it went is kept in update-status.json, so that a PC which gets no updates
// does not stay unnoticed.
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
	var said List // only a list that was good
	v, err := s.check(ctx, f, now, p, &said)
	s.report(func(st *Status) {
		st.LastTry, st.Reason = stamp(now), Code(err)
		if said.Version != "" {
			st.Offered, st.ListIssued = said.Version, stamp(said.Issued)
		}
		if err == nil {
			st.LastGood = st.LastTry
			if v == "" && Compare(said.Version, p.Current) > 0 {
				st.Reason = "version_failed" // it did not come up on this PC
			}
		}
	})
	return v, err
}

// Status is update-status.json. Times are the PC's own, in UTC; codes and versions only, no address and no person.
type Status struct {
	Version    string `json:"version"` // what was started last
	Channel    string `json:"channel"`
	Paused     bool   `json:"paused"`
	Offered    string `json:"offered"`     // the version in the last good list
	ListIssued string `json:"list_issued"` // when that list was signed
	LastGood   string `json:"last_good"`   // the last check without any failure, its download included; "" for never
	LastTry    string `json:"last_try"`
	Reason     string `json:"reason"` // of the last try: "ok", "version_failed", "not_checked" or a code
}

func stamp(t time.Time) string { return t.UTC().Format(time.RFC3339) }

func (s *Store) report(change func(*Status)) {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return
	}
	defer free()
	s.writeStatus(change)
}

// writeStatus needs the lock. A failure here stops nothing: last_good then grows old, which says the same.
func (s *Store) writeStatus(change func(*Status)) {
	var old Status
	if !s.readJSON(statusIn, &old) {
		old = Status{}
	}
	st := old
	if p, ok := s.pointer(); ok {
		st.Version, st.Paused = p.Current, s.exists(pausedIn)
		if c, err := s.config(p.Current); err == nil {
			st.Channel = c.Channel
		}
	}
	if st.Reason == "" {
		st.Reason = "not_checked"
	}
	change(&st)
	if st != old {
		s.writeJSON(statusIn, st)
	}
}

func (s *Store) check(ctx context.Context, f Fetcher, now time.Time, p pointer, said *List) (string, error) {
	c, err := s.config(p.Current)
	if err != nil {
		return "", err
	}
	data, err := f.List(ctx, c.UpdateURL)
	if err != nil {
		return "", err
	}
	boot := s.Host.Uptime()
	known := s.trust(c).passed(now, boot)
	l, phones, err := ReadList(data, c, known, now)
	if !phones.Wait.Read.Equal(known.Wait.Read) {
		phones.Wait.Boot = boot
	}
	if kept := s.keepPhones(c, phones); err == nil {
		err = kept
	}
	if err != nil {
		return "", err
	}
	want, err := s.note(l, now)
	if err != nil {
		return "", err
	}
	*said = l
	if !want {
		s.tidy("")
		return "", nil
	}
	var r ready
	if s.readJSON(readyIn, &r) && r.Version == l.Version && s.state().Held.Version != l.Version && s.from(l.Version, l.Package.SHA256) {
		if sum, err := s.offered(l.Version, r.Setup); err == nil && sum == l.Package.SHA256 {
			return l.Version, nil
		}
	}
	// Only a setup file, which a person starts here, brings another beginning of the phones. An update cannot, whoever signed it.
	ours := func(in Config) error {
		if !phones.ancestor(in.Phones.Sum(), phones.now(c, now), chainOf(data)) {
			return Error("package_phones")
		}
		return nil
	}
	err = s.verify(l.Version, l.Package.SHA256)
	if Code(err) == "file_in_use" { // it may be whole: the next check looks again
		unlock, busy := s.lock(lockIn, 30*time.Second)
		if busy != nil {
			return "", busy
		}
		long := s.stillHeld(l.Version, now)
		unlock()
		if !long {
			return "", err
		}
	}
	if err != nil {
		if s.Host.Free(s.Root) < uint64(l.Package.Size)*4 {
			return "", Error("disk_full")
		}
		s.step("download")
		file, err := f.Package(ctx, c.UpdateURL, l.Package, s.path(downloadIn))
		if err != nil {
			return "", err
		}
		err = s.stage(file, l, c, ours)
		file.Close()
		if err != nil {
			return "", err
		}
	} else if in, err := s.config(l.Version); Code(err) == "file_in_use" {
		return "", err
	} else if err != nil || ours(in) != nil { // it lies here from a setup file that was not finished
		return "", Error("package_phones")
	}
	unlock, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return "", err
	}
	s.notHeld()
	if p, ok := s.pointer(); ok && Compare(l.Version, p.Current) > 0 { // a setup may have been faster
		err = s.offer(ready{Version: l.Version}, data)
	}
	unlock()
	if err != nil {
		return "", err
	}
	s.tidy("")
	return l.Version, nil
}

// trust is what this PC knows about the phones: what it has read or a setup file brought. The list of the package that runs counts only
// where nothing is kept: an update may carry another one, and it must not bring other phones.
func (s *Store) trust(c Config) Trust {
	var t Trust
	if !s.readJSON(phonesIn, &t) || !t.Phones.valid(c) {
		return Trust{Phones: c.Phones}
	}
	if t.Recovery != nil { // damaged on the disk: the next file brings it again
		next, err := t.Recovery.phones(c)
		if err == nil && next.valid(c) {
			_, _, err = t.verify(*t.Recovery, next, time.Time{}, false)
		}
		if err != nil || !next.valid(c) {
			t.Recovery, t.Wait = nil, Wait{}
		}
	}
	return t.sound()
}

func (s *Store) keepPhones(c Config, t Trust) error {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return err
	}
	defer free()
	if s.exists(phonesIn) && !t.newer(s.trust(c), c) {
		return nil
	}
	return s.writeJSON(phonesIn, t) // also the first one: the next version's package may carry an older list
}

// adopt takes the phones of a setup file: a later list, or a new beginning, which is always later.
func (s *Store) adopt(c Config) error {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return err
	}
	defer free()
	if known := s.trust(c); s.exists(phonesIn) && (c.Phones.Serial < known.Phones.Serial || c.Phones.Sum() == known.Phones.Sum()) {
		return nil
	}
	return s.writeJSON(phonesIn, Trust{Phones: c.Phones})
}

// keepsPhones puts the phones that this PC trusts aside before a setup file brings others. back(true) is for a setup that
// failed: the very file is there again, or none if none was. It needs no room on the disk. After a power cut the setup goes
// on when it is started again, as before; what was put aside is cleaned up then.
func (s *Store) keepsPhones() (back func(failed bool) error, err error) {
	path := s.path(phonesIn)
	aside := path + partMark + mark()
	there := s.exists(phonesIn)
	if there && os.Link(path, aside) != nil { // a disk that knows no second name for a file
		data, err := os.ReadFile(path)
		if err != nil {
			return nil, disk(err)
		}
		if err := s.write(aside, data); err != nil {
			return nil, err
		}
	}
	return func(failed bool) error {
		switch {
		case failed && there:
			if err := move(aside, path); err != nil {
				return err
			}
		case failed:
			return retry(func() error { return gone(os.Remove(path)) })
		}
		os.Remove(aside) // also after a move: of two names of one file Windows moves none
		return nil
	}, nil
}

// offer says that a version waits, and keeps the list that named its package.
func (s *Store) offer(r ready, list []byte) error {
	if err := s.write(s.path(offerIn), list); err != nil {
		return err
	}
	return s.writeJSON(readyIn, r)
}

// offered reads the kept list again, approval and all, and gives the SHA-256 of the waiting version's package. The list
// was in date when it was fetched; a PC that was off for a while still finishes its update. One approved by a phone that
// was removed since then does not count any more. setup: a person started the setup file while the program ran.
func (s *Store) offered(v string, setup bool) (string, error) {
	data, err := read(s.path(offerIn), "version_unsigned")
	if err != nil {
		return "", err
	}
	p, _ := s.pointer()
	c, err := s.config(p.Current)
	if err != nil {
		return "", err
	}
	var l List
	if setup {
		l, err = PlainList(data, c)
	} else {
		l, err = ReadKept(data, c, s.trust(c), time.Now())
	}
	if err != nil {
		return "", err
	}
	if l.Version != v {
		return "", Error("version_unsigned")
	}
	return l.Package.SHA256, nil
}

// note keeps what a good list says about this PC, and tells whether its version is wanted here.
func (s *Store) note(l List, now time.Time) (bool, error) {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return false, err
	}
	defer free()
	st := s.state()
	if l.Serial < st.Serial || (l.Serial == st.PauseSerial && l.Paused != st.Paused) {
		return false, Error("list_serial")
	}
	p, _ := s.pointer()
	if l.Serial > st.Serial || l.Serial > st.PauseSerial {
		st.Serial, st.PauseSerial, st.Paused, st.PausedBelow = l.Serial, l.Serial, l.Paused, l.PausedBelow
		if err := s.writeJSON(stateIn, st); err != nil {
			return false, err
		}
	}
	newer := Compare(l.Version, p.Current) > 0
	if newer && l.TooOldAfter != "" {
		if err := s.writeJSON(tooOldIn, tooOld{l.Version, l.TooOldAfter}); err != nil {
			return false, err
		}
	} else if _, err := os.Stat(s.path(tooOldIn)); err == nil {
		s.removeFile(tooOldIn)
	}
	if err := s.showPause(); err != nil {
		return false, err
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
// yes tells the app that it has to end now. Until then it stays open, however long that takes. When yes cannot be said, the
// app has ended by itself: then nothing is done, and the next start installs the update. Without yes (nil) the app hears
// nothing and ends itself.
func (s *Store) Apply(grace time.Duration, yes func() error) error {
	begin, gone := time.Now(), false
	err := s.apply(grace, func() error {
		if yes == nil {
			return nil
		}
		if yes() != nil {
			return Error("app_gone")
		}
		gone = true
		return nil
	})
	if yes == nil {
		gone = time.Since(begin) > slowAnswer
	}
	if err != nil && gone { // the app no longer waits for a "no": it must not stay away
		for end := time.Now().Add(15 * time.Second); s.Host.Running(s.path("versions")) > 0 && time.Now().Before(end); {
			time.Sleep(200 * time.Millisecond)
		}
		s.Left = err
		if s.Host.Running(s.path("versions")) == 0 {
			if Code(err) == "still_running" { // not any more, and the starter finishes the update
				s.Left = nil
			}
			s.Host.Start(s.path(starter))
		}
	}
	return err
}

// slowAnswer: an app that did not ask for the yes ends itself when it has heard nothing for 2 seconds after it asked for the switch.
var slowAnswer = 1500 * time.Millisecond

func (s *Store) apply(grace time.Duration, yes func() error) error {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return err
	}
	v, sum, err := s.waiting()
	if err != nil {
		free()
		return err
	}
	if err := yes(); err != nil {
		free()
		return err
	}
	if !s.Host.Stop(s.path("versions"), grace) {
		free()
		return Error("still_running")
	}
	if err = s.switchTo(v, sum); err != nil {
		s.Log("apply", err) // the version that is there starts again
	}
	free()
	if _, err := s.Host.Start(s.path(starter)); err != nil {
		return startFailed(err)
	}
	return nil
}

// waiting gives the version that waits, and the SHA-256 of its package from its list.
func (s *Store) waiting() (string, string, error) {
	var r ready
	data, err := read(s.path(readyIn), "nothing_ready")
	if err != nil {
		return "", "", err
	}
	if json.Unmarshal(data, &r) != nil || !versionRE.MatchString(r.Version) {
		return "", "", Error("nothing_ready")
	}
	if p, ok := s.pointer(); ok && Compare(r.Version, p.Current) <= 0 {
		s.removeFile(readyIn)
		return "", "", Error("older")
	}
	sum, err := s.offered(r.Version, r.Setup)
	if err == nil {
		err = s.verify(r.Version, sum)
	}
	if err != nil {
		if Code(err) == "file_in_use" { // it waits on, and the next check looks at it. Only a check begins a new day
			if s.state().Held.Version != r.Version {
				s.stillHeld(r.Version, time.Now())
			}
		} else { // the next check fetches it again
			s.removeFile(readyIn)
		}
		return "", "", err
	}
	return r.Version, sum, nil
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

// leftGrace is what programs without their app get to end by themselves: the node may be writing its state.
const leftGrace = 3 * time.Second

func (s *Store) launchOnce(args []string) (again bool, err error) {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return false, err
	}
	defer func() { free() }()
	running := s.Host.Running(s.path("versions")) > 0
	if !running {
		if v, sum, err := s.waiting(); err == nil {
			var err error = Error("still_running")
			if s.Host.Stop(s.path("versions"), leftGrace) { // helpers and a node of an app that crashed, or that is just ending
				err = s.switchTo(v, sum)
			}
			if err != nil {
				s.Log("finish", err) // the version that is there still starts
				s.Left = err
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
			s.Left = Error("version_failed")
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
	s.showPause()
	s.writeStatus(func(*Status) {})
	s.step("start the app")
	proc, err := s.Host.Start(s.program(p.Current), args...)
	if err != nil && !watch {
		return false, startFailed(err)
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

func startFailed(err error) error {
	if full := disk(err); full == Error("disk_full") {
		return full
	}
	return Error("start")
}

func (s *Store) registerAgain(v string) {
	if c, err := s.config(v); err == nil {
		s.Log("register", s.Host.Register(c, s.Root, v, false))
	}
}

// Payload is what a setup file carries behind the program: the package and its list, not approved: the person who starts
// the file decides. What comes later over the network needs the approval.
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

// Open reads the package's settings and checks the package against its own list: a setup file that was damaged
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
	l, err := PlainList(p.List, c) // a setup file may be older than its list allows; the first check goes on from there
	if err != nil {
		return c, l, err
	}
	return c, l, sameSum(p.Zip, l.Package)
}

// Setup installs, updates or repairs from a setup file, and starts the app. An error after something was changed says so (changed).
func (s *Store) Setup(p Payload, c Config, l List) (err error) {
	done := false
	defer func() {
		if err != nil && done {
			err = changed{err}
		}
	}()
	checking, err := s.lock(checkIn, time.Second)
	if err != nil { // an update check is under way: this replaces it, and closes the program too
		if err := s.fits(p, c, l); err != nil {
			return err
		}
		done = s.Host.Running(s.path("versions")) > 0
		s.Host.Stop(s.Root, 0)
		if checking, err = s.lock(checkIn, 30*time.Second); err != nil {
			return err
		}
	}
	defer checking()
	old, had := s.pointer()
	if err := s.otherChannel(old, had, c); err != nil {
		return err
	}
	if !had || Compare(l.Version, old.Current) >= 0 {
		if err := s.stage(p.Zip, l, c, nil); err != nil {
			done = done || had && !s.usable(old.Current) // it was the damaged one, and its place is empty now
			return err
		}
		back, err := s.keepsPhones()
		if err != nil {
			return err
		}
		if err = s.adopt(c); err == nil {
			err = s.install(l, p.List, had)
		}
		if again := back(err != nil); again != nil {
			done = true // the phones are not as they were
		}
		if err != nil {
			return err
		}
		done = true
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
	done = true
	if err := s.Host.Register(inUse, s.Root, now.Current, true); err != nil {
		return Error("register")
	}
	s.step("registered")
	if _, err := s.Host.Start(s.path(starter)); err != nil {
		return startFailed(err)
	}
	return nil
}

// otherChannel: a trial stays apart from a release. Remove the one before the other is installed.
func (s *Store) otherChannel(old pointer, had bool, c Config) error {
	if !had {
		return nil
	}
	in, err := s.config(old.Current)
	if Code(err) == "file_in_use" {
		return err
	}
	if (err == nil && in.Channel != c.Channel) || (err != nil && c.Channel == TrialChannel) {
		return Error("other_channel")
	}
	return nil
}

// fits is what can be known before anything is closed: the right channel, and room on the disk.
func (s *Store) fits(p Payload, c Config, l List) error {
	old, had := s.pointer()
	if err := s.otherChannel(old, had, c); err != nil || had && Compare(l.Version, old.Current) < 0 {
		return err
	}
	_, total, err := CheckZip(p.Zip, l.Package.Size)
	if err != nil || s.verify(l.Version, l.Package.SHA256) == nil {
		return err
	}
	return s.room(total)
}

func (s *Store) install(l List, list []byte, had bool) error {
	free, err := s.lock(lockIn, 30*time.Second)
	if err != nil {
		return err
	}
	defer free()
	if p, _ := s.pointer(); had && s.Host.Running(s.path("versions")) > 0 {
		if Compare(l.Version, p.Current) == 0 {
			return s.setStarter(p.Current, false)
		}
		return s.offer(ready{Version: l.Version, Setup: true}, list) // the person is working: the app says that an update is ready
	}
	if err := s.switchTo(l.Version, l.Package.SHA256); err != nil {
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

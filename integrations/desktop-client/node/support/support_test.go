package support

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"io"
	"math/rand/v2"
	"net"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"tailscale.com/client/tailscale/apitype"
	"tailscale.com/tailcfg"
)

// fakeWindow stands in for the window.
type fakeWindow struct {
	mu    sync.Mutex
	w, h  int
	pix   []byte
	ok    bool
	grabs int
	hang  chan struct{} // when set, grab waits for it
}

func (f *fakeWindow) grab(uintptr) (frame, bool) {
	f.mu.Lock()
	hang := f.hang
	f.grabs++
	f.mu.Unlock()
	if hang != nil {
		<-hang
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	return frame{w: f.w, h: f.h, pix: bytes.Clone(f.pix)}, f.ok
}
func (f *fakeWindow) close() {}

// paint fills a rectangle with a colour 0xRRGGBB.
func (f *fakeWindow) paint(a rect, c uint32) {
	f.mu.Lock()
	defer f.mu.Unlock()
	for y := a.y0; y < a.y1; y++ {
		for x := a.x0; x < a.x1; x++ {
			binary.LittleEndian.PutUint32(f.pix[(y*f.w+x)*4:], c|0xFF000000)
		}
	}
}

func (f *fakeWindow) size(w, h int) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.w, f.h, f.pix = w, h, make([]byte, w*h*4)
	for i := range w * h { // a different colour in nearly every pixel, some areas flat, some with few colours
		c := uint32(i * 2654435761 >> 8)
		if x, y := i%w, i/w; y < h/3 {
			c = 0x203040
		} else if y < h/2 {
			c = uint32(x/3%5) * 0x102030
		} else if x < w/3 {
			c = uint32(x/9) * 0x010203
		}
		binary.LittleEndian.PutUint32(f.pix[i*4:], c&0xFFFFFF)
	}
}

// fakeERP answers as support_help/device_api.py does.
type fakeERP struct {
	mu       sync.Mutex
	s        State
	silent   bool // no answer
	refuse   bool // the answer is not taken
	grants   int  // seconds of a view
	answers  []string
	asked    int
	answered chan string
}

func (e *fakeERP) View(context.Context, string) (State, error) {
	e.mu.Lock()
	defer e.mu.Unlock()
	e.asked++
	if e.silent {
		return State{}, errors.New("no answer")
	}
	out := e.s
	out.Challenge = strconv.Itoa(e.asked)
	return out, nil
}

func (e *fakeERP) Answer(_ context.Context, _, challenge, word string) (bool, error) {
	e.mu.Lock()
	defer e.mu.Unlock()
	if challenge != strconv.Itoa(e.asked) {
		return false, nil // only the newest is good here
	}
	e.answers = append(e.answers, word)
	if e.refuse {
		return false, nil
	}
	if word == "allow" {
		e.s.State, e.s.Seconds = "allowed", max(1, e.grants)
	} else if word == "no_answer" {
		e.s.Allowed, e.s.Reason = false, word
	} else {
		e.s = State{State: "ended", Reason: strings.TrimPrefix(word, "ended:")}
	}
	return true, nil
}

func (e *fakeERP) set(f func(*State)) { e.mu.Lock(); f(&e.s); e.mu.Unlock() }

func (e *fakeERP) said() string {
	e.mu.Lock()
	defer e.mu.Unlock()
	return strings.Join(e.answers, ", ")
}

const viewID, secret = "cccccccccccccccccccccccccccccccc", "abababababababababababababababababababababababababababababababab"

func hashOf(s string) string { sum := sha256.Sum256([]byte(s)); return hex.EncodeToString(sum[:]) }

type rig struct {
	*Support
	t    *testing.T
	win  *fakeWindow
	erp  *fakeERP
	ln   net.Listener
	msgs chan Message
	mu   sync.Mutex
	log  []Entry
	who  *apitype.WhoIsResponse
	seq  int64
}

func relay(tags ...string) *apitype.WhoIsResponse {
	return &apitype.WhoIsResponse{Node: &tailcfg.Node{Name: "support-relay.example.com.", Tags: tags}, UserProfile: &tailcfg.UserProfile{LoginName: "tagged-devices"}}
}

func newRig(t *testing.T, more ...func(*Support)) *rig {
	r := &rig{t: t, win: &fakeWindow{ok: true}, msgs: make(chan Message, 100), who: relay(RelayTag),
		erp: &fakeERP{grants: 3600, s: State{Allowed: true, State: "taken", Helper: "Priya", SecretSHA256: hashOf(secret), AnswerSeconds: 30}}}
	r.win.size(300, 200)
	o := Options{ERP: r.erp, Title: "Windows client",
		WhoIs: func(context.Context, string) (*apitype.WhoIsResponse, error) {
			r.mu.Lock()
			defer r.mu.Unlock()
			if r.who == nil {
				return nil, errors.New("unknown")
			}
			return r.who, nil
		},
		Send:   func(m Message) { r.msgs <- m },
		Record: func(e Entry) { r.mu.Lock(); r.log = append(r.log, e); r.mu.Unlock() }}
	s, err := newSupport(o, func() (source, error) { return r.win, nil }, func(uintptr) (int, int) {
		r.win.mu.Lock()
		defer r.win.mu.Unlock()
		return r.win.w, r.win.h
	})
	if err != nil {
		t.Fatal(err)
	}
	for _, f := range more {
		f(s)
	}
	r.Support = s
	if r.ln, err = net.Listen("tcp", "127.0.0.1:0"); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- s.Serve(r.ln) }()
	t.Cleanup(func() {
		s.Close()
		if err := <-done; err != nil {
			t.Error("Serve:", err)
		}
	})
	s.Window(7, true)
	return r
}

func (r *rig) dial() *viewer {
	c, err := net.Dial("tcp", r.ln.Addr().String())
	if err != nil {
		r.t.Fatal(err)
	}
	r.t.Cleanup(func() { c.Close() })
	return &viewer{c: c}
}

// relayed is a connection as the relay makes it.
func (r *rig) relayed(id, secret string) *viewer {
	v := r.dial()
	io.WriteString(v.c, "support-v1 "+id+" "+secret+"\n")
	return v
}

// allowed: the request is open and the person pressed Allow; the bar is not there yet.
func (r *rig) allowed() {
	r.t.Helper()
	r.Open(viewID)
	r.next("support_ask")
	r.Answer(viewID, true)
	r.next("support_started")
}

// covered sends a cover and waits for its answer.
func (r *rig) covered(all bool, boxes ...[4]int) {
	r.t.Helper()
	r.seq++
	r.Cover(r.seq, all, boxes)
	if m := r.next("support_cover_ok"); m.Seq != r.seq || m.ID != viewID {
		r.t.Fatalf("%+v, want %d", m, r.seq)
	}
}

func (r *rig) next(kind string) Message {
	r.t.Helper()
	select {
	case m := <-r.msgs:
		if m.T != kind {
			r.t.Fatalf("got %+v, want %s", m, kind)
		}
		return m
	case <-time.After(5 * time.Second):
		r.t.Fatalf("no %s", kind)
	}
	return Message{}
}

func (r *rig) quiet() {
	r.t.Helper()
	select {
	case m := <-r.msgs:
		r.t.Fatalf("unexpected %+v", m)
	case <-time.After(100 * time.Millisecond):
	}
}

func (r *rig) answers() string {
	r.mu.Lock()
	defer r.mu.Unlock()
	var out []string
	for _, e := range r.log {
		out = append(out, e.Answer)
	}
	return strings.Join(out, ", ")
}

func (r *rig) wantLog(want string) {
	r.t.Helper()
	for range 100 {
		if r.answers() == want {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	r.t.Fatalf("log %q, want %q", r.answers(), want)
}

// closed: the server closes without a single byte.
func (v *viewer) closed(t *testing.T) {
	t.Helper()
	v.c.SetReadDeadline(time.Now().Add(5 * time.Second))
	n, err := v.c.Read(make([]byte, 1))
	var ne net.Error
	if n != 0 || err == nil || errors.As(err, &ne) && ne.Timeout() {
		t.Fatalf("read %d bytes, %v; want a closed connection", n, err)
	}
}

// ends: the server closes, whatever it sent before.
func (v *viewer) ends(t *testing.T) {
	t.Helper()
	v.c.SetReadDeadline(time.Now().Add(5 * time.Second))
	_, err := io.Copy(io.Discard, v.c)
	var ne net.Error
	if errors.As(err, &ne) && ne.Timeout() {
		t.Fatal("still open")
	}
}

// open is an allowed view, uncovered and ready for requests.
func (r *rig) open(encodings ...int32) (*viewer, string) {
	r.t.Helper()
	r.allowed()
	v := r.relayed(viewID, secret)
	r.Bar(viewID, true)
	if err := v.handshake(); err != nil {
		r.t.Fatal(err)
	}
	v.encodings(encodings...)
	r.covered(false)
	return v, viewID
}

func (v *viewer) same(f *fakeWindow) bool {
	f.mu.Lock()
	defer f.mu.Unlock()
	if v.w != f.w || v.h != f.h {
		return false
	}
	for i, p := range v.pix {
		if binary.LittleEndian.Uint32(f.pix[i*4:])&0xFFFFFF != p {
			return false
		}
	}
	return true
}

func (v *viewer) blank() bool {
	for _, p := range v.pix {
		if p != greyPixel {
			return false
		}
	}
	return true
}

// faster is the timing for the tests that wait for pictures.
func faster(change func(*timing)) func(*Support) {
	return func(s *Support) {
		s.time.fastest, s.time.slowest, s.time.coverWait = 5*time.Millisecond, 10*time.Millisecond, 20*time.Second
		if change != nil {
			change(&s.time)
		}
	}
}

// Only the relay's own tag, only the line, only the secret of an allowed view, and only once.
func TestWhoIsHeard(t *testing.T) {
	person := relay()
	person.UserProfile.LoginName = "boss@example.com"
	for name, who := range map[string]*apitype.WhoIsResponse{
		"an administrator": person, "an administrator's device": relay("tag:admin"), "a thin client": relay("tag:thinclient"),
		"two tags": relay(RelayTag, "tag:admin"), "nearly the tag": relay("tag:support-relay2"), "unknown to the network": nil,
		"no node": {UserProfile: person.UserProfile},
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t)
			r.allowed()
			r.Bar(viewID, true)
			r.mu.Lock()
			r.who = who
			r.mu.Unlock()
			r.relayed(viewID, secret).closed(t)
			r.quiet()
			r.wantLog("accept, refused: not the relay")
		})
	}
	other := strings.Repeat("0", 32)
	for name, line := range map[string]string{
		"another secret": "support-v1 " + viewID + " " + strings.Repeat("0", 64) + "\n", "another view": "support-v1 " + other + " " + secret + "\n",
		"the hash": "support-v1 " + viewID + " " + hashOf(secret) + "\n",
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t)
			r.allowed()
			r.Bar(viewID, true)
			v := r.dial()
			io.WriteString(v.c, line)
			v.closed(t)
			r.wantLog("accept, refused: no such view")
		})
	}
	for name, line := range map[string]string{
		"another word": "support-v2 " + viewID + " " + secret + "\n", "no line feed": "support-v1 " + viewID + " " + secret + "R",
		"web": strings.Repeat("GET / HTTP/1.1\r\n", 10),
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t)
			r.allowed()
			v := r.dial()
			io.WriteString(v.c, line)
			v.ends(t)
			r.wantLog("accept, refused: not our line")
		})
	}
}

func TestTheSecretIsGoodOnceAndOnlyAfterAllow(t *testing.T) {
	r := newRig(t, faster(nil))
	r.relayed(viewID, secret).closed(t) // nothing is open
	r.wantLog("refused: no such view")
	r.Open(viewID)
	r.next("support_ask")
	r.relayed(viewID, secret).closed(t) // the question is
	r.Answer(viewID, true)
	r.next("support_started")
	first := r.relayed(viewID, secret)
	r.wantLog("refused: no such view, refused: no such view, accept")
	time.Sleep(50 * time.Millisecond)
	r.relayed(viewID, secret).closed(t) // a second time
	r.Bar(viewID, true)
	if err := first.handshake(); err != nil {
		t.Fatal(err)
	}
	r.End(viewID)
	first.ends(t)
	if m := r.next("support_ended"); m.Reason != "ended_person" {
		t.Fatal(m)
	}
	r.relayed(viewID, secret).closed(t)
	if got := r.erp.said(); got != "allow, ended:ended_person" {
		t.Fatal(got)
	}
}

// Whoever takes hold of the listening port never keeps the others out for long.
func TestSilentConnections(t *testing.T) {
	r := newRig(t)
	r.allowed()
	for range maxCallers + 3 {
		r.dial()
	}
	time.Sleep(50 * time.Millisecond)
	r.relayed(viewID, secret).closed(t) // all places are taken for the moment
	r.quiet()
}

func TestTheERPDecides(t *testing.T) {
	for name, c := range map[string]struct {
		change      func(*fakeERP)
		log, reason string
	}{
		"not allowed":   {func(e *fakeERP) { e.s = State{State: "ended", Reason: "cancelled"} }, "refused: not allowed by the ERP", "cancelled"},
		"no answer":     {func(e *fakeERP) { e.silent = true }, "refused: the ERP gave no answer", "lost"},
		"runs already":  {func(e *fakeERP) { e.s.State = "allowed" }, "refused: not allowed by the ERP", "lost"},
		"no hash":       {func(e *fakeERP) { e.s.SecretSHA256 = "" }, "refused: not allowed by the ERP", "not_allowed"},
		"nobody's name": {func(e *fakeERP) { e.s.Helper = "\u202e \n" }, "refused: the helper has no name", "not_allowed"},
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t)
			c.change(r.erp)
			r.Open(viewID)
			if m := r.next("support_ended"); m.ID != viewID || m.Reason != c.reason {
				t.Fatalf("%+v", m)
			}
			r.wantLog(c.log)
		})
	}
	t.Run("an id that is none", func(t *testing.T) {
		r := newRig(t)
		for _, id := range []string{"", "x", strings.Repeat("C", 32), viewID + "0", viewID[:31] + "\n"} {
			r.Open(id)
		}
		r.quiet()
	})
}

func TestNamesAreOneShortLine(t *testing.T) {
	got := clean(" a\nb\u202ec\x00" + strings.Repeat("x", 500))
	if !strings.HasPrefix(got, "abcx") || len(got) != maxName {
		t.Fatalf("%q", got)
	}
}

func TestConsent(t *testing.T) {
	for name, c := range map[string]struct {
		do                  func(r *rig)
		log, reason, answer string
	}{
		"decline":         {func(r *rig) { r.Answer(viewID, false); r.Answer(viewID, true) }, "declined", "declined", "decline"},
		"no answer":       {func(*rig) {}, "no_answer", "no_answer", "no_answer"},
		"wrong id":        {func(r *rig) { r.Answer("0", true); r.Answer("", true) }, "no_answer", "no_answer", "no_answer"},
		"end":             {func(r *rig) { r.End(viewID) }, "ended_person", "ended_person", "ended:ended_person"},
		"the page leaves": {func(r *rig) { r.PageGone() }, "lost", "lost", "ended:lost"},
		"signed out":      {func(r *rig) { r.SignedOut() }, "signed_out", "signed_out", "ended:signed_out"},
		"out, allow":      {func(r *rig) { r.SignedOut(); r.Answer(viewID, true) }, "signed_out", "signed_out", "ended:signed_out"},
		"let go":          {func(r *rig) { r.erp.set(func(s *State) { *s = State{State: "ended", Reason: "ended_helper"} }) }, "ended_helper", "ended_helper", ""},
		"another helper": {func(r *rig) {
			r.erp.set(func(s *State) { s.Helper = "Ravi" })
			r.Answer(viewID, true)
		}, "refused: the question was over", "not_allowed", ""},
		"another question": {func(r *rig) {
			r.erp.set(func(s *State) { s.SecretSHA256 = hashOf("x") })
			r.Answer(viewID, true)
		}, "refused: the question was over", "not_allowed", ""},
		"another helper, seen while asking": {func(r *rig) { r.erp.set(func(s *State) { s.Helper = "Ravi" }) }, "not_allowed", "not_allowed", ""},
		"another secret, seen while asking": {func(r *rig) { r.erp.set(func(s *State) { s.SecretSHA256 = hashOf("x") }) }, "not_allowed", "not_allowed", ""},
		"another attempt, and the person declines the old one": {func(r *rig) {
			r.erp.set(func(s *State) { s.SecretSHA256 = hashOf("x") })
			r.Answer(viewID, false)
		}, "declined", "declined", ""},
		"no hash ends nothing": {func(r *rig) {
			r.erp.set(func(s *State) { s.SecretSHA256 = "" })
			time.Sleep(150 * time.Millisecond)
			r.quiet()
			r.End(viewID)
		}, "ended_person", "ended_person", "ended:ended_person"},
		"the ERP says no to Allow": {func(r *rig) {
			r.erp.mu.Lock()
			r.erp.refuse = true
			r.erp.mu.Unlock()
			r.Answer(viewID, true)
		}, "refused: the ERP did not take the answer", "lost", "allow"},
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, func(s *Support) { s.time.consent, s.time.lookEvery = 300*time.Millisecond, 40*time.Millisecond })
			r.Open(viewID)
			if m := r.next("support_ask"); m.Name != "Priya" || m.ID != viewID {
				t.Fatalf("%+v", m)
			}
			r.relayed(viewID, secret).closed(t)
			r.wantLog("refused: no such view")
			c.do(r)
			if m := r.next("support_ended"); m.ID != viewID || m.Reason != c.reason {
				t.Fatalf("%+v", m)
			}
			r.quiet()
			r.wantLog("refused: no such view, " + c.log)
			if got := r.erp.said(); got != c.answer {
				t.Fatalf("told the ERP %q, want %q", got, c.answer)
			}
			if r.win.grabs != 0 {
				t.Fatal("the window was read without Allow")
			}
		})
	}
}

func TestOneAtATimeAndAskedEachTime(t *testing.T) {
	r := newRig(t)
	r.Open(viewID)
	r.next("support_ask")
	r.Open(viewID) // told twice: still one question
	other := strings.Repeat("0", 32)
	r.Open(other)
	if m := r.next("support_ended"); m.ID != other || m.Reason != "not_allowed" {
		t.Fatalf("%+v", m)
	}
	r.quiet()
	r.End("0") // another id ends nothing
	r.quiet()
	r.End("")
	r.next("support_ended")
	r.erp.set(func(s *State) {
		*s = State{Allowed: true, State: "taken", Helper: "Priya", SecretSHA256: hashOf(secret)}
	})
	r.Open(viewID) // the helper asks again: the person is asked again
	r.next("support_ask")
}

// The ERP while somebody looks.
func TestTheERPDuringAView(t *testing.T) {
	quick := faster(func(w *timing) { w.askEvery, w.yesAge = 30*time.Millisecond, 300*time.Millisecond })
	for name, c := range map[string]struct {
		change func(*fakeERP)
		reason string
	}{
		"ended by the helper": {func(e *fakeERP) { e.s = State{State: "ended", Reason: "ended_helper"} }, "ended_helper"},
		"no right any more":   {func(e *fakeERP) { e.s = State{State: "ended", Reason: "not_allowed"} }, "not_allowed"},
		"silent":              {func(e *fakeERP) { e.silent = true }, "lost"},
		"time limit":          {func(e *fakeERP) { e.s = State{State: "ended", Reason: "time_limit"} }, "time_limit"},
		"another helper":      {func(e *fakeERP) { e.s.Helper = "Ravi" }, "not_allowed"},
		"another secret":      {func(e *fakeERP) { e.s.SecretSHA256 = hashOf("x") }, "not_allowed"},
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, quick)
			v, _ := r.open(16)
			time.Sleep(600 * time.Millisecond) // twice the age of one yes: each new one counts
			r.quiet()
			r.erp.mu.Lock()
			c.change(r.erp)
			r.erp.mu.Unlock()
			v.ends(t)
			if m := r.next("support_ended"); m.Reason != c.reason {
				t.Fatalf("%+v", m)
			}
		})
	}
	t.Run("no hash ends nothing", func(t *testing.T) {
		r := newRig(t, quick)
		r.open(16)
		r.erp.set(func(s *State) { s.SecretSHA256 = "" })
		time.Sleep(600 * time.Millisecond)
		r.quiet()
	})
	t.Run("sixty minutes at most, whatever the ERP says", func(t *testing.T) {
		if maxSession != time.Hour {
			t.Fatal(maxSession)
		}
	})
	t.Run("our own clock ends it too", func(t *testing.T) {
		r := newRig(t, faster(func(w *timing) { w.askEvery = time.Hour }))
		r.erp.grants = 1
		r.allowed()
		r.Window(7, false)
		if m := r.next("support_ended"); m.Reason != "time_limit" {
			t.Fatalf("%+v", m)
		}
	})
	t.Run("the relay leaves", func(t *testing.T) {
		r := newRig(t, faster(nil))
		v, _ := r.open(16)
		v.c.Close()
		if m := r.next("support_ended"); m.Reason != "lost" {
			t.Fatalf("%+v", m)
		}
		if got := r.erp.said(); got != "allow, ended:lost" {
			t.Fatal(got)
		}
	})
	t.Run("the relay never comes", func(t *testing.T) {
		r := newRig(t, faster(func(w *timing) { w.relayWait = 100 * time.Millisecond }))
		r.allowed()
		if m := r.next("support_ended"); m.Reason != "lost" {
			t.Fatalf("%+v", m)
		}
	})
}

// ---- covering ----

func TestStartsCovered(t *testing.T) {
	r := newRig(t, faster(nil))
	r.allowed()
	v := r.relayed(viewID, secret)
	r.Bar(viewID, true)
	if err := v.handshake(); err != nil {
		t.Fatal(err)
	}
	v.encodings(16, -223)
	v.request(false)
	if err := v.update(5 * time.Second); err != nil || !v.blank() || v.covered != "all" {
		t.Fatal("not covered", err, v.covered)
	}
	if r.win.grabs != 0 {
		t.Fatal("the window was read while everything was covered")
	}
}

func TestBoxesArePaintedBeforeAnythingLeaves(t *testing.T) {
	for name, enc := range map[string][]int32{"raw": {0, -223}, "zrle": {16, -223}} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, faster(nil))
			v, _ := r.open(enc...)
			r.covered(false, [4]int{10, 20, 100, 50}, [4]int{250, 150, 500, 500}, [4]int{-20, -20, 25, 25}, [4]int{5, 5, 0, 9})
			inside := func(x, y int) bool {
				return x >= 10 && x < 110 && y >= 20 && y < 70 || x >= 250 && y >= 150 || x < 5 && y < 5
			}
			v.request(false)
			if err := v.settle(); err != nil || v.covered != "part" {
				t.Fatal(err, v.covered)
			}
			for y := range v.h {
				for x := range v.w {
					want := at(frame{w: r.win.w, h: r.win.h, pix: r.win.pix}, x, y)
					if inside(x, y) {
						want = greyPixel
					}
					if got := v.pix[y*v.w+x]; got != want {
						t.Fatalf("%d,%d is %06x, want %06x", x, y, got, want)
					}
				}
			}
			r.covered(true)
			v.request(false)
			if err := v.settle(); err != nil || !v.blank() || v.covered != "all" {
				t.Fatal(err, v.covered)
			}
			r.covered(false)
			v.request(false)
			if err := v.settle(); err != nil || !v.same(r.win) || v.covered != "none" {
				t.Fatal(err, v.covered)
			}
		})
	}
}

// After the ok not one pixel of the page may come: the page is drawn only then. A slow reader, a raw picture under way.
func TestNothingOfTheNextPageAfterTheOK(t *testing.T) {
	r := newRig(t, faster(nil))
	r.win.size(1200, 900)
	v, _ := r.open(0, -223)
	const next = 0xDEAD01
	v.look = next
	gone := make(chan error, 1)
	go func() { // reads all the time, as the relay does
		for {
			v.request(true)
			if err := v.update(20 * time.Second); err != nil {
				gone <- err
				return
			}
		}
	}()
	for step := range 15 {
		time.Sleep(time.Duration(step) * time.Millisecond) // the picture is somewhere on its way
		r.covered(true)
		r.win.paint(rect{0, 0, 1200, 900}, next) // the page is drawn
		time.Sleep(60 * time.Millisecond)
		r.win.size(1200, 900) // and left again
		r.covered(false)
	}
	r.End("")
	r.next("support_ended")
	<-gone
	if v.saw {
		t.Fatal("the page was seen")
	}
}

func TestCoverSequence(t *testing.T) {
	r := newRig(t, faster(nil))
	r.Cover(1, false, nil) // nothing is open
	r.quiet()
	v, _ := r.open(16, -223)
	r.covered(true)
	r.Cover(r.seq, false, nil)   // the same number
	r.Cover(r.seq-1, false, nil) // an older one
	r.quiet()
	v.request(false)
	if err := v.settle(); err != nil || !v.blank() {
		t.Fatal("an older cover counted", err)
	}
	r.covered(false, make([][4]int, maxBoxes+1)...) // too many: everything
	if _, _, c, _ := r.view(); !c.all {
		t.Fatal("33 boxes were taken")
	}
	r.covered(false, [4]int{50, 50, -10, -10})
	if _, _, c, _ := r.view(); !c.all {
		t.Fatal("a box of no size we know was taken")
	}
	r.covered(false, [4]int{1 << 62, -1 << 62, 1 << 62, 1 << 62})
	// The next view starts covered again, whatever the last one ended with.
	r.End("")
	v.ends(t)
	r.next("support_ended")
	r.erp.set(func(s *State) {
		*s = State{Allowed: true, State: "taken", Helper: "Priya", SecretSHA256: hashOf(secret)}
	})
	r.allowed()
	if _, _, c, _ := r.view(); !c.all || c.seq != -1 {
		t.Fatalf("%+v", c)
	}
}

// Boxes are made for one size of the window: another size is grey until the page says where things are now.
func TestAnotherSizeIsCoveredUntilThePageSaysSo(t *testing.T) {
	r := newRig(t, faster(nil))
	v, _ := r.open(16, -223)
	r.covered(false, [4]int{0, 0, 10, 10})
	v.request(false)
	if err := v.settle(); err != nil || v.covered != "part" {
		t.Fatal(err, v.covered)
	}
	r.win.size(517, 131)
	v.request(true)
	if err := v.settle(); err != nil || !v.blank() || v.covered != "all" {
		t.Fatal("the old boxes were used", err, v.covered)
	}
	r.covered(false)
	v.request(true)
	if err := v.settle(); err != nil || !v.same(r.win) {
		t.Fatal("not back", err, v.w, v.h)
	}
}

// Somebody who does not read holds up the cover: the view ends, the person's page does not wait.
func TestCoverThatCannotHoldEndsTheView(t *testing.T) {
	r := newRig(t, faster(func(w *timing) { w.coverWait = 200 * time.Millisecond }))
	r.win.size(4000, 3000)
	r.allowed()
	a, b := net.Pipe() // no buffer: a write waits for a read
	defer b.Close()
	v := &viewer{c: b}
	r.cur.conn <- a
	r.Bar(viewID, true)
	if err := v.handshake(); err != nil {
		t.Fatal(err)
	}
	v.encodings(0)
	r.covered(false)
	v.request(false)
	io.ReadFull(b, make([]byte, 1000))
	r.Cover(100, true, nil)
	if m := r.next("support_ended"); m.Reason != "cover_failed" {
		t.Fatalf("%+v", m)
	}
}

func TestPictureInBothEncodings(t *testing.T) {
	for name, enc := range map[string][]int32{"raw": {0}, "zrle": {7, 16, 0, -223}} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, faster(nil))
			v, _ := r.open(enc...)
			v.request(false)
			if err := v.update(5 * time.Second); err != nil {
				t.Fatal(err)
			}
			if !v.same(r.win) {
				t.Fatal("the picture differs")
			}
			for i := range 20 { // only what changed is sent, and the zlib stream goes on
				v.request(true)
				a := rect{x0: i * 7, y0: i * 5, x1: i*7 + 30, y1: i*5 + 20}
				r.win.paint(a, uint32(i)*0x0A0B0C)
				if err := v.update(5 * time.Second); err != nil {
					t.Fatal(err)
				}
				if v.rects > 2 || !v.same(r.win) {
					t.Fatalf("step %d: %d rectangles, same %v", i, v.rects, v.same(r.win))
				}
			}
			v.request(true) // nothing changed, nothing is sent
			if err := v.update(150 * time.Millisecond); err == nil {
				t.Fatal("an update without a change")
			}
		})
	}
}

func TestPutAwayIsBlank(t *testing.T) {
	r := newRig(t, faster(nil))
	v, id := r.open(16, -223)
	v.request(false)
	if err := v.update(5 * time.Second); err != nil || !v.same(r.win) {
		t.Fatal(err)
	}
	v.request(true)
	r.Window(7, false)
	if err := v.update(5 * time.Second); err != nil || !v.blank() {
		t.Fatal("not blank", err)
	}
	r.win.paint(rect{0, 0, 300, 200}, 0xFF0000)
	v.request(true)
	if err := v.update(200 * time.Millisecond); err == nil {
		t.Fatal("something was sent while the window is put away")
	}
	r.Window(7, true)
	if err := v.update(200 * time.Millisecond); err == nil {
		t.Fatal("something was sent before the bar was back")
	}
	r.Bar(id, true)
	if err := v.update(5 * time.Second); err != nil || !v.same(r.win) {
		t.Fatal("not back", err)
	}
	r.win.mu.Lock()
	r.win.ok = false // Windows says it may not be shown, though the app did not say so yet
	r.win.mu.Unlock()
	v.request(true)
	if err := v.update(5 * time.Second); err != nil || !v.blank() {
		t.Fatal("not blank", err)
	}
}

// Put away right after the first picture's size was asked for: grey, in the size it had.
func TestPutAwayBeforeTheFirstPicture(t *testing.T) {
	r := newRig(t, faster(nil))
	r.win.ok = false
	v, _ := r.open(16)
	r.Window(7, false)
	v.request(false)
	if err := v.update(5 * time.Second); err != nil || !v.blank() || v.w != 300 || v.h != 200 {
		t.Fatal(err, v.w, v.h)
	}
}

func TestNothingBeforeTheBar(t *testing.T) {
	start := func(t *testing.T) (*rig, *viewer) {
		r := newRig(t, faster(func(w *timing) { w.barWait = 400 * time.Millisecond }))
		r.Open(viewID)
		r.next("support_ask")
		r.Bar(viewID, true) // before the view starts it says nothing
		r.Answer(viewID, true)
		r.next("support_started")
		defer time.Sleep(50 * time.Millisecond) // until it was let in
		return r, r.relayed(viewID, secret)
	}
	for name, do := range map[string]func(r *rig){
		"never said":     func(*rig) {},
		"another id":     func(r *rig) { r.Bar("0", true) },
		"said not shown": func(r *rig) { r.Bar(viewID, true); r.Window(7, false); r.Window(7, true) },
		"covers do not help": func(r *rig) {
			for i := range 10 {
				r.Cover(int64(i+1), true, nil)
				r.next("support_cover_ok")
				time.Sleep(20 * time.Millisecond)
			}
		},
	} {
		t.Run(name, func(t *testing.T) {
			r, v := start(t)
			do(r)
			if name != "said not shown" {
				v.closed(t) // not one byte
			}
			if m := r.next("support_ended"); m.Reason != "lost" {
				t.Fatalf("%+v", m)
			}
			r.wantLog("accept, session over (lost)")
			if r.win.grabs != 0 {
				t.Fatal("the window was read without the bar")
			}
		})
	}
	t.Run("End now while waiting", func(t *testing.T) {
		r, v := start(t)
		r.End(viewID)
		v.closed(t)
		r.next("support_ended")
		r.wantLog("accept, session over (ended_person)")
	})
}

func TestViewEndsWithoutTheBar(t *testing.T) {
	for name, c := range map[string]struct {
		do   func(r *rig, id string)
		ends bool
	}{
		"the bar goes":                 {func(r *rig, id string) { r.Bar(id, false) }, true},
		"it does not come back":        {func(r *rig, _ string) { r.Window(7, false); r.Window(7, true) }, true},
		"another window":               {func(r *rig, _ string) { r.Window(8, true) }, true},
		"it is back":                   {func(r *rig, id string) { r.Window(7, false); r.Window(7, true); r.Bar(id, true) }, false},
		"put away":                     {func(r *rig, _ string) { r.Window(7, false) }, false},
		"the same window told twice":   {func(r *rig, _ string) { r.Window(7, true) }, false},
		"put away, and the bar is not": {func(r *rig, id string) { r.Window(7, false); r.Bar(id, false) }, false},
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, faster(func(w *timing) { w.barWait = 200 * time.Millisecond }))
			v, id := r.open(16, -223)
			v.request(false)
			if err := v.update(5 * time.Second); err != nil || !v.same(r.win) {
				t.Fatal(err)
			}
			c.do(r, id)
			if !c.ends {
				time.Sleep(500 * time.Millisecond)
				r.quiet()
				return
			}
			v.ends(t)
			r.next("support_ended")
			r.wantLog("accept, session over (lost)")
		})
	}
}

// A window that hangs holds up neither the blank picture nor the end.
func TestHangingWindow(t *testing.T) {
	r := newRig(t, faster(nil))
	v, id := r.open(16, -223)
	v.request(false)
	if err := v.update(5 * time.Second); err != nil || !v.same(r.win) {
		t.Fatal(err)
	}
	hang := make(chan struct{})
	defer close(hang)
	r.win.mu.Lock()
	r.win.hang = hang
	r.win.mu.Unlock()
	v.request(true)
	time.Sleep(50 * time.Millisecond)
	r.Window(7, false)
	if err := v.update(time.Second); err != nil || !v.blank() {
		t.Fatal("not blank", err)
	}
	r.Window(7, true)
	r.End(id)
	v.ends(t)
	r.next("support_ended")
}

func TestWindowChangesSize(t *testing.T) {
	r := newRig(t, faster(nil))
	v, _ := r.open(16, -223)
	v.request(false)
	if err := v.update(5 * time.Second); err != nil {
		t.Fatal(err)
	}
	r.win.size(517, 131)
	r.covered(false)
	v.request(true)
	if err := v.update(5 * time.Second); err != nil || v.w != 517 || v.h != 131 {
		t.Fatal(err, v.w, v.h)
	}
	v.request(true)
	if err := v.update(5 * time.Second); err != nil || !v.same(r.win) {
		t.Fatal("the picture after the change differs", err)
	}
}

func TestSizeChangeWithoutTheViewersHelp(t *testing.T) {
	r := newRig(t, faster(nil))
	v, _ := r.open(16)
	for _, size := range [][2]int{{300, 200}, {517, 131}, {100, 400}} {
		r.win.size(size[0], size[1])
		v.request(false)
		if err := v.update(5 * time.Second); err != nil || v.w != 300 || v.h != 200 {
			t.Fatal(err, v.w, v.h)
		}
	}
}

// Keys, clicks, clipboard: taken, without effect, and the view goes on.
func TestViewOnly(t *testing.T) {
	r := newRig(t, faster(nil))
	v, _ := r.open(16)
	cut := func(n int32, body int) []byte {
		return append(binary.BigEndian.AppendUint32([]byte{6, 0, 0, 0}, uint32(n)), make([]byte, body)...)
	}
	for _, m := range [][]byte{{4, 1, 0, 0, 0, 0, 0xFF, 0x0D}, {5, 1, 0, 10, 0, 10}, cut(100000, 100000), cut(-20, 20), cut(0, 0)} {
		if _, err := v.c.Write(m); err != nil {
			t.Fatal(err)
		}
	}
	v.request(false)
	if err := v.update(5 * time.Second); err != nil || !v.same(r.win) {
		t.Fatal("the view did not go on", err)
	}
}

func TestHostileMessagesEndTheSession(t *testing.T) {
	format := func(change func(b []byte)) []byte {
		b := append([]byte{0, 0, 0, 0}, ownFormat.bytes()...)
		change(b[4:])
		return b
	}
	for name, m := range map[string][]byte{
		"unknown message":    {200},
		"too many encodings": {2, 0, 0xFF, 0xFF},
		"clipboard 2 GB":     {6, 0, 0, 0, 0x7F, 0xFF, 0xFF, 0xFF},
		"clipboard -2 GB":    {6, 0, 0, 0, 0x80, 0, 0, 0},
		"UltraVNC's file":    {7, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 5},
		"UltraVNC's scale":   {8, 2, 0, 0},
		"colour map":         format(func(b []byte) { b[3] = 0 }),
		"0 bits":             format(func(b []byte) { b[0] = 0 }),
		"24 bits":            format(func(b []byte) { b[0] = 24 }),
		"shift 200":          format(func(b []byte) { b[10] = 200 }),
		"red past the pixel": format(func(b []byte) { b[10] = 30 }),
		"no blue":            format(func(b []byte) { b[8], b[9] = 0, 0 }),
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t)
			v, _ := r.open(16)
			v.c.Write(m)
			v.ends(t)
			r.next("support_ended")
			r.wantLog("accept, session over (lost)")
		})
	}
}

func TestSlowMessageAndSlowHandshakeEnd(t *testing.T) {
	r := newRig(t, faster(func(w *timing) { w.messageWait = 100 * time.Millisecond }))
	v, _ := r.open(16)
	v.c.Write([]byte{4, 1})
	v.ends(t)
	r.next("support_ended")

	r = newRig(t, faster(func(w *timing) { w.handshakeWait = 150 * time.Millisecond }))
	r.allowed()
	v = r.relayed(viewID, secret)
	r.Bar(viewID, true)
	v.ends(t) // it never says its version
	r.next("support_ended")
}

func TestBadHandshake(t *testing.T) {
	for _, reply := range []string{"RFB 003.003\n", "RFB 003.007\n", "GET / HTTP/1", "RFB 003.008\n\x02", "RFB 003.008\n\x10"} {
		r := newRig(t)
		r.allowed()
		v := r.relayed(viewID, secret)
		r.Bar(viewID, true)
		v.c.Write([]byte(reply))
		v.ends(t)
		r.next("support_ended")
		r.wantLog("accept, session over (lost)")
	}
}

func TestLimits(t *testing.T) {
	t.Run("a viewer that asks for nothing", func(t *testing.T) {
		r := newRig(t, faster(func(w *timing) { w.idleWait = 200 * time.Millisecond }))
		v, _ := r.open(16)
		v.ends(t)
		r.next("support_ended")
		r.wantLog("accept, session over (lost)")
	})
	t.Run("still there", func(t *testing.T) {
		r := newRig(t, faster(func(w *timing) { w.refresh = 100 * time.Millisecond }))
		v, _ := r.open(16)
		v.request(false)
		for range 3 {
			if err := v.update(5 * time.Second); err != nil {
				t.Fatal(err)
			}
			v.request(true)
		}
		if v.rects != 1 {
			t.Fatal("the sign of life is one tile, not", v.rects)
		}
	})
}

func TestThePageGoesAway(t *testing.T) {
	r := newRig(t)
	v, _ := r.open(16)
	if _, _, c, _ := r.view(); c.all {
		t.Fatal("covered before")
	}
	r.erp.mu.Lock() // the ERP is slow: the view is not cleared away yet
	r.PageGone()
	_, _, c, _ := r.view()
	r.Cover(r.seq+1, false, nil) // a late word of the page that left
	_, _, after, _ := r.view()
	r.erp.mu.Unlock()
	if !c.all || !after.all {
		t.Fatal("not covered at once")
	}
	v.ends(t)
	if m := r.next("support_ended"); m.Reason != "lost" {
		t.Fatalf("%+v", m)
	}
	r.quiet()
	if got := r.erp.said(); got != "allow, ended:lost" {
		t.Fatal(got)
	}
}

func TestSignOutAndQuitEndAView(t *testing.T) {
	for want, do := range map[string]func(r *rig){"signed_out": func(r *rig) { r.SignedOut() }, "ended_person": func(r *rig) { r.Close() }} {
		r := newRig(t)
		v, _ := r.open(16)
		do(r)
		v.ends(t)
		if m := r.next("support_ended"); m.Reason != want {
			t.Fatalf("%+v", m)
		}
		r.wantLog("accept, session over (" + want + ")")
	}
}

func TestPixelFormats(t *testing.T) {
	for name, c := range map[string]struct {
		pf   pixelFormat
		in   uint32
		want []byte
	}{
		"own":     {ownFormat, 0x112233, []byte{0x33, 0x22, 0x11, 0}},
		"big":     {pixelFormat{32, 24, true, 255, 255, 255, 16, 8, 0}, 0x112233, []byte{0, 0x11, 0x22, 0x33}},
		"565":     {pixelFormat{16, 16, false, 31, 63, 31, 11, 5, 0}, 0xFF0000, []byte{0, 0xF8}},
		"565 big": {pixelFormat{16, 16, true, 31, 63, 31, 11, 5, 0}, 0x00FF00, []byte{0x07, 0xE0}},
		"332":     {pixelFormat{8, 8, false, 7, 7, 3, 0, 3, 6}, 0xFFFFFF, []byte{0xFF}},
	} {
		if got := c.pf.put(nil, c.in, -1); !bytes.Equal(got, c.want) {
			t.Errorf("%s: %x, want %x", name, got, c.want)
		}
		if back, ok := parseFormat(c.pf.bytes()); !ok || back != c.pf {
			t.Errorf("%s: does not come back", name)
		}
	}
	if got := ownFormat.put(nil, 0x112233, 3); !bytes.Equal(got, []byte{0x33, 0x22, 0x11}) {
		t.Errorf("compact: %x", got)
	}
}

func FuzzViewerMessages(f *testing.F) {
	f.Add([]byte{3, 0, 0, 0, 0, 0, 1, 44, 0, 200})
	f.Add([]byte{2, 0, 0, 2, 0, 0, 0, 16, 0xFF, 0xFF, 0xFF, 0x21, 3, 1, 0, 0, 0, 0, 0xFF, 0xFF, 0xFF, 0xFF})
	f.Add(append([]byte{0, 0, 0, 0}, ownFormat.bytes()...))
	f.Add([]byte{6, 0, 0, 0, 0, 0, 0, 3, 'a', 'b', 'c', 4, 1, 0, 0, 0, 0, 0, 1})
	win := &fakeWindow{ok: true}
	win.size(130, 70)
	s, _ := newSupport(Options{Send: func(Message) {}, ERP: &fakeERP{}, WhoIs: func(context.Context, string) (*apitype.WhoIsResponse, error) { return nil, nil }},
		func() (source, error) { return win, nil }, func(uintptr) (int, int) { return 130, 70 })
	s.time.fastest, s.time.slowest = time.Millisecond, time.Millisecond
	s.cur = &request{id: viewID, started: true, bar: true, end: func(error) {}, ctx: context.Background(), cover: cover{w: 130, h: 70}}
	s.hwnd, s.visible = 7, true
	f.Fuzz(func(t *testing.T, in []byte) {
		a, b := net.Pipe()
		done := make(chan error, 1)
		go func() { done <- s.session(context.Background(), a) }()
		go io.Copy(io.Discard, b)
		b.Write([]byte("RFB 003.008\n\x01\x01"))
		b.Write(in)
		time.Sleep(time.Duration(rand.IntN(3)) * time.Millisecond)
		b.Close()
		select {
		case <-done:
		case <-time.After(5 * time.Second):
			t.Fatal("the session did not end")
		}
	})
}

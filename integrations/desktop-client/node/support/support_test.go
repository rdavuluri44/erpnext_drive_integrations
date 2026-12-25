package support

import (
	"bytes"
	"context"
	"encoding/binary"
	"errors"
	"io"
	"math/rand/v2"
	"net"
	"slices"
	"strings"
	"sync"
	"sync/atomic"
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
	return frame{f.w, f.h, bytes.Clone(f.pix)}, f.ok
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

type rig struct {
	*Support
	t    *testing.T
	win  *fakeWindow
	ln   net.Listener
	msgs chan Message
	mu   sync.Mutex
	log  []Entry
	who  *apitype.WhoIsResponse
}

func admin() *apitype.WhoIsResponse {
	return &apitype.WhoIsResponse{Node: &tailcfg.Node{Name: "desk-1.example.com.", ComputedName: "desk-1"}, UserProfile: &tailcfg.UserProfile{LoginName: "boss@example.com"}}
}

func person(login string) *apitype.WhoIsResponse {
	return &apitype.WhoIsResponse{Node: &tailcfg.Node{ComputedName: "laptop"}, UserProfile: &tailcfg.UserProfile{LoginName: login}}
}

// list allows these persons, as the ERP does.
func list(names ...string) func(context.Context, string) (bool, error) {
	return func(_ context.Context, login string) (bool, error) { return slices.Contains(names, login), nil }
}

func newRig(t *testing.T, change func(*Options), more ...func(*Support)) *rig {
	r := &rig{t: t, win: &fakeWindow{ok: true}, msgs: make(chan Message, 100), who: admin()}
	r.win.size(300, 200)
	o := Options{MayView: list("boss@example.com"), Title: "Windows client",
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
	if change != nil {
		change(&o)
	}
	s, err := newSupport(o, func() (source, error) { return r.win, nil })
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

// open is an allowed session, ready for requests.
func (r *rig) open(encodings ...int32) (*viewer, string) {
	r.t.Helper()
	v := r.dial()
	id := r.next("support_ask").ID
	r.Answer(id, true)
	r.next("support_started")
	r.Bar(id, true)
	if err := v.handshake(); err != nil {
		r.t.Fatal(err)
	}
	v.encodings(encodings...)
	return v, id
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
		if p != 0 {
			return false
		}
	}
	return true
}

// faster is the timing for the tests that wait for pictures.
func faster(change func(*timing)) func(*Support) {
	return func(s *Support) {
		s.time.fastest, s.time.slowest = 5*time.Millisecond, 10*time.Millisecond
		if change != nil {
			change(&s.time)
		}
	}
}

func TestWhoMayAsk(t *testing.T) {
	tagged := func(tags ...string) *apitype.WhoIsResponse {
		w := person("boss@example.com") // a tag counts, not the user behind it
		w.Node.Tags = tags
		return w
	}
	for name, c := range map[string]struct {
		who  *apitype.WhoIsResponse
		want string // the name asked with; "" for refused
	}{
		"admin device":        {admin(), "desk-1 (boss@example.com)"},
		"administrator":       {person("boss@example.com"), "laptop (boss@example.com)"},
		"another person":      {person("clerk@example.com"), ""},
		"nearly the name":     {person("Boss@example.com"), ""},
		"no name":             {person(""), ""},
		"administrators' tag": {tagged("tag:admin"), ""},
		"thin client":         {tagged("tag:thinclient"), ""},
		"builder's tag":       {tagged("tag:admin-builder"), ""},
		"unknown to network":  {nil, ""},
		"no node":             {&apitype.WhoIsResponse{UserProfile: person("boss@example.com").UserProfile}, ""},
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, nil)
			r.mu.Lock()
			r.who = c.who
			r.mu.Unlock()
			v := r.dial()
			if c.want == "" {
				v.closed(t)
				r.quiet()
				r.wantLog("refused: not on the list")
				return
			}
			if m := r.next("support_ask"); m.Name != c.want {
				t.Fatalf("name %q, want %q", m.Name, c.want)
			}
		})
	}
}

func TestWithoutAListNobodyViews(t *testing.T) {
	r := newRig(t, func(o *Options) { o.MayView = list() })
	r.dial().closed(t)
	r.wantLog("refused: not on the list")
	r = newRig(t, func(o *Options) {
		o.MayView = func(context.Context, string) (bool, error) { return true, errors.New("no answer") }
	})
	r.dial().closed(t)
	r.wantLog("refused: list not reached")
	r.quiet()
}

// The list while the person decides, and while somebody looks.
func TestTakenOffTheList(t *testing.T) {
	const yes, no, silent = 1, 2, 3
	start := func(t *testing.T) (*rig, *atomic.Int32, *viewer, string) {
		var says atomic.Int32
		says.Store(yes)
		r := newRig(t, func(o *Options) {
			o.MayView = func(context.Context, string) (bool, error) {
				if says.Load() == silent {
					return false, errors.New("no answer")
				}
				return says.Load() == yes, nil
			}
		}, faster(func(w *timing) { w.listEvery, w.listAge = 30*time.Millisecond, 300*time.Millisecond }))
		v := r.dial()
		return r, &says, v, r.next("support_ask").ID
	}
	for says, log := range map[int32]string{no: "taken off the list", silent: "list not reached"} {
		t.Run("before Allow: "+log, func(t *testing.T) {
			r, list, v, id := start(t)
			list.Store(says)
			r.Answer(id, true)
			v.closed(t)
			r.next("support_ended")
			r.wantLog(log)
		})
		t.Run("in a view: "+log, func(t *testing.T) {
			r, list, v, id := start(t)
			r.Answer(id, true)
			r.next("support_started")
			r.Bar(id, true)
			if err := v.handshake(); err != nil {
				t.Fatal(err)
			}
			time.Sleep(600 * time.Millisecond) // twice the age of one yes: each new one counts
			r.quiet()
			list.Store(says)
			v.ends(t)
			r.next("support_ended")
			r.wantLog("accept, session over (" + log + ")")
		})
	}
}

func TestNamesAreOneShortLine(t *testing.T) {
	got := clean("a\nb\u202ec\x00" + strings.Repeat("x", 500))
	if !strings.HasPrefix(got, "abcx") || len(got) != maxName/2 {
		t.Fatalf("%q", got)
	}
}

func TestConsent(t *testing.T) {
	for name, c := range map[string]struct {
		do  func(r *rig, id string, v *viewer)
		log string
	}{
		"decline":    {func(r *rig, id string, _ *viewer) { r.Answer(id, false); r.Answer(id, true) }, "decline"},
		"no answer":  {func(*rig, string, *viewer) {}, "timeout"},
		"wrong id":   {func(r *rig, _ string, _ *viewer) { r.Answer("0", true); r.Answer("", true) }, "timeout"},
		"end":        {func(r *rig, id string, _ *viewer) { r.End(id) }, "ended"},
		"signed out": {func(r *rig, _ string, _ *viewer) { r.SignedOut() }, "signed out"},
		"out, allow": {func(r *rig, id string, _ *viewer) { r.SignedOut(); r.Answer(id, true) }, "signed out"},
		"quit":       {func(r *rig, _ string, _ *viewer) { r.Close() }, "quit"},
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, nil)
			r.o.ConsentTimeout = 300 * time.Millisecond // shorter than New allows
			v := r.dial()
			id := r.next("support_ask").ID
			c.do(r, id, v)
			v.closed(t)
			if m := r.next("support_ended"); m.ID != id {
				t.Fatal("another id")
			}
			r.quiet()
			r.wantLog(c.log)
			if r.win.grabs != 0 {
				t.Fatal("the window was read without Allow")
			}
		})
	}
}

func TestNothingBeforeAllow(t *testing.T) {
	r := newRig(t, nil)
	v := r.dial()
	id := r.next("support_ask").ID
	v.c.SetReadDeadline(time.Now().Add(200 * time.Millisecond))
	if n, _ := v.c.Read(make([]byte, 1)); n != 0 {
		t.Fatal("a byte before Allow")
	}
	v.c.SetReadDeadline(time.Time{})
	r.Answer(id, true)
	if m := r.next("support_started"); m.ID != id || m.Name != "desk-1 (boss@example.com)" {
		t.Fatalf("%+v", m)
	}
	r.Bar(id, true)
	if err := v.handshake(); err != nil || v.title != "Windows client" {
		t.Fatal(err, v.title)
	}
}

func TestViewerLeavesOrSpeaksDuringTheQuestion(t *testing.T) {
	r := newRig(t, nil)
	v := r.dial()
	id := r.next("support_ask").ID
	v.c.Close()
	if r.next("support_ended").ID != id {
		t.Fatal("another id")
	}
	v = r.dial()
	r.next("support_ask")
	v.c.Write([]byte("GET / HTTP/1.1\r\n\r\n"))
	v.ends(t)
	r.next("support_ended")
	r.wantLog("closed, protocol error")
}

func TestOneAtATimeAndAskedEachTime(t *testing.T) {
	r := newRig(t, nil)
	first := r.dial()
	id := r.next("support_ask").ID
	r.dial().closed(t) // while the question is open
	r.quiet()
	r.Answer(id, true)
	r.next("support_started")
	r.Bar(id, true)
	if err := first.handshake(); err != nil {
		t.Fatal(err)
	}
	r.dial().closed(t) // while a session runs
	r.quiet()
	r.End("0") // another id ends nothing
	r.End(id)
	first.ends(t)
	r.next("support_ended")
	r.wantLog("refused: busy, accept, refused: busy, session over (ended)")
	time.Sleep(50 * time.Millisecond)
	r.dial()
	if again := r.next("support_ask").ID; again == id {
		t.Fatal("the same id twice")
	}
}

func TestNoWindowNobodyToAsk(t *testing.T) {
	r := newRig(t, nil)
	r.Window(0, false)
	r.dial().closed(t)
	r.quiet()
	r.wantLog("nobody")
}

func TestPictureInBothEncodings(t *testing.T) {
	for name, enc := range map[string][]int32{"raw": {0}, "zrle": {7, 16, 0, -223}} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, nil, faster(nil))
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
	r := newRig(t, nil, faster(nil))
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

func TestStartsPutAway(t *testing.T) {
	r := newRig(t, nil, faster(func(w *timing) { w.barWait = 200 * time.Millisecond }))
	r.Window(7, false)
	v := r.dial()
	id := r.next("support_ask").ID
	r.Answer(id, true)
	r.next("support_started")
	r.Bar(id, true) // it cannot be on the screen
	v.closed(t)
	r.next("support_ended")
	r.wantLog("accept, session over (bar not shown)")
	if r.win.grabs != 0 {
		t.Fatal("a window that is put away was read")
	}
}

// Put away right after the first picture's size was asked for: blank, in the usual size.
func TestPutAwayBeforeTheFirstPicture(t *testing.T) {
	r := newRig(t, nil, faster(nil))
	r.win.ok = false
	v, _ := r.open(16)
	r.Window(7, false)
	v.request(false)
	if err := v.update(5 * time.Second); err != nil || !v.blank() || v.w != defaultW || v.h != defaultH {
		t.Fatal(err, v.w, v.h)
	}
}

func TestNothingBeforeTheBar(t *testing.T) {
	start := func(t *testing.T) (*rig, *viewer, string) {
		r := newRig(t, nil, faster(func(w *timing) { w.barWait = 400 * time.Millisecond }))
		v := r.dial()
		id := r.next("support_ask").ID
		r.Bar(id, true) // before the view starts it says nothing
		r.Answer(id, true)
		r.next("support_started")
		return r, v, id
	}
	for name, do := range map[string]func(r *rig, id string){
		"never said":     func(*rig, string) {},
		"another id":     func(r *rig, _ string) { r.Bar("0", true) },
		"said not shown": func(r *rig, id string) { r.Bar(id, false) },
		"window moves":   func(r *rig, _ string) { r.Window(7, false); r.Window(7, true) },
	} {
		t.Run(name, func(t *testing.T) {
			r, v, id := start(t)
			do(r, id)
			v.closed(t) // not one byte
			r.next("support_ended")
			r.wantLog("accept, session over (bar not shown)")
			if r.win.grabs != 0 {
				t.Fatal("the window was read without the bar")
			}
		})
	}
	t.Run("End now while waiting", func(t *testing.T) {
		r, v, id := start(t)
		r.End(id)
		v.closed(t)
		r.next("support_ended")
		r.wantLog("accept, session over (ended)")
	})
	t.Run("said in time", func(t *testing.T) {
		r, v, id := start(t)
		time.Sleep(200 * time.Millisecond)
		if r.win.grabs != 0 {
			t.Fatal("the window was read without the bar")
		}
		r.Bar(id, true)
		if err := v.handshake(); err != nil {
			t.Fatal(err)
		}
		time.Sleep(600 * time.Millisecond) // longer than the wait
		r.quiet()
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
			r := newRig(t, nil, faster(func(w *timing) { w.barWait = 200 * time.Millisecond }))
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
			r.wantLog("accept, session over (bar not shown)")
		})
	}
}

// A window that hangs holds up neither the blank picture nor the end.
func TestHangingWindow(t *testing.T) {
	r := newRig(t, nil, faster(nil))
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
	r := newRig(t, nil, faster(nil))
	v, _ := r.open(16, -223)
	v.request(false)
	if err := v.update(5 * time.Second); err != nil {
		t.Fatal(err)
	}
	r.win.size(517, 131)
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
	r := newRig(t, nil, faster(nil))
	v, _ := r.open(16)
	for _, size := range [][2]int{{300, 200}, {517, 131}, {100, 400}} {
		r.win.size(size[0], size[1])
		v.request(false)
		if err := v.update(5 * time.Second); err != nil || v.w != 300 || v.h != 200 {
			t.Fatal(err, v.w, v.h)
		}
	}
}

// Keys, clicks, clipboard, UltraVNC's own messages: taken, without effect, and the session goes on.
func TestViewOnly(t *testing.T) {
	r := newRig(t, nil, faster(nil))
	v, _ := r.open(16)
	cut := func(n int32, body int) []byte {
		return append(binary.BigEndian.AppendUint32([]byte{6, 0, 0, 0}, uint32(n)), make([]byte, body)...)
	}
	for _, m := range [][]byte{
		{4, 1, 0, 0, 0, 0, 0xFF, 0x0D}, {5, 1, 0, 10, 0, 10}, cut(100000, 100000), cut(-20, 20), cut(0, 0),
		append([]byte{7, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 5}, "C:\\x\\"...),
		append([]byte{11, 0, 0, 0, 0, 0, 0, 2}, "hi"...), {11, 0, 0, 0, 0xFF, 0xFF, 0xFF, 0xFF},
		{8, 2, 0, 0}, {9, 1, 0, 0}, {10, 0, 0, 1, 0, 1}, {13}, {15, 1, 0, 0}, {20}, {21, 0}, {100, 0, 0, 1, 0, 1, 0, 1},
	} {
		if _, err := v.c.Write(m); err != nil {
			t.Fatal(err)
		}
	}
	v.request(false)
	if err := v.update(5 * time.Second); err != nil || !v.same(r.win) {
		t.Fatal("the session did not go on", err)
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
		"file 4 GB":          {7, 1, 0, 0, 0, 0, 0, 0, 0xFF, 0xFF, 0xFF, 0xFF},
		"chat 4 GB":          {11, 0, 0, 0, 0xFF, 0xFF, 0xFF, 0xFC},
		"colour map":         format(func(b []byte) { b[3] = 0 }),
		"0 bits":             format(func(b []byte) { b[0] = 0 }),
		"24 bits":            format(func(b []byte) { b[0] = 24 }),
		"shift 200":          format(func(b []byte) { b[10] = 200 }),
		"red past the pixel": format(func(b []byte) { b[10] = 30 }),
		"no blue":            format(func(b []byte) { b[8], b[9] = 0, 0 }),
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, nil)
			v, _ := r.open(16)
			v.c.Write(m)
			v.ends(t)
			r.next("support_ended")
			r.wantLog("accept, session over (protocol error)")
		})
	}
}

func TestSlowMessageAndSlowHandshakeEnd(t *testing.T) {
	r := newRig(t, nil, faster(func(w *timing) { w.messageWait, w.handshakeWait = 100*time.Millisecond, 150*time.Millisecond }))
	v, _ := r.open(16)
	v.c.Write([]byte{4, 1})
	v.ends(t)
	r.next("support_ended")

	time.Sleep(50 * time.Millisecond)
	v = r.dial()
	id := r.next("support_ask").ID
	r.Answer(id, true)
	r.next("support_started")
	r.Bar(id, true)
	v.ends(t) // it never says its version
	r.next("support_ended")
}

func TestBadHandshake(t *testing.T) {
	for _, reply := range []string{"RFB 003.003\n", "RFB 003.007\n", "GET / HTTP/1", "RFB 003.008\n\x02", "RFB 003.008\n\x10"} {
		r := newRig(t, nil)
		v := r.dial()
		id := r.next("support_ask").ID
		r.Answer(id, true)
		r.next("support_started")
		r.Bar(id, true)
		v.c.Write([]byte(reply))
		v.ends(t)
		r.next("support_ended")
		r.wantLog("accept, session over (protocol error)")
	}
}

func TestLimits(t *testing.T) {
	t.Run("time limit", func(t *testing.T) {
		r := newRig(t, nil, faster(nil))
		r.o.SessionLimit = 300 * time.Millisecond
		v, _ := r.open(16)
		v.ends(t)
		r.next("support_ended")
		r.wantLog("accept, session over (time limit)")
	})
	t.Run("a viewer that asks for nothing", func(t *testing.T) {
		r := newRig(t, nil, faster(func(w *timing) { w.idleWait = 200 * time.Millisecond }))
		v, _ := r.open(16)
		v.ends(t)
		r.next("support_ended")
		r.wantLog("accept, session over (viewer idle)")
	})
	t.Run("still there", func(t *testing.T) {
		r := newRig(t, nil, faster(func(w *timing) { w.refresh = 100 * time.Millisecond }))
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
	t.Run("options", func(t *testing.T) {
		for in, want := range map[time.Duration]time.Duration{0: DefaultConsent, time.Second: DefaultConsent,
			time.Hour: DefaultConsent, 45 * time.Second: 45 * time.Second} {
			if r := newRig(t, func(o *Options) { o.ConsentTimeout = in }); r.o.ConsentTimeout != want {
				t.Fatal(in, r.o.ConsentTimeout)
			}
		}
	})
}

func TestSignOutAndQuitEndASession(t *testing.T) {
	for want, do := range map[string]func(r *rig){"signed out": func(r *rig) { r.SignedOut() }, "quit": func(r *rig) { r.Close() }} {
		r := newRig(t, nil)
		v, _ := r.open(16)
		do(r)
		v.ends(t)
		r.next("support_ended")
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
	s, _ := newSupport(Options{Send: func(Message) {}, MayView: list(), WhoIs: func(context.Context, string) (*apitype.WhoIsResponse, error) { return nil, nil }},
		func() (source, error) { return win, nil })
	s.time.fastest, s.time.slowest = time.Millisecond, time.Millisecond
	s.Window(7, true)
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

// Package support lets an administrator look at the Windows client's own window, and at nothing else (P198). The
// administrator uses a VNC viewer (UltraVNC) over the private network, as with the thin clients. Rules, the same as
// the thin client's gate (integrations/thinclient, thinclient-vnc-gate) unless said otherwise:
//
//   - who asks is what the private network says, never what the viewer says; only a person on the ERP's list is heard, and
//     one who is taken off it loses a running view within a minute;
//   - the person is asked each time, and the viewer gets no byte before Allow;
//   - and no byte before the app says that the bar with End now is on the screen; when the bar goes while the window is
//     shown, or is not back in time after the window is, the view ends;
//   - no answer in time, a request while another is open, or no window: refused and closed;
//   - view-only: keys, clicks and clipboard from the viewer are read and thrown away; there is no code to use them;
//   - only the one window of our own app is read; while it is put away the picture is blank;
//   - it ends when the person ends it, signs out or quits, when the viewer leaves, or at the time limit.
//
// It writes no log itself: Options.Record gets one entry for each request, answer and end.
package support

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"net"
	"net/netip"
	"strings"
	"sync"
	"time"
	"unicode"

	"tailscale.com/client/tailscale/apitype"
)

// Port is the thin client's support port, so administrators have one way of working.
const Port = 5900

// The thin client's defaults and limits (support.consent_timeout_seconds, support.max_session_minutes).
const (
	DefaultConsent, MinConsent, MaxConsent = 30 * time.Second, 10 * time.Second, 120 * time.Second
	DefaultSession, MinSession, MaxSession = 60 * time.Minute, 5 * time.Minute, 480 * time.Minute
)

const (
	whoisWait  = 5 * time.Second
	listWait   = 8 * time.Second // for one answer from the ERP
	maxCallers = 8               // connections being looked at at the same moment; more are closed unheard
	maxName    = 120             // characters of the asker's name on the person's screen
)

// How a request or a session ended, for Entry.Answer.
var (
	errDeclined  = errors.New("decline")
	errTimeout   = errors.New("timeout")
	errLeft      = errors.New("closed") // the viewer went away
	errEnded     = errors.New("ended")  // the person pressed End now
	errSignedOut = errors.New("signed out")
	errQuit      = errors.New("quit")
	errLimit     = errors.New("time limit")
	errIdle      = errors.New("viewer idle")
	errProtocol  = errors.New("protocol error")
	errTakenOff  = errors.New("taken off the list")
	errNoList    = errors.New("list not reached")
	errNoBar     = errors.New("bar not shown")
)

// Message is one line to the app (CONTRACT.md, section 1): support_ask, support_started or support_ended. Every
// support_ask is followed by exactly one support_ended with its id, however the request goes; support_started comes
// between them after Allow.
type Message struct {
	T    string `json:"t"`
	ID   string `json:"id"`
	Name string `json:"name,omitempty"`
}

// Entry is one thing to keep a record of. It names a person and a device: where it may be written is the caller's
// decision.
type Entry struct {
	Time    time.Time `json:"time"`
	Node    string    `json:"node"`
	User    string    `json:"user"`
	Address string    `json:"address"`
	Answer  string    `json:"answer"`
}

// Options are set once, in New.
type Options struct {
	AppPID uint32 // the app's process, whose window may be shown (the node's parent)
	Title  string // the title in the viewer's window

	WhoIs func(ctx context.Context, remoteAddr string) (*apitype.WhoIsResponse, error) // tsnet's LocalClient.WhoIs
	// MayView asks whether the person with this sign-in name, as the control server gives it, may view. An error: no answer.
	MayView func(ctx context.Context, login string) (bool, error)
	Send    func(Message) // to the app; called in order
	Record  func(Entry)   // may be nil

	ConsentTimeout time.Duration // 0: the default; out of range: the default, as on the thin client
	SessionLimit   time.Duration // the same
}

// source gives pictures of one window. It is used by one goroutine only.
type source interface {
	// grab returns the window's inside as it is now, or ok false when there is nothing that may be shown. The picture
	// is valid until the next call.
	grab(hwnd uintptr) (f frame, ok bool)
	close()
}

// Support is the whole of support viewing for one node.
type Support struct {
	o         Options
	time      timing
	newSource func() (source, error)
	busy      chan struct{} // holds one token while a request or a session is open
	callers   chan struct{}
	ctx       context.Context
	stop      context.CancelCauseFunc

	mu      sync.Mutex
	hwnd    uintptr
	visible bool
	changed chan struct{} // closed and replaced when hwnd, visible or the bar changes
	cur     *request
}

type request struct {
	id     string
	answer chan bool
	end    context.CancelCauseFunc

	started, bar bool // under Support.mu: support_started was sent; the person sees the bar
}

// New checks the options and takes hold of the app's process. Nothing listens before Serve.
func New(o Options) (*Support, error) {
	open, err := windowSource(o.AppPID)
	if err != nil {
		return nil, err
	}
	return newSupport(o, open)
}

func newSupport(o Options, open func() (source, error)) (*Support, error) {
	if o.WhoIs == nil || o.MayView == nil || o.Send == nil {
		return nil, errors.New("support: WhoIs, MayView and Send are needed")
	}
	o.ConsentTimeout = within(o.ConsentTimeout, DefaultConsent, MinConsent, MaxConsent)
	o.SessionLimit = within(o.SessionLimit, DefaultSession, MinSession, MaxSession)
	if o.Record == nil {
		o.Record = func(Entry) {}
	}
	s := &Support{o: o, time: usual, newSource: open, busy: make(chan struct{}, 1), callers: make(chan struct{}, maxCallers),
		changed: make(chan struct{})}
	s.ctx, s.stop = context.WithCancelCause(context.Background())
	return s, nil
}

func within(v, def, low, high time.Duration) time.Duration {
	if v < low || v > high {
		return def
	}
	return v
}

// Serve answers viewers on ln until ln or the Support is closed. ln must be the private network's (tsnet's Listen).
func (s *Support) Serve(ln net.Listener) error {
	defer context.AfterFunc(s.ctx, func() { ln.Close() })()
	for {
		c, err := ln.Accept()
		if err != nil {
			if s.ctx.Err() != nil {
				return nil
			}
			return err
		}
		select {
		case s.callers <- struct{}{}:
			go s.handle(c)
		default:
			c.Close()
		}
	}
}

// Close ends everything, for good (Quit).
func (s *Support) Close() { s.stop(errQuit) }

// Window tells which window is ours and whether it is on the screen. Hidden takes effect at once.
func (s *Support) Window(hwnd uintptr, visible bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.hwnd != hwnd || s.visible != visible {
		s.hwnd, s.visible = hwnd, visible
		if s.cur != nil {
			s.cur.bar = false // the app says it again once the window is there
		}
		s.tell()
		if s.cur != nil {
			s.awaitBar(s.cur)
		}
	}
}

func (s *Support) tell() {
	close(s.changed)
	s.changed = make(chan struct{})
}

// Bar is the app's word that the bar with End now is on the person's screen, or no longer is.
func (s *Support) Bar(id string, shown bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	r := s.cur
	if r == nil || r.id != id || !r.started || !s.visible || r.bar == shown {
		return // while the window is put away nothing is shown, and Window starts it anew
	}
	if r.bar = shown; !shown {
		r.end(errNoBar)
	}
	s.tell()
}

// awaitBar gives the app a moment to say that the bar is there, from when the window is. Called with s.mu held.
func (s *Support) awaitBar(r *request) {
	if !r.started || !s.visible {
		return
	}
	changed := s.changed
	time.AfterFunc(s.time.barWait, func() {
		s.mu.Lock()
		defer s.mu.Unlock()
		// Put away and brought back meanwhile: that has a wait of its own.
		if s.cur == r && s.visible && !r.bar && changed == s.changed {
			r.end(errNoBar)
		}
	})
}

// firstBar waits for the bar of a view that starts. nil means that it is on the screen.
func (s *Support) firstBar(ctx context.Context, r *request) error {
	late := time.NewTimer(s.time.barWait)
	defer late.Stop()
	for {
		s.mu.Lock()
		bar, changed := r.bar, s.changed
		s.mu.Unlock()
		if bar && ctx.Err() == nil {
			return nil
		}
		select {
		case <-ctx.Done():
			return context.Cause(ctx)
		case <-late.C:
			return errNoBar
		case <-changed:
		}
	}
}

// Answer is the person's Allow or Decline for the question with this id. Any other id does nothing.
func (s *Support) Answer(id string, allow bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.cur != nil && s.cur.id == id {
		select {
		case s.cur.answer <- allow:
		default: // the first answer counts
		}
	}
}

// End is the person's End now.
func (s *Support) End(id string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.cur != nil && s.cur.id == id {
		s.cur.end(errEnded)
	}
}

// SignedOut ends an open question or session.
func (s *Support) SignedOut() {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.cur != nil {
		s.cur.end(errSignedOut)
	}
}

// view is the window as last told, whether it may be shown now (it is on the screen, and so is the bar), and a channel that
// closes when that changes.
func (s *Support) view() (hwnd uintptr, visible bool, changed <-chan struct{}) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.hwnd, s.visible && s.hwnd != 0 && s.cur != nil && s.cur.bar, s.changed
}

// handle is one connection from its first moment to its end.
func (s *Support) handle(c net.Conn) {
	heard := false
	leave := func() {
		if !heard {
			heard = true
			<-s.callers
		}
	}
	defer leave()
	defer c.Close()

	e, login := s.identify(c.RemoteAddr().String())
	record := func(answer string) {
		e.Time, e.Answer = time.Now(), answer
		s.o.Record(e)
	}
	may, err := false, error(nil)
	if login != "" {
		may, err = s.mayView(s.ctx, login)
	}
	if err != nil {
		record("refused: list not reached")
		return
	}
	if !may {
		record("refused: not on the list")
		return
	}
	select {
	case s.busy <- struct{}{}:
		defer func() { <-s.busy }()
	default:
		record("refused: busy")
		return
	}
	leave()
	if hwnd, _, _ := s.view(); hwnd == 0 {
		record("nobody") // no window, so nobody to ask
		return
	}

	ctx, end := context.WithCancelCause(s.ctx)
	defer end(nil)
	r := &request{id: newID(), answer: make(chan bool, 1), end: end}
	s.setCurrent(r)
	defer s.o.Send(Message{T: "support_ended", ID: r.id})
	defer s.setCurrent(nil)
	defer c.Close() // before the app is told that it is over

	name := label(e)
	s.o.Send(Message{T: "support_ask", ID: r.id, Name: name})
	if err := s.ask(ctx, c, r); err != nil {
		record(err.Error())
		return
	}
	asked := time.Now() // again, because the person may have taken their time
	if may, err := s.mayView(ctx, login); err != nil {
		record(errNoList.Error())
		return
	} else if !may {
		record(errTakenOff.Error())
		return
	}
	record("accept")
	go s.keepAsking(ctx, login, asked, end)
	s.mu.Lock()
	r.started = true
	s.mu.Unlock()
	s.o.Send(Message{T: "support_started", ID: r.id, Name: name})
	if err := s.firstBar(ctx, r); err != nil {
		record("session over (" + err.Error() + ")")
		return
	}
	record("session over (" + s.session(ctx, c).Error() + ")")
}

func (s *Support) mayView(ctx context.Context, login string) (bool, error) {
	ctx, cancel := context.WithTimeout(ctx, listWait)
	defer cancel()
	return s.o.MayView(ctx, login)
}

// keepAsking ends the view when its person is taken off the list, or when the last yes is too old: whoever could keep the
// PC from the list must not gain by it. yes is when the last yes was asked for.
func (s *Support) keepAsking(ctx context.Context, login string, yes time.Time, end context.CancelCauseFunc) {
	late := time.AfterFunc(time.Until(yes.Add(s.time.listAge)), func() { end(errNoList) })
	defer late.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-time.After(s.time.listEvery):
		}
		asked := time.Now()
		switch may, err := s.mayView(ctx, login); {
		case err == nil && !may:
			end(errTakenOff)
			return
		case err == nil:
			late.Reset(time.Until(asked.Add(s.time.listAge)))
		}
	}
}

func (s *Support) setCurrent(r *request) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.cur = r
}

// ask waits for the person. nil means Allow and nothing else does.
func (s *Support) ask(ctx context.Context, c net.Conn, r *request) error {
	// In this protocol the server speaks first, so a read that comes back means the viewer left (or is no viewer).
	gone := make(chan error, 1)
	go func() {
		n, err := c.Read(make([]byte, 1))
		if n > 0 {
			err = errProtocol
		}
		gone <- err
	}()
	t := time.NewTimer(s.o.ConsentTimeout)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return context.Cause(ctx)
	case <-t.C:
		return errTimeout
	case err := <-gone:
		if err == errProtocol {
			return err
		}
		return errLeft
	case allow := <-r.answer:
		if !allow {
			return errDeclined
		}
	}
	if ctx.Err() != nil { // ended or signed out at the same moment: that wins
		return context.Cause(ctx)
	}
	c.SetReadDeadline(time.Unix(1, 0)) // the waiting read comes back
	var ne net.Error
	if err := <-gone; err == errProtocol {
		return err
	} else if !errors.As(err, &ne) || !ne.Timeout() {
		return errLeft
	}
	if c.SetReadDeadline(time.Time{}) != nil {
		return errLeft
	}
	return nil
}

// identify asks the private network who is at addr, and gives the person's sign-in name. "" for a device that names nobody:
// one the network does not know, or one with a tag, which is what its tag says, whoever made it.
func (s *Support) identify(addr string) (Entry, string) {
	e := Entry{Address: addr}
	if ap, err := netip.ParseAddrPort(addr); err == nil {
		e.Address = ap.Addr().String()
	}
	e.Node = e.Address
	ctx, cancel := context.WithTimeout(s.ctx, whoisWait)
	defer cancel()
	w, err := s.o.WhoIs(ctx, addr)
	if err != nil || w == nil || w.Node == nil {
		return e, ""
	}
	if n := w.Node.ComputedName; n != "" {
		e.Node = clean(n)
	} else if n, _, _ := strings.Cut(w.Node.Name, "."); n != "" {
		e.Node = clean(n)
	}
	if len(w.Node.Tags) > 0 {
		return e, ""
	}
	if w.UserProfile == nil || w.UserProfile.LoginName == "" {
		return e, ""
	}
	e.User = clean(w.UserProfile.LoginName)
	return e, w.UserProfile.LoginName
}

// label is the name the person sees, in the thin client's form: the device, and its user when it has one.
func label(e Entry) string {
	if e.User == "" {
		return e.Node
	}
	return e.Node + " (" + e.User + ")"
}

// clean keeps a name from the network to one short line of visible characters (no line breaks, no direction marks).
func clean(s string) string {
	out := []rune(strings.Map(func(r rune) rune {
		if !unicode.IsPrint(r) || r == unicode.ReplacementChar {
			return -1
		}
		return r
	}, s))
	if len(out) > maxName/2 {
		out = out[:maxName/2]
	}
	return string(out)
}

func newID() string {
	b := make([]byte, 16)
	rand.Read(b)
	return hex.EncodeToString(b)
}

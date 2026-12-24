// Package support lets an administrator look at the Windows client's own window, and at nothing else (P198). The
// administrator uses a VNC viewer (UltraVNC) over the private network, as with the thin clients. Rules, the same as
// the thin client's gate (integrations/thinclient, thinclient-vnc-gate) unless said otherwise:
//
//   - who asks is what the private network says, never what the viewer says; only an administrator is heard;
//   - the person is asked each time, and the viewer gets no byte before Allow;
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
	"slices"
	"strings"
	"sync"
	"time"
	"unicode"

	"tailscale.com/client/tailscale/apitype"
)

// Port is the thin client's support port, so administrators have one way of working.
const Port = 5900

// AdminTag marks an administrators' device on the private network.
const AdminTag = "tag:admin"

// The thin client's defaults and limits (support.consent_timeout_seconds, support.max_session_minutes).
const (
	DefaultConsent, MinConsent, MaxConsent = 30 * time.Second, 10 * time.Second, 120 * time.Second
	DefaultSession, MinSession, MaxSession = 60 * time.Minute, 5 * time.Minute, 480 * time.Minute
)

const (
	whoisWait  = 5 * time.Second
	maxCallers = 8   // connections being looked at at the same moment; more are closed unheard
	maxName    = 120 // characters of the asker's name on the person's screen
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
	AppPID uint32   // the app's process, whose window may be shown (the node's parent)
	Admins []string // administrators' sign-in names, exactly as the control server gives them; may be empty
	Title  string   // the title in the viewer's window

	WhoIs  func(ctx context.Context, remoteAddr string) (*apitype.WhoIsResponse, error) // tsnet's LocalClient.WhoIs
	Send   func(Message)                                                                // to the app; called in order
	Record func(Entry)                                                                  // may be nil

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
	changed chan struct{} // closed and replaced when hwnd or visible changes
	cur     *request
}

type request struct {
	id     string
	answer chan bool
	end    context.CancelCauseFunc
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
	if o.WhoIs == nil || o.Send == nil {
		return nil, errors.New("support: WhoIs and Send are needed")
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
		close(s.changed)
		s.changed = make(chan struct{})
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

// view is the window as last told, and a channel that closes when that changes.
func (s *Support) view() (hwnd uintptr, visible bool, changed <-chan struct{}) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.hwnd, s.visible && s.hwnd != 0, s.changed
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

	e, admin := s.identify(c.RemoteAddr().String())
	record := func(answer string) {
		e.Time, e.Answer = time.Now(), answer
		s.o.Record(e)
	}
	if !admin {
		record("refused: not an administrator")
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
	record("accept")
	s.o.Send(Message{T: "support_started", ID: r.id, Name: name})
	record("session over (" + s.session(ctx, c).Error() + ")")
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

// identify asks the private network who is at addr. A device with a tag is what its tag says, whoever made it; a
// device without one is its user's.
func (s *Support) identify(addr string) (Entry, bool) {
	e := Entry{Address: addr}
	if ap, err := netip.ParseAddrPort(addr); err == nil {
		e.Address = ap.Addr().String()
	}
	e.Node = e.Address
	ctx, cancel := context.WithTimeout(s.ctx, whoisWait)
	defer cancel()
	w, err := s.o.WhoIs(ctx, addr)
	if err != nil || w == nil || w.Node == nil {
		return e, false
	}
	if n := w.Node.ComputedName; n != "" {
		e.Node = clean(n)
	} else if n, _, _ := strings.Cut(w.Node.Name, "."); n != "" {
		e.Node = clean(n)
	}
	if len(w.Node.Tags) > 0 {
		return e, slices.Contains(w.Node.Tags, AdminTag)
	}
	if w.UserProfile == nil || w.UserProfile.LoginName == "" {
		return e, false
	}
	e.User = clean(w.UserProfile.LoginName)
	return e, slices.Contains(s.o.Admins, w.UserProfile.LoginName)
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

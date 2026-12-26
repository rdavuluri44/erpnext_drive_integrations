// Package support shows the Windows client's own window, and nothing else, to a helper inside the Desk (P198, P347;
// ../../CONTRACT.md, section 17). The helper's Desk reaches it through our relay (integrations/support-relay). Rules:
//
//   - the Desk's page only names the request; whether it may be shown, to whom and for how long the ERP says, asked by this
//     program itself with the approval's key;
//   - the person is asked each time, on the app's own window, with the ERP's name of the helper; no answer in time is a no;
//   - only after Allow one connection is taken, only from the relay's own tag on the private network, and only with this
//     view's one-time secret;
//   - and no picture before the app says that the bar with End now is on the screen; when the bar goes while the window is
//     shown, or is not back in time after the window is, the view ends;
//   - a view starts covered: the picture is flat grey until the Desk's page says what may be seen, and the boxes it names are
//     painted into the raw picture before it is packed; `Cover` is answered once nothing older can leave any more;
//   - view-only: there is no code to use a key, a click or a clipboard; the relay drops them, and so does this;
//   - only the one window of our own app is read; while it is put away or the PC is locked the picture is grey;
//   - it ends when the person ends it, signs out or quits, when the ERP says no or cannot be asked for 50 seconds, when the
//     relay leaves, or at the time limit.
//
// It writes no log itself: Options.Record gets one entry for each request, answer and end.
package support

import (
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"errors"
	"io"
	"net"
	"net/netip"
	"regexp"
	"strings"
	"sync"
	"time"
	"unicode"

	"tailscale.com/client/tailscale/apitype"
)

const (
	// Port is the viewing port of both clients; the private network opens it to RelayTag only.
	Port     = 5900
	RelayTag = "tag:support-relay"

	hello = "support-v1" // the relay's one line before the picture's protocol: hello, the view, its secret
)

const (
	defaultConsent, minConsent, maxConsent = 30 * time.Second, 10 * time.Second, 120 * time.Second
	maxSession                             = 60 * time.Minute

	whoisWait  = 5 * time.Second
	askWait    = 10 * time.Second // for one answer from the ERP
	helloWait  = 10 * time.Second // for the relay's line
	maxCallers = 8                // connections being looked at at the same moment; more are closed unheard
	maxName    = 80               // characters of the helper's name on the person's screen
	maxBoxes   = 32
)

var idForm = regexp.MustCompile(`^[0-9a-f]{32}$`)
var hashForm = regexp.MustCompile(`^[0-9a-f]{64}$`)

// How a view ended: the words of CONTRACT.md, section 17.
var (
	errDeclined   = errors.New("declined")
	errNoAnswer   = errors.New("no_answer")
	errPerson     = errors.New("ended_person")
	errHelper     = errors.New("ended_helper")
	errLost       = errors.New("lost")
	errLimit      = errors.New("time_limit")
	errNotAllowed = errors.New("not_allowed")
	errCover      = errors.New("cover_failed")
	errSignedOut  = errors.New("signed_out")
	errCancelled  = errors.New("cancelled")
)

var reasons = map[string]error{}

func init() {
	for _, e := range []error{errDeclined, errNoAnswer, errPerson, errHelper, errLost, errLimit, errNotAllowed, errCover, errSignedOut, errCancelled} {
		reasons[e.Error()] = e
	}
}

// Message is one line to the app (CONTRACT.md, section 1). Every Open is followed by exactly one support_ended with its id;
// support_ask comes before it when the person is asked, support_started after Allow, support_cover_ok for each cover.
type Message struct {
	T      string `json:"t"`
	ID     string `json:"id"`
	Name   string `json:"name,omitempty"`
	Reason string `json:"reason,omitempty"`
	Seq    int64  `json:"seq,omitempty"`
}

// Entry is one thing to keep a record of: the view, the helper as the ERP names them, what happened.
type Entry struct {
	Time    time.Time `json:"time"`
	View    string    `json:"view,omitempty"`
	Helper  string    `json:"helper,omitempty"`
	Address string    `json:"address,omitempty"`
	Answer  string    `json:"answer"`
}

// State is the ERP's answer about one view.
type State struct {
	Allowed       bool
	State         string // taken: the person is to be asked; allowed: the view runs
	Helper        string
	SecretSHA256  string
	Challenge     string
	Reason        string
	Seconds       int // left of a running view, by the ERP's clock
	AnswerSeconds int
}

// ERP asks the business system. An error means that it gave no usable answer; a refusal is a State that is not allowed.
type ERP interface {
	View(ctx context.Context, view string) (State, error)
	// Answer sends what the person answered, or "ended:<reason>". ok false: the ERP refused it.
	Answer(ctx context.Context, view, challenge, answer string) (ok bool, err error)
}

// Options are set once, in New.
type Options struct {
	AppPID uint32 // the app's process, whose window may be shown (the node's parent)
	Title  string // the title in the picture's protocol

	WhoIs  func(ctx context.Context, remoteAddr string) (*apitype.WhoIsResponse, error) // tsnet's LocalClient.WhoIs
	ERP    ERP
	Send   func(Message) // to the app; called in order
	Record func(Entry)   // may be nil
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
	sizeOf    func(hwnd uintptr) (w, h int) // the window's inside now; 0, 0 when it cannot be told
	callers   chan struct{}
	ctx       context.Context
	stop      context.CancelCauseFunc

	mu      sync.Mutex
	hwnd    uintptr
	visible bool
	changed chan struct{} // closed and replaced when hwnd, visible, the bar or the cover changes
	cur     *request
	leaving sync.Mutex // held while a piece of the picture is packed and written
}

type request struct {
	id     string
	answer chan bool
	end    context.CancelCauseFunc
	ctx    context.Context

	// under Support.mu
	started, bar bool          // support_started was sent; the person sees the bar
	hash         string        // of the one-time secret; "" before Allow and once it was used
	conn         chan net.Conn // the relay's connection, handed over once
	cover        cover
}

// cover is what must not be seen. Its picture's size is part of it: a window of another size is not what the page meant.
type cover struct {
	seq   int64
	all   bool
	boxes []rect
	w, h  int
}

// New checks the options and takes hold of the app's process. Nothing listens before Serve.
func New(o Options) (*Support, error) {
	open, err := windowSource(o.AppPID)
	if err != nil {
		return nil, err
	}
	return newSupport(o, open, windowSize)
}

func newSupport(o Options, open func() (source, error), sizeOf func(uintptr) (int, int)) (*Support, error) {
	if o.WhoIs == nil || o.ERP == nil || o.Send == nil {
		return nil, errors.New("support: WhoIs, ERP and Send are needed")
	}
	if o.Record == nil {
		o.Record = func(Entry) {}
	}
	s := &Support{o: o, time: usual, newSource: open, sizeOf: sizeOf, callers: make(chan struct{}, maxCallers), changed: make(chan struct{})}
	s.ctx, s.stop = context.WithCancelCause(context.Background())
	return s, nil
}

// Serve answers on ln until ln or the Support is closed. ln must be the private network's (tsnet's Listen).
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
			go func() {
				defer func() { <-s.callers }()
				s.meet(c)
			}()
		default:
			c.Close()
		}
	}
}

// Close ends everything, for good (Quit).
func (s *Support) Close() { s.stop(errPerson) }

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
		r.end(errLost)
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
		// Put away and brought back meanwhile, or another change: looked at anew.
		if s.cur != r || !s.visible || r.bar {
			return
		}
		if changed == s.changed {
			r.end(errLost)
		} else {
			s.awaitBar(r)
		}
	})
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

// End is the person's End now. "" is whatever is open.
func (s *Support) End(id string) { s.over(id, errPerson) }

// PageGone: the Desk's page closed the view, or left. Nobody says any more what must be covered.
// So everything is covered before the view ends.
func (s *Support) PageGone() {
	s.mu.Lock()
	if s.cur != nil {
		s.cur.cover.all = true
		s.tell()
	}
	s.mu.Unlock()
	s.over("", errLost)
}

// SignedOut ends an open question or view.
func (s *Support) SignedOut() { s.over("", errSignedOut) }

func (s *Support) over(id string, why error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.cur != nil && (id == "" || s.cur.id == id) {
		s.cur.end(why)
	}
}

// Open is the Desk's word that a helper took the request with this id. It returns at once. An id that is open already is
// left alone; another one while one is open, or one that is no id, is refused.
func (s *Support) Open(id string) {
	if !idForm.MatchString(id) {
		return
	}
	s.mu.Lock()
	if s.ctx.Err() != nil || s.cur != nil {
		same := s.cur != nil && s.cur.id == id
		s.mu.Unlock()
		if !same {
			s.o.Send(Message{T: "support_ended", ID: id, Reason: errNotAllowed.Error()})
		}
		return
	}
	r := &request{id: id, answer: make(chan bool, 1), conn: make(chan net.Conn, 1), cover: cover{seq: -1, all: true}}
	r.ctx, r.end = context.WithCancelCause(s.ctx)
	s.cur = r
	s.mu.Unlock()
	go s.handle(r)
}

// Cover says what may not be seen from now on: everything, or these boxes (x, y, width, height in pixels of the picture; none:
// nothing is covered). seq must be higher than the last one; an older one is left out without an answer. The answer,
// support_cover_ok, comes once no picture without this cover can leave any more; when that takes too long the view ends.
func (s *Support) Cover(seq int64, all bool, boxes [][4]int) {
	s.mu.Lock()
	r := s.cur
	if r == nil || seq <= r.cover.seq || r.ctx.Err() != nil {
		s.mu.Unlock()
		return
	}
	c := cover{seq: seq, all: all || len(boxes) > maxBoxes}
	if !c.all {
		for _, b := range boxes {
			if b[2] < 0 || b[3] < 0 {
				c.all = true // not a box: the page meant something else
			}
			if b[2] > 0 && b[3] > 0 {
				c.boxes = append(c.boxes, rect{clip(b[0]), clip(b[1]), clip(clip(b[0]) + clip(b[2])), clip(clip(b[1]) + clip(b[3]))})
			}
		}
		if c.w, c.h = s.sizeOf(s.hwnd); c.w == 0 {
			c.all = true
		}
	}
	r.cover = c
	s.tell()
	s.mu.Unlock()
	go func() {
		late := time.AfterFunc(s.time.coverWait, func() { r.end(errCover) })
		s.leaving.Lock() // what is being written now was made before; everything after looks at the new cover
		s.leaving.Unlock()
		if late.Stop() && r.ctx.Err() == nil {
			s.o.Send(Message{T: "support_cover_ok", ID: r.id, Seq: seq})
		}
	}()
}

// clip keeps a page's number to a size with which sums cannot run over.
func clip(n int) int { return max(-4*maxSide, min(4*maxSide, n)) }

// view is the window as last told, whether it may be shown now (it is on the screen, and so is the bar), what is covered, and
// a channel that closes when any of that changes.
func (s *Support) view() (hwnd uintptr, visible bool, c cover, changed <-chan struct{}) {
	s.mu.Lock()
	defer s.mu.Unlock()
	c = cover{all: true}
	if s.cur != nil {
		c = s.cur.cover
	}
	return s.hwnd, s.visible && s.hwnd != 0 && s.cur != nil && s.cur.bar, c, s.changed
}

// handle is one request from the Desk's word to its end.
func (s *Support) handle(r *request) {
	name := ""
	record := func(answer string) {
		s.o.Record(Entry{Time: time.Now(), View: r.id, Helper: name, Answer: answer})
	}
	first, err := s.ask(r.ctx, r.id)
	why := errLost
	switch {
	case err != nil:
		record("refused: the ERP gave no answer")
	case !first.Allowed || first.State != "taken" || !hashForm.MatchString(first.SecretSHA256):
		record("refused: not allowed by the ERP")
		why = reasonOf(first.Reason)
		if first.State == "allowed" { // a view of before this program started: nobody can take it over
			s.tellERP(r.id, "ended:lost")
			why = errLost
		}
	case clean(first.Helper) == "":
		record("refused: the helper has no name")
		why = errNotAllowed
	default:
		name = clean(first.Helper)
		why = s.run(r, first, name, record)
	}
	r.end(why)
	s.mu.Lock()
	s.cur = nil
	s.tell()
	s.mu.Unlock()
	select {
	case c := <-r.conn: // it came at the same moment
		c.Close()
	default:
	}
	s.o.Send(Message{T: "support_ended", ID: r.id, Reason: why.Error()})
}

// run asks the person, and shows the window after Allow. It returns why it is over, which the ERP knows by then.
func (s *Support) run(r *request, first State, name string, record func(string)) error {
	s.o.Send(Message{T: "support_ask", ID: r.id, Name: name})
	answered := s.consent(r, first)
	now, err := s.ask(context.WithoutCancel(r.ctx), r.id) // a fresh challenge; and the question may be over by now
	if err != nil {
		record("no answer from the ERP")
		return errLost
	}
	open := now.Allowed && now.State == "taken" && same(first, now) // another attempt is not told about this one's end
	if answered != nil {
		word := answered.Error()
		record(word)
		if open && now.Challenge != "" {
			if answered == errDeclined {
				word = "decline"
			} else if answered != errNoAnswer {
				word = "ended:" + word
			}
			s.answer(r.id, now.Challenge, word)
		}
		return answered
	}
	// Allowed was the helper of the question, not one who took it over meanwhile.
	if !open {
		record("refused: the question was over")
		return reasonOf(now.Reason)
	}
	asked := time.Now()
	expect := func(hash string) { s.mu.Lock(); r.hash = hash; s.mu.Unlock() }
	expect(first.SecretSHA256) // before the ERP lets the relay come, which may be faster than its answer to us
	if ok, err := s.answer(r.id, now.Challenge, "allow"); err != nil || !ok {
		expect("")
		record("refused: the ERP did not take the answer")
		return errLost
	}
	record("accept")
	s.mu.Lock()
	r.started = true
	s.awaitBar(r)
	s.mu.Unlock()
	go s.keepAsking(r, first, asked)
	s.o.Send(Message{T: "support_started", ID: r.id, Name: name})
	why := s.show(r)
	record("session over (" + why.Error() + ")")
	return s.report(r.id, why)
}

// consent waits for the person. nil means Allow and nothing else does. Meanwhile the ERP is asked now and then, so the
// question goes when the helper lets go of it.
func (s *Support) consent(r *request, first State) error {
	wait := time.Duration(first.AnswerSeconds) * time.Second
	if wait < minConsent || wait > maxConsent {
		wait = defaultConsent
	}
	if s.time.consent > 0 { // the tests
		wait = s.time.consent
	}
	late := time.NewTimer(wait)
	defer late.Stop()
	look := time.NewTicker(s.time.lookEvery)
	defer look.Stop()
	gone := make(chan error, 1)
	busy := false
	for {
		select {
		case <-r.ctx.Done():
			return context.Cause(r.ctx)
		case <-late.C:
			return errNoAnswer
		case allow := <-r.answer:
			if r.ctx.Err() != nil { // ended or signed out at the same moment: that wins
				return context.Cause(r.ctx)
			}
			if !allow {
				return errDeclined
			}
			return nil
		case why := <-gone:
			busy = false
			if why != nil {
				return why
			}
		case <-look.C:
			if busy {
				continue
			}
			busy = true
			go func() {
				now, err := s.ask(r.ctx, r.id)
				if err == nil && (!now.Allowed || !same(first, now)) {
					gone <- reasonOf(now.Reason)
					return
				}
				gone <- nil
			}()
		}
	}
}

// show waits for the relay's connection and the bar, and then shows the window until something ends it.
func (s *Support) show(r *request) error {
	late := time.NewTimer(s.time.relayWait)
	defer late.Stop()
	var c net.Conn
	select {
	case <-r.ctx.Done():
		return context.Cause(r.ctx)
	case <-late.C:
		return errLost
	case c = <-r.conn:
	}
	defer c.Close()
	return s.session(r.ctx, c)
}

// keepAsking ends the view when the ERP says no or names another helper or attempt, at the time limit, or when the last yes is too old: whoever could keep the PC
// from the ERP must not gain by it. yes is when the last yes was asked for.
func (s *Support) keepAsking(r *request, first State, yes time.Time) {
	late := time.AfterFunc(time.Until(yes.Add(s.time.yesAge)), func() { r.end(errLost) })
	defer late.Stop()
	limit := time.AfterFunc(maxSession, func() { r.end(errLimit) })
	defer limit.Stop()
	for wait := time.Duration(0); ; wait = s.time.askEvery { // at once: the ERP says how long the view may last
		select {
		case <-r.ctx.Done():
			return
		case <-time.After(wait):
		}
		asked := time.Now()
		now, err := s.ask(r.ctx, r.id)
		if err != nil {
			continue
		}
		if !now.Allowed || now.State != "allowed" {
			r.end(reasonOf(now.Reason))
			return
		}
		if !same(first, now) {
			r.end(errNotAllowed)
			return
		}
		late.Reset(time.Until(asked.Add(s.time.yesAge)))
		if now.Seconds > 0 && time.Duration(now.Seconds)*time.Second < maxSession {
			limit.Reset(time.Duration(now.Seconds) * time.Second)
		}
	}
}

// report tells the ERP why the view is over, unless the ERP knew before: then its word counts.
func (s *Support) report(id string, why error) error {
	now, err := s.ask(context.Background(), id)
	if err != nil {
		return why
	}
	if now.State != "allowed" {
		if now.Reason != "" && why == errLost {
			return reasonOf(now.Reason)
		}
		return why
	}
	s.answer(id, now.Challenge, "ended:"+why.Error())
	return why
}

func (s *Support) tellERP(id, word string) {
	if now, err := s.ask(context.Background(), id); err == nil && now.Challenge != "" {
		s.answer(id, now.Challenge, word)
	}
}

func (s *Support) ask(ctx context.Context, id string) (State, error) {
	ctx, cancel := context.WithTimeout(ctx, askWait)
	defer cancel()
	return s.o.ERP.View(ctx, id)
}

func (s *Support) answer(id, challenge, word string) (bool, error) {
	ctx, cancel := context.WithTimeout(context.Background(), askWait)
	defer cancel()
	return s.o.ERP.Answer(ctx, id, challenge, word)
}

// same: still the helper and the attempt of `first`. The ERP makes a new secret for each attempt and none in between; no hash
// says nothing.
func same(first, now State) bool {
	return now.Helper == first.Helper && (now.SecretSHA256 == "" || now.SecretSHA256 == first.SecretSHA256)
}

func reasonOf(word string) error {
	if e, ok := reasons[word]; ok {
		return e
	}
	return errNotAllowed
}

// meet is one connection: only the relay is heard, and only with the secret of a view the person has allowed.
func (s *Support) meet(c net.Conn) {
	keep := false
	defer func() {
		if !keep {
			c.Close()
		}
	}()
	address := c.RemoteAddr().String()
	refused := func(why string) {
		if ap, err := netip.ParseAddrPort(address); err == nil {
			address = ap.Addr().String()
		}
		s.o.Record(Entry{Time: time.Now(), Address: address, Answer: "refused: " + why})
	}
	if !s.isRelay(address) {
		refused("not the relay")
		return
	}
	// Read to the byte: what follows is the picture's protocol. The length is always the same.
	line := make([]byte, len(hello)+1+32+1+64+1)
	c.SetReadDeadline(time.Now().Add(helloWait))
	if _, err := io.ReadFull(c, line); err != nil {
		refused("no secret")
		return
	}
	c.SetReadDeadline(time.Time{})
	part := bytes.Split(bytes.TrimSuffix(line, []byte("\n")), []byte(" "))
	if line[len(line)-1] != '\n' || len(part) != 3 || string(part[0]) != hello || !idForm.Match(part[1]) || !hashForm.Match(part[2]) {
		refused("not our line")
		return
	}
	sum := sha256.Sum256(part[2])
	s.mu.Lock()
	defer s.mu.Unlock()
	r := s.cur
	if r == nil || r.id != string(part[1]) || r.hash == "" || r.ctx.Err() != nil ||
		subtle.ConstantTimeCompare([]byte(hex.EncodeToString(sum[:])), []byte(r.hash)) != 1 {
		go refused("no such view")
		return
	}
	r.hash = "" // good once
	keep = true
	r.conn <- c
}

// isRelay: the private network's own word, never the other side's. Exactly the relay's tag and no other.
func (s *Support) isRelay(address string) bool {
	ctx, cancel := context.WithTimeout(s.ctx, whoisWait)
	defer cancel()
	w, err := s.o.WhoIs(ctx, address)
	return err == nil && w != nil && w.Node != nil && len(w.Node.Tags) == 1 && w.Node.Tags[0] == RelayTag
}

// clean keeps a name to one short line of visible characters (no line breaks, no direction marks).
func clean(s string) string {
	out := []rune(strings.TrimSpace(strings.Map(func(r rune) rune {
		if !unicode.IsPrint(r) || r == unicode.ReplacementChar {
			return -1
		}
		return r
	}, s)))
	if len(out) > maxName {
		out = out[:maxName]
	}
	return string(out)
}

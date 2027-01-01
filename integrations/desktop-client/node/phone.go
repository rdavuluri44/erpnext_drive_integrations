package main

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"regexp"
	"slices"
	"strings"
	"sync/atomic"
	"time"

	"example.com/erp/wc-node/nearby"
)

// Signing in with two characters from the phone (P422, docs/guides/desktop-client.md). The phone sends a number by
// Bluetooth; this program hears it while nobody is signed in, tells the ERP its SHA-256, and passes on what the person
// typed, all signed with the approval's key. The app draws the field and does the browser's part. An error of any kind
// signs nobody in. The number, the characters, the secret and the note go to nobody but the app and the ERP, and into
// no log and no error text.

const phoneMethod = "/api/method/erpnext_drive_integrations.private_network.phone_signin."

const (
	wayEvery      = 10 * time.Minute // how often the ERP is asked whether this way is on, while the sign-in page stands
	wayKept       = 15 * time.Minute // how long its last answer counts
	wayAgain      = 30 * time.Second // after no answer
	stillHeard    = 3 * time.Second  // a phone heard longer ago is not near any more
	numberKept    = 15 * time.Minute // so long a number can't be used again, so it is asked about once
	numbersMost   = 64               // heard just now and not asked about; those asked about are 320 at most in their 15 minutes
	atOnce        = 4                // questions about numbers under way
	startsMost    = 8                // for one field
	asksMost      = 20               // about new numbers, at once; then room for one more comes back every asksEvery: whoever sends many fills no line to the ERP
	asksEvery     = 3 * time.Second
	passEvery     = 500 * time.Millisecond // what is heard in the air gets in once in this time for each number ...
	passMost      = 10                     // ... and for so many numbers in all
	unusedMost    = 3                      // windows in which nobody typed, within quietAfter; then this PC opens none by itself for quietFor
	quietAfter    = 5 * time.Minute
	quietFor      = 5 * time.Minute
	typedFor      = 30 * time.Second // from the typing to the end
	listenAgain   = 10 * time.Second
	callTries     = 3
	endTries      = 30 // how it ended is said until the ERP has it, a second between: otherwise it ends that sign-in again
	signalDefault = -75
)

var (
	charactersForm = regexp.MustCompile(`^[2-9A-HJKMNP-Z]{2}$`)
	browserForm    = regexp.MustCompile(`^[0-9a-f]{32}$`)
)

// getter asks a page of the ERP without any sign-in.
type getter func(url string) (status int, answer []byte, err error)

func erpGetter(client *http.Client) getter {
	return func(url string) (int, []byte, error) { return sendOnce(client, "GET", url, "", nil) }
}

type phoneStart struct {
	n      nearby.Number
	secret string
	until  time.Time
	polled bool // the ERP is being asked how it stands
}

func (s *phoneStart) hash() string {
	sum := sha256.Sum256(s.n[:])
	return hex.EncodeToString(sum[:])
}

// phoneWindow is the field on the sign-in page: one for all phones that are near.
type phoneWindow struct {
	begun  bool // somebody typed here; the app is still asking for its browser's number
	id     string
	starts []*phoneStart
	by     *phoneStart // after the typing: the start whose secret went along, then the one whose characters they were
	ends   time.Time   // by then the sign-in is over, one way or another
	waits  bool        // the ERP asks the phone first: the note comes with state
}

type phoneHeard struct {
	at    time.Time
	asked bool
}

type phoneSignin struct {
	calls  viewCalls
	get    getter
	send   func(any)
	listen func(context.Context, func(nearby.Number, int)) (string, error)
	lit    func() bool // the screen is on
	nobody func() bool // nobody is signed in here, as far as the node itself knows (README.md): the app's word alone is not enough
	ctx    context.Context

	do   chan func() // everything below belongs to run's goroutine; others hand it work here
	at   string      // where the person is: "", "page" (the sign-in page), "held" (and it waits for a phone)
	busy bool        // the ERP is being asked whether this way is on

	known, on      bool
	minimum        int
	wayAt, wayNext time.Time

	hush       context.CancelFunc // ends the listening
	listenNext time.Time
	heard      map[nearby.Number]*phoneHeard
	room       time.Time // the room for questions is full again at this time
	unused     []time.Time
	quiet      time.Time
	window     *phoneWindow
	stateNext  time.Time
	tried      time.Time // the last typing
	saidQuiet  bool
	flying     int          // questions about numbers under way
	floor      atomic.Int64 // minimum, for the listener's thread
}

func newPhoneSignin(ctx context.Context, calls viewCalls, get getter, send func(any), lit, nobody func() bool) *phoneSignin {
	return &phoneSignin{ctx: ctx, calls: calls, get: get, send: send, lit: lit, nobody: nobody, listen: nearby.Listen, do: make(chan func(), 64),
		heard: map[nearby.Number]*phoneHeard{}, minimum: signalDefault}
}

var errSomebody, errOver = errors.New("somebody is signed in"), errors.New("the time is over")

type phoneLine struct {
	T       string `json:"t"`
	ID      string `json:"id,omitempty"`
	On      *bool  `json:"on,omitempty"`
	Known   *bool  `json:"known,omitempty"`
	Seconds int    `json:"seconds,omitempty"`
	Why     string `json:"why,omitempty"`
	Note    string `json:"note,omitempty"`
	Number  string `json:"number,omitempty"`
}

// waits: the sign-in page stands there for a phone, and nobody is signed in.
func (p *phoneSignin) waits() bool { return p.at == "held" && p.nobody() }

// run does everything in one goroutine. It wakes up by itself only while the sign-in page stands.
func (p *phoneSignin) run() {
	tick := time.NewTicker(250 * time.Millisecond)
	tick.Stop()
	defer tick.Stop()
	ticks := false
	for {
		select {
		case <-p.ctx.Done():
			return
		case f := <-p.do:
			f()
		case <-tick.C:
		}
		p.look()
		if want := p.at != "" || p.window != nil; want != ticks {
			if ticks = want; ticks {
				tick.Reset(250 * time.Millisecond)
			} else {
				tick.Stop()
			}
		}
	}
}

// hand gives run something to do.
func (p *phoneSignin) hand(f func()) {
	select {
	case p.do <- f:
	case <-p.ctx.Done():
	}
}

// What the app says (CONTRACT.md, section 1).

func (p *phoneSignin) where(at string) {
	if at != "page" && at != "held" {
		at = ""
	}
	if at != "" && p.at == "" { // the page opens
		if p.known {
			p.sayWay()
		} else {
			p.wayNext = time.Time{}
		}
	}
	p.at = at
	if w := p.window; w != nil && at != "held" && (w.by == nil || at == "") {
		if w.by == nil {
			p.over("other_way")
		} else {
			p.over("failed")
		}
	}
}

// press: a press on the line ends the quiet time. At any other time it is none.
func (p *phoneSignin) press() {
	if time.Now().Before(p.quiet) {
		p.quiet, p.unused = time.Time{}, nil
	}
}

// typing: both characters stand there. The word with them comes a moment later, maybe after the time.
func (p *phoneSignin) typing(id string) {
	if p.window != nil && p.window.id == id {
		p.window.begun = true
	}
}

func (p *phoneSignin) typed(id, characters, browser string) {
	w := p.window
	if w == nil || w.id != id || w.by != nil {
		return
	}
	p.tried = time.Now()
	characters = strings.ToUpper(characters)
	if !charactersForm.MatchString(characters) { // no code has such a character
		p.refused("wrong_code")
		return
	}
	if !browserForm.MatchString(browser) {
		p.refused("failed")
		return
	}
	s := w.starts[len(w.starts)-1]
	ends := time.Now().Add(typedFor)
	w.by, w.ends = s, ends
	p.later(func() (json.RawMessage, error) {
		if !time.Now().Before(ends) {
			return nil, errOver
		}
		return p.signed("typed", map[string]string{"secret": s.secret, "characters": characters, "browser": browser}, "wc-typed-v1", s.secret, characters, browser)
	}, func(raw json.RawMessage, err error) {
		if p.window != w {
			return
		}
		var m phoneAnswer
		if err != nil || json.Unmarshal(raw, &m) != nil {
			p.refused("failed")
			return
		}
		if !m.OK && (m.Code == "too_late" || m.Code == "not_yours") {
			p.closed()
			return
		}
		if !m.OK && m.Code == "wrong_code" {
			p.refused("wrong_code")
			return
		}
		// Two phones may be near: the ERP says whose characters these were. From here on it is about that one.
		i := slices.IndexFunc(w.starts, func(s *phoneStart) bool { return s.hash() == m.Hash })
		if !m.OK || i < 0 || (!m.Wait && m.Note == "") {
			p.refused("failed")
			return
		}
		w.by = w.starts[i]
		if w.waits = m.Note == ""; !w.waits {
			p.noted(m.Note)
		}
	}, endTries) // a busy moment of the ERP ends no sign-in; the time does
}

// ended: the app is done with the sign-in, or could not do it.
func (p *phoneSignin) ended(id, end string) {
	if p.window != nil && p.window.id == id && p.window.by != nil {
		if end != "signed_in" {
			end = "failed"
		}
		p.over(end)
	}
}

// What the ERP answers.
type phoneAnswer struct {
	OK      bool   `json:"ok"`
	Code    string `json:"code"`
	Show    bool   `json:"show"`
	Secret  string `json:"secret"`
	Seconds int    `json:"seconds_left"`
	Wait    bool   `json:"wait"`
	Note    string `json:"note"`
	Hash    string `json:"number_hash"`
	State   string `json:"state"`
}

// noted: the ERP's word is there. The app gives it to the sign-in service, together with the number that belongs to it.
func (p *phoneSignin) noted(note string) {
	w := p.window
	if len(note) > 1000 {
		p.refused("failed")
		return
	}
	w.waits = false
	p.send(phoneLine{T: "phone_note", ID: w.id, Note: note, Number: hex.EncodeToString(w.by.n[:])})
}

func (p *phoneSignin) sayWay() {
	p.send(phoneLine{T: "phone_way", On: &[]bool{p.on}[0], Known: &[]bool{p.known}[0]})
}

// look does what is due.
func (p *phoneSignin) look() {
	now := time.Now()
	if p.known && now.Sub(p.wayAt) >= wayKept {
		p.known, p.on = false, false
		p.sayWay()
	}
	if quiet := now.Before(p.quiet); quiet != p.saidQuiet { // only then the line can be pressed
		p.saidQuiet = quiet
		p.send(phoneLine{T: "phone_quiet", On: &quiet})
	}
	if p.at != "" && !p.busy && !now.Before(p.wayNext) {
		p.askWay()
	}
	if w := p.window; w != nil && !p.nobody() { // somebody is signed in: this start is over
		p.refused("failed")
	}
	if want := p.waits() && p.on; want && p.hush == nil && !now.Before(p.listenNext) {
		p.hear()
	} else if !want && p.hush != nil {
		p.hush()
	}
	for n, h := range p.heard {
		if age := now.Sub(h.at); age > numberKept || !h.asked && age > stillHeard {
			delete(p.heard, n)
		} else if !h.asked && now.Sub(h.at) <= stillHeard && p.may(now) {
			h.asked = true
			p.ask(n)
		}
	}
	if p.window != nil {
		p.lookWindow(now)
	}
}

// may: a window may open now. A PC whose screen is dark has heard nobody; it asks when somebody wakes it, if the phone is
// still there.
func (p *phoneSignin) may(now time.Time) bool {
	return p.waits() && p.on && p.lit() && !now.Before(p.quiet) && !p.crowded(now) && (p.window == nil || p.window.by == nil)
}

// crowded: no other number is asked about now.
func (p *phoneSignin) crowded(now time.Time) bool {
	return p.room.Sub(now) > (asksMost-1)*asksEvery || p.flying >= atOnce
}

func (p *phoneSignin) askWay() {
	p.busy = true
	go func() {
		status, raw, err := p.get(p.calls.r.origin + phoneMethod + "offered")
		var said struct {
			Message struct {
				OK     *bool `json:"ok"`
				SignIn *bool `json:"sign_in"`
				Signal *int  `json:"minimum_signal"`
			} `json:"message"`
		}
		m := &said.Message
		good := err == nil && status == 200 && json.Unmarshal(raw, &said) == nil && m.OK != nil && *m.OK && m.SignIn != nil && m.Signal != nil
		p.hand(func() {
			p.busy = false
			now := time.Now()
			if !good {
				p.wayNext = now.Add(wayAgain)
				if !p.known {
					p.sayWay() // nobody has to wait for an answer that does not come
				}
				return
			}
			p.known, p.on, p.minimum = true, *m.SignIn, min(-50, max(-90, *m.Signal))
			p.floor.Store(int64(p.minimum))
			p.wayAt, p.wayNext = now, now.Add(wayEvery)
			p.sayWay()
		})
	}()
}

// hear listens until it is hushed, or until Windows ends it: then it tries again after a while.
func (p *phoneSignin) hear() {
	ctx, hush := context.WithCancel(p.ctx)
	p.hush = hush
	p.floor.Store(int64(p.minimum))
	over := false
	time.AfterFunc(300*time.Millisecond, func() { // without a radio Windows ends it at once
		p.hand(func() {
			if !over {
				p.send(phoneLine{T: "phone_hears"})
			}
		})
	})
	go func() {
		var air gate
		why := p.listens(ctx, func(n nearby.Number, dBm int) {
			if dBm < int(p.floor.Load()) || !air.passes(n, time.Now()) {
				return
			}
			select { // on a thread of Windows': it never waits
			case p.do <- func() { p.near(n, dBm) }:
			default:
			}
		})
		asked := ctx.Err() != nil
		hush()
		p.hand(func() {
			p.hush, over = nil, true
			if !asked {
				p.listenNext = time.Now().Add(listenAgain)
				p.send(phoneLine{T: "phone_deaf", Why: why})
			}
		})
	}()
}

// gate stands before everything else that hears: one cap on all numbers, known or new, so that nobody's flood fills run's line.
type gate struct {
	since time.Time
	in    map[nearby.Number]bool
}

func (g *gate) passes(n nearby.Number, now time.Time) bool {
	if g.in == nil || now.Sub(g.since) >= passEvery {
		g.since, g.in = now, map[nearby.Number]bool{}
	}
	if g.in[n] || len(g.in) >= passMost {
		return false
	}
	g.in[n] = true
	return true
}

// listens: whatever goes wrong there ends the listening only, and the app hears of it.
func (p *phoneSignin) listens(ctx context.Context, heard func(nearby.Number, int)) (why string) {
	defer func() {
		if recover() != nil {
			why = "other"
		}
	}()
	why, _ = p.listen(ctx, heard)
	return why
}

func (p *phoneSignin) near(n nearby.Number, dBm int) {
	if !p.waits() || !p.on || dBm < p.minimum || dBm > 20 { // 127 is Bluetooth's "not known"
		return
	}
	h := p.heard[n]
	if h == nil {
		// A number made up costs nothing, so many of them must cost nothing here either: what is too much is dropped and not remembered. A phone
		// says its number all the time and is heard again.
		fresh := 0
		for _, h := range p.heard {
			if !h.asked {
				fresh++
			}
		}
		if fresh >= numbersMost || p.crowded(time.Now()) {
			return
		}
		h = &phoneHeard{}
		p.heard[n] = h
	}
	h.at = time.Now()
}

func (p *phoneSignin) ask(n nearby.Number) {
	at := time.Now()
	if p.room.Before(at) {
		p.room = at
	}
	p.room = p.room.Add(asksEvery)
	p.flying++
	s := &phoneStart{n: n}
	p.later(func() (json.RawMessage, error) {
		return p.signed("heard", map[string]string{"number_hash": s.hash(), "place": "out"}, "wc-heard-v1", s.hash(), "out")
	}, func(raw json.RawMessage, err error) {
		p.flying--
		if errors.Is(err, errNoAnswer) { // nothing was decided: when it is still heard, it is asked about again
			delete(p.heard, n)
			return
		}
		var m phoneAnswer
		if err != nil || json.Unmarshal(raw, &m) != nil || !m.OK || !m.Show || !challengeForm.MatchString(m.Secret) || m.Seconds < 1 || m.Seconds > 60 {
			return
		}
		s.secret, s.until = m.Secret, time.Now().Add(time.Duration(m.Seconds)*time.Second)
		// The person went another way in the meantime, or has typed: a try counts for every start this PC had told of, so this one has none left.
		if !p.waits() || (p.window != nil && p.window.by != nil) || at.Before(p.tried) || (p.window != nil && len(p.window.starts) >= startsMost) {
			p.end(s.secret, "other_way")
			return
		}
		if p.window == nil {
			id := make([]byte, 8)
			rand.Read(id)
			p.window, p.stateNext = &phoneWindow{id: hex.EncodeToString(id)}, time.Now().Add(time.Second)
		}
		p.window.starts = append(p.window.starts, s)
		p.sayWindow()
	})
}

// sayWindow tells the app the time that is left: the longest of them all.
func (p *phoneSignin) sayWindow() {
	var left time.Duration
	for _, s := range p.window.starts {
		left = max(left, time.Until(s.until))
	}
	p.send(phoneLine{T: "phone_window", ID: p.window.id, Seconds: max(1, int(left.Round(time.Second)/time.Second))})
}

func (p *phoneSignin) lookWindow(now time.Time) {
	w := p.window
	ask := w.starts
	if w.by != nil {
		if !now.Before(w.ends) {
			p.refused("failed")
			return
		}
		ask = []*phoneStart{w.by}
	} else {
		w.starts = slices.DeleteFunc(w.starts, func(s *phoneStart) bool { return !now.Before(s.until) })
		if ask = w.starts; len(ask) == 0 {
			p.unusedWindow(now)
			return
		}
	}
	if now.Before(p.stateNext) {
		return
	}
	p.stateNext = now.Add(time.Second)
	for _, s := range ask {
		if s.polled {
			continue // its last question is still under way
		}
		s.polled = true
		go func() {
			raw, err := p.plain(map[string]string{"secret": s.secret})
			var m phoneAnswer
			answered := err == nil && json.Unmarshal(raw, &m) == nil
			p.hand(func() {
				s.polled = false
				if answered { // no answer ends nothing: asked again in a second
					p.state(w, s, m)
				}
			})
		}()
	}
}

func (p *phoneSignin) state(w *phoneWindow, s *phoneStart, m phoneAnswer) {
	if p.window != w {
		return
	}
	over := !m.OK || m.State == "ended"
	if w.by != nil {
		if s != w.by || !w.waits {
			return
		}
		if over {
			p.refused("failed")
		} else if m.Note != "" {
			p.noted(m.Note)
		}
		return
	}
	if !over && m.State != "typed" { // "typed": on another PC
		return
	}
	w.starts = slices.DeleteFunc(w.starts, func(o *phoneStart) bool { return o == s })
	switch {
	case len(w.starts) > 0:
		p.sayWindow()
	case over:
		p.unusedWindow(time.Now())
	default:
		p.closed()
	}
}

// unusedWindow: nobody typed anything anywhere. After some of them this PC stays quiet for a while, so that nobody can
// keep its sign-in page busy from a phone.
func (p *phoneSignin) unusedWindow(now time.Time) {
	if p.window.begun {
		p.closed()
		return
	}
	p.unused = append(slices.DeleteFunc(p.unused, func(t time.Time) bool { return now.Sub(t) >= quietAfter }), now)
	if len(p.unused) >= unusedMost {
		p.unused, p.quiet = nil, now.Add(quietFor)
	}
	p.closed()
}

// closed: the page is at rest again, without a word.
func (p *phoneSignin) closed() {
	p.send(phoneLine{T: "phone_closed", ID: p.window.id})
	p.window = nil
}

// refused: nobody is signed in, and the page says so.
func (p *phoneSignin) refused(why string) {
	p.send(phoneLine{T: "phone_refused", ID: p.window.id, Why: why})
	p.over("failed")
}

// over closes the window and tells the ERP how it ended.
func (p *phoneSignin) over(end string) {
	w := p.window
	p.window = nil
	for _, s := range w.starts {
		if w.by == nil || s == w.by {
			p.end(s.secret, end)
		}
	}
}

func (p *phoneSignin) end(secret, end string) {
	p.later(func() (json.RawMessage, error) { return p.plain(map[string]string{"secret": secret, "end": end}) }, func(json.RawMessage, error) {}, endTries)
}

// later asks the ERP beside run, again when no answer came, and hands run what came.
func (p *phoneSignin) later(ask func() (json.RawMessage, error), then func(json.RawMessage, error), tries ...int) {
	most := callTries
	if len(tries) > 0 {
		most = tries[0]
	}
	go func() {
		raw, err := ask()
		for try := 1; try < most && errors.Is(err, errNoAnswer); try++ {
			select {
			case <-p.ctx.Done():
				return
			case <-time.After(time.Second):
			}
			raw, err = ask()
		}
		p.hand(func() { then(raw, err) })
	}()
}

const phoneWait = 8 * time.Second // for one answer

func (p *phoneSignin) signed(call string, body map[string]string, word string, more ...string) (json.RawMessage, error) {
	if !p.nobody() { // also before a second try: nothing is signed for the app once somebody is signed in
		return nil, errSomebody
	}
	ctx, cancel := context.WithTimeout(p.ctx, phoneWait)
	defer cancel()
	return settled(p.calls.call(ctx, phoneMethod+call, body, word, more...))
}

func (p *phoneSignin) plain(body map[string]string) (json.RawMessage, error) {
	ctx, cancel := context.WithTimeout(p.ctx, phoneWait)
	defer cancel()
	return settled(p.calls.plain(ctx, phoneMethod+"state", body))
}

// settled: "not_available" is the ERP being busy for a moment, "limited" too many calls. It decided nothing, so that is no answer.
func settled(raw json.RawMessage, err error) (json.RawMessage, error) {
	var m phoneAnswer
	if err == nil && json.Unmarshal(raw, &m) == nil && !m.OK && (m.Code == "not_available" || m.Code == "limited") {
		return nil, errNoAnswer
	}
	return raw, err
}

package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/coder/websocket"
)

const path = "/support-relay/"

// The clocks; only the tests change them.
type timing struct {
	ticket, erp, dial, opening, write, ping, every, yes, last, settle time.Duration
}

var usual = timing{
	ticket:  10 * time.Second, // for the first message
	erp:     10 * time.Second, // for one answer of the ERP
	dial:    15 * time.Second, // for the device's port
	opening: 20 * time.Second, // for the protocol's beginning; the device waits here for the person's bar
	write:   30 * time.Second, // for a helper who does not take what is sent
	ping:    20 * time.Second, // is the helper's page still there
	every:   20 * time.Second, // the ERP is asked again
	yes:     50 * time.Second, // and a yes counts this long
	last:    time.Hour,        // no view is longer, whatever the ERP says
	settle:  4 * time.Second,  // the device left: it may be telling the ERP why
}

// The reasons a view ends with, as CONTRACT.md, section 17 has them.
var reasons = map[string]bool{"cancelled": true, "declined": true, "no_answer": true, "ended_person": true, "ended_helper": true, "lost": true,
	"time_limit": true, "not_allowed": true, "cover_failed": true, "signed_out": true}

var (
	passForm   = regexp.MustCompile(`^(([0-9a-f]{32})/([0-9]{1,9})-([0-9a-f]{64}))-([0-9a-f]{64})$`)
	wordForm   = regexp.MustCompile(`^[0-9a-f]{64}$`)
	deviceForm = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`)
	tags       = map[string]bool{"tag:thinclient": true, "tag:desktopclient": true}
)

// entry is one line of the log: which view, how long, how it ended. Never a picture, a ticket, a secret or a name.
type entry struct {
	Time    time.Time `json:"time"`
	View    string    `json:"view"`
	Seconds int       `json:"seconds"`
	Ended   string    `json:"ended"`
}

type relay struct {
	site string // https://<host> of the Desk: the only page that may connect, whatever name leads here, and where the ERP answers
	key  string
	http *http.Client
	dial func(ctx context.Context, device, tag string) (net.Conn, error)
	log  func(entry)
	time timing

	waiting, views chan struct{} // places: connections without a good ticket yet, and views
	mu             sync.Mutex
	from           map[string]int       // how many of the waiting ones one attempt of a view has
	used           map[string]time.Time // the tickets shown, as their hashes
	live           sync.WaitGroup
	ctx            context.Context // ends with the program
}

func newRelay(ctx context.Context, site, key string, views int, dial func(context.Context, string, string) (net.Conn, error), log func(entry)) *relay {
	return &relay{site: site, key: key, dial: dial, log: log, time: usual, ctx: ctx, from: map[string]int{}, used: map[string]time.Time{}, waiting: make(chan struct{}, 4*views), views: make(chan struct{}, views),
		http: &http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
}

// perAttempt: how many connections of one attempt of a view may wait. The Desk opens one; another for a page loaded anew.
const perAttempt = 2

// passed reads the address the ERP made (relay_api.address): view, attempt and the ticket's hash, signed with our key. A caller
// without one gets no place, so nobody can fill the places for the others. It is not counted by network address: all thin
// clients come from one, the gate's.
func (l *relay) passed(of string) (view, attempt, hash string, ok bool) {
	m := passForm.FindStringSubmatch(of)
	if m == nil {
		return
	}
	mac := hmac.New(sha256.New, []byte(l.key))
	io.WriteString(mac, "support-relay-v1 "+m[1])
	return m[2], m[2] + "/" + m[3], m[4], hmac.Equal([]byte(hex.EncodeToString(mac.Sum(nil))), []byte(m[5]))
}

// first: the ticket the address was made for, and not shown before. No other question reaches the ERP.
func (l *relay) first(ticket, hash string) bool {
	sum := sha256.Sum256([]byte(ticket))
	if !hmac.Equal([]byte(hex.EncodeToString(sum[:])), []byte(hash)) {
		return false
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	for old, at := range l.used {
		if time.Since(at) > time.Hour { // the ERP takes none that is older than 30 seconds
			delete(l.used, old)
		}
	}
	if _, again := l.used[hash]; again {
		return false
	}
	l.used[hash] = time.Now()
	return true
}

// wait takes a waiting place, or gives nil: all are taken, or this attempt has its share.
func (l *relay) wait(from string) func() {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.from[from] >= perAttempt {
		return nil
	}
	select {
	case l.waiting <- struct{}{}:
	default:
		return nil
	}
	l.from[from]++
	return sync.OnceFunc(func() {
		l.mu.Lock()
		defer l.mu.Unlock()
		if l.from[from]--; l.from[from] == 0 {
			delete(l.from, from)
		}
		<-l.waiting
	})
}

func (l *relay) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	view, attempt, hash, signed := l.passed(strings.TrimPrefix(r.URL.Path, path))
	switch {
	case !strings.HasPrefix(r.URL.Path, path) || view == "" || r.URL.RawQuery != "":
		http.Error(w, "", http.StatusNotFound)
		return
	case len(r.Header.Values("Origin")) != 1 || r.Header.Get("Origin") != l.site, !signed:
		http.Error(w, "", http.StatusForbidden)
		return
	}
	free := l.wait(attempt)
	if free == nil {
		http.Error(w, "", http.StatusServiceUnavailable)
		return
	}
	defer free()
	l.live.Add(1)
	defer l.live.Done()
	// The origin is checked above, whole; the library would compare the host only.
	c, err := websocket.Accept(w, r, &websocket.AcceptOptions{InsecureSkipVerify: true, CompressionMode: websocket.CompressionDisabled})
	if err != nil {
		return
	}
	defer c.CloseNow()
	c.SetReadLimit(64 << 10) // one message of the helper's; a clipboard of theirs comes in pieces or not at all
	l.view(c, view, hash, free)
}

// say is a word to the helper's Desk. Nothing on the connection hangs on the view's own context: the library closes the
// connection when a context ends, and the last word must still arrive.
func (l *relay) say(c *websocket.Conn, word map[string]any) error {
	b, _ := json.Marshal(word)
	ctx, cancel := context.WithTimeout(context.Background(), l.time.write)
	defer cancel()
	return c.Write(ctx, websocket.MessageText, b)
}

func (l *relay) over(c *websocket.Conn, reason string) {
	l.say(c, map[string]any{"ended": reason})
	c.Close(websocket.StatusNormalClosure, "")
}

// view is one connection from its ticket to its end. free gives back its waiting place.
func (l *relay) view(c *websocket.Conn, id, hash string, free func()) {
	ctx, cancel := context.WithTimeout(l.ctx, l.time.ticket)
	kind, raw, err := c.Read(ctx)
	cancel()
	var first struct {
		Ticket string `json:"ticket"`
	}
	if err != nil || kind != websocket.MessageText || json.Unmarshal(raw, &first) != nil || !wordForm.MatchString(first.Ticket) || !l.first(first.Ticket, hash) {
		l.over(c, "not_allowed")
		return
	}
	select {
	case l.views <- struct{}{}:
	default:
		l.over(c, "lost")
		return
	}
	defer func() { <-l.views }()
	asked := time.Now()
	var pass struct {
		OK      bool        `json:"ok"`
		Code    string      `json:"code"`
		Device  string      `json:"device"`
		Tag     string      `json:"tag"`
		Secret  string      `json:"secret"`
		Seconds int         `json:"seconds"`
		Attempt json.Number `json:"attempt"`
	}
	if err := l.erp("redeem", map[string]any{"ticket": first.Ticket, "view": id}, &pass); err != nil || pass.Code == "not_available" {
		l.over(c, "lost") // no answer of the ERP is no word about anybody's rights
		return
	}
	if !pass.OK || pass.Seconds <= 0 ||
		!deviceForm.MatchString(pass.Device) || !tags[pass.Tag] || !wordForm.MatchString(pass.Secret) {
		l.over(c, "not_allowed")
		return
	}
	free()

	ctx, end := context.WithCancelCause(l.ctx)
	defer end(nil)
	go l.keepAsking(ctx, end, id, pass.Attempt, asked, time.Duration(pass.Seconds)*time.Second)
	err = l.pass(ctx, c, pass.Device, pass.Tag, "support-v1 "+id+" "+pass.Secret+"\n")
	reason := ""
	var known ended
	var gone helperGone
	switch {
	case errors.As(context.Cause(ctx), &known):
		reason = string(known)
	case l.ctx.Err() != nil:
		reason = l.settled(id, pass.Attempt, "lost")
	case errors.As(err, &gone) && gone.goodbye:
		reason = l.settled(id, pass.Attempt, "ended_helper")
	case errors.As(err, &gone):
		reason = l.settled(id, pass.Attempt, "lost")
	default: // the device left, or spoke otherwise than it should: it may say why to the ERP right now
		for until := time.Now().Add(l.time.settle); time.Now().Before(until) && reason == ""; time.Sleep(l.time.settle / 8) {
			if a, err := l.still(id, pass.Attempt, ""); err == nil && !a.allowed {
				reason = a.reason
			}
		}
		if reason == "" {
			reason = l.settled(id, pass.Attempt, "lost")
		}
	}
	l.log(entry{time.Now().UTC(), id, int(time.Since(asked).Seconds()), reason})
	l.over(c, reason)
}

// ended is a reason the ERP or the clock gave.
type ended string

func (e ended) Error() string { return string(e) }

// helperGone: the helper's page is no longer there. goodbye: it said so itself.
type helperGone struct{ goodbye bool }

func (helperGone) Error() string { return "the helper is gone" }

// pass connects the helper to the device until one of them, the ERP or the clock ends it.
func (l *relay) pass(ctx context.Context, c *websocket.Conn, device, tag, line string) error {
	dialing, cancel := context.WithTimeout(ctx, l.time.dial)
	d, err := l.dial(dialing, device, tag)
	cancel()
	if err != nil {
		return err
	}
	defer d.Close()
	defer context.AfterFunc(ctx, func() { d.Close() })()
	d.SetDeadline(time.Now().Add(l.time.opening))
	if _, err := io.WriteString(d, line); err != nil {
		return err
	}
	if err := l.say(c, map[string]any{"ok": true}); err != nil {
		return helperGone{}
	}
	in, out := &fromHelper{c: c}, &toHelper{c: c, wait: l.time.write}
	s := &screen{device: bufio.NewReaderSize(d, 64<<10), toDev: d, helper: bufio.NewReaderSize(in, 4<<10), toHelp: bufio.NewWriterSize(out, 64<<10)}
	s.covered = func(word string) error {
		if err := s.toHelp.Flush(); err != nil {
			return err
		}
		if l.say(c, map[string]any{"covered": word}) != nil {
			return helperGone{}
		}
		return nil
	}
	late := time.AfterFunc(l.time.opening, func() { c.CloseNow() })
	err = s.open()
	if !late.Stop() && err == nil {
		err = errProtocol
	}
	if err != nil {
		return err
	}
	d.SetDeadline(time.Time{})
	done := make(chan error, 3)
	go func() { done <- s.pictures() }()
	go func() { done <- s.wishes() }()
	go func() {
		for {
			select {
			case <-ctx.Done():
				done <- context.Cause(ctx)
				return
			case <-time.After(l.time.ping):
			}
			t, cancel := context.WithTimeout(context.Background(), l.time.write)
			err := c.Ping(t)
			cancel()
			if err != nil {
				done <- helperGone{}
				return
			}
		}
	}()
	return <-done
}

// fromHelper reads the helper's binary messages as one stream.
type fromHelper struct {
	c    *websocket.Conn
	left []byte
}

func (f *fromHelper) Read(b []byte) (int, error) {
	for len(f.left) == 0 {
		kind, raw, err := f.c.Read(context.Background())
		if err != nil {
			code := websocket.CloseStatus(err)
			return 0, helperGone{code == websocket.StatusNormalClosure || code == websocket.StatusGoingAway}
		}
		if kind != websocket.MessageBinary {
			return 0, errProtocol
		}
		f.left = raw
	}
	n := copy(b, f.left)
	f.left = f.left[n:]
	return n, nil
}

type toHelper struct {
	c    *websocket.Conn
	wait time.Duration
}

func (t *toHelper) Write(b []byte) (int, error) {
	ctx, cancel := context.WithTimeout(context.Background(), t.wait)
	defer cancel()
	if t.c.Write(ctx, websocket.MessageBinary, b) != nil {
		return 0, helperGone{}
	}
	return len(b), nil
}

// ---- the ERP ----

// keepAsking ends the view when the ERP says no, at its time, or when the last yes is too old.
func (l *relay) keepAsking(ctx context.Context, end context.CancelCauseFunc, id string, attempt json.Number, yes time.Time, left time.Duration) {
	limit := time.AfterFunc(min(left, l.time.last), func() { end(ended("time_limit")) })
	defer limit.Stop()
	late := time.AfterFunc(time.Until(yes.Add(l.time.yes)), func() { end(ended("lost")) })
	defer late.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-time.After(l.time.every):
		}
		asked := time.Now()
		a, err := l.still(id, attempt, "")
		if err != nil {
			continue
		}
		if !a.allowed {
			end(ended(a.reason))
			return
		}
		late.Reset(time.Until(asked.Add(l.time.yes)))
	}
}

type answer struct {
	allowed bool
	reason  string
}

func (l *relay) still(id string, attempt json.Number, over string) (answer, error) {
	ask := map[string]any{"view": id, "attempt": attempt}
	if over != "" {
		ask["over"] = over
	}
	var m struct {
		OK      bool   `json:"ok"`
		Allowed *bool  `json:"allowed"`
		Reason  string `json:"reason"`
	}
	if err := l.erp("still", ask, &m); err != nil {
		return answer{}, err
	}
	if !m.OK || m.Allowed == nil {
		return answer{}, errNoAnswer
	}
	if !reasons[m.Reason] {
		m.Reason = "not_allowed"
	}
	return answer{*m.Allowed, m.Reason}, nil
}

// settled tells the ERP that the view is over and why; what the ERP had before counts more.
func (l *relay) settled(id string, attempt json.Number, why string) string {
	if a, err := l.still(id, attempt, why); err == nil && !a.allowed {
		return a.reason
	}
	return why
}

var errNoAnswer = errors.New("the ERP gave no usable answer")

func (l *relay) erp(method string, ask any, into any) error {
	body, err := json.Marshal(ask)
	if err != nil {
		return errNoAnswer
	}
	ctx, cancel := context.WithTimeout(context.Background(), l.time.erp) // also while the program ends
	defer cancel()
	r, err := http.NewRequestWithContext(ctx, "POST", l.site+"/api/method/erpnext_drive_integrations.support_help.relay_api."+method, bytes.NewReader(body))
	if err != nil {
		return errNoAnswer
	}
	r.Header.Set("Content-Type", "application/json")
	r.Header.Set("Accept", "application/json")
	r.Header.Set("User-Agent", "support-relay/1")
	r.Header.Set("X-Support-Relay-Key", l.key)
	resp, err := l.http.Do(r)
	if err != nil {
		return errNoAnswer // the library's text may hold the address
	}
	defer resp.Body.Close()
	var m struct {
		Message json.RawMessage `json:"message"`
	}
	if resp.StatusCode != 200 || json.NewDecoder(io.LimitReader(resp.Body, 64<<10)).Decode(&m) != nil || len(m.Message) == 0 || json.Unmarshal(m.Message, into) != nil {
		return errNoAnswer
	}
	return nil
}

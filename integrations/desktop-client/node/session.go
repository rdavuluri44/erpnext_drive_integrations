package main

// The Work session and what the ERP is told about it, as on a thin client (tcsession.py, tclocalsend.py's Journal): the
// Desk hands over the ticket the ERP signed for the signed-in person, and from then on the node writes the session's
// start, beats and end, and each LocalSend transfer, with that ticket. What the ERP has not taken yet waits in a file
// sealed for this Windows user (a ticket is a secret), and goes again later.

import (
	"bytes"
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/json"
	"errors"
	"io"
	"math/big"
	"net"
	"net/http"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"sync"
	"time"

	"tailscale.com/ipn"
)

const (
	erpMethods   = "/api/method/erpnext_drive_integrations.thinclient_sessions."
	eventMethod  = erpMethods + "api.event"
	reportMethod = erpMethods + "localsend_api.report"

	beatEvery  = 300 * time.Second // the ERP closes a session it has not heard of for a while
	eventsMax  = 500
	reportsMax = 2000 // the oldest go first
	reportDays = 30
	erpWait    = 10 * time.Second
)

var retryWaits = []time.Duration{15 * time.Second, 30 * time.Second, time.Minute, 2 * time.Minute, 5 * time.Minute}

var (
	sessionID  = regexp.MustCompile(`^[0-9a-f]{32}$`)
	ticketForm = regexp.MustCompile(`^v1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{20,100}$`)
	endReasons = []string{"sign-out", "idle", "restart", "short-session", "restricted-hours", "unknown"}
)

type workSession struct {
	ID     string `json:"id"`
	Ticket string `json:"ticket"`
	User   string `json:"user"`
	Start  int64  `json:"start"`
	Beat   int64  `json:"beat"`
}

type sessionEvent struct {
	Session string `json:"session"`
	Ticket  string `json:"ticket"`
	Kind    string `json:"kind"` // start, beat or end
	At      int64  `json:"at"`
	Reason  string `json:"reason,omitempty"`
}

// outbox holds the open session and everything the ERP has not taken yet.
type outbox struct {
	store  *sealed
	device string
	origin string // the Desk's address, https://name
	post   func(url string, body []byte) (status int, answer []byte, err error)
	now    func() time.Time

	mu       sync.Mutex
	nextID   string
	Open     *workSession   `json:"open"`
	Events   []sessionEvent `json:"events"`
	Reports  []report       `json:"reports"`
	failures int
	nextTry  time.Time
}

const outboxKey, certKey, keyKey = "outbox", "certificate", "key"

func openOutbox(store *sealed, device, origin string, post func(string, []byte) (int, []byte, error)) *outbox {
	o := &outbox{store: store, device: device, origin: origin, post: post, now: time.Now, nextID: randomHex(16)}
	if raw, err := store.ReadState(outboxKey); err == nil {
		json.Unmarshal(raw, o)
	}
	if o.Open != nil { // the PC or the program ended without a sign-out: closed at its last word
		o.event(*o.Open, "end", o.Open.Beat, "unknown")
		o.Open = nil
		o.keep()
	}
	return o
}

func (o *outbox) keep() {
	if raw, err := json.Marshal(o); err == nil {
		o.store.WriteState(outboxKey, raw) // a full disk loses the record of a transfer, never the transfer
	}
}

func (o *outbox) event(s workSession, kind string, at int64, reason string) {
	if kind == "beat" { // the newest is enough
		o.Events = slices.DeleteFunc(o.Events, func(e sessionEvent) bool { return e.Session == s.ID && e.Kind == "beat" })
	}
	o.Events = append(o.Events, sessionEvent{s.ID, s.Ticket, kind, at, reason})
	if extra := len(o.Events) - eventsMax; extra > 0 {
		o.Events = o.Events[extra:]
	}
}

func (o *outbox) status() map[string]any {
	o.mu.Lock()
	defer o.mu.Unlock()
	var current any
	if o.Open != nil {
		current = map[string]any{"session_id": o.Open.ID, "profile": "work", "user": o.Open.User}
	}
	return map[string]any{"available": true, "device": o.device, "tz": "", "chosen": "work", "offered": false, "current": current, "next_id": o.nextID}
}

// begin opens a Work session with the ERP's ticket. Another one still open is closed first.
func (o *outbox) begin(id, ticket, profile, user string) (map[string]any, error) {
	switch {
	case !sessionID.MatchString(id):
		return nil, refuse(400, "bad-request", "session_id: 32 lower-case hex digits")
	case len(ticket) > 4096 || !ticketForm.MatchString(ticket):
		return nil, refuse(400, "bad-request", "not a ticket")
	case profile != "work":
		return nil, refuse(400, "bad-request", "profile must be work")
	case aliasFor(user) == "" || len(user) > 140:
		return nil, refuse(400, "bad-request", "user: the person signed in")
	}
	o.mu.Lock()
	defer o.mu.Unlock()
	answer := map[string]any{"session_id": id, "profile": "work"}
	if o.Open != nil && o.Open.ID == id {
		return answer, nil
	}
	if id != o.nextID { // only the id this node gave out, so an old ticket opens nothing
		return nil, refuse(409, "old-session", "ask for the status again")
	}
	now := o.now().Unix()
	if o.Open != nil {
		o.event(*o.Open, "end", now, "unknown")
	}
	o.Open = &workSession{id, ticket, user, now, now}
	o.event(*o.Open, "start", now, "")
	o.nextID, o.nextTry = randomHex(16), time.Time{}
	o.keep()
	return answer, nil
}

func (o *outbox) end(reason string) (bool, error) {
	if !slices.Contains(endReasons, reason) {
		return false, refuse(400, "bad-request", "reason: "+strings.Join(endReasons, ", "))
	}
	o.mu.Lock()
	defer o.mu.Unlock()
	if o.Open == nil {
		return false, nil
	}
	o.event(*o.Open, "end", o.now().Unix(), reason)
	o.Open, o.nextTry = nil, time.Time{}
	o.keep()
	return true, nil
}

// add takes a finished transfer for the open session. Without one there is no ticket, so nobody could be named.
func (o *outbox) add(r report) {
	o.mu.Lock()
	defer o.mu.Unlock()
	if o.Open == nil {
		return
	}
	r.Ticket, r.User, r.Device = o.Open.Ticket, o.Open.User, o.device
	o.Reports = append(o.Reports, r)
	if extra := len(o.Reports) - reportsMax; extra > 0 {
		o.Reports = o.Reports[extra:]
	}
	o.keep()
}

// tick beats, and sends what waits, in order, until one is not taken. Called by one goroutine.
func (o *outbox) tick() {
	o.mu.Lock()
	now := o.now()
	if s := o.Open; s != nil && now.Unix()-s.Beat >= int64(beatEvery/time.Second) {
		s.Beat = now.Unix()
		o.event(*s, "beat", s.Beat, "")
		o.keep()
	}
	due := !now.Before(o.nextTry)
	o.mu.Unlock()
	for due {
		o.mu.Lock()
		cutoff := o.now().AddDate(0, 0, -reportDays).Unix()
		o.Reports = slices.DeleteFunc(o.Reports, func(r report) bool { return r.At < cutoff })
		var method, id string
		var body any
		var first sessionEvent
		switch {
		case len(o.Events) > 0:
			first = o.Events[0]
			method = eventMethod
			body = map[string]any{"ticket": first.Ticket, "kind": first.Kind, "at": first.At, "reason": first.Reason}
		case len(o.Reports) > 0:
			method, id, body = reportMethod, o.Reports[0].ID, o.Reports[0]
		default:
			o.mu.Unlock()
			return
		}
		o.mu.Unlock()
		taken := o.deliver(method, body)
		o.mu.Lock()
		if !taken {
			o.nextTry = o.now().Add(retryWaits[min(o.failures, len(retryWaits)-1)])
			o.failures++
			o.mu.Unlock()
			return
		}
		o.failures = 0
		if id == "" {
			o.Events = slices.DeleteFunc(o.Events, func(e sessionEvent) bool { return e == first })
		} else {
			o.Reports = slices.DeleteFunc(o.Reports, func(r report) bool { return r.ID == id })
		}
		o.keep()
		o.mu.Unlock()
	}
}

// deliver: true when the ERP took it, or refused it for good (sending it again would be refused again).
func (o *outbox) deliver(method string, body any) bool {
	raw, err := json.Marshal(body)
	if err != nil {
		return true
	}
	status, _, err := o.post(o.origin+method, raw)
	if err != nil {
		return false
	}
	return status >= 200 && status < 300 || slices.Contains([]int{400, 403, 404, 409, 410, 417}, status)
}

// erpPoster sends to the ERP over the private network only: a name goes to the address the app gave with it.
func erpPoster(hosts map[string]string, dial dialFunc) func(string, []byte) (int, []byte, error) {
	client := &http.Client{Timeout: erpWait, CheckRedirect: noRedirect, Transport: &http.Transport{IdleConnTimeout: idleWait,
		DialContext: func(ctx context.Context, _, address string) (net.Conn, error) {
			to, ok := hosts[strings.ToLower(address)]
			if !ok {
				return nil, errors.New("not allowed")
			}
			return dial(ctx, to)
		}}}
	return func(url string, body []byte) (int, []byte, error) {
		return postOnce(client, url, "application/json", body)
	}
}

func postOnce(client *http.Client, url, ctype string, body []byte) (int, []byte, error) {
	r, err := http.NewRequest("POST", url, bytes.NewReader(body))
	if err != nil {
		return 0, nil, err
	}
	r.Header.Set("Content-Type", ctype)
	r.Header.Set("Accept", "application/json")
	r.Header.Set("User-Agent", "desktop-client/1")
	resp, err := client.Do(r)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 64<<10))
	return resp.StatusCode, raw, err
}

// openLocalSendStore opens LocalSend's sealed file; a damaged one is started anew: it holds no identity of the node.
func openLocalSendStore(dir string) *sealed {
	s, err := openSealed(dir, localSendFile)
	if err != nil {
		s = &sealed{path: filepath.Join(dir, localSendFile), m: map[ipn.StateKey][]byte{}}
	}
	return s
}

// ownCertificate: this Windows user's LocalSend certificate, made once; its fingerprint is how the others know it.
func ownCertificate(store *sealed) (tls.Certificate, error) {
	der, err1 := store.ReadState(certKey)
	k, err2 := store.ReadState(keyKey)
	if err1 == nil && err2 == nil {
		if c, err := parseCert(der, k); err == nil {
			return c, nil
		}
	}
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return tls.Certificate{}, err
	}
	now := time.Now()
	t := &x509.Certificate{SerialNumber: new(big.Int).SetBytes([]byte(randomHex(8))), Subject: pkix.Name{CommonName: "LocalSend User"},
		NotBefore: now.Add(-24 * time.Hour), NotAfter: now.AddDate(10, 0, 0), KeyUsage: x509.KeyUsageDigitalSignature}
	if der, err = x509.CreateCertificate(rand.Reader, t, t, key.Public(), key); err != nil {
		return tls.Certificate{}, err
	}
	if k, err = x509.MarshalPKCS8PrivateKey(key); err != nil {
		return tls.Certificate{}, err
	}
	if err := errors.Join(store.WriteState(certKey, der), store.WriteState(keyKey, k)); err != nil {
		return tls.Certificate{}, err
	}
	return parseCert(der, k)
}

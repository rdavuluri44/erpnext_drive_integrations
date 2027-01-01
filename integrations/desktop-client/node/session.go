package main

// Who is signed in, and what the ERP is told: a record of each LocalSend transfer (tclocalsend.py's Journal). The Desk
// hands over a ticket the ERP signed for the signed-in person (localsend_api.windows_ticket: for these records only, one
// hour, renewed every 30 minutes). What the ERP has not taken yet waits in a file sealed for this Windows user (a ticket
// is a secret), and goes again later. No Work session events: this ticket is not for them.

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
	reportMethod = "/api/method/erpnext_drive_integrations.thinclient_sessions.localsend_api.report"

	reportsMax = 2000 // the oldest go first, others' failed offers before anything else
	attemptMax = 200  // others' failed offers that wait, in all
	attemptOne = 40   // and from one address
	reportDays = 30
	erpWait    = 10 * time.Second
)

var retryWaits = []time.Duration{15 * time.Second, 30 * time.Second, time.Minute, 2 * time.Minute, 5 * time.Minute}

var (
	sessionID  = regexp.MustCompile(`^[0-9a-f]{32}$`)
	ticketForm = regexp.MustCompile(`^v1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{20,100}$`)
	endReasons = []string{"sign-out", "idle", "restart", "short-session", "restricted-hours", "unknown"}
)

type workSession struct{ id, ticket, user string }

// outbox holds the person signed in and every record the ERP has not taken yet.
type outbox struct {
	store  *sealed
	device string
	origin string // the Desk's address, https://name
	post   poster
	now    func() time.Time

	mu       sync.Mutex
	nextID   string
	open     *workSession // never kept: after a start the Desk hands over a ticket again
	Reports  []report     `json:"reports"` // one without a ticket waits for its person's next
	failures int
	nextTry  time.Time
	changed  bool

	saving sync.Mutex    // one save at a time; never waited for with mu held
	soon   chan struct{} // there is something to save and send
}

const outboxKey, certKey, keyKey = "outbox", "certificate", "key"

func openOutbox(store *sealed, device, origin string, post poster) *outbox {
	o := &outbox{store: store, device: device, origin: origin, post: post, now: time.Now, nextID: randomHex(16), soon: make(chan struct{}, 1)}
	if raw, err := store.ReadState(outboxKey); err == nil {
		json.Unmarshal(raw, o)
	}
	return o
}

// touch: there is something new. With mu held.
func (o *outbox) touch() { o.changed = true; poke(o.soon) }

// save writes what changed since the last time, once, however much it was. Sealing and writing the file hold up nobody:
// mu is held only while the records are copied.
func (o *outbox) save() {
	o.saving.Lock()
	defer o.saving.Unlock()
	o.mu.Lock()
	changed, copied := o.changed, outbox{}
	if changed {
		copied.Reports = slices.Clone(o.Reports)
	}
	o.changed = false
	o.mu.Unlock()
	if !changed {
		return
	}
	if raw, err := json.Marshal(&copied); err == nil {
		o.store.WriteState(outboxKey, raw) // a full disk loses the record of a transfer, never the transfer
	}
}

func (o *outbox) status() map[string]any {
	o.mu.Lock()
	defer o.mu.Unlock()
	var current any
	if o.open != nil {
		current = map[string]any{"session_id": o.open.id, "profile": "work", "user": o.open.user}
	}
	return map[string]any{"available": true, "device": o.device, "tz": "", "chosen": "work", "offered": false, "current": current, "next_id": o.nextID}
}

// begin takes the ERP's ticket for a person: at the sign-in, and again each time it is renewed. Records of the same
// person that still wait go with the new ticket; another person's never do.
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
	if o.open != nil && o.open.id == id && o.open.user == user {
		return answer, nil
	}
	if id != o.nextID { // only the id this node gave out, so an old ticket opens nothing
		return nil, refuse(409, "old-session", "ask for the status again")
	}
	o.open = &workSession{id, ticket, user}
	for i := range o.Reports {
		if o.Reports[i].User == user {
			o.Reports[i].Ticket = ticket
		}
	}
	o.nextID, o.nextTry, o.failures = randomHex(16), time.Time{}, 0
	o.touch()
	return answer, nil
}

func (o *outbox) end(reason string) (bool, error) {
	if !slices.Contains(endReasons, reason) {
		return false, refuse(400, "bad-request", "reason: "+strings.Join(endReasons, ", "))
	}
	o.mu.Lock()
	defer o.mu.Unlock()
	ended := o.open != nil
	o.open, o.nextTry = nil, time.Time{}
	return ended, nil
}

// add takes note of a finished transfer of the person signed in; save writes it. Without one there is nobody to name.
func (o *outbox) add(r report) {
	o.mu.Lock()
	defer o.mu.Unlock()
	if o.open == nil {
		return
	}
	r.Ticket, r.User, r.Device = o.open.ticket, o.open.user, o.device
	o.Reports = append(o.Reports, r)
	attempt := func(x report) bool { return x.Attempt }
	if r.Attempt {
		o.keepNewest(attemptOne, func(x report) bool { return x.Attempt && x.PeerAddress == r.PeerAddress })
		o.keepNewest(attemptMax, attempt)
	}
	o.dropOldest(len(o.Reports)-reportsMax, attempt)
	o.dropOldest(len(o.Reports)-reportsMax, func(report) bool { return true })
	o.touch()
}

func (o *outbox) keepNewest(n int, which func(report) bool) {
	for _, r := range o.Reports {
		if which(r) {
			n--
		}
	}
	o.dropOldest(-n, which)
}

func (o *outbox) dropOldest(n int, which func(report) bool) {
	o.Reports = slices.DeleteFunc(o.Reports, func(r report) bool {
		if n <= 0 || !which(r) {
			return false
		}
		n--
		return true
	})
}

// What becomes of a record that was sent.
type outcome int

const (
	taken outcome = iota // or refused for good: sending it again would be refused again
	later                // no answer, a server error, too many requests
	stale                // its ticket is too old, or that sign-in has ended: the same person's next ticket
)

// tick sends what waits, in order, until the ERP does not answer. Called by one goroutine.
func (o *outbox) tick() {
	defer o.save()
	o.mu.Lock()
	defer o.mu.Unlock()
	cutoff, before := o.now().AddDate(0, 0, -reportDays).Unix(), len(o.Reports)
	o.Reports = slices.DeleteFunc(o.Reports, func(r report) bool { return r.At < cutoff })
	if len(o.Reports) != before {
		o.changed = true
	}
	for !o.now().Before(o.nextTry) {
		i := slices.IndexFunc(o.Reports, func(r report) bool { return r.Ticket != "" })
		if i < 0 {
			return
		}
		r := o.Reports[i]
		o.mu.Unlock()
		what := o.deliver(r)
		o.mu.Lock()
		if what == later {
			o.nextTry = o.now().Add(retryWaits[min(o.failures, len(retryWaits)-1)])
			o.failures++
			return
		}
		o.failures = 0
		if i = slices.IndexFunc(o.Reports, func(x report) bool { return x.ID == r.ID }); i < 0 {
			continue
		}
		if what == taken {
			o.Reports = slices.Delete(o.Reports, i, i+1)
		} else if o.Reports[i].Ticket == r.Ticket { // else a new one came while this was on its way
			o.Reports[i].Ticket = ""
		}
		o.changed = true
	}
}

func (o *outbox) deliver(r report) outcome {
	r.Attempt = false // ours only
	raw, err := json.Marshal(r)
	if err != nil {
		return taken
	}
	status, answer, err := o.post(o.origin+reportMethod, raw)
	if err != nil {
		return later
	}
	if status == 403 {
		var said struct {
			Error   string
			Message json.RawMessage
		}
		json.Unmarshal(answer, &said)
		if said.Error == "" { // Frappe puts the answer of a call under "message"
			json.Unmarshal(said.Message, &said)
		}
		if said.Error == "tc_old_ticket" || said.Error == "ls_signed_out" {
			return stale
		}
	}
	if status >= 200 && status < 300 || slices.Contains([]int{400, 403, 404, 409, 410, 417}, status) {
		return taken
	}
	return later
}

// poster sends a call's fields as JSON.
type poster func(url string, body []byte) (status int, answer []byte, err error)

// erpPoster sends to the ERP over the private network only: a name goes to the address the app gave with it.
func erpPoster(hosts map[string]string, dial dialFunc) poster {
	client := erpClient(hosts, dial)
	return func(url string, body []byte) (int, []byte, error) {
		return postOnce(client, url, "application/json", body)
	}
}

// erpClient has no cookies and follows no redirect.
func erpClient(hosts map[string]string, dial dialFunc) *http.Client {
	return &http.Client{Timeout: erpWait, CheckRedirect: noRedirect, Transport: &http.Transport{IdleConnTimeout: idleWait,
		DialContext: func(ctx context.Context, _, address string) (net.Conn, error) {
			to, ok := hosts[strings.ToLower(address)]
			if !ok {
				return nil, errors.New("not allowed")
			}
			return dial(ctx, to)
		}}}
}

func postOnce(client *http.Client, url, ctype string, body []byte) (int, []byte, error) {
	return sendOnce(client, "POST", url, ctype, body)
}

func sendOnce(client *http.Client, method, url, ctype string, body []byte) (int, []byte, error) {
	r, err := http.NewRequest(method, url, bytes.NewReader(body))
	if err != nil {
		return 0, nil, err
	}
	if ctype != "" {
		r.Header.Set("Content-Type", ctype)
	}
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

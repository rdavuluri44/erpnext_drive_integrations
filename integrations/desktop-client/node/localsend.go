package main

// LocalSend for the person signed in to the Desk, by the thin client's rules (tclocalsend.py, Core): offers and
// transfers in and out, the list of devices, and one record of each finished transfer. Different here:
//   - only our own devices are taken or listed: approved Windows clients and thin clients, by the tag the private
//     network's server gives them, never by what a device says of itself;
//   - only the Desk's page takes a received file, as on the thin client, and stores it in Drive. It waits in this program's
//     memory: no byte of it is ever written to the PC.

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/subtle"
	"crypto/tls"
	"crypto/x509"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"maps"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"

	"tailscale.com/ipn/ipnstate"
)

const (
	offerWait       = 60 * time.Second  // the person's Accept or Decline
	sessionIdle     = 120 * time.Second // an accepted transfer whose bytes stop coming is dropped
	keptFor         = 10 * time.Minute  // finished transfers stay in the status this long, and a received file waits this long for the Desk
	peerFor         = 15 * time.Minute  // a device not heard of for this long leaves the list
	probeEvery      = 2 * time.Minute
	answerWait      = 120 * time.Second // how long the other device's person may take
	uploadWait      = 60 * time.Second
	ratePerMinute   = 20
	refusedPerMin   = 20 // refused offers recorded per sender address a minute; more are only counted
	sendsMax        = 3
	memoryBudget    = 160 << 20 // file bytes in memory at once, coming in and going out
	peerConnections = 24
	peerRequests    = 16
	connectionIdle  = 30 * time.Second
	statementFor    = 10 * time.Minute // the ERP takes none older; the Desk hands over a new one every 5
)

// The tags an administrator's approval gives (integrations/headscale); a device cannot give itself one. A Windows client
// is one of our devices, but the PC is in its user's hands: what it says of itself is never shown as checked. A thin
// client runs our own system from our own image, so the name it gives is.
const tagWindows, tagThin = "tag:desktopclient", "tag:thinclient"

type lsPeer struct {
	peerInfo
	address string
	seen    time.Time
}

// partner is the other device as the record shows it.
type partner struct {
	alias, address, fingerprint, fullName, statement string
	verified                                         bool
}

// report is one finished send or receive, in the ERP's fields (thinclient_sessions.localsend_api.report).
type report struct {
	ID          string `json:"id"`
	At          int64  `json:"at"`
	Direction   string `json:"direction"`
	Result      string `json:"result"`
	FileName    string `json:"file_name"`
	FileSize    int64  `json:"file_size"`
	SHA256      string `json:"sha256"`
	Detail      string `json:"detail"`
	PeerAlias   string `json:"peer_alias"`
	PeerAddress string `json:"peer_address"`
	PeerPrint   string `json:"peer_fingerprint"`
	PeerOurs    bool   `json:"peer_verified"`
	PeerName    string `json:"peer_full_name"`
	PeerStated  string `json:"peer_statement"` // the ERP checks it itself, against the time of the transfer
	DrivePath   string `json:"drive_path"`
	DriveLink   string `json:"drive_link"`
	// Attempt: another device's offer that came to nothing. For the outbox only, never sent: these never push out the rest.
	Attempt bool `json:"attempt,omitempty"`
	// Whose it is: filled in by the outbox.
	Ticket string `json:"ticket"`
	User   string `json:"user"`
	Device string `json:"device"`
}

type lsOffer struct {
	id      string
	info    peerInfo
	address string
	files   []lsFile
	total   int64
	created time.Time
	answer  chan string // accept, decline, cancel, signout; one only
	alias   string
}

type lsSession struct {
	id, address string
	from        partner
	files       map[string]lsFile
	tokens      map[string]string
	done, busy  map[string]bool
	last        time.Time
}

// lsReceived is a file that waits for the Desk to store it in Drive.
type lsReceived struct {
	id, name, mime, sha256 string
	from                   partner
	data                   []byte
	at                     time.Time
}

// lsNotSaved is a received file that the Desk could not store: its bytes are gone, the Desk can say so.
type lsNotSaved struct {
	id, name, reason string
	at               time.Time
}

type lsSend struct {
	id, name, sha256, state, message string
	size, sent                       int64
	to                               lsPeer
	changed                          time.Time
	stop                             context.CancelFunc
	reported                         bool
}

type localSend struct {
	set    lsSettings
	cert   tls.Certificate
	print  string // our certificate's fingerprint
	port   int    // where the other devices reach us
	dial   dialFunc
	record func(report) // called with mu held, so it only takes note, in memory: it never waits for a disk
	now    func() time.Time

	mu       sync.Mutex
	user     string // the signed-in person's sign-in name; never sent to another device
	alias    string // LS_ and its first part; "" for nobody: everything is refused
	fullName string
	stated   string            // the ERP's statement for the person here; in memory only
	statedAt time.Time         // when the Desk handed it over
	own      func() string     // our address on the private network, "" until connected
	ours     map[string]string // the addresses of our own devices on the private network, and each one's tag
	peers    map[string]*lsPeer
	offer    *lsOffer
	session  *lsSession
	received map[string]*lsReceived
	notSaved map[string]*lsNotSaved
	sends    map[string]*lsSend
	rate     map[string][]time.Time
	refused  map[string][]time.Time
	skipped  map[string]int
	unheard  int           // refused offers not recorded, in all
	refresh  chan struct{} // the Desk asks for the list now
}

func newLocalSend(cert tls.Certificate, dial dialFunc, record func(report)) *localSend {
	l := &localSend{set: lsDefaults, cert: cert, port: lsPort, print: sha256Hex(cert.Certificate[0]), dial: dial, record: record, now: time.Now,
		own: func() string { return "" }, ours: map[string]string{}, rate: map[string][]time.Time{}, refused: map[string][]time.Time{}, skipped: map[string]int{}, refresh: make(chan struct{}, 1)}
	l.forget()
	return l
}

func (l *localSend) forget() {
	l.user, l.alias, l.fullName, l.stated = "", "", "", ""
	l.peers, l.received, l.notSaved, l.sends = map[string]*lsPeer{}, map[string]*lsReceived{}, map[string]*lsNotSaved{}, map[string]*lsSend{}
}

func randomHex(n int) string { b := make([]byte, n); rand.Read(b); return hex.EncodeToString(b) }

func same(a, b string) bool { return subtle.ConstantTimeCompare([]byte(a), []byte(b)) == 1 }

// ourDevices: from the node's status, the addresses of our own devices, and those online now (one address each).
func ourDevices(st *ipnstate.Status) (ours map[string]string, online []string) {
	ours = map[string]string{}
	for _, p := range st.Peer {
		if p.Tags == nil {
			continue
		}
		kind := ""
		for _, t := range []string{tagThin, tagWindows} { // with both tags it counts as a Windows client
			if slices.Contains(p.Tags.AsSlice(), t) {
				kind = t
			}
		}
		if kind == "" {
			continue
		}
		for i, ip := range p.TailscaleIPs {
			ours[ip.String()] = kind
			if i == 0 && p.Online {
				online = append(online, ip.String())
			}
		}
	}
	return ours, online
}

func (l *localSend) setOurs(ours map[string]string) {
	l.mu.Lock()
	l.ours = ours
	l.mu.Unlock()
}

// vouched: what this device says of its person may be shown as checked.
func (l *localSend) vouched(address string) bool { return l.ours[address] == tagThin }

// known is a device's description of itself, less what it is not believed: a Windows client keeps its LocalSend name, but no
// full name, and what kind of device it is comes from its tag.
func (l *localSend) known(p peerInfo, address string) peerInfo {
	if !l.vouched(address) {
		p.fullName, p.deviceType, p.deviceModel = "", "desktop", lsDeviceModel
	}
	return p
}

// begin: a person is signed in. Whoever was there before is forgotten first.
func (l *localSend) begin(user string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if user != l.user {
		l.endLocked()
		l.user, l.alias = user, aliasFor(user)
	}
}

// end: signed out. The offer and the transfers stop, each is recorded, and the person's list and name go.
func (l *localSend) end() {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.endLocked()
}

func (l *localSend) endLocked() {
	if o := l.offer; o != nil && o.decide("signout") {
		l.reportOffer(o, "cancelled", "signed out before answering") // now, while it is still this person's
	}
	l.offer = nil
	l.dropSession("cancelled", "signed out")
	for id := range l.received {
		l.lost(id, "signed out before it was saved in Drive")
	}
	for _, t := range l.sends {
		l.finish(t, "cancelled", "signed out")
	}
	l.forget()
}

func (o *lsOffer) decide(answer string) bool {
	select {
	case o.answer <- answer:
		return true
	default:
		return false // answered already
	}
}

func (l *localSend) isFor(user string) bool { l.mu.Lock(); defer l.mu.Unlock(); return l.user == user }

func (l *localSend) active() bool { l.mu.Lock(); defer l.mu.Unlock(); return l.alias != "" }

// ---------- the record ----------

func (l *localSend) partner(info peerInfo, address string) partner {
	p := partner{alias: cleanText(info.alias, 80), address: address, fingerprint: info.fingerprint, statement: info.statement, verified: l.vouched(address)}
	if row := l.peers[info.fingerprint+"@"+address]; row != nil && p.verified {
		p.fullName = row.fullName
	}
	return p
}

// attempt records an offer that came to nothing without the person here: one record, however many files it names.
func (l *localSend) attempt(o *lsOffer, result, detail string) {
	if n := len(o.files); n > 1 {
		detail += fmt.Sprintf("; %d files offered, the first is named", n)
	}
	from := l.partner(o.info, o.address)
	l.record(report{ID: randomHex(16), At: l.now().Unix(), Direction: "received", Result: result, FileName: o.files[0].name, FileSize: o.total,
		Detail: cleanText(detail, 200), PeerAlias: from.alias, PeerAddress: from.address, PeerPrint: from.fingerprint, PeerOurs: from.verified,
		PeerName: from.fullName, PeerStated: from.statement, Attempt: true})
}

func (l *localSend) report(direction, result, name string, size int64, sum string, p partner, detail string) {
	l.reportIn(direction, result, name, size, sum, p, detail, "", "")
}

func (l *localSend) reportIn(direction, result, name string, size int64, sum string, p partner, detail, path, link string) {
	l.record(report{ID: randomHex(16), At: l.now().Unix(), Direction: direction, Result: result, FileName: name, FileSize: size, SHA256: sum,
		Detail: cleanText(detail, 200), DrivePath: path, DriveLink: link, PeerAlias: p.alias, PeerAddress: p.address, PeerPrint: p.fingerprint, PeerOurs: p.verified, PeerName: p.fullName, PeerStated: p.statement})
}

func (l *localSend) reportOffer(o *lsOffer, result, detail string) {
	from := l.partner(o.info, o.address)
	for _, f := range o.files {
		l.report("received", result, f.name, f.size, f.sha256, from, detail)
	}
}

// dropSession: the accepted transfer ends before every file arrived; the missing ones are recorded.
func (l *localSend) dropSession(result, detail string) {
	s := l.session
	l.session = nil
	if s == nil {
		return
	}
	for id, f := range s.files {
		if !s.done[id] {
			l.report("received", result, f.name, f.size, f.sha256, s.from, detail)
		}
	}
}

func recent(times []time.Time, now time.Time) []time.Time {
	return slices.DeleteFunc(times, func(t time.Time) bool { return now.Sub(t) >= time.Minute })
}

// reportRefused: an offer refused before the person was asked is recorded too: one record, however many files it names, at
// most refusedPerMin a minute from one address; the rest are counted, and the count goes into that address's next
// record. What the sender wrote is read outside the lock, and over the limit not at all.
func (l *localSend) reportRefused(why *refusal, raw []byte, address string) {
	l.mu.Lock()
	var result, detail string
	switch {
	case why.code == "off" && l.alias == "":
		result, detail = "refused-signed-out", "nobody signed in"
	case why.code == "off" && !l.set.Receive:
		result, detail = "refused-off", "receiving is switched off"
	case why.code == "off":
		result, detail = "refused-outside", "not a device of the organization"
	case why.code == "type-not-allowed":
		result, detail = "refused-type", "file type not allowed"
	case why.code == "too-large":
		result, detail = "refused-size", "over the size limit"
	case why.code == "busy":
		result, detail = "refused-busy", "another transfer under way"
	default:
		l.mu.Unlock()
		return
	}
	now := l.now()
	times := recent(l.refused[address], now)
	over := len(times) >= refusedPerMin
	if over {
		l.skipped[address]++
		l.unheard++
	} else {
		times = append(times, now)
	}
	l.refused[address] = times
	l.mu.Unlock()
	if over {
		return
	}

	var body struct {
		Info  json.RawMessage `json:"info"`
		Files map[string]struct {
			FileName any `json:"fileName"`
			Size     any `json:"size"`
		} `json:"files"`
	}
	if json.Unmarshal(raw, &body) != nil || len(body.Files) == 0 {
		return
	}
	info, _ := cleanInfo(body.Info)
	o := &lsOffer{address: address}
	for _, key := range slices.Sorted(maps.Keys(body.Files)) {
		name, _ := body.Files[key].FileName.(string)
		size, _ := body.Files[key].Size.(float64)
		o.files = append(o.files, lsFile{name: safeFileName(name)})
		o.total = min(o.total+int64(min(max(0, size), 100<<30)), 100<<30) // the sender's word; the ERP takes no larger number
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if n := l.skipped[address]; n > 0 {
		detail += fmt.Sprintf("; %d more refused from this address were not recorded", n)
		delete(l.skipped, address)
	}
	o.info = l.known(info, address)
	l.attempt(o, result, detail)
}

// counted: false when this address asked too often in the last minute.
func (l *localSend) counted(address string) bool {
	now := l.now()
	times := recent(l.rate[address], now)
	ok := len(times) < ratePerMinute
	if ok {
		times = append(times, now)
	}
	l.rate[address] = times
	return ok
}

// ---------- the other devices' side: LocalSend's protocol ----------

func (l *localSend) info() map[string]any {
	return map[string]any{"alias": l.alias, "version": lsVersion, "deviceModel": lsDeviceModel, "deviceType": "desktop",
		"fingerprint": l.print, "port": l.port, "protocol": "https", "download": false}
}

// stating is info with the ERP's statement, which only our own devices get. It holds for our address alone, so a device
// that hands it on gains nothing.
func (l *localSend) stating(address string) map[string]any {
	info := l.info()
	if l.stated != "" && l.ours[address] != "" && l.now().Sub(l.statedAt) < statementFor {
		info["statement"] = l.stated
	}
	return info
}

// infoFor: a thin client also gets the signed-in person's full name. A Windows client does not: it would not show it.
func (l *localSend) infoFor(address string) map[string]any {
	info := l.stating(address)
	if l.fullName != "" && l.vouched(address) {
		info["fullName"] = l.fullName
	}
	return info
}

func (l *localSend) notePeer(p peerInfo, address string) {
	if p.fingerprint == l.print || l.ours[address] == "" {
		return
	}
	for key, old := range l.peers { // one device, one address: a new certificate replaces the old row
		if old.address == address && old.fingerprint != p.fingerprint {
			delete(l.peers, key)
		}
	}
	l.peers[p.fingerprint+"@"+address] = &lsPeer{l.known(p, address), address, l.now()}
}

func (l *localSend) register(raw []byte, address string) (map[string]any, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.alias == "" || l.ours[address] == "" {
		return nil, refuse(403, "off", "")
	}
	if !l.counted(address) {
		return nil, refuse(429, "too-many", "")
	}
	p, ok := cleanInfo(raw)
	if !ok {
		return nil, refuse(400, "bad-request", "")
	}
	l.notePeer(p, address)
	info := l.infoFor(address)
	delete(info, "port") // as the protocol says
	delete(info, "protocol")
	return info, nil
}

// prepareUpload checks an offer and holds the call open until the person's answer, 60 seconds, or the sender leaving.
func (l *localSend) prepareUpload(ctx context.Context, raw []byte, address string) (map[string]any, error) {
	o, err := l.newOffer(raw, address)
	if err != nil {
		var why *refusal
		if errors.As(err, &why) {
			l.reportRefused(why, raw, address)
		}
		return nil, err
	}
	timer := time.NewTimer(offerWait)
	defer timer.Stop()
	answer := ""
	select {
	case answer = <-o.answer:
	case <-timer.C:
	case <-ctx.Done():
		answer = "cancel"
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.offer == o {
		l.offer = nil
	}
	if answer != "accept" || l.alias != o.alias {
		switch answer {
		case "decline":
			l.reportOffer(o, "declined", "declined by the person")
		case "cancel":
			l.attempt(o, "cancelled", "the sender cancelled")
		case "":
			l.attempt(o, "declined", "no answer in 60 seconds")
		}
		return nil, refuse(403, "declined", "the person did not accept")
	}
	l.notePeer(o.info, address)
	s := &lsSession{id: randomHex(12), address: address, from: l.partner(o.info, address), files: map[string]lsFile{},
		tokens: map[string]string{}, done: map[string]bool{}, busy: map[string]bool{}, last: l.now()}
	for _, f := range o.files {
		s.files[f.id], s.tokens[f.id] = f, randomHex(16)
	}
	l.session = s
	return map[string]any{"sessionId": s.id, "files": s.tokens}, nil
}

func (l *localSend) newOffer(raw []byte, address string) (*lsOffer, error) {
	off := func() bool { return l.alias == "" || !l.set.Receive || l.ours[address] == "" }
	l.mu.Lock()
	closed, person, rules := off(), l.user, l.set
	often := !closed && !l.counted(address)
	l.mu.Unlock()
	if closed {
		return nil, refuse(403, "off", "not taking files")
	}
	if often {
		return nil, refuse(429, "too-many", "")
	}
	info, files, err := parsePrepare(raw, rules) // outside the lock: how long it takes is the sender's choice
	if err != nil {
		return nil, err
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if off() || l.user != person { // signed out meanwhile
		return nil, refuse(403, "off", "not taking files")
	}
	o := &lsOffer{id: randomHex(8), info: l.known(info, address), address: address, files: files, created: l.now(), answer: make(chan string, 1), alias: l.alias}
	for _, f := range files {
		o.total += f.size
	}
	if l.offer != nil || l.session != nil || l.inMemory()+o.total > memoryBudget {
		return nil, refuse(409, "busy", "another transfer is under way")
	}
	l.offer = o
	return o, nil
}

// inMemory: file bytes in memory now or promised.
func (l *localSend) inMemory() (n int64) {
	if l.offer != nil {
		n += l.offer.total
	}
	if l.session != nil {
		for id, f := range l.session.files {
			if !l.session.done[id] {
				n += f.size
			}
		}
	}
	for _, r := range l.received {
		n += int64(len(r.data))
	}
	for _, t := range l.sends {
		if t.open() {
			n += t.size
		}
	}
	return n
}

// upload takes the bytes of one accepted file, checks them and keeps them for the Desk. length is -1 when not given.
func (l *localSend) upload(q url.Values, address string, body io.Reader, length int64) error {
	sid, fid, token := q.Get("sessionId"), q.Get("fileId"), q.Get("token")
	if sid == "" || fid == "" || token == "" {
		return refuse(400, "bad-request", "missing parameters")
	}
	l.mu.Lock()
	s := l.session
	if s == nil || !same(s.id, sid) {
		status := 409
		if s == nil {
			status = 403
		}
		l.mu.Unlock()
		return refuse(status, "wrong-session", "")
	}
	f, ok := s.files[fid]
	if !ok || s.address != address || !same(s.tokens[fid], token) || s.done[fid] || s.busy[fid] {
		l.mu.Unlock()
		return refuse(403, "wrong-token", "")
	}
	s.busy[fid] = true
	l.mu.Unlock()
	defer func() { l.mu.Lock(); delete(s.busy, fid); l.mu.Unlock() }()

	if length >= 0 && length != f.size {
		if length < f.size {
			return refuse(400, "wrong-size", "")
		}
		return refuse(413, "wrong-size", "")
	}
	var data bytes.Buffer // grows with what arrives, never by what was only promised
	for int64(data.Len()) < f.size {
		if _, err := io.CopyN(&data, body, min(256<<10, f.size-int64(data.Len()))); err != nil {
			return refuse(400, "short", "")
		}
		l.mu.Lock()
		gone := l.session != s
		s.last = l.now()
		l.mu.Unlock()
		if gone {
			return refuse(403, "cancelled", "")
		}
	}
	sum := sha256Hex(data.Bytes())
	if f.sha256 != "" && f.sha256 != sum {
		return refuse(422, "checksum", "")
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.session != s {
		return refuse(403, "cancelled", "")
	}
	got := &lsReceived{id: randomHex(8), name: f.name, mime: f.mime, sha256: sum, from: s.from, data: data.Bytes(), at: l.now()}
	l.received[got.id] = got
	s.done[fid] = true
	if len(s.done) == len(s.files) {
		l.session = nil
	}
	return nil
}

func (l *localSend) cancelled(sid, address string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.session != nil && l.session.address == address && same(l.session.id, sid) {
		l.dropSession("cancelled", "the sender cancelled")
	}
	if l.offer != nil && l.offer.address == address {
		l.offer.decide("cancel")
	}
}

// peerHandler is LocalSend's protocol for the other devices.
func (l *localSend) peerHandler() http.Handler {
	slots := make(chan struct{}, peerRequests)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		select {
		case slots <- struct{}{}:
			defer func() { <-slots }()
		default:
			w.Header().Set("Connection", "close")
			w.WriteHeader(http.StatusTooManyRequests)
			return
		}
		rc := http.NewResponseController(w)
		from, _ := netip.ParseAddrPort(r.RemoteAddr)
		address := from.Addr().Unmap().String()
		body := func() ([]byte, error) {
			rc.SetReadDeadline(time.Now().Add(connectionIdle))
			defer rc.SetReadDeadline(time.Time{}) // or the wait for the person's answer would end with it
			b, err := readBody(r.Body, lsBodyMax)
			if len(b) == 0 && err == nil {
				b = []byte("{}")
			}
			return b, err
		}
		var answer any
		var err error
		switch r.Method + " " + r.URL.Path {
		case "GET " + lsBase + "info":
			l.mu.Lock()
			if l.alias == "" || l.ours[address] == "" {
				err = refuse(403, "off", "")
			} else {
				info := l.infoFor(address)
				delete(info, "port")
				delete(info, "protocol")
				answer = info
			}
			l.mu.Unlock()
		case "POST " + lsBase + "register":
			var b []byte
			if b, err = body(); err == nil {
				answer, err = l.register(b, address)
			}
		case "POST " + lsBase + "prepare-upload":
			var b []byte
			if b, err = body(); err == nil {
				answer, err = l.prepareUpload(r.Context(), b, address)
			}
		case "POST " + lsBase + "upload":
			err = l.upload(r.URL.Query(), address, idleReader{r.Body, rc}, r.ContentLength)
		case "POST " + lsBase + "cancel":
			l.cancelled(r.URL.Query().Get("sessionId"), address)
		default:
			err = refuse(404, "unknown", "")
		}
		if err != nil {
			status := 400
			var why *refusal
			if errors.As(err, &why) {
				status = why.status
			}
			w.Header().Set("Connection", "close")
			w.WriteHeader(status)
			return
		}
		if answer != nil {
			writeJSON(w, 200, answer)
		}
	})
}

// idleReader ends a transfer whose bytes stop coming for connectionIdle.
type idleReader struct {
	r  io.Reader
	rc *http.ResponseController
}

func (i idleReader) Read(b []byte) (int, error) {
	i.rc.SetReadDeadline(time.Now().Add(connectionIdle))
	return i.r.Read(b)
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	b, err := json.Marshal(v)
	if err != nil {
		w.WriteHeader(http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Content-Length", strconv.Itoa(len(b)))
	w.WriteHeader(status)
	w.Write(b)
}

// servePeers answers the other devices on ln (the private network's) until ln closes.
func (l *localSend) servePeers(ln net.Listener) {
	s := quietServer(l.peerHandler())
	s.Serve(tls.NewListener(capped(ln, peerConnections), &tls.Config{Certificates: []tls.Certificate{l.cert}, MinVersion: tls.VersionTLS12}))
	s.Close()
}

// ---------- the Desk's side ----------

func rowsOf[T any](m map[string]*T, less func(a, b *T) int, row func(*T) map[string]any) []map[string]any {
	list := make([]*T, 0, len(m))
	for _, v := range m {
		list = append(list, v)
	}
	slices.SortFunc(list, less)
	out := make([]map[string]any, 0, len(list))
	for _, v := range list {
		out = append(out, row(v))
	}
	return out
}

func (l *localSend) status() map[string]any {
	l.mu.Lock()
	defer l.mu.Unlock()
	incoming := []map[string]any{}
	if o := l.offer; o != nil {
		files := []map[string]any{}
		for _, f := range o.files {
			files = append(files, map[string]any{"name": f.name, "size": f.size, "type": f.mime})
		}
		full := ""
		if l.vouched(o.address) {
			if full = o.info.fullName; full == "" {
				full = l.partner(o.info, o.address).fullName
			}
		}
		incoming = append(incoming, map[string]any{"id": o.id, "files": files, "total": o.total,
			"from":       map[string]any{"alias": o.info.alias, "fingerprint": o.info.fingerprint, "address": o.address, "device_type": o.info.deviceType},
			"expires_in": max(0, int(o.created.Add(offerWait).Sub(l.now()).Seconds())), "verified": l.vouched(o.address), "full_name": full,
			"statement": o.info.statement})
	}
	return map[string]any{"available": true, "signed_in": l.alias != "", "alias": l.alias, "fingerprint": l.print, "receive": l.set.Receive,
		"send": l.set.Send, "max_mb": l.set.MaxMB, "allowed_types": l.set.Types, "peers": "organization", "address": l.own(), "full_name": l.fullName, "incoming": incoming,
		"received": rowsOf(l.received, func(a, b *lsReceived) int { return a.at.Compare(b.at) }, func(r *lsReceived) map[string]any {
			return map[string]any{"id": r.id, "name": r.name, "size": len(r.data), "type": r.mime, "from_alias": r.from.alias, "time": r.at.Unix()}
		}),
		"sending": rowsOf(l.sends, func(a, b *lsSend) int { return strings.Compare(a.id, b.id) }, (*lsSend).row),
		"save_failed": rowsOf(l.notSaved, func(a, b *lsNotSaved) int { return a.at.Compare(b.at) }, func(f *lsNotSaved) map[string]any {
			return map[string]any{"id": f.id, "name": f.name, "reason": f.reason, "time": f.at.Unix()}
		}), "refused_not_recorded": l.unheard}
}

func (l *localSend) peerList() []map[string]any {
	l.mu.Lock()
	defer l.mu.Unlock()
	return rowsOf(l.peers, func(a, b *lsPeer) int { return b.seen.Compare(a.seen) }, func(p *lsPeer) map[string]any {
		shown := l.known(p.peerInfo, p.address) // by its tag now
		return map[string]any{"to": p.fingerprint + "@" + p.address, "alias": shown.alias, "fingerprint": p.fingerprint, "address": p.address, "port": p.port,
			"protocol": "https", "device_type": shown.deviceType, "device_model": shown.deviceModel, "source": "private-network", "verified": l.vouched(p.address),
			"full_name": shown.fullName, "statement": shown.statement, "seen": int(l.now().Sub(p.seen).Seconds())}
	})
}

func (l *localSend) answer(id string, accept bool) (map[string]any, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	word, state := "decline", "declined"
	if accept {
		word, state = "accept", "accepted"
	}
	if l.offer == nil || l.offer.id != id || !l.offer.decide(word) {
		return nil, refuse(404, "unknown", "this offer is no longer waiting")
	}
	return map[string]any{"id": id, "state": state}, nil
}

var errGone = refuse(404, "unknown", "this file is no longer here")

// file gives the Desk the bytes of a received file.
func (l *localSend) file(id string) ([]byte, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if r := l.received[id]; r != nil {
		return r.data, nil
	}
	return nil, errGone
}

// saved: Drive stored the file (path and link say where, for the record), or found a virus in it. It leaves the memory.
func (l *localSend) saved(id, result, path, link string) (map[string]any, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	r := l.received[id]
	if r == nil {
		return nil, errGone
	}
	delete(l.received, id)
	if result == "virus" {
		l.report("received", "virus", r.name, int64(len(r.data)), r.sha256, r.from, "Drive found a virus and deleted it")
	} else {
		if !strings.HasPrefix(link, "https://") {
			link = ""
		}
		l.reportIn("received", "accepted", r.name, int64(len(r.data)), r.sha256, r.from, "", cleanText(path, 500), cleanText(link, 500))
	}
	return map[string]any{"id": id, "saved": true}, nil
}

// failed: the Desk could not store the file. Its bytes are forgotten at once, and the status says so for a while.
func (l *localSend) failed(id, reason string) (map[string]any, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	r := l.received[id]
	if r == nil {
		return nil, errGone
	}
	l.notSaved[id] = &lsNotSaved{id: id, name: r.name, reason: cleanText(reason, 200), at: l.now()}
	l.lost(id, "not saved in Drive: "+cleanText(reason, 150))
	return map[string]any{"id": id, "failed": true}, nil
}

// lost forgets a received file that Drive never got. Called with mu held.
func (l *localSend) lost(id, detail string) {
	r := l.received[id]
	delete(l.received, id)
	l.report("received", "failed", r.name, int64(len(r.data)), r.sha256, r.from, detail)
}

func (l *localSend) setFullName(name string) (map[string]any, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.alias == "" {
		return nil, refuse(409, "not-signed-in", "nobody is signed in")
	}
	if name = cleanFullName(name); name == "" {
		return nil, refuse(400, "bad-request", "a full name, not a mail address")
	}
	l.fullName = name
	return map[string]any{"full_name": name}, nil
}

// setStatement takes the ERP's statement for the person here (CONTRACT.md, section 2): never written to a disk, forgotten
// at the sign-out. The first one goes to the other devices at once, the next ones with the regular round.
func (l *localSend) setStatement(s string) (map[string]any, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.alias == "" {
		return nil, refuse(409, "not-signed-in", "nobody is signed in")
	}
	if !statementForm.MatchString(s) {
		return nil, refuse(400, "bad-request", "not a statement")
	}
	if l.stated == "" {
		poke(l.refresh)
	}
	l.stated, l.statedAt = s, l.now()
	return map[string]any{"stored": true}, nil
}

// ---------- sending ----------

func (t *lsSend) open() bool { return t.state == "waiting" || t.state == "accepted" }

func (t *lsSend) row() map[string]any {
	return map[string]any{"id": t.id, "to": map[string]any{"alias": t.to.alias, "address": t.to.address}, "name": t.name, "size": t.size,
		"state": t.state, "sent": t.sent, "message": t.message}
}

func (l *localSend) transfer(id string) (map[string]any, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if t := l.sends[id]; t != nil {
		return t.row(), nil
	}
	return nil, refuse(404, "unknown", "no such transfer")
}

// canSend: checked before the file's bytes are read.
func (l *localSend) canSend(to, name string, size int64) (lsPeer, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	switch {
	case l.alias == "":
		return lsPeer{}, refuse(409, "not-signed-in", "nobody is signed in")
	case !l.set.Send:
		return lsPeer{}, refuse(409, "off", "sending is switched off")
	case strings.TrimSpace(name) == "" || safeFileName(name) != strings.TrimSpace(name):
		return lsPeer{}, refuse(400, "bad-name", "not a file name")
	case size > l.set.maxBytes():
		return lsPeer{}, refuse(413, "too-large", fmt.Sprintf("files over %d MB cannot be sent", l.set.MaxMB))
	case !typeAllowed(strings.TrimSpace(name), "", l.set.Types):
		return lsPeer{}, refuse(415, "type-not-allowed", "this type of file cannot be sent")
	}
	open := 0
	for _, t := range l.sends {
		if t.open() {
			open++
		}
	}
	if open >= sendsMax || l.inMemory()+size > memoryBudget {
		return lsPeer{}, refuse(409, "busy", "wait until the files being sent are done")
	}
	return l.resolve(to)
}

// resolve finds the device for `to`: a row's "to" (fingerprint@address), a fingerprint (the newest row with it), or the
// address of one of our devices, with an optional port.
func (l *localSend) resolve(to string) (lsPeer, error) {
	if p := l.peers[to]; p != nil && l.ours[p.address] != "" {
		return *p, nil
	}
	var found *lsPeer
	for _, p := range l.peers {
		if p.fingerprint == to && l.ours[p.address] != "" && (found == nil || p.seen.After(found.seen)) {
			found = p
		}
	}
	if found != nil {
		return *found, nil
	}
	address, err := netip.ParseAddr(to)
	port := lsPort
	if err != nil {
		if both, e := netip.ParseAddrPort(to); e == nil && both.Port() != 0 {
			address, port, err = both.Addr(), int(both.Port()), nil
		}
	}
	if err != nil || l.ours[address.String()] == "" {
		return lsPeer{}, refuse(404, "unknown-peer", "no such device")
	}
	return lsPeer{peerInfo: peerInfo{alias: address.String(), port: port}, address: address.String()}, nil
}

func (l *localSend) startSend(to, name string, data []byte) (map[string]any, error) {
	peer, err := l.canSend(to, name, int64(len(data)))
	if err != nil {
		return nil, err
	}
	ctx, stop := context.WithCancel(context.Background())
	l.mu.Lock()
	defer l.mu.Unlock()
	t := &lsSend{id: randomHex(8), name: strings.TrimSpace(name), sha256: sha256Hex(data), size: int64(len(data)), state: "waiting", to: peer, changed: l.now(), stop: stop}
	l.sends[t.id] = t
	go l.send(ctx, t, data)
	return map[string]any{"id": t.id, "state": t.state}, nil
}

func (l *localSend) cancelSend(id string) (map[string]any, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	t := l.sends[id]
	if t == nil {
		return nil, refuse(404, "unknown", "no such transfer")
	}
	l.finish(t, "cancelled", "")
	return map[string]any{"id": id, "state": t.state}, nil
}

// finish ends a transfer once, records it and stops its connection. A transfer that has ended stays as it was.
func (l *localSend) finish(t *lsSend, state, message string) {
	if !t.open() {
		return
	}
	t.state, t.message, t.changed = state, message, l.now()
	t.stop()
	result := state
	if state == "done" {
		result, t.sent = "sent", t.size
	}
	l.report("sent", result, t.name, t.size, t.sha256, l.partner(t.to.peerInfo, t.to.address), message)
}

func (l *localSend) send(ctx context.Context, t *lsSend, data []byte) {
	state, message := l.sendNow(ctx, t, data)
	l.mu.Lock()
	defer l.mu.Unlock()
	l.finish(t, state, message)
}

func (l *localSend) sendNow(ctx context.Context, t *lsSend, data []byte) (state, message string) {
	l.mu.Lock()
	peer := t.to
	l.mu.Unlock()
	if peer.fingerprint == "" { // an address typed in: ask the device itself
		found, err := l.ask(ctx, peer.address, peer.port)
		if err != nil {
			return "failed", "the device did not answer"
		}
		peer = found
		l.mu.Lock()
		t.to = found
		l.mu.Unlock()
	}
	id := randomHex(8)
	l.mu.Lock()
	info := l.infoFor(peer.address)
	l.mu.Unlock()
	body, _ := json.Marshal(map[string]any{"info": info, "files": map[string]any{id: map[string]any{
		"id": id, "fileName": t.name, "size": t.size, "fileType": mimeFor(t.name), "sha256": t.sha256, "preview": nil}}})
	status, raw, _, err := l.call(ctx, peer, "prepare-upload", nil, body, "application/json", answerWait)
	var why *refusal
	switch {
	case errors.As(err, &why):
		return "failed", why.message
	case err != nil:
		return "failed", "no answer"
	case status == 204:
		return "done", ""
	case status == 403:
		return "declined", "the other person declined"
	case status == 409, status == 429:
		return "failed", "the other device is busy"
	case status == 401:
		return "failed", "the other device asks for a PIN"
	case status != 200:
		return "failed", fmt.Sprintf("the other device answered %d", status)
	}
	var answer struct {
		SessionID string            `json:"sessionId"`
		Files     map[string]string `json:"files"`
	}
	if json.Unmarshal(raw, &answer) != nil {
		return "failed", "no answer"
	}
	if answer.SessionID == "" || answer.Files[id] == "" {
		return "declined", "the other person declined"
	}
	l.mu.Lock()
	if t.open() {
		t.state, t.changed = "accepted", l.now()
	}
	l.mu.Unlock()
	status, _, _, err = l.call(ctx, peer, "upload", url.Values{"sessionId": {answer.SessionID}, "fileId": {id}, "token": {answer.Files[id]}}, data, "application/octet-stream", uploadWait)
	switch {
	case errors.As(err, &why):
		return "failed", why.message
	case err != nil:
		return "failed", "the connection failed"
	case status != 200 && status != 204:
		return "failed", fmt.Sprintf("the other device answered %d", status)
	}
	return "done", ""
}

// ask registers with one of our devices: it learns us, we learn its name and its certificate's fingerprint.
func (l *localSend) ask(ctx context.Context, address string, port int) (lsPeer, error) {
	l.mu.Lock()
	body, _ := json.Marshal(l.stating(address)) // not the full name: before this answer the other side is only an address
	l.mu.Unlock()
	status, raw, print, err := l.call(ctx, lsPeer{peerInfo: peerInfo{port: port}, address: address}, "register", nil, body, "application/json", 5*time.Second)
	if err != nil {
		return lsPeer{}, err
	}
	info, ok := cleanInfo(raw)
	if status != 200 || !ok {
		return lsPeer{}, errors.New("no register answer")
	}
	info.port, info.fingerprint = port, print
	l.mu.Lock()
	defer l.mu.Unlock()
	l.notePeer(info, address)
	return lsPeer{l.known(info, address), address, l.now()}, nil
}

// call sends one request to a device, over the private network only, and gives its status, answer and certificate's
// fingerprint. A device whose certificate is not the one it announced is refused before anything is sent.
func (l *localSend) call(ctx context.Context, p lsPeer, what string, q url.Values, body []byte, ctype string, wait time.Duration) (int, []byte, string, error) {
	ctx, cancel := context.WithTimeout(ctx, wait)
	defer cancel()
	print := ""
	conf := &tls.Config{
		Certificates: []tls.Certificate{l.cert}, MinVersion: tls.VersionTLS12,
		InsecureSkipVerify: true, // self-signed by design: the fingerprint is checked instead, below
		VerifyConnection: func(s tls.ConnectionState) error {
			if len(s.PeerCertificates) == 0 || p.fingerprint != "" && !fingerprintMatches(s.PeerCertificates[0].Raw, p.fingerprint) {
				return refuse(495, "wrong-certificate", "the device showed a different certificate")
			}
			print = sha256Hex(s.PeerCertificates[0].Raw)
			return nil
		},
	}
	client := &http.Client{CheckRedirect: noRedirect, Transport: &http.Transport{DisableKeepAlives: true, DisableCompression: true,
		DialTLSContext: func(ctx context.Context, _, address string) (net.Conn, error) {
			c, err := l.dial(ctx, address)
			if err != nil {
				return nil, err
			}
			t := tls.Client(c, conf)
			if err := t.HandshakeContext(ctx); err != nil {
				c.Close()
				return nil, err
			}
			return t, nil
		}}}
	u := url.URL{Scheme: "https", Host: net.JoinHostPort(p.address, strconv.Itoa(p.port)), Path: lsBase + what, RawQuery: q.Encode()}
	r, err := http.NewRequestWithContext(ctx, "POST", u.String(), bytes.NewReader(body))
	if err != nil {
		return 0, nil, "", err
	}
	r.Header.Set("Content-Type", ctype)
	r.Header.Set("User-Agent", "LocalSend")
	resp, err := client.Do(r)
	if err != nil {
		return 0, nil, "", err
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, lsBodyMax))
	return resp.StatusCode, raw, print, err
}

func noRedirect(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }

// probe asks every one of our devices that is online, a few at a time.
func (l *localSend) probe(ctx context.Context, online []string) {
	slots := make(chan struct{}, 4)
	var all sync.WaitGroup
	for _, address := range online[:min(len(online), 200)] {
		slots <- struct{}{}
		all.Go(func() {
			defer func() { <-slots }()
			l.ask(ctx, address, lsPort)
		})
	}
	all.Wait()
}

// tick forgets what is over its time.
func (l *localSend) tick() {
	l.mu.Lock()
	defer l.mu.Unlock()
	now := l.now()
	if l.session != nil && now.Sub(l.session.last) > sessionIdle {
		l.dropSession("failed", "the sender stopped sending")
	}
	for id, r := range l.received {
		if now.Sub(r.at) > keptFor {
			l.lost(id, fmt.Sprintf("not saved in Drive within %d minutes", int(keptFor.Minutes())))
		}
	}
	for id, f := range l.notSaved {
		if now.Sub(f.at) > keptFor {
			delete(l.notSaved, id)
		}
	}
	for key, p := range l.peers {
		if now.Sub(p.seen) > peerFor || l.ours[p.address] == "" {
			delete(l.peers, key)
		}
	}
	for id, t := range l.sends {
		if !t.open() && now.Sub(t.changed) > keptFor {
			delete(l.sends, id)
		}
	}
	for _, m := range []map[string][]time.Time{l.rate, l.refused} {
		for address, times := range m {
			if times = recent(times, now); len(times) == 0 {
				delete(m, address)
			} else {
				m[address] = times
			}
		}
	}
}

// parseCert reads the kept certificate and key (DER, one after the other in the store).
func parseCert(cert, pkcs8 []byte) (tls.Certificate, error) {
	k, err := x509.ParsePKCS8PrivateKey(pkcs8)
	if err != nil {
		return tls.Certificate{}, err
	}
	if _, err := x509.ParseCertificate(cert); err != nil {
		return tls.Certificate{}, err
	}
	return tls.Certificate{Certificate: [][]byte{cert}, PrivateKey: k}, nil
}

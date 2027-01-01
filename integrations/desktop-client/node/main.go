// wc-node is the Windows client's own place on the private network (P198). The client's app starts it as a child
// process, one per Windows user, as that user and without administrator rights: a userspace node (tsnet: no driver, no
// service), an HTTP proxy on 127.0.0.1 that asks a password and reaches only the hosts it was given, and the helper the
// Desk's page asks for LocalSend. It talks to the app in JSON lines on stdin and stdout (../CONTRACT.md, section 1).
//
// On stderr it says nothing, or one line "wc-node: <code>" (the constants below) before an exit with status 1.
// Secrets come on stdin only: never on the command line, in the environment, in a log or in an error.
package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"tailscale.com/envknob"
	"tailscale.com/net/dnsfallback/fallbacknames"
)

// The only things wc-node ever says about a failure: fixed words, so no address, key or password can be among them.
var (
	errConfig  = errors.New("bad_config")       // the first line on stdin is missing, damaged or not allowed
	errState   = errors.New("state_unreadable") // the kept state cannot be read or written by this Windows user
	errRunning = errors.New("already_running")  // another wc-node uses this state folder
	errJoin    = errors.New("join_failed")      // the network part could not start
	errListen  = errors.New("listen_failed")    // no port on 127.0.0.1
)

// closeWait: how long a tidy end may take before the process just ends.
const closeWait = 3 * time.Second

// maxInput: the longest line accepted on stdin. minSecret: the app makes random ones at each start, so a short one is a
// mistake (32 characters are 128 bits in hex).
const maxInput, minSecret = 64 << 10, 32

type config struct {
	T             string   `json:"t"`
	V             int      `json:"v"`
	ProxyPassword string   `json:"proxy_password"`
	HelperToken   string   `json:"helper_token"`
	ControlURL    string   `json:"control_url"`
	StateDir      string   `json:"state_dir"`
	Hosts         []string `json:"hosts"` // "name:port=100.x.y.z:port", see parseHosts
	DeviceName    string   `json:"device_name"`
	ApprovalURL   string   `json:"approval_url"` // where a waiting node says so; its origin is the Desk's

	// Not used any more; an app that sends them still starts. The ERP says who may view and for how long, and a received
	// file is never written to the PC.
	DownloadsDir          json.RawMessage `json:"downloads_dir"`
	SupportAdmins         json.RawMessage `json:"support_admins"`
	SupportConsentSeconds json.RawMessage `json:"support_consent_seconds"`
	SupportSessionMinutes json.RawMessage `json:"support_session_minutes"`

	CallServer   string `json:"call_server"` // 100.x.y.z:port; with call_password, or neither: then there is no call relay
	CallPassword string `json:"call_password"`
}

// checks are replaced only by the tests, whose servers have no certificate and which leave no key in this PC's chip.
type checks struct {
	control, approval func(string) error
	chip              chip
}

func main() {
	log.SetOutput(io.Discard) // the libraries' own log lines go nowhere
	// Settings of the libraries left in the user's environment (a TS_AUTHKEY, a debug switch) never steer this node.
	for _, kv := range os.Environ() {
		if name, _, _ := strings.Cut(kv, "="); strings.HasPrefix(strings.ToUpper(name), "TS_") || strings.HasPrefix(strings.ToUpper(name), "TSNET_") {
			envknob.Setenv(name, "")
			os.Unsetenv(name)
		}
	}
	os.Exit(run(os.Stdin, os.Stdout, os.Stderr, checks{checkControlURL, checkHTTPS, securityChip}))
}

func run(stdin io.Reader, stdout, stderr io.Writer, ok checks) int {
	a := newApp(stdout)
	defer a.flush()
	if err := a.serve(stdin, ok); err != nil {
		a.state(stateFailed, err.Error())
		fmt.Fprintf(stderr, "wc-node: %v\n", err)
		return 1
	}
	return 0
}

// app is the other end of the pipes.
type app struct {
	lines   chan []byte   // what waits to be written; one goroutine writes, so nobody waits for an app that is slow to read
	written chan struct{} // closed when the last line is out

	mu      sync.Mutex
	support supporter
	hwnd    uintptr
	visible bool
	signOut func(callPassword string)
	fault   func(sha string) (map[string]any, error) // signs a fault report; see renewal.fault
	left    bool                                     // somebody signed out in this run
	next    string                                   // and the password for calls since then
	phone   func(func(*phoneSignin))                 // signing in with two characters from the phone; see phone.go
	phoneAt string                                   // where the person was before that was ready
}

func newApp(out io.Writer) *app {
	a := &app{lines: make(chan []byte, 4096), written: make(chan struct{})}
	go func() {
		defer close(a.written)
		for line := range a.lines {
			if line == nil {
				return
			}
			out.Write(line)
		}
	}()
	return a
}

// flush waits until all is written, but not for an app that no longer reads.
func (a *app) flush() {
	late := time.After(closeWait)
	select {
	case a.lines <- nil:
	case <-late:
		return
	}
	select {
	case <-a.written:
	case <-late:
	}
}

// send gives one line to the app, in order, and never waits. An app that left thousands unread is gone; they are dropped.
func (a *app) send(message any) {
	line, err := json.Marshal(message)
	if err != nil {
		return
	}
	select {
	case a.lines <- append(line, '\n'):
	default:
	}
}

func (a *app) state(state, code string) {
	a.send(struct {
		T     string `json:"t"`
		State string `json:"state"`
		Code  string `json:"code"`
	}{"state", state, code})
}

// faultSigned answers with the signature, or with an empty one: then the app keeps its report and asks again later.
func (a *app) faultSigned(seq int64, sha string, sign func(string) (map[string]any, error)) {
	answer, err := sign(sha)
	if err != nil {
		answer = map[string]any{"signature": ""}
	}
	answer["t"], answer["seq"] = "fault_signed", seq
	a.send(answer)
}

// line handles one message after the first. One that is damaged or of an unknown type is ignored.
func (a *app) line(raw []byte) {
	var m struct {
		T       string  `json:"t"`
		HWND    string  `json:"hwnd"`
		Visible bool    `json:"visible"`
		ID      string  `json:"id"`
		Allow   bool    `json:"allow"`
		Shown   bool    `json:"shown"`
		Calls   string  `json:"call_password"`
		Seq     int64   `json:"seq"`
		All     *bool   `json:"all"`
		Boxes   [][]int `json:"boxes"`
		SHA     string  `json:"sha256"`
		At      string  `json:"at"`
		Typed   string  `json:"characters"`
		Browser string  `json:"browser"`
		End     string  `json:"end"`
	}
	// A cover that cannot be read rightly covers everything; any other damaged line is ignored.
	bad := json.Unmarshal(raw, &m)
	if bad != nil && m.T != "support_cover" {
		return
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	switch m.T {
	case "window":
		h, err := strconv.ParseUint(m.HWND, 10, 64)
		if err != nil {
			h, m.Visible = 0, false // no window we know: never show the one before
		}
		a.hwnd, a.visible = uintptr(h), m.Visible
		if a.support != nil {
			a.support.Window(a.hwnd, a.visible)
		}
	case "support_open":
		if a.support != nil {
			a.support.Open(m.ID)
		}
	case "support_cover":
		boxes := make([][4]int, 0, len(m.Boxes))
		all := bad != nil || m.All == nil || *m.All
		for _, b := range m.Boxes {
			if len(b) != 4 {
				all = true
				continue
			}
			boxes = append(boxes, [4]int(b))
		}
		if a.support != nil {
			a.support.Cover(m.Seq, all, boxes)
		}
	case "support_close":
		if a.support != nil {
			a.support.PageGone()
		}
	case "support_answer":
		if a.support != nil {
			a.support.Answer(m.ID, m.Allow)
		}
	case "support_bar":
		if a.support != nil {
			a.support.Bar(m.ID, m.Shown)
		}
	case "support_end":
		if a.support != nil {
			a.support.End(m.ID)
		}
	case "fault_sign":
		if a.fault != nil {
			go a.faultSigned(m.Seq, m.SHA, a.fault) // the chip may take its time
		}
	case "phone", "phone_press", "phone_typing", "phone_typed", "phone_end":
		if m.T == "phone" {
			a.phoneAt = m.At
		}
		if a.phone == nil {
			return
		}
		a.phone(func(p *phoneSignin) {
			switch m.T {
			case "phone":
				p.where(m.At)
			case "phone_press":
				p.press()
			case "phone_typing":
				p.typing(m.ID)
			case "phone_typed":
				p.typed(m.ID, m.Typed, m.Browser)
			case "phone_end":
				p.ended(m.ID, m.End)
			}
		})
	case "signed_out":
		if a.support != nil {
			a.support.SignedOut()
		}
		if a.left, a.next = true, m.Calls; len(a.next) < minSecret {
			a.next = "" // no calls any more in this run, rather than the old password
		}
		if a.signOut != nil {
			a.signOut(a.next)
		}
	}
}

func readConfig(line []byte, ok checks) (config, map[string]string, string, error) {
	var in config
	dec := json.NewDecoder(bytes.NewReader(line))
	dec.DisallowUnknownFields()
	if dec.Decode(&in) != nil || in.T != "config" || in.V != 1 || len(in.ProxyPassword) < minSecret || len(in.HelperToken) < minSecret ||
		ok.control(in.ControlURL) != nil || ok.approval(in.ApprovalURL) != nil || checkStateDir(in.StateDir) != nil {
		return in, nil, "", errConfig
	}
	hosts, err := parseHosts(in.Hosts)
	if err != nil {
		return in, nil, "", errConfig
	}
	if in.CallServer != "" || in.CallPassword != "" {
		if _, err := parseCallServer(in.CallServer); err != nil || len(in.CallPassword) < minSecret {
			return in, nil, "", errConfig
		}
	}
	u, err := url.Parse(in.ApprovalURL)
	if err != nil {
		return in, nil, "", errConfig
	}
	in.DeviceName = cleanText(in.DeviceName, 64)
	return in, hosts, u.Scheme + "://" + strings.ToLower(u.Host), nil
}

func (a *app) serve(stdin io.Reader, ok checks) error {
	r := bufio.NewReaderSize(stdin, maxInput)
	line, err := r.ReadSlice('\n')
	if err != nil {
		return errConfig // closed before a whole line, or a line that is too long
	}
	in, hosts, desk, err := readConfig(line, ok)
	if err != nil {
		return err
	}
	a.state(stateStarting, "")

	// The app's end of stdin is the life line: when it closes, however the app ended, everything here ends.
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go func() {
		defer cancel()
		for {
			line, err := r.ReadSlice('\n')
			for errors.Is(err, bufio.ErrBufferFull) { // too long: skipped to its end
				line = nil
				_, err = r.ReadSlice('\n')
			}
			if err != nil {
				return
			}
			a.line(line)
		}
	}()

	n, err := startNode(in.ControlURL, in.StateDir)
	if err != nil {
		return err
	}
	defer n.close()

	renew := openRenewal(n.store, desk, ok.chip)
	go renew.prepare()
	store := openLocalSendStore(in.StateDir)
	cert, err := ownCertificate(store)
	if err != nil {
		return errState
	}
	erp := erpPoster(hosts, n.dial)
	out := openOutbox(store, hostname(), desk, erp)
	defer out.save()
	ls := newLocalSend(cert, n.dial, out.add)
	ls.own = n.ownAddress

	proxyLn, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return errListen
	}
	defer proxyLn.Close()
	helperLn, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return errListen
	}
	defer helperLn.Close()
	changed := make(chan struct{}, 1)
	h := &helper{host: helperLn.Addr().String(), origin: desk, token: in.HelperToken, ls: ls, out: out, renew: renew, signed: func() { poke(changed) }}
	go newProxy(in.ProxyPassword, hosts, n.dial).Serve(proxyDoor(proxyLn))
	go quietServer(h).Serve(helperDoor(helperLn))

	var calls *callRelay
	callsAt := 0
	if in.CallServer != "" {
		to, _ := parseCallServer(in.CallServer) // checked in readConfig
		ln, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			return errListen
		}
		calls, err = newCallRelay(ln, in.CallPassword, to, callDefaults, func() (net.PacketConn, error) { return n.openPort(to.Addr()) })
		if err != nil {
			ln.Close()
			return errListen
		}
		defer calls.close()
		callsAt = ln.Addr().(*net.TCPAddr).Port
	}

	a.mu.Lock()
	if a.left && calls != nil {
		calls.renew(a.next) // before this was ready
	}
	a.fault = renew.fault
	phone, phoneAt := newPhoneSignin(ctx, viewCalls{renew, erp}, erpGetter(erpClient(hosts, n.dial)), a.send, screenLit(), func() bool { return !ls.active() }), a.phoneAt
	go phone.run()
	a.phone = func(f func(*phoneSignin)) { phone.hand(func() { f(phone) }) }
	a.phone(func(p *phoneSignin) { p.where(phoneAt) })
	a.signOut = func(callPassword string) {
		h.signOut("sign-out")
		if calls != nil {
			// The call was the person's who left: nobody after them may hear it, or be heard in it. Their page may still be
			// there for a while, but the password it has is worth nothing now.
			calls.renew(callPassword)
		}
	}
	if s, err := startSupport(n, in, viewCalls{renew, erp}, a.send); err == nil {
		defer s.Close()
		a.support = s
		s.Window(a.hwnd, a.visible) // what the app said before this was ready
	}
	a.mu.Unlock()
	a.send(struct {
		T      string `json:"t"`
		Proxy  int    `json:"proxy"`
		Helper int    `json:"helper"`
		Calls  int    `json:"calls,omitempty"`
	}{"ports", proxyLn.Addr().(*net.TCPAddr).Port, helperLn.Addr().(*net.TCPAddr).Port, callsAt})

	codes := make(chan string, 1)
	internet := &http.Client{Timeout: erpWait, CheckRedirect: noRedirect}
	go announcer(ctx, codes, func(code string) {
		if k := machineKey(n.store); k != "" {
			announce(internet, in.ApprovalURL, code, k, hostname(), in.DeviceName, renew.forApproval())
		}
	})
	go func() {
		for ctx.Err() == nil {
			out.tick()
			select {
			case <-ctx.Done():
			case <-out.soon:
				out.save() // first: the ERP may take its time
			case <-time.After(2 * time.Second):
			}
		}
	}()
	go localSendLoop(ctx, n, ls, changed)
	was := stateStarting
	n.watch(ctx, func(state, code string) {
		if state == stateApproval && was != state {
			renew.waits()
		}
		was = state
		select { // the newest only
		case <-codes:
		default:
		}
		codes <- code // "" stops the announcing
		a.state(state, code)
	}, func() { poke(changed) })
	return nil
}

func poke(c chan struct{}) {
	select {
	case c <- struct{}{}:
	default:
	}
}

// localSendLoop keeps LocalSend's port on the private network open only while a person is signed in, and the list of our
// own devices fresh.
func localSendLoop(ctx context.Context, n *node, ls *localSend, changed <-chan struct{}) {
	var ln net.Listener
	defer func() {
		if ln != nil {
			ln.Close()
		}
	}()
	timer := time.NewTicker(2 * time.Second)
	defer timer.Stop()
	var asked, read time.Time
	for {
		select {
		case <-ctx.Done():
			return
		case <-changed:
			asked, read = time.Time{}, time.Time{}
		case <-ls.refresh:
			asked, read = time.Time{}, time.Time{}
		case <-timer.C:
		}
		ls.tick()
		if !ls.active() {
			if ln != nil {
				ln.Close()
				ln = nil
			}
			continue
		}
		if ln == nil {
			var err error
			if ln, err = n.srv.Listen("tcp", ":"+strconv.Itoa(lsPort)); err != nil {
				ln = nil
				continue
			}
			go ls.servePeers(ln)
		}
		if time.Since(read) < 10*time.Second {
			continue
		}
		read = time.Now()
		one, cancel := context.WithTimeout(ctx, dialWait)
		ours, online, err := n.devices(one)
		cancel()
		if err != nil {
			continue
		}
		ls.setOurs(ours)
		if time.Since(asked) >= probeEvery {
			asked = time.Now()
			go ls.probe(ctx, online)
		}
	}
}

// checkHTTPS: an encrypted address without a user or password in it.
func checkHTTPS(s string) error {
	u, err := url.Parse(s)
	if err != nil || u.Scheme != "https" || u.Hostname() == "" || u.User != nil {
		return errConfig
	}
	return nil
}

// checkControlURL: our own control server, encrypted; never the vendor's (as mobile-native/pn).
func checkControlURL(s string) error {
	if u, err := url.Parse(s); checkHTTPS(s) != nil || err != nil || fallbacknames.IsTailscaleHost(u.Hostname()) {
		return errConfig
	}
	return nil
}

// checkStateDir: only a folder of its own inside the user's local app data, which Windows opens to that user, SYSTEM
// and administrators and never copies to another computer.
func checkStateDir(dir string) error {
	base, err := localAppData()
	if err != nil || !filepath.IsAbs(dir) {
		return errConfig
	}
	if rel, err := filepath.Rel(base, dir); err != nil || rel == "." || !filepath.IsLocal(rel) {
		return errConfig
	}
	return nil
}

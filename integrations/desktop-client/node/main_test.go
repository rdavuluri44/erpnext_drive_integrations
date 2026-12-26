package main

// The whole program as the app runs it: a real child process (this test binary started again), its pipes, and
// tailscale's own in-process test control server and relay. Everything listens on 127.0.0.1 only: the nodes are told
// to open no UDP port, so Windows' firewall has nothing to ask.

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"maps"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"example.com/erp/wc-node/support"
	"tailscale.com/derp/derpserver"
	"tailscale.com/envknob"
	"tailscale.com/ipn"
	"tailscale.com/ipn/ipnstate"
	"tailscale.com/ipn/store/mem"
	"tailscale.com/net/netns"
	"tailscale.com/tailcfg"
	"tailscale.com/tsnet"
	"tailscale.com/tstest/integration/testcontrol"
	"tailscale.com/types/key"
)

const childMark = "WC_NODE_TEST_CHILD"

func TestMain(m *testing.M) {
	envknob.Setenv("TS_DEBUG_ALWAYS_USE_DERP", "1") // no UDP socket
	netns.SetEnabled(false)                         // loopback, as tailscale's own tests
	if os.Getenv(childMark) != "" {
		os.Exit(run(os.Stdin, os.Stdout, os.Stderr, checks{anyURL, anyURL, noChip{}})) // the test control server is http
	}
	// The state folder must be inside the user's local app data. %TEMP% is, but may be written the short way (RUNNER~1).
	if base, err := localAppData(); err == nil {
		os.Setenv("TMP", filepath.Join(base, "Temp"))
	}
	os.Exit(m.Run())
}

func anyURL(string) error { return nil }

func startControl(t *testing.T) *testcontrol.Server {
	t.Helper()
	relay := derpserver.New(key.NewNode(), quiet)
	relayHTTP := httptest.NewTLSServer(derpserver.Handler(relay))
	t.Cleanup(func() { relayHTTP.CloseClientConnections(); relayHTTP.Close(); relay.Close() })
	control := &testcontrol.Server{
		Logf: quiet,
		DERPMap: &tailcfg.DERPMap{Regions: map[tailcfg.DERPRegionID]*tailcfg.DERPRegion{1: {RegionID: 1, RegionCode: "test", Nodes: []*tailcfg.DERPNode{{
			Name: "t1", RegionID: 1, HostName: "127.0.0.1", IPv4: "127.0.0.1", IPv6: "none", STUNPort: -1,
			DERPPort: relayHTTP.Listener.Addr().(*net.TCPAddr).Port, InsecureForTests: true,
		}}}}},
	}
	control.HTTPTestServer = httptest.NewUnstartedServer(control)
	control.HTTPTestServer.Listener = &cutter{Listener: control.HTTPTestServer.Listener}
	control.HTTPTestServer.Start()
	t.Cleanup(func() { control.HTTPTestServer.CloseClientConnections(); control.HTTPTestServer.Close() })
	return control
}

// cutter can cut every connection made so far; the nodes' own are upgraded ones, which httptest no longer knows.
type cutter struct {
	net.Listener
	mu    sync.Mutex
	conns []net.Conn
}

func (l *cutter) Accept() (net.Conn, error) {
	c, err := l.Listener.Accept()
	if err == nil {
		l.mu.Lock()
		l.conns = append(l.conns, c)
		l.mu.Unlock()
	}
	return c, err
}

func (l *cutter) cut() {
	l.mu.Lock()
	defer l.mu.Unlock()
	for _, c := range l.conns {
		c.Close()
	}
	l.conns = nil
}

type child struct {
	cmd    *exec.Cmd
	stdin  io.WriteCloser
	lines  chan map[string]any // the messages on stdout; closed at its end
	stderr bytes.Buffer
	calls  string // the call relay's address, after ports; "" without one
}

func startChild(t *testing.T, line string) *child {
	t.Helper()
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	c := &child{cmd: exec.Command(exe), lines: make(chan map[string]any, 100)}
	c.cmd.Env = append(os.Environ(), childMark+"=1")
	c.cmd.Stderr = &c.stderr
	c.stdin, _ = c.cmd.StdinPipe()
	out, _ := c.cmd.StdoutPipe()
	if err := c.cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { c.cmd.Process.Kill(); c.cmd.Wait() })
	go func() {
		defer close(c.lines)
		for s := bufio.NewScanner(out); s.Scan(); {
			var m map[string]any
			if json.Unmarshal(s.Bytes(), &m) != nil || m["t"] == nil {
				m = map[string]any{"t": "not a message: " + s.Text()}
			}
			c.lines <- m
		}
	}()
	c.say(line)
	return c
}

func (c *child) say(line string) { io.WriteString(c.stdin, line+"\n") }

// next waits for a message of type t (and state, when given) and gives it; the others are skipped.
func (c *child) next(t *testing.T, typ, state string) map[string]any {
	t.Helper()
	late := time.After(60 * time.Second)
	for {
		select {
		case m, ok := <-c.lines:
			if !ok {
				t.Fatalf("ended while waiting for %s %s; stderr %q", typ, state, c.stderr.String())
			}
			if m["t"] == typ && (state == "" || m["state"] == state) {
				return m
			}
			t.Log("skipped:", m["t"], m["state"])
		case <-late:
			t.Fatalf("no %s %s", typ, state)
		}
	}
}

// ports gives the addresses of the proxy and the helper.
func (c *child) ports(t *testing.T) (proxy, helper string) {
	t.Helper()
	m := c.next(t, "ports", "")
	at := func(name string) string { return net.JoinHostPort("127.0.0.1", strconv.Itoa(int(m[name].(float64)))) }
	if m["calls"] != nil {
		c.calls = at("calls")
	}
	return at("proxy"), at("helper")
}

// ended waits for the process and gives its exit status and its last message.
func (c *child) ended(t *testing.T, within time.Duration) (int, map[string]any) {
	t.Helper()
	timer := time.AfterFunc(within, func() { c.cmd.Process.Kill() })
	var last map[string]any
	for m := range c.lines {
		last = m
	}
	c.cmd.Wait()
	if !timer.Stop() {
		t.Fatalf("still running after %v", within)
	}
	return c.cmd.ProcessState.ExitCode(), last
}

func asLine(t *testing.T, in config) string {
	t.Helper()
	b, err := json.Marshal(in)
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

const testToken = "helper-token-0123456789abcdef-0123456789"

func TestEndToEnd(t *testing.T) {
	control := startControl(t)
	control.AllOnline = true
	var removed, down atomic.Bool
	control.MaybeRejectRequest = func(r *http.Request) (int, string, string) {
		if removed.Load() && r.URL.Path == "/machine/map" {
			return http.StatusNotFound, "", "node not found" // as Headscale answers for a device that was removed
		}
		if down.Load() {
			return http.StatusServiceUnavailable, "", "down"
		}
		return 0, "", ""
	}

	// The "ERP": a made-up server node on the private network. It is also a thin client, for LocalSend.
	server := &tsnet.Server{Dir: t.TempDir(), Store: new(mem.Store), Ephemeral: true, Hostname: "test-server", ControlURL: control.HTTPTestServer.URL, UserLogf: quiet, Logf: quiet}
	// Not waited for: without a UDP socket (TestMain) the library's Close does not return. wc-node has closeWait for that.
	defer func() { go server.Close() }()
	st, err := server.Up(t.Context())
	if err != nil {
		t.Fatal("server node:", err)
	}
	serverIP := st.TailscaleIPs[0].String()
	ln, err := server.Listen("tcp", ":443")
	if err != nil {
		t.Fatal(err)
	}
	from := make(chan string, 9)
	go http.Serve(ln, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		from <- r.RemoteAddr
		io.WriteString(w, "wc-ok")
	}))
	for _, n := range control.AllNodes() {
		n.Tags = []string{"tag:thinclient"}
		control.UpdateNode(n)
	}
	control.RequireAuth = true // from here on an administrator approves

	// Where a waiting client says so, over the ordinary internet.
	var saidMu sync.Mutex
	var said []string
	renewKeys := map[string]bool{}
	desk := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		r.ParseForm()
		saidMu.Lock()
		defer saidMu.Unlock()
		renewKeys[r.PostForm.Get("renew_key")] = true
		said = append(said, strings.Join([]string{r.Method, r.URL.Path, r.PostForm.Get("code"), r.PostForm.Get("name"), r.PostForm.Get("device"), strconv.Itoa(len(r.PostForm.Get("machine_key")))}, " "))
	}))
	defer desk.Close()

	// The ERP's word on a view, over the private network: it checks each question as support_help/device_api.py does.
	erp := &viewERP{state: "ended"}
	calls, err := server.Listen("tcp", ":8443")
	if err != nil {
		t.Fatal(err)
	}
	go http.Serve(calls, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		saidMu.Lock()
		known := slices.Collect(maps.Keys(renewKeys))
		saidMu.Unlock()
		erp.answer(w, r, desk.URL, known)
	}))

	dir := filepath.Join(t.TempDir(), "node")
	in := config{T: "config", V: 1, ProxyPassword: testPassword, HelperToken: testToken, ControlURL: control.HTTPTestServer.URL, StateDir: dir, DeviceName: "Front office",
		CallServer: serverIP + ":7882", CallPassword: testCallPassword,
		// What an app of before may still send.
		SupportAdmins: json.RawMessage(`["admin@example.test"]`), SupportConsentSeconds: json.RawMessage("20"), DownloadsDir: json.RawMessage(`"Downloads"`),
		ApprovalURL: desk.URL + "/announce", Hosts: []string{
			"erp.example.test:443=" + serverIP + ":443",
			strings.TrimPrefix(desk.URL, "http://") + "=" + serverIP + ":8443",
			"gone.example.test:443=100.127.255.250:443", // an address no peer has: never tried over the PC's own network
		}}
	good := proxyUser + ":" + testPassword
	through := func(addr string) {
		t.Helper()
		code, r, conn := ask(t, addr, "CONNECT", "erp.example.test:443", good, "")
		if code != 200 {
			t.Fatal("tunnel:", code)
		}
		io.WriteString(conn, "GET / HTTP/1.1\r\nHost: erp.example.test\r\nConnection: close\r\n\r\n")
		if body, _ := io.ReadAll(r); !strings.HasSuffix(string(body), "wc-ok") {
			t.Fatalf("through the tunnel: %q", body)
		}
		if a := <-from; !strings.HasPrefix(a, "100.64.") {
			t.Fatal("the server saw another address than the node's:", a)
		}
	}

	// First start: a code, told to the person and to the ERP; it waits as long as it takes.
	c := startChild(t, asLine(t, in))
	if m := <-c.lines; m["state"] != "starting" {
		t.Fatal("first message:", m)
	}
	addr, helperAddr := c.ports(t)
	code := c.next(t, "state", "needs_approval")["code"].(string)
	want := "POST /announce " + code + " " + hostname() + " Front office 32"
	until(t, "told the ERP", func() bool { saidMu.Lock(); defer saidMu.Unlock(); return slices.Contains(said, want) })
	if code, _, _ := ask(t, addr, "CONNECT", "erp.example.test:443", good, ""); code != 502 {
		t.Error("before the approval:", code)
	}
	approve := func(code string) {
		t.Helper()
		if !control.CompleteAuth("/auth/" + code) {
			t.Fatal("not a code of the control server:", code)
		}
	}
	approve(code)
	c.next(t, "state", "connected")
	through(addr)
	for _, x := range []struct {
		target, auth string
		want         int
	}{{"erp.example.test:443", "", 407}, {"erp.example.test:443", proxyUser + ":wrong", 407}, {"other.example.test:443", good, 403}, {"gone.example.test:443", good, 502}} {
		if code, _, _ := ask(t, addr, "CONNECT", x.target, x.auth, ""); code != x.want {
			t.Errorf("%s with %q: %d, want %d", x.target, x.auth, code, x.want)
		}
	}
	loopbackOnly(t, uint32(c.cmd.Process.Pid), addr)

	localSendOverTheNetwork(t, c, control, server, desk.URL, helperAddr)
	supportOverTheNetwork(t, c, control, server, filepath.Join(dir, supportRecordFile), erp)
	callsOverTheNetwork(t, c, server, serverIP)

	// A second one on the same state folder.
	twin := startChild(t, asLine(t, in))
	if code, last := twin.ended(t, 20*time.Second); code != 1 || twin.stderr.String() != "wc-node: already_running\n" || last["state"] != "failed" || last["code"] != "already_running" {
		t.Fatalf("a second one: %d %v %q", code, last, twin.stderr.String())
	}

	// The app ends: stdin closes, the node ends by itself.
	c.stdin.Close()
	if code, _ := c.ended(t, 10*time.Second); code != 0 || c.stderr.String() != "" {
		t.Fatalf("after stdin closed: %d %q", code, c.stderr.String())
	}
	if conn, err := net.Dial("tcp", addr); err == nil {
		conn.Close()
		t.Fatal("the port still answers")
	}

	// The next start: the kept state, no approval.
	in.CallServer = "100.127.255.250:7882" // an address no peer has
	c = startChild(t, asLine(t, in))
	addr, helperAddr = c.ports(t)
	if m := c.next(t, "state", ""); m["state"] != "connected" {
		t.Fatal("asked again:", m)
	}
	through(addr)
	if _, _, err := callAs(t, c.calls, callUser, testCallPassword); err == nil {
		t.Error("a relay to an address that no device has")
	}
	renewalOverTheHelper(t, desk.URL, helperAddr, func() []string {
		saidMu.Lock()
		defer saidMu.Unlock()
		return slices.Collect(maps.Keys(renewKeys))
	})

	// The control server is gone for a moment.
	down.Store(true)
	control.HTTPTestServer.Listener.(*cutter).cut()
	c.next(t, "state", "lost")
	down.Store(false)
	c.next(t, "state", "connected")

	// Its time runs out, then an administrator removes it: back to a new code each time, and approved again.
	expiry := func(at time.Time) {
		for _, n := range control.AllNodes() {
			if n.Hostinfo.Hostname() == hostname() {
				n.KeyExpiry = at
				control.UpdateNode(n)
			}
		}
	}
	for _, what := range []string{"expired", "removed"} {
		if what == "expired" {
			expiry(time.Now().Add(-time.Minute))
		} else {
			removed.Store(true)
			control.HTTPTestServer.Listener.(*cutter).cut()
		}
		again := c.next(t, "state", "needs_approval")["code"].(string)
		if again == code {
			t.Fatal(what, "with the old code")
		}
		code = again
		removed.Store(false)
		expiry(time.Time{}) // as the approval service gives a new one
		approve(code)
		c.next(t, "state", "connected")
		t.Log(what, "and approved again")
	}
	saidMu.Lock()
	if len(renewKeys) != 1 {
		t.Error("not one renewal key in all waiting messages:", len(renewKeys))
	}
	saidMu.Unlock()
	c.stdin.Close()
	if code, _ := c.ended(t, 10*time.Second); code != 0 {
		t.Fatal("after stdin closed:", code)
	}

	// What is left on the disk: sealed files, and no key, password, ticket or person readable anywhere.
	filepath.Walk(dir, func(path string, info os.FileInfo, err error) error {
		if err != nil || info.IsDir() {
			return err
		}
		b, _ := os.ReadFile(path)
		t.Logf("left: %s, %d bytes", info.Name(), len(b))
		for _, s := range []string{testPassword, testToken, testCallPassword, testStatement, testTicket, "asha", "privkey:", "PrivateNodeKey"} {
			if bytes.Contains(b, []byte(s)) {
				t.Errorf("%s holds %q in clear", info.Name(), s)
			}
		}
		return nil
	})
}

// renewalOverTheHelper: the program signs the ERP's challenge with the key it sent while it waited.
func renewalOverTheHelper(t *testing.T, desk, helperAddr string, keys func() []string) {
	t.Helper()
	challenge := strings.Repeat("5e", 32)
	r, _ := http.NewRequest("POST", "http://"+helperAddr+"/renewal/proof", strings.NewReader(`{"challenge":"`+challenge+`"}`))
	r.Header.Set("Origin", desk)
	r.Header.Set(helperToken, testToken)
	resp, err := http.DefaultClient.Do(r)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var proof map[string]any
	json.NewDecoder(resp.Body).Decode(&proof)
	machine, _ := proof["machine_key"].(string)
	if known := keys(); resp.StatusCode != 200 || len(known) != 1 || len(machine) != 32 || !signedBy(known[0], desk, challenge, machine, hostname(), proof) {
		t.Fatal("the proof:", resp.StatusCode, len(known), proof)
	}
}

// localSendOverTheNetwork: the running program and a "thin client" on the private network send each other a file, as
// the Desk's page asks for it.
func localSendOverTheNetwork(t *testing.T, c *child, control *testcontrol.Server, other *tsnet.Server, desk, helperAddr string) {
	call := func(method, path, body string) (int, map[string]any) {
		t.Helper()
		r, _ := http.NewRequest(method, "http://"+helperAddr+path, strings.NewReader(body))
		r.Header.Set("Origin", desk)
		r.Header.Set(helperToken, testToken)
		resp, err := http.DefaultClient.Do(r)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		var m map[string]any
		json.NewDecoder(resp.Body).Decode(&m)
		return resp.StatusCode, m
	}
	me := ""
	for _, n := range control.AllNodes() {
		if n.Hostinfo.Hostname() == hostname() {
			n.Tags = []string{"tag:desktopclient"}
			control.UpdateNode(n)
			me = n.Addresses[0].Addr().String()
		}
	}
	dial := func(ctx context.Context, address string) (net.Conn, error) { return other.Dial(ctx, "tcp", address) }
	knock := func() bool {
		ctx, cancel := context.WithTimeout(t.Context(), 2*time.Second)
		defer cancel()
		conn, err := dial(ctx, net.JoinHostPort(me, strconv.Itoa(lsPort)))
		if err == nil {
			conn.Close()
		}
		return err == nil
	}
	if knock() {
		t.Fatal("LocalSend's port is open with nobody signed in")
	}

	store, _ := openSealed(t.TempDir(), localSendFile)
	cert, err := ownCertificate(store)
	if err != nil {
		t.Fatal(err)
	}
	theirs := &reports{}
	peer := newLocalSend(cert, dial, theirs.add)
	peer.setOurs(map[string]string{me: tagWindows})
	peer.begin("ravi@example.test")
	peer.setFullName("Ravi Kumar")
	ln, err := other.Listen("tcp", ":"+strconv.Itoa(lsPort))
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	go peer.servePeers(ln)

	_, st := call("GET", "/session/status", "")
	begin, _ := json.Marshal(map[string]any{"session_id": st["next_id"], "ticket": testTicket, "profile": "work", "user": "asha@example.test"})
	if status, m := call("POST", "/session/begin", string(begin)); status != 200 {
		t.Fatal(status, m)
	}
	call("POST", "/localsend/me", `{"full_name":"Asha K"}`)
	to := ""
	until(t, "the thin client in the list", func() bool {
		_, m := call("GET", "/localsend/peers", "")
		list, _ := m["peers"].([]any)
		if len(list) == 1 {
			to = list[0].(map[string]any)["to"].(string)
		}
		return to != ""
	})

	if _, m := call("GET", "/localsend/status", ""); m["address"] != me {
		t.Error("our own address:", m["address"], "not", me)
	}
	if status, m := call("POST", "/localsend/statement", `{"statement":"`+testStatement+`"}`); status != 200 || m["stored"] != true {
		t.Fatal(status, m)
	}
	status, m := call("POST", "/localsend/send?to="+to+"&name=out.txt", "from the WC")
	if status != 200 {
		t.Fatal(status, m)
	}
	until(t, "their prompt", func() bool {
		in := peer.status()["incoming"].([]map[string]any)
		if len(in) == 1 {
			if in[0]["full_name"] != "" || in[0]["verified"] != false || in[0]["statement"] != testStatement || in[0]["from"].(map[string]any)["address"] != me { // a Windows client's word is not checked
				t.Error("their prompt:", in[0])
			}
			peer.answer(in[0]["id"].(string), true)
		}
		return len(in) == 1
	})
	until(t, "their file", func() bool {
		in := peer.status()["received"].([]map[string]any)
		return len(in) == 1 && in[0]["name"] == "out.txt"
	})

	if _, err := peer.ask(t.Context(), me, lsPort); err != nil {
		t.Fatal(err)
	}
	if _, err := peer.startSend(me, "in.txt", []byte("to the WC")); err != nil {
		t.Fatal(err)
	}
	until(t, "our prompt", func() bool {
		_, st := call("GET", "/localsend/status", "")
		in, _ := st["incoming"].([]any)
		if len(in) == 1 {
			call("POST", "/localsend/incoming/"+in[0].(map[string]any)["id"].(string)+"/accept", "")
		}
		return len(in) == 1
	})
	theirs.wants(t, "sent sent in.txt")
	_, st = call("GET", "/localsend/status", "")
	got, _ := st["received"].([]any)
	if len(got) != 1 {
		t.Fatal(st)
	}
	id := got[0].(map[string]any)["id"].(string)
	r, _ := http.NewRequest("GET", "http://"+helperAddr+"/localsend/received/"+id, nil)
	r.Header.Set("Origin", desk)
	r.Header.Set(helperToken, testToken)
	resp, err := http.DefaultClient.Do(r)
	if err != nil {
		t.Fatal(err)
	}
	b, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if string(b) != "to the WC" || resp.Header.Get("Content-Type") != "application/octet-stream" || resp.Header.Get("Cache-Control") != "no-store" {
		t.Fatalf("the Desk got %q %v", b, resp.Header)
	}
	if status, m := call("POST", "/localsend/received/"+id+"/saved", `{"result":"accepted","drive_path":"/x"}`); status != 200 || m["saved"] != true {
		t.Fatal(status, m)
	}

	c.say(`{"t":"something new"}`)
	c.say(`not JSON`)
	c.say(`{"t":"signed_out","call_password":"` + testCallPassword + `"}`)
	until(t, "forgotten", func() bool { _, st := call("GET", "/localsend/status", ""); return st["signed_in"] == false })
	until(t, "closed again", func() bool { return !knock() })
}

// loopbackOnly asks Windows for every TCP listener and UDP port of the process.
func loopbackOnly(t *testing.T, pid uint32, addr string) {
	t.Helper()
	out, err := exec.Command("netstat", "-ano").Output()
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, line := range strings.Split(string(out), "\n") {
		f := strings.Fields(line)
		if len(f) < 4 || f[len(f)-1] != strconv.Itoa(int(pid)) {
			continue
		}
		if f[0] == "UDP" || strings.HasSuffix(f[2], ":0") {
			t.Log("open:", f[0], f[1])
			found = found || f[1] == addr
			if !strings.HasPrefix(f[1], "127.0.0.1:") {
				t.Errorf("open to more than this PC: %s %s", f[0], f[1])
			}
		}
	}
	if !found {
		t.Error("the proxy's port was not in the list")
	}
}

// viewERP is the ERP's side of one view after another.
type viewERP struct {
	mu        sync.Mutex
	view      string
	state     string
	challenge string
	answers   []string
}

const viewSecret = "abababababababababababababababababababababababababababababababab"

func (e *viewERP) taken(view string) {
	e.mu.Lock()
	defer e.mu.Unlock()
	e.view, e.state = view, "taken"
}

func (e *viewERP) said() string {
	e.mu.Lock()
	defer e.mu.Unlock()
	return strings.Join(e.answers, ", ")
}

func (e *viewERP) answer(w http.ResponseWriter, r *http.Request, site string, known []string) {
	e.mu.Lock()
	defer e.mu.Unlock()
	var q map[string]string
	if json.NewDecoder(r.Body).Decode(&q) != nil {
		w.WriteHeader(400)
		return
	}
	lines := []string{"wc-support-view-v1", site, q["machine_key"], q["name"], q["view"]}
	want := 4
	if r.URL.Path == answerMethod {
		lines, want = append(lines, q["challenge"], q["answer"]), 6
		lines[0] = "wc-support-answer-v1"
	} else if r.URL.Path != viewMethod {
		w.WriteHeader(404)
		return
	}
	if len(q) != want || len(known) != 1 || q["view"] != e.view || !verified(known[0], strings.Join(lines, "\n"), q["signature"]) {
		io.WriteString(w, `{"message":{"ok":false,"code":"bad_proof"}}`)
		return
	}
	if r.URL.Path == answerMethod {
		if q["challenge"] != e.challenge {
			io.WriteString(w, `{"message":{"ok":false,"code":"bad_proof"}}`)
			return
		}
		e.challenge = ""
		e.answers = append(e.answers, q["answer"])
		if e.state = "ended"; q["answer"] == "allow" {
			e.state = "allowed"
		}
		io.WriteString(w, `{"message":{"ok":true}}`)
		return
	}
	e.challenge = randomHex(32)
	reply, _ := json.Marshal(map[string]any{"message": map[string]any{"ok": true, "allowed": e.state != "ended", "state": e.state, "helper": "Priya",
		"secret_sha256": sha256Hex([]byte(viewSecret)), "challenge": e.challenge, "seconds": 3600, "answer_seconds": 20, "reason": ""}})
	w.Write(reply)
}

// supportOverTheNetwork: the running program asks the ERP and the person before the relay gets a byte, and hears the relay only.
// No real window: what a helper sees is tested in support/.
func supportOverTheNetwork(t *testing.T, c *child, control *testcontrol.Server, relay *tsnet.Server, record string, erp *viewERP) {
	me := ""
	for _, n := range control.AllNodes() {
		if n.Hostinfo.Hostname() == hostname() {
			me = n.Addresses[0].Addr().String()
		}
	}
	view := strings.Repeat("c", 32)
	dial := func() net.Conn {
		t.Helper()
		conn, err := relay.Dial(t.Context(), "tcp", net.JoinHostPort(me, strconv.Itoa(support.Port)))
		if err != nil {
			t.Fatal(err)
		}
		conn.SetDeadline(time.Now().Add(30 * time.Second))
		io.WriteString(conn, "support-v1 "+view+" "+viewSecret+"\n")
		return conn
	}
	nothing := func(what string, conn net.Conn) {
		t.Helper()
		if b, _ := io.ReadAll(conn); len(b) != 0 {
			t.Fatalf("%s got %q", what, b)
		}
	}
	ended := func(want string) {
		t.Helper()
		if m := c.next(t, "support_ended", ""); m["id"] != view || m["reason"] != want {
			t.Fatal(m)
		}
	}
	c.say(`{"t":"window","hwnd":"1","visible":true}`)
	open := `{"t":"support_open","id":"` + view + `"}`
	c.say(open) // the page says so, the ERP does not
	ended("lost")
	nothing("a thin client", dial())
	for _, n := range control.AllNodes() {
		if n.Hostinfo.Hostname() != hostname() {
			n.Tags = []string{support.RelayTag}
			control.UpdateNode(n)
		}
	}
	time.Sleep(time.Second) // until the node has heard of it
	nothing("the relay with nothing open", dial())
	if b, _ := os.ReadFile(record); !strings.Contains(string(b), "refused: not the relay") {
		t.Fatalf("the record: %q", b)
	}
	erp.taken(view)
	c.say(open)
	if m := c.next(t, "support_ask", ""); m["id"] != view || m["name"] != "Priya" {
		t.Fatal(m)
	}
	nothing("the relay before Allow", dial())
	c.say(`{"t":"support_answer","id":"` + view + `","allow":false}`)
	ended("declined")
	erp.taken(view)
	c.say(open)
	c.next(t, "support_ask", "")
	c.say(`{"t":"support_answer","allow":true}`) // for no question
	c.say(`{"t":"support_answer","id":"` + view + `","allow":true}`)
	c.next(t, "support_started", "")
	conn := dial()
	conn.SetReadDeadline(time.Now().Add(time.Second))
	var late net.Error
	if n, err := conn.Read(make([]byte, 1)); n != 0 || !errors.As(err, &late) || !late.Timeout() {
		t.Fatal("something was sent before the bar was shown:", n, err)
	}
	conn.SetDeadline(time.Now().Add(30 * time.Second))
	c.say(`{"t":"support_bar","id":"` + view + `","shown":true}`)
	hello := make([]byte, 12)
	if _, err := io.ReadFull(conn, hello); err != nil || !strings.HasPrefix(string(hello), "RFB 003.") {
		t.Fatalf("after Allow: %q %v", hello, err)
	}
	c.say(`{"t":"support_cover","seq":3,"all":false,"boxes":[]}`)
	if m := c.next(t, "support_cover_ok", ""); m["seq"] != 3.0 {
		t.Fatal(m)
	}
	c.say(`{"t":"signed_out","call_password":"` + testCallPassword + `"}`)
	ended("signed_out")
	io.ReadAll(conn)
	if got := erp.said(); got != "decline, allow, ended:signed_out" {
		t.Fatal(got)
	}
	until(t, "the record", func() bool {
		b, _ := os.ReadFile(record)
		return strings.Contains(string(b), `"declined"`) && strings.Contains(string(b), `"accept"`) && strings.Contains(string(b), "session over (signed_out)")
	})
}

func TestSupportRecordIsLimited(t *testing.T) {
	r := &supportRecord{path: filepath.Join(t.TempDir(), supportRecordFile)}
	for i := range supportRecordLines + 5 {
		r.add(support.Entry{Answer: strconv.Itoa(i)})
	}
	b, _ := os.ReadFile(r.path)
	lines := strings.Split(strings.TrimSuffix(string(b), "\n"), "\n")
	if len(lines) != supportRecordLines || !strings.Contains(lines[0], `"answer":"5"`) || !strings.Contains(lines[len(lines)-1], `"answer":"1004"`) {
		t.Fatal(len(lines), lines[0], lines[len(lines)-1])
	}
}

// A device that may not look calls again and again: one line a minute, and it never pushes out who did look.
func TestRefusedCallersDoNotFillTheSupportRecord(t *testing.T) {
	r := &supportRecord{path: filepath.Join(t.TempDir(), supportRecordFile)}
	now := time.Now()
	r.add(support.Entry{Time: now, Address: "100.64.0.1", Answer: "accept"})
	for i := range 50 {
		r.add(support.Entry{Time: now.Add(time.Duration(i) * time.Second), Address: "100.64.0.9", Answer: "refused: not on the list"})
	}
	if b, _ := os.ReadFile(r.path); strings.Count(string(b), "refused") != 1 {
		t.Fatal(strings.Count(string(b), "refused"), "lines")
	}
	for i := range supportRecordLines + 5 {
		r.add(support.Entry{Time: now, Address: "a" + strconv.Itoa(i), Answer: "refused: busy"})
	}
	b, _ := os.ReadFile(r.path)
	if n := strings.Count(string(b), "\n"); n != supportRecordLines || !strings.Contains(string(b), `"answer":"accept"`) {
		t.Fatal(n, "lines; the viewing still there:", strings.Contains(string(b), `"answer":"accept"`))
	}
}

// slow is an app that does not read.
type slow struct{ gate chan struct{} }

func (s slow) Write(b []byte) (int, error) { <-s.gate; return len(b), nil }

func TestSendNeverWaits(t *testing.T) {
	s := slow{make(chan struct{})}
	defer close(s.gate)
	a, start := newApp(s), time.Now()
	for range 10000 {
		a.state(stateStarting, "")
	}
	if d := time.Since(start); d > 2*time.Second {
		t.Fatal(d)
	}
}

func TestEndsWhenStdinClosesWhileStarting(t *testing.T) {
	silent, err := net.Listen("tcp", "127.0.0.1:0") // a control server that never answers
	if err != nil {
		t.Fatal(err)
	}
	defer silent.Close()
	c := startChild(t, asLine(t, config{T: "config", V: 1, ProxyPassword: testPassword, HelperToken: testToken, ControlURL: "http://" + silent.Addr().String(),
		ApprovalURL: "http://" + silent.Addr().String(), StateDir: filepath.Join(t.TempDir(), "node"), Hosts: []string{"a.example.test:443=100.100.0.5:443"}}))
	time.Sleep(3 * time.Second)
	c.stdin.Close()
	if code, last := c.ended(t, 10*time.Second); code != 0 || last["t"] != "ports" {
		t.Fatal(code, last)
	}
}

func TestBadInput(t *testing.T) {
	base, _ := localAppData()
	good := config{T: "config", V: 1, ProxyPassword: testPassword, HelperToken: testToken, ControlURL: "https://control.example.test", ApprovalURL: "https://erp.example.test/x",
		StateDir: filepath.Join(base, "wc-node-test-never-made"), Hosts: []string{"a.example.test:443=100.100.0.5:443"}}
	change := func(f func(*config)) string { in := good; f(&in); return asLine(t, in) }
	for what, line := range map[string]string{
		"not JSON":              "secret-looking-text",
		"an unknown field":      strings.Replace(asLine(t, good), "{", `{"auth_key":"secret-looking-text",`, 1),
		"another message":       change(func(i *config) { i.T = "window" }),
		"another version":       change(func(i *config) { i.V = 2 }),
		"short password":        change(func(i *config) { i.ProxyPassword = "short" }),
		"short token":           change(func(i *config) { i.HelperToken = "short" }),
		"no control server":     change(func(i *config) { i.ControlURL = "" }),
		"control server http":   change(func(i *config) { i.ControlURL = "http://control.example.test" }),
		"the vendor's server":   change(func(i *config) { i.ControlURL = "https://controlplane.tailscale.com" }),
		"approval http":         change(func(i *config) { i.ApprovalURL = "http://erp.example.test/x" }),
		"no hosts":              change(func(i *config) { i.Hosts = nil }),
		"relative folder":       change(func(i *config) { i.StateDir = "node" }),
		"folder elsewhere":      change(func(i *config) { i.StateDir = `C:\wc-node-test-never-made` }),
		"folder climbing out":   change(func(i *config) { i.StateDir = base + `\..\x` }),
		"local app data itself": change(func(i *config) { i.StateDir = base }),
		"too long":              strings.Repeat("x", maxInput+1),
		"calls, no password":    change(func(i *config) { i.CallServer = "100.64.0.5:7882" }),
		"calls, no server":      change(func(i *config) { i.CallPassword = testCallPassword }),
		"calls, short password": change(func(i *config) { i.CallServer, i.CallPassword = "100.64.0.5:7882", "short" }),
		"calls to the internet": change(func(i *config) { i.CallServer, i.CallPassword = "8.8.8.8:7882", testCallPassword }),
	} {
		var out, errOut bytes.Buffer
		const failed = `{"t":"state","state":"failed","code":"bad_config"}` + "\n"
		if code := run(strings.NewReader(line+"\n"), &out, &errOut, checks{checkControlURL, checkHTTPS, noChip{}}); code != 1 || out.String() != failed || errOut.String() != "wc-node: bad_config\n" {
			t.Errorf("%s: %d %q %q", what, code, out.String(), errOut.String())
		}
	}
	if _, _, desk, err := readConfig([]byte(asLine(t, good)), checks{checkControlURL, checkHTTPS, noChip{}}); err != nil || desk != "https://erp.example.test" {
		t.Error("a good line:", desk, err)
	}
	if _, err := os.Stat(good.StateDir); err == nil {
		t.Error("a refused start made the folder")
	}
}

type fakeSupport struct{ said []string }

func (f *fakeSupport) Close() {}

func (f *fakeSupport) Window(h uintptr, visible bool) {
	f.said = append(f.said, "window "+strconv.Itoa(int(h))+" "+strconv.FormatBool(visible))
}
func (f *fakeSupport) Answer(id string, allow bool) {
	f.said = append(f.said, "answer "+id+" "+strconv.FormatBool(allow))
}
func (f *fakeSupport) Bar(id string, shown bool) {
	f.said = append(f.said, "bar "+id+" "+strconv.FormatBool(shown))
}
func (f *fakeSupport) End(id string)  { f.said = append(f.said, "end "+id) }
func (f *fakeSupport) SignedOut()     { f.said = append(f.said, "signed out") }
func (f *fakeSupport) Open(id string) { f.said = append(f.said, "open "+id) }
func (f *fakeSupport) PageGone()      { f.said = append(f.said, "page gone") }
func (f *fakeSupport) Cover(seq int64, all bool, boxes [][4]int) {
	f.said = append(f.said, fmt.Sprint("cover ", seq, all, boxes))
}

func TestSupportGetsItsMessages(t *testing.T) {
	f := &fakeSupport{}
	a := &app{support: f}
	for _, line := range []string{`{"t":"window","hwnd":"1234","visible":true}`, `{"t":"window","hwnd":"x","visible":true}`, `{"t":"support_answer","id":"a","allow":true}`,
		`{"t":"support_answer","id":"b"}`, `{"t":"support_bar","id":"a","shown":true}`, `{"t":"support_bar","id":"a"}`, `{"t":"support_end","id":"a"}`, `{"t":"support_open","id":"a"}`, `{"t":"support_close"}`, `{"t":"signed_out"}`, `{"t":"support_answer","id":5,"allow":true}`} {
		a.line([]byte(line))
	}
	if got := strings.Join(f.said, ", "); got != "window 1234 true, window 0 false, answer a true, answer b false, bar a true, bar a false, end a, open a, page gone, signed out" {
		t.Error(got)
	}
}

// A cover that is not understood covers everything, it is never read as fewer boxes.
func TestCoverIsReadStrictly(t *testing.T) {
	for line, want := range map[string]string{
		`"seq":1,"all":true`: "1 true []", `"seq":1,"all":false,"boxes":[]`: "1 false []", `"seq":1,"all":false,"boxes":[[1,-2,3,4],[5,6,7,8]]`: "1 false [[1 -2 3 4] [5 6 7 8]]",
		`"seq":1`: "1 true []", `"seq":1,"boxes":[[1,2,3,4]]`: "1 true", `"seq":1,"all":false,"boxes":[[1,2,3]]`: "1 true", `"seq":1,"all":false,"boxes":[[1,2,3,4,5]]`: "1 true",
		`"seq":1,"all":false,"boxes":[[1.5,2,3,4]]`: "1 true", `"seq":1,"all":false,"boxes":"none"`: "1 true", `"seq":1,"all":"no","boxes":[]`: "1 true", `"seq":1,"all":false,"boxes":[null]`: "1 true",
	} {
		f := &fakeSupport{}
		(&app{support: f}).line([]byte(`{"t":"support_cover",` + line + `}`))
		if got := strings.Join(f.said, ", "); !strings.HasPrefix(got, "cover "+want) {
			t.Errorf("%s: %q, want %q", line, got, want)
		}
	}
}

func TestStates(t *testing.T) {
	for _, x := range []struct {
		backend, url string
		online       bool
		was          string
		state, code  string
	}{
		{"NoState", "", false, "starting", "starting", ""},
		{"NeedsLogin", "https://control.example.test/register/hskey-authreq-LAzpnEyHxUd6DONgq7bDVkLW", false, "starting", "needs_approval", "LAzpnEyHxUd6DONgq7bDVkLW"},
		{"NeedsLogin", "https://control.example.test/register/LAzpnEyHxUd6DONgq7bDVkLW", false, "connected", "needs_approval", "LAzpnEyHxUd6DONgq7bDVkLW"},
		{"NeedsLogin", "", false, "connected", "", ""},
		{"NeedsLogin", "https://control.example.test/register/<b>", false, "starting", "", ""},
		{"Starting", "", false, "needs_approval", "", ""},
		{"Running", "", true, "needs_approval", "connected", ""},
		{"Running", "", false, "connected", "lost", ""},
		{"Running", "", false, "lost", "lost", ""},
	} {
		st := &ipnstate.Status{BackendState: x.backend, AuthURL: x.url, Self: &ipnstate.PeerStatus{Online: x.online}}
		if state, code := stateOf(st, x.was); state != x.state || code != x.code {
			t.Errorf("%+v: %q %q", x, state, code)
		}
	}
}

func TestSealedState(t *testing.T) {
	dir := t.TempDir()
	s, err := openSealed(dir, nodeFile)
	if err != nil || len(s.m) != 0 {
		t.Fatal(err)
	}
	if err := s.WriteState("k", []byte("value-in-clear")); err != nil {
		t.Fatal(err)
	}
	raw, _ := os.ReadFile(s.path)
	if bytes.Contains(raw, []byte("value-in-clear")) || bytes.Contains(raw, []byte("dmFsdWUtaW4tY2xlYXI")) {
		t.Fatal("kept in clear")
	}
	again, err := openSealed(dir, nodeFile)
	if err != nil {
		t.Fatal(err)
	}
	if b, err := again.ReadState("k"); err != nil || string(b) != "value-in-clear" {
		t.Fatalf("%q %v", b, err)
	}
	if _, err := again.ReadState("other"); err != ipn.ErrStateNotExist {
		t.Fatal(err)
	}
	raw[len(raw)/2] ^= 1
	os.WriteFile(s.path, raw, 0600)
	if _, err := openSealed(dir, nodeFile); err != errState {
		t.Fatal("a damaged file was accepted:", err)
	}
	if h := hostname(); h != hostname() || !strings.HasPrefix(h, "wc-") || len(h) != 11 {
		t.Fatal(h)
	}
}

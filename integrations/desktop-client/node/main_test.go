package main

// The whole program as the shell runs it: a real child process (this test binary started again), its pipes, and
// tailscale's own in-process test control server and relay. Everything listens on 127.0.0.1 only: the nodes are told
// to open no UDP port, so Windows' firewall has nothing to ask.

import (
	"bufio"
	"bytes"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"tailscale.com/derp/derpserver"
	"tailscale.com/envknob"
	"tailscale.com/ipn"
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
		os.Exit(run(os.Stdin, os.Stdout, os.Stderr, func(string) error { return nil })) // the test control server is http
	}
	os.Exit(m.Run())
}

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
	control.HTTPTestServer = httptest.NewServer(control)
	t.Cleanup(func() { control.HTTPTestServer.CloseClientConnections(); control.HTTPTestServer.Close() })
	return control
}

type child struct {
	cmd    *exec.Cmd
	stdin  io.WriteCloser
	stdout *bufio.Reader
	stderr bytes.Buffer
}

func startChild(t *testing.T, line string) *child {
	t.Helper()
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	c := &child{cmd: exec.Command(exe)}
	c.cmd.Env = append(os.Environ(), childMark+"=1")
	c.cmd.Stderr = &c.stderr
	c.stdin, _ = c.cmd.StdinPipe()
	out, _ := c.cmd.StdoutPipe()
	c.stdout = bufio.NewReader(out)
	if err := c.cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { c.cmd.Process.Kill(); c.cmd.Wait() })
	io.WriteString(c.stdin, line+"\n")
	return c
}

// port reads the one line on stdout.
func (c *child) port(t *testing.T) string {
	t.Helper()
	line, err := c.stdout.ReadString('\n')
	if err != nil {
		c.cmd.Wait()
		t.Fatalf("no port: %v, stderr %q", err, c.stderr.String())
	}
	var out struct{ Port int }
	if err := json.Unmarshal([]byte(line), &out); err != nil || out.Port == 0 {
		t.Fatalf("not the port line: %q", line)
	}
	return net.JoinHostPort("127.0.0.1", strconv.Itoa(out.Port))
}

// ended waits for the process and gives its exit status and the rest of its stdout.
func (c *child) ended(t *testing.T, within time.Duration) (int, string) {
	t.Helper()
	timer := time.AfterFunc(within, func() { c.cmd.Process.Kill() })
	rest, _ := io.ReadAll(c.stdout)
	c.cmd.Wait()
	if !timer.Stop() {
		t.Fatalf("still running after %v", within)
	}
	return c.cmd.ProcessState.ExitCode(), string(rest)
}

func asLine(t *testing.T, in input) string {
	t.Helper()
	b, err := json.Marshal(in)
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

func TestEndToEnd(t *testing.T) {
	control := startControl(t)
	const authKey = "made-up-one-time-key"

	// The "ERP": a made-up server node on the private network.
	server := &tsnet.Server{Dir: t.TempDir(), Store: new(mem.Store), Ephemeral: true, Hostname: "test-server", ControlURL: control.HTTPTestServer.URL, UserLogf: quiet, Logf: quiet}
	// Not waited for: without a UDP socket (TestMain) the library's Close does not return. wc-node has closeWait for that.
	defer func() { go server.Close() }()
	st, err := server.Up(t.Context())
	if err != nil {
		t.Fatal("server node:", err)
	}
	ln, err := server.Listen("tcp", ":443")
	if err != nil {
		t.Fatal(err)
	}
	from := make(chan string, 9)
	go http.Serve(ln, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		from <- r.RemoteAddr
		io.WriteString(w, "wc-ok")
	}))
	control.RequireAuthKey = authKey

	dir := filepath.Join(t.TempDir(), "node")
	in := input{ProxyPassword: testPassword, ControlURL: control.HTTPTestServer.URL, StateDir: dir, Hosts: []string{
		"erp.example.test:443=" + st.TailscaleIPs[0].String() + ":443",
		"gone.example.test:443=100.127.255.250:443", // an address no peer has: never tried over the PC's own network
	}}

	// Not enrolled and no key.
	c := startChild(t, asLine(t, in))
	if code, out := c.ended(t, 20*time.Second); code != 1 || out != "" || c.stderr.String() != "wc-node: needs_key\n" {
		t.Fatalf("no key: %d %q %q", code, out, c.stderr.String())
	}
	// A key the control server refuses.
	in.AuthKey = "another-made-up-key"
	c = startChild(t, asLine(t, in))
	if code, out := c.ended(t, 90*time.Second); code != 1 || out != "" || c.stderr.String() != "wc-node: needs_key\n" {
		t.Fatalf("refused key: %d %q %q", code, out, c.stderr.String())
	}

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

	// First enrolment.
	in.AuthKey = authKey
	c = startChild(t, asLine(t, in))
	addr := c.port(t)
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

	// A second one on the same state folder.
	twin := startChild(t, asLine(t, in))
	if code, _ := twin.ended(t, 20*time.Second); code != 1 || twin.stderr.String() != "wc-node: already_running\n" {
		t.Fatalf("a second one: %d %q", code, twin.stderr.String())
	}

	// The shell ends: stdin closes, the node ends by itself.
	c.stdin.Close()
	code, rest := c.ended(t, 10*time.Second)
	if code != 0 || rest != "" || c.stderr.String() != "" {
		t.Fatalf("after stdin closed: %d %q %q", code, rest, c.stderr.String())
	}
	if conn, err := net.Dial("tcp", addr); err == nil {
		conn.Close()
		t.Fatal("the port still answers")
	}

	// The next start: the kept state, no key.
	control.RequireAuthKey = ""
	in.AuthKey = ""
	c = startChild(t, asLine(t, in))
	through(c.port(t))
	if n := control.NumNodes(); n != 2 {
		t.Fatal("a new node instead of the kept one:", n)
	}
	c.stdin.Close()
	if code, _ := c.ended(t, 10*time.Second); code != 0 {
		t.Fatal("after stdin closed:", code)
	}

	// What is left on the disk: the sealed file, and no key or password readable anywhere.
	filepath.Walk(dir, func(path string, info os.FileInfo, err error) error {
		if err != nil || info.IsDir() {
			return err
		}
		b, _ := os.ReadFile(path)
		t.Logf("left: %s, %d bytes", info.Name(), len(b))
		for _, s := range []string{authKey, testPassword, "privkey:", "PrivateNodeKey"} {
			if bytes.Contains(b, []byte(s)) {
				t.Errorf("%s holds %q in clear", info.Name(), s)
			}
		}
		return nil
	})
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

func TestEndsWhenStdinClosesWhileJoining(t *testing.T) {
	silent, err := net.Listen("tcp", "127.0.0.1:0") // a control server that never answers
	if err != nil {
		t.Fatal(err)
	}
	defer silent.Close()
	c := startChild(t, asLine(t, input{ProxyPassword: testPassword, ControlURL: "http://" + silent.Addr().String(), AuthKey: "k", StateDir: filepath.Join(t.TempDir(), "node"), Hosts: []string{"a.example.test:443=100.100.0.5:443"}}))
	time.Sleep(2 * time.Second)
	c.stdin.Close()
	if code, out := c.ended(t, 10*time.Second); code != 0 || out != "" {
		t.Fatal(code, out)
	}
}

func TestBadInput(t *testing.T) {
	base, _ := localAppData()
	good := input{ProxyPassword: testPassword, ControlURL: "https://control.example.test", StateDir: filepath.Join(base, "wc-node-test-never-made"), Hosts: []string{"a.example.test:443=100.100.0.5:443"}}
	change := func(f func(*input)) string { in := good; f(&in); return asLine(t, in) }
	for what, line := range map[string]string{
		"not JSON":              "secret-looking-text",
		"an unknown field":      `{"password": "secret-looking-text"}`,
		"short password":        change(func(i *input) { i.ProxyPassword = "short" }),
		"no control server":     change(func(i *input) { i.ControlURL = "" }),
		"control server http":   change(func(i *input) { i.ControlURL = "http://control.example.test" }),
		"the vendor's server":   change(func(i *input) { i.ControlURL = "https://controlplane.tailscale.com" }),
		"no hosts":              change(func(i *input) { i.Hosts = nil }),
		"relative folder":       change(func(i *input) { i.StateDir = "node" }),
		"folder elsewhere":      change(func(i *input) { i.StateDir = `C:\wc-node-test-never-made` }),
		"folder climbing out":   change(func(i *input) { i.StateDir = base + `\..\x` }),
		"local app data itself": change(func(i *input) { i.StateDir = base }),
		"too long":              strings.Repeat("x", maxInput+1),
	} {
		var out, errOut bytes.Buffer
		if code := run(strings.NewReader(line+"\n"), &out, &errOut, checkControlURL); code != 1 || out.Len() != 0 || errOut.String() != "wc-node: bad_config\n" {
			t.Errorf("%s: %d %q %q", what, code, out.String(), errOut.String())
		}
	}
	if _, err := os.Stat(good.StateDir); err == nil {
		t.Error("a refused start made the folder")
	}
}

func TestSealedState(t *testing.T) {
	dir := t.TempDir()
	s, err := openSealed(dir)
	if err != nil || !s.empty() {
		t.Fatal(err)
	}
	if err := s.WriteState("k", []byte("value-in-clear")); err != nil {
		t.Fatal(err)
	}
	raw, _ := os.ReadFile(s.path)
	if bytes.Contains(raw, []byte("value-in-clear")) || bytes.Contains(raw, []byte("dmFsdWUtaW4tY2xlYXI")) {
		t.Fatal("kept in clear")
	}
	again, err := openSealed(dir)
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
	if _, err := openSealed(dir); err != errState {
		t.Fatal("a damaged file was accepted:", err)
	}
	if h := hostname(); h != hostname() || !strings.HasPrefix(h, "wc-") || len(h) != 11 {
		t.Fatal(h)
	}
}

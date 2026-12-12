package pn

// Runs without a control server: the proxy's rules against a pretend private network (net.Pipe).

import (
	"context"
	"io"
	"net"
	"strings"
	"testing"
	"time"
)

func pretendNode(t *testing.T, dialed *[]string) *Node { return pretendNodeDialing(t, dialed, nil) }

// pretendNodeDialing: dial, when given, is the pretend private network (set before the proxy serves: no data race).
func pretendNodeDialing(t *testing.T, dialed *[]string, dial func(ctx context.Context, network, address string) (net.Conn, error)) *Node {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	n := &Node{Port: ln.Addr().(*net.TCPAddr).Port, Secret: "made-up-secret", ln: ln}
	n.dial = func(_ context.Context, network, address string) (net.Conn, error) {
		*dialed = append(*dialed, network+" "+address)
		mine, theirs := net.Pipe()
		go func() {
			buf := make([]byte, 512)
			theirs.Read(buf)
			io.WriteString(theirs, "HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\npn-ok")
			theirs.Close()
		}()
		return mine, nil
	}
	if dial != nil {
		n.dial = dial
	}
	go n.serve("erp.example.test:443", "100.100.0.5:443")
	t.Cleanup(func() { n.Close() })
	return n
}

func TestProxyRules(t *testing.T) {
	var dialed []string
	n := pretendNode(t, &dialed)
	cases := []struct {
		target, auth, method string
		want                 int
	}{
		{"erp.example.test:443", "", "CONNECT", 407},
		{"erp.example.test:443", user + ":wrong", "CONNECT", 407},
		{"erp.example.test:443", "other:" + n.Secret, "CONNECT", 407},
		{"other.example.test:443", user + ":" + n.Secret, "CONNECT", 403},
		{"erp.example.test:80", user + ":" + n.Secret, "CONNECT", 403},
		{"http://erp.example.test/", user + ":" + n.Secret, "GET", 405},
	}
	for _, c := range cases {
		code, conn := connect(t, n, c.target, c.auth, c.method)
		conn.Close()
		if code != c.want {
			t.Errorf("%s %s with %q: %d, want %d", c.method, c.target, c.auth, code, c.want)
		}
	}
	if len(dialed) != 0 {
		t.Fatal("a refused request reached the private network:", dialed)
	}
	code, conn := connect(t, n, "erp.example.test:443", user+":"+n.Secret, "CONNECT")
	if code != 200 {
		t.Fatal("the one name:", code)
	}
	defer conn.Close()
	conn.SetDeadline(time.Now().Add(5 * time.Second))
	io.WriteString(conn, "GET / HTTP/1.1\r\nHost: erp.example.test\r\n\r\n")
	body, _ := io.ReadAll(conn)
	if !strings.HasSuffix(string(body), "pn-ok") {
		t.Fatalf("through the tunnel: %q", body)
	}
	if len(dialed) != 1 || dialed[0] != "tcp 100.100.0.5:443" {
		t.Fatal("dialed:", dialed)
	}
}

func TestStartRefusesBeforeAnythingRuns(t *testing.T) {
	store := &memStore{m: map[string][]byte{}}
	for _, control := range []string{"", "http://127.0.0.1:18080", "http://control.example.test", "https://", "https://controlplane.tailscale.com", "https://login.tailscale.com", "https://x.tailscale.io"} {
		// Refused by the config check itself ("pn: ..."), before tsnet starts or anything is dialed.
		if _, err := Start(&Config{Dir: t.TempDir(), ControlURL: control, Hostname: "test-phone", Host: "a:443", Target: "b:443"}, store); err == nil || !strings.HasPrefix(err.Error(), "pn: ") {
			t.Errorf("not refused by the check: %q (%v)", control, err)
		}
	}
	if len(store.m) != 0 {
		t.Fatal("something was written")
	}
}

// The proxy's time limits (cleanup 3.60 c), shortened for the test: a slow header and an idle connection are closed,
// a tunnel that does not open is answered 502, and an open tunnel has no time limit of its own.
func TestProxyTimeLimits(t *testing.T) {
	h, i, d := headerWait, idleWait, dialWait
	t.Cleanup(func() { headerWait, idleWait, dialWait = h, i, d }) // runs after the node's own cleanup
	headerWait, idleWait, dialWait = 200*time.Millisecond, 300*time.Millisecond, 200*time.Millisecond
	var dialed []string
	n := pretendNode(t, &dialed)
	closedWithin := func(what string, c net.Conn, limit time.Duration) {
		t.Helper()
		start := time.Now()
		c.SetReadDeadline(time.Now().Add(5 * time.Second))
		_, err := io.Copy(io.Discard, c)
		if took := time.Since(start); err != nil || took > limit {
			t.Errorf("%s: not closed by the proxy within %v (took %v, %v)", what, limit, took, err)
		}
	}
	slow, err := net.Dial("tcp", n.ln.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer slow.Close()
	io.WriteString(slow, "CONNECT erp.example.test:443 HTTP/1.1\r\n") // the header never ends
	closedWithin("a slow header", slow, 2*time.Second)

	code, idle := connect(t, n, "erp.example.test:443", "", "CONNECT") // 407, then nothing more is sent
	defer idle.Close()
	if code != 407 {
		t.Fatal("no password:", code)
	}
	closedWithin("an idle connection", idle, 2*time.Second)

	// A private network that never answers: the CONNECT is answered 502 once dialWait has passed.
	never := pretendNodeDialing(t, &dialed, func(ctx context.Context, _, _ string) (net.Conn, error) { <-ctx.Done(); return nil, ctx.Err() })
	start := time.Now()
	code, stuck := connect(t, never, "erp.example.test:443", user+":"+never.Secret, "CONNECT")
	stuck.Close()
	if took := time.Since(start); code != 502 || took < dialWait || took > 2*time.Second {
		t.Fatalf("a tunnel that does not open: %d after %v", code, took)
	}
	if len(dialed) != 0 {
		t.Fatal("dialed:", dialed)
	}
}

// An open tunnel outlives every time limit of the proxy.
func TestOpenTunnelHasNoTimeLimit(t *testing.T) {
	h, i := headerWait, idleWait
	t.Cleanup(func() { headerWait, idleWait = h, i })
	headerWait, idleWait = 200*time.Millisecond, 300*time.Millisecond
	var dialed []string
	n := pretendNode(t, &dialed)
	code, conn := connect(t, n, "erp.example.test:443", user+":"+n.Secret, "CONNECT")
	if code != 200 {
		t.Fatal("tunnel:", code)
	}
	defer conn.Close()
	time.Sleep(800 * time.Millisecond) // past both limits
	conn.SetDeadline(time.Now().Add(5 * time.Second))
	io.WriteString(conn, "GET / HTTP/1.1\r\nHost: erp.example.test\r\n\r\n")
	body, _ := io.ReadAll(conn)
	if !strings.HasSuffix(string(body), "pn-ok") {
		t.Fatalf("through the tunnel after the limits: %q", body)
	}
}

func TestStartRefusesAnEmptyName(t *testing.T) {
	store := &memStore{m: map[string][]byte{}}
	_, err := Start(&Config{Dir: t.TempDir(), ControlURL: "https://control.example.test", Host: "a:443", Target: "b:443"}, store)
	if err == nil || err.Error() != "pn: incomplete config" {
		t.Fatal("an empty Hostname was not refused by the check:", err)
	}
	if len(store.m) != 0 {
		t.Fatal("something was written")
	}
}

func TestParseInterfaces(t *testing.T) {
	got, err := parseInterfaces("lo 1 65536 true true false false | 127.0.0.1/8 ::1/128\nwlan0 30 1500 true false false true | 192.0.2.5/24 2001:db8::5/64\nrmnet0 12 1500 false false true false |\n")
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != 3 {
		t.Fatal(got)
	}
	w := got[1]
	if w.Name != "wlan0" || w.Index != 30 || w.MTU != 1500 || w.Flags&net.FlagUp == 0 || w.Flags&net.FlagMulticast == 0 || w.IsLoopback() {
		t.Fatalf("wlan0: %+v", w.Interface)
	}
	addrs, err := w.Addrs()
	if err != nil || len(addrs) != 2 || addrs[0].String() != "192.0.2.5/24" || addrs[1].String() != "2001:db8::5/64" {
		t.Fatal("wlan0 addresses:", addrs, err)
	}
	if !got[0].IsLoopback() || got[2].IsUp() || got[2].Flags&net.FlagPointToPoint == 0 {
		t.Fatal("flags:", got[0].Flags, got[2].Flags)
	}
	if a, err := got[2].Addrs(); err != nil || a == nil || len(a) != 0 {
		t.Fatal("no addresses must be an empty list, never a question to the kernel:", a, err)
	}
	for _, bad := range []string{"wlan0 30 1500 true false false true", "wlan0 x 1500 true false false true |", "wlan0 30 1500 yes false false true |", "wlan0 30 1500 true false false true | 192.0.2.5", "wlan0 30 1500 true false false | 192.0.2.5/24", "wlan0 30 1500 true false false true | fe80::1%wlan0/64"} {
		if _, err := parseInterfaces(bad); err == nil {
			t.Errorf("accepted: %q", bad)
		}
	}
	if got, err := parseInterfaces(""); err != nil || len(got) != 0 {
		t.Fatal("empty list:", got, err)
	}
}

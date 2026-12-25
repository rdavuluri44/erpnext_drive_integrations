package main

// The proxy's rules against a pretend private network (net.Pipe): no control server, nothing leaves the process.

import (
	"bufio"
	"context"
	"encoding/base64"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"sync"
	"testing"
	"time"
)

const testPassword = "made-up-password-0123456789abcdef"

// pretend serves the proxy; dialed lists what reached the private network, seen the request headers that did.
type pretend struct {
	addr   string
	mu     sync.Mutex
	dialed []string
	seen   http.Header
	door   *door
}

func newPretend(t *testing.T, dial dialFunc) *pretend { return newPretendWith(t, dial, proxyPlaces) }

func newPretendWith(t *testing.T, dial dialFunc, places int) *pretend {
	t.Helper()
	p := &pretend{}
	if dial == nil {
		dial = func(_ context.Context, address string) (net.Conn, error) {
			p.mu.Lock()
			p.dialed = append(p.dialed, address)
			p.mu.Unlock()
			mine, theirs := net.Pipe()
			go func() {
				defer theirs.Close()
				r, err := http.ReadRequest(bufio.NewReader(theirs))
				if err != nil {
					return
				}
				p.mu.Lock()
				p.seen = r.Header
				p.mu.Unlock()
				io.WriteString(theirs, "HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nwc-ok")
			}()
			return mine, nil
		}
	}
	hosts, err := parseHosts([]string{"erp.example.test:443=100.100.0.5:443", "plain.example.test:80=100.100.0.5:8080"})
	if err != nil {
		t.Fatal(err)
	}
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	p.addr = ln.Addr().String()
	srv := newProxy(testPassword, hosts, dial)
	p.door = newDoor(ln, places, 0)
	go srv.Serve(p.door)
	t.Cleanup(func() { srv.Close() })
	return p
}

// ask sends one proxy request and gives the answer's status and the connection after it.
func ask(t *testing.T, addr, method, target, auth, extra string) (int, *bufio.Reader, net.Conn) {
	t.Helper()
	c, err := net.Dial("tcp", addr)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { c.Close() })
	c.SetDeadline(time.Now().Add(30 * time.Second))
	host, _, _ := strings.Cut(strings.TrimPrefix(target, "http://"), "/")
	req := fmt.Sprintf("%s %s HTTP/1.1\r\nHost: %s\r\n", method, target, host)
	if auth != "" {
		req += "Proxy-Authorization: Basic " + base64.StdEncoding.EncodeToString([]byte(auth)) + "\r\n"
	}
	io.WriteString(c, req+"\r\n"+extra)
	r := bufio.NewReader(c)
	resp, err := http.ReadResponse(r, &http.Request{Method: method})
	if err != nil {
		t.Fatal(err)
	}
	if method != http.MethodConnect {
		body, _ := io.ReadAll(resp.Body)
		return resp.StatusCode, bufio.NewReader(strings.NewReader(string(body))), c
	}
	return resp.StatusCode, r, c
}

func TestRefusals(t *testing.T) {
	p := newPretend(t, nil)
	good := proxyUser + ":" + testPassword
	for _, c := range []struct {
		what, method, target, auth string
		want                       int
	}{
		{"no password", "CONNECT", "erp.example.test:443", "", 407},
		{"no password, plain", "GET", "http://plain.example.test/", "", 407},
		{"wrong password", "CONNECT", "erp.example.test:443", proxyUser + ":wrong", 407},
		{"the password and more", "CONNECT", "erp.example.test:443", good + "x", 407},
		{"wrong password, plain", "GET", "http://plain.example.test/", proxyUser + ":wrong", 407},
		{"wrong user", "CONNECT", "erp.example.test:443", "other:" + testPassword, 407},
		{"host not allowed, no password", "CONNECT", "other.example.test:443", "", 407},
		{"host not allowed", "CONNECT", "other.example.test:443", good, 403},
		{"host not allowed, plain", "GET", "http://other.example.test/", good, 403},
		{"port not allowed", "CONNECT", "erp.example.test:22", good, 403},
		{"port not allowed, plain", "GET", "http://erp.example.test/", good, 403},
		{"the private address itself", "CONNECT", "100.100.0.5:443", good, 403},
		{"this PC", "CONNECT", "127.0.0.1:443", good, 403},
		{"not a proxy request", "GET", "/", good, 400},
	} {
		if code, _, _ := ask(t, p.addr, c.method, c.target, c.auth, ""); code != c.want {
			t.Errorf("%s: %d, want %d", c.what, code, c.want)
		}
	}
	if len(p.dialed) != 0 {
		t.Fatal("a refused request reached the private network:", p.dialed)
	}
}

func TestTunnelAndPlain(t *testing.T) {
	p := newPretend(t, nil)
	good := proxyUser + ":" + testPassword
	const inner = "GET / HTTP/1.1\r\nHost: erp.example.test\r\n\r\n"
	for _, early := range []bool{false, true} { // early: sent together with the CONNECT, before its answer
		extra := ""
		if early {
			extra = inner
		}
		code, r, c := ask(t, p.addr, "CONNECT", "ERP.example.test:443", good, extra)
		if code != 200 {
			t.Fatal("tunnel:", code)
		}
		if !early {
			io.WriteString(c, inner)
		}
		if body, _ := io.ReadAll(r); !strings.HasSuffix(string(body), "wc-ok") {
			t.Fatalf("through the tunnel (early %t): %q", early, body)
		}
	}
	code, r, _ := ask(t, p.addr, "GET", "http://plain.example.test/x", good, "")
	if body, _ := io.ReadAll(r); code != 200 || string(body) != "wc-ok" {
		t.Fatalf("plain: %d %q", code, body)
	}
	if got := strings.Join(p.dialed, " "); got != "100.100.0.5:443 100.100.0.5:443 100.100.0.5:8080" {
		t.Fatal("dialed:", got)
	}
	if p.seen.Get("Proxy-Authorization") != "" {
		t.Fatal("the proxy's password was passed on to the server")
	}
}

func TestPrivateNetworkDown(t *testing.T) {
	p := newPretend(t, func(context.Context, string) (net.Conn, error) { return nil, errors.New("down") })
	for _, c := range [][2]string{{"CONNECT", "erp.example.test:443"}, {"GET", "http://plain.example.test/"}} {
		if code, _, _ := ask(t, p.addr, c[0], c[1], proxyUser+":"+testPassword, ""); code != 502 {
			t.Errorf("%s: %d, want 502", c[0], code)
		}
	}
}

func TestParseHosts(t *testing.T) {
	for _, bad := range []string{"", "erp.example.test", "erp.example.test:443", "erp.example.test=100.100.0.5:443", ":443=100.100.0.5:443",
		"erp.example.test:443=100.100.0.5", "erp.example.test:443=192.0.2.5:443", "erp.example.test:443=127.0.0.1:443", "a:443=erp.example.test:443"} {
		if _, err := parseHosts([]string{bad}); err == nil {
			t.Errorf("accepted: %q", bad)
		}
	}
	if _, err := parseHosts(nil); err == nil {
		t.Error("accepted: no host at all")
	}
}

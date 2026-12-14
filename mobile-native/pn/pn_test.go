package pn

// Runs only against a test control server (PN_CONTROL, two one-time keys: PN_PHONE_KEY tagged tag:phone, PN_SERVER_KEY
// tagged tag:server); see the test machine's README. Without them it is skipped, and says so.

import (
	"bufio"
	"encoding/base64"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"tailscale.com/tsnet"
)

type memStore struct {
	mu sync.Mutex
	m  map[string][]byte
}

func (s *memStore) Read(k string) ([]byte, error) { s.mu.Lock(); defer s.mu.Unlock(); return s.m[k], nil }
func (s *memStore) Write(k string, v []byte) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.m[k] = append([]byte(nil), v...)
	return nil
}

func connect(t *testing.T, n *Node, target, auth, method string) (int, net.Conn) {
	t.Helper()
	c, err := net.Dial("tcp", fmt.Sprintf("127.0.0.1:%d", n.Port))
	if err != nil {
		t.Fatal(err)
	}
	host := strings.TrimSuffix(strings.TrimPrefix(target, "http://"), "/")
	req := fmt.Sprintf("%s %s HTTP/1.1\r\nHost: %s\r\n", method, target, host)
	if auth != "" {
		req += "Proxy-Authorization: Basic " + base64.StdEncoding.EncodeToString([]byte(auth)) + "\r\n"
	}
	if _, err := io.WriteString(c, req+"\r\n"); err != nil {
		t.Fatal(err)
	}
	r := bufio.NewReader(c)
	resp, err := http.ReadResponse(r, &http.Request{Method: method})
	if err != nil {
		t.Fatal(err)
	}
	return resp.StatusCode, &buffered{c, r}
}

type buffered struct {
	net.Conn
	r *bufio.Reader
}

func (b *buffered) Read(p []byte) (int, error) { return b.r.Read(p) }

func TestAgainstControl(t *testing.T) {
	control, phoneKey, serverKey := os.Getenv("PN_CONTROL"), os.Getenv("PN_PHONE_KEY"), os.Getenv("PN_SERVER_KEY")
	if control == "" || phoneKey == "" || serverKey == "" {
		t.Skip("no test control server given (PN_CONTROL, PN_PHONE_KEY, PN_SERVER_KEY)")
	}
	// The network monitor reads the interfaces only through the app's lines (as on a phone, where the kernel's list is
	// refused), here made from this computer's own list in the same form as the app's interfacesText. Before any
	// node starts, as in the app (the monitor reads the getter without a lock).
	lines := &fromLines{}
	SetInterfaces(lines)

	// The "ERP" on the private network: a made-up server node answering one line on port 443.
	server := &tsnet.Server{Dir: t.TempDir(), Hostname: "test-server", ControlURL: control, AuthKey: serverKey, Ephemeral: true, UserLogf: quiet, Logf: quiet}
	defer server.Close()
	st, err := server.Up(t.Context())
	if err != nil {
		t.Fatal("server node:", err)
	}
	ln, err := server.Listen("tcp", ":443")
	if err != nil {
		t.Fatal(err)
	}
	go http.Serve(ln, http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { io.WriteString(w, "pn-ok") }))
	target := st.TailscaleIPs[0].String() + ":443"

	store := &memStore{m: map[string][]byte{}}
	cfg := &Config{Dir: t.TempDir(), ControlURL: control, AuthKey: phoneKey, Hostname: "test-phone", Host: "erp.example.test:443", Target: target, UpSeconds: 60}
	phone, err := Start(cfg, store)
	if err != nil {
		t.Fatal("phone node:", err)
	}
	if phone.Address() == "" {
		t.Fatal("no private address")
	}
	auth := user + ":" + phone.Secret
	if code, c := connect(t, phone, "erp.example.test:443", "", "CONNECT"); code != 407 {
		t.Fatal("no password:", code)
	} else {
		c.Close()
	}
	if code, c := connect(t, phone, "erp.example.test:443", user+":wrong", "CONNECT"); code != 407 {
		t.Fatal("wrong password:", code)
	} else {
		c.Close()
	}
	if code, c := connect(t, phone, "other.example.test:443", auth, "CONNECT"); code != 403 {
		t.Fatal("another host:", code)
	} else {
		c.Close()
	}
	if code, c := connect(t, phone, "http://erp.example.test/", auth, "GET"); code != 405 {
		t.Fatal("not a CONNECT:", code)
	} else {
		c.Close()
	}
	through := func(n *Node) {
		code, c := connect(t, n, "erp.example.test:443", user+":"+n.Secret, "CONNECT")
		if code != 200 {
			t.Fatal("tunnel:", code)
		}
		defer c.Close()
		c.SetDeadline(time.Now().Add(20 * time.Second))
		io.WriteString(c, "GET / HTTP/1.1\r\nHost: erp.example.test\r\nConnection: close\r\n\r\n")
		body, _ := io.ReadAll(c)
		if !strings.HasSuffix(string(body), "pn-ok") {
			t.Fatalf("through the tunnel: %q", body)
		}
	}
	through(phone)
	if lines.calls.Load() == 0 {
		t.Fatal("the network monitor never asked the app's list")
	}
	if len(store.m) == 0 {
		t.Fatal("nothing kept in the sealed store")
	}
	// Rejoin with the kept state and no key (an unlock): a one-time key is never needed twice.
	phone.Close()
	again := *cfg
	again.AuthKey = ""
	again.Dir = t.TempDir() // nothing on disk carries the node: the store alone does
	phone2, err := Start(&again, store)
	if err != nil {
		t.Fatal("rejoin from the kept state:", err)
	}
	through(phone2)
	if err := phone2.Leave(); err != nil {
		t.Fatal("leave:", err)
	}
}

// fromLines gives this computer's interfaces in the app's line form (app: PnLibrary.kt interfacesText) and counts the asks.
type fromLines struct{ calls atomic.Int32 }

func (f *fromLines) Get() (string, error) {
	f.calls.Add(1)
	ifs, err := net.Interfaces()
	if err != nil {
		return "", err
	}
	var b strings.Builder
	for _, i := range ifs {
		fmt.Fprintf(&b, "%s %d %d %t %t %t %t |", i.Name, i.Index, i.MTU, i.Flags&net.FlagUp != 0, i.Flags&net.FlagLoopback != 0, i.Flags&net.FlagPointToPoint != 0, i.Flags&net.FlagMulticast != 0)
		addrs, err := i.Addrs()
		if err != nil {
			return "", err
		}
		for _, a := range addrs {
			if n, ok := a.(*net.IPNet); ok {
				ones, _ := n.Mask.Size()
				fmt.Fprintf(&b, " %s/%d", n.IP.String(), ones)
			}
		}
		b.WriteString("\n")
	}
	return b.String(), nil
}

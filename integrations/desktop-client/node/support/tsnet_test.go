package support

// Over a real private network: two nodes of tailscale's library, its own test control server and relay, all in this
// process and on 127.0.0.1 (no UDP socket, as in the node's own tests).

import (
	"io"
	"net"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	"tailscale.com/derp/derpserver"
	"tailscale.com/envknob"
	"tailscale.com/ipn/store/mem"
	"tailscale.com/net/netns"
	"tailscale.com/tailcfg"
	"tailscale.com/tsnet"
	"tailscale.com/tstest/integration/testcontrol"
	"tailscale.com/types/key"
)

func TestMain(m *testing.M) {
	envknob.Setenv("TS_DEBUG_ALWAYS_USE_DERP", "1")
	netns.SetEnabled(false)
	os.Exit(m.Run())
}

func TestOverThePrivateNetwork(t *testing.T) {
	quiet := func(string, ...any) {}
	relay := derpserver.New(key.NewNode(), quiet)
	relayHTTP := httptest.NewTLSServer(derpserver.Handler(relay))
	t.Cleanup(func() { relayHTTP.CloseClientConnections(); relayHTTP.Close(); relay.Close() })
	control := &testcontrol.Server{Logf: quiet, DERPMap: &tailcfg.DERPMap{Regions: map[tailcfg.DERPRegionID]*tailcfg.DERPRegion{
		1: {RegionID: 1, RegionCode: "test", Nodes: []*tailcfg.DERPNode{{
			Name: "t1", RegionID: 1, HostName: "127.0.0.1", IPv4: "127.0.0.1", IPv6: "none", STUNPort: -1,
			DERPPort: relayHTTP.Listener.Addr().(*net.TCPAddr).Port, InsecureForTests: true,
		}}}}}}
	control.HTTPTestServer = httptest.NewServer(control)
	t.Cleanup(func() { control.HTTPTestServer.CloseClientConnections(); control.HTTPTestServer.Close() })
	node := func(name string) *tsnet.Server {
		s := &tsnet.Server{Dir: t.TempDir(), Store: new(mem.Store), Ephemeral: true, Hostname: name,
			ControlURL: control.HTTPTestServer.URL, UserLogf: quiet, Logf: quiet}
		t.Cleanup(func() { go s.Close() }) // without a UDP socket the library's Close does not return
		if _, err := s.Up(t.Context()); err != nil {
			t.Fatal(name, err)
		}
		return s
	}
	wc, desk := node("wc-test"), node("desk-test")
	lc, err := wc.LocalClient()
	if err != nil {
		t.Fatal(err)
	}
	ln, err := wc.Listen("tcp", ":5900")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	ip, _ := wc.TailscaleIPs()
	dial := func() *viewer {
		t.Helper()
		c, err := desk.Dial(t.Context(), "tcp", net.JoinHostPort(ip.String(), "5900"))
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { c.Close() })
		return &viewer{c: c}
	}
	erp := &fakeERP{s: State{Allowed: true, State: "taken", Helper: "Priya", SecretSHA256: hashOf(secret)}}
	r := &rig{t: t, win: &fakeWindow{ok: true}, erp: erp, msgs: make(chan Message, 100)}
	r.win.size(300, 200)
	s, err := newSupport(Options{ERP: erp, WhoIs: lc.WhoIs,
		Send:   func(m Message) { r.msgs <- m },
		Record: func(e Entry) { r.mu.Lock(); r.log = append(r.log, e); r.mu.Unlock() }},
		func() (source, error) { return r.win, nil }, func(uintptr) (int, int) { return 300, 200 })
	if err != nil {
		t.Fatal(err)
	}
	r.Support = s
	defer s.Close()
	s.Window(7, true)
	go s.Serve(ln)
	r.allowed()
	s.Bar(viewID, true)
	line := "support-v1 " + viewID + " " + secret + "\n"
	v := dial()
	io.WriteString(v.c, line)
	v.closed(t) // on the network, but without the relay's tag
	r.wantLog("accept, refused: not the relay")

	tagged := false
	for _, n := range control.AllNodes() {
		if n.ComputedName == "desk-test" || strings.HasPrefix(n.Name, "desk-test") {
			n.Tags = []string{RelayTag}
			control.UpdateNode(n)
			tagged = true
		}
	}
	if !tagged {
		t.Fatal("the other node was not found")
	}
	for range 100 {
		ip, _ := desk.TailscaleIPs()
		if w, err := lc.WhoIs(t.Context(), ip.String()); err == nil && len(w.Node.Tags) == 1 {
			break
		}
		time.Sleep(50 * time.Millisecond)
	}
	v = dial()
	io.WriteString(v.c, line)
	if err := v.handshake(); err != nil {
		t.Fatal(err)
	}
	r.covered(false)
	v.encodings(16, -223)
	v.request(false)
	if err := v.settle(); err != nil || !v.same(r.win) {
		t.Fatal("the picture differs", err)
	}
	s.Window(7, false)
	v.request(true)
	if err := v.settle(); err != nil || !v.blank() {
		t.Fatal("not grey", err)
	}
	s.End("")
	v.ends(t)
	r.next("support_ended")
}

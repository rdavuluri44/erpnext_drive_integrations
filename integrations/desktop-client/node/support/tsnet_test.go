package support

// Over a real private network: two nodes of tailscale's library, its own test control server and relay, all in this
// process and on 127.0.0.1 (no UDP socket, as in the node's own tests).

import (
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
	var user string // the desk's user, as the control server names it
	{
		c := make(chan net.Conn, 1)
		go func() { a, _ := ln.Accept(); c <- a }()
		dial()
		a := <-c
		w, err := lc.WhoIs(t.Context(), a.RemoteAddr().String())
		if err != nil || w.UserProfile == nil || w.UserProfile.LoginName == "" {
			t.Fatal(w, err)
		}
		user = w.UserProfile.LoginName
		a.Close()
	}

	r := &rig{t: t, win: &fakeWindow{ok: true}, msgs: make(chan Message, 100)}
	r.win.size(300, 200)
	s, err := newSupport(Options{MayView: list("someone@example.com"), WhoIs: lc.WhoIs,
		Send:   func(m Message) { r.msgs <- m },
		Record: func(e Entry) { r.mu.Lock(); r.log = append(r.log, e); r.mu.Unlock() }},
		func() (source, error) { return r.win, nil })
	if err != nil {
		t.Fatal(err)
	}
	r.Support = s
	defer s.Close()
	s.Window(7, true)
	go s.Serve(ln)

	dial().closed(t) // on the network, but not an administrator
	r.wantLog("refused: not on the list")
	r.quiet()
	s.o.MayView = list(user)

	v := dial()
	m := r.next("support_ask")
	if !strings.HasPrefix(m.Name, "desk-test") || !strings.Contains(m.Name, user) {
		t.Fatal("name", m.Name)
	}
	s.Answer(m.ID, true)
	r.next("support_started")
	s.Bar(m.ID, true)
	if err := v.handshake(); err != nil {
		t.Fatal(err)
	}
	v.encodings(16, -223)
	v.request(false)
	if err := v.update(10 * time.Second); err != nil || !v.same(r.win) {
		t.Fatal("the picture differs", err)
	}
	s.Window(7, false)
	v.request(true)
	if err := v.update(10 * time.Second); err != nil || !v.blank() {
		t.Fatal("not blank", err)
	}
	s.End(m.ID)
	v.ends(t)
	r.next("support_ended")

	v = dial()
	r.next("support_ask")
	v.c.Close() // the viewer leaves during the question
	r.next("support_ended")
}

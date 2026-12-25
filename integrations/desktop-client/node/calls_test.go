package main

// The call relay, asked by a real TURN client over TCP as the browser does. Every socket is on 127.0.0.1; in
// callsOverTheNetwork the far side is a node of tailscale's test network.

import (
	"net"
	"net/netip"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/pion/logging"
	"github.com/pion/turn/v5"
	"tailscale.com/tsnet"
)

const testCallPassword = "call-password-0123456789abcdef-0123456789"

// callAs signs in to the relay and asks for a port, as a browser does at the start of a call.
func callAs(t *testing.T, at, user, password string) (net.PacketConn, net.Conn, error) {
	t.Helper()
	conn, err := knock(at)
	if err != nil {
		return nil, nil, err
	}
	t.Cleanup(func() { conn.Close() })
	silent := logging.NewDefaultLoggerFactory()
	silent.DefaultLogLevel = logging.LogLevelDisabled
	c, err := turn.NewClient(&turn.ClientConfig{STUNServerAddr: at, TURNServerAddr: at, Conn: turn.NewSTUNConn(conn),
		Username: user, Password: password, Realm: callRealm, LoggerFactory: silent, RTO: 200 * time.Millisecond})
	if err != nil {
		t.Fatal(err)
	}
	if err := c.Listen(); err != nil {
		t.Fatal(err)
	}
	pc, err := c.Allocate()
	return pc, conn, err
}

func udp(s string) net.Addr { return net.UDPAddrFromAddrPort(netip.MustParseAddrPort(s)) }

// answers says a word to the address through the relay and tells whether it came back.
func answers(pc net.PacketConn, to string) bool {
	b := make([]byte, 2000)
	for range 5 {
		pc.WriteTo([]byte("word to "+to), udp(to))
		pc.SetReadDeadline(time.Now().Add(400 * time.Millisecond))
		for {
			n, from, err := pc.ReadFrom(b)
			if err != nil {
				break
			}
			if string(b[:n]) == "word to "+to && from.String() == to {
				return true
			}
		}
	}
	return false
}

// echo sends back what comes, and counts it.
func echo(pc net.PacketConn, got *atomic.Int64) {
	b := make([]byte, 2000)
	for {
		n, from, err := pc.ReadFrom(b)
		if err != nil {
			return
		}
		got.Add(int64(n))
		pc.WriteTo(b[:n], from)
	}
}

func gone(conn net.Conn) bool {
	conn.SetReadDeadline(time.Now().Add(5 * time.Second))
	_, err := conn.Read(make([]byte, 2000))
	late, ok := err.(net.Error)
	return err != nil && !(ok && late.Timeout())
}

type callTest struct {
	relay         *callRelay
	at, to, other string // the relay, the call server, another port on the same address
	in, stray     atomic.Int64
}

func startCalls(t *testing.T, set callLimits) *callTest {
	t.Helper()
	local := func() net.PacketConn {
		pc, err := net.ListenPacket("udp4", "127.0.0.1:0")
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { pc.Close() })
		return pc
	}
	x := &callTest{}
	server, other := local(), local()
	go echo(server, &x.in)
	go echo(other, &x.stray)
	x.to, x.other = server.LocalAddr().String(), other.LocalAddr().String()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	x.at = ln.Addr().String()
	x.relay, err = newCallRelay(ln, testCallPassword, netip.MustParseAddrPort(x.to), set, func() (net.PacketConn, error) { return net.ListenPacket("udp4", "127.0.0.1:0") })
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(x.relay.close)
	return x
}

func (x *callTest) open() (conns, ports int) {
	x.relay.mu.Lock()
	defer x.relay.mu.Unlock()
	return len(x.relay.conns), x.relay.ports
}

func TestCallsReachTheCallServerOnly(t *testing.T) {
	x := startCalls(t, callDefaults)
	pc, _, err := callAs(t, x.at, callUser, testCallPassword)
	if err != nil || !answers(pc, x.to) {
		t.Fatal("no call:", err)
	}
	// Same address, another port: allowed by the protocol's permission, stopped by our own check of every packet.
	if answers(pc, x.other) || x.stray.Load() != 0 {
		t.Error("another port was reached")
	}
	for _, to := range []string{"127.0.0.2" + x.to[strings.LastIndex(x.to, ":"):], "192.0.2.1:7882", "255.255.255.255:7882", "224.0.0.251:5353"} {
		if _, err := pc.WriteTo([]byte("no"), udp(to)); err == nil {
			t.Error("a permission for", to)
		}
	}
	if !answers(pc, x.to) {
		t.Error("the call ended by itself")
	}
}

func TestAStrangerIsNotHeard(t *testing.T) {
	x := startCalls(t, callDefaults)
	pc, _, err := callAs(t, x.at, callUser, testCallPassword)
	if err != nil || !answers(pc, x.to) {
		t.Fatal(err)
	}
	pc.WriteTo([]byte("let in by address"), udp(x.other)) // a permission for the whole address stands now
	stranger, _ := net.ListenPacket("udp4", "127.0.0.1:0")
	defer stranger.Close()
	stranger.WriteTo([]byte("boo"), pc.LocalAddr())
	pc.SetReadDeadline(time.Now().Add(time.Second))
	b := make([]byte, 100)
	for {
		n, from, err := pc.ReadFrom(b)
		if err != nil {
			return
		}
		if from.String() != x.to {
			t.Fatalf("heard %q from %v", b[:n], from)
		}
	}
}

func TestCallsNeedThePassword(t *testing.T) {
	x := startCalls(t, callLimits{Allocations: 2, SignIn: 2 * time.Second, WrongTries: 1, Channels: 8, Mbit: 20, Longest: time.Hour, Idle: time.Minute})
	for _, who := range [][2]string{{callUser, "wrong"}, {"somebody", testCallPassword}} {
		_, conn, err := callAs(t, x.at, who[0], who[1])
		if err == nil {
			t.Fatal("let in:", who[0])
		}
		if !gone(conn) {
			t.Error("still open after a wrong password")
		}
	}
	idle, err := net.Dial("tcp", x.at) // says nothing
	if err != nil {
		t.Fatal(err)
	}
	defer idle.Close()
	if !gone(idle) {
		t.Error("a silent connection stays open")
	}
	until(t, "all closed", func() bool { conns, ports := x.open(); return conns == 0 && ports == 0 })
	// Others' wrong tries do not stop the person's own call.
	if pc, _, err := callAs(t, x.at, callUser, testCallPassword); err != nil || !answers(pc, x.to) {
		t.Error("no call after others' wrong passwords:", err)
	}
}

func TestCallLimits(t *testing.T) {
	x := startCalls(t, callLimits{Allocations: 2, Channels: 2, Mbit: 2, SignIn: 5 * time.Second, WrongTries: 3, Longest: time.Hour, Idle: time.Minute})
	first, one, err := callAs(t, x.at, callUser, testCallPassword)
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err = callAs(t, x.at, callUser, testCallPassword); err != nil {
		t.Fatal(err)
	}
	if _, conn, err := callAs(t, x.at, callUser, testCallPassword); err == nil {
		t.Error("a third port of two")
	} else {
		conn.Close()
	}
	// Too much at once: more is dropped. 2 Mbit/s with a quarter of a second in store.
	if !answers(first, x.to) {
		t.Fatal("no call")
	}
	x.in.Store(0)
	began := time.Now()
	for range 1000 {
		first.WriteTo(make([]byte, 1000), udp(x.to))
	}
	time.Sleep(500 * time.Millisecond)
	if most := int64(62500 + time.Since(began).Seconds()*250000); x.in.Load() > most || x.in.Load() < 30000 {
		t.Errorf("%d bytes of 1000000 went through, at most %d allowed", x.in.Load(), most)
	}
	// More addresses than a call has.
	for port := range 6 {
		first.WriteTo([]byte("x"), udp("127.0.0.1:"+strconv.Itoa(20000+port)))
		time.Sleep(100 * time.Millisecond)
	}
	until(t, "closed", func() bool { conns, _ := x.open(); return conns == 1 })
	one.Close()

	// The person signs out: what is open ends, and the next person can call.
	x.relay.end()
	until(t, "ended", func() bool { conns, ports := x.open(); return conns == 0 && ports == 0 })
	if pc, _, err := callAs(t, x.at, callUser, testCallPassword); err != nil || !answers(pc, x.to) {
		t.Error("no call for the next person:", err)
	}
	x.relay.close()
	until(t, "ended for good", func() bool { conns, ports := x.open(); return conns == 0 && ports == 0 })
	if conn, err := net.Dial("tcp", x.at); err == nil {
		conn.Close()
		t.Error("the port still answers")
	}
}

// What a page of the person who left can still try: the running call, the old password, a connection it kept ready.
func TestAfterASignOutTheOldPasswordIsWorthless(t *testing.T) {
	x := startCalls(t, callDefaults)
	pc, conn, err := callAs(t, x.at, callUser, testCallPassword)
	if err != nil || !answers(pc, x.to) {
		t.Fatal("no call:", err)
	}
	ready, err := knock(x.at)
	if err != nil {
		t.Fatal(err)
	}
	defer ready.Close()
	until(t, "both are there", func() bool { conns, _ := x.open(); return conns == 2 })
	const next = "another-password-0123456789abcdef-0123456789"
	x.relay.renew(next)
	if answers(pc, x.to) {
		t.Error("the call goes on")
	}
	if !gone(ready) {
		t.Error("a connection made before is still open")
	}
	conn.Close()
	for range 3 {
		if _, _, err := callAs(t, x.at, callUser, testCallPassword); err == nil {
			t.Fatal("the old password still opens a port")
		}
	}
	if _, ports := x.open(); ports != 0 {
		t.Error(ports, "ports left")
	}
	if pc, _, err := callAs(t, x.at, callUser, next); err != nil || !answers(pc, x.to) {
		t.Error("no call with the new password:", err)
	}
	x.relay.renew("")
	for _, password := range []string{next, testCallPassword, ""} {
		if _, _, err := callAs(t, x.at, callUser, password); err == nil {
			t.Errorf("let in with %q although there is no password", password)
		}
	}
}

func TestCallSettings(t *testing.T) {
	if callDefaults.inRange() != callDefaults {
		t.Error("a default out of its range")
	}
	if (callLimits{}).inRange() != callRanges[0] || (callLimits{1e6, 1e6, 1e6, 1e6 * time.Hour, 1e6 * time.Hour, 1e6 * time.Hour, 1e6}).inRange() != callRanges[1] {
		t.Error("a value out of its range stays")
	}
	for s, good := range map[string]bool{"100.64.0.5:7882": true, "100.64.0.5": false, "100.64.0.5:0": false, "192.168.1.1:7882": false,
		"8.8.8.8:7882": false, "127.0.0.1:7882": false, "calls.example.test:7882": false, "[fd7a:115c:a1e0::1]:7882": false, "": false} {
		if _, err := parseCallServer(s); (err == nil) != good {
			t.Error(s, err)
		}
	}
}

// callsOverTheNetwork: a call through the running program to a node of the private network, until the sign-out.
func callsOverTheNetwork(t *testing.T, c *child, far *tsnet.Server, address string) {
	t.Helper()
	listen := func(port string) (net.PacketConn, *atomic.Int64) {
		pc, err := far.ListenPacket("udp", address+":"+port)
		if err != nil {
			t.Fatal(err)
		}
		got := new(atomic.Int64)
		go echo(pc, got)
		return pc, got
	}
	server, _ := listen("7882")
	defer server.Close()
	other, stray := listen("7999")
	defer other.Close()
	pc, conn, err := callAs(t, c.calls, callUser, testCallPassword)
	if err != nil {
		t.Fatal(err)
	}
	if !answers(pc, address+":7882") {
		t.Fatal("the call server does not answer")
	}
	if relayed := pc.LocalAddr().String(); !strings.HasPrefix(relayed, "100.64.") {
		t.Error("the relay's port is not on the private network:", relayed)
	}
	if answers(pc, address+":7999") || stray.Load() != 0 {
		t.Error("another port was reached")
	}
	if _, err := pc.WriteTo([]byte("no"), udp("127.0.0.1:7882")); err == nil {
		t.Error("a permission for this PC")
	}
	const next = "next-call-password-0123456789abcdef-0123456789"
	c.say(`{"t":"signed_out","call_password":"` + next + `"}`)
	ended := make(chan struct{})
	go func() { // the client reads the connection itself: only an answer that stays away shows its end
		for answers(pc, address+":7882") {
		}
		close(ended)
	}()
	select {
	case <-ended:
	case <-time.After(20 * time.Second):
		t.Error("the call goes on after the sign-out")
	}
	conn.Close()
	if _, _, err := callAs(t, c.calls, callUser, testCallPassword); err == nil {
		t.Error("the password from before the sign-out still opens a call")
	}
	if pc, _, err := callAs(t, c.calls, callUser, next); err != nil || !answers(pc, address+":7882") {
		t.Error("no call for the next person:", err)
	}
}

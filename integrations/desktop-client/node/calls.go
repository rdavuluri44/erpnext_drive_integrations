package main

// The call relay (CONTRACT.md, section 7). A browser sends a call's sound and pictures over UDP itself; it knows no
// private network. So it is given a TURN server on 127.0.0.1, and this node carries the packets to the call server, over
// the private network and to that one address and port only.
//
// TCP on 127.0.0.1, not UDP: the engine binds its UDP sockets to the PC's network cards, from where 127.0.0.1 cannot be
// reached. Nothing here writes a log line.

import (
	"context"
	"errors"
	"net"
	"net/netip"
	"sync"
	"time"

	"github.com/pion/logging"
	"github.com/pion/turn/v5"
	"golang.org/x/time/rate"
	"tailscale.com/net/tsaddr"
)

const callUser, callRealm = "wc", "wc"

// callLimits: how much the relay carries for whoever holds the password. callRanges holds the lowest and the highest
// values; one outside is moved to the nearest.
type callLimits struct {
	Allocations int           // relayed ports at once: a call takes one or two, more for a moment when the network changes
	Channels    int           // addresses named on one connection
	Mbit        int           // each way, all calls together; more is dropped, and the browser then sends less
	Longest     time.Duration // of one connection, however often it is refreshed
	Idle        time.Duration // without a word from the browser, which speaks every few seconds in a call
	SignIn      time.Duration // a connection that has not given the password by then is closed
	WrongTries  int           // wrong passwords on one connection, then it is closed
}

var callDefaults = callLimits{Allocations: 16, Channels: 8, Mbit: 20, Longest: 12 * time.Hour, Idle: 10 * time.Minute, SignIn: 10 * time.Second, WrongTries: 3}

var callRanges = [2]callLimits{
	{Allocations: 2, Channels: 1, Mbit: 2, Longest: time.Hour, Idle: time.Minute, SignIn: 2 * time.Second, WrongTries: 1},
	{Allocations: 64, Channels: 32, Mbit: 100, Longest: 24 * time.Hour, Idle: time.Hour, SignIn: 30 * time.Second, WrongTries: 10},
}

func (l callLimits) inRange() callLimits {
	low, high := callRanges[0], callRanges[1]
	return callLimits{
		Allocations: min(max(l.Allocations, low.Allocations), high.Allocations),
		Channels:    min(max(l.Channels, low.Channels), high.Channels),
		Mbit:        min(max(l.Mbit, low.Mbit), high.Mbit),
		Longest:     min(max(l.Longest, low.Longest), high.Longest),
		Idle:        min(max(l.Idle, low.Idle), high.Idle),
		SignIn:      min(max(l.SignIn, low.SignIn), high.SignIn),
		WrongTries:  min(max(l.WrongTries, low.WrongTries), high.WrongTries),
	}
}

// parseCallServer reads call_server: an address of the private network and a port.
func parseCallServer(s string) (netip.AddrPort, error) {
	to, err := netip.ParseAddrPort(s)
	if err != nil || to.Port() == 0 || !tsaddr.CGNATRange().Contains(to.Addr()) {
		return netip.AddrPort{}, errConfig
	}
	return to, nil
}

// callRelay is the TURN server and, for it, the listener whose connections it can end.
type callRelay struct {
	net.Listener
	to      netip.AddrPort
	open    func() (net.PacketConn, error) // a port on the private network; never on the PC's own
	set     callLimits
	in, out *rate.Limiter
	server  *turn.Server

	mu     sync.Mutex
	key    []byte               // of the password that counts now; nil: nobody is let in
	conns  map[string]*callConn // by the browser's end
	ports  int
	closed bool
}

func newCallRelay(ln net.Listener, password string, to netip.AddrPort, set callLimits, open func() (net.PacketConn, error)) (*callRelay, error) {
	set = set.inRange()
	bytes := set.Mbit * 1e6 / 8
	r := &callRelay{Listener: newDoor(ln, doorPlaces, doorKnown+set.Allocations), to: to, open: open, set: set, conns: map[string]*callConn{},
		in: rate.NewLimiter(rate.Limit(bytes), bytes/4), out: rate.NewLimiter(rate.Limit(bytes), bytes/4)}
	r.setPassword(password)
	silent := logging.NewDefaultLoggerFactory()
	silent.DefaultLogLevel, silent.ScopeLevels = logging.LogLevelDisabled, nil // also what the environment asks for
	server, err := turn.NewServer(turn.ServerConfig{
		Realm: callRealm, LoggerFactory: silent,
		AuthHandler: func(a *turn.RequestAttributes) (string, []byte, bool) {
			if a.Username != callUser || a.Realm != callRealm {
				r.passwordGiven(a.SrcAddr, false)
				return "", nil, false
			}
			r.mu.Lock()
			key := r.key
			r.mu.Unlock()
			return callUser, key, key != nil
		},
		EventHandler: turn.EventHandler{
			OnAuth:           func(from, _ net.Addr, _, _, _, _ string, good bool) { r.passwordGiven(from, good) },
			OnChannelCreated: func(from, _ net.Addr, _, _, _ string, _, _ net.Addr, _ uint16) { r.channelNamed(from) },
		},
		ListenerConfigs: []turn.ListenerConfig{{Listener: r, RelayAddressGenerator: r, PermissionHandler: func(_ net.Addr, ip net.IP) bool {
			a, _ := netip.AddrFromSlice(ip)
			return a.Unmap() == to.Addr() // the port is checked with every packet, in callPort
		}}},
	})
	if err != nil {
		return nil, err
	}
	r.mu.Lock()
	r.server = server
	r.mu.Unlock()
	return r, nil
}

func (r *callRelay) setPassword(password string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.key = nil; password != "" {
		r.key = turn.GenerateAuthKey(callUser, callRealm, password)
	}
}

// renew ends every call and takes another password from now on; "" lets nobody in any more. The password goes first: a
// connection that had shown the old one is closed after that, and none can show it again.
func (r *callRelay) renew(password string) {
	r.setPassword(password)
	r.end()
}

// end closes every call; the listener stays.
func (r *callRelay) end() {
	r.mu.Lock()
	defer r.mu.Unlock()
	for _, c := range r.conns {
		c.Conn.Close() // the server's read ends, and with it the relayed port
	}
}

func (r *callRelay) close() {
	r.mu.Lock()
	r.closed = true
	r.mu.Unlock()
	r.server.Close()
	r.end()
}

// ---------- the browser's side ----------

type callConn struct {
	*visitor
	r        *callRelay
	wrong    int
	early    int // bytes before the password
	channels int
}

func (r *callRelay) Accept() (net.Conn, error) {
	for {
		c, err := r.Listener.Accept() // the door's
		if err != nil {
			return nil, err
		}
		mine := &callConn{visitor: c.(*visitor), r: r}
		r.mu.Lock()
		closed := r.closed
		if !closed {
			r.conns[c.RemoteAddr().String()] = mine
		}
		r.mu.Unlock()
		if !closed {
			return mine, nil
		}
		c.Close()
	}
}

// earlyMax: a browser needs a few hundred bytes to give the password.
const earlyMax = 8 << 10

func (c *callConn) Read(b []byte) (int, error) {
	until := c.began.Add(c.r.set.SignIn)
	if c.isIn() {
		until = c.began.Add(c.r.set.Longest)
		if idle := time.Now().Add(c.r.set.Idle); idle.Before(until) {
			until = idle
		}
	}
	c.SetReadDeadline(until)
	n, err := c.Conn.Read(b)
	if !c.isIn() {
		// The TURN server keeps what comes until a message is whole, up to 64 KB.
		if c.early += n; c.early > earlyMax {
			return 0, errNoRelay
		}
	}
	return n, err
}

// Write: a browser that reads nothing for ten seconds is gone. A packet cut in the middle would spoil all after it, so
// the connection ends with it.
func (c *callConn) Write(b []byte) (int, error) {
	c.SetWriteDeadline(time.Now().Add(10 * time.Second))
	n, err := c.Conn.Write(b)
	if err != nil {
		c.Conn.Close()
	}
	return n, err
}

func (c *callConn) Close() error {
	c.r.mu.Lock()
	if key := c.RemoteAddr().String(); c.r.conns[key] == c {
		delete(c.r.conns, key)
	}
	c.r.mu.Unlock()
	return c.visitor.Close()
}

// passwordGiven: guessing is limited on each connection, not for the whole PC. A program that guesses must not be able
// to stop the person's own calls, and the password is too long to be found by trying.
func (r *callRelay) passwordGiven(from net.Addr, good bool) {
	r.mu.Lock()
	defer r.mu.Unlock()
	c := r.conns[from.String()]
	if c == nil {
		return
	}
	if good {
		c.letIn()
		return
	}
	if c.wrong++; c.wrong >= r.set.WrongTries {
		c.Conn.Close()
	}
}

func (r *callRelay) channelNamed(from net.Addr) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if c := r.conns[from.String()]; c != nil {
		if c.channels++; c.channels > r.set.Channels {
			c.Conn.Close()
		}
	}
}

// ---------- the private network's side ----------

// The relay's ports (turn.RelayAddressGenerator): UDP only, and never one the browser picked.

var errNoRelay = errors.New("not relayed")

func (r *callRelay) Validate() error { return nil }

func (r *callRelay) AllocatePacketConn(want turn.AllocateListenerConfig) (net.PacketConn, net.Addr, error) {
	if want.RequestedPort != 0 || want.Network != "udp4" {
		return nil, nil, errNoRelay
	}
	r.mu.Lock()
	full := r.closed || r.ports >= r.set.Allocations
	if !full {
		r.ports++
	}
	r.mu.Unlock()
	if full {
		return nil, nil, errNoRelay
	}
	free := sync.OnceFunc(func() { r.mu.Lock(); r.ports--; r.mu.Unlock() })
	pc, err := r.open()
	if err != nil {
		free()
		return nil, nil, errNoRelay
	}
	return &callPort{pc, r, free}, pc.LocalAddr(), nil
}

func (r *callRelay) AllocateListener(turn.AllocateListenerConfig) (net.Listener, net.Addr, error) {
	return nil, nil, errNoRelay
}

func (r *callRelay) AllocateConn(turn.AllocateConnConfig) (net.Conn, error) { return nil, errNoRelay }

// callPort carries packets to and from the call server's address and port. Any other packet is dropped without a word,
// as a network does; so is what is over the limit.
type callPort struct {
	net.PacketConn
	r    *callRelay
	free func()
}

func (p *callPort) server(a net.Addr) bool {
	u, ok := a.(*net.UDPAddr)
	if !ok {
		return false
	}
	at := u.AddrPort()
	return netip.AddrPortFrom(at.Addr().Unmap(), at.Port()) == p.r.to
}

func (p *callPort) WriteTo(b []byte, to net.Addr) (int, error) {
	if !p.server(to) || !p.r.out.AllowN(time.Now(), len(b)) {
		return len(b), nil
	}
	return p.PacketConn.WriteTo(b, to)
}

func (p *callPort) ReadFrom(b []byte) (int, net.Addr, error) {
	for {
		n, from, err := p.PacketConn.ReadFrom(b)
		if err != nil || (p.server(from) && p.r.in.AllowN(time.Now(), n)) {
			return n, from, err
		}
	}
}

func (p *callPort) Close() error { defer p.free(); return p.PacketConn.Close() }

// openPort opens a UDP port of the node's own on the private network, when a peer has the address to. A port at the
// node's own address belongs to the private network's own stack and has no way out through the PC's network; one that
// got any other address is refused.
func (n *node) openPort(to netip.Addr) (net.PacketConn, error) {
	ctx, cancel := context.WithTimeout(context.Background(), closeWait)
	defer cancel()
	if err := n.isPeer(ctx, to); err != nil {
		return nil, err
	}
	own, _ := n.srv.TailscaleIPs()
	if !own.IsValid() {
		return nil, errors.New("not connected")
	}
	pc, err := n.srv.ListenPacket("udp", netip.AddrPortFrom(own, 0).String())
	if err != nil {
		return nil, err
	}
	if at, err := netip.ParseAddrPort(pc.LocalAddr().String()); err != nil || at.Addr() != own {
		pc.Close()
		return nil, errors.New("not on the private network")
	}
	return pc, nil
}

// A private network on this computer only, for the end-to-end checks with the real node: Tailscale's own test control server
// and relay, and one node that stands for the server: its port 443 leads to the checks' sites, its port 7882 to a stand-in
// for the call server, which hands each end of a call what the other sends. Nothing goes to the internet.
//
//	network <certificate> <its key> <the sites' port>
//
// It is built inside ../../../../node, whose go.mod pins what it uses. Written with AI assistance (Claude).
package main

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"io"
	"net"
	"net/http/httptest"
	"net/netip"
	"os"
	"sync/atomic"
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

func quiet(string, ...any) {}

func must[T any](v T, err error) T {
	if err != nil {
		os.Stderr.WriteString("network: " + err.Error() + "\n")
		os.Exit(1)
	}
	return v
}

func main() {
	envknob.Setenv("TS_DEBUG_ALWAYS_USE_DERP", "1")
	netns.SetEnabled(false)
	relay := httptest.NewTLSServer(derpserver.Handler(derpserver.New(key.NewNode(), quiet)))
	control := &testcontrol.Server{Logf: quiet, AllOnline: true, DERPMap: &tailcfg.DERPMap{Regions: map[tailcfg.DERPRegionID]*tailcfg.DERPRegion{1: {
		RegionID: 1, RegionCode: "test", Nodes: []*tailcfg.DERPNode{{Name: "t1", RegionID: 1, HostName: "127.0.0.1", IPv4: "127.0.0.1", IPv6: "none", STUNPort: -1,
			DERPPort: relay.Listener.Addr().(*net.TCPAddr).Port, InsecureForTests: true}}}}}}
	// The far node speaks to it without TLS; the app's node, as in life, only with it.
	control.HTTPTestServer = httptest.NewServer(control)
	cert := must(tls.LoadX509KeyPair(os.Args[1], os.Args[2]))
	front := must(tls.Listen("tcp", "127.0.0.1:0", &tls.Config{Certificates: []tls.Certificate{cert}, NextProtos: []string{"http/1.1"}}))
	go join(front, control.HTTPTestServer.Listener.Addr().String())

	far := &tsnet.Server{Dir: must(os.MkdirTemp("", "wc-network")), Store: new(mem.Store), Ephemeral: true, Hostname: "server", ControlURL: control.HTTPTestServer.URL, UserLogf: quiet, Logf: quiet}
	ctx, stop := context.WithTimeout(context.Background(), time.Minute)
	defer stop()
	ip := must(far.Up(ctx)).TailscaleIPs[0].String()
	go join(must(far.Listen("tcp", ":443")), "127.0.0.1:"+os.Args[3])

	var carried atomic.Int64
	go pair(must(far.ListenPacket("udp", ip+":7882")), &carried)
	say := json.NewEncoder(os.Stdout)
	say.Encode(map[string]any{"ip": ip, "control": front.Addr().(*net.TCPAddr).Port})
	go func() { io.Copy(io.Discard, os.Stdin); os.Exit(0) }()
	for {
		time.Sleep(250 * time.Millisecond)
		say.Encode(map[string]any{"bytes": carried.Load()})
	}
}

// join passes every connection on to another address.
func join(from net.Listener, to string) {
	for {
		a, err := from.Accept()
		if err != nil {
			return
		}
		go func() {
			defer a.Close()
			b, err := net.Dial("tcp", to)
			if err != nil {
				return
			}
			defer b.Close()
			go func() { io.Copy(b, a); b.Close() }()
			io.Copy(a, b)
		}()
	}
}

// pair gives what one of the two addresses heard last sends to the other.
func pair(pc net.PacketConn, carried *atomic.Int64) {
	type end struct {
		at   netip.AddrPort
		seen time.Time
	}
	var ends [2]end
	b := make([]byte, 65536)
	for {
		n, from, err := pc.ReadFrom(b)
		if err != nil {
			return
		}
		at, i := netip.MustParseAddrPort(from.String()), 0
		switch {
		case ends[0].at == at:
		case ends[1].at == at:
			i = 1
		case ends[1].seen.Before(ends[0].seen):
			i = 1 // a new one takes the place of the one that was silent longest
		}
		ends[i] = end{at, time.Now()}
		if other := ends[1-i].at; other.IsValid() {
			carried.Add(int64(n))
			pc.WriteTo(b[:n], net.UDPAddrFromAddrPort(other))
		}
	}
}

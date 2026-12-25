package main

import (
	"context"
	"errors"
	"net"
	"net/netip"
	"slices"
	"time"

	"tailscale.com/envknob"
	"tailscale.com/tsnet"
)

type node struct {
	srv   *tsnet.Server
	store *sealed
	lock  *folderLock
}

func quiet(string, ...any) {}

// startNode opens the kept state and starts the network part, which connects, or asks for an approval, by itself
// (watch, in approval.go). On any failure nothing keeps running.
func startNode(controlURL, stateDir string) (*node, error) {
	lock, err := lockFolder(stateDir)
	if err != nil {
		return nil, err
	}
	store, err := openSealed(stateDir, nodeFile)
	if err != nil {
		lock.release()
		return nil, err
	}
	envknob.Setenv("TS_PANIC_IF_HIT_MAIN_CONTROL", "1") // the vendor's control server is never asked
	envknob.SetNoLogsNoSupport()                        // a second guard; the tag ts_omit_logtail is the switch
	n := &node{lock: lock, store: store, srv: &tsnet.Server{
		// The state is kept in Store only; Dir is where the library may put other files.
		Dir: stateDir, Store: store, Hostname: hostname(), ControlURL: controlURL, UserLogf: quiet, Logf: quiet,
	}}
	if n.srv.Start() != nil {
		n.close()
		return nil, errJoin // the library's own text may hold addresses
	}
	return n, nil
}

// devices: the addresses of our own devices, and those online now.
func (n *node) devices(ctx context.Context) (map[string]string, []string, error) {
	lc, err := n.srv.LocalClient()
	if err != nil {
		return nil, nil, err
	}
	st, err := lc.Status(ctx)
	if err != nil {
		return nil, nil, err
	}
	ours, online := ourDevices(st)
	return ours, online, nil
}

// isPeer: a device we may reach on the private network has the address now.
func (n *node) isPeer(ctx context.Context, address netip.Addr) error {
	lc, err := n.srv.LocalClient()
	if err != nil {
		return err
	}
	st, err := lc.Status(ctx)
	if err != nil {
		return err
	}
	for _, p := range st.Peer {
		if slices.Contains(p.TailscaleIPs, address) {
			return nil
		}
	}
	return errors.New("no such peer")
}

// ownAddress: the node's address on the private network; "" until it has one.
func (n *node) ownAddress() string {
	if own, _ := n.srv.TailscaleIPs(); own.IsValid() {
		return own.String()
	}
	return ""
}

// dial connects to an address of the private network, through the node only. tsnet sends an address that belongs to no
// known peer out through the PC's ordinary network instead (tsnet.Server.start, UseNetstackForIP), so it is refused
// here unless a peer has it, and once more if the connection did not come from the node's own address.
func (n *node) dial(ctx context.Context, address string) (net.Conn, error) {
	to, err := netip.ParseAddrPort(address)
	if err != nil {
		return nil, err
	}
	if err := n.isPeer(ctx, to.Addr()); err != nil {
		return nil, err
	}
	c, err := n.srv.Dial(ctx, "tcp", address)
	if err != nil {
		return nil, err
	}
	from, err := netip.ParseAddrPort(c.LocalAddr().String())
	if ip4, ip6 := n.srv.TailscaleIPs(); err != nil || (from.Addr() != ip4 && from.Addr() != ip6) {
		c.Close()
		return nil, errors.New("not through the private network")
	}
	return c, nil
}

// close ends the node, or gives up after closeWait: the process ends next either way, and the state is already kept.
func (n *node) close() {
	done := make(chan struct{})
	go func() {
		n.srv.Close()
		n.lock.release()
		close(done)
	}()
	select {
	case <-done:
	case <-time.After(closeWait):
	}
}

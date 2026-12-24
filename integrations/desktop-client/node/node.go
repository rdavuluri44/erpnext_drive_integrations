package main

import (
	"context"
	"errors"
	"net"
	"net/netip"
	"slices"
	"time"

	"tailscale.com/envknob"
	"tailscale.com/ipn"
	"tailscale.com/tsnet"
)

type node struct {
	srv  *tsnet.Server
	lock *folderLock
}

func quiet(string, ...any) {}

// join enrols with the one-time key, or comes back with the kept state. On any failure nothing keeps running.
func join(ctx context.Context, in input) (*node, error) {
	lock, err := lockFolder(in.StateDir)
	if err != nil {
		return nil, err
	}
	store, err := openSealed(in.StateDir)
	if err != nil {
		lock.release()
		return nil, err
	}
	if store.empty() && in.AuthKey == "" {
		lock.release()
		return nil, errKey
	}
	envknob.Setenv("TS_PANIC_IF_HIT_MAIN_CONTROL", "1") // the vendor's control server is never asked
	envknob.SetNoLogsNoSupport()                        // a second guard; the tag ts_omit_logtail is the switch
	n := &node{lock: lock, srv: &tsnet.Server{
		// The state is kept in Store only; Dir is where the library may put other files.
		Dir: in.StateDir, Store: store, Hostname: hostname(), ControlURL: in.ControlURL, AuthKey: in.AuthKey,
		UserLogf: quiet, Logf: quiet,
	}}
	up, cancel := context.WithTimeout(ctx, joinWait)
	defer cancel()
	if _, err := n.srv.Up(up); err != nil {
		err = n.reason(up, in.AuthKey != "")
		n.close()
		return nil, err
	}
	return n, nil
}

// reason turns a failed join into one of the fixed words; the library's own text may hold addresses.
func (n *node) reason(up context.Context, withKey bool) error {
	late := errors.Is(up.Err(), context.DeadlineExceeded)
	if lc, err := n.srv.LocalClient(); err == nil {
		ctx, cancel := context.WithTimeout(context.Background(), closeWait)
		defer cancel()
		st, err := lc.StatusWithoutPeers(ctx)
		// The control server asks for a sign-in (the node is unknown, removed or expired), or refused the key outright.
		if err == nil && (st.AuthURL != "" || (withKey && !late && st.BackendState == ipn.NeedsLogin.String())) {
			return errKey
		}
	}
	if late {
		return errTimeout
	}
	return errJoin
}

// dial connects to an address of the private network, through the node only. tsnet sends an address that belongs to no
// known peer out through the PC's ordinary network instead (tsnet.Server.start, UseNetstackForIP), so it is refused
// here unless a peer has it, and once more if the connection did not come from the node's own address.
func (n *node) dial(ctx context.Context, address string) (net.Conn, error) {
	to, err := netip.ParseAddrPort(address)
	if err != nil {
		return nil, err
	}
	lc, err := n.srv.LocalClient()
	if err != nil {
		return nil, err
	}
	st, err := lc.Status(ctx)
	if err != nil {
		return nil, err
	}
	known := false
	for _, p := range st.Peer {
		known = known || slices.Contains(p.TailscaleIPs, to.Addr())
	}
	if !known {
		return nil, errors.New("no such peer")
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

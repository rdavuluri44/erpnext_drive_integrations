package pn

import (
	"errors"
	"net"
	"net/netip"
	"strconv"
	"strings"
	"sync"

	"tailscale.com/net/netmon"
)

// Interfaces is the phone's list of network interfaces, given by the app: Android refuses an app the kernel's own list
// (netlink), so tailscale's network monitor asks this instead (netmon.RegisterInterfaceGetter). Get returns one line
// per interface: "name index mtu up loopback pointToPoint multicast | 192.0.2.5/24 2001:db8::5/64" (true/false flags,
// addresses without a zone).
type Interfaces interface {
	Get() (string, error)
}

var interfacesOnce sync.Once

// SetInterfaces gives the network monitor the app's list. Called once, before the first Start; later calls change
// nothing (the monitor reads the getter without a lock).
func SetInterfaces(src Interfaces) {
	if src == nil {
		return
	}
	interfacesOnce.Do(func() {
		netmon.RegisterInterfaceGetter(func() ([]netmon.Interface, error) {
			s, err := src.Get()
			if err != nil {
				return nil, err
			}
			return parseInterfaces(s)
		})
	})
}

// parseInterfaces reads the app's lines. A damaged line refuses the whole list: the monitor then sees an error, never
// a made-up interface.
func parseInterfaces(s string) ([]netmon.Interface, error) {
	var out []netmon.Interface
	for _, line := range strings.Split(s, "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		head, tail, ok := strings.Cut(line, "|")
		f := strings.Fields(head)
		if !ok || len(f) != 7 {
			return nil, errors.New("pn: damaged interface line")
		}
		index, err1 := strconv.Atoi(f[1])
		mtu, err2 := strconv.Atoi(f[2])
		if err1 != nil || err2 != nil || index < 0 || mtu < 0 {
			return nil, errors.New("pn: damaged interface line")
		}
		var flags net.Flags
		for i, flag := range []net.Flags{net.FlagUp | net.FlagRunning, net.FlagLoopback, net.FlagPointToPoint, net.FlagMulticast} {
			switch f[3+i] {
			case "true":
				flags |= flag
			case "false":
			default:
				return nil, errors.New("pn: damaged interface line")
			}
		}
		addrs := []net.Addr{} // never nil: a nil list would make netmon ask the kernel (refused on Android)
		for _, a := range strings.Fields(tail) {
			p, err := netip.ParsePrefix(a)
			if err != nil {
				return nil, errors.New("pn: damaged interface address")
			}
			addrs = append(addrs, &net.IPNet{IP: p.Addr().AsSlice(), Mask: net.CIDRMask(p.Bits(), p.Addr().BitLen())})
		}
		out = append(out, netmon.Interface{Interface: &net.Interface{Index: index, MTU: mtu, Name: f[0], Flags: flags}, AltAddrs: addrs})
	}
	return out, nil
}

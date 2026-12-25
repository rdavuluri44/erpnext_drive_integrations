// trialnode is a test tool, never shipped: several nodes in one program for the check against a real Headscale
// (integrations/headscale/trial/real_headscale.py), run on GitHub's runner. It takes one JSON object a line and answers
// each with one line. Its nodes are userspace nodes like the Windows client's, open no UDP port of the machine, and
// reach each other through a relay of its own on 127.0.0.1. Build it with the tags the node's README names.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http/httptest"
	"os"
	"path/filepath"
	"time"

	"tailscale.com/derp/derpserver"
	"tailscale.com/envknob"
	"tailscale.com/ipn"
	"tailscale.com/ipn/store"
	"tailscale.com/net/netns"
	"tailscale.com/tsnet"
	"tailscale.com/types/key"
)

func quiet(string, ...any) {}

type trialNode struct {
	srv   *tsnet.Server
	store ipn.StateStore
}

type request struct {
	Do      string `json:"do"`
	Name    string `json:"name"`
	Proto   string `json:"proto"`
	Address string `json:"address"` // host:port
	Ports   []struct {
		Proto string `json:"proto"`
		Port  string `json:"port"`
	} `json:"ports"`
}

func main() {
	envknob.Setenv("TS_DEBUG_ALWAYS_USE_DERP", "1") // no UDP socket
	envknob.Setenv("TS_PANIC_IF_HIT_MAIN_CONTROL", "1")
	envknob.SetNoLogsNoSupport()
	netns.SetEnabled(false)
	relay := httptest.NewTLSServer(derpserver.Handler(derpserver.New(key.NewNode(), quiet)))
	control, nodes := os.Args[1], map[string]*trialNode{}
	out := json.NewEncoder(os.Stdout)
	out.Encode(map[string]any{"relay": relay.Listener.Addr().(*net.TCPAddr).Port})
	for lines := bufio.NewScanner(os.Stdin); lines.Scan(); {
		var r request
		answer, err := map[string]any(nil), json.Unmarshal(lines.Bytes(), &r)
		if err == nil && r.Do == "start" {
			dir, _ := os.MkdirTemp("", "trialnode")
			kept, _ := store.NewFileStore(quiet, filepath.Join(dir, "state"))
			n := &trialNode{store: kept, srv: &tsnet.Server{Dir: dir, Store: kept, Hostname: r.Name, ControlURL: control, UserLogf: quiet, Logf: quiet}}
			nodes[r.Name] = n
			err = n.srv.Start()
		}
		n := nodes[r.Name]
		if n == nil {
			err = errors.New("no such node")
		}
		if err == nil {
			switch r.Do {
			case "start", "state":
				answer, err = n.state()
			case "login":
				err = n.login()
			case "listen":
				for _, p := range r.Ports {
					if err == nil {
						err = n.listen(p.Proto, p.Port)
					}
				}
			case "reach":
				answer = map[string]any{"reached": n.reach(r.Proto, r.Address)}
			default:
				err = errors.New("unknown request")
			}
		}
		if err != nil {
			answer = map[string]any{"error": err.Error()}
		}
		out.Encode(answer)
	}
}

func (n *trialNode) state() (map[string]any, error) {
	lc, err := n.srv.LocalClient()
	if err != nil {
		return nil, err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	st, err := lc.Status(ctx)
	if err != nil {
		return nil, err
	}
	raw, _ := n.store.ReadState(ipn.MachineKeyStateKey)
	var machine key.MachinePrivate
	digits := ""
	if machine.UnmarshalText(raw) == nil && !machine.IsZero() {
		digits = machine.Public().UntypedHexString()[:32]
	}
	peers := []string{}
	for _, p := range st.Peer {
		peers = append(peers, p.HostName)
	}
	return map[string]any{"state": st.BackendState, "auth_url": st.AuthURL, "machine_key": digits, "peers": peers}, nil
}

func (n *trialNode) login() error {
	lc, err := n.srv.LocalClient()
	if err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	return lc.StartLoginInteractive(ctx)
}

// listen answers "ok" on a port of the private network, so that a port that does not answer is one the policy closes.
func (n *trialNode) listen(proto, port string) error {
	if proto == "tcp" {
		ln, err := n.srv.Listen("tcp", ":"+port)
		if err != nil {
			return err
		}
		go func() {
			for {
				c, err := ln.Accept()
				if err != nil {
					return
				}
				io.WriteString(c, "ok")
				c.Close()
			}
		}()
		return nil
	}
	own, _ := n.srv.TailscaleIPs()
	pc, err := n.srv.ListenPacket("udp", net.JoinHostPort(own.String(), port))
	if err != nil {
		return err
	}
	go func() {
		b := make([]byte, 100)
		for {
			_, from, err := pc.ReadFrom(b)
			if err != nil {
				return
			}
			pc.WriteTo([]byte("ok"), from)
		}
	}()
	return nil
}

func (n *trialNode) reach(proto, address string) bool {
	b := make([]byte, 2)
	for range 3 { // the first packets may be lost while two nodes find each other
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		c, err := n.srv.Dial(ctx, proto, address)
		cancel()
		if err != nil {
			continue
		}
		c.SetDeadline(time.Now().Add(2 * time.Second))
		if proto == "udp" {
			io.WriteString(c, "hi")
		}
		_, err = io.ReadFull(c, b)
		c.Close()
		if err == nil && string(b) == "ok" {
			return true
		}
	}
	return false
}

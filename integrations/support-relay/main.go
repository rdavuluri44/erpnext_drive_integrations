// support-relay: a helper's Desk reaches the screen of a person who asked for help (P198, P347; ../desktop-client/CONTRACT.md,
// section 17). It is a node of the private network with the tag tag:support-relay, and speaks WebSocket to the site's proxy. It
// decides nothing: the ERP says which device a ticket belongs to and whether a view may go on. It keeps no picture.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"tailscale.com/envknob"
	"tailscale.com/ipn/ipnstate"
	"tailscale.com/tsnet"
)

const (
	listen     = ":8080"
	health     = "/healthz"
	devicePort = "5900"
	hostname   = "support-relay"
	ownTag     = "tag:support-relay"

	defaultViews, maxViews = 10, 50
)

type config struct {
	site, control, state, key, authKey string
	views                              int
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "healthcheck" {
		c := http.Client{Timeout: 4 * time.Second}
		r, err := c.Get("http://127.0.0.1" + listen + health)
		if err != nil || r.StatusCode != 200 {
			os.Exit(1)
		}
		return
	}
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "support-relay:", err)
		os.Exit(1)
	}
}

// readConfig: addresses from the environment, the two secrets from files.
func readConfig(env func(string) string) (config, error) {
	in := config{site: env("SITE_URL"), control: env("HEADSCALE_URL"), state: env("STATE_DIR"), views: defaultViews}
	for name, v := range map[string]string{"SITE_URL": in.site, "HEADSCALE_URL": in.control} {
		u, err := url.Parse(v)
		if err != nil || u.Scheme != "https" || u.Host == "" || v != "https://"+strings.ToLower(u.Host) {
			return in, errors.New(name + " must be https://<host>, nothing after it")
		}
		if h := u.Hostname(); h == "tailscale.com" || strings.HasSuffix(h, ".tailscale.com") {
			return in, errors.New(name + ": our own control server, never the vendor's")
		}
	}
	if in.state == "" {
		in.state = "/state"
	}
	if v := env("MAX_VIEWS"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 1 || n > maxViews {
			return in, fmt.Errorf("MAX_VIEWS must be 1 to %d", maxViews)
		}
		in.views = n
	}
	raw, err := os.ReadFile(env("RELAY_KEY_FILE"))
	if in.key = strings.TrimSpace(string(raw)); err != nil || len(in.key) < 32 {
		return in, errors.New("RELAY_KEY_FILE must hold the ERP's key, 32 characters or more")
	}
	if name := env("AUTH_KEY_FILE"); name != "" { // for the first join; empty afterwards
		raw, err := os.ReadFile(name)
		if err != nil {
			return in, errors.New("AUTH_KEY_FILE cannot be read")
		}
		in.authKey = strings.TrimSpace(string(raw))
	}
	return in, nil
}

func run() error {
	in, err := readConfig(os.Getenv)
	if err != nil {
		return err
	}
	for _, kv := range os.Environ() { // settings of the library in the environment never steer this node
		if name, _, _ := strings.Cut(kv, "="); strings.HasPrefix(name, "TS_") || strings.HasPrefix(name, "TSNET_") {
			envknob.Setenv(name, "")
			os.Unsetenv(name)
		}
	}
	envknob.Setenv("TS_PANIC_IF_HIT_MAIN_CONTROL", "1") // the vendor's control server is never asked
	envknob.SetNoLogsNoSupport()
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	quiet := func(string, ...any) {}
	n := &tsnet.Server{Dir: in.state, Hostname: hostname, ControlURL: in.control, AuthKey: in.authKey, UserLogf: quiet, Logf: quiet}
	if err := n.Start(); err != nil {
		return errors.New("the private network's node did not start") // the library's text may hold addresses
	}
	defer n.Close()
	lc, err := n.LocalClient()
	if err != nil {
		return errors.New("the private network's node did not answer")
	}
	var mu sync.Mutex
	l := newRelay(ctx, in.site, in.key, in.views, dialer(lc.Status, n.Dial), func(e entry) {
		mu.Lock()
		defer mu.Unlock()
		json.NewEncoder(os.Stdout).Encode(e)
	})
	mux := http.NewServeMux()
	mux.Handle(path, l)
	mux.HandleFunc(health, func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 3*time.Second)
		defer cancel()
		if st, err := lc.Status(ctx); err != nil || !ready(st) {
			http.Error(w, "", http.StatusServiceUnavailable)
		}
	})
	s := &http.Server{Addr: listen, Handler: mux, ReadHeaderTimeout: 10 * time.Second, IdleTimeout: time.Minute, MaxHeaderBytes: 16 << 10}
	failed := make(chan error, 1)
	go func() { failed <- s.ListenAndServe() }()
	select {
	case <-ctx.Done():
	case <-failed:
		return errors.New("cannot listen on " + listen)
	}
	late, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	s.Shutdown(late)
	done := make(chan struct{})
	go func() { l.live.Wait(); close(done) }() // the views' last words to the ERP
	select {
	case <-done:
	case <-late.Done():
	}
	return nil
}

// ready: joined, connected, and with our own tag: without it the policy lets us reach nothing.
func ready(st *ipnstate.Status) bool {
	return st.BackendState == "Running" && st.Self != nil && st.Self.Online && st.Self.Tags != nil && st.Self.Tags.Len() == 1 && st.Self.Tags.At(0) == ownTag
}

var errNoDevice = errors.New("no such device")

// dialer reaches the viewing port of one device and nothing else.
func dialer(status func(context.Context) (*ipnstate.Status, error), dial func(context.Context, string, string) (net.Conn, error)) func(context.Context, string, string) (net.Conn, error) {
	return func(ctx context.Context, device, tag string) (net.Conn, error) {
		st, err := status(ctx)
		if err != nil {
			return nil, errNoDevice
		}
		to, ok := find(st, device, tag)
		if !ok {
			return nil, errNoDevice
		}
		c, err := dial(ctx, "tcp", net.JoinHostPort(to.String(), devicePort))
		if err != nil {
			return nil, errNoDevice
		}
		return c, nil
	}
}

// find gives the address of the one device with this name, if it has exactly this tag. The name is the control server's, never
// what a device calls itself; two with the same name are none.
func find(st *ipnstate.Status, device, tag string) (netip.Addr, bool) {
	var at netip.Addr
	found := 0
	for _, p := range st.Peer {
		if name, _, _ := strings.Cut(p.DNSName, "."); p.DNSName == "" || !strings.EqualFold(name, device) {
			continue
		}
		if found++; !tags[tag] || p.Tags == nil || p.Tags.Len() != 1 || p.Tags.At(0) != tag {
			return netip.Addr{}, false
		}
		for _, ip := range p.TailscaleIPs {
			if ip.Is4() || !at.IsValid() {
				at = ip
			}
		}
	}
	return at, found == 1 && at.IsValid()
}

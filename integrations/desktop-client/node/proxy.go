package main

import (
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/netip"
	"strings"
	"time"

	"tailscale.com/net/tsaddr"
)

const proxyUser = "wc"

// The proxy's time limits, as mobile-native/pn: a request's header must arrive within headerWait, a kept-open
// connection without a request closes after idleWait, a connection to the private network must open within dialWait.
const headerWait, idleWait, dialWait = 10 * time.Second, 60 * time.Second, 15 * time.Second

// proxyPlaces: connections at once that have not given the password yet (door.go). Many: the whole Desk comes through
// here, and the browser opens connections ahead. Those with the password have no limit.
const proxyPlaces = 1024

func proxyDoor(ln net.Listener) net.Listener { return newDoor(ln, proxyPlaces, 0) }

type dialFunc func(ctx context.Context, address string) (net.Conn, error)

// parseHosts reads the allowed hosts: "name:port=100.x.y.z:port" sends what the browser asks for as name:port to that
// address on the private network. The control server gives out no names (its config has magic_dns off), and a public
// name resolved here would lead to the public address, so the shell gives the address with the name.
func parseHosts(list []string) (map[string]string, error) {
	hosts := map[string]string{}
	for _, entry := range list {
		name, target, ok := strings.Cut(entry, "=")
		host, port, err := net.SplitHostPort(name)
		to, err2 := netip.ParseAddrPort(target)
		if !ok || err != nil || err2 != nil || host == "" || port == "" || to.Port() == 0 || !tsaddr.CGNATRange().Contains(to.Addr()) {
			return nil, errConfig
		}
		hosts[strings.ToLower(name)] = to.String()
	}
	if len(hosts) == 0 {
		return nil, errConfig
	}
	return hosts, nil
}

// newProxy: CONNECT and plain HTTP, with the password only, to the allowed hosts only, through dial only.
func newProxy(password string, hosts map[string]string, dial dialFunc) *http.Server {
	want := sha256.Sum256([]byte("Basic " + base64.StdEncoding.EncodeToString([]byte(proxyUser+":"+password))))
	open := func(ctx context.Context, name string) (net.Conn, error) {
		target, ok := hosts[strings.ToLower(name)]
		if !ok {
			return nil, errors.New("not allowed")
		}
		ctx, cancel := context.WithTimeout(ctx, dialWait)
		defer cancel()
		return dial(ctx, target)
	}
	quiet := log.New(io.Discard, "", 0)
	plain := &httputil.ReverseProxy{
		Rewrite:  func(r *httputil.ProxyRequest) { r.Out.Host = r.In.Host }, // the password's header is dropped by ReverseProxy
		ErrorLog: quiet,
		ErrorHandler: func(w http.ResponseWriter, _ *http.Request, _ error) {
			w.WriteHeader(http.StatusBadGateway)
		},
		Transport: &http.Transport{
			Proxy:              nil, // never through another proxy of the PC
			DialContext:        func(ctx context.Context, _, address string) (net.Conn, error) { return open(ctx, address) },
			DisableCompression: true,
			IdleConnTimeout:    idleWait,
		},
	}
	return &http.Server{
		ErrorLog:          quiet,
		ReadHeaderTimeout: headerWait,
		IdleTimeout:       idleWait,
		ConnContext:       withVisitor,
		Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			got := sha256.Sum256([]byte(r.Header.Get("Proxy-Authorization"))) // hashed, so the length does not show either
			if subtle.ConstantTimeCompare(got[:], want[:]) != 1 {
				w.Header().Set("Proxy-Authenticate", `Basic realm="wc"`)
				w.WriteHeader(http.StatusProxyAuthRequired)
				return
			}
			letIn(r)
			name := r.Host
			if r.Method != http.MethodConnect {
				if r.URL.Scheme != "http" || r.URL.Host == "" {
					w.WriteHeader(http.StatusBadRequest) // not a proxy request
					return
				}
				if name = r.URL.Host; r.URL.Port() == "" {
					name = net.JoinHostPort(r.URL.Hostname(), "80")
				}
			}
			if _, ok := hosts[strings.ToLower(name)]; !ok {
				w.WriteHeader(http.StatusForbidden)
				return
			}
			if r.Method != http.MethodConnect {
				plain.ServeHTTP(w, r)
				return
			}
			up, err := open(r.Context(), name)
			if err != nil {
				w.WriteHeader(http.StatusBadGateway)
				return
			}
			tunnel(w, up)
		}),
	}
}

// tunnel joins the browser's connection and up until either side ends.
func tunnel(w http.ResponseWriter, up net.Conn) {
	defer up.Close()
	down, buf, err := http.NewResponseController(w).Hijack()
	if err != nil {
		w.WriteHeader(http.StatusInternalServerError)
		return
	}
	defer down.Close()
	down.SetDeadline(time.Time{}) // the header's time limit does not apply to the tunnel
	if _, err := io.WriteString(down, "HTTP/1.1 200 Connection established\r\n\r\n"); err != nil {
		return
	}
	go func() {
		// First what the browser sent right after the CONNECT, already read into the buffer.
		if _, err := io.CopyN(up, buf, int64(buf.Reader.Buffered())); err == nil {
			io.Copy(up, down)
		}
		up.Close()
	}()
	io.Copy(down, up)
}

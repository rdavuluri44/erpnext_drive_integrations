// wc-node is the Windows client's own place on the private network (P198, step 0: a trial). The client's shell starts
// it as a child process, one per Windows user, as that user and without administrator rights: a userspace node (tsnet:
// no driver, no service) and an HTTP proxy on 127.0.0.1 that asks a password and reaches only the hosts it was given.
//
// The contract with the shell:
//
//	stdin   one JSON line (the type input below), then kept open; when it closes, wc-node ends
//	stdout  one JSON line, {"port": N}, once the node is connected and the proxy listens
//	stderr  nothing, or one line "wc-node: <code>" (the constants below) before an exit with status 1
//
// Secrets come on stdin only: never on the command line, in the environment, in a log or in an error.
package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"tailscale.com/envknob"
	"tailscale.com/net/dnsfallback/fallbacknames"
)

// The only things wc-node ever says about a failure: fixed words, so no address, key or password can be among them.
var (
	errConfig  = errors.New("bad_config")       // the line on stdin is missing, damaged or not allowed
	errState   = errors.New("state_unreadable") // the kept state cannot be read or written by this Windows user
	errRunning = errors.New("already_running")  // another wc-node uses this state folder
	errKey     = errors.New("needs_key")        // not enrolled, or no longer: a new one-time key is needed
	errTimeout = errors.New("join_timeout")     // the control server did not let the node in in time
	errJoin    = errors.New("join_failed")      // the node could not start
	errListen  = errors.New("listen_failed")    // no port on 127.0.0.1
)

// joinWait: how long joining may take. closeWait: how long a tidy end may take before the process just ends.
const joinWait, closeWait = 60 * time.Second, 3 * time.Second

// maxInput: the longest line accepted on stdin. minPassword: the shell makes a random one at each start, so a short one
// is a mistake (32 characters are 128 bits in hex).
const maxInput, minPassword = 64 << 10, 32

type input struct {
	ProxyPassword string   `json:"proxy_password"`
	ControlURL    string   `json:"control_url"`
	AuthKey       string   `json:"auth_key"` // first enrolment only
	StateDir      string   `json:"state_dir"`
	Hosts         []string `json:"hosts"` // "name:port=100.x.y.z:port", see parseHosts
}

func main() {
	log.SetOutput(io.Discard) // the libraries' own log lines go nowhere
	// Settings of the libraries left in the user's environment (a TS_AUTHKEY, a debug switch) never steer this node.
	for _, kv := range os.Environ() {
		if name, _, _ := strings.Cut(kv, "="); strings.HasPrefix(strings.ToUpper(name), "TS_") || strings.HasPrefix(strings.ToUpper(name), "TSNET_") {
			envknob.Setenv(name, "")
			os.Unsetenv(name)
		}
	}
	os.Exit(run(os.Stdin, os.Stdout, os.Stderr, checkControlURL))
}

// run is the whole program; checkControl is replaced only by the tests, whose control server has no certificate.
func run(stdin io.Reader, stdout, stderr io.Writer, checkControl func(string) error) int {
	err := serve(stdin, stdout, checkControl)
	if err != nil {
		fmt.Fprintf(stderr, "wc-node: %v\n", err)
		return 1
	}
	return 0
}

func serve(stdin io.Reader, stdout io.Writer, checkControl func(string) error) error {
	r := bufio.NewReaderSize(stdin, maxInput)
	line, err := r.ReadSlice('\n')
	if err != nil {
		return errConfig // closed before a whole line, or a line that is too long
	}
	var in input
	dec := json.NewDecoder(bytes.NewReader(line))
	dec.DisallowUnknownFields()
	if dec.Decode(&in) != nil || len(in.ProxyPassword) < minPassword || checkControl(in.ControlURL) != nil || checkStateDir(in.StateDir) != nil {
		return errConfig
	}
	hosts, err := parseHosts(in.Hosts)
	if err != nil {
		return errConfig
	}

	// The shell's end of stdin is the life line: when it closes, however the shell ended, everything here ends.
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go func() {
		io.Copy(io.Discard, r)
		cancel()
	}()

	n, err := join(ctx, in)
	if ctx.Err() != nil {
		return nil // the shell ended while the node was joining
	}
	if err != nil {
		return err
	}
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		n.close()
		return errListen
	}
	go newProxy(in.ProxyPassword, hosts, n.dial).Serve(ln)
	fmt.Fprintf(stdout, "{\"port\": %d}\n", ln.Addr().(*net.TCPAddr).Port)

	<-ctx.Done()
	ln.Close()
	n.close()
	return nil
}

// checkControlURL: our own control server, encrypted; never the vendor's (as mobile-native/pn).
func checkControlURL(s string) error {
	u, err := url.Parse(s)
	if err != nil || u.Scheme != "https" || u.Hostname() == "" || u.User != nil || fallbacknames.IsTailscaleHost(u.Hostname()) {
		return errConfig
	}
	return nil
}

// checkStateDir: only a folder of its own inside the user's local app data, which Windows opens to that user, SYSTEM
// and administrators and never copies to another computer.
func checkStateDir(dir string) error {
	base, err := localAppData()
	if err != nil || !filepath.IsAbs(dir) {
		return errConfig
	}
	if rel, err := filepath.Rel(base, dir); err != nil || rel == "." || !filepath.IsLocal(rel) {
		return errConfig
	}
	return nil
}

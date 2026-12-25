package main

// Approval, one per Windows user, as a thin client's (docs/guides/thin-clients.md, section 4): the node asks our control
// server to be let in and gets a code; the person gives the code to an administrator, who approves it as a Windows
// client. While it waits, the node tells the ERP so once a minute, so the administrator's page can list it. That message
// is not secret and not trusted: what the device becomes is decided by what the administrator approves.

import (
	"context"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"

	"tailscale.com/ipn"
	"tailscale.com/ipn/ipnstate"
	"tailscale.com/types/key"
)

const (
	announceEvery = time.Minute
	loginEvery    = 30 * time.Second // how often a new code is asked for while there is none
)

// The states of CONTRACT.md, section 1.
const (
	stateStarting  = "starting"
	stateApproval  = "needs_approval"
	stateConnected = "connected"
	stateLost      = "lost"
	stateFailed    = "failed"
)

var approvalCode = regexp.MustCompile(`^[A-Za-z0-9_-]{8,64}$`)

// codeFrom takes the code out of the address the control server gives for the approval; "" when there is none.
func codeFrom(authURL string) string {
	u, err := url.Parse(authURL)
	if err != nil {
		return ""
	}
	code := strings.TrimPrefix(u.Path[strings.LastIndexByte(u.Path, '/')+1:], "hskey-authreq-")
	if !approvalCode.MatchString(code) {
		return ""
	}
	return code
}

// stateOf reads the node's status. was is the state before: a connection that is missing is "lost" once there was one,
// and "starting" until then. An empty state means: no change to tell.
func stateOf(st *ipnstate.Status, was string) (state, code string) {
	switch st.BackendState {
	case ipn.Running.String():
		if st.Self != nil && st.Self.Online {
			return stateConnected, ""
		}
	case ipn.NeedsLogin.String(), ipn.NeedsMachineAuth.String():
		// Never approved, removed by an administrator, or its time ran out: all three need an administrator.
		if code := codeFrom(st.AuthURL); code != "" {
			return stateApproval, code
		}
		return "", "" // the code is on its way
	}
	if was == stateConnected || was == stateLost {
		return stateLost, ""
	}
	if was == stateApproval {
		return "", "" // approved a moment ago, connecting
	}
	return stateStarting, ""
}

// watch tells the app each change of state until ctx ends, asks for a new code when one is needed, and calls
// connected each time the node is connected.
func (n *node) watch(ctx context.Context, tell func(state, code string), connected func()) {
	lc, err := n.srv.LocalClient()
	if err != nil {
		return
	}
	was, code := stateStarting, "" // main has said "starting"
	var asked time.Time
	for {
		wait := time.Second
		one, cancel := context.WithTimeout(ctx, closeWait)
		st, err := lc.StatusWithoutPeers(one)
		cancel()
		if err == nil {
			now, c := stateOf(st, was)
			if now != "" && (now != was || c != code) {
				was, code = now, c
				tell(now, c)
				if now == stateConnected {
					connected()
				}
			}
			if st.BackendState == ipn.NeedsLogin.String() && st.AuthURL == "" && time.Since(asked) > loginEvery {
				asked = time.Now()
				one, cancel := context.WithTimeout(ctx, dialWait)
				lc.StartLoginInteractive(one)
				cancel()
			}
			if was == stateConnected {
				wait = 3 * time.Second
			}
		}
		select {
		case <-ctx.Done():
			return
		case <-time.After(wait):
		}
	}
}

// machineKey: the first 32 hexadecimal digits of the public half of the node's machine key, which the approval service
// compares with the device it lets in. "" when there is none yet.
func machineKey(store ipn.StateStore) string {
	raw, err := store.ReadState(ipn.MachineKeyStateKey)
	var k key.MachinePrivate
	if err != nil || k.UnmarshalText(raw) != nil || k.IsZero() {
		return ""
	}
	return k.Public().UntypedHexString()[:32]
}

// announce tells the ERP, over the ordinary internet, that this PC waits with code. A failure changes nothing: the code
// on the screen works without it.
func announce(client *http.Client, address, code, machine, name, device, renewKey string) {
	// The key goes with every message: the ERP keeps none when two messages of one request differ (renewal.go).
	form := url.Values{"code": {code}, "machine_key": {machine}, "name": {name}, "renew_key": {renewKey}}
	if device != "" {
		form.Set("device", device) // the PC's name, so the administrator can tell two waiting PCs apart
	}
	postOnce(client, address, "application/x-www-form-urlencoded", []byte(form.Encode()))
}

// announcer repeats announce once a minute, and at once for a new code. The channel takes the code, or "" to stop.
func announcer(ctx context.Context, codes <-chan string, say func(code string)) {
	timer := time.NewTicker(announceEvery)
	defer timer.Stop()
	code := ""
	for {
		select {
		case <-ctx.Done():
			return
		case code = <-codes:
			timer.Reset(announceEvery)
		case <-timer.C:
		}
		if code != "" {
			say(code)
		}
	}
}

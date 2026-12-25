package main

// Renewal of the approval (CONTRACT.md, section 8). The ERP must know that a renewal is asked for from this very PC, and
// anything a PC only says could be said by another. So the node has a signing key of its own: its public half goes with
// every waiting message, the administrator's approval binds it to the node, and later it signs the ERP's one-time
// challenge. The private half never leaves the sealed store.

import (
	"crypto/ed25519"
	"encoding/hex"
	"regexp"
	"strings"
	"sync"
	"time"
)

const renewKeyState = "renewal-key"

// proofsPerMin: signatures for the page in a minute; the Desk needs one a day.
const proofsPerMin = 10

var challengeForm = regexp.MustCompile(`^[0-9a-f]{64}$`)

type renewal struct {
	key    ed25519.PrivateKey
	origin string        // the Desk's, from our own configuration: a proof is worth nothing at another site
	node   func() string // the machine key's first digits, "" when there is none yet
	now    func() time.Time

	mu    sync.Mutex
	asked []time.Time
}

// openRenewal takes the kept key, or makes one: the same at each start and in every waiting message.
func openRenewal(store *sealed, origin string) (*renewal, error) {
	seed, err := store.ReadState(renewKeyState)
	if err != nil || len(seed) != ed25519.SeedSize {
		_, key, err := ed25519.GenerateKey(nil)
		if err != nil {
			return nil, errState
		}
		if seed = key.Seed(); store.WriteState(renewKeyState, seed) != nil {
			return nil, errState
		}
	}
	return &renewal{key: ed25519.NewKeyFromSeed(seed), origin: origin, node: func() string { return machineKey(store) }, now: time.Now}, nil
}

// public is the half the ERP keeps: 64 hexadecimal digits.
func (r *renewal) public() string { return hex.EncodeToString(r.key.Public().(ed25519.PublicKey)) }

// proof answers the ERP's challenge. What is signed is always our own text with the challenge in it, never the page's.
func (r *renewal) proof(challenge string) (map[string]any, error) {
	if !challengeForm.MatchString(challenge) {
		return nil, refuse(400, "bad-request", "challenge: 64 lower-case hex digits")
	}
	r.mu.Lock()
	r.asked = recent(r.asked, r.now())
	often := len(r.asked) >= proofsPerMin
	if !often {
		r.asked = append(r.asked, r.now())
	}
	r.mu.Unlock()
	if often {
		return nil, refuse(429, "too-many", "ask again in a minute")
	}
	machine, name := r.node(), hostname()
	if machine == "" {
		return nil, refuse(409, "not-ready", "this PC has no place on the private network yet")
	}
	text := strings.Join([]string{"wc-renew-v1", r.origin, challenge, machine, name}, "\n")
	return map[string]any{"name": name, "machine_key": machine, "signature": hex.EncodeToString(ed25519.Sign(r.key, []byte(text)))}, nil
}

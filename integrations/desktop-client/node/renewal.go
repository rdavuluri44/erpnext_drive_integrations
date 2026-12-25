package main

// Renewal of the approval (CONTRACT.md, sections 8 and 12). The ERP must know that a renewal is asked for from this very
// PC, and anything a PC only says could be said by another. So the node has a signing key of its own: its public half goes
// with every waiting message, the administrator's approval binds it to the node, and later it signs the ERP's one-time
// challenge. The key is made in the PC's security chip (tpm_windows.go); on a PC without a usable one it is an Ed25519 key
// in the sealed store.
//
// The key an approval was given for is never replaced under that approval. A new one is taken only when the node waits
// for an administrator's code again: because the old one is gone (a cleared chip), or because the PC now has a chip.

import (
	"crypto/ed25519"
	"encoding/hex"
	"encoding/json"
	"regexp"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// renewKeysState holds both keys; renewSeedState is where builds before the chip kept their one key.
const renewKeysState, renewSeedState = "renewal-keys", "renewal-key"

// proofsPerMin: signatures for the page in a minute; the Desk needs one a day. chipWait: a chip that takes longer is not
// used (making a key takes some of them seconds).
const proofsPerMin, chipWait = 10, 30 * time.Second

var challengeForm = regexp.MustCompile(`^[0-9a-f]{64}$`)

// signingKey is one of the two kinds: Seed, or Name and Point of a key in the chip.
type signingKey struct {
	Seed  []byte `json:"seed,omitempty"`
	Name  string `json:"name,omitempty"`
	Point []byte `json:"point,omitempty"`
}

func (k *signingKey) inChip() bool { return k != nil && k.Name != "" }

// public is the half the ERP keeps.
func (k *signingKey) public() string {
	if k.inChip() {
		return "p256:" + hex.EncodeToString(k.Point)
	}
	return hex.EncodeToString(ed25519.NewKeyFromSeed(k.Seed).Public().(ed25519.PublicKey))
}

type keptKeys struct {
	Now  *signingKey `json:"now"`  // the approval's; nil before the first
	Next *signingKey `json:"next"` // in the chip, for the next approval
}

type renewal struct {
	store  *sealed
	chip   chip
	wait   time.Duration
	origin string        // the Desk's, from our own configuration: a proof is worth nothing at another site
	node   func() string // the machine key's first digits, "" when there is none yet
	now    func() time.Time

	mu    sync.Mutex
	asked []time.Time
	keys  sync.Mutex // never held together with mu
	keptKeys
	settled bool        // the key of this wait is chosen: every message of one request carries the same
	anew    atomic.Bool // another wait began
}

// openRenewal reads the kept keys. None is made before the node waits for an approval, except the chip's key for a PC that
// has an older one (prepare).
func openRenewal(store *sealed, origin string, c chip) *renewal {
	r := &renewal{store: store, chip: c, wait: chipWait, origin: origin, node: func() string { return machineKey(store) }, now: time.Now}
	if raw, err := store.ReadState(renewKeysState); err == nil {
		if json.Unmarshal(raw, &r.keptKeys) != nil || !whole(r.Now) || !whole(r.Next) {
			r.keptKeys = keptKeys{} // a damaged entry: the next approval makes a new key
		}
	} else if seed, err := store.ReadState(renewSeedState); err == nil && len(seed) == ed25519.SeedSize {
		r.Now = &signingKey{Seed: seed}
	}
	return r
}

func whole(k *signingKey) bool {
	return k == nil || k.Name != "" && len(k.Point) == 65 && len(k.Seed) == 0 || k.Name == "" && len(k.Seed) == ed25519.SeedSize
}

// save keeps the keys and forgets the older entry. With keys held.
func (r *renewal) save() error {
	raw, err := json.Marshal(r.keptKeys)
	if err == nil {
		err = r.store.WriteState(renewKeysState, raw)
	}
	if err != nil {
		return errState
	}
	if _, err := r.store.ReadState(renewSeedState); err == nil {
		return r.store.WriteState(renewSeedState, nil)
	}
	return nil
}

// inTime gives f's answer, or errChip when the chip takes too long; late is told what came after that.
func inTime[T any](wait time.Duration, f func() (T, error), late func(T)) (T, error) {
	type answer struct {
		v   T
		err error
	}
	c := make(chan answer)
	gone := make(chan struct{})
	go func() {
		v, err := f()
		select {
		case c <- answer{v, err}:
		case <-gone:
			if err == nil {
				late(v)
			}
		}
	}()
	t := time.NewTimer(wait)
	defer t.Stop()
	select {
	case a := <-c:
		return a.v, a.err
	case <-t.C:
		close(gone)
		var none T
		return none, errChip
	}
}

// newInChip makes a key in the chip, or nil.
func (r *renewal) newInChip() *signingKey {
	name := "wc-renewal-" + randomHex(16)
	point, err := inTime(r.wait, func() ([]byte, error) { return r.chip.create(name) }, func([]byte) { r.chip.remove(name) })
	if err != nil {
		return nil
	}
	return &signingKey{Name: name, Point: point}
}

func (r *renewal) signWith(k *signingKey, text []byte) ([]byte, error) {
	if !k.inChip() {
		return ed25519.Sign(ed25519.NewKeyFromSeed(k.Seed), text), nil
	}
	return inTime(r.wait, func() ([]byte, error) { return r.chip.sign(k.Name, k.Point, text) }, func([]byte) {})
}

// prepare, once after the start: a PC approved with a key outside the chip, whose chip can be used now, gets one in it for
// the next approval. From then on the old one renews nothing, so that approval comes when this one runs out.
func (r *renewal) prepare() {
	r.keys.Lock()
	defer r.keys.Unlock()
	if r.Now == nil || r.Now.inChip() || r.Next != nil || r.settled {
		return
	}
	if k := r.newInChip(); k != nil {
		r.Next = k
		if r.save() != nil {
			r.Next = nil
			r.chip.remove(k.Name)
		}
	}
}

// waits: the node begins to wait for an administrator. It never waits itself, also while the chip makes a key: the code goes
// to the screen next.
func (r *renewal) waits() { r.anew.Store(true) }

// forApproval is the public half for a waiting message, "" when no key can be kept. The first message of a wait chooses.
func (r *renewal) forApproval() string {
	r.keys.Lock()
	defer r.keys.Unlock()
	if r.anew.Swap(false) {
		r.settled = false
	}
	if r.settled {
		return r.Now.public()
	}
	old := r.keptKeys
	chosen := r.choose()
	if chosen == nil {
		return ""
	}
	r.keptKeys = keptKeys{Now: chosen}
	if r.save() != nil {
		if chosen.inChip() && chosen != old.Now && chosen != old.Next {
			r.chip.remove(chosen.Name)
		}
		r.keptKeys = old
		return ""
	}
	r.settled = true
	for _, k := range []*signingKey{old.Now, old.Next} {
		if k.inChip() && k != chosen {
			r.chip.remove(k.Name)
		}
	}
	return chosen.public()
}

// choose: the kept key that is in the chip and works, else a new one in the chip, else the one outside it, else a new one there.
func (r *renewal) choose() *signingKey {
	for _, k := range []*signingKey{r.Now, r.Next} {
		if k.inChip() && r.works(k) {
			return k
		}
	}
	if k := r.newInChip(); k != nil {
		return k
	}
	if r.Now != nil && !r.Now.inChip() {
		return r.Now
	}
	_, key, err := ed25519.GenerateKey(nil)
	if err != nil {
		return nil
	}
	return &signingKey{Seed: key.Seed()}
}

// works: a chip that is busy for a moment is asked once more, before its key counts as gone.
func (r *renewal) works(k *signingKey) bool {
	for try := range 2 {
		if try > 0 {
			time.Sleep(r.wait / 30)
		}
		if _, err := r.signWith(k, []byte("wc-renewal-test")); err == nil {
			return true
		}
	}
	return false
}

// signed answers with the approval's key over our own lines, joined by a line feed.
func (r *renewal) signed(lines ...string) (string, error) {
	r.keys.Lock()
	defer r.keys.Unlock()
	if r.Now == nil {
		return "", errChip
	}
	signature, err := r.signWith(r.Now, []byte(strings.Join(lines, "\n")))
	return hex.EncodeToString(signature), err
}

// moving: the approval's key gives way to one in the chip at the next approval.
func (r *renewal) moving() bool {
	r.keys.Lock()
	defer r.keys.Unlock()
	return r.Next != nil
}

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
	if r.moving() {
		return nil, refuse(409, "new-key", "this PC is approved once more when its time runs out")
	}
	signature, err := r.signed("wc-renew-v1", r.origin, challenge, machine, name)
	if err != nil {
		return nil, refuse(409, "no-key", "the key of this approval cannot be used")
	}
	return map[string]any{"name": name, "machine_key": machine, "signature": signature}, nil
}

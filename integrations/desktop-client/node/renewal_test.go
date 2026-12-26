package main

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/ed25519"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
	"unsafe"

	"example.com/erp/wc-node/support"
	"golang.org/x/sys/windows"
)

// verified checks a signature with either form of key, as the ERP does (client_renewal.signed).
func verified(key, text, signature string) bool {
	raw, err := hex.DecodeString(signature)
	if point, ok := strings.CutPrefix(key, "p256:"); ok {
		p, _ := hex.DecodeString(point)
		return err == nil && signedByPoint(p, []byte(text), raw)
	}
	public, _ := hex.DecodeString(key)
	return len(public) == ed25519.PublicKeySize && err == nil && ed25519.Verify(public, []byte(text), raw)
}

// signedBy checks a proof as the ERP does: with the key, machine key and name it has on record, and its own address.
func signedBy(key, origin, challenge, machine, name string, proof map[string]any) bool {
	signature, _ := proof["signature"].(string)
	return proof["name"] == name && proof["machine_key"] == machine &&
		verified(key, "wc-renew-v1\n"+origin+"\n"+challenge+"\n"+machine+"\n"+name, signature)
}

// noChip is a PC without a usable chip.
type noChip struct{}

func (noChip) create(string) ([]byte, error)               { return nil, errChip }
func (noChip) sign(string, []byte, []byte) ([]byte, error) { return nil, errChip }
func (noChip) remove(string)                               {}

// fakeChip keeps its keys in memory.
type fakeChip struct {
	mu    sync.Mutex
	keys  map[string]*ecdsa.PrivateKey
	busy  int           // so many signatures fail
	slow  time.Duration // making a key takes this long
	never bool          // it makes none
}

func (c *fakeChip) create(name string) ([]byte, error) {
	time.Sleep(c.slow)
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.never {
		return nil, errChip
	}
	k, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if c.keys == nil {
		c.keys = map[string]*ecdsa.PrivateKey{}
	}
	c.keys[name] = k
	return k.PublicKey.Bytes()
}

func (c *fakeChip) sign(name string, _, text []byte) ([]byte, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	k := c.keys[name]
	if c.busy--; k == nil || c.busy >= 0 {
		return nil, errChip
	}
	digest := sha256.Sum256(text)
	r, s, err := ecdsa.Sign(rand.Reader, k, digest[:])
	return append(r.FillBytes(make([]byte, 32)), s.FillBytes(make([]byte, 32))...), err
}

func (c *fakeChip) remove(name string) { c.mu.Lock(); delete(c.keys, name); c.mu.Unlock() }
func (c *fakeChip) count() int         { c.mu.Lock(); defer c.mu.Unlock(); return len(c.keys) }

const testOrigin = "https://erp.example.test"

var testMachine, testChallenge = strings.Repeat("ab", 16), strings.Repeat("0a", 32)

func newRenewal(t *testing.T, dir string, c chip) *renewal {
	t.Helper()
	store, err := openSealed(dir, nodeFile)
	if err != nil {
		t.Fatal(err)
	}
	r := openRenewal(store, testOrigin, c)
	r.node, r.wait = func() string { return testMachine }, 300*time.Millisecond
	return r
}

// proves: "" when the approval's key proves this PC, else the refusal's code.
func (r *renewal) proves(t *testing.T, key string) string {
	t.Helper()
	proof, err := r.proof(testChallenge)
	if why := (*refusal)(nil); errors.As(err, &why) {
		return why.code
	}
	if err != nil || !signedBy(key, testOrigin, testChallenge, testMachine, hostname(), proof) {
		t.Fatal("the proof:", proof, err)
	}
	return ""
}

func TestKeyInTheChip(t *testing.T) {
	dir, c := t.TempDir(), &fakeChip{}
	r := newRenewal(t, dir, c)
	if r.prepare(); c.count() != 0 || r.proves(t, "") != "no-key" {
		t.Fatal("a key before the first approval")
	}
	r.waits()
	key := r.forApproval()
	if !strings.HasPrefix(key, "p256:04") || len(key) != 135 || r.forApproval() != key || r.proves(t, key) != "" {
		t.Fatal(key)
	}
	r = newRenewal(t, dir, c) // the next start, also while it still waits, and the next approval
	if r.prepare(); r.forApproval() != key || r.proves(t, key) != "" {
		t.Fatal("another key at the next start")
	}
	c.busy = 1
	if r.waits(); r.forApproval() != key || c.count() != 1 {
		t.Fatal("another key because the chip was busy once")
	}
	if fresh := newRenewal(t, t.TempDir(), &fakeChip{}); fresh.forApproval() == key {
		t.Error("two PCs with one key")
	}

	// The chip is cleared: no proof, and nothing takes the key's place before the next approval.
	c.keys = nil
	if r.prepare(); r.proves(t, key) != "no-key" || c.count() != 0 {
		t.Fatal("a silent swap")
	}
	if _, err := r.signed("x"); err == nil {
		t.Fatal("signed with another key")
	}
	r.waits()
	second := r.forApproval()
	if !strings.HasPrefix(second, "p256:") || second == key || r.proves(t, second) != "" {
		t.Fatal(second)
	}
	c.keys, c.never = nil, true // and then it is switched off
	r.waits()
	third := r.forApproval()
	if len(third) != 64 || r.proves(t, third) != "" || newRenewal(t, dir, c).proves(t, third) != "" {
		t.Fatal(third)
	}
}

func TestFromTheOldKeyToTheChip(t *testing.T) {
	seed := make([]byte, ed25519.SeedSize)
	rand.Read(seed)
	old := (&signingKey{Seed: seed}).public()
	begin := func(c chip) (*renewal, string) {
		dir := t.TempDir()
		store, _ := openSealed(dir, nodeFile)
		if err := store.WriteState(renewSeedState, seed); err != nil {
			t.Fatal(err)
		}
		return newRenewal(t, dir, c), dir
	}
	// Without a chip nothing changes, not even at a new approval.
	r, _ := begin(noChip{})
	if r.prepare(); r.proves(t, old) != "" || r.forApproval() != old || r.proves(t, old) != "" {
		t.Fatal("another key without a chip")
	}
	if _, err := r.store.ReadState(renewSeedState); err == nil {
		t.Error("the older entry is still there")
	}
	// With one: no more renewals, one approval, then the chip's key.
	c := &fakeChip{}
	r, dir := begin(c)
	r.prepare()
	r = newRenewal(t, dir, c)
	if r.prepare(); r.proves(t, old) != "new-key" || c.count() != 1 {
		t.Fatal("renewed with the old key, or a key made twice")
	}
	if s, err := r.signed("a", "b"); err != nil || !verified(old, "a\nb", s) {
		t.Fatal("the approval's key is still the old one:", err)
	}
	r.waits()
	if key := r.forApproval(); !strings.HasPrefix(key, "p256:") || r.proves(t, key) != "" || c.count() != 1 {
		t.Fatal(key)
	}
}

func TestAChipThatTakesTooLongOrAStoreThatFails(t *testing.T) {
	c := &fakeChip{slow: 600 * time.Millisecond}
	r := newRenewal(t, t.TempDir(), c)
	r.keys.Lock() // as while a key is made
	r.waits()     // the code on the screen does not wait for it
	r.keys.Unlock()
	if key := r.forApproval(); len(key) != 64 || r.proves(t, key) != "" {
		t.Fatal(key)
	}
	time.Sleep(600 * time.Millisecond)
	until(t, "the late key's end", func() bool { return c.count() == 0 })

	c = &fakeChip{}
	r = newRenewal(t, t.TempDir(), c)
	r.store.path = filepath.Join(t.TempDir(), "gone", "x")
	if key := r.forApproval(); key != "" || c.count() != 0 || r.Now != nil {
		t.Fatal("a key that is not kept:", key)
	}
}

// Windows' real calls, as this user and without a window: on the chip where the machine has a usable one, and on the
// software store everywhere. The keys are deleted at the end.
func TestWindowsKeyStores(t *testing.T) {
	t.Run("chip", func(t *testing.T) { realStore(t, securityChip) })
	t.Run("software", func(t *testing.T) { realStore(t, "Microsoft Software Key Storage Provider") })
}

func realStore(t *testing.T, store keyStore) {
	name := "wc-renewal-test-" + randomHex(8)
	begun := time.Now()
	point, err := store.create(name)
	if err != nil && store == securityChip {
		t.Skip("no usable security chip here")
	}
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { store.remove(name) })
	t.Log("made in", time.Since(begun))
	begun = time.Now()
	text := []byte("any text")
	signature, err := store.sign(name, point, text)
	if err != nil || !signedByPoint(point, text, signature) || signedByPoint(point, []byte("another"), signature) {
		t.Fatal(err)
	}
	t.Log("signed in", time.Since(begun))
	h, err := store.openKey(name)
	if err != nil {
		t.Fatal(err)
	}
	for _, kind := range []string{"ECCPRIVATEBLOB", "PKCS8_PRIVATEKEY", "OpaqueKeyBlob"} {
		blob, _ := windows.UTF16PtrFromString(kind)
		var n uint32
		if call(ncryptExportKey, h, 0, uintptr(unsafe.Pointer(blob)), 0, 0, 0, uintptr(unsafe.Pointer(&n)), ncryptSilent) == nil {
			t.Error("the key can leave as", kind)
		}
	}
	free(h)
	if _, err := store.sign(name, append([]byte{4}, make([]byte, 64)...), text); err == nil {
		t.Error("signed though the key is not the one on record")
	}
	store.remove(name)
	if _, err := store.sign(name, point, text); err == nil {
		t.Error("the key is still there")
	} else {
		t.Log("the test key is deleted")
	}
}

// The questions of CONTRACT.md, section 17, with the ERP side's own values (tests/test_support_help.py).
func TestViewCalls(t *testing.T) {
	r := newRenewal(t, t.TempDir(), noChip{})
	r.origin, r.node = "https://desk.example.com", func() string { return strings.Repeat("b", 32) }
	r.Now = &signingKey{Seed: bytes.Repeat([]byte{7}, 32)}
	view, challenge := strings.Repeat("c", 32), strings.Repeat("d", 64)
	if got, _ := r.signed("wc-support-view-v1", r.origin, r.node(), "wc-0123abcd", view); got != "e8fb8b963a4ff688ed28e612e221a60b8e888c89e7ae7609b2f558e3b56fd9d26ac8097f021cb1f9b9400fa05d864bb2515811b9dd15d0815fd6246edbc7f104" {
		t.Error("view:", got)
	}
	if got, _ := r.signed("wc-support-answer-v1", r.origin, r.node(), "wc-0123abcd", view, challenge, "allow"); got != "5255728d9f9c541f781f0462d33c7101dc6d4a8066d3eeb17b66c58b6b56d8c2b0e20bc225169355876446a9fcd3b0ec3e3ef8612c6b4bc83568792a377bd90f" {
		t.Error("answer:", got)
	}
	var answer string
	status, asked := 200, 0
	var fail error
	calls := viewCalls{r, func(url string, body []byte) (int, []byte, error) {
		asked++
		var q map[string]string
		if json.Unmarshal(body, &q) != nil || q["machine_key"] != r.node() || q["name"] != hostname() || q["view"] != view {
			t.Errorf("asked %s %s", url, body)
		}
		word, more, n := "wc-support-view-v1", "", 4
		if url == r.origin+answerMethod {
			word, more, n = "wc-support-answer-v1", "\n"+challenge+"\nallow", 6
		} else if url != r.origin+viewMethod {
			t.Error(url)
		}
		if len(q) != n || !verified(r.Now.public(), word+"\nhttps://desk.example.com\n"+r.node()+"\n"+hostname()+"\n"+view+more, q["signature"]) {
			t.Errorf("signed otherwise: %s", body)
		}
		return status, []byte(answer), fail
	}}
	answer = `{"message":{"ok":true,"allowed":true,"state":"taken","helper":"Priya","secret_sha256":"x","challenge":"y","seconds":5,"answer_seconds":30,"reason":""}}`
	if s, err := calls.View(t.Context(), view); err != nil || s != (support.State{Allowed: true, State: "taken", Helper: "Priya", SecretSHA256: "x", Challenge: "y", Seconds: 5, AnswerSeconds: 30}) {
		t.Fatalf("%+v %v", s, err)
	}
	for a, usable := range map[string]bool{
		`{"message":{"ok":true,"allowed":false,"state":"ended","reason":"lost"}}`: true, `{"message":{"ok":false,"code":"not_known"}}`: true,
		`{"message":{"ok":false,"code":"bad_proof"}}`: false, `{"message":{"ok":false,"allowed":true}}`: false, `{"message":{"ok":true}}`: false,
		`{"message":{"ok":true,"allowed":"yes"}}`: false, `{"ok":true,"allowed":true}`: false, `<html>`: false, ``: false, `{"message":null}`: false,
	} {
		answer = a
		if s, err := calls.View(t.Context(), view); s.Allowed || (err == nil) != usable {
			t.Error(a, "gave", s, err)
		}
		if ok, _ := calls.Answer(t.Context(), view, challenge, "allow"); ok && !strings.Contains(a, `"ok":true,`) && !strings.Contains(a, `{"ok":true}`) {
			t.Error(a, "was taken as done")
		}
	}
	answer, status = `{"message":{"ok":true,"allowed":true}}`, 500
	if _, err := calls.View(t.Context(), view); err == nil {
		t.Error("status 500 counted")
	}
	status, fail = 200, errors.New("down")
	if _, err := calls.View(t.Context(), view); err == nil {
		t.Error("a failure counted")
	}
	fail = nil
	before := asked
	for _, bad := range []string{"", view + "\nx", strings.ToUpper(view), view[1:]} {
		if _, err := calls.View(t.Context(), bad); err == nil {
			t.Error("asked for", bad)
		}
		if ok, err := calls.Answer(t.Context(), bad, challenge, "allow"); ok || err == nil {
			t.Error("answered", bad)
		}
	}
	calls.Answer(t.Context(), view, "x\ny", "allow")
	r.node = func() string { return "" }
	calls.View(t.Context(), view)
	if asked != before {
		t.Error("asked for what cannot be signed, or without a place on the network")
	}
}

func TestRenewalProof(t *testing.T) {
	const origin = testOrigin
	dir := t.TempDir()
	store, err := openSealed(dir, nodeFile)
	if err != nil {
		t.Fatal(err)
	}
	r := openRenewal(store, origin, noChip{})
	key := r.forApproval()
	code := func(challenge string) string {
		_, err := r.proof(challenge)
		var why *refusal
		errors.As(err, &why)
		return why.code
	}
	challenge := strings.Repeat("0a", 32)
	if code(challenge) != "not-ready" { // not joined yet: no machine key
		t.Error("a proof without a machine key")
	}
	machine := strings.Repeat("ab", 16)
	r.node = func() string { return machine }
	proof, err := r.proof(challenge)
	if err != nil || !signedBy(key, origin, challenge, machine, hostname(), proof) {
		t.Fatal(proof, err)
	}
	if signedBy(key, "https://other.example.test", challenge, machine, hostname(), proof) || signedBy(key, origin, strings.Repeat("0b", 32), machine, hostname(), proof) {
		t.Error("good for another site or another challenge")
	}
	for _, bad := range []string{"", "0a", strings.ToUpper(challenge), challenge + "\n", challenge + "00", "wc-renew-v1\n" + challenge} {
		if code(bad) != "bad-request" {
			t.Errorf("signed %q", bad)
		}
	}

	// The same key at the next start; another store has another one.
	store, _ = openSealed(dir, nodeFile)
	if again := openRenewal(store, origin, noChip{}); again.forApproval() != key {
		t.Error("another key at the next start")
	}
	fresh, _ := openSealed(t.TempDir(), nodeFile)
	if other := openRenewal(fresh, origin, noChip{}); other.forApproval() == key {
		t.Error("two PCs with one key")
	}

	for range proofsPerMin {
		r.proof(challenge)
	}
	if code(challenge) != "too-many" {
		t.Error("no limit")
	}
	r.now = func() time.Time { return time.Now().Add(61 * time.Second) }
	if _, err := r.proof(challenge); err != nil {
		t.Error("a minute later:", err)
	}
}

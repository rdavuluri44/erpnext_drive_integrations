package main

import (
	"crypto/ed25519"
	"encoding/hex"
	"errors"
	"strings"
	"testing"
	"time"
)

// signedBy checks a proof as the ERP does: with the key, machine key and name it has on record, and its own address.
func signedBy(key, origin, challenge, machine, name string, proof map[string]any) bool {
	public, _ := hex.DecodeString(key)
	signature, _ := hex.DecodeString(proof["signature"].(string))
	return len(public) == ed25519.PublicKeySize && proof["name"] == name && proof["machine_key"] == machine &&
		ed25519.Verify(public, []byte("wc-renew-v1\n"+origin+"\n"+challenge+"\n"+machine+"\n"+name), signature)
}

func TestRenewalProof(t *testing.T) {
	const origin = "https://erp.example.test"
	dir := t.TempDir()
	store, err := openSealed(dir, nodeFile)
	if err != nil {
		t.Fatal(err)
	}
	r, err := openRenewal(store, origin)
	if err != nil {
		t.Fatal(err)
	}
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
	if err != nil || !signedBy(r.public(), origin, challenge, machine, hostname(), proof) {
		t.Fatal(proof, err)
	}
	if signedBy(r.public(), "https://other.example.test", challenge, machine, hostname(), proof) || signedBy(r.public(), origin, strings.Repeat("0b", 32), machine, hostname(), proof) {
		t.Error("good for another site or another challenge")
	}
	for _, bad := range []string{"", "0a", strings.ToUpper(challenge), challenge + "\n", challenge + "00", "wc-renew-v1\n" + challenge} {
		if code(bad) != "bad-request" {
			t.Errorf("signed %q", bad)
		}
	}

	// The same key at the next start; another store has another one.
	store, _ = openSealed(dir, nodeFile)
	if again, err := openRenewal(store, origin); err != nil || again.public() != r.public() {
		t.Error("another key at the next start", err)
	}
	fresh, _ := openSealed(t.TempDir(), nodeFile)
	if other, _ := openRenewal(fresh, origin); other.public() == r.public() {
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

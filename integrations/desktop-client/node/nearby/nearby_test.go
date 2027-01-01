package nearby

import (
	"bytes"
	"encoding/hex"
	"fmt"
	"strings"
	"testing"
)

func ours(n ...byte) []byte { return append(bytes.Clone(service), n...) }

func TestServiceNumber(t *testing.T) {
	want, _ := hex.DecodeString(strings.ReplaceAll("7e070982-9b7f-415a-a6c6-ebe66a2a5956", "-", ""))
	for i, b := range want {
		if service[15-i] != b {
			t.Fatalf("byte %d of the service's number is wrong", i)
		}
	}
}

func TestOnlyExactlyOurSectionHasANumber(t *testing.T) {
	good := ours(1, 2, 3, 4, 5, 6, 7, 8)
	if n, ok := numberIn(good); !ok || !bytes.Equal(n[:], good[16:]) {
		t.Fatal("our own section was not read")
	}
	other := bytes.Clone(good)
	other[15] ^= 1
	for name, b := range map[string][]byte{"nothing": nil, "no number": ours(), "one byte short": good[:23], "one byte more": append(bytes.Clone(good), 9), "another service": other} {
		if _, ok := numberIn(b); ok {
			t.Errorf("%s was taken for a number", name)
		}
	}
}

func TestTheNumberIsNeverPrinted(t *testing.T) {
	n, _ := numberIn(ours(0xde, 0xde, 0xde, 0xde, 0xde, 0xde, 0xde, 0xde))
	for _, f := range []string{"%v", "%+v", "%#v", "%s", "%x", "%X", "%q", "%d"} {
		said := strings.ToLower(fmt.Sprintf(f, n) + fmt.Sprintf(f, struct{ N Number }{n}) + fmt.Sprintf(f, []Number{n}))
		if strings.Contains(said, "dede") || strings.Contains(said, "0xde") || strings.Contains(said, "222") {
			t.Errorf("%s prints it: %s", f, said)
		}
	}
}

func TestWhyStopped(t *testing.T) {
	for code, want := range map[int32]string{0: "ended", 1: "no_radio", 2: "radio_busy", 5: "policy", 7: "switched_off", 8: "consent", 9: "not_supported", 10: "other", -1: "other"} {
		if got := whyStopped(code); got != want {
			t.Errorf("%d: %s, not %s", code, got, want)
		}
	}
}

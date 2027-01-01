// Package nearby hears the number that a phone beside this computer sends by Bluetooth while its person signs in here
// (P422). It only listens: no pairing, no connection, no question of Windows' own, no administrator rights. The number
// is a secret of a few seconds: it stands in no log and in no error of this package.
package nearby

import (
	"bytes"
	"fmt"
	"io"
)

// The phone sends 24 bytes as service data: our service's number, 7e070982-9b7f-415a-a6c6-ebe66a2a5956, its last byte
// first as Bluetooth has it, then the 8 bytes of the number.
const serviceData = 0x21

var service = []byte{0x56, 0x59, 0x2a, 0x6a, 0xe6, 0xeb, 0xc6, 0xa6, 0x5a, 0x41, 0x7f, 0x9b, 0x82, 0x09, 0x07, 0x7e}

// Number is the number a phone sends.
type Number [8]byte

// Format keeps the number out of every log and every error, whoever prints it and however.
func (Number) Format(f fmt.State, _ rune) { _, _ = io.WriteString(f, "(a number)") }

// numberIn takes the number out of one service data section; anything that is not exactly ours is no number.
func numberIn(section []byte) (n Number, ok bool) {
	if len(section) != len(service)+len(n) || !bytes.HasPrefix(section, service) {
		return n, false
	}
	copy(n[:], section[len(service):])
	return n, true
}

// Why Windows does not listen, as its own number in the event; the words are ours and go into the log.
func whyStopped(code int32) string {
	words := []string{"ended", "no_radio", "radio_busy", "other", "other", "policy", "not_supported", "switched_off", "consent", "not_supported"}
	if code < 0 || int(code) >= len(words) {
		return "other"
	}
	return words[code]
}

package wcu

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base32"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"io"
	"math/big"
	"strings"
	"time"
	"unicode/utf8"
)

// What an administrator's phone signed, read here again. The phone app signs every settings change with the key in its
// secure chip: "unformat-decision-v1\n" and a small document with the person, the call and the SHA-256 of the exact
// request. The request's "value" is the very text the phone showed. So the PC works that text out of the list by itself
// and takes nothing else: whoever stands between the phone and the PC, our own ERP too, cannot give it another list.
// The ERP makes the same texts: erpnext_drive_integrations/desktop_updates/rules.py. Change both or neither; the file
// testdata/approvals.json is checked by both sides' tests.

const (
	decisionHead = "unformat-decision-v1\n"
	approvalCall = "erpnext_drive_integrations.custom_hr.api.admin_setting_set"
	approvalPage = "desktop_updates"
	keyRelease   = "release"
	keyPhones    = "phones"

	approvalDays = 60             // an approval counts for so long, whatever the list says
	offsetMax    = 24 * time.Hour // how far the phone's own clock may be from the server's
	serialAhead  = 24 * time.Hour // a serial is the clock's seconds: one from far ahead would block every later list
	bodyMax      = 32 << 10
	signedMax    = 8 << 10
	phonesMax    = 20
	chainMax     = 500
)

// Approval is what the phone sent, byte for byte.
type Approval struct {
	Body      string `json:"body"`      // base64 of the exact request body
	Signed    string `json:"signed"`    // the signed document as in the header X-Signed-Decision, base64url
	Signature string `json:"signature"` // base64url; DER as Android gives it, or r and s side by side
}

// Phones is the list of the phones whose approval counts. The first one lies in config.json; every later one is approved
// by a phone of the one before it, which it names in Prev.
type Phones struct {
	V       int      `json:"v"`
	Product string   `json:"product"`
	Channel string   `json:"channel"`
	Serial  int64    `json:"serial"`
	Prev    string   `json:"prev,omitempty"` // SHA-256 of the list before it
	Phones  []string `json:"phones"`         // base64 of each public key (SubjectPublicKeyInfo), in order, none twice
}

// Release is what a finished build hands to the ERP; the ERP makes the lists from it.
type Release struct {
	V       int     `json:"v"`
	Product string  `json:"product"`
	Channel string  `json:"channel"`
	Version string  `json:"version"`
	Engine  string  `json:"engine"`
	Phones  string  `json:"phones"` // SHA-256 of the trusted_phones inside: must be a list the ERP knows
	Package Package `json:"package"`
}

// Link is one step of the chain.
type Link struct {
	List     string   `json:"list"` // base64 of the exact bytes
	Approval Approval `json:"approval"`
}

// envelope is the second line of an update list.
type envelope struct {
	Chain    []Link   `json:"chain"`
	Approval Approval `json:"approval"`
}

// written gives the one form in which a list counts: no spaces, the fields in our order. Whatever reads differently in
// another program (a field twice, a second spelling, bytes behind the end) is not this form.
func written(v any) []byte {
	data, _ := json.Marshal(v)
	return data
}

func readExact(data []byte, v any) bool {
	return json.Unmarshal(data, v) == nil && bytes.Equal(written(v), data)
}

// decode reads base64 in its one spelling; Go's own reader would skip line breaks.
func decode(e *base64.Encoding, s string) ([]byte, error) {
	if strings.ContainsAny(s, "\r\n") {
		return nil, Error("list_damaged")
	}
	return e.Strict().DecodeString(s)
}

func hexSum(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

var codeLetters = base32.NewEncoding("0123456789ABCDEFGHJKMNPQRSTVWXYZ").WithPadding(base32.NoPadding)

// ShortCode is the first 80 bits of a SHA-256 as a person compares them: 7F3K-92QM-4T6P-XW2H. No I, L, O or U.
func ShortCode(sum string) string {
	raw, err := hex.DecodeString(sum)
	if err != nil || len(raw) != sha256.Size {
		return ""
	}
	s := codeLetters.EncodeToString(raw[:10])
	return s[:4] + "-" + s[4:8] + "-" + s[8:12] + "-" + s[12:]
}

// Shown is the text the phone shows, and signs, for an update list. All that the list can do to a PC is in it.
func (l List) Shown() string {
	pause := "none"
	switch {
	case l.Paused && l.PausedBelow != "":
		pause = "every version, and later still every version older than " + l.PausedBelow
	case l.Paused:
		pause = "every version"
	case l.PausedBelow != "":
		pause = "every version older than " + l.PausedBelow
	}
	lines := []string{l.Product + " " + l.Version, "Code " + ShortCode(l.Package.SHA256), "Channel " + l.Channel, "Pause: " + pause}
	if l.TooOldAfter != "" {
		lines = append(lines, "Older versions stop after "+l.TooOldAfter)
	}
	return strings.Join(append(lines, "List "+hexSum(written(l))), "\n")
}

// Shown is the same for a list of phones.
func (p Phones) Shown() string {
	lines := []string{"Phones that approve updates of " + p.Product, "Channel " + p.Channel}
	for _, code := range p.Codes() {
		lines = append(lines, "Phone "+code)
	}
	return strings.Join(append(lines, "List "+p.Sum()), "\n")
}

// Codes are the phones' short codes, as the phone and the build show them.
func (p Phones) Codes() []string {
	var codes []string
	for _, k := range p.Phones {
		raw, _ := base64.StdEncoding.DecodeString(k)
		codes = append(codes, ShortCode(hexSum(raw)))
	}
	return codes
}

func (p Phones) Sum() string { return hexSum(written(p)) }

// valid: for this product and channel, with 1 to 20 real P-256 keys in order, so none is in it twice.
func (p Phones) valid(c Config) bool {
	if p.V != 1 || p.Product != c.Product || p.Channel != c.Channel || p.Serial <= 0 || len(p.Phones) == 0 || len(p.Phones) > phonesMax {
		return false
	}
	for i, k := range p.Phones {
		if phoneKey(k) == nil || (i > 0 && p.Phones[i-1] >= k) {
			return false
		}
	}
	return true
}

func phoneKey(text string) *ecdsa.PublicKey {
	raw, err := decode(base64.StdEncoding, text)
	if err != nil {
		return nil
	}
	any, err := x509.ParsePKIXPublicKey(raw)
	key, ok := any.(*ecdsa.PublicKey)
	if err != nil || !ok || key.Curve != elliptic.P256() {
		return nil
	}
	if same, err := x509.MarshalPKIXPublicKey(key); err != nil || !bytes.Equal(same, raw) { // one key, one spelling
		return nil
	}
	return key
}

func signedBy(key *ecdsa.PublicKey, message, sig []byte) bool {
	sum := sha256.Sum256(message)
	if len(sig) == 64 && ecdsa.Verify(key, sum[:], new(big.Int).SetBytes(sig[:32]), new(big.Int).SetBytes(sig[32:])) {
		return true
	}
	return ecdsa.VerifyASN1(key, sum[:], sig)
}

// flat reads one JSON object without anything inside its values, and refuses what two programs could read in two ways:
// a name twice, bytes behind the end, broken letters.
func flat(data []byte) (map[string]any, bool) {
	if !utf8.Valid(data) {
		return nil, false
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.UseNumber()
	if t, err := d.Token(); err != nil || t != json.Delim('{') {
		return nil, false
	}
	out := map[string]any{}
	for d.More() {
		name, err := d.Token()
		n, ok := name.(string)
		if _, twice := out[n]; err != nil || !ok || twice {
			return nil, false
		}
		value, err := d.Token()
		if _, inside := value.(json.Delim); err != nil || inside {
			return nil, false
		}
		out[n] = value
	}
	if t, err := d.Token(); err != nil || t != json.Delim('}') || d.InputOffset() != int64(len(data)) {
		return nil, false
	}
	if _, err := d.Token(); err != io.EOF {
		return nil, false
	}
	return out, true
}

func text(m map[string]any, name string) string { s, _ := m[name].(string); return s }

// check tells whether one of these phones approved exactly this text, and when, by the phone's clock corrected as the
// ERP does it. The signature comes first: nothing of the rest is read before it holds.
func (a Approval) check(phones Phones, key, shown string) (time.Time, error) {
	bad := Error("approval_damaged")
	body, err1 := decode(base64.StdEncoding, a.Body)
	document, err2 := decode(base64.RawURLEncoding, a.Signed)
	sig, err3 := decode(base64.RawURLEncoding, a.Signature)
	if err1 != nil || err2 != nil || err3 != nil || len(body) == 0 || len(body) > bodyMax || len(document) > signedMax {
		return time.Time{}, bad
	}
	message := append([]byte(decisionHead), document...)
	good := false
	for _, k := range phones.Phones {
		if pub := phoneKey(k); pub != nil && signedBy(pub, message, sig) {
			good = true
		}
	}
	if !good {
		return time.Time{}, Error("approval_unknown")
	}
	doc, ok := flat(document)
	if !ok {
		return time.Time{}, bad
	}
	if text(doc, "method") != approvalCall || text(doc, "user") == "" || text(doc, "body_sha256") != hexSum(body) {
		return time.Time{}, Error("approval_other")
	}
	sent, ok := flat(body)
	if !ok {
		return time.Time{}, bad
	}
	// computer_request: only then the phone showed our text on the page for a change started on a computer.
	if text(sent, "page") != approvalPage || text(sent, "key") != key || text(sent, "value") != shown ||
		text(sent, "computer_request") == "" || text(sent, "request_id") == "" || text(sent, "request_id") != text(doc, "request_id") {
		return time.Time{}, Error("approval_other")
	}
	at, err := time.Parse(time.RFC3339, text(doc, "signed_at"))
	if err != nil {
		return time.Time{}, bad
	}
	if off, there := doc["clock_offset_s"]; there && off != nil {
		n, ok := off.(json.Number)
		s, err := n.Float64()
		if !ok || err != nil || s > offsetMax.Seconds() || s < -offsetMax.Seconds() {
			return time.Time{}, Error("approval_clock")
		}
		at = at.Add(time.Duration(s * float64(time.Second)))
	}
	return at, nil
}

// follow goes along the chain from the list of phones this PC knows. It gives the newest one that a phone of the one
// before it approved; a removed phone therefore cannot add anything to a PC that has read its removal.
func follow(known Phones, chain []Link, c Config, now time.Time) (Phones, error) {
	if len(chain) > chainMax {
		return known, Error("chain_broken")
	}
	for _, link := range chain {
		data, err := decode(base64.StdEncoding, link.List)
		var next Phones
		if err != nil || !readExact(data, &next) {
			return known, Error("chain_broken")
		}
		if next.Serial <= known.Serial { // older than what this PC knows, or the same
			continue
		}
		if next.Prev != known.Sum() || !next.valid(c) {
			return known, Error("chain_broken")
		}
		at, err := link.Approval.check(known, keyPhones, next.Shown())
		if err != nil {
			return known, err
		}
		if err := inTime(at, next.Serial, now); err != nil {
			return known, err
		}
		known = next
	}
	return known, nil
}

// inTime: nothing from the future, neither by the phone's clock nor by the serial.
func inTime(at time.Time, serial int64, now time.Time) error {
	if at.After(now.Add(clockLeeway)) {
		return Error("list_not_yet")
	}
	if serial > at.Add(serialAhead).Unix() {
		return Error("list_invalid")
	}
	return nil
}

// Publish puts the file together that the PCs read.
func Publish(l List, a Approval, chain []Link) []byte {
	if chain == nil {
		chain = []Link{}
	}
	return bytes.Join([][]byte{[]byte(listHead), written(envelope{chain, a}), written(l)}, []byte("\n"))
}

// NewLink is one approved list of phones, ready for the chain.
func NewLink(p Phones, a Approval) Link {
	return Link{base64.StdEncoding.EncodeToString(written(p)), a}
}

package wcu

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"math/big"
	"sort"
	"time"
)

// Phone is a stand-in for an administrator's phone, for tests and for the trial channel. Its key is a throw-away one: it
// counts only on a PC whose settings name it. No program that we ship uses this file.
type Phone struct {
	Key  *ecdsa.PrivateKey
	User string
	Pair bool // sign with r and s side by side instead of DER
}

func NewPhone() *Phone {
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		panic(err)
	}
	return &Phone{Key: key, User: "admin@example.com"}
}

func (p *Phone) Public() string {
	raw, _ := x509.MarshalPKIXPublicKey(&p.Key.PublicKey)
	return base64.StdEncoding.EncodeToString(raw)
}

// TrustedPhones is a first list, as config.json holds it.
func TrustedPhones(product, channel string, serial int64, phones ...*Phone) Phones {
	p := Phones{V: 1, Product: product, Channel: channel, Serial: serial, Phones: []string{}}
	for _, each := range phones {
		p.Phones = append(p.Phones, each.Public())
	}
	sort.Strings(p.Phones)
	return p
}

// Next is a later list, for the same product.
func (p Phones) Next(serial int64, phones ...*Phone) Phones {
	n := TrustedPhones(p.Product, p.Channel, serial, phones...)
	n.Prev = p.Sum()
	return n
}

func (p *Phone) Approve(l List, at time.Time) Approval { return p.Send(keyRelease, l.Shown(), at) }

func (p *Phone) ApprovePhones(l Phones, at time.Time) Approval {
	return p.Send(keyPhones, l.Shown(), at)
}

// Send makes the request as the phone app does: the names in order, and the document's six fields.
func (p *Phone) Send(key, value string, at time.Time) Approval {
	body, _ := json.Marshal(map[string]string{"before": "", "computer_request": "AAAAAAAAAAAAAAAAAAAAAA", "key": key,
		"page": approvalPage, "reason": "a test", "request_id": "test-1", "value": value})
	return p.SignBody(body, map[string]any{"user": p.User, "method": approvalCall, "request_id": "test-1",
		"signed_at": at.Format(time.RFC3339), "clock_offset_s": 0})
}

// SignBody signs any body and document; the body's sum is added when the document has none.
func (p *Phone) SignBody(body []byte, document map[string]any) Approval {
	if _, ok := document["body_sha256"]; !ok {
		document["body_sha256"] = hexSum(body)
	}
	data, _ := json.Marshal(document)
	return p.SignBytes(body, data)
}

func (p *Phone) SignBytes(body, document []byte) Approval {
	sum := sha256.Sum256(append([]byte(decisionHead), document...))
	var sig []byte
	if p.Pair {
		r, s, _ := ecdsa.Sign(rand.Reader, p.Key, sum[:])
		sig = append(fill(r), fill(s)...)
	} else {
		sig, _ = ecdsa.SignASN1(rand.Reader, p.Key, sum[:])
	}
	return Approval{base64.StdEncoding.EncodeToString(body), base64.RawURLEncoding.EncodeToString(document), base64.RawURLEncoding.EncodeToString(sig)}
}

func fill(n *big.Int) []byte { return n.FillBytes(make([]byte, 32)) }

// SerialOf reads the serial of a published list without checking it; 0 when there is none.
func SerialOf(file []byte) int64 {
	var l List
	json.Unmarshal(file[bytes.LastIndexByte(file, '\n')+1:], &l)
	return l.Serial
}

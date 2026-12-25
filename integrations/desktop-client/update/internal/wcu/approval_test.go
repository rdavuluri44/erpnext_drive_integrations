package wcu

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"os"
	"strings"
	"testing"
	"time"
)

// What the ERP's own tests wrote with the phone app's form of a request: both sides must read it alike.
func TestTheSameAsTheERP(t *testing.T) {
	data, err := os.ReadFile("testdata/approvals.json")
	if err != nil {
		t.Fatal(err)
	}
	var v struct {
		Config  json.RawMessage
		Now     time.Time
		File    string
		Release string
		Phones  string
		Codes   map[string]string
	}
	if err := json.Unmarshal(data, &v); err != nil {
		t.Fatal(err)
	}
	c, err := ParseConfig(v.Config)
	if err != nil {
		t.Fatal(err)
	}
	l, phones, err := ReadList([]byte(v.File), c, c.Phones, v.Now)
	if err != nil {
		t.Fatal(err)
	}
	if l.Shown() != v.Release || phones.Shown() != v.Phones || phones.Serial <= c.Phones.Serial {
		t.Errorf("another text:\n%s\n%s", l.Shown(), phones.Shown())
	}
	if len(v.Codes) == 0 {
		t.Error("no codes")
	}
	for sum, code := range v.Codes {
		if ShortCode(sum) != code {
			t.Errorf("%s: %s, not %s", sum, ShortCode(sum), code)
		}
	}
}

type approvalWorld struct {
	c     Config
	phone *Phone
	l     List
}

func newApprovals() approvalWorld {
	phone := NewPhone()
	c := Config{Product: "stand-in", Channel: "stable", Phones: TrustedPhones("stand-in", "stable", 1, phone)}
	return approvalWorld{c, phone, List{V: 2, Product: "stand-in", Channel: "stable", Serial: day.Unix(), Version: "1.2.0", Issued: day,
		Expires: day.AddDate(0, 0, 60), Package: Package{"wc-1.2.0.zip", 1000, strings.Repeat("ab", 32)}}}
}

func (w approvalWorld) read(a Approval, chain ...Link) error {
	return third(ReadList(Publish(w.l, a, chain), w.c, w.c.Phones, day))
}

func (w approvalWorld) body(change map[string]any) []byte {
	m := map[string]any{"before": "", "computer_request": "AAAAAAAAAAAAAAAAAAAAAA", "key": "release", "page": "desktop_updates",
		"reason": "a test", "request_id": "test-1", "value": w.l.Shown()}
	for k, v := range change {
		m[k] = v
	}
	data, _ := json.Marshal(m)
	return data
}

func document(change map[string]any) map[string]any {
	m := map[string]any{"user": "admin@example.com", "method": approvalCall, "request_id": "test-1", "signed_at": day.Format(time.RFC3339)}
	for k, v := range change {
		m[k] = v
	}
	return m
}

func TestWhatThePhoneSigned(t *testing.T) {
	w := newApprovals()
	for _, pair := range []bool{false, true} {
		w.phone.Pair = pair
		code(t, "a good approval", w.read(w.phone.SignBody(w.body(nil), document(nil))), "ok")
	}
	w.phone.Pair = false
	other := w.l
	other.Serial++
	for _, c := range []struct {
		what           string
		body, document map[string]any
		want           string
	}{
		{"another setting's page", map[string]any{"page": "security"}, nil, "approval_other"},
		{"the phones' key", map[string]any{"key": "phones"}, nil, "approval_other"},
		{"another list", map[string]any{"value": other.Shown()}, nil, "approval_other"},
		{"a value that is no text", map[string]any{"value": 5}, nil, "approval_other"},
		{"nothing from a computer", map[string]any{"computer_request": nil}, nil, "approval_other"},
		{"another request", map[string]any{"request_id": "test-2"}, nil, "approval_other"},
		{"no request", map[string]any{"request_id": ""}, map[string]any{"request_id": ""}, "approval_other"},
		{"something inside", map[string]any{"more": map[string]any{"value": "x"}}, nil, "approval_damaged"},
		{"another call", nil, map[string]any{"method": "erpnext_drive_integrations.custom_hr.api.leave_decide"}, "approval_other"},
		{"nobody", nil, map[string]any{"user": ""}, "approval_other"},
		{"another body", nil, map[string]any{"body_sha256": strings.Repeat("0", 64)}, "approval_other"},
		{"no time", nil, map[string]any{"signed_at": ""}, "approval_damaged"},
		{"a time without a zone", nil, map[string]any{"signed_at": "2027-01-10T12:00:00"}, "approval_damaged"},
		{"a new field of the app", map[string]any{"later": "x"}, map[string]any{"later": "x"}, "ok"},
		{"the phone's clock is wrong, and it says so", nil, map[string]any{"signed_at": day.Add(-10 * time.Hour).Format(time.RFC3339), "clock_offset_s": 36000}, "ok"},
		{"no offset", nil, map[string]any{"clock_offset_s": nil}, "ok"},
		{"a clock that is a year wrong", nil, map[string]any{"clock_offset_s": 366 * 86400}, "approval_clock"},
		{"an offset as text", nil, map[string]any{"clock_offset_s": "0"}, "approval_clock"},
		{"tomorrow and later", nil, map[string]any{"signed_at": day.Add(25 * time.Hour).Format(time.RFC3339)}, "list_not_yet"},
		{"61 days ago", nil, map[string]any{"signed_at": day.AddDate(0, 0, -61).Format(time.RFC3339)}, "list_invalid"}, // the serial is later than it
	} {
		code(t, c.what, w.read(w.phone.SignBody(w.body(c.body), document(c.document))), c.want)
	}
	// Bytes that two programs could read in two ways, all with a good signature.
	good := string(w.body(nil))
	doc := func(body string) []byte {
		data, _ := json.Marshal(document(map[string]any{"body_sha256": hexSum([]byte(body))}))
		return data
	}
	for what, body := range map[string]string{
		"a name twice":              `{"page":"other",` + good[1:],
		"a name twice, spelt apart": `{"p\u0061ge":"other",` + good[1:],
		"bytes behind the end":      good + " ",
		"a second object":           good + good,
		"cut off":                   good[:len(good)-1],
		"broken letters":            strings.Replace(good, "a test", "a \xff test", 1),
		"a list":                    "[" + good + "]",
		"nothing":                   "null",
	} {
		code(t, what, w.read(w.phone.SignBytes([]byte(body), doc(body))), "approval_damaged")
	}
	d := string(doc(good))
	for _, bad := range []string{`{"method":"x",` + d[1:], d + "\n", d[:len(d)-1]} {
		code(t, "the document: "+bad[:20], w.read(w.phone.SignBytes([]byte(good), []byte(bad))), "approval_damaged")
	}
	a := w.phone.SignBody(w.body(nil), document(nil))
	for what, change := range map[string]func(*Approval){
		"no signature":            func(a *Approval) { a.Signature = "" },
		"another letter":          func(a *Approval) { a.Signature = "AAAA" + a.Signature[4:] },
		"bytes at the signature":  func(a *Approval) { a.Signature += "AAAA" },
		"a signature of the body": func(a *Approval) { a.Signed = base64.RawURLEncoding.EncodeToString(w.body(nil)) },
	} {
		b := a
		change(&b)
		code(t, what, w.read(b), "approval_unknown")
	}
	b := a
	b.Body = ""
	code(t, "no body", w.read(b), "approval_damaged")
}

// All that a list can do to a PC is in the text on the phone, so a list that differs in anything needs its own approval.
func TestTheTextNamesEverything(t *testing.T) {
	w := newApprovals()
	a := w.phone.Approve(w.l, day)
	seen := map[string]bool{w.l.Shown(): true}
	for what, change := range map[string]func(*List){
		"serial":       func(l *List) { l.Serial++ },
		"version":      func(l *List) { l.Version = "1.2.1" },
		"issued":       func(l *List) { l.Issued = l.Issued.Add(-time.Second) },
		"expires":      func(l *List) { l.Expires = l.Expires.Add(-time.Second) },
		"too_old":      func(l *List) { l.TooOldAfter = "2027-01-31" },
		"paused":       func(l *List) { l.Paused = true },
		"paused_below": func(l *List) { l.PausedBelow = "1.1" },
		"name":         func(l *List) { l.Package.Name = "wc-1.2.1.zip" },
		"size":         func(l *List) { l.Package.Size++ },
		"sha256":       func(l *List) { l.Package.SHA256 = strings.Repeat("cd", 32) },
	} {
		l := w.l
		change(&l)
		if seen[l.Shown()] {
			t.Error(what, "is not in the text")
		}
		seen[l.Shown()] = true
		code(t, what, third(ReadList(Publish(l, a, nil), w.c, w.c.Phones, day)), "approval_other")
	}
	for _, line := range strings.Split(w.l.Shown(), "\n") {
		if strings.TrimSpace(line) == "" || len(line) > 80 {
			t.Errorf("a line that reads badly: %q", line)
		}
	}
}

func TestTheChainOfPhones(t *testing.T) {
	w := newApprovals()
	a, b, thief := w.phone, NewPhone(), NewPhone()
	at := func(h int) time.Time { return day.Add(time.Duration(h-20) * time.Hour) }
	first := w.c.Phones
	both := first.Next(at(1).Unix(), a, b)
	onlyB := both.Next(at(2).Unix(), b)
	link := func(p Phones, by *Phone, h int) Link { return NewLink(p, by.ApprovePhones(p, at(h))) }
	l1, l2 := link(both, a, 1), link(onlyB, b, 2)
	code(t, "a second phone", w.read(b.Approve(w.l, day), l1), "ok")
	code(t, "the first one still counts", w.read(a.Approve(w.l, day), l1), "ok")
	code(t, "the new phone, and nobody approved it", w.read(b.Approve(w.l, day)), "approval_unknown")
	code(t, "removed", w.read(a.Approve(w.l, day), l1, l2), "approval_unknown")
	code(t, "the one that stayed", w.read(b.Approve(w.l, day), l1, l2), "ok")
	code(t, "a step is missing", w.read(b.Approve(w.l, day), l2), "chain_broken")
	code(t, "a phone lets itself in", w.read(thief.Approve(w.l, day), link(first.Next(at(1).Unix(), a, thief), thief, 1)), "approval_unknown")
	code(t, "an update's approval for phones", w.read(b.Approve(w.l, day), NewLink(both, a.Send(keyRelease, both.Shown(), at(1)))), "approval_other")
	code(t, "an approval for another list of phones", w.read(b.Approve(w.l, day), NewLink(both, a.ApprovePhones(first.Next(at(1).Unix(), a, thief), at(1)))), "approval_other")
	for what, change := range map[string]func(*Phones){
		"for another product": func(p *Phones) { p.Product = "other" },
		"for another channel": func(p *Phones) { p.Channel = "trial" },
		"nobody is left":      func(p *Phones) { p.Phones = []string{} },
		"twice the same":      func(p *Phones) { p.Phones = []string{a.Public(), a.Public()} },
		"no key":              func(p *Phones) { p.Phones = []string{"AAAA"} },
		"not in order":        func(p *Phones) { p.Phones = []string{both.Phones[1], both.Phones[0]} },
		"another beginning":   func(p *Phones) { p.Prev = strings.Repeat("0", 64) },
		"no beginning":        func(p *Phones) { p.Prev = "" },
		"another form":        func(p *Phones) { p.V = 2 },
	} {
		p := both
		change(&p)
		code(t, what, w.read(a.Approve(w.l, day), link(p, a, 1)), "chain_broken")
	}
	spaced := l1
	raw, _ := base64.StdEncoding.DecodeString(l1.List)
	spaced.List = base64.StdEncoding.EncodeToString(append(raw, ' '))
	code(t, "bytes behind a list of phones", w.read(a.Approve(w.l, day), spaced), "chain_broken")
	far := first.Next(day.AddDate(10, 0, 0).Unix(), a, b)
	code(t, "a serial that blocks every later list", w.read(a.Approve(w.l, day), link(far, a, 1)), "list_invalid")

	// A PC that knows more than the file begins with goes on from where it is.
	got, phones, err := ReadList(Publish(w.l, b.Approve(w.l, day), []Link{l1, l2}), w.c, both, day)
	if err != nil || phones.Sum() != onlyB.Sum() || got.Version != "1.2.0" {
		t.Error(err, phones.Serial)
	}
	// And never back: the file from before the removal is no way round it.
	_, phones, err = ReadList(Publish(w.l, a.Approve(w.l, day), []Link{l1}), w.c, onlyB, day)
	code(t, "the file from before the removal", err, "approval_unknown")
	if phones.Sum() != onlyB.Sum() {
		t.Error("the PC went back to the older phones")
	}
}

// The removal of a lost phone counts at once, also for an update that already waits, and also when the list with it is not good.
func TestALostPhoneOnAPC(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check")
	if !w.has(readyIn) {
		t.Fatal("nothing waits")
	}
	data, _ := json.Marshal(w.conf)
	c, err := ParseConfig(data)
	if err != nil {
		t.Fatal(err)
	}
	lost, next := w.phone, NewPhone()
	both := c.Phones.Next(day.Add(-3*time.Hour).Unix(), lost, next)
	after := both.Next(day.Add(-2*time.Hour).Unix(), next)
	chain := []Link{NewLink(both, lost.ApprovePhones(both, day.Add(-3*time.Hour))), NewLink(after, next.ApprovePhones(after, day.Add(-2*time.Hour)))}
	l := w.list("1.1.0", w.files["wc-1.1.0.zip"])
	w.files["updates.list"] = Publish(l, lost.Approve(l, l.Issued), chain)
	code(t, "approved with the lost phone", do(w.store, w.fetch, "check"), "approval_unknown")
	if got := w.store.phones(c); got.Sum() != after.Sum() {
		t.Fatal("the removal was not kept")
	}
	w.must("launch")
	if w.current().Current != "1.0.0" {
		t.Error("the update approved with the lost phone was started")
	}
	l = w.list("1.1.0", w.files["wc-1.1.0.zip"])
	w.files["updates.list"] = Publish(l, next.Approve(l, l.Issued), chain)
	w.must("check", "launch")
	if w.current().Current != "1.1.0" {
		t.Error("the phone that stayed does not count")
	}
	// A damaged file on the PC: back to what the package says, and on again with the next list.
	os.WriteFile(w.store.path(phonesIn), []byte("{"), 0o600)
	if _, err := w.store.Check(context.Background(), w.fetch, day); err != nil {
		t.Error("after a damaged list of phones:", err)
	}
	if got := w.store.phones(c); got.Sum() != after.Sum() {
		t.Error("the list of phones did not come back")
	}
}

// Every phone that counted is lost: the ERP begins a new list with the owner's new phone. PCs do not take it by themselves;
// a new setup file, started on the PC, brings it.
func TestAVisitAfterAllPhonesWereLost(t *testing.T) {
	w := installed(t)
	lost, second, owner := w.phone, NewPhone(), NewPhone()
	data, _ := json.Marshal(w.conf)
	old, err := ParseConfig(data)
	if err != nil {
		t.Fatal(err)
	}
	// This PC already knows a later list than its package had.
	both := old.Phones.Next(day.Add(-5*time.Hour).Unix(), lost, second)
	chain := []Link{NewLink(both, lost.ApprovePhones(both, day.Add(-5*time.Hour)))}
	l := w.list("1.0.0", []byte("the version that runs"))
	w.files["updates.list"] = Publish(l, second.Approve(l, l.Issued), chain)
	w.must("check")
	if got := w.store.phones(old); got.Sum() != both.Sum() {
		t.Fatal("the later list was not kept")
	}

	fresh := TrustedPhones(old.Product, old.Channel, day.Add(-4*time.Hour).Unix(), owner)
	w.conf["trusted_phones"] = fresh
	w.phone = owner
	setup := w.setupFile("1.1.0", "good")
	w.publish("1.2.0", "good")
	code(t, "the new list on a PC with the old phones", do(w.store, w.fetch, "check"), "approval_unknown")
	l = w.list("1.2.0", w.files["wc-1.2.0.zip"])
	w.files["updates.list"] = Publish(l, owner.Approve(l, l.Issued), []Link{NewLink(fresh, owner.ApprovePhones(fresh, day))})
	code(t, "the new beginning as a link of the chain", do(w.store, w.fetch, "check"), "chain_broken")
	w.must("launch")
	if w.current().Current != "1.0.0" || w.store.phones(old).Sum() != both.Sum() {
		t.Fatal("the PC took something by itself")
	}

	w.must("setup " + setup) // the visit: the new setup file over the old version
	w.must("launch")
	if w.current().Current != "1.1.0" {
		t.Fatal("the setup file did not install over the old version:", w.current())
	}
	if c, err := w.store.config("1.1.0"); err != nil || w.store.phones(c).Sum() != fresh.Sum() {
		t.Fatal("the new phones do not count after the visit:", err)
	}
	w.publish("1.2.0", "good")
	w.must("check", "launch")
	if w.current().Current != "1.2.0" {
		t.Error("no update after the visit")
	}
	l = w.list("1.3.0", w.files["wc-1.2.0.zip"])
	w.files["updates.list"] = Publish(l, second.Approve(l, l.Issued), chain)
	code(t, "the lost phones after the visit", do(w.store, w.fetch, "check"), "approval_unknown")
}

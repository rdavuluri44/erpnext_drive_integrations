package main

// LocalSend: the rules, the helper's calls, the ERP's messages, and both directions against the
// thin client's real Python code. Everything on 127.0.0.1.

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"crypto/x509"

	"tailscale.com/ipn/ipnstate"
	"tailscale.com/types/key"
	"tailscale.com/types/views"
)

func dialLoopback(ctx context.Context, address string) (net.Conn, error) {
	return new(net.Dialer).DialContext(ctx, "tcp", address)
}

type reports struct {
	mu   sync.Mutex
	list []report
}

func (r *reports) add(x report) { r.mu.Lock(); defer r.mu.Unlock(); r.list = append(r.list, x) }

// wants checks the results so far, in order, and forgets them.
func (r *reports) wants(t *testing.T, want ...string) {
	t.Helper()
	var got []string
	for range 100 {
		r.mu.Lock()
		got = nil
		for _, x := range r.list {
			got = append(got, x.Direction+" "+x.Result+" "+x.FileName)
		}
		r.mu.Unlock()
		if len(got) >= len(want) {
			break
		}
		time.Sleep(50 * time.Millisecond)
	}
	if fmt.Sprint(got) != fmt.Sprint(want) {
		t.Fatalf("recorded %q, want %q", got, want)
	}
	r.mu.Lock()
	r.list = nil
	r.mu.Unlock()
}

// startLocalSend: a node's LocalSend for asha on a loopback port.
func startLocalSend(t *testing.T) (*localSend, *reports) {
	t.Helper()
	store, err := openSealed(t.TempDir(), localSendFile)
	if err != nil {
		t.Fatal(err)
	}
	cert, err := ownCertificate(store)
	if err != nil {
		t.Fatal(err)
	}
	if again, err := ownCertificate(store); err != nil || sha256Hex(again.Certificate[0]) != sha256Hex(cert.Certificate[0]) {
		t.Fatal("another certificate at the next start", err)
	}
	recorded := &reports{}
	l := newLocalSend(cert, dialLoopback, recorded.add)
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	l.port = ln.Addr().(*net.TCPAddr).Port
	go l.servePeers(ln)
	t.Cleanup(func() { ln.Close() })
	l.setOurs(map[string]string{"127.0.0.1": tagThin})
	l.begin("asha.k@example.test")
	if _, err := l.setFullName("Asha K"); err != nil {
		t.Fatal(err)
	}
	return l, recorded
}

// until asks again and again until f says yes.
func until(t *testing.T, what string, f func() bool) {
	t.Helper()
	for range 200 {
		if f() {
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("never:", what)
}

// ---------- against the thin client's real code ----------

type python struct {
	in   io.Writer
	out  *bufio.Reader
	port int
	fp   string
}

func (p *python) do(t *testing.T, what string, args map[string]any, into any) string {
	t.Helper()
	if args == nil {
		args = map[string]any{}
	}
	args["do"] = what
	line, _ := json.Marshal(args)
	p.in.Write(append(line, '\n'))
	raw, err := p.out.ReadBytes('\n')
	if err != nil {
		t.Fatal("the thin client's side ended:", err)
	}
	var answer struct {
		OK      json.RawMessage
		Refused string
	}
	if err := json.Unmarshal(raw, &answer); err != nil {
		t.Fatalf("%s: %q", what, raw)
	}
	if into != nil && answer.Refused == "" {
		if err := json.Unmarshal(answer.OK, into); err != nil {
			t.Fatalf("%s: %q", what, raw)
		}
	}
	return answer.Refused
}

const pythonFile = "integrations/thinclient/rootfs/usr/local/lib/thinclient/tclocalsend.py"

// realCode puts the newest copy of a file of this repository into dir: from the checkout WC_TEST_SOURCES (when
// given), this checkout, the Desk's branch, or the ERP's next one; the first that has the text `has`. Without python or such a file
// the test is skipped, and says so.
func realCode(t *testing.T, dir, path, has string) (python string) {
	t.Helper()
	python, err := exec.LookPath("python")
	if err != nil {
		t.Skip("NOT TESTED against the real code: no python")
	}
	var code []byte
	from := ""
	for _, from = range []string{os.Getenv("WC_TEST_SOURCES"), filepath.Join("..", "..", ".."), "origin/p198/v1-desk", "origin/erp/next-1224"} {
		if strings.HasPrefix(from, "origin/") {
			code, _ = exec.Command("git", "show", from+":"+path).Output()
		} else if from != "" {
			code, _ = os.ReadFile(filepath.Join(from, filepath.FromSlash(path)))
		}
		if bytes.Contains(code, []byte(has)) && len(code) > 0 {
			break
		}
		code = nil
	}
	if len(code) == 0 {
		t.Skip("NOT TESTED against the real code: no " + path + " with " + has)
	}
	t.Log(path, "from", from)
	os.WriteFile(filepath.Join(dir, filepath.Base(path)), code, 0600)
	return python
}

func startPython(t *testing.T) *python {
	t.Helper()
	dir := t.TempDir()
	interpreter := realCode(t, dir, pythonFile, "class Core")
	store, _ := openSealed(t.TempDir(), localSendFile)
	cert, err := ownCertificate(store)
	if err != nil {
		t.Fatal(err)
	}
	pkcs8, _ := x509.MarshalPKCS8PrivateKey(cert.PrivateKey)
	certFile, keyFile := filepath.Join(dir, "cert.pem"), filepath.Join(dir, "key.pem")
	os.WriteFile(certFile, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: cert.Certificate[0]}), 0600)
	os.WriteFile(keyFile, pem.EncodeToMemory(&pem.Block{Type: "PRIVATE " + "KEY", Bytes: pkcs8}), 0600)

	cmd := exec.Command(interpreter, "-X", "utf8", filepath.Join("testdata", "thinclient_peer.py"), dir, certFile, keyFile)
	cmd.Stderr = os.Stderr
	in, _ := cmd.StdinPipe()
	out, _ := cmd.StdoutPipe()
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { in.Close(); cmd.Process.Kill(); cmd.Wait() })
	p := &python{in: in, out: bufio.NewReader(out)}
	var first struct {
		Port        int
		Fingerprint string
	}
	line, err := p.out.ReadBytes('\n')
	if err != nil || json.Unmarshal(line, &first) != nil {
		t.Fatalf("the thin client's side did not start: %v %q", err, line)
	}
	p.port, p.fp = first.Port, first.Fingerprint
	return p
}

type offerRow struct {
	ID       string
	Verified bool
	FullName string `json:"full_name"`
	Files    []struct {
		Name string
		Size int64
	}
}

func TestWithTheThinClientsCode(t *testing.T) {
	l, recorded := startLocalSend(t)
	p := startPython(t)
	l.setStatement(testStatement)                        // the thin client passes over a field it does not know
	them, err := l.ask(t.Context(), "127.0.0.1", p.port) // as the probe does
	if err != nil || them.alias != "LS_ravi" || them.fingerprint != p.fp || them.deviceModel != "Thin client" {
		t.Fatalf("register: %+v %v", them, err)
	}
	if list := l.peerList(); len(list) != 1 || list[0]["full_name"] != "Ravi Kumar" || list[0]["verified"] != true {
		t.Fatal("our list:", list)
	}
	var theirs []struct {
		To, Alias, Address string
		Port               int
		DeviceModel        string `json:"device_model"`
	}
	p.do(t, "peers", nil, &theirs)
	if len(theirs) != 1 || theirs[0].Alias != "LS_asha.k" || theirs[0].Port != l.port || theirs[0].DeviceModel != "Windows client" {
		t.Fatalf("the thin client's list: %+v", theirs)
	}
	to := p.fp + "@127.0.0.1"

	// To the thin client.
	send := func(name string, data []byte) string {
		t.Helper()
		answer, err := l.startSend(to, name, data)
		if err != nil {
			t.Fatal(err)
		}
		return answer["id"].(string)
	}
	state := func(id string) string { row, _ := l.transfer(id); return fmt.Sprint(row["state"]) }
	offered := func() offerRow {
		t.Helper()
		var st struct{ Incoming []offerRow }
		until(t, "an offer on the thin client", func() bool { p.do(t, "status", nil, &st); return len(st.Incoming) == 1 })
		return st.Incoming[0]
	}
	big := bytes.Repeat([]byte("0123456789abcdef"), 5<<20/16)
	id := send("plan ä.pdf", big)
	o := offered()
	if !o.Verified || o.FullName != "Asha K" || o.Files[0].Name != "plan ä.pdf" || o.Files[0].Size != int64(len(big)) || state(id) != "waiting" {
		t.Fatalf("the thin client's prompt: %+v, %s", o, state(id))
	}
	p.do(t, "answer", map[string]any{"id": o.ID, "accept": true}, nil)
	until(t, "sent", func() bool { return state(id) == "done" })
	var st struct {
		Received []struct{ ID, Name string }
	}
	p.do(t, "status", nil, &st)
	var got string
	p.do(t, "file", map[string]any{"id": st.Received[0].ID}, &got)
	if got != string(big) {
		t.Fatal("other bytes arrived:", len(got))
	}
	recorded.wants(t, "sent sent plan ä.pdf")

	id = send("no.txt", []byte("x"))
	p.do(t, "answer", map[string]any{"id": offered().ID, "accept": false}, nil)
	until(t, "declined", func() bool { return state(id) == "declined" })
	recorded.wants(t, "sent declined no.txt")

	id = send("busy.txt", []byte("x"))
	waiting := offered()
	other := send("second.txt", []byte("x"))
	until(t, "busy", func() bool { return state(other) == "failed" })
	l.cancelSend(id)
	if state(id) != "cancelled" {
		t.Fatal(state(id))
	}
	p.do(t, "answer", map[string]any{"id": waiting.ID, "accept": false}, nil)
	recorded.wants(t, "sent failed second.txt", "sent cancelled busy.txt")

	// A device that shows another certificate than the one it announced gets nothing.
	l.mu.Lock()
	wrong := *l.peers[to]
	wrong.fingerprint = strings.Repeat("ab", 32)
	l.peers[wrong.fingerprint+"@127.0.0.1"] = &wrong
	l.mu.Unlock()
	answer, _ := l.startSend(wrong.fingerprint+"@127.0.0.1", "secret.txt", []byte("x"))
	until(t, "refused certificate", func() bool { return state(answer["id"].(string)) == "failed" })
	if row, _ := l.transfer(answer["id"].(string)); row["message"] != "the device showed a different certificate" {
		t.Fatal(row)
	}
	recorded.wants(t, "sent failed secret.txt")

	// From the thin client.
	from := func(name, data string) string {
		t.Helper()
		var a struct{ ID string }
		if why := p.do(t, "send", map[string]any{"to": theirs[0].To, "name": name, "data": data}, &a); why != "" {
			t.Fatal(why)
		}
		return a.ID
	}
	theirState := func(id string) string {
		var row struct{ State string }
		p.do(t, "transfer", map[string]any{"id": id}, &row)
		return row.State
	}
	prompt := func() map[string]any {
		t.Helper()
		var in []map[string]any
		until(t, "an offer here", func() bool { in = l.status()["incoming"].([]map[string]any); return len(in) == 1 })
		return in[0]
	}
	held := func(n int) []map[string]any {
		t.Helper()
		rows := l.status()["received"].([]map[string]any)
		if len(rows) != n {
			t.Fatal(rows)
		}
		return rows
	}
	take := func(name, data string) string {
		t.Helper()
		id := from(name, data)
		in := prompt()
		if in["verified"] != true || in["full_name"] != "Ravi Kumar" {
			t.Fatal("our prompt:", in)
		}
		if _, err := l.answer(in["id"].(string), true); err != nil {
			t.Fatal(err)
		}
		until(t, "received", func() bool { return theirState(id) == "done" })
		rows := held(1)
		got := rows[0]["id"].(string)
		if b, err := l.file(got); err != nil || string(b) != data || rows[0]["name"] != name || rows[0]["size"] != len(data) {
			t.Fatalf("%q %v %v", b, err, rows)
		}
		return got
	}
	// The Desk stores it: only then it is on record, with where it is.
	got = take("report.pdf", "data")
	recorded.wants(t)
	if _, err := l.saved(got, "accepted", "/From LocalSend/report.pdf", "http://elsewhere.example.test"); err != nil {
		t.Fatal(err)
	}
	recorded.mu.Lock()
	if r := recorded.list[0]; r.DrivePath != "/From LocalSend/report.pdf" || r.DriveLink != "" || r.PeerName == "" || r.SHA256 != sha256Hex([]byte("data")) {
		t.Errorf("%+v", r)
	}
	recorded.mu.Unlock()
	recorded.wants(t, "received accepted report.pdf")
	held(0)
	if _, err := l.file(got); err == nil {
		t.Fatal("still here after it was saved")
	}
	if _, err := l.saved(got, "", "", ""); err == nil {
		t.Fatal("saved twice")
	}
	l.saved(take("bad.pdf", "x"), "virus", "", "")
	recorded.wants(t, "received virus bad.pdf")
	got = take("lost.pdf", "x")
	if _, err := l.failed(got, "Drive is full"); err != nil {
		t.Fatal(err)
	}
	held(0)
	if rows := l.status()["save_failed"].([]map[string]any); len(rows) != 1 || rows[0]["name"] != "lost.pdf" || rows[0]["reason"] != "Drive is full" {
		t.Fatal(rows)
	}
	recorded.wants(t, "received failed lost.pdf")
	// Nobody takes it: it is forgotten in time, and what is held counts against the memory.
	take("old.pdf", "12345")
	l.mu.Lock()
	if n := l.inMemory(); n != 5 {
		t.Error("held bytes not counted:", n)
	}
	real := l.now
	l.now = func() time.Time { return real().Add(keptFor + time.Second) }
	l.mu.Unlock()
	l.tick()
	l.mu.Lock()
	l.now = real
	l.mu.Unlock()
	held(0)
	if rows := l.status()["save_failed"].([]map[string]any); len(rows) != 0 {
		t.Fatal(rows)
	}
	recorded.wants(t, "received failed old.pdf")

	id = from("no.txt", "x")
	l.answer(prompt()["id"].(string), false)
	until(t, "declined", func() bool { return theirState(id) == "declined" })
	recorded.wants(t, "received declined no.txt")

	// What the thin client's own sending would never offer, refused before the person is asked.
	offer := func(name string, size int64, sum string) string {
		b, _ := json.Marshal(map[string]any{"info": map[string]any{"alias": "LS_ravi", "fingerprint": p.fp}, "files": map[string]any{
			"f": map[string]any{"id": "f", "fileName": name, "size": size, "fileType": "application/octet-stream", "sha256": sum}}})
		return string(b)
	}
	raw := func(path, body string) (status int, answer string) {
		t.Helper()
		var a []any
		if why := p.do(t, "raw", map[string]any{"port": l.port, "path": path, "body": body}, &a); why != "" {
			t.Fatal(why)
		}
		return int(a[0].(float64)), a[1].(string)
	}
	for _, x := range []struct {
		body string
		want int
	}{{offer("run.exe", 1, ""), 403}, {offer("big.pdf", 10<<20+1, ""), 403}, {offer("neg.pdf", -1, ""), 400}, {"[]", 400}, {"{", 400}} {
		if status, _ := raw("prepare-upload", x.body); status != x.want {
			t.Errorf("%.60s: %d, want %d", x.body, status, x.want)
		}
	}
	recorded.wants(t, "received refused-type run.exe", "received refused-size big.pdf")

	// Bytes that are not the ones offered are not saved.
	answers := make(chan string, 1)
	go func() { l.answer(prompt()["id"].(string), true) }()
	status, body := raw("prepare-upload", offer("../../up.pdf", 3, sha256Hex([]byte("abc"))))
	answers <- body
	var accepted struct {
		SessionID string
		Files     map[string]string
	}
	if status != 200 || json.Unmarshal([]byte(<-answers), &accepted) != nil {
		t.Fatal(status, body)
	}
	path := "upload?sessionId=" + accepted.SessionID + "&fileId=f&token="
	for _, x := range []struct {
		path, body string
		want       int
	}{{path + "wrong", "abc", 403}, {path + accepted.Files["f"], "abcd", 413}, {path + accepted.Files["f"], "abx", 422}, {path + accepted.Files["f"], "abc", 200},
		{path + accepted.Files["f"], "abc", 403}} {
		if status, _ := raw(x.path, x.body); status != x.want {
			t.Errorf("%s %q: %d, want %d", x.path, x.body, status, x.want)
		}
	}
	if b, _ := l.file(held(1)[0]["id"].(string)); string(b) != "abc" {
		t.Errorf("up.pdf: %q", b)
	}

	// Signed out while an offer waits: it goes, with the person's record; then nobody is heard.
	id = from("late.txt", "x")
	prompt()
	l.end()
	until(t, "gone", func() bool { return theirState(id) == "declined" })
	recorded.wants(t, "received cancelled late.txt", "received failed up.pdf")
	held(0) // what was not saved in Drive yet goes with the person
	if status, _ := raw("register", `{"alias":"x","fingerprint":"y"}`); status != 403 {
		t.Error("answered with nobody signed in:", status)
	}
}

func TestOnlyOurOwnDevices(t *testing.T) {
	l, recorded := startLocalSend(t)
	l.setOurs(map[string]string{"100.100.0.9": tagWindows})
	me := []byte(`{"alias":"LS_x","fingerprint":"f"}`)
	offer := []byte(`{"info":{"alias":"LS_x","fingerprint":"f"},"files":{"a":{"id":"a","fileName":"a.pdf","size":1}}}`)
	for _, address := range []string{"127.0.0.1", "100.100.0.10", "192.168.1.5"} {
		if _, err := l.register(me, address); err == nil {
			t.Error("registered:", address)
		}
		if _, err := l.prepareUpload(t.Context(), offer, address); err == nil {
			t.Error("offered:", address)
		}
		if _, err := l.startSend(address, "a.pdf", nil); err == nil {
			t.Error("sent to:", address)
		}
	}
	recorded.wants(t, "received refused-outside a.pdf", "received refused-outside a.pdf", "received refused-outside a.pdf")
	for range ratePerMinute {
		if _, err := l.register(me, "100.100.0.9"); err != nil {
			t.Fatal(err)
		}
	}
	var why *refusal
	if _, err := l.register(me, "100.100.0.9"); !errors.As(err, &why) || why.status != 429 {
		t.Error("no limit on requests:", err)
	}
	// A sender that leaves takes its offer with it.
	ctx, leave := context.WithCancel(t.Context())
	time.AfterFunc(100*time.Millisecond, leave)
	l.rate = map[string][]time.Time{}
	if _, err := l.prepareUpload(ctx, offer, "100.100.0.9"); err == nil || l.offer != nil {
		t.Error("the offer stayed:", err)
	}
	recorded.wants(t, "received cancelled a.pdf")
}

func TestNamesAndTypes(t *testing.T) {
	for in, want := range map[string]string{
		"report.pdf": "report.pdf", `C:\Users\x\report.pdf`: "report.pdf", "../../a.pdf": "a.pdf", "..": "file", "": "file", ".hidden.pdf": "hidden.pdf",
		"a\x00b\n.txt": "ab.txt",
	} {
		if got := safeFileName(in); got != want {
			t.Errorf("%q: %q, want %q", in, got, want)
		}
	}
	both := []string{"documents", "images"}
	for name, want := range map[string]bool{"a.pdf": true, "a.PDF": true, "a.jpg": true, "a.exe": false, "a.svg": false, "a": false, ".pdf": false, "a.pdf.exe": false, "a.zip": false} {
		if typeAllowed(name, "", both) != want {
			t.Error(name)
		}
	}
	if typeAllowed("a.pdf", "application/x-msdownload", both) || !typeAllowed("a.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", both) {
		t.Error("the type the sender gives")
	}
	for user, want := range map[string]string{"asha.k@example.test": "LS_asha.k", "": "", "@x": "", "a b<c>@x": "LS_abc"} {
		if got := aliasFor(user); got != want {
			t.Errorf("%q: %q", user, got)
		}
	}
}

// The ERP's real code signs a Windows client's ticket and takes the node's records with it.
func TestTheERPTakesTheRecords(t *testing.T) {
	dir := t.TempDir()
	realCode(t, dir, "erpnext_drive_integrations/thinclient_sessions/rules.py", "def read_ticket")
	python := realCode(t, dir, "erpnext_drive_integrations/thinclient_sessions/localsend.py", "def windows_ticket")
	erp := func(in string, args ...string) string {
		t.Helper()
		cmd := exec.Command(python, append([]string{"-X", "utf8", filepath.Join("testdata", "erp_check.py"), dir}, args...)...)
		cmd.Stdin, cmd.Stderr = strings.NewReader(in), os.Stderr
		b, err := cmd.Output()
		if err != nil {
			t.Fatal(args, err)
		}
		return strings.TrimSpace(string(b))
	}
	l, _ := startLocalSend(t)
	store, _ := openSealed(t.TempDir(), localSendFile)
	var posted []string
	device := hostname()
	o := openOutbox(store, device, "https://erp.example.test", func(url string, body []byte) (int, []byte, error) {
		if strings.HasSuffix(url, reportMethod) {
			posted = append(posted, string(body))
		}
		return 200, nil, nil
	})
	const user = "asha.k@example.test"
	id := o.status()["next_id"].(string)
	if _, err := o.begin(id, erp("", "ticket", user, device), "work", user); err != nil {
		t.Fatal(err)
	}
	l.record = o.add

	info := `"info":{"alias":"LS_ravi","fingerprint":"` + strings.Repeat("ab", 32) + `","xFullName":"x"}`
	offer := func(name string) []byte {
		return []byte(`{` + info + `,"files":{"a":{"id":"a","fileName":"` + name + `","size":1}}}`)
	}
	l.prepareUpload(t.Context(), offer("a.exe"), "127.0.0.1")
	l.prepareUpload(t.Context(), offer("a.pdf"), "192.0.2.9")
	done := make(chan bool)
	go func() { l.prepareUpload(t.Context(), offer("b.pdf"), "127.0.0.1"); close(done) }()
	until(t, "an offer", func() bool { return len(l.status()["incoming"].([]map[string]any)) == 1 })
	l.answer(l.status()["incoming"].([]map[string]any)[0]["id"].(string), false)
	<-done
	o.tick()
	if len(posted) != 3 {
		t.Fatal(posted)
	}
	kept := strings.Split(erp(strings.Join(posted, "\n"), "check"), "\n")
	for i, want := range []string{"refused: type not allowed", "refused: outside the organization", "declined"} {
		var row []string
		if json.Unmarshal([]byte(kept[i]), &row) != nil || row[0] != user || row[1] != "Windows client "+device || len(row[2]) != 32 || row[5] != want {
			t.Errorf("%d: %s, want %s", i, kept[i], want)
		}
	}
}

// ---------- the helper and the ERP ----------

type fakeERP struct {
	mu     sync.Mutex
	status int
	got    []string
	refuse map[string]string // a ticket and why it is refused
}

// said gives what was asked so far and forgets it.
func (e *fakeERP) said() string {
	e.mu.Lock()
	defer e.mu.Unlock()
	defer func() { e.got = nil }()
	return fmt.Sprint(e.got)
}

func (e *fakeERP) post(url string, body []byte) (int, []byte, error) {
	e.mu.Lock()
	defer e.mu.Unlock()
	if e.status == 0 {
		return 0, nil, errors.New("no connection")
	}
	var m map[string]any
	json.Unmarshal(body, &m)
	if !strings.HasSuffix(url, reportMethod) {
		return 500, nil, errors.New("another call than a report: " + url)
	}
	ticket, _ := m["ticket"].(string)
	if why := e.refuse[ticket]; why != "" {
		e.got = append(e.got, why)
		return 403, []byte(`{"message":{"ok":false,"error":"` + why + `","message":"x"}}`), nil
	}
	e.got = append(e.got, fmt.Sprint(m["file_name"], " ", m["result"], " ", m["user"], " ", m["device"], " ", ticket))
	return e.status, nil, nil
}

var testTicket = "v1.abcd." + strings.Repeat("s", 43)

func TestHelper(t *testing.T) {
	l, _ := startLocalSend(t)
	l.end()
	dir := t.TempDir()
	store, _ := openSealed(dir, localSendFile)
	erp := &fakeERP{}
	out := openOutbox(store, "wc-0a1b2c3d", "https://erp.example.test", erp.post)
	l.record = out.add
	h := &helper{origin: "https://erp.example.test", token: strings.Repeat("t", 32), ls: l, out: out, signed: func() {}}
	srv := httptest.NewServer(h)
	defer srv.Close()
	h.host = srv.Listener.Addr().String()

	call := func(method, path, body string, change ...func(*http.Request)) (int, map[string]any) {
		t.Helper()
		r, _ := http.NewRequest(method, srv.URL+path, strings.NewReader(body))
		r.Header.Set("Origin", h.origin)
		r.Header.Set(helperToken, h.token)
		for _, f := range change {
			f(r)
		}
		resp, err := http.DefaultClient.Do(r)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		var m map[string]any
		json.NewDecoder(resp.Body).Decode(&m)
		if r.Header.Get("Origin") == h.origin && resp.Header.Get("Access-Control-Allow-Origin") != h.origin {
			t.Error(path, "without CORS")
		}
		return resp.StatusCode, m
	}
	want := func(status int, code string) func(int, map[string]any) {
		return func(gotStatus int, m map[string]any) {
			t.Helper()
			if got, _ := m["error"].(string); gotStatus != status || got != code {
				t.Errorf("%d %v, want %d %q", gotStatus, m, status, code)
			}
		}
	}
	// Who may ask.
	want(200, "")(call("GET", "/ping", ""))
	want(403, "not-allowed")(call("GET", "/ping", "", func(r *http.Request) { r.Header.Set("Origin", "https://evil.example.test") }))
	want(403, "not-allowed")(call("GET", "/ping", "", func(r *http.Request) { r.Header.Del("Origin") }))
	want(403, "not-allowed")(call("GET", "/ping", "", func(r *http.Request) { r.Header.Set(helperToken, "old") }))
	want(403, "not-allowed")(call("GET", "/ping", "", func(r *http.Request) { r.Host = "erp.example.test" }))
	want(204, "")(call("OPTIONS", "/localsend/status", "", func(r *http.Request) { r.Header.Del(helperToken) }))
	want(404, "unknown")(call("GET", "/web/status", ""))
	want(404, "unknown")(call("GET", "/localsend/received/abc", ""))
	want(404, "unknown")(call("POST", "/localsend/received/abc/saved", ""))
	want(400, "bad-request")(call("POST", "/localsend/received/abc/failed", "[]"))

	// Nobody signed in.
	want(409, "not-signed-in")(call("POST", "/localsend/send?to=127.0.0.1&name=a.pdf", "x"))
	want(409, "not-signed-in")(call("POST", "/localsend/me", `{"full_name":"Asha K"}`))
	_, st := call("GET", "/session/status", "")
	next, _ := st["next_id"].(string)
	if st["device"] != "wc-0a1b2c3d" || st["current"] != nil || len(next) != 32 {
		t.Fatal(st)
	}
	begin := func(id, ticket, profile string) (int, map[string]any) {
		b, _ := json.Marshal(map[string]string{"session_id": id, "ticket": ticket, "profile": profile, "user": "asha.k@example.test"})
		return call("POST", "/session/begin", string(b))
	}
	want(400, "bad-request")(begin(next, "v1.x.short", "work"))
	want(400, "bad-request")(begin(next, testTicket, "personal"))
	want(409, "old-session")(begin(strings.Repeat("0", 32), testTicket, "work"))
	want(200, "")(begin(next, testTicket, "work"))
	want(200, "")(begin(next, testTicket, "work")) // asked twice
	_, st = call("GET", "/localsend/status", "")
	if st["alias"] != "LS_asha.k" || st["signed_in"] != true || st["available"] != true {
		t.Fatal(st)
	}

	// Sending: the page gives bytes and a name, never a path.
	want(400, "bad-request")(call("POST", "/localsend/me", `{"full_name":"asha@example.test"}`))
	want(200, "")(call("POST", "/localsend/me", `{"full_name":"Asha K"}`))
	want(400, "bad-name")(call("POST", `/localsend/send?to=127.0.0.1&name=C%3A%5CUsers%5Cx%5Ca.pdf`, "x"))
	want(415, "type-not-allowed")(call("POST", "/localsend/send?to=127.0.0.1&name=a.exe", "x"))
	want(404, "unknown-peer")(call("POST", "/localsend/send?to=192.0.2.7&name=a.pdf", "x"))
	want(413, "too-large")(call("POST", "/localsend/send?to=127.0.0.1&name=a.pdf", strings.Repeat("x", 10<<20+1)))
	want(404, "unknown")(call("POST", "/localsend/incoming/none/accept", ""))

	// The ERP: nothing is lost while it does not answer, also over a restart.
	dead, _ := net.Listen("tcp", "127.0.0.1:0")
	dead.Close()
	_, st = call("POST", "/localsend/send?to="+dead.Addr().String()+"&name=a.pdf", "x")
	id := fmt.Sprint(st["id"])
	until(t, "failed", func() bool { _, row := call("GET", "/localsend/send/"+id, ""); return row["state"] == "failed" })
	out.tick()
	if raw, _ := os.ReadFile(store.path); bytes.Contains(raw, []byte(testTicket)) {
		t.Fatal("the ticket is kept in clear")
	}
	again, _ := openSealed(dir, localSendFile)
	out2 := openOutbox(again, "wc-0a1b2c3d", "https://erp.example.test", erp.post)
	erp.status = 500
	out2.tick()
	if len(out2.Reports) != 1 {
		t.Fatal(out2.Reports)
	}
	erp.said()
	erp.status = 200
	out2.tick() // too early: it waits first
	if got := erp.said(); got != "[]" {
		t.Fatal(got)
	}
	out2.now = func() time.Time { return time.Now().Add(time.Minute) }
	out2.tick()
	if got := erp.said(); got != "[a.pdf failed asha.k@example.test wc-0a1b2c3d "+testTicket+"]" || len(out2.Reports) != 0 {
		t.Fatal(got, out2.Reports)
	}

	// Signed out: LocalSend is off until the next begin.
	_, st = call("POST", "/session/end", `{"reason":"sign-out"}`)
	if st["ended"] != true || l.active() {
		t.Fatal(st, l.active())
	}
	want(409, "not-signed-in")(call("POST", "/localsend/send?to=127.0.0.1&name=a.pdf", "x"))
}

func ticketNo(n int) string { return fmt.Sprintf("v1.t%d.%s", n, strings.Repeat("s", 43)) }

// A renewal every 30 minutes brings a new id and a new ticket: an offer that waits, a transfer, the list and the name stay.
func TestRenewalInterruptsNothing(t *testing.T) {
	l, _ := startLocalSend(t)
	l.end()
	store, _ := openSealed(t.TempDir(), localSendFile)
	erp := &fakeERP{status: 200}
	out := openOutbox(store, "wc-0a1b2c3d", "https://erp.example.test", erp.post)
	l.record = out.add
	h := &helper{ls: l, out: out, signed: func() {}}
	begin := func(n int, user string) {
		t.Helper()
		body, _ := json.Marshal(map[string]any{"session_id": out.status()["next_id"], "ticket": ticketNo(n), "profile": "work", "user": user})
		if _, err := h.answer(httptest.NewRequest("POST", "/session/begin", bytes.NewReader(body))); err != nil {
			t.Fatal(err)
		}
	}
	if l.active() {
		t.Fatal("on before the first begin")
	}
	begin(1, "asha@example.test")
	l.setFullName("Asha K")

	other, _ := startLocalSend(t)
	if _, err := l.ask(t.Context(), "127.0.0.1", other.port); err != nil {
		t.Fatal(err)
	}
	if _, err := other.ask(t.Context(), "127.0.0.1", l.port); err != nil {
		t.Fatal(err)
	}
	send := func(from, to *localSend, name string) (string, string) {
		t.Helper()
		a, err := from.startSend(to.print+"@127.0.0.1", name, []byte("abc"))
		if err != nil {
			t.Fatal(err)
		}
		until(t, "an offer", func() bool { return len(to.status()["incoming"].([]map[string]any)) == 1 })
		return a["id"].(string), to.status()["incoming"].([]map[string]any)[0]["id"].(string)
	}
	out1, theirOffer := send(l, other, "out.txt")
	in1, ourOffer := send(other, l, "in.txt")
	begin(2, "asha@example.test") // the renewal, in the middle of both
	if st := l.status(); st["full_name"] != "Asha K" || len(l.peerList()) != 1 {
		t.Fatal(st)
	}
	_, err1 := l.answer(ourOffer, true)
	_, err2 := other.answer(theirOffer, true)
	if err1 != nil || err2 != nil {
		t.Fatal("an offer did not survive the renewal:", err1, err2)
	}
	until(t, "sent", func() bool {
		a, _ := l.transfer(out1)
		b, _ := other.transfer(in1)
		return a["state"] == "done" && b["state"] == "done"
	})
	for _, to := range []*localSend{l, other} {
		rows := to.status()["received"].([]map[string]any)
		if len(rows) != 1 {
			t.Fatal(rows)
		}
		if b, _ := to.file(rows[0]["id"].(string)); string(b) != "abc" {
			t.Fatalf("%q", b)
		}
	}
	l.saved(l.status()["received"].([]map[string]any)[0]["id"].(string), "", "", "")
	until(t, "both records", func() bool { out.mu.Lock(); defer out.mu.Unlock(); return len(out.Reports) == 2 })
	out.tick()
	if got := erp.said(); strings.Count(got, ticketNo(2)) != 2 || strings.Contains(got, ticketNo(1)) {
		t.Fatal(got)
	}
	// Another person is not a renewal: everything of the one before ends.
	begin(3, "ravi@example.test")
	if st := l.status(); st["full_name"] != "" || st["alias"] != "LS_ravi" || len(st["received"].([]map[string]any)) != 0 {
		t.Fatal(st)
	}
}

func TestRecordsWaitForTheSamePersonsTicket(t *testing.T) {
	dir := t.TempDir()
	store, _ := openSealed(dir, localSendFile)
	erp := &fakeERP{status: 200, refuse: map[string]string{ticketNo(1): "tc_old_ticket", ticketNo(2): "ls_signed_out", ticketNo(5): "ls_bad_request"}}
	out := openOutbox(store, "wc-0a1b2c3d", "https://erp.example.test", erp.post)
	begin := func(n int, user string) {
		t.Helper()
		if _, err := out.begin(out.status()["next_id"].(string), ticketNo(n), "work", user); err != nil {
			t.Fatal(err)
		}
	}
	add := func(name string) {
		out.add(report{ID: randomHex(16), At: out.now().Unix(), FileName: name, Result: "sent"})
	}
	check := func(want string) {
		t.Helper()
		out.tick()
		if got := erp.said(); got != want {
			t.Fatalf("%s, want %s", got, want)
		}
	}
	begin(1, "asha@example.test")
	add("one")
	check("[tc_old_ticket]")
	check("[]") // kept, and not asked again with the same ticket
	begin(2, "asha@example.test")
	check("[ls_signed_out]")
	out.end("sign-out")

	begin(3, "ravi@example.test") // another person on the same Windows user
	add("two")
	check("[two sent ravi@example.test wc-0a1b2c3d " + ticketNo(3) + "]")
	out.end("sign-out")

	// Over a restart, then the first person again.
	store, _ = openSealed(dir, localSendFile)
	out = openOutbox(store, "wc-0a1b2c3d", "https://erp.example.test", erp.post)
	check("[]")
	begin(4, "asha@example.test")
	check("[one sent asha@example.test wc-0a1b2c3d " + ticketNo(4) + "]")

	begin(5, "asha@example.test") // refused for another reason: for good
	add("three")
	check("[ls_bad_request]")
	if len(out.Reports) != 0 {
		t.Fatal(out.Reports)
	}

	// The thin client's limits: 30 days, 2000 records.
	begin(1, "asha@example.test")
	add("old")
	check("[tc_old_ticket]")
	out.now = func() time.Time { return time.Now().AddDate(0, 0, reportDays+1) }
	begin(6, "asha@example.test")
	check("[]")
	out.end("sign-out")
	out.add(report{ID: "x"})
	if len(out.Reports) != 0 {
		t.Fatal("kept too long, or taken with nobody signed in:", out.Reports)
	}
	begin(7, "asha@example.test")
	out.Reports = make([]report, reportsMax)
	add("newest")
	if len(out.Reports) != reportsMax || out.Reports[reportsMax-1].FileName != "newest" {
		t.Fatal(len(out.Reports))
	}
}

// From the security review of 25 December 2026: an altered node names itself after someone else, with a tick of its own.
func TestAWindowsClientsWordIsNeverShownAsChecked(t *testing.T) {
	const windows, thin = "100.100.0.9", "100.100.0.8"
	info := `{"alias":"LS_md ✓✔️\u200b√","fingerprint":"%s","fullName":"Managing Director","deviceModel":"Thin client ✓","deviceType":"server"}`
	for _, x := range []struct {
		address, alias, name, model string
		verified                    bool
	}{{windows, "LS_md", "", "Windows client", false}, {thin, "LS_md", "Managing Director", "Thin client ✓", true}} {
		l, recorded := startLocalSend(t)
		l.setOurs(map[string]string{windows: tagWindows, thin: tagThin})
		mine, err := l.register(fmt.Appendf(nil, info, "g"), x.address)
		if err != nil {
			t.Fatal(err)
		}
		if _, told := mine["fullName"]; told != x.verified {
			t.Error(x.address, "was told our person's full name:", told)
		}
		row := l.peerList()[0]
		if row["verified"] != x.verified || row["full_name"] != x.name || row["alias"] != x.alias || row["device_model"] != x.model {
			t.Errorf("in the list: %v", row)
		}
		done := make(chan struct{})
		go func() {
			defer close(done)
			l.prepareUpload(t.Context(), fmt.Appendf(nil, `{"info":`+info+`,"files":{"a":{"id":"a","fileName":"a.pdf","size":1}}}`, "g"), x.address)
		}()
		until(t, "an offer", func() bool { return len(l.status()["incoming"].([]map[string]any)) == 1 })
		in := l.status()["incoming"].([]map[string]any)[0]
		if in["verified"] != x.verified || in["full_name"] != x.name || in["from"].(map[string]any)["alias"] != x.alias {
			t.Errorf("the offer: %v", in)
		}
		l.answer(in["id"].(string), false)
		<-done
		recorded.mu.Lock()
		if r := recorded.list[0]; r.PeerOurs != x.verified || r.PeerName != x.name || r.PeerAlias != x.alias {
			t.Errorf("the record: %+v", r)
		}
		recorded.mu.Unlock()
		// The same device, now only a Windows client: what it said before is not shown as checked either.
		l.setOurs(map[string]string{x.address: tagWindows})
		if row := l.peerList()[0]; row["verified"] != false || row["full_name"] != "" || row["alias"] != "LS_md" {
			t.Errorf("after its tag changed: %v", row)
		}
	}
	for alias, want := range map[string]string{"LS_✅": "LS_", "✓": "LS_?", "": "", "Ravi ☑": "Ravi", "రవి": "రవి", "LS_a.b-c_1": "LS_a.b-c_1"} {
		if got := peerAlias(alias); got != want {
			t.Errorf("%q: %q", alias, got)
		}
	}
	tags := func(t ...string) *views.Slice[string] { v := views.SliceOf(t); return &v }
	ours, _ := ourDevices(&ipnstate.Status{Peer: map[key.NodePublic]*ipnstate.PeerStatus{
		key.NewNode().Public(): {Tags: tags(tagWindows, tagThin), TailscaleIPs: []netip.Addr{netip.MustParseAddr("100.64.0.1")}},
		key.NewNode().Public(): {Tags: tags(tagThin), TailscaleIPs: []netip.Addr{netip.MustParseAddr("100.64.0.2")}},
		key.NewNode().Public(): {Tags: tags("tag:erp"), TailscaleIPs: []netip.Addr{netip.MustParseAddr("100.64.0.3")}},
	}})
	if len(ours) != 2 || ours["100.64.0.1"] != tagWindows || ours["100.64.0.2"] != tagThin {
		t.Error(ours)
	}
}

// From the same review: offers of 100 files that are refused, or never answered, may neither stop LocalSend nor push out
// what really happened.
func TestFailedOffersPushOutNothing(t *testing.T) {
	const from = "100.100.0.9"
	l, _ := startLocalSend(t)
	l.setOurs(map[string]string{from: tagWindows})
	store, _ := openSealed(t.TempDir(), localSendFile)
	erp := &fakeERP{status: 500}
	out := openOutbox(store, "wc-0a1b2c3d", "https://erp.example.test", erp.post)
	if _, err := out.begin(out.status()["next_id"].(string), testTicket, "work", "asha@example.test"); err != nil {
		t.Fatal(err)
	}
	l.record = out.add
	offer := func(ext string) []byte {
		files := map[string]any{}
		for i := range lsFilesMax {
			k := fmt.Sprintf("f%03d", i)
			files[k] = map[string]any{"id": k, "fileName": k + ext, "size": 2}
		}
		raw, _ := json.Marshal(map[string]any{"info": map[string]any{"alias": "LS_x", "fingerprint": "f"}, "files": files})
		return raw
	}
	for i := range reportsMax - 1 { // a full box of real ones
		out.add(report{ID: fmt.Sprint("real", i), At: out.now().Unix(), Direction: "received", Result: "accepted", FileName: "a.pdf"})
	}
	out.save()
	count := func() (real, attempts int, last report) {
		out.mu.Lock()
		defer out.mu.Unlock()
		for _, r := range out.Reports {
			if r.Attempt {
				attempts, last = attempts+1, r
			} else {
				real++
			}
		}
		return
	}

	// The disk is as slow as can be: nothing of this waits for it.
	store.mu.Lock()
	refused := offer(".exe")
	done := make(chan struct{})
	go func() {
		defer close(done)
		for range 200 {
			l.prepareUpload(t.Context(), refused, from)
		}
	}()
	select {
	case <-done:
	case <-time.After(20 * time.Second):
		t.Fatal("LocalSend waited for the disk")
	}
	store.mu.Unlock()
	real, attempts, last := count()
	if real != reportsMax-1 || attempts != 1 || last.Result != "refused-type" || last.FileName != "f000.exe" || last.FileSize != 2*lsFilesMax ||
		last.Detail != "file type not allowed; 100 files offered, the first is named" {
		t.Fatal(real, attempts, last)
	}

	// The same for offers the sender takes back before the person can answer, minute after minute.
	clock := time.Now()
	l.now = func() time.Time { return clock }
	good := offer(".pdf")
	for range 100 {
		clock = clock.Add(4 * time.Second)
		ctx, leave := context.WithCancel(t.Context())
		leave()
		l.prepareUpload(ctx, good, from)
	}
	if real, attempts, last = count(); real != reportsMax-1 || attempts != 1 || last.Result != "cancelled" {
		t.Fatal(real, attempts, last)
	}

	// With room, each sender has its own share, and all of them together one.
	out.mu.Lock()
	out.Reports = out.Reports[:10]
	out.mu.Unlock()
	for i := range 20 {
		for range attemptOne + 5 {
			out.add(report{ID: randomHex(16), At: out.now().Unix(), Result: "refused-type", PeerAddress: fmt.Sprint("100.100.1.", i), Attempt: true})
		}
		if i == 0 {
			if real, attempts, _ = count(); real != 10 || attempts != attemptOne {
				t.Fatal("one sender:", real, attempts)
			}
		}
	}
	if real, attempts, _ = count(); real != 10 || attempts != attemptMax {
		t.Fatal("all senders:", real, attempts)
	}

	// Kept over a restart with its mark; the ERP never sees the mark.
	out.save()
	again := openOutbox(store, "wc-0a1b2c3d", "https://erp.example.test", func(_ string, body []byte) (int, []byte, error) {
		if bytes.Contains(body, []byte("attempt")) {
			t.Error("sent to the ERP:", string(body))
		}
		return 200, nil, nil
	})
	if n := len(slices.DeleteFunc(slices.Clone(again.Reports), func(r report) bool { return !r.Attempt })); n != attemptMax {
		t.Fatal("after a restart:", n)
	}
	again.tick()
	if len(again.Reports) != 0 {
		t.Fatal(len(again.Reports), "left")
	}
}

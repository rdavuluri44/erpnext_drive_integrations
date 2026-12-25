package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const testStatement = "St4tement_0123456789-abcdefghijk"

// The ERP's statement goes to our own devices, is listed beside the address the private network reports, never counts as
// checked, and is gone at the sign-out.
func TestStatements(t *testing.T) {
	const windows, thin, stranger = "100.100.0.9", "100.100.0.8", "100.100.0.7"
	l, recorded, _ := startLocalSend(t)
	now := time.Now()
	l.now = func() time.Time { return now }
	l.setOurs(map[string]string{windows: tagWindows, thin: tagThin})
	told := func(address string) any { l.mu.Lock(); defer l.mu.Unlock(); return l.infoFor(address)["statement"] }

	for _, bad := range []string{"", "short", strings.Repeat("a", 129), "with space 0123456789", "quote\"0123456789abcdef", "0123456789abcdef\n", "ప్రకటన0123456789abc"} {
		_, err := l.setStatement(bad)
		var why *refusal
		if !errors.As(err, &why) || why.status != 400 {
			t.Errorf("took %q", bad)
		}
	}
	if told(windows) != nil {
		t.Error("a statement before there is one")
	}
	if _, err := l.setStatement(testStatement); err != nil {
		t.Fatal(err)
	}
	select {
	case <-l.refresh:
	default:
		t.Error("the others are not told at once")
	}
	if told(windows) != testStatement || told(thin) != testStatement || told(stranger) != nil {
		t.Error("who gets it:", told(windows), told(thin), told(stranger))
	}
	now = now.Add(statementFor)
	if told(windows) != nil {
		t.Error("still sent when the ERP takes it no longer")
	}

	// Another's.
	info := func(statement string) []byte {
		b, _ := json.Marshal(map[string]any{"alias": "LS_ravi", "fingerprint": "g", "statement": statement, "address": thin})
		return b
	}
	for given, want := range map[string]string{testStatement: testStatement, "<b>not a statement</b>": "", strings.Repeat("a", 129): ""} {
		now = now.Add(time.Minute)
		if _, err := l.register(info(given), windows); err != nil {
			t.Fatal(err)
		}
		if row := l.peerList()[0]; row["statement"] != want || row["address"] != windows || row["verified"] != false || row["full_name"] != "" {
			t.Errorf("in the list: %v", row)
		}
	}
	done := make(chan struct{})
	go func() {
		defer close(done)
		l.prepareUpload(t.Context(), fmt.Appendf(nil, `{"info":%s,"files":{"a":{"id":"a","fileName":"a.pdf","size":1}}}`, info(testStatement)), windows)
	}()
	until(t, "an offer", func() bool { return len(l.status()["incoming"].([]map[string]any)) == 1 })
	in := l.status()["incoming"].([]map[string]any)[0]
	if in["statement"] != testStatement || in["verified"] != false || in["from"].(map[string]any)["address"] != windows {
		t.Errorf("the offer: %v", in)
	}
	l.answer(in["id"].(string), false)
	<-done
	recorded.mu.Lock()
	b, _ := json.Marshal(recorded.list[0])
	recorded.mu.Unlock()
	if !bytes.Contains(b, []byte(`"peer_statement":"`+testStatement+`"`)) || !bytes.Contains(b, []byte(`"peer_verified":false`)) {
		t.Errorf("the record: %s", b)
	}

	l.setStatement(testStatement)
	l.end()
	l.begin("ravi@example.test")
	if told(windows) != nil || len(l.peerList()) != 0 {
		t.Error("the next person's name goes with the last one's statement")
	}
	l.end()
	if _, err := l.setStatement(testStatement); err == nil {
		t.Error("taken with nobody signed in")
	}
}

// Our own statement is in no file, not even a sealed one; another's is only in a record that waits, and leaves with it.
func TestStatementsAndTheDisk(t *testing.T) {
	dir := t.TempDir()
	store, _ := openSealed(dir, localSendFile)
	out := openOutbox(store, "pc", "https://erp.example.test", func(string, []byte) (int, []byte, error) { return 0, nil, errors.New("down") })
	l, _, _ := startLocalSend(t)
	l.record = out.add
	st := out.status()
	if _, err := out.begin(st["next_id"].(string), testTicket, "work", "asha.k@example.test"); err != nil {
		t.Fatal(err)
	}
	const mine, theirs = "mine_0123456789abcdef", "theirs_0123456789abcdef"
	l.setStatement(mine)
	l.setOurs(map[string]string{"100.100.0.9": tagWindows})
	l.mu.Lock()
	l.attempt(&lsOffer{address: "100.100.0.9", info: peerInfo{alias: "LS_ravi", fingerprint: "g", statement: theirs}, files: []lsFile{{name: "a.pdf"}}}, "cancelled", "")
	l.mu.Unlock()
	out.save()
	kept := func() string {
		raw, err := os.ReadFile(filepath.Join(dir, localSendFile))
		if err != nil {
			t.Fatal(err)
		}
		if bytes.Contains(raw, []byte(theirs)) {
			t.Error("readable in the file")
		}
		again, err := openSealed(dir, localSendFile)
		if err != nil {
			t.Fatal(err)
		}
		plain, _ := again.ReadState(outboxKey)
		return string(plain)
	}
	if s := kept(); strings.Contains(s, mine) || !strings.Contains(s, theirs) {
		t.Error("kept:", strings.Contains(s, mine), strings.Contains(s, theirs))
	}
	out.mu.Lock()
	out.Reports = nil
	out.touch()
	out.mu.Unlock()
	out.save()
	if strings.Contains(kept(), theirs) {
		t.Error("left after the record was sent")
	}
}

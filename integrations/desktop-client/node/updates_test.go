package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestTheUpdatersStateForTheDesk(t *testing.T) {
	file := filepath.Join(t.TempDir(), "update-status.json")
	if _, err := updateStatus(file, ""); err == nil {
		t.Error("an answer without a place on the network")
	}
	if got, err := updateStatus(file, "ab"); err != nil || got["machine_key"] != "ab" || got["last_good"] != "" {
		t.Errorf("no file yet: %v %v", got, err)
	}
	os.WriteFile(file, []byte(`{"version":"1.2.3","channel":"stable","last_good":"2027-01-10T12:00:00Z","reason":"ok","secret":"x"}`), 0o600)
	got, err := updateStatus(file, "ab")
	if err != nil || len(got) != 4 || got["version"] != "1.2.3" || got["last_good"] != "2027-01-10T12:00:00Z" || got["reason"] != "ok" {
		t.Errorf("%v %v", got, err)
	}
	os.WriteFile(file, []byte("{"), 0o600)
	if got, err := updateStatus(file, "ab"); err != nil || got["version"] != "" {
		t.Errorf("a damaged file: %v %v", got, err)
	}
}

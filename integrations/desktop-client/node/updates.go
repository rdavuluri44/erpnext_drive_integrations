package main

// How this PC's updater is doing, for the Desk, which tells the ERP: the administrators hear of a PC that gets no updates
// (erpnext_drive_integrations/desktop_updates/pcs.py). The updater writes it down beside the versions
// (update/README.md, "A PC that gets no updates"); here it is only read, and only these fields go on.

import (
	"encoding/json"
	"io"
	"os"
	"path/filepath"
)

// updateStatusFile: this program lies in <root>\versions\<version>.
func updateStatusFile() string {
	exe, err := os.Executable()
	if err != nil {
		return ""
	}
	return filepath.Join(filepath.Dir(exe), "..", "..", "update-status.json")
}

// updateStatus answers also when there is nothing to read: the PC is known, and its last good check is empty.
func updateStatus(file, machine string) (map[string]string, error) {
	if machine == "" {
		return nil, refuse(409, "not-ready", "this PC has no place on the private network yet")
	}
	var s struct {
		Version  string `json:"version"`
		LastGood string `json:"last_good"`
		Reason   string `json:"reason"`
	}
	if f, err := os.Open(file); err == nil {
		data, _ := io.ReadAll(io.LimitReader(f, 4096))
		f.Close()
		json.Unmarshal(data, &s)
	}
	return map[string]string{"machine_key": machine, "version": s.Version, "last_good": s.LastGood, "reason": s.Reason}, nil
}

package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strconv"
	"sync"
	"time"

	"example.com/erp/wc-node/support"
)

// supporter is support viewing: an administrator looks at the client's window. The package support/ is it.
type supporter interface {
	Window(hwnd uintptr, visible bool)
	Answer(id string, allow bool)
	End(id string)
	SignedOut()
	Close()
}

// startSupport is the one place where support viewing plugs in. It listens on the private network only, and shows the
// window of the process that started this one, the app. An error means no support viewing in this run, never a failed
// start.
func startSupport(n *node, in config, send func(message any)) (supporter, error) {
	lc, err := n.srv.LocalClient()
	if err != nil {
		return nil, err
	}
	title := in.DeviceName
	if title == "" {
		title = hostname()
	}
	log := &supportRecord{path: filepath.Join(in.StateDir, supportRecordFile)}
	s, err := support.New(support.Options{
		AppPID: uint32(os.Getppid()), Admins: in.SupportAdmins, Title: title, WhoIs: lc.WhoIs,
		Send:           func(m support.Message) { send(m) },
		Record:         log.add,
		ConsentTimeout: time.Duration(in.SupportConsentSeconds) * time.Second,
		SessionLimit:   time.Duration(in.SupportSessionMinutes) * time.Minute,
	})
	if err != nil {
		return nil, err
	}
	ln, err := n.srv.Listen("tcp", ":"+strconv.Itoa(support.Port))
	if err != nil {
		s.Close()
		return nil, err
	}
	go s.Serve(ln)
	return s, nil
}

// The support record: who asked, when, the answer. The one file that names a person in clear (../CONTRACT.md, section 6).
const supportRecordFile, supportRecordLines = "support-record.jsonl", 1000

type supportRecord struct {
	mu   sync.Mutex
	path string
}

// add puts one line at the end and drops the oldest over the limit. The file is replaced whole, so a crash leaves the
// old one or the new one.
func (r *supportRecord) add(e support.Entry) {
	line, err := json.Marshal(e)
	if err != nil {
		return
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	old, err := os.ReadFile(r.path)
	if err != nil && !os.IsNotExist(err) {
		return // in use elsewhere: never replaced by a shorter one
	}
	lines := bytes.SplitAfter(old, []byte("\n"))
	if last := len(lines) - 1; len(lines[last]) > 0 {
		lines[last] = append(lines[last], '\n')
	} else {
		lines = lines[:last]
	}
	lines = append(lines, append(line, '\n'))
	if len(lines) > supportRecordLines {
		lines = lines[len(lines)-supportRecordLines:]
	}
	tmp := r.path + ".new"
	if os.WriteFile(tmp, bytes.Join(lines, nil), 0600) == nil {
		os.Rename(tmp, r.path)
	}
}

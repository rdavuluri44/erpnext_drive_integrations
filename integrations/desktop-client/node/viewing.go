package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf8"

	"example.com/erp/wc-node/support"
)

// supporter is support viewing: an administrator looks at the client's window. The package support/ is it.
type supporter interface {
	Window(hwnd uintptr, visible bool)
	Answer(id string, allow bool)
	End(id string)
	Bar(id string, shown bool)
	SignedOut()
	Close()
}

// startSupport is the one place where support viewing plugs in. It listens on the private network only, and shows the
// window of the process that started this one, the app. An error means no support viewing in this run, never a failed
// start.
func startSupport(n *node, in config, may func(context.Context, string) (bool, error), send func(message any)) (supporter, error) {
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
		AppPID: uint32(os.Getppid()), MayView: may, Title: title, WhoIs: lc.WhoIs,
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

// Who may view is the ERP's list of persons (CONTRACT.md, section 13), asked for one person at a time, over the private
// network. The question is signed with the approval's key, so only an approved PC learns who is on the list.
const mayViewMethod = "/api/method/erpnext_drive_integrations.private_network.support_viewers.may_view"

const viewerMax = 140 // characters of a sign-in name

var errNoList = errors.New("the list was not reached")

// mayView asks the ERP. An error means that it gave no usable answer.
func mayView(r *renewal, post poster) func(context.Context, string) (bool, error) {
	return func(ctx context.Context, viewer string) (bool, error) {
		if utf8.RuneCountInString(viewer) > viewerMax || !utf8.ValidString(viewer) || strings.ContainsFunc(viewer, unicode.IsControl) {
			return false, nil // a line feed would make another text of the signed one
		}
		machine, name := r.node(), hostname()
		signature, err := r.signed("wc-support-v1", r.origin, machine, name, viewer)
		if machine == "" || err != nil {
			return false, errNoList
		}
		body, err := json.Marshal(map[string]string{"machine_key": machine, "name": name, "viewer": viewer, "signature": signature})
		if err != nil {
			return false, errNoList
		}
		type reply struct {
			status int
			raw    []byte
			err    error
		}
		c := make(chan reply, 1)
		go func() {
			status, raw, err := post(r.origin+mayViewMethod, body)
			c <- reply{status, raw, err}
		}()
		select {
		case <-ctx.Done():
			return false, errNoList
		case a := <-c:
			var said struct {
				Message struct {
					OK      bool   `json:"ok"`
					Allowed *bool  `json:"allowed"`
					Code    string `json:"code"`
				} `json:"message"`
			}
			if a.err != nil || a.status != 200 || json.Unmarshal(a.raw, &said) != nil {
				return false, errNoList
			}
			if said.Message.OK && said.Message.Allowed != nil {
				return *said.Message.Allowed, nil
			}
			if said.Message.Code == "not_known" { // this PC's approval was ended
				return false, nil
			}
			return false, errNoList
		}
	}
}

// The support record: who asked, when, the answer. The one file that names a person in clear (../CONTRACT.md, section 6).
const supportRecordFile, supportRecordLines = "support-record.jsonl", 1000

type supportRecord struct {
	mu   sync.Mutex
	path string
	last map[string]time.Time // when a refused caller was last recorded, by address
}

// refusedEvery: a device that is refused again and again is recorded once in this time.
const refusedEvery = time.Minute

func refusedLine(line []byte) bool { return bytes.Contains(line, []byte(`"answer":"refused`)) }

// add puts one line at the end and drops the oldest over the limit, refused callers first: a device that may not look
// cannot push out the record of who did. The file is replaced whole, so a crash leaves the
// old one or the new one.
func (r *supportRecord) add(e support.Entry) {
	line, err := json.Marshal(e)
	if err != nil {
		return
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	if refusedLine(line) {
		if at, ok := r.last[e.Address]; ok && e.Time.Sub(at) < refusedEvery {
			return
		}
		if r.last == nil || len(r.last) > 1000 {
			r.last = map[string]time.Time{}
		}
		r.last[e.Address] = e.Time
	}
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
	extra := len(lines) - supportRecordLines
	lines = slices.DeleteFunc(lines, func(l []byte) bool {
		if extra <= 0 || !refusedLine(l) {
			return false
		}
		extra--
		return true
	})
	lines = lines[max(0, extra):]
	tmp := r.path + ".new"
	if os.WriteFile(tmp, bytes.Join(lines, nil), 0600) == nil {
		os.Rename(tmp, r.path)
	}
}

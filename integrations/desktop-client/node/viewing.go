package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"sync"
	"time"

	"example.com/erp/wc-node/support"
)

// supporter is support viewing: a helper looks at the client's window from the Desk. The package support/ is it.
type supporter interface {
	Open(id string)
	Cover(seq int64, all bool, boxes [][4]int)
	PageGone()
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
func startSupport(n *node, in config, erp support.ERP, send func(message any)) (supporter, error) {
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
		AppPID: uint32(os.Getppid()), ERP: erp, Title: title, WhoIs: lc.WhoIs,
		Send:   func(m support.Message) { send(m) },
		Record: log.add,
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

// The ERP's word on a view (CONTRACT.md, section 17), over the private network. Each call is signed with the approval's key.
const viewMethod, answerMethod = "/api/method/erpnext_drive_integrations.support_help.device_api.view",
	"/api/method/erpnext_drive_integrations.support_help.device_api.answer"

var errNoAnswer = errors.New("the ERP gave no usable answer")

var viewForm = regexp.MustCompile(`^[0-9a-f]{32}$`)

type viewCalls struct {
	r    *renewal
	post poster
}

// call posts body with our key's name, the device and the signature over the lines, and reads the message.
func (v viewCalls) call(ctx context.Context, method string, body map[string]string, word string, more ...string) (raw json.RawMessage, err error) {
	machine, name := v.r.node(), hostname()
	if machine == "" {
		return nil, errNoAnswer
	}
	signature, err := v.r.signed(append([]string{word, v.r.origin, machine, name}, more...)...)
	if err != nil {
		return nil, errNoAnswer
	}
	body["machine_key"], body["name"], body["signature"] = machine, name, signature
	return v.plain(ctx, method, body)
}

// plain posts body as it is: what it holds is the proof.
func (v viewCalls) plain(ctx context.Context, method string, body map[string]string) (json.RawMessage, error) {
	sent, err := json.Marshal(body)
	if err != nil {
		return nil, errNoAnswer
	}
	c := make(chan json.RawMessage, 1)
	go func() {
		var said struct {
			Message json.RawMessage `json:"message"`
		}
		status, raw, err := v.post(v.r.origin+method, sent)
		if err != nil || status != 200 || json.Unmarshal(raw, &said) != nil {
			said.Message = nil
		}
		c <- said.Message
	}()
	select {
	case <-ctx.Done():
		return nil, errNoAnswer
	case raw := <-c:
		if raw == nil {
			return nil, errNoAnswer
		}
		return raw, nil
	}
}

func (v viewCalls) View(ctx context.Context, view string) (support.State, error) {
	var no support.State
	if !viewForm.MatchString(view) {
		return no, errNoAnswer
	}
	raw, err := v.call(ctx, viewMethod, map[string]string{"view": view}, "wc-support-view-v1", view)
	if err != nil {
		return no, err
	}
	var m struct {
		OK            bool   `json:"ok"`
		Code          string `json:"code"`
		Allowed       *bool  `json:"allowed"`
		State         string `json:"state"`
		Helper        string `json:"helper"`
		Attempt       int    `json:"attempt"`
		Relay         string `json:"relay"`
		Challenge     string `json:"challenge"`
		Reason        string `json:"reason"`
		Seconds       int    `json:"seconds"`
		AnswerSeconds int    `json:"answer_seconds"`
	}
	if json.Unmarshal(raw, &m) != nil {
		return no, errNoAnswer
	}
	if !m.OK && m.Code == "not_known" { // this PC's approval was ended
		return support.State{Reason: "not_allowed"}, nil
	}
	if !m.OK || m.Allowed == nil {
		return no, errNoAnswer
	}
	return support.State{Allowed: *m.Allowed, State: m.State, Helper: m.Helper, Attempt: m.Attempt, Relay: m.Relay, Challenge: m.Challenge, Reason: m.Reason,
		Seconds: m.Seconds, AnswerSeconds: m.AnswerSeconds}, nil
}

func (v viewCalls) Answer(ctx context.Context, view, challenge, answer string) (bool, error) {
	if !viewForm.MatchString(view) || !challengeForm.MatchString(challenge) {
		return false, errNoAnswer // a line feed would make another text of the signed one
	}
	raw, err := v.call(ctx, answerMethod, map[string]string{"view": view, "challenge": challenge, "answer": answer}, "wc-support-answer-v1", view, challenge, answer)
	if err != nil {
		return false, err
	}
	var m struct {
		OK bool `json:"ok"`
	}
	if json.Unmarshal(raw, &m) != nil {
		return false, errNoAnswer
	}
	return m.OK, nil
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

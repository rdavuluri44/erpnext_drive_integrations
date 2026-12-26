package main

// The helper: what the Desk's page asks on 127.0.0.1 (CONTRACT.md, section 2), with the thin client's calls, answers
// and error codes (thinclient-localsend's local API; thinclient-web-helper's /session calls).

import (
	"encoding/json"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	helperToken   = "X-Thinclient-Web-Token"
	helperBodyMax = 4096
)

// helperDoor: with the token, the Desk's page needs a few connections at once.
func helperDoor(ln net.Listener) net.Listener { return newDoor(ln, doorPlaces, doorKnown) }

type helper struct {
	host   string // 127.0.0.1:<port>
	origin string // the Desk's
	token  string
	ls     *localSend
	out    *outbox
	renew  *renewal
	signed func() // the person or the session changed
}

func (h *helper) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	ours := r.Header.Get("Origin") == h.origin
	if ours {
		w.Header().Set("Access-Control-Allow-Origin", h.origin)
		w.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
		w.Header().Set("Access-Control-Allow-Headers", helperToken+", Content-Type")
		w.Header().Set("Access-Control-Allow-Private-Network", "true")
		w.Header().Set("Access-Control-Max-Age", "600")
		w.Header().Set("Vary", "Origin")
	}
	var answer any
	var err error
	switch {
	case r.Host != h.host:
		err = refuse(403, "not-allowed", "wrong host") // a web page's own name pointed at 127.0.0.1
	case !ours:
		err = refuse(403, "not-allowed", "only the Desk may ask")
	case r.Method == http.MethodOptions:
		w.WriteHeader(http.StatusNoContent)
		return
	case !same(r.Header.Get(helperToken), h.token):
		err = refuse(403, "not-allowed", "the token is missing or old; reload the Desk")
	default:
		letIn(r)
		http.NewResponseController(w).SetReadDeadline(time.Now().Add(uploadWait))
		answer, err = h.answer(r)
	}
	if err != nil {
		why := refuse(500, "failed", "it did not work")
		errors.As(err, &why)
		w.Header().Set("Connection", "close")
		writeJSON(w, why.status, map[string]string{"error": why.code, "message": why.message})
		return
	}
	if file, ok := answer.([]byte); ok { // a received file: never a type a browser would show
		w.Header().Set("Content-Type", "application/octet-stream")
		w.Header().Set("Content-Disposition", "attachment")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Content-Length", strconv.Itoa(len(file)))
		w.Write(file)
		return
	}
	writeJSON(w, 200, answer)
}

func (h *helper) answer(r *http.Request) (any, error) {
	unknown := refuse(404, "unknown", "unknown request")
	p := strings.Split(strings.TrimPrefix(r.URL.Path, "/"), "/")
	path := r.Method + " " + r.URL.Path
	if path == "POST /localsend/send" {
		return h.send(r)
	}
	raw, err := readBody(r.Body, helperBodyMax)
	if err != nil {
		return nil, err
	}
	// Read as an object where a call takes one; a text field of another type counts as empty.
	var fields map[string]any
	object := func() error {
		if len(strings.TrimSpace(string(raw))) > 0 && json.Unmarshal(raw, &fields) != nil {
			return refuse(400, "bad-request", "the request is not a JSON object")
		}
		return nil
	}
	text := func(key string) string { s, _ := fields[key].(string); return s }
	switch path {
	case "GET /ping":
		return map[string]bool{"ok": true}, nil
	case "GET /session/status":
		return h.out.status(), nil
	case "POST /session/begin":
		if err := object(); err != nil {
			return nil, err
		}
		if !h.ls.isFor(text("user")) {
			h.ls.end() // while its last records are still the person's before
		}
		answer, err := h.out.begin(text("session_id"), text("ticket"), text("profile"), text("user"))
		if err == nil {
			h.ls.begin(text("user"))
			h.signed()
		}
		return answer, err
	case "POST /session/end":
		if err := object(); err != nil {
			return nil, err
		}
		reason := text("reason")
		if reason == "" {
			reason = "sign-out"
		}
		ended, err := h.signOut(reason)
		return map[string]bool{"ended": ended}, err
	case "GET /localsend/status":
		return h.ls.status(), nil
	case "GET /localsend/peers":
		return map[string]any{"peers": h.ls.peerList()}, nil
	case "POST /localsend/peers/refresh":
		select {
		case h.ls.refresh <- struct{}{}:
		default:
		}
		return map[string]bool{"started": true}, nil
	case "POST /localsend/me":
		if err := object(); err != nil {
			return nil, err
		}
		return h.ls.setFullName(text("full_name"))
	case "POST /localsend/statement":
		if err := object(); err != nil {
			return nil, err
		}
		return h.ls.setStatement(text("statement"))
	case "POST /renewal/proof":
		if err := object(); err != nil {
			return nil, err
		}
		return h.renew.proof(text("challenge"))
	case "GET /updates/status":
		return updateStatus(updateStatusFile(), h.renew.node())
	case "POST /localsend/end":
		h.ls.end()
		h.signed()
		return map[string]bool{"ended": true}, nil
	}
	if p[0] != "localsend" || len(p) < 3 || p[2] == "" {
		return nil, unknown
	}
	if len(p) == 3 && r.Method == "GET" && p[1] == "send" {
		return h.ls.transfer(p[2])
	}
	if len(p) == 3 && r.Method == "GET" && p[1] == "received" {
		return h.ls.file(p[2])
	}
	if len(p) != 4 || r.Method != "POST" {
		return nil, unknown
	}
	switch p[1] + "/" + p[3] {
	case "incoming/accept", "incoming/decline":
		return h.ls.answer(p[2], p[3] == "accept")
	case "received/saved":
		if err := object(); err != nil {
			return nil, err
		}
		return h.ls.saved(p[2], text("result"), text("drive_path"), text("drive_link"))
	case "received/failed":
		if err := object(); err != nil {
			return nil, err
		}
		return h.ls.failed(p[2], text("reason"))
	case "send/cancel":
		return h.ls.cancelSend(p[2])
	}
	return nil, unknown
}

// send takes a file's bytes and its name from the Desk's page: never a path, so the page cannot name a file of the PC.
func (h *helper) send(r *http.Request) (any, error) {
	to, name := r.URL.Query().Get("to"), r.URL.Query().Get("name")
	if r.ContentLength < 0 {
		return nil, refuse(400, "bad-request", "Content-Length is not a number")
	}
	if _, err := h.ls.canSend(to, name, r.ContentLength); err != nil { // before its bytes are read
		return nil, err
	}
	data, err := io.ReadAll(r.Body)
	if err != nil || int64(len(data)) != r.ContentLength {
		return nil, refuse(400, "bad-request", "the file did not arrive whole")
	}
	return h.ls.startSend(to, name, data)
}

// signOut ends everything of the person: first LocalSend, whose last records still carry the session, then the session.
func (h *helper) signOut(reason string) (bool, error) {
	h.ls.end()
	ended, err := h.out.end(reason)
	h.signed()
	return ended, err
}

// quietServer: HTTP/1.1 only, with time limits and nothing in a log.
func quietServer(handler http.Handler) *http.Server {
	s := &http.Server{Handler: handler, ErrorLog: log.New(io.Discard, "", 0), ReadHeaderTimeout: headerWait, IdleTimeout: connectionIdle, MaxHeaderBytes: headMax, ConnContext: withVisitor}
	s.Protocols = new(http.Protocols)
	s.Protocols.SetHTTP1(true)
	return s
}

// capped closes a connection over the limit at once.
func capped(ln net.Listener, limit int) net.Listener {
	return &cappedListener{ln, make(chan struct{}, limit)}
}

type cappedListener struct {
	net.Listener
	slots chan struct{}
}

func (l *cappedListener) Accept() (net.Conn, error) {
	for {
		c, err := l.Listener.Accept()
		if err != nil {
			return nil, err
		}
		select {
		case l.slots <- struct{}{}:
			return &cappedConn{Conn: c, free: sync.OnceFunc(func() { <-l.slots })}, nil
		default:
			c.Close()
		}
	}
}

type cappedConn struct {
	net.Conn
	free func()
}

func (c *cappedConn) Close() error { defer c.free(); return c.Conn.Close() }

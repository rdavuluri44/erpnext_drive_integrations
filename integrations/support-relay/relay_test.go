package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"
	"tailscale.com/ipn/ipnstate"
	"tailscale.com/types/key"
	"tailscale.com/types/views"
)

const testKey = "relay-key-0123456789abcdef-0123456789"

var testView, testTicket, testSecret = strings.Repeat("c", 32), strings.Repeat("1", 64), strings.Repeat("ab", 32)
var ticketLine = `{"ticket":"` + testTicket + `"}`

// rig: the ERP and the device are ours; the helper is a real WebSocket client.
type rig struct {
	t         *testing.T
	l         *relay
	site, web *httptest.Server
	device    chan net.Conn // the device's end of each connection the relay makes
	logged    chan entry

	mu      sync.Mutex
	used    bool
	silent  bool
	allowed bool
	reason  string
	over    []string
	pass    map[string]any
	dialed  []string
	noDial  bool
	quit    context.CancelFunc
}

func newRig(t *testing.T, places int, change func(*timing)) *rig {
	r := &rig{t: t, device: make(chan net.Conn, 9), logged: make(chan entry, 9), allowed: true,
		pass: map[string]any{"ok": true, "device": "wc-0123abcd", "tag": "tag:desktopclient", "secret": testSecret, "seconds": 3600, "attempt": 1}}
	r.site = httptest.NewServer(http.HandlerFunc(r.erp))
	t.Cleanup(r.site.Close)
	ctx, stop := context.WithCancel(context.Background())
	r.l = newRelay(ctx, r.site.URL, testKey, places, func(_ context.Context, device, tag string) (net.Conn, error) {
		r.mu.Lock()
		defer r.mu.Unlock()
		r.dialed = append(r.dialed, device+" "+tag)
		if r.noDial {
			return nil, errNoDevice
		}
		a, b := net.Pipe()
		r.device <- b
		return a, nil
	}, func(e entry) { r.logged <- e })
	r.quit = stop
	r.l.time.settle = 300 * time.Millisecond
	if change != nil {
		change(&r.l.time)
	}
	r.web = httptest.NewServer(r.l)
	t.Cleanup(func() { stop(); r.l.live.Wait(); r.web.Close() })
	return r
}

// passFor is the end of the address as the ERP makes it.
func passFor(attempt int, ticket string) string {
	sum := sha256.Sum256([]byte(ticket))
	what := fmt.Sprintf("%s/%d-%x", testView, attempt, sum)
	mac := hmac.New(sha256.New, []byte(testKey))
	mac.Write([]byte("support-relay-v1 " + what))
	return fmt.Sprintf("%s-%x", what, mac.Sum(nil))
}

func (r *rig) erp(w http.ResponseWriter, q *http.Request) {
	r.mu.Lock()
	defer r.mu.Unlock()
	var in map[string]any
	json.NewDecoder(q.Body).Decode(&in)
	reply := func(m map[string]any) { b, _ := json.Marshal(map[string]any{"message": m}); w.Write(b) }
	if q.Header.Get("X-Support-Relay-Key") != testKey || q.Method != "POST" || r.silent {
		w.WriteHeader(500)
		return
	}
	switch strings.TrimPrefix(q.URL.Path, "/api/method/erpnext_drive_integrations.support_help.relay_api.") {
	case "redeem":
		if r.used || in["ticket"] != testTicket || in["view"] != testView {
			reply(map[string]any{"ok": false, "code": "not_allowed"})
			return
		}
		r.used = true
		reply(r.pass)
	case "still":
		if in["view"] != testView || fmt.Sprint(in["attempt"]) != "1" {
			reply(map[string]any{"ok": true, "allowed": false, "reason": "not_allowed"})
			return
		}
		if over, _ := in["over"].(string); over != "" {
			r.over = append(r.over, over)
			if r.allowed {
				r.allowed, r.reason = false, over
			}
		}
		reply(map[string]any{"ok": true, "allowed": r.allowed, "reason": r.reason, "seconds": 3600})
	default:
		w.WriteHeader(404)
	}
}

func (r *rig) stop(reason string) { r.mu.Lock(); r.allowed, r.reason = false, reason; r.mu.Unlock() }

type helper struct {
	t *testing.T
	c *websocket.Conn
	b []byte
}

func (r *rig) dial(p, origin string) (*helper, int) {
	h := http.Header{}
	if origin != "" {
		h.Set("Origin", origin)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	c, resp, err := websocket.Dial(ctx, r.web.URL+p, &websocket.DialOptions{HTTPHeader: h})
	if err != nil {
		if resp == nil {
			r.t.Fatal(err)
		}
		return nil, resp.StatusCode
	}
	c.SetReadLimit(-1)
	r.t.Cleanup(func() { c.CloseNow() })
	return &helper{t: r.t, c: c}, 101
}

// comes is a helper who has sent the first message.
func (r *rig) comes(first string) *helper { return r.with(1, testTicket, first) }

func (r *rig) with(attempt int, ticket, first string) *helper {
	r.t.Helper()
	h, code := r.dial(path+passFor(attempt, ticket), r.site.URL)
	if h == nil {
		r.t.Fatal(code)
	}
	if err := h.c.Write(context.Background(), websocket.MessageText, []byte(first)); err != nil {
		r.t.Fatal(err)
	}
	return h
}

func (h *helper) send(b ...byte) { h.c.Write(context.Background(), websocket.MessageBinary, b) }

// want waits for the next text message; the pictures before it are kept in b.
func (h *helper) want(word string) {
	h.t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	for {
		kind, raw, err := h.c.Read(ctx)
		if err != nil {
			h.t.Fatal("no word: ", err)
		}
		if kind == websocket.MessageBinary {
			h.b = append(h.b, raw...)
		} else if string(raw) != word {
			h.t.Fatalf("%s, want %s", raw, word)
		} else {
			return
		}
	}
}

func (h *helper) read(n int) []byte {
	h.t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	for len(h.b) < n {
		kind, raw, err := h.c.Read(ctx)
		if err != nil || kind != websocket.MessageBinary {
			h.t.Fatal("no picture: ", string(raw), err)
		}
		h.b = append(h.b, raw...)
	}
	out := h.b[:n]
	h.b = h.b[n:]
	return out
}

func must(t *testing.T, r io.Reader, want string) {
	t.Helper()
	b := make([]byte, len(want))
	if _, err := io.ReadFull(r, b); err != nil || string(b) != want {
		t.Fatalf("%q %v, want %q", b, err, want)
	}
}

func be(parts ...any) []byte {
	var b bytes.Buffer
	for _, p := range parts {
		binary.Write(&b, binary.BigEndian, p)
	}
	return b.Bytes()
}

func serverInit(w, h uint16) []byte {
	return append(be(w, h, []byte{32, 24, 0, 1}, uint16(255), uint16(255), uint16(255), []byte{16, 8, 0, 0, 0, 0}, uint32(2)), "PC"...)
}

func deviceLine() string { return "support-v1 " + testView + " " + testSecret + "\n" }

// open is a view after the protocol's beginning, on both ends.
func (r *rig) open() (*helper, net.Conn) {
	r.t.Helper()
	h := r.comes(ticketLine)
	d := <-r.device
	r.t.Cleanup(func() { d.Close() })
	d.SetDeadline(time.Now().Add(10 * time.Second))
	must(r.t, d, deviceLine())
	h.want(`{"ok":true}`)
	d.Write([]byte(version))
	if string(h.read(12)) != version {
		r.t.Fatal("version")
	}
	h.send([]byte(version)...)
	must(r.t, d, version)
	d.Write([]byte{2, 16, 1})
	if got := h.read(2); got[0] != 1 || got[1] != 1 {
		r.t.Fatal(got)
	}
	h.send(1)
	must(r.t, d, "\x01")
	d.Write([]byte{0, 0, 0, 0})
	h.read(4)
	h.send(0)
	must(r.t, d, "\x01") // always shared
	d.Write(serverInit(100, 50))
	if !bytes.Equal(h.read(26), serverInit(100, 50)) {
		r.t.Fatal("init")
	}
	return h, d
}

func (r *rig) wantEnd(want string) {
	r.t.Helper()
	select {
	case e := <-r.logged:
		if e.Ended != want || e.View != testView {
			r.t.Fatalf("%+v, want %s", e, want)
		}
	case <-time.After(8 * time.Second):
		r.t.Fatal("it did not end")
	}
}

// The same value stands in tests/test_support_help.py: the ERP makes it, the relay reads it.
func TestTheAddressIsTheERPs(t *testing.T) {
	const mac = "c6e5025fddc46e8c15ae96156801d25312be03d8b33c6ff31321cf6f32cb31ce"
	if p := passFor(1, testTicket); !strings.HasSuffix(p, "-"+mac) {
		t.Fatal(p)
	}
}

func TestWhoMayConnect(t *testing.T) {
	r := newRig(t, 2, nil)
	pass := path + passFor(1, testTicket)
	for _, x := range []struct {
		path, origin string
		want         int
	}{
		{pass, "", 403}, {pass, "https://evil.example.com", 403}, {pass, r.site.URL + ".evil.example.com", 403}, {pass, "null", 403},
		{pass, strings.Replace(r.site.URL, "http:", "https:", 1), 403},
		{pass, r.web.URL, 403},                                                                                 // the relay's own name is no page of ours
		{pass[:len(pass)-1] + "x", r.site.URL, 404}, {strings.Replace(pass, "/1-", "/2-", 1), r.site.URL, 403}, // signed for another attempt
		{strings.Replace(pass, "cc/", "cd/", 1), r.site.URL, 403},
		{path + testView, r.site.URL, 404}, {path + "x", r.site.URL, 404}, {pass + "/x", r.site.URL, 404}, {"/", r.site.URL, 404},
		{pass + "?ticket=" + testTicket, r.site.URL, 404}, // never in the address
	} {
		if _, code := r.dial(x.path, x.origin); code != x.want {
			t.Errorf("%s from %q: %d, want %d", x.path, x.origin, code, x.want)
		}
	}
}

func TestTheTicket(t *testing.T) {
	for name, first := range map[string]string{"another": `{"ticket":"` + strings.Repeat("2", 64) + `"}`, "none": `{}`, "no JSON": "x", "short": `{"ticket":"1"}`} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, 2, nil)
			r.comes(first).want(`{"ended":"not_allowed"}`)
			if len(r.dialed) != 0 {
				t.Fatal("a device was dialled")
			}
		})
	}
	t.Run("twice", func(t *testing.T) {
		r := newRig(t, 2, nil)
		r.open()
		r.comes(ticketLine).want(`{"ended":"not_allowed"}`)
	})
	t.Run("too late", func(t *testing.T) {
		r := newRig(t, 2, func(w *timing) { w.ticket = 100 * time.Millisecond })
		h, _ := r.dial(path+passFor(1, testTicket), r.site.URL)
		ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
		defer cancel()
		if _, _, err := h.c.Read(ctx); err == nil || ctx.Err() != nil {
			t.Fatal("it waited", err)
		}
	})
	t.Run("too many wait", func(t *testing.T) {
		r := newRig(t, 2, nil)
		want := func(pass string, want int) {
			t.Helper()
			if _, code := r.dial(path+pass, r.site.URL); code != want {
				t.Fatal(pass, code)
			}
		}
		// All from one address, as thin clients come: made-up addresses take no place, one attempt takes two of the eight.
		for range 20 {
			want(testView+"/1-"+strings.Repeat("0", 64)+"-"+strings.Repeat("0", 64), 403)
		}
		for i := range 4 {
			want(passFor(i, testTicket), 101)
			want(passFor(i, strings.Repeat("3", 64)), 101)
			want(passFor(i, testTicket), 503)
		}
		want(passFor(9, testTicket), 503)
	})
	t.Run("a guess or a second showing never reaches the ERP", func(t *testing.T) {
		r := newRig(t, 2, nil)
		r.silent = true // an ERP that is asked gives "lost"
		r.comes(`{"ticket":"` + strings.Repeat("2", 64) + `"}`).want(`{"ended":"not_allowed"}`)
		r.with(2, testTicket, ticketLine).want(`{"ended":"lost"}`)
		r.with(3, testTicket, ticketLine).want(`{"ended":"not_allowed"}`)
	})
	t.Run("a place is given back", func(t *testing.T) {
		r := newRig(t, 1, func(w *timing) { w.ticket = 50 * time.Millisecond })
		for range 5 {
			if _, code := r.dial(path+passFor(1, testTicket), r.site.URL); code != 101 {
				t.Fatal(code)
			}
			time.Sleep(200 * time.Millisecond)
		}
		r.l.mu.Lock()
		defer r.l.mu.Unlock()
		if len(r.l.from) != 0 {
			t.Fatal(r.l.from)
		}
	})
	t.Run("the ERP is not reachable", func(t *testing.T) {
		r := newRig(t, 1, nil)
		r.silent = true
		r.comes(ticketLine).want(`{"ended":"lost"}`)
		r = newRig(t, 1, nil)
		r.pass = map[string]any{"ok": false, "code": "not_available"}
		r.comes(ticketLine).want(`{"ended":"lost"}`)
	})
	t.Run("too many views", func(t *testing.T) {
		r := newRig(t, 1, nil)
		r.open()
		r.with(1, strings.Repeat("3", 64), `{"ticket":"`+strings.Repeat("3", 64)+`"}`).want(`{"ended":"lost"}`)
	})
	// What the ERP says is checked too: no other tag, no address for a name, no secret that would break the line.
	for name, change := range map[string]any{"tag": "tag:admin", "device": "100.64.0.1", "secret": "x\ny", "seconds": 0, "ok": false} {
		t.Run("a wrong "+name, func(t *testing.T) {
			r := newRig(t, 1, nil)
			r.pass[name] = change
			r.comes(ticketLine).want(`{"ended":"not_allowed"}`)
			if len(r.dialed) != 0 {
				t.Fatal("dialled", r.dialed)
			}
		})
	}
}

func TestPicturesAndWishes(t *testing.T) {
	r := newRig(t, 1, nil)
	h, d := r.open()
	// To the device: our own words only.
	format := append([]byte{0, 9, 9, 9, 32, 24, 0, 1}, serverInit(1, 1)[8:20]...)
	encodings := be([]byte{2, 7}, uint16(5), int32(7), int32(16), int32(-223), int32(-308), int32(0))
	request := be([]byte{3, 1}, uint16(0), uint16(0), uint16(100), uint16(50))
	go func() {
		h.send(format[:5]...) // in pieces
		h.send(format[5:]...)
		h.send(append(bytes.Clone(encodings), request...)...)
		h.send(4, 1, 0, 0, 0, 0, 0, 13)                                // a key
		h.send(5, 1, 0, 1, 0, 1)                                       // a click
		h.send(append(be([]byte{6, 0, 0, 0}, uint32(3)), "abc"...)...) // a clipboard
		h.send(request...)
	}()
	must(t, d, string(append([]byte{0, 0, 0, 0}, format[4:]...))+string(be([]byte{2, 0}, uint16(3), int32(16), int32(-223), int32(0)))+string(request)+string(request))
	// To the helper: the covered word before its picture, no clipboard, no bell.
	picture := append(be([]byte{0, 0}, uint16(3), uint16(0), uint16(0), uint16(10), uint16(5), int32(0)), bytes.Repeat([]byte{7}, 10*5*4)...)
	picture = append(picture, be(uint16(64), uint16(0), uint16(36), uint16(50), int32(16), uint32(3), []byte("zzz"), uint16(0), uint16(0), uint16(200), uint16(80), int32(-223))...)
	cut := func(s string) []byte { return append(be([]byte{3, 0, 0, 0}, uint32(len(s))), s...) }
	go func() {
		d.Write([]byte{2})
		d.Write(cut("a secret of the person"))
		d.Write(cut(strings.Repeat("x", 100000)))
		d.Write(cut("support-covered-v1 <b>"))
		d.Write(cut("support-covered-v1 part"))
		d.Write(picture)
		d.Write(cut("support-covered-v1 none"))
		d.Write(append(be([]byte{0, 0}, uint16(1), uint16(190), uint16(79), uint16(10), uint16(1), int32(0)), make([]byte, 40)...)) // fits the new size
	}()
	h.want(`{"covered":"part"}`)
	if len(h.b) != 0 {
		t.Fatalf("something came before: %q", h.b)
	}
	h.want(`{"covered":"none"}`)
	if !bytes.Equal(h.b, picture) {
		t.Fatalf("%q", h.b)
	}
	h.b = nil
	h.read(56)
	if len(h.b) != 0 {
		t.Fatalf("something more: %q", h.b)
	}
}

func TestWhatIsNotOurProtocolEndsTheView(t *testing.T) {
	rect := func(x, y, w, h uint16, enc int32, more ...any) []byte {
		return append(be([]byte{0, 0}, uint16(1), x, y, w, h, enc), be(more...)...)
	}
	for name, b := range map[string][]byte{
		"a colour map": {1}, "an unknown message": {250}, "outside": rect(99, 0, 2, 1, 0), "below": rect(0, 50, 1, 1, 0),
		"another encoding": rect(0, 0, 1, 1, 5), "a large ZRLE": rect(0, 0, 1, 1, 16, uint32(1<<20)), "no size": rect(0, 0, 0, 5, -223),
		"a huge size": rect(0, 0, 20000, 5, -223), "too many": {0, 0, 0xFF, 0xFF}, "a huge clipboard": be([]byte{3, 0, 0, 0}, uint32(1<<30)),
		"the smallest number": be([]byte{3, 0, 0, 0}, uint32(1<<31)),
	} {
		t.Run("device: "+name, func(t *testing.T) {
			r := newRig(t, 1, nil)
			h, d := r.open()
			d.Write(b)
			h.want(`{"ended":"lost"}`)
			r.wantEnd("lost")
			if _, err := d.Read(make([]byte, 1)); err == nil {
				t.Fatal("the device is still connected")
			}
		})
	}
	for name, b := range map[string][]byte{
		"an unknown message": {255, 0}, "file transfer": {7, 0, 0, 0}, "16 bits": append([]byte{0, 0, 0, 0, 16, 16, 0, 1}, make([]byte, 12)...),
		"many encodings": {2, 0, 0xFF, 0xFF}, "a huge clipboard": be([]byte{6, 0, 0, 0}, uint32(1<<30)),
		"the format after a request": append([]byte{3, 0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 32, 24, 0, 1}, make([]byte, 12)...),
	} {
		t.Run("helper: "+name, func(t *testing.T) {
			r := newRig(t, 1, nil)
			h, d := r.open()
			go io.Copy(io.Discard, d)
			h.send(b...)
			h.want(`{"ended":"lost"}`)
			r.wantEnd("lost")
		})
	}
	for name, b := range map[string]string{"another version": "RFB 003.003\n", "a web server": "HTTP/1.1 400"} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, 1, nil)
			h := r.comes(ticketLine)
			d := <-r.device
			must(t, d, deviceLine())
			go d.Write([]byte(b))
			h.want(`{"ok":true}`)
			h.want(`{"ended":"lost"}`)
		})
	}
}

func TestHowItEnds(t *testing.T) {
	quick := func(w *timing) { w.every, w.yes = 40*time.Millisecond, 400*time.Millisecond }
	for name, c := range map[string]struct {
		do           func(r *rig, h *helper, d net.Conn)
		reason, over string
	}{
		"the ERP says no":         {func(r *rig, _ *helper, _ net.Conn) { r.stop("ended_person") }, "ended_person", ""},
		"a reason we do not know": {func(r *rig, _ *helper, _ net.Conn) { r.stop("<b>") }, "not_allowed", ""},
		"the ERP is silent":       {func(r *rig, _ *helper, _ net.Conn) { r.mu.Lock(); r.silent = true; r.mu.Unlock() }, "lost", ""},
		"the device leaves":       {func(_ *rig, _ *helper, d net.Conn) { d.Close() }, "lost", "lost"},
		"it leaves and says why": {func(r *rig, _ *helper, d net.Conn) {
			d.Close()
			time.AfterFunc(100*time.Millisecond, func() { r.stop("ended_person") })
		}, "ended_person", ""},
		"the helper says goodbye": {func(_ *rig, h *helper, _ net.Conn) { h.c.Close(1000, "") }, "ended_helper", "ended_helper"},
		"the helper is cut off":   {func(_ *rig, h *helper, _ net.Conn) { h.c.CloseNow() }, "lost", "lost"},
	} {
		t.Run(name, func(t *testing.T) {
			r := newRig(t, 1, quick)
			h, d := r.open()
			time.Sleep(600 * time.Millisecond) // longer than one yes counts
			if len(r.logged) != 0 {
				t.Fatal("it ended by itself")
			}
			c.do(r, h, d)
			if !strings.HasPrefix(name, "the helper") { // who is still there hears it
				h.want(`{"ended":"` + c.reason + `"}`)
			}
			r.wantEnd(c.reason)
			r.mu.Lock()
			defer r.mu.Unlock()
			if got := strings.Join(r.over, ","); got != c.over {
				t.Fatalf("told the ERP %q, want %q", got, c.over)
			}
		})
	}
	t.Run("the time limit", func(t *testing.T) {
		r := newRig(t, 1, nil)
		r.pass["seconds"] = 1
		h, _ := r.open()
		h.want(`{"ended":"time_limit"}`)
	})
	t.Run("a helper who answers no ping", func(t *testing.T) {
		r := newRig(t, 1, func(w *timing) { w.ping, w.write = 50*time.Millisecond, 200*time.Millisecond })
		r.open() // and reads nothing any more
		r.wantEnd("lost")
	})
	t.Run("the relay is stopped", func(t *testing.T) {
		r := newRig(t, 1, nil)
		h, _ := r.open()
		r.quit()
		h.want(`{"ended":"lost"}`)
		if r.over[0] != "lost" {
			t.Fatal(r.over)
		}
	})
	t.Run("the device is not there", func(t *testing.T) {
		r := newRig(t, 1, nil)
		r.noDial = true
		r.comes(ticketLine).want(`{"ended":"lost"}`)
	})
	t.Run("a device that says nothing", func(t *testing.T) {
		r := newRig(t, 1, func(w *timing) { w.opening = 200 * time.Millisecond })
		r.comes(ticketLine)
		must(t, <-r.device, deviceLine())
		r.wantEnd("lost")
	})
}

func FuzzFromTheDevice(f *testing.F) {
	f.Add([]byte{0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 2, 3, 4})
	f.Add([]byte{3, 0, 0, 0, 0, 0, 0, 1, 'x'})
	f.Fuzz(func(t *testing.T, b []byte) {
		s := &screen{device: bufio.NewReader(bytes.NewReader(b)), toHelp: bufio.NewWriter(io.Discard), w: 100, h: 50, covered: func(string) error { return nil }}
		if s.pictures() == nil {
			t.Fatal("ended without a reason")
		}
	})
}

func FuzzFromTheHelper(f *testing.F) {
	f.Add([]byte{2, 0, 0, 1, 0, 0, 0, 16, 3, 0, 0, 0, 0, 0, 0, 1, 0, 1})
	f.Fuzz(func(t *testing.T, b []byte) {
		var out bytes.Buffer
		s := &screen{helper: bufio.NewReader(bytes.NewReader(b)), toDev: &out}
		if s.wishes() == nil {
			t.Fatal("ended without a reason")
		}
		for n := out.Bytes(); len(n) > 0; { // only the three, whole
			size := map[byte]int{0: 20, 3: 10}[n[0]]
			if n[0] == 2 {
				size = 4 + 4*int(n[3])
			}
			if size == 0 || size > len(n) {
				t.Fatalf("%q", n)
			}
			n = n[size:]
		}
	})
}

// ---- the private network ----

func tagged(name, ip string, tags ...string) *ipnstate.PeerStatus {
	p := &ipnstate.PeerStatus{DNSName: name, HostName: "wc-0123abcd", TailscaleIPs: []netip.Addr{netip.MustParseAddr("fd7a::1"), netip.MustParseAddr(ip)}}
	if len(tags) > 0 {
		v := views.SliceOf(tags)
		p.Tags = &v
	}
	return p
}

func TestOnlyTheRightDeviceAndPort(t *testing.T) {
	const pc, thin, name = "tag:desktopclient", "tag:thinclient", "wc-0123abcd.net.example.com."
	type peers []*ipnstate.PeerStatus
	for what, c := range map[string]struct {
		tag   string
		peers peers
		want  string
	}{
		"found":              {pc, peers{tagged(name, "100.64.0.5", pc), tagged("other.net.example.com.", "100.64.0.6", pc)}, "tcp 100.64.0.5:5900"},
		"another tag":        {pc, peers{tagged(name, "100.64.0.5", thin)}, ""},
		"no tag":             {pc, peers{tagged(name, "100.64.0.5")}, ""},
		"a tag more":         {pc, peers{tagged(name, "100.64.0.5", pc, "tag:admin")}, ""},
		"an admin's":         {"tag:admin", peers{tagged(name, "100.64.0.5", "tag:admin")}, ""},
		"it calls itself so": {pc, peers{tagged("evil.net.example.com.", "100.64.0.5", pc)}, ""},
		"two":                {pc, peers{tagged("wc-0123abcd.a.", "100.64.0.5", pc), tagged("wc-0123abcd.b.", "100.64.0.6", pc)}, ""},
	} {
		st := &ipnstate.Status{Peer: map[key.NodePublic]*ipnstate.PeerStatus{}}
		for _, p := range c.peers {
			st.Peer[key.NewNode().Public()] = p
		}
		got := ""
		_, err := dialer(func(context.Context) (*ipnstate.Status, error) { return st, nil }, func(_ context.Context, network, to string) (net.Conn, error) {
			got = network + " " + to
			return nil, errors.New("x")
		})(t.Context(), "wc-0123abcd", c.tag)
		if got != c.want || err == nil {
			t.Errorf("%s: %q, want %q", what, got, c.want)
		}
	}
}

func TestReady(t *testing.T) {
	own, other := tagged("a.", "100.64.0.1", ownTag), tagged("a.", "100.64.0.1", "tag:admin")
	own.Online, other.Online = true, true
	for want, list := range map[bool][]*ipnstate.Status{true: {{BackendState: "Running", Self: own}}, false: {{BackendState: "Running", Self: other},
		{BackendState: "NeedsLogin", Self: own}, {BackendState: "Running"}, {BackendState: "Running", Self: tagged("a.", "100.64.0.1", ownTag)}}} {
		for i, st := range list {
			if ready(st) != want {
				t.Error(want, i)
			}
		}
	}
}

func TestConfig(t *testing.T) {
	dir := t.TempDir()
	keyFile, short := filepath.Join(dir, "key"), filepath.Join(dir, "short")
	os.WriteFile(keyFile, []byte(testKey+"\n"), 0600)
	os.WriteFile(short, []byte("x"), 0600)
	good := map[string]string{"SITE_URL": "https://desk.example.com", "HEADSCALE_URL": "https://vpn.example.com", "RELAY_KEY_FILE": keyFile}
	try := func(change ...string) (config, error) {
		return readConfig(func(name string) string {
			if name == change[0] {
				return change[1]
			}
			return good[name]
		})
	}
	if in, err := try("", ""); err != nil || in.key != testKey || in.views != 10 || in.state != "/state" {
		t.Fatal(in.views, in.state, err)
	}
	if in, err := try("MAX_VIEWS", "50"); err != nil || in.views != 50 {
		t.Fatal(in.views, err)
	}
	for _, bad := range [][]string{{"SITE_URL", "http://desk.example.com"}, {"SITE_URL", "https://desk.example.com/"}, {"SITE_URL", "https://Desk.example.com"}, {"SITE_URL", ""},
		{"HEADSCALE_URL", ""}, {"HEADSCALE_URL", "https://controlplane.tailscale.com"}, {"RELAY_KEY_FILE", short}, {"RELAY_KEY_FILE", dir + "/none"}, {"RELAY_KEY_FILE", ""},
		{"AUTH_KEY_FILE", dir + "/none"}, {"MAX_VIEWS", "0"}, {"MAX_VIEWS", "51"}, {"MAX_VIEWS", "x"}} {
		if _, err := try(bad...); err == nil {
			t.Error("taken:", bad)
		} else if strings.Contains(err.Error(), testKey) {
			t.Error("the key is in the message")
		}
	}
}

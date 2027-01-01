package main

import (
	"bytes"
	"context"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"slices"
	"strings"
	"sync"
	"testing"
	"testing/synctest"
	"time"

	"example.com/erp/wc-node/nearby"
)

// phoneERP stands in for the business system's module, as the contract has it; phones and times are made up.
// The test holds mu whenever it runs, and gives it away only while it waits.
type phoneERP struct {
	mu      sync.Mutex
	t       *testing.T
	p       *phoneSignin
	key     string
	lines   []phoneLine // what the app was told
	asked   []string    // the calls, in their order, without `state` of a window that waits
	offered string      // its whole answer; "" is none
	codes   map[string]string
	states  map[string]string // by secret: another answer than "waiting"
	ends    map[string]string
	wait    bool
	lost    int // so many answers do not come
	busy    int // so many are "not_available"
	tries   int // how often an end was said
	lit     bool
	user    bool // the node knows that somebody is signed in
	air     func(nearby.Number, int)
	deaf    string // Windows does not listen, and says why
	listens int
	hearing int    // how often it said that it listens
	quiet   []bool // what it said about the quiet time
}

const phoneF, phoneNote = "0123456789abcdef0123456789abcdef", "the.note"

func number(b byte) nearby.Number { return nearby.Number(bytes.Repeat([]byte{b}, 8)) }
func hashOf(b byte) string        { return (&phoneStart{n: number(b)}).hash() }
func secretOf(hash string) string { return hash[32:] + hash[:32] }

func (e *phoneERP) post(url string, body []byte) (int, []byte, error) {
	e.mu.Lock()
	defer e.mu.Unlock()
	call := strings.TrimPrefix(url, testOrigin+phoneMethod)
	var q map[string]string
	if json.Unmarshal(body, &q) != nil {
		e.t.Errorf("%s %s", url, body)
	}
	note := call
	if call == "state" {
		if q["end"] != "" {
			if e.tries++; e.lost == 0 && e.busy == 0 {
				e.ends[q["secret"]] = q["end"]
			}
		}
		if len(q) != 1 && (len(q) != 2 || q["end"] == "") {
			e.t.Errorf("state: %s", body)
		}
	} else {
		lines := []string{"wc-heard-v1", testOrigin, testMachine, hostname(), q["number_hash"], "out"}
		if call == "typed" {
			lines = []string{"wc-typed-v1", testOrigin, testMachine, hostname(), q["secret"], q["characters"], q["browser"]}
			note += " " + q["characters"]
		} else if q["place"] != "out" {
			e.t.Error("place", q["place"])
		}
		if len(q) != len(lines)-1 || q["machine_key"] != testMachine || q["name"] != hostname() || !verified(e.key, strings.Join(lines, "\n"), q["signature"]) {
			e.t.Errorf("%s: signed otherwise, %s", call, body)
		}
	}
	if call != "state" {
		e.asked = append(e.asked, note)
	}
	if e.lost > 0 {
		e.lost--
		return 0, nil, errors.New("no connection to 100.64.0.1")
	}
	say := func(s string, a ...any) (int, []byte, error) {
		return 200, []byte(`{"message":` + fmt.Sprintf(s, a...) + `}`), nil
	}
	if e.busy > 0 {
		e.busy--
		return say(`{"ok":false,"code":%q}`, []string{"not_available", "limited"}[e.busy%2])
	}

	switch call {
	case "heard":
		if _, live := e.codes[q["number_hash"]]; live {
			return say(`{"ok":true,"show":true,"secret":%q,"seconds_left":15}`, secretOf(q["number_hash"]))
		}
		return say(`{"ok":true,"show":false}`)
	case "typed":
		for hash, code := range e.codes {
			if code == q["characters"] && e.wait {
				return say(`{"ok":true,"wait":true,"number_hash":%q}`, hash)
			} else if code == q["characters"] {
				return say(`{"ok":true,"note":%q,"number_hash":%q}`, phoneNote, hash)
			}
		}
		return say(`{"ok":false,"code":"wrong_code"}`)
	case "state":
		if s := e.states[q["secret"]]; s != "" {
			return say("%s", s)
		}
		return say(`{"ok":true,"state":"waiting"}`)
	}
	e.t.Error("asked", url)
	return 404, nil, nil
}

// phoneTest runs a sign-in page in front of somebody, with the way on, in a time of its own.
func phoneTest(t *testing.T, test func(e *phoneERP)) {
	synctest.Test(t, func(t *testing.T) {
		ctx, cancel := context.WithCancel(context.Background())
		defer synctest.Wait()
		defer cancel()
		r := newRenewal(t, t.TempDir(), noChip{})
		r.Now = &signingKey{Seed: bytes.Repeat([]byte{7}, 32)}
		e := &phoneERP{t: t, key: r.Now.public(), lit: true, codes: map[string]string{hashOf(1): "K7", hashOf(2): "4P"}, states: map[string]string{}, ends: map[string]string{},
			offered: `{"message":{"ok":true,"sign_in":true,"unlock":false,"minimum_signal":-70}}`}
		e.p = newPhoneSignin(ctx, viewCalls{r, e.post}, func(url string) (int, []byte, error) {
			if url != testOrigin+phoneMethod+"offered" {
				t.Error(url)
			}
			e.mu.Lock()
			defer e.mu.Unlock()
			e.asked = append(e.asked, "offered")
			if e.offered == "" {
				return 0, nil, errors.New("down")
			}
			return 200, []byte(e.offered), nil
		}, func(m any) {
			e.mu.Lock()
			defer e.mu.Unlock()
			if l := m.(phoneLine); l.T == "phone_hears" {
				e.hearing++
			} else if l.T == "phone_quiet" {
				e.quiet = append(e.quiet, *l.On)
			} else {
				e.lines = append(e.lines, l)
			}
		}, func() bool { e.mu.Lock(); defer e.mu.Unlock(); return e.lit }, func() bool { e.mu.Lock(); defer e.mu.Unlock(); return !e.user })
		e.p.listen = func(ctx context.Context, heard func(nearby.Number, int)) (string, error) {
			e.mu.Lock()
			e.listens++
			deaf := e.deaf
			if deaf == "" {
				e.air = heard
			}
			e.mu.Unlock()
			if deaf != "" {
				return deaf, nil
			}
			<-ctx.Done()
			e.mu.Lock()
			e.air = nil
			e.mu.Unlock()
			return "ended", nil
		}
		go e.p.run()
		e.mu.Lock()
		defer e.mu.Unlock()
		e.say(func() { e.p.where("held") })
		test(e)
	})
}

func (e *phoneERP) say(f func()) { e.p.hand(f); e.passes(0) }

// inside looks at what belongs to the phone's own goroutine.
func (e *phoneERP) inside(f func()) { e.say(f) }

func (e *phoneERP) open() (is bool) { e.inside(func() { is = e.p.window != nil }); return }

// hears: a phone is near for so long.
func (e *phoneERP) hears(b byte, dBm int, for_ time.Duration) {
	for end := time.Now().Add(for_); ; e.passes(200 * time.Millisecond) {
		if e.air != nil {
			e.air(number(b), dBm)
		}
		e.passes(0)
		if !time.Now().Before(end) {
			return
		}
	}
}

func (e *phoneERP) passes(d time.Duration) {
	e.mu.Unlock()
	defer e.mu.Lock()
	time.Sleep(d)
	synctest.Wait()
}

func (e *phoneERP) last() phoneLine {
	if len(e.lines) == 0 {
		return phoneLine{}
	}
	return e.lines[len(e.lines)-1]
}

func (e *phoneERP) count(what string) (n int) {
	for _, a := range e.asked {
		if strings.HasPrefix(a, what) {
			n++
		}
	}
	return n
}

func (e *phoneERP) opens() string {
	e.t.Helper()
	l := e.last()
	if l.T != "phone_window" || l.ID == "" || l.Seconds < 1 || l.Seconds > 15 {
		e.t.Fatalf("no window: %+v, asked %v", e.lines, e.asked)
	}
	return l.ID
}

func TestPhoneSignsIn(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		if l := e.last(); l.T != "phone_way" || !*l.On || !*l.Known {
			t.Fatalf("the way: %+v", l)
		}
		e.hears(1, -60, 2*time.Second)
		id := e.opens()
		if e.count("heard") != 1 {
			t.Error("one number, asked about", e.count("heard"))
		}
		e.say(func() { e.p.typed(id, "k7", phoneF) })
		if l := e.last(); l.T != "phone_note" || l.Note != phoneNote || l.Number != "0101010101010101" || l.ID != id {
			t.Fatalf("no note: %+v", l)
		}
		e.say(func() { e.p.ended(id, "signed_in") })
		if e.ends[secretOf(hashOf(1))] != "signed_in" || e.open() {
			t.Error("the end was not told", e.ends)
		}
	})
}

// Every other way it can go: what the app is told last, and how it ended for the ERP.
func TestPhoneOtherEnds(t *testing.T) {
	s1 := secretOf(hashOf(1))
	for name, c := range map[string]struct {
		do        func(e *phoneERP, id string)
		said, why string
		end       string
	}{
		"wrong characters":             {func(e *phoneERP, id string) { e.say(func() { e.p.typed(id, "99", phoneF) }) }, "phone_refused", "wrong_code", "failed"},
		"a character that no code has": {func(e *phoneERP, id string) { e.say(func() { e.p.typed(id, "O0", phoneF) }) }, "phone_refused", "wrong_code", "failed"},
		"no browser's number":          {func(e *phoneERP, id string) { e.say(func() { e.p.typed(id, "K7", "") }) }, "phone_refused", "failed", "failed"},
		"the time is over":             {func(e *phoneERP, id string) { e.passes(15 * time.Second) }, "phone_closed", "", ""},
		"typed on another PC":          {func(e *phoneERP, id string) { e.states[s1] = `{"ok":true,"state":"typed"}`; e.passes(2 * time.Second) }, "phone_closed", "", ""},
		"stopped on the phone":         {func(e *phoneERP, id string) { e.states[s1] = `{"ok":true,"state":"ended"}`; e.passes(2 * time.Second) }, "phone_closed", "", ""},
		"the person takes the QR":      {func(e *phoneERP, id string) { e.say(func() { e.p.where("page") }) }, "phone_window", "", "other_way"},
		"no answer to the characters": {func(e *phoneERP, id string) {
			e.lost = 1 << 20 // for as long as a sign-in may take: a shorter silence ends none (TestPhoneBusyAfterTheTyping)
			e.say(func() { e.p.typed(id, "K7", phoneF) })
			e.passes(typedFor + time.Second)
			e.lost = 0
			e.passes(4 * time.Second)
		}, "phone_refused", "failed", "failed"},
		"the app never says how it went": {func(e *phoneERP, id string) {
			e.say(func() { e.p.typed(id, "K7", phoneF) })
			e.passes(31 * time.Second)
		}, "phone_refused", "failed", "failed"},
		"the phone says no": {func(e *phoneERP, id string) {
			e.wait = true
			e.say(func() { e.p.typed(id, "K7", phoneF) })
			e.states[s1] = `{"ok":true,"state":"ended"}`
			e.passes(2 * time.Second)
		}, "phone_refused", "failed", "failed"},
		"the phone never answers": {func(e *phoneERP, id string) {
			e.wait = true
			e.say(func() { e.p.typed(id, "K7", phoneF) })
			e.passes(31 * time.Second)
		}, "phone_refused", "failed", "failed"},
	} {
		t.Run(name, func(t *testing.T) {
			phoneTest(t, func(e *phoneERP) {
				e.hears(1, -60, 0)
				id := e.opens()
				c.do(e, id)
				if l := e.last(); l.T != c.said || l.Why != c.why {
					t.Errorf("told %+v", l)
				}
				if e.open() || e.ends[s1] != c.end {
					t.Errorf("a window is open, or the end is %q", e.ends[s1])
				}
				for _, l := range e.lines {
					if l.Note != "" && name != "the app never says how it went" {
						t.Error("a note went out")
					}
				}
				// The same page goes on: another start is heard.
				e.say(func() { e.p.where("held") })
				e.hears(2, -60, time.Second)
				if e.opens() == id {
					t.Error("no new window")
				}
			})
		})
	}
}

// The ERP answers: what cannot be read, or names no number of ours, is never a note.
func TestPhoneStrangeAnswers(t *testing.T) {
	for _, answer := range []string{``, `<html>`, `{}`, `{"message":null}`, `{"message":{"ok":true}}`, `{"message":{"ok":true,"note":"x"}}`, `{"message":{"ok":true,"wait":true}}`,
		`{"message":{"ok":true,"note":"x","number_hash":"` + hashOf(9) + `"}}`, `{"message":{"ok":true,"note":"` + strings.Repeat("x", 1001) + `","number_hash":"` + hashOf(1) + `"}}`,
		`{"message":{"ok":false,"note":"x","number_hash":"` + hashOf(1) + `"}}`, `{"message":{"ok":"yes","note":"x","number_hash":"` + hashOf(1) + `"}}`} {
		phoneTest(t, func(e *phoneERP) {
			e.hears(1, -60, 0)
			id, real := e.opens(), e.p.calls.post
			e.say(func() {
				e.p.calls.post = func(url string, body []byte) (int, []byte, error) {
					if strings.HasSuffix(url, "typed") {
						return 200, []byte(answer), nil
					}
					return real(url, body)
				}
				e.p.typed(id, "K7", phoneF)
			})
			e.passes(typedFor + time.Second)
			if l := e.last(); l.T != "phone_refused" || l.Why != "failed" {
				t.Errorf("%.60s: told %+v", answer, l)
			}
		})
	}
}

func TestPhoneNoteComesLater(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.wait = true
		e.hears(1, -60, 0)
		e.hears(2, -60, 0)
		id := e.opens()
		e.say(func() { e.p.typed(id, "K7", phoneF) }) // the older of the two
		e.passes(3 * time.Second)
		if l := e.last(); l.T != "phone_window" {
			t.Fatalf("told %+v", l)
		}
		e.states[secretOf(hashOf(2))] = `{"ok":true,"state":"typed","note":"another's"}`
		e.states[secretOf(hashOf(1))] = `{"ok":true,"state":"typed","note":"` + phoneNote + `"}`
		e.passes(2 * time.Second)
		if l := e.last(); l.T != "phone_note" || l.Number != "0101010101010101" || l.Note != phoneNote {
			t.Errorf("told %+v", l)
		}
		n := len(e.lines)
		e.passes(3 * time.Second)
		if len(e.lines) != n {
			t.Errorf("the note came twice: %+v", e.lines[n:])
		}
	})
}

func TestPhoneTwoPeople(t *testing.T) {
	for code, want := range map[string]string{"K7": "0101010101010101", "4P": "0202020202020202"} {
		phoneTest(t, func(e *phoneERP) {
			e.hears(1, -60, 0)
			id := e.opens()
			e.hears(2, -60, 0)
			if e.opens() != id {
				t.Error("a second window")
			}
			e.say(func() { e.p.typed(id, code, phoneF) })
			if l := e.last(); l.Number != want {
				t.Errorf("%s: the number of %q", code, l.Number)
			}
			e.say(func() { e.p.ended(id, "signed_in") })
			other := secretOf(hashOf(1))
			if code == "K7" {
				other = secretOf(hashOf(2))
			}
			if len(e.ends) != 1 || e.ends[other] != "" {
				t.Error("the other one's start was ended too", e.ends)
			}
		})
	}
}

func TestPhoneLostAnswerIsAskedAgain(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.lost = 2
		e.hears(1, -60, 3*time.Second)
		id := e.opens()
		e.lost = 1
		e.say(func() { e.p.typed(id, "K7", phoneF) })
		e.passes(2 * time.Second)
		if l := e.last(); l.T != "phone_note" || e.count("heard") != 3 || e.count("typed K7") != 2 {
			t.Errorf("told %+v, asked %v", l, e.asked)
		}
	})
}

// Only a phone near enough, only while the page waits for one, only with the way on.
func TestPhoneNotHeard(t *testing.T) {
	for name, do := range map[string]func(e *phoneERP){
		"too far":           func(e *phoneERP) { e.hears(1, -71, time.Second) },
		"no strength known": func(e *phoneERP) { e.hears(1, 127, time.Second) },
		"another page":      func(e *phoneERP) { e.say(func() { e.p.where("page") }); e.hears(1, -60, time.Second) },
		"signed in":         func(e *phoneERP) { e.say(func() { e.p.where("") }); e.hears(1, -60, time.Second) },
		"not a live start":  func(e *phoneERP) { e.hears(3, -60, time.Second) },
	} {
		phoneTest(t, func(e *phoneERP) {
			do(e)
			if l := e.last(); l.T != "phone_way" || (name != "not a live start" && e.count("heard") != 0) {
				t.Errorf("%s: told %+v, asked %v", name, l, e.asked)
			}
		})
	}
}

func TestPhoneWayOff(t *testing.T) {
	no, off := false, `{"message":{"ok":true,"sign_in":false,"unlock":true,"minimum_signal":-70}}`
	for answer, known := range map[string]bool{off: true, "": no, "<html>": no, `{"message":{"ok":true,"sign_in":true}}`: no, `{"message":{"ok":false,"sign_in":true,"minimum_signal":-70}}`: no,
		`{"message":{"sign_in":true,"minimum_signal":-70}}`: no, `{"message":{"ok":true,"sign_in":"yes","minimum_signal":-70}}`: no, `{"exc_type":"DoesNotExistError"}`: no} {
		synctest.Test(t, func(t *testing.T) {
			ctx, cancel := context.WithCancel(context.Background())
			defer synctest.Wait()
			defer cancel()
			var mu sync.Mutex
			var lines []phoneLine
			p := newPhoneSignin(ctx, viewCalls{r: &renewal{origin: testOrigin}, post: func(string, []byte) (int, []byte, error) { t.Error("the ERP was asked"); return 0, nil, nil }},
				func(string) (int, []byte, error) { return 200, []byte(answer), nil }, func(m any) { mu.Lock(); lines = append(lines, m.(phoneLine)); mu.Unlock() }, func() bool { return true }, func() bool { return true })
			p.listen = func(context.Context, func(nearby.Number, int)) (string, error) { t.Error("it listens"); return "", nil }
			go p.run()
			p.hand(func() { p.where("held") })
			time.Sleep(time.Hour)
			synctest.Wait()
			if len(lines) == 0 {
				t.Fatal("the page waits for an answer")
			}
			for _, l := range lines {
				if l.T != "phone_way" || *l.On || *l.Known != known {
					t.Errorf("%.40s: told %+v", answer, l)
				}
			}
		})
	}
}

// The answer is kept for a quarter of an hour, and asked for every ten minutes while the page stands.
func TestPhoneWayIsKept(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.passes(25 * time.Minute)
		if n := e.count("offered"); n != 3 {
			t.Error("asked", n, "times in 25 minutes")
		}
		e.say(func() { e.p.where("") })
		n := e.count("offered")
		e.passes(2 * time.Hour)
		if e.count("offered") != n {
			t.Error("asked while somebody is signed in")
		}
		e.offered = ""
		e.say(func() { e.p.where("held") })
		if l := e.last(); *l.On || *l.Known {
			t.Errorf("an old answer still counts: %+v", l)
		}
	})
	phoneTest(t, func(e *phoneERP) {
		e.offered = ""
		e.passes(14 * time.Minute)
		if l := e.last(); !*l.On {
			t.Error("one lost answer switched it off")
		}
		e.passes(2 * time.Minute)
		if l := e.last(); *l.On || *l.Known || e.air != nil {
			t.Error("still on after a quarter of an hour without an answer")
		}
	})
}

func TestPhoneDarkScreen(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.lit = false
		e.hears(1, -60, 5*time.Second)
		if e.count("heard") != 0 {
			t.Fatal("a dark PC asked")
		}
		e.lit = true // somebody touches the mouse, the phone is still there
		e.passes(time.Second)
		e.opens()
	})
	phoneTest(t, func(e *phoneERP) {
		e.lit = false
		e.hears(1, -60, time.Second)
		e.passes(4 * time.Second)
		e.lit = true // too late: it was heard four seconds ago
		e.passes(5 * time.Second)
		if e.count("heard") != 0 {
			t.Error("asked about a phone that has gone")
		}
	})
}

func TestPhoneStaysQuiet(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		for b := byte(10); b < 20; b++ {
			e.codes[hashOf(b)] = "K7"
		}
		for b := byte(10); b < 13; b++ {
			e.hears(b, -60, time.Second)
			e.opens()
			e.say(func() { e.p.press() }) // no quiet time yet: it counts on
			e.passes(16 * time.Second)
		}
		e.hears(13, -60, time.Second)
		if n := e.count("heard"); n != 3 {
			t.Fatal("asked", n, "times")
		}
		if !slices.Equal(e.quiet, []bool{true}) {
			t.Error("said about the quiet time:", e.quiet)
		}
		e.say(func() { e.p.press() }) // a press ends it at once, for the phone that is still there
		e.passes(time.Second)
		e.opens()
		e.passes(16 * time.Second)
	})
	phoneTest(t, func(e *phoneERP) { // somebody typed, and the word with the characters came too late: that is no unused one
		for b := byte(10); b < 14; b++ {
			e.codes[hashOf(b)] = "K7"
			e.hears(b, -60, time.Second)
			id := e.opens()
			e.say(func() { e.p.typing(id) })
			e.passes(16 * time.Second)
			e.say(func() { e.p.typed(id, "K7", phoneF) })
			if l := e.last(); l.T != "phone_closed" {
				t.Errorf("told %+v", l)
			}
		}
		if len(e.quiet) != 0 {
			t.Error("quiet though somebody typed each time")
		}
	})
	phoneTest(t, func(e *phoneERP) { // by itself after five minutes
		for b := byte(10); b < 13; b++ {
			e.codes[hashOf(b)] = "K7"
			e.hears(b, -60, time.Second)
			e.passes(16 * time.Second)
		}
		if e.passes(4 * time.Minute); !slices.Equal(e.quiet, []bool{true}) {
			t.Error("said after four minutes:", e.quiet)
		}
		if e.passes(time.Minute); !slices.Equal(e.quiet, []bool{true, false}) {
			t.Error("said after five minutes:", e.quiet)
		}
		e.hears(1, -60, time.Second)
		e.opens()
	})
}

func TestPhoneFloodOfNumbers(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		for b := byte(20); b < 220; b++ {
			e.hears(b, -60, 0)
			e.passes(passEvery / passMost)
		}
		if n := e.count("heard"); n < asksMost || n > asksMost+5 { // ten seconds: three or four more

			t.Error("asked", n, "times")
		}
		e.inside(func() {
			if len(e.p.heard) > numbersMost {
				t.Error("keeps", len(e.p.heard))
			}
		})
	})
}

func TestPhoneNoRadio(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.say(func() { e.p.where("") })
		e.deaf = "no_radio"
		e.say(func() { e.p.where("held") })
		e.passes(25 * time.Second)
		if l := e.last(); l.T != "phone_deaf" || l.Why != "no_radio" || e.listens != 4 {
			t.Errorf("told %+v, listened %d times", l, e.listens)
		}
		if e.hearing != 0 {
			t.Error("it said that it listens")
		}
		e.deaf = "" // switched on
		e.passes(10 * time.Second)
		if e.hearing != 1 {
			t.Error("the radio came back and nobody said so")
		}
		e.hears(1, -60, 0)
		e.opens()
	})
}

// The app says "held", but somebody is signed in by the node's own knowledge: it neither listens nor signs.
func TestPhoneSomebodyIsSignedIn(t *testing.T) {
	signs := func(e *phoneERP) (n int) {
		for _, call := range e.asked {
			if call != "offered" {
				n++
			}
		}
		return
	}
	phoneTest(t, func(e *phoneERP) {
		e.user = true
		e.passes(time.Second)
		if e.air != nil {
			t.Error("it listens")
		}
		e.say(func() { e.p.near(number(1), -50) }) // one that was on its way
		e.passes(time.Minute)
		if signs(e) != 0 || e.open() {
			t.Errorf("asked %v", e.asked)
		}
		e.user = false // signed out
		e.passes(time.Second)
		e.hears(1, -60, 0)
		e.opens()
	})
	phoneTest(t, func(e *phoneERP) { // while the field is there
		e.hears(1, -60, 0)
		id := e.opens()
		before := signs(e)
		e.user = true
		e.say(func() { e.p.typed(id, "K7", phoneF) })
		e.passes(10 * time.Second)
		if l := e.last(); signs(e) != before || l.T != "phone_refused" || l.Why != "failed" || e.open() || e.ends[secretOf(hashOf(1))] != "failed" {
			t.Errorf("asked %v, told %+v, the end %q", e.asked, l, e.ends[secretOf(hashOf(1))])
		}
	})
	phoneTest(t, func(e *phoneERP) { // between two tries of one call
		e.lost = 1
		e.hears(1, -60, 0)
		before := signs(e)
		e.user = true
		e.passes(10 * time.Second)
		if signs(e) != before || e.open() {
			t.Errorf("signed again: %v", e.asked)
		}
	})
}

// The ERP is busy for a moment: that is no answer, and no refusal.
func TestPhoneBusy(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.wait = true
		e.busy = 2
		e.hears(1, -60, 2500*time.Millisecond)
		id := e.opens()
		e.busy = 1
		e.say(func() { e.p.typed(id, "K7", phoneF) })
		e.passes(1500 * time.Millisecond)
		e.busy = 2 // while the phone is asked
		e.passes(3 * time.Second)
		if !e.open() {
			t.Fatalf("it ended: %+v", e.last())
		}
		e.states[secretOf(hashOf(1))] = `{"ok":true,"state":"typed","note":"the.note"}`
		e.passes(2 * time.Second)
		if l := e.last(); l.T != "phone_note" || l.Note != phoneNote {
			t.Errorf("told %+v", l)
		}
	})
}

// One try for each PC: a start that was asked about before the typing, and answered after it, opens no second field.
func TestPhoneOneTry(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.hears(1, -60, 0)
		id := e.opens()
		e.lost = 1 // the word on the second phone comes a second late
		e.hears(2, -60, 0)
		e.passes(100 * time.Millisecond)
		e.say(func() { e.p.typed(id, "99", phoneF) })
		if l := e.last(); l.T != "phone_refused" || l.Why != "wrong_code" {
			t.Fatalf("told %+v", l)
		}
		n := len(e.lines)
		e.say(func() { e.p.typed(id, "K7", phoneF) })
		e.hears(1, -60, 3*time.Second)
		if len(e.lines) != n || e.open() || e.count("typed K7") != 0 || e.ends[secretOf(hashOf(2))] != "other_way" {
			t.Errorf("another try: %+v, asked %v, ends %v", e.lines[n:], e.asked, e.ends)
		}
	})
}

// A thousand made-up numbers, while the ERP does not answer: four questions at once, twenty a minute, and a real phone is heard a minute later.
func TestPhoneThousandNumbers(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.lost = 1 << 20
		for i := range 1000 {
			n := nearby.Number{1, 2, 3, 4, 5, 6, byte(i >> 8), byte(i)}
			e.say(func() { e.p.near(n, -50) })
			if i == 10 { // before any of them is asked a second time
				if got := e.count("heard"); got != atOnce {
					t.Errorf("%d questions at once", got)
				}
			}
			e.passes(20 * time.Millisecond)
		}
		e.inside(func() {
			if len(e.p.heard) > numbersMost || e.p.flying > atOnce {
				t.Error("keeps", len(e.p.heard), e.p.flying)
			}
		})
		e.lost = 0
		e.hears(1, -60, 7*time.Second) // room comes back steadily
		e.opens()
	})
}

// One cap on everything heard: each number once in half a second, ten numbers in all, and weak ones take no place.
func TestPhoneGate(t *testing.T) {
	now, in := time.Now(), 0
	var g gate
	for i := range 1000 { // in one second
		at := now.Add(time.Duration(i) * time.Millisecond)
		if g.passes(nearby.Number{9, byte(i >> 8), byte(i)}, at) {
			in++
		}
		if g.passes(number(1), at) != (i == 0 || i == 500) {
			t.Error("the known one at", i)
		}
	}
	if in != 2*(passMost-1) {
		t.Error(in, "got in")
	}
	phoneTest(t, func(e *phoneERP) {
		for i := range 50 {
			e.air(nearby.Number{8, byte(i)}, -90)
		}
		e.hears(1, -60, 0)
		e.opens()
	})
}

// A number about which the ERP gave no answer is not forgotten for good: the phone that still says it is asked about again.
func TestPhoneBusyAtTheStart(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.busy = 5
		e.hears(1, -60, 8*time.Second)
		e.opens()
		if len(e.quiet) != 0 {
			t.Error("quiet", e.quiet)
		}
	})
}

// A long busy time after the typing: the sign-in goes on as soon as the ERP answers.
func TestPhoneBusyAfterTheTyping(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.hears(1, -60, 0)
		id := e.opens()
		e.busy = 10
		e.say(func() { e.p.typed(id, "K7", phoneF) })
		e.passes(20 * time.Second)
		if l := e.last(); l.T != "phone_note" {
			t.Errorf("told %+v", l)
		}
	})
	phoneTest(t, func(e *phoneERP) { // and not after its time
		e.hears(1, -60, 0)
		id := e.opens()
		e.lost = 1 << 20
		e.say(func() { e.p.typed(id, "K7", phoneF) })
		e.passes(typedFor + time.Second)
		n := e.count("typed K7")
		if l := e.last(); l.T != "phone_refused" || l.Why != "failed" {
			t.Errorf("told %+v", l)
		}
		if e.passes(time.Minute); e.count("typed K7") != n {
			t.Error("asked after its time")
		}
	})
}

// The listener breaks: the app hears that, and it is tried again.
func TestPhoneListenerBreaks(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.say(func() { e.p.where("") })
		good, broken := e.p.listen, true
		e.say(func() {
			e.p.listen = func(ctx context.Context, heard func(nearby.Number, int)) (string, error) {
				if broken {
					broken = false
					panic("broken")
				}
				return good(ctx, heard)
			}
			e.p.where("held")
		})
		if l := e.last(); l.T != "phone_deaf" || l.Why != "other" {
			t.Errorf("told %+v", l)
		}
		e.passes(listenAgain + time.Second)
		e.hears(1, -60, 0)
		e.opens()
	})
}

// How it ended is said again until it is answered, and then no more.
func TestPhoneEndIsSaidUntilAnswered(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.hears(1, -60, 0)
		id := e.opens()
		e.say(func() { e.p.typed(id, "K7", phoneF) })
		e.lost, e.busy = 6, 4
		e.say(func() { e.p.ended(id, "signed_in"); e.p.where("") })
		e.passes(5 * time.Second)
		if len(e.ends) != 0 {
			t.Error("answered too early", e.ends)
		}
		e.passes(8 * time.Second)
		if e.ends[secretOf(hashOf(1))] != "signed_in" || e.tries != 11 {
			t.Errorf("the end %q, said %d times", e.ends[secretOf(hashOf(1))], e.tries)
		}
		e.passes(time.Minute)
		if e.tries != 11 {
			t.Error("said again after the answer", e.tries)
		}
	})
}

// Nothing secret in what is not meant to hold it: the lines to the app hold the number once, beside the note.
func TestPhoneSecretsStayOut(t *testing.T) {
	phoneTest(t, func(e *phoneERP) {
		e.hears(1, -60, 0)
		id := e.opens()
		e.say(func() { e.p.typed(id, "99", phoneF) })
		e.hears(2, -60, time.Second)
		id = e.opens()
		e.say(func() { e.p.typed(id, "4P", phoneF) })
		e.say(func() { e.p.ended(id, "signed_in") })
		for _, l := range e.lines {
			said, _ := json.Marshal(l)
			for what, secret := range map[string]string{"a secret": secretOf(hashOf(1)), "the other secret": secretOf(hashOf(2)), "the characters": `"4P"`, "a hash": hashOf(1),
				"the number": hex.EncodeToString(bytes.Repeat([]byte{1}, 8))} {
				if strings.Contains(string(said), secret) {
					t.Errorf("%s in %s", what, l.T)
				}
			}
			if (l.Number != "" || l.Note != "") != (l.T == "phone_note") {
				t.Errorf("%s holds the number or the note", l.T)
			}
		}
		said := ""
		e.inside(func() { said = fmt.Sprintf("%v %+v %x", e.p.heard, e.p.heard, number(1)) })
		if strings.Contains(said, "0101010101") || strings.Contains(said, "[1 1 1") {
			t.Error("printed, the number can be read")
		}
	})
}

func TestScreenLit(t *testing.T) { t.Log("the screen is on:", screenLit()()) }

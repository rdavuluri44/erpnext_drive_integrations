package main

// From the security review of 25 December 2026: another Windows user on the PC, who knows no secret, holds connections to
// the doors on 127.0.0.1 so that the person's own programs find no place.

import (
	"bufio"
	"encoding/base64"
	"io"
	"net"
	"net/http"
	"os"
	"runtime"
	"strings"
	"testing"
	"time"
)

// holdPlaces opens n connections that say nothing, each opened again as soon as it is closed, until the test ends.
func holdPlaces(t *testing.T, at string, n int) {
	stop := make(chan struct{})
	t.Cleanup(func() { close(stop) })
	for range n {
		go func() {
			for {
				select {
				case <-stop:
					return
				default:
				}
				c, err := net.Dial("tcp", at)
				if err != nil {
					time.Sleep(10 * time.Millisecond)
					continue
				}
				c.(*net.TCPConn).SetLinger(0)
				c.SetReadDeadline(time.Now().Add(15 * time.Second))
				c.Read(make([]byte, 1))
				c.Close()
			}
		}()
	}
	time.Sleep(time.Second)
}

// knock connects as other programs do. To an address of the PC itself Go gives up at once when Windows' queue is full,
// others try again for about two seconds: Windows does that for them.
func knock(at string) (c net.Conn, err error) {
	for range 4 {
		if c, err = net.Dial("tcp", at); err == nil {
			return c, nil
		}
		time.Sleep(500 * time.Millisecond)
	}
	return nil, err
}

// ofSix asks six times, each on a connection of its own, and counts the failures.
func ofSix(ask func() bool) (failed int) {
	for range 6 {
		if !ask() {
			failed++
		}
		time.Sleep(200 * time.Millisecond)
	}
	return failed
}

// tried is one of the doors, with a connection under way.
type tried struct {
	at     string
	door   *door
	fresh  func() bool // the person's program comes with a new connection
	going  func() bool // what was under way still goes; asked once
	unsent string      // the most a stranger can make the door keep for one connection
}

func triedRelay(t *testing.T) tried {
	x := startCalls(t, callDefaults)
	running, _, err := callAs(t, x.at, callUser, testCallPassword)
	if err != nil {
		t.Fatal(err)
	}
	return tried{x.at, x.relay.Listener.(*door), func() bool {
		pc, conn, err := callAs(t, x.at, callUser, testCallPassword)
		if err != nil {
			t.Log(err)
			return false
		}
		defer conn.Close()
		return answers(pc, x.to)
	}, func() bool { return answers(running, x.to) },
		"\x00\x03\xff\xfc\x21\x12\xa4\x42" + strings.Repeat("a", earlyMax-8)}
}

func triedHelper(t *testing.T) tried {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	at := ln.Addr().String()
	h := &helper{host: at, origin: "https://erp.example.test", token: testToken}
	srv, d := quietServer(h), helperDoor(ln)
	go srv.Serve(d)
	t.Cleanup(func() { srv.Close() })
	ping := func(c net.Conn) bool {
		c.SetDeadline(time.Now().Add(20 * time.Second))
		io.WriteString(c, "GET /ping HTTP/1.1\r\nHost: "+at+"\r\nOrigin: "+h.origin+"\r\n"+helperToken+": "+testToken+"\r\n\r\n")
		resp, err := http.ReadResponse(bufio.NewReader(c), nil)
		if err != nil {
			t.Log(err)
			return false
		}
		b, _ := io.ReadAll(resp.Body)
		return resp.StatusCode == 200 && strings.Contains(string(b), "true")
	}
	open, err := net.Dial("tcp", at)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { open.Close() })
	if !ping(open) {
		t.Fatal("no answer")
	}
	return tried{at, d.(*door), func() bool {
		c, err := knock(at)
		if err != nil {
			t.Log(err)
			return false
		}
		defer c.Close()
		return ping(c)
	}, func() bool { return ping(open) }, longHead}
}

const longHead = "GET / HTTP/1.1\r\nHost: "

func triedProxy(t *testing.T) tried {
	p := newPretend(t, nil)
	fetch := func(c net.Conn, r *bufio.Reader) bool {
		c.SetDeadline(time.Now().Add(20 * time.Second))
		io.WriteString(c, "GET / HTTP/1.1\r\nHost: erp.example.test\r\n\r\n")
		body, _ := io.ReadAll(r)
		return strings.HasSuffix(string(body), "wc-ok")
	}
	connect := func(c net.Conn) (*bufio.Reader, bool) {
		c.SetDeadline(time.Now().Add(20 * time.Second))
		io.WriteString(c, "CONNECT erp.example.test:443 HTTP/1.1\r\nHost: erp.example.test:443\r\nProxy-Authorization: Basic "+
			base64.StdEncoding.EncodeToString([]byte(proxyUser+":"+testPassword))+"\r\n\r\n")
		r := bufio.NewReader(c)
		resp, err := http.ReadResponse(r, &http.Request{Method: http.MethodConnect})
		if err != nil {
			t.Log(err)
		}
		return r, err == nil && resp.StatusCode == 200
	}
	open, err := net.Dial("tcp", p.addr)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { open.Close() })
	tunnel, ok := connect(open) // quiet for now
	if !ok {
		t.Fatal("no tunnel")
	}
	return tried{p.addr, p.door, func() bool {
		c, err := knock(p.addr)
		if err != nil {
			t.Log(err)
			return false
		}
		defer c.Close()
		r, ok := connect(c)
		return ok && fetch(c, r)
	}, func() bool { return fetch(open, tunnel) }, longHead}
}

var doors = []struct {
	name string
	try  func(*testing.T) tried
}{{"relay", triedRelay}, {"helper", triedHelper}, {"proxy", triedProxy}}

func TestHeldPlacesShutNobodyOut(t *testing.T) {
	for _, d := range doors {
		for _, c := range []struct {
			name            string
			places, holders int
		}{{"every place held", 32, 72}, {"as many as the review tried", doorPlaces, 300}} {
			t.Run(d.name+", "+c.name, func(t *testing.T) {
				x := d.try(t)
				x.door.mu.Lock()
				x.door.places = c.places
				x.door.mu.Unlock()
				holdPlaces(t, x.at, c.holders)
				if n := ofSix(x.fresh); n != 0 {
					t.Errorf("%d of 6 refused", n)
				}
				x.door.mu.Lock()
				waiting := x.door.waiting.Len()
				x.door.mu.Unlock()
				if waiting < min(c.places, c.holders)-10 || waiting > c.places {
					t.Error("connections that wait:", waiting)
				}
				if !x.going() {
					t.Error("what was under way was closed")
				}
			})
		}
	}
}

// TestFloods measures where a flood begins to keep the person's programs out, and the memory it costs. Numbers, no
// promise; not on a computer in use: `WC_FLOODS=1 go test -run Floods -v`.
func TestFloods(t *testing.T) {
	if os.Getenv("WC_FLOODS") == "" {
		t.Skip("only when asked")
	}
	for _, d := range doors {
		for _, n := range []int{600, 1000, 1100, 1200, 1300, 1500, 2000} {
			var failed int
			t.Run(d.name, func(t *testing.T) {
				x := d.try(t)
				holdPlaces(t, x.at, n)
				failed = ofSix(x.fresh)
				t.Logf("%s, %d connections: %d of 6 refused, what was under way goes on: %v", d.name, n, failed, x.going())
			})
			if failed == 6 {
				break
			}
		}
		t.Run(d.name+", memory", func(t *testing.T) {
			x := d.try(t)
			used := func() float64 {
				var m runtime.MemStats
				runtime.ReadMemStats(&m)
				return float64(m.HeapInuse+m.StackInuse) / (1 << 20)
			}
			for _, say := range []string{"", x.unsent} {
				if say == longHead {
					say += strings.Repeat("a", headMax)
				}
				runtime.GC()
				before, most := used(), 0.0
				var held []net.Conn
				for range doorPlaces {
					c, err := knock(x.at)
					if err != nil {
						t.Fatal(err)
					}
					held = append(held, c)
					io.WriteString(c, say)
					if len(held)%64 == 0 {
						most = max(most, used())
					}
				}
				time.Sleep(time.Second)
				most = max(most, used())
				x.door.mu.Lock()
				waiting := x.door.waiting.Len()
				x.door.mu.Unlock()
				t.Logf("%s, %d waiting after %d bytes each: at most %.0f MB more", d.name, waiting, len(say), most-before)
				for _, c := range held {
					c.Close()
				}
				time.Sleep(time.Second)
			}
		})
	}
}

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

func onGitHub() bool { return os.Getenv("GITHUB_ACTIONS") != "" }

func TestHeldPlacesDoNotStopTheHelper(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	at := ln.Addr().String()
	h := &helper{host: at, origin: "https://erp.example.test", token: testToken}
	srv := quietServer(h)
	go srv.Serve(helperDoor(ln))
	defer srv.Close()
	// ping asks on c, and says whether the answer came.
	ping := func(c net.Conn, r *bufio.Reader) bool {
		c.SetDeadline(time.Now().Add(20 * time.Second))
		io.WriteString(c, "GET /ping HTTP/1.1\r\nHost: "+at+"\r\nOrigin: "+h.origin+"\r\n"+helperToken+": "+testToken+"\r\n\r\n")
		resp, err := http.ReadResponse(r, nil)
		if err != nil {
			return false
		}
		b, _ := io.ReadAll(resp.Body)
		return resp.StatusCode == 200 && strings.Contains(string(b), "true")
	}
	fresh := func() bool {
		c, err := knock(at)
		if err != nil {
			t.Log(err)
			return false
		}
		defer c.Close()
		return ping(c, bufio.NewReader(c))
	}
	open, err := net.Dial("tcp", at)
	if err != nil {
		t.Fatal(err)
	}
	defer open.Close()
	answers := bufio.NewReader(open)
	if !ping(open, answers) {
		t.Fatal("no answer")
	}
	holdPlaces(t, at, doorPlaces+40)
	if n := ofSix(fresh); n != 0 {
		t.Errorf("%d of 6 requests without an answer while every place is held", n)
	}
	if !ping(open, answers) {
		t.Error("a connection that had shown the token was closed")
	}
	if onGitHub() {
		holdPlaces(t, at, 1000)
		t.Log("the helper: without an answer while 1104 connections come back at once:", ofSix(fresh), "of 6")
	}
}

func TestHeldPlacesDoNotStopTheProxy(t *testing.T) {
	const good = proxyUser + ":" + testPassword
	fetch := func(c net.Conn, r *bufio.Reader) bool {
		c.SetDeadline(time.Now().Add(20 * time.Second))
		io.WriteString(c, "GET / HTTP/1.1\r\nHost: erp.example.test\r\n\r\n")
		body, _ := io.ReadAll(r)
		return strings.HasSuffix(string(body), "wc-ok")
	}
	try := func(t *testing.T, places, n int) (failed int, slowest time.Duration) {
		p := newPretendWith(t, nil, places)
		code, open, conn := ask(t, p.addr, "CONNECT", "erp.example.test:443", good, "") // a tunnel, quiet for now
		if code != 200 {
			t.Fatal(code)
		}
		holdPlaces(t, p.addr, n)
		failed = ofSix(func() bool {
			began := time.Now()
			defer func() { slowest = max(slowest, time.Since(began)) }()
			c, err := knock(p.addr)
			if err != nil {
				t.Log(err)
				return false
			}
			defer c.Close()
			c.SetDeadline(time.Now().Add(20 * time.Second))
			io.WriteString(c, "CONNECT erp.example.test:443 HTTP/1.1\r\nHost: erp.example.test:443\r\nProxy-Authorization: Basic "+
				base64.StdEncoding.EncodeToString([]byte(good))+"\r\n\r\n")
			r := bufio.NewReader(c)
			resp, err := http.ReadResponse(r, &http.Request{Method: http.MethodConnect})
			if err != nil {
				t.Log(err)
			}
			return err == nil && resp.StatusCode == 200 && fetch(c, r)
		})
		if !fetch(conn, open) {
			t.Error("a tunnel under way was closed")
		}
		p.door.mu.Lock()
		defer p.door.mu.Unlock()
		t.Log("waiting:", p.door.waiting.Len(), "let in:", p.door.in)
		if p.door.waiting.Len() > places || p.door.in > 7 {
			t.Error("more connections than places:", p.door.waiting.Len(), p.door.in)
		}
		return failed, slowest
	}
	t.Run("held", func(t *testing.T) {
		if failed, _ := try(t, 32, 72); failed != 0 {
			t.Errorf("%d of 6 connections to the ERP failed while every place is held", failed)
		}
	})
	if onGitHub() { // many connections, not on a computer in use. No promise, numbers.
		for _, places := range []int{proxyPlaces, 1 << 30} {
			for _, n := range []int{1200, 4000} {
				t.Run("many", func(t *testing.T) {
					failed, slowest := try(t, places, n)
					t.Logf("the proxy, %d places, %d connections coming back at once: %d of 6 failed, the slowest took %v", places, n, failed, slowest)
				})
			}
		}
	}
}

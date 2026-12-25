package main

// The node's three doors on 127.0.0.1 (the proxy, the helper, the call relay) are open to any program on the PC, also
// another Windows user's. A secret keeps strangers out; this keeps them from standing in the way.

import (
	"container/list"
	"context"
	"net"
	"net/http"
	"sync"
	"time"
)

// doorGrace: what a connection has at least to show the secret, however many come after it. The browser needs a few
// milliseconds. Without it, programs that come back at once would push the browser out.
const doorGrace = 500 * time.Millisecond

// doorPlaces: connections at once, for each door, that have not shown the secret yet. Many, because the browser opens
// connections ahead and because Windows refuses new ones once its own queue is full too. doorKnown: at the helper and the
// call relay, those that have shown it (at the relay beside its calls); the proxy has no limit for them, the whole Desk
// comes through it. headMax: what one connection can make the proxy or the helper keep before the secret is looked at.
const doorPlaces, doorKnown, headMax = 1024, 64, 32 << 10

// door limits the connections that have not shown the secret. When all places are held, a new one takes the place of
// the oldest, once that has had doorGrace; meanwhile the next ones wait in Windows' own queue. A connection that has shown
// the secret (letIn) is never closed for another's sake; at most `most` of them are open, 0 for any number.
type door struct {
	net.Listener
	places, most int

	mu      sync.Mutex
	waiting *list.List // of *visitor, the oldest first
	in      int        // how many have shown the secret
}

type visitor struct {
	net.Conn
	d     *door
	began time.Time
	wait  *list.Element // nil: no longer among the waiting
	in    bool          // it has shown the secret
}

func newDoor(ln net.Listener, places, most int) *door {
	return &door{Listener: ln, places: places, most: most, waiting: list.New()}
}

func (d *door) Accept() (net.Conn, error) {
	for {
		c, err := d.Listener.Accept()
		if err != nil {
			return nil, err
		}
		if v := d.place(c); v != nil {
			return v, nil
		}
		c.Close()
	}
}

func (d *door) place(c net.Conn) *visitor {
	d.mu.Lock()
	defer d.mu.Unlock()
	for d.waiting.Len() >= d.places {
		oldest := d.waiting.Front().Value.(*visitor)
		if left := doorGrace - time.Since(oldest.began); left > 0 {
			d.mu.Unlock()
			time.Sleep(left)
			d.mu.Lock()
			continue // it may have shown the secret, or be gone
		}
		d.stopWaiting(oldest)
		oldest.Conn.Close()
	}
	if d.most > 0 && d.in >= d.most {
		return nil // only those with the secret can reach this
	}
	v := &visitor{Conn: c, d: d, began: time.Now()}
	v.wait = d.waiting.PushBack(v)
	return v
}

func (d *door) stopWaiting(v *visitor) bool {
	if v.wait == nil {
		return false
	}
	d.waiting.Remove(v.wait)
	v.wait = nil
	return true
}

func (v *visitor) letIn() {
	v.d.mu.Lock()
	defer v.d.mu.Unlock()
	if v.d.stopWaiting(v) { // else it was let in before, or is closed
		v.in = true
		v.d.in++
	}
}

func (v *visitor) isIn() bool { v.d.mu.Lock(); defer v.d.mu.Unlock(); return v.in }

func (v *visitor) Close() error {
	v.d.mu.Lock()
	if !v.d.stopWaiting(v) && v.in {
		v.in = false
		v.d.in--
	}
	v.d.mu.Unlock()
	return v.Conn.Close()
}

// For the doors that speak HTTP: the server keeps the connection with each request, and a request with the secret lets
// its connection in.
type visitorKey struct{}

func withVisitor(ctx context.Context, c net.Conn) context.Context {
	return context.WithValue(ctx, visitorKey{}, c)
}

func letIn(r *http.Request) {
	if v, ok := r.Context().Value(visitorKey{}).(*visitor); ok {
		v.letIn()
	}
}

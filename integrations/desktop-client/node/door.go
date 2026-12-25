package main

// The node's three doors on 127.0.0.1 (the proxy, the helper, the call relay) are open to any program on the PC, also
// another Windows user's. A secret keeps strangers out; this keeps them from standing in the way.

import (
	"context"
	"net"
	"net/http"
	"sync"
	"time"
)

// doorGrace: what a connection has at least to show the secret, however many come after it. The browser needs a few
// milliseconds. Without it, programs that come back at once would push the browser out.
const doorGrace = 500 * time.Millisecond

// door limits the connections that have not shown the secret. When all places are held, a new one takes the place of
// the oldest, once that has had doorGrace; meanwhile the next ones wait in Windows' own queue. A connection that has shown
// the secret (letIn) is never closed for another's sake; at most `most` of them are open, 0 for any number.
type door struct {
	net.Listener
	places, most int

	mu    sync.Mutex
	conns map[*visitor]struct{}
}

type visitor struct {
	net.Conn
	d     *door
	began time.Time
	in    bool // it has shown the secret
}

func newDoor(ln net.Listener, places, most int) *door {
	return &door{Listener: ln, places: places, most: most, conns: map[*visitor]struct{}{}}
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
	for {
		waiting := 0
		var oldest *visitor
		for v := range d.conns {
			if !v.in {
				waiting++
				if oldest == nil || v.began.Before(oldest.began) {
					oldest = v
				}
			}
		}
		if d.most > 0 && len(d.conns)-waiting >= d.most {
			return nil // only those with the secret can reach this
		}
		if waiting >= d.places {
			if left := doorGrace - time.Since(oldest.began); left > 0 {
				d.mu.Unlock()
				time.Sleep(left)
				d.mu.Lock()
				continue // it may have shown the secret, or be gone
			}
			delete(d.conns, oldest) // now, so its place is free
			oldest.Conn.Close()
		}
		v := &visitor{Conn: c, d: d, began: time.Now()}
		d.conns[v] = struct{}{}
		return v
	}
}

func (v *visitor) letIn()     { v.d.mu.Lock(); v.in = true; v.d.mu.Unlock() }
func (v *visitor) isIn() bool { v.d.mu.Lock(); defer v.d.mu.Unlock(); return v.in }
func (v *visitor) Close() error {
	v.d.mu.Lock()
	delete(v.d.conns, v)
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

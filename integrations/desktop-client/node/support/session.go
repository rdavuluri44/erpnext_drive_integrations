package support

import (
	"bufio"
	"context"
	"encoding/binary"
	"errors"
	"io"
	"net"
	"sync"
	"time"
)

// The view-only server side of RFB 3.8 (RFC 6143): security type None, as on the thin client (the person is the lock),
// raw and ZRLE pictures, the DesktopSize change. Nothing else is offered, so a viewer has no reason to send more.

const (
	msgSetPixelFormat, msgSetEncodings, msgUpdateRequest, msgKey, msgPointer, msgCutText = 0, 2, 3, 4, 5, 6

	encRaw, encZRLE, encDesktopSize = 0, 16, -223

	maxEncodings = 512      // in one message; UltraVNC sends about 40
	maxText      = 16 << 20 // clipboard, chat or file bytes in one message: thrown away as they come, never kept
	writePiece   = 32 << 10
)

// ultraMessages are messages UltraVNC's viewer may send although nothing here offers them: type and length after the
// type byte (rfb/rfbproto.h, 1.8.3.2). They are thrown away.
var ultraMessages = map[byte]int{
	8:   3, // SetScale
	9:   3, // SetServerInput
	10:  5, // SetSW
	13:  0, // KeepAlive
	15:  3, // PalmVNC SetScaleFactor
	20:  0, // RequestSession
	21:  1, // SetSession
	100: 7, // HighResolutionWheel
}

// timing is a value of each Support, so the tests can shorten it.
type timing struct {
	handshakeWait, messageWait, writeWait, grabWait, fastest, slowest, refresh, idleWait, listEvery, listAge, barWait time.Duration
}

var usual = timing{
	handshakeWait: 60 * time.Second, // the viewer asks the administrator whether to trust a server without a password
	messageWait:   10 * time.Second, // from a message's first byte to its last
	writeWait:     20 * time.Second, // for one piece of a picture
	grabWait:      2 * time.Second,  // a window that takes longer is shown as blank
	fastest:       200 * time.Millisecond,
	slowest:       500 * time.Millisecond, // while nothing changes
	refresh:       15 * time.Second,       // one tile is sent again, so a viewer that is gone is noticed
	idleWait:      5 * time.Minute,        // a viewer that asks for no picture (minimised, or gone) this long is ended
	listEvery:     20 * time.Second,       // the list is asked again this often while somebody looks
	listAge:       50 * time.Second,       // and a yes counts this long: without a new one the view ends
	barWait:       5 * time.Second,        // for the app's word that the bar is on the screen
}

const defaultW, defaultH = 1280, 720 // until the window has been seen once

type session struct {
	s   *Support
	ctx context.Context
	end context.CancelCauseFunc
	c   net.Conn
	enc encoder

	wake chan struct{} // the viewer sent something that matters to the sender

	mu     sync.Mutex
	pf     pixelFormat
	zrle   bool
	resize bool
	want   rect // the area asked for since the sender last looked; empty: nothing
	full   rect // the part of it to send even if it did not change
	asked  time.Time
}

// session shows the window to the viewer until something ends it, and says what.
func (s *Support) session(parent context.Context, c net.Conn) error {
	ctx, end := context.WithCancelCause(parent)
	defer end(nil)
	limit := time.AfterFunc(s.o.SessionLimit, func() { end(errLimit) })
	defer limit.Stop()
	defer context.AfterFunc(ctx, func() { c.Close() })() // whatever the reader and the sender are waiting for
	v := &session{s: s, ctx: ctx, end: end, c: c, wake: make(chan struct{}, 1), pf: ownFormat, asked: time.Now()}

	g := &grabber{open: s.newSource, ask: make(chan uintptr), got: make(chan grabbed, 1)}
	go g.run()
	defer close(g.ask)

	w, h := defaultW, defaultH
	first := v.picture(g, w, h)
	w, h = first.w, first.h

	c.SetDeadline(time.Now().Add(v.s.time.handshakeWait))
	r := bufio.NewReaderSize(c, 4096)
	if err := v.handshake(r, w, h); err != nil {
		return v.why(err)
	}
	c.SetDeadline(time.Time{})

	go func() { end(v.why(v.read(r))) }()
	end(v.why(v.send(g, w, h)))
	return context.Cause(ctx)
}

// why turns an error into one of the fixed words: the libraries' own texts may hold addresses.
func (v *session) why(err error) error {
	if v.ctx.Err() != nil {
		return context.Cause(v.ctx)
	}
	if errors.Is(err, errProtocol) || errors.Is(err, errIdle) {
		return err
	}
	return errLeft
}

func (v *session) handshake(r *bufio.Reader, w, h int) error {
	if _, err := io.WriteString(v.c, "RFB 003.008\n"); err != nil {
		return err
	}
	var b [12]byte
	if _, err := io.ReadFull(r, b[:]); err != nil {
		return err
	}
	if string(b[:]) != "RFB 003.008\n" {
		return errProtocol
	}
	if _, err := v.c.Write([]byte{1, 1}); err != nil { // one security type: None
		return err
	}
	if t, err := r.ReadByte(); err != nil {
		return err
	} else if t != 1 {
		return errProtocol
	}
	if _, err := v.c.Write(make([]byte, 4)); err != nil { // SecurityResult: OK
		return err
	}
	if _, err := r.ReadByte(); err != nil { // ClientInit: shared or not makes no difference, there is one viewer
		return err
	}
	title := v.s.o.Title
	msg := binary.BigEndian.AppendUint16(nil, uint16(w))
	msg = binary.BigEndian.AppendUint16(msg, uint16(h))
	msg = append(msg, ownFormat.bytes()...)
	msg = binary.BigEndian.AppendUint32(msg, uint32(len(title)))
	_, err := v.c.Write(append(msg, title...))
	return err
}

// read takes the viewer's messages. Everything that would act on the PC is thrown away here, unread.
func (v *session) read(r *bufio.Reader) error {
	for {
		v.c.SetReadDeadline(time.Time{}) // between messages a viewer may be quiet
		t, err := r.ReadByte()
		if err != nil {
			return err
		}
		v.c.SetReadDeadline(time.Now().Add(v.s.time.messageWait))
		if err := v.message(t, r); err != nil {
			return err
		}
	}
}

func (v *session) message(t byte, r *bufio.Reader) error {
	var b [19]byte
	take := func(n int) error { _, err := io.ReadFull(r, b[:n]); return err }
	switch t {
	case msgSetPixelFormat:
		if err := take(19); err != nil {
			return err
		}
		pf, ok := parseFormat(b[3:])
		if !ok {
			return errProtocol
		}
		v.mu.Lock()
		v.pf = pf
		v.mu.Unlock()
	case msgSetEncodings:
		if err := take(3); err != nil {
			return err
		}
		n := int(binary.BigEndian.Uint16(b[1:]))
		if n > maxEncodings {
			return errProtocol
		}
		zrle, resize := false, false
		for range n {
			if err := take(4); err != nil {
				return err
			}
			switch int32(binary.BigEndian.Uint32(b[:])) {
			case encZRLE:
				zrle = true
			case encDesktopSize:
				resize = true
			}
		}
		v.mu.Lock()
		v.zrle, v.resize = zrle, resize
		v.mu.Unlock()
	case msgUpdateRequest:
		if err := take(9); err != nil {
			return err
		}
		x, y := int(binary.BigEndian.Uint16(b[1:])), int(binary.BigEndian.Uint16(b[3:]))
		a := rect{x, y, x + int(binary.BigEndian.Uint16(b[5:])), y + int(binary.BigEndian.Uint16(b[7:]))}
		v.mu.Lock()
		v.want = v.want.union(a)
		if b[0] == 0 {
			v.full = v.full.union(a)
		}
		v.asked = time.Now()
		v.mu.Unlock()
		select {
		case v.wake <- struct{}{}:
		default:
		}
	case msgKey:
		return take(7)
	case msgPointer:
		return take(5)
	case msgCutText:
		if err := take(7); err != nil {
			return err
		}
		n := int64(int32(binary.BigEndian.Uint32(b[3:])))
		if n < 0 { // the extended clipboard's way to write a length
			n = -n
		}
		return discard(r, n)
	case 7, 11: // UltraVNC's file transfer and chat: refused by silence
		head := 7
		if t == 7 {
			head = 11
		}
		if err := take(head); err != nil {
			return err
		}
		n := binary.BigEndian.Uint32(b[head-4:])
		if t == 11 && n >= 0xFFFFFFFD { // open, close, finished: no text follows
			return nil
		}
		return discard(r, int64(n))
	default:
		n, known := ultraMessages[t]
		if !known {
			return errProtocol
		}
		return take(n)
	}
	return nil
}

func discard(r io.Reader, n int64) error {
	if n > maxText {
		return errProtocol
	}
	_, err := io.CopyN(io.Discard, r, n)
	return err
}

// send answers the viewer's requests with the parts of the picture that changed.
func (v *session) send(g *grabber, w, h int) error {
	defer v.enc.close()
	shown := make([]byte, w*h*4) // what the viewer has: at first nothing, which is black
	lastSent := time.Now()
	idle := v.s.time.fastest
	var want, full rect // asked for and not yet answered
	for {
		// Wait for a request; the viewer that sends none for long is gone or not looking.
		v.mu.Lock()
		want, full, v.want, v.full = want.union(v.want), full.union(v.full), rect{}, rect{}
		pf, zrle, resize, asked := v.pf, v.zrle, v.resize, v.asked
		v.mu.Unlock()
		if want.empty() {
			left := v.s.time.idleWait - time.Since(asked)
			if left <= 0 {
				return errIdle
			}
			if err := v.wait(v.wake, left); err != nil {
				return err
			}
			continue
		}

		start := time.Now()
		_, visible, changed := v.s.view()
		f := v.picture(g, w, h)
		if (f.w != w || f.h != h) && resize {
			// The new size alone; the viewer then asks again, and gets everything.
			w, h = f.w, f.h
			shown = make([]byte, w*h*4)
			want, full = rect{}, rect{0, 0, w, h}
			if err := v.write(rectHeader(updateHeader(1), rect{0, 0, w, h}, encDesktopSize)); err != nil {
				return err
			}
			lastSent = time.Now()
			continue
		}

		rects := changedRects(f, shown, w, h, want, full)
		if len(rects) == 0 && time.Since(lastSent) >= v.s.time.refresh {
			rects = changedRects(f, shown, w, h, want, rect{want.x0, want.y0, want.x0 + 1, want.y0 + 1})
		}
		if len(rects) == 0 {
			if visible {
				idle = min(idle*5/4, v.s.time.slowest)
			} else {
				idle = v.s.time.refresh // blank stays blank: nothing to look at until the window is back
			}
			if err := v.wait(changed, max(idle, 4*time.Since(start))); err != nil {
				return err
			}
			if !visible {
				idle = v.s.time.fastest
			}
			continue
		}
		want, full = rect{}, rect{}
		if err := v.write(updateHeader(len(rects))); err != nil {
			return err
		}
		for _, a := range rects {
			// Put away in the middle of a picture: the rest of it is blank already.
			select {
			case <-changed:
				f = frame{w: w, h: h}
			default:
			}
			copyRect(shown, w, f, a)
			if err := v.write(v.enc.rect(shown, w, a, pf, zrle)); err != nil {
				return err
			}
		}
		lastSent, idle = time.Now(), v.s.time.fastest
		// At most five pictures a second, and at most a fifth of one processor core.
		if err := v.wait(changed, max(v.s.time.fastest, 4*time.Since(start))-time.Since(start)); err != nil {
			return err
		}
	}
}

// wait sleeps for d, or until sooner says so, or until the session ends.
func (v *session) wait(sooner <-chan struct{}, d time.Duration) error {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-v.ctx.Done():
		return context.Cause(v.ctx)
	case <-sooner:
	case <-t.C:
	}
	return nil
}

func (v *session) write(b []byte) error {
	for len(b) > 0 {
		n := min(len(b), writePiece)
		v.c.SetWriteDeadline(time.Now().Add(v.s.time.writeWait))
		if _, err := v.c.Write(b[:n]); err != nil {
			return err
		}
		b = b[n:]
	}
	return nil
}

// picture is the window as it is now, or a blank one (of the size w, h) when it is put away, cannot be read, takes too
// long, or was put away while it was being read.
func (v *session) picture(g *grabber, w, h int) frame {
	blank := frame{w: w, h: h}
	hwnd, visible, changed := v.s.view()
	if !visible {
		return blank
	}
	if g.waiting { // a window that did not answer last time: no second question before it did
		select {
		case <-g.got:
			g.waiting = false
		default:
			return blank
		}
	}
	g.ask <- hwnd
	g.waiting = true
	t := time.NewTimer(v.s.time.grabWait)
	defer t.Stop()
	select {
	case <-v.ctx.Done():
	case <-changed:
	case <-t.C:
	case got := <-g.got:
		g.waiting = false
		select {
		case <-changed:
			return blank
		default:
		}
		if got.ok {
			return got.f
		}
	}
	return blank
}

// grabber reads the window on a goroutine of its own, so a window that hangs never holds up an end or a blank picture.
type grabber struct {
	open    func() (source, error)
	ask     chan uintptr
	got     chan grabbed
	waiting bool // used by the session only
}

type grabbed struct {
	f  frame
	ok bool
}

func (g *grabber) run() {
	src, err := g.open()
	if err == nil {
		defer src.close()
	}
	for hwnd := range g.ask {
		var r grabbed
		if err == nil {
			r.f, r.ok = src.grab(hwnd)
		}
		g.got <- r
	}
}

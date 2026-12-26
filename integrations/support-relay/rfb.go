package main

// The picture's protocol, RFB 3.8 (RFC 6143), as it passes through here. Every message is followed by its length in both
// directions. Only what is named here passes; anything else ends the view, because where the next message begins would be a guess.
//
// To the helper: pictures (Raw and ZRLE rectangles, a new size). Never a clipboard; the one text a device may send,
// "support-covered-v1 all|part|none", becomes the Desk's {"covered": ...}.
// To the device: the picture's format (before the first request), the encodings we know, requests for a picture. Keys, clicks
// and clipboards are read and dropped.

import (
	"bufio"
	"encoding/binary"
	"errors"
	"io"
	"strings"
	"sync/atomic"
)

const (
	maxSide      = 16384   // pixels, either way
	maxRects     = 16384   // in one picture; the node's tiles of 64 make 8160 of an 8K screen
	maxEncodings = 512     // in one message
	maxName      = 1024    // bytes of the picture's title
	maxText      = 1 << 20 // clipboard bytes in one message: read and dropped, never kept
	coveredWord  = "support-covered-v1 "
	version      = "RFB 003.008\n"

	encRaw, encZRLE, encSize = 0, 16, -223
)

var errProtocol = errors.New("not our protocol")

// screen is one view's stream. The two directions run in goroutines of their own.
type screen struct {
	device  *bufio.Reader // what the device sends
	toDev   io.Writer
	helper  *bufio.Reader // what the helper's Desk sends
	toHelp  *bufio.Writer // flushed after each message, so nothing waits here
	covered func(string) error
	asked   atomic.Bool // a picture was asked for: from then on its format stays

	w, h int
	buf  [32 << 10]byte
}

func read(r io.Reader, n int) ([]byte, error) {
	b := make([]byte, n)
	_, err := io.ReadFull(r, b)
	return b, err
}

func (s *screen) tell(b []byte) error {
	if _, err := s.toHelp.Write(b); err != nil {
		return err
	}
	return s.toHelp.Flush()
}

// open is the protocol's beginning, step by step: no password (the ticket and the secret were it), one kind of picture.
func (s *screen) open() error {
	v, err := read(s.device, 12)
	if err != nil {
		return err
	}
	if string(v) != version {
		return errProtocol
	}
	if err := s.tell(v); err != nil {
		return err
	}
	if v, err = read(s.helper, 12); err != nil {
		return err
	}
	if string(v) != version {
		return errProtocol
	}
	if _, err := s.toDev.Write(v); err != nil {
		return err
	}
	n, err := read(s.device, 1)
	if err != nil {
		return err
	}
	kinds, err := read(s.device, int(n[0]))
	if err != nil {
		return err
	}
	if !strings.Contains(string(kinds), "\x01") {
		return errProtocol
	}
	if err := s.tell([]byte{1, 1}); err != nil {
		return err
	}
	if n, err = read(s.helper, 1); err != nil {
		return err
	}
	if n[0] != 1 {
		return errProtocol
	}
	if _, err := s.toDev.Write(n); err != nil {
		return err
	}
	ok, err := read(s.device, 4)
	if err != nil {
		return err
	}
	if binary.BigEndian.Uint32(ok) != 0 {
		return errProtocol
	}
	if err := s.tell(ok); err != nil {
		return err
	}
	if _, err := read(s.helper, 1); err != nil { // shared or not: always shared
		return err
	}
	if _, err := s.toDev.Write([]byte{1}); err != nil {
		return err
	}
	init, err := read(s.device, 24)
	if err != nil {
		return err
	}
	s.w, s.h = int(binary.BigEndian.Uint16(init)), int(binary.BigEndian.Uint16(init[2:]))
	size := binary.BigEndian.Uint32(init[20:])
	if !sideOK(s.w) || !sideOK(s.h) || init[4] != 32 || init[7] == 0 || size > maxName {
		return errProtocol
	}
	name, err := read(s.device, int(size))
	if err != nil {
		return err
	}
	return s.tell(append(init, name...))
}

func sideOK(n int) bool { return n > 0 && n <= maxSide }

// pictures passes the device's messages to the helper until either is gone.
func (s *screen) pictures() error {
	for {
		t, err := s.device.ReadByte()
		if err != nil {
			return err
		}
		switch t {
		case 0:
			if err := s.picture(); err != nil {
				return err
			}
		case 2: // a bell: nobody hears it
		case 3:
			head, err := read(s.device, 7)
			if err != nil {
				return err
			}
			n := textLen(head[3:])
			if n > maxText {
				return errProtocol
			}
			if n > int64(len(coveredWord))+4 {
				if _, err := io.CopyN(io.Discard, s.device, n); err != nil {
					return err
				}
				continue
			}
			text, err := read(s.device, int(n))
			if err != nil {
				return err
			}
			if word, ok := strings.CutPrefix(string(text), coveredWord); ok && (word == "all" || word == "part" || word == "none") {
				if err := s.covered(word); err != nil {
					return err
				}
			}
		default:
			return errProtocol
		}
	}
}

// textLen is a clipboard's length; a negative one is the extended form's.
func textLen(b []byte) int64 {
	n := int64(int32(binary.BigEndian.Uint32(b)))
	return max(n, -n)
}

func (s *screen) picture() error {
	head, err := read(s.device, 3)
	if err != nil {
		return err
	}
	rects := int(binary.BigEndian.Uint16(head[1:]))
	if rects > maxRects {
		return errProtocol
	}
	s.toHelp.Write(append([]byte{0}, head...)) // a failure shows at the flush
	for range rects {
		b, err := read(s.device, 12)
		if err != nil {
			return err
		}
		at := func(i int) int { return int(binary.BigEndian.Uint16(b[i:])) }
		x, y, w, h := at(0), at(2), at(4), at(6)
		s.toHelp.Write(b)
		enc := int32(binary.BigEndian.Uint32(b[8:]))
		if enc == encSize {
			if !sideOK(w) || !sideOK(h) {
				return errProtocol
			}
			s.w, s.h = w, h
			continue
		}
		if x+w > s.w || y+h > s.h {
			return errProtocol
		}
		size := int64(w) * int64(h) * 4
		switch enc {
		case encRaw:
		case encZRLE:
			n, err := read(s.device, 4)
			if err != nil {
				return err
			}
			s.toHelp.Write(n)
			packed := int64(binary.BigEndian.Uint32(n))
			if packed > size+size/4+64<<10 { // packing never makes it this much larger
				return errProtocol
			}
			size = packed
		default:
			return errProtocol
		}
		for size > 0 {
			n, err := s.device.Read(s.buf[:min(size, int64(len(s.buf)))])
			if n > 0 {
				size -= int64(n)
				if _, err := s.toHelp.Write(s.buf[:n]); err != nil {
					return err
				}
			}
			if err != nil {
				return err
			}
		}
	}
	return s.toHelp.Flush()
}

// wishes passes the helper's messages to the device, in our own words, until either is gone.
func (s *screen) wishes() error {
	for {
		t, err := s.helper.ReadByte()
		if err != nil {
			return err
		}
		var out []byte
		switch t {
		case 0: // the picture's format: 32 bits, once, before the first request, so the length of every rectangle is known
			b, err := read(s.helper, 19)
			if err != nil {
				return err
			}
			if s.asked.Load() || b[3] != 32 || b[6] == 0 {
				return errProtocol
			}
			out = append([]byte{0, 0, 0, 0}, b[3:]...)
		case 2:
			b, err := read(s.helper, 3)
			if err != nil {
				return err
			}
			n := int(binary.BigEndian.Uint16(b[1:]))
			if n > maxEncodings {
				return errProtocol
			}
			list, err := read(s.helper, 4*n)
			if err != nil {
				return err
			}
			known, count := []byte{}, 0
			for ; len(list) > 0; list = list[4:] {
				if e := int32(binary.BigEndian.Uint32(list)); (e == encRaw || e == encZRLE || e == encSize) && count < 8 {
					known, count = append(known, list[:4]...), count+1
				}
			}
			out = append([]byte{2, 0, 0, byte(count)}, known...)
		case 3:
			b, err := read(s.helper, 9)
			if err != nil {
				return err
			}
			s.asked.Store(true)
			out = append([]byte{3}, b...)
		case 4:
			_, err = read(s.helper, 7)
		case 5:
			_, err = read(s.helper, 5)
		case 6:
			var head []byte
			if head, err = read(s.helper, 7); err == nil {
				n := textLen(head[3:])
				if n > maxText {
					return errProtocol
				}
				_, err = io.CopyN(io.Discard, s.helper, n)
			}
		default:
			return errProtocol
		}
		if err != nil {
			return err
		}
		if out != nil {
			if _, err := s.toDev.Write(out); err != nil {
				return err
			}
		}
	}
}

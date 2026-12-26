package support

import (
	"bytes"
	"compress/zlib"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"time"
)

// viewer is a small VNC client of our own, written from RFC 6143 and not from the server's code.
type viewer struct {
	c     net.Conn
	w, h  int
	title string
	pix   []uint32 // 0x00RRGGBB
	in    bytes.Buffer
	z     io.ReadCloser
	rects int // in the last update

	covered string // the last word on it
	look    uint32 // a colour to look for in everything that comes
	saw     bool
}

func (v *viewer) handshake() error {
	b := make([]byte, 12)
	if _, err := io.ReadFull(v.c, b); err != nil {
		return err
	}
	if string(b) != "RFB 003.008\n" {
		return fmt.Errorf("version %q", b)
	}
	v.c.Write(b)
	if _, err := io.ReadFull(v.c, b[:2]); err != nil {
		return err
	}
	if b[0] != 1 || b[1] != 1 {
		return fmt.Errorf("security types %v", b[:2])
	}
	v.c.Write([]byte{1})
	if _, err := io.ReadFull(v.c, b[:4]); err != nil || binary.BigEndian.Uint32(b) != 0 {
		return fmt.Errorf("security result %v %v", b[:4], err)
	}
	v.c.Write([]byte{1})
	i := make([]byte, 24)
	if _, err := io.ReadFull(v.c, i); err != nil {
		return err
	}
	v.resize(int(binary.BigEndian.Uint16(i)), int(binary.BigEndian.Uint16(i[2:])))
	t := make([]byte, binary.BigEndian.Uint32(i[20:]))
	_, err := io.ReadFull(v.c, t)
	v.title = string(t)
	return err
}

func (v *viewer) resize(w, h int) { v.w, v.h, v.pix = w, h, make([]uint32, w*h) }

func (v *viewer) encodings(list ...int32) {
	b := []byte{2, 0, 0, byte(len(list))}
	for _, e := range list {
		b = binary.BigEndian.AppendUint32(b, uint32(e))
	}
	v.c.Write(b)
}

func (v *viewer) request(incremental bool) {
	b := []byte{3, 0, 0, 0, 0, 0}
	if incremental {
		b[1] = 1
	}
	b = binary.BigEndian.AppendUint16(b, uint16(v.w))
	v.c.Write(binary.BigEndian.AppendUint16(b, uint16(v.h)))
}

// update reads one FramebufferUpdate in the server's own pixel format.
func (v *viewer) update(wait time.Duration) error {
	v.c.SetReadDeadline(time.Now().Add(wait))
	defer v.c.SetReadDeadline(time.Time{})
	var b [12]byte
	if _, err := io.ReadFull(v.c, b[:1]); err != nil {
		return err
	}
	v.c.SetReadDeadline(time.Now().Add(10 * time.Second)) // begun: the wait was for its beginning
	if _, err := io.ReadFull(v.c, b[1:4]); err != nil {
		return err
	}
	for b[0] == 3 { // the word on what is covered
		if _, err := io.ReadFull(v.c, b[4:8]); err != nil {
			return err
		}
		word := make([]byte, binary.BigEndian.Uint32(b[4:]))
		if _, err := io.ReadFull(v.c, word); err != nil {
			return err
		}
		var ok bool
		if v.covered, ok = strings.CutPrefix(string(word), "support-covered-v1 "); !ok {
			return fmt.Errorf("the clipboard: %q", word)
		}
		if _, err := io.ReadFull(v.c, b[:4]); err != nil {
			return err
		}
	}
	if b[0] != 0 {
		return fmt.Errorf("message %d", b[0])
	}
	v.rects = int(binary.BigEndian.Uint16(b[2:]))
	for range v.rects {
		if _, err := io.ReadFull(v.c, b[:12]); err != nil {
			return err
		}
		x, y := int(binary.BigEndian.Uint16(b[:])), int(binary.BigEndian.Uint16(b[2:]))
		w, h := int(binary.BigEndian.Uint16(b[4:])), int(binary.BigEndian.Uint16(b[6:]))
		enc := int32(binary.BigEndian.Uint32(b[8:]))
		if enc == -223 {
			v.resize(w, h)
			continue
		}
		if x+w > v.w || y+h > v.h {
			return errors.New("rectangle outside the picture")
		}
		switch enc {
		case 0:
			row := make([]byte, w*4)
			for j := range h {
				if _, err := io.ReadFull(v.c, row); err != nil {
					return err
				}
				for i := range w {
					v.pix[(y+j)*v.w+x+i] = binary.LittleEndian.Uint32(row[i*4:]) & 0xFFFFFF
				}
			}
		case 16:
			if err := v.zrle(x, y, w, h); err != nil {
				return err
			}
		default:
			return fmt.Errorf("encoding %d", enc)
		}
	}
	for _, p := range v.pix {
		v.saw = v.saw || v.look != 0 && p == v.look
	}
	return nil
}

// settle takes updates until nothing changes any more.
func (v *viewer) settle() error {
	for n := 0; ; n++ {
		if err := v.update(map[bool]time.Duration{true: 5 * time.Second, false: 150 * time.Millisecond}[n == 0]); err != nil {
			var ne net.Error
			if n > 0 && errors.As(err, &ne) && ne.Timeout() {
				return nil
			}
			return err
		}
		v.request(true)
	}
}

func (v *viewer) zrle(x, y, w, h int) error {
	var n [4]byte
	if _, err := io.ReadFull(v.c, n[:]); err != nil {
		return err
	}
	if _, err := io.CopyN(&v.in, v.c, int64(binary.BigEndian.Uint32(n[:]))); err != nil {
		return err
	}
	if v.z == nil {
		z, err := zlib.NewReader(&v.in)
		if err != nil {
			return err
		}
		v.z = z
	}
	one := func() (byte, error) { var b [1]byte; _, err := io.ReadFull(v.z, b[:]); return b[0], err }
	pixel := func() (uint32, error) {
		var b [4]byte
		_, err := io.ReadFull(v.z, b[:3])
		return binary.LittleEndian.Uint32(b[:]), err
	}
	for ty := y; ty < y+h; ty += 64 {
		for tx := x; tx < x+w; tx += 64 {
			tw, th := min(64, x+w-tx), min(64, y+h-ty)
			mode, err := one()
			if err != nil {
				return err
			}
			px := make([]uint32, 0, tw*th)
			switch {
			case mode == 0:
				for len(px) < tw*th {
					p, err := pixel()
					if err != nil {
						return err
					}
					px = append(px, p)
				}
			case mode <= 16:
				pal := make([]uint32, mode)
				for i := range pal {
					if pal[i], err = pixel(); err != nil {
						return err
					}
				}
				if mode == 1 {
					for len(px) < tw*th {
						px = append(px, pal[0])
					}
					break
				}
				bits := map[bool]int{true: 1, false: 4}[mode == 2]
				if mode == 3 || mode == 4 {
					bits = 2
				}
				for range th {
					var b byte
					left := 0
					for range tw {
						if left == 0 {
							if b, err = one(); err != nil {
								return err
							}
							left = 8
						}
						left -= bits
						i := int(b>>left) & (1<<bits - 1)
						if i >= len(pal) {
							return errors.New("palette index")
						}
						px = append(px, pal[i])
					}
				}
			case mode == 128:
				for len(px) < tw*th {
					p, err := pixel()
					if err != nil {
						return err
					}
					n := 1
					for {
						b, err := one()
						if err != nil {
							return err
						}
						n += int(b)
						if b != 255 {
							break
						}
					}
					if len(px)+n > tw*th {
						return errors.New("run too long")
					}
					for range n {
						px = append(px, p)
					}
				}
			default:
				return fmt.Errorf("tile type %d", mode)
			}
			for i, p := range px {
				v.pix[(ty+i/tw)*v.w+tx+i%tw] = p
			}
		}
	}
	return nil
}

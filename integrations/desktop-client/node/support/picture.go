package support

import (
	"bytes"
	"compress/zlib"
	"encoding/binary"
)

// tile is ZRLE's tile and the unit in which changes are looked for.
const tile = 64

// maxSide keeps one picture to a sane size whatever Windows answers; a larger window is cut.
const maxSide = 8192

// rect is x0 <= x < x1, y0 <= y < y1.
type rect struct{ x0, y0, x1, y1 int }

func (a rect) empty() bool { return a.x0 >= a.x1 || a.y0 >= a.y1 }

// union is the smallest rectangle around both.
func (a rect) union(b rect) rect {
	if a.empty() {
		return b
	}
	if b.empty() {
		return a
	}
	return rect{min(a.x0, b.x0), min(a.y0, b.y0), max(a.x1, b.x1), max(a.y1, b.y1)}
}

func (a rect) meets(b rect) bool {
	return max(a.x0, b.x0) < min(a.x1, b.x1) && max(a.y0, b.y0) < min(a.y1, b.y1)
}

// frame is one picture: 4 bytes a pixel (blue, green, red, unused), rows from the top without gaps. pix nil is all grey.
type frame struct {
	w, h    int
	pix     []byte
	covered string // all, part or none
}

// greyPixel is the one colour of everything covered.
const greyPixel = 0x9A9A9A

var greyRow = func() (row [maxSide * 4]byte) {
	for i := 0; i < len(row); i += 4 {
		binary.LittleEndian.PutUint32(row[i:], greyPixel)
	}
	return
}()

func grey(w, h int) frame { return frame{w: w, h: h, covered: "all"} }

// withBoxes is the picture with the boxes in flat grey, painted into its own pixels.
func withBoxes(f frame, boxes []rect) frame {
	f.covered = "none"
	for _, b := range boxes {
		b = rect{max(0, b.x0), max(0, b.y0), min(f.w, b.x1), min(f.h, b.y1)}
		if b.empty() {
			continue
		}
		f.covered = "part"
		for y := b.y0; y < b.y1; y++ {
			copy(f.pix[(y*f.w+b.x0)*4:(y*f.w+b.x1)*4], greyRow[:])
		}
	}
	return f
}

// row is n pixels from x in row y, grey where the picture has none.
func (f frame) row(x, y, n int) []byte {
	if f.pix == nil || y >= f.h || x >= f.w {
		return greyRow[:n*4]
	}
	i := (y*f.w + x) * 4
	if x+n <= f.w {
		return f.pix[i : i+n*4]
	}
	out := bytes.Clone(greyRow[:n*4])
	copy(out, f.pix[i:i+(f.w-x)*4])
	return out
}

// changedRects are the tiles inside want that differ from shown (a w x h picture) or meet full, side by side ones as
// one rectangle.
func changedRects(f frame, shown []byte, w, h int, want, full rect) []rect {
	var out []rect
	for y := 0; y < h; y += tile {
		open := false // the last rectangle in out ends at this tile
		for x := 0; x < w; x += tile {
			t := rect{x, y, min(x+tile, w), min(y+tile, h)}
			if !t.meets(want) || !(t.meets(full) || differs(f, shown, w, t)) {
				open = false
				continue
			}
			if open {
				out[len(out)-1].x1 = t.x1
			} else {
				out = append(out, t)
			}
			open = true
		}
	}
	return out
}

func differs(f frame, shown []byte, w int, t rect) bool {
	n := t.x1 - t.x0
	for y := t.y0; y < t.y1; y++ {
		i := (y*w + t.x0) * 4
		if !bytes.Equal(f.row(t.x0, y, n), shown[i:i+n*4]) {
			return true
		}
	}
	return false
}

func copyRect(shown []byte, w int, f frame, a rect) {
	for y := a.y0; y < a.y1; y++ {
		copy(shown[(y*w+a.x0)*4:], f.row(a.x0, y, a.x1-a.x0))
	}
}

// pixelFormat is how the viewer wants a pixel.
type pixelFormat struct {
	bpp, depth             byte
	big                    bool
	maxR, maxG, maxB       uint16
	shiftR, shiftG, shiftB byte
}

// ownFormat is the window's own: 32 bits, little-endian, red at 16.
var ownFormat = pixelFormat{bpp: 32, depth: 24, maxR: 255, maxG: 255, maxB: 255, shiftR: 16, shiftG: 8}

func (p pixelFormat) bytes() []byte {
	b := make([]byte, 16)
	b[0], b[1], b[3] = p.bpp, p.depth, 1
	if p.big {
		b[2] = 1
	}
	binary.BigEndian.PutUint16(b[4:], p.maxR)
	binary.BigEndian.PutUint16(b[6:], p.maxG)
	binary.BigEndian.PutUint16(b[8:], p.maxB)
	b[10], b[11], b[12] = p.shiftR, p.shiftG, p.shiftB
	return b
}

// parseFormat reads 16 bytes from the viewer. Colour maps are not offered; every colour must fit into the pixel.
func parseFormat(b []byte) (pixelFormat, bool) {
	p := pixelFormat{bpp: b[0], depth: b[1], big: b[2] != 0, maxR: binary.BigEndian.Uint16(b[4:]),
		maxG: binary.BigEndian.Uint16(b[6:]), maxB: binary.BigEndian.Uint16(b[8:]), shiftR: b[10], shiftG: b[11], shiftB: b[12]}
	if b[3] == 0 || (p.bpp != 8 && p.bpp != 16 && p.bpp != 32) {
		return p, false
	}
	for _, c := range [][2]int{{int(p.maxR), int(p.shiftR)}, {int(p.maxG), int(p.shiftG)}, {int(p.maxB), int(p.shiftB)}} {
		if c[0] == 0 || c[0]&(c[0]+1) != 0 || c[1] >= int(p.bpp) || uint64(c[0])<<c[1] >= 1<<p.bpp {
			return p, false
		}
	}
	return p, true
}

// compact tells ZRLE's 3-byte pixels: 32 bits of which one end is always 0. skip is the byte left out.
func (p pixelFormat) compact() (skip int, ok bool) {
	if p.bpp != 32 || p.depth > 24 {
		return 0, false
	}
	used := uint32(p.maxR)<<p.shiftR | uint32(p.maxG)<<p.shiftG | uint32(p.maxB)<<p.shiftB
	switch {
	case used>>24 == 0: // the most significant byte is unused
		if p.big {
			return 0, true
		}
		return 3, true
	case used&0xFF == 0: // the least significant one is
		if p.big {
			return 3, true
		}
		return 0, true
	}
	return 0, false
}

// put appends one pixel; c is 0x00RRGGBB. skip is the byte of the 4 to leave out, or -1.
func (p pixelFormat) put(out []byte, c uint32, skip int) []byte {
	v := (c>>16&255*uint32(p.maxR)+127)/255<<p.shiftR | (c>>8&255*uint32(p.maxG)+127)/255<<p.shiftG |
		(c&255*uint32(p.maxB)+127)/255<<p.shiftB
	switch {
	case p.bpp == 8:
		return append(out, byte(v))
	case p.bpp == 16 && p.big:
		return append(out, byte(v>>8), byte(v))
	case p.bpp == 16:
		return append(out, byte(v), byte(v>>8))
	}
	b := [4]byte{byte(v), byte(v >> 8), byte(v >> 16), byte(v >> 24)}
	if p.big {
		b = [4]byte{b[3], b[2], b[1], b[0]}
	}
	switch skip {
	case 0:
		return append(out, b[1:]...)
	case 3:
		return append(out, b[:3]...)
	}
	return append(out, b[:]...)
}

func updateHeader(rects int) []byte {
	return []byte{0, 0, byte(rects >> 8), byte(rects)}
}

func rectHeader(out []byte, a rect, encoding int32) []byte {
	for _, v := range []int{a.x0, a.y0, a.x1 - a.x0, a.y1 - a.y0} {
		out = binary.BigEndian.AppendUint16(out, uint16(v))
	}
	return binary.BigEndian.AppendUint32(out, uint32(encoding))
}

// encoder writes rectangles. ZRLE is one zlib stream for the whole session.
type encoder struct {
	out    []byte
	packed bytes.Buffer
	z      *zlib.Writer
	plain  []byte
	px     [tile * tile]uint32
}

func (e *encoder) close() {
	if e.z != nil {
		e.z.Close()
	}
}

// rect is the header and the pixels of a, from pix (w pixels wide). Valid until the next call.
func (e *encoder) rect(pix []byte, w int, a rect, pf pixelFormat, zrle bool) []byte {
	if !zrle {
		e.out = rectHeader(e.out[:0], a, encRaw)
		for y := a.y0; y < a.y1; y++ {
			row := pix[(y*w+a.x0)*4 : (y*w+a.x1)*4]
			if pf == ownFormat {
				e.out = append(e.out, row...)
				continue
			}
			for i := 0; i < len(row); i += 4 {
				e.out = pf.put(e.out, binary.LittleEndian.Uint32(row[i:])&0xFFFFFF, -1)
			}
		}
		return e.out
	}
	if e.z == nil {
		e.z, _ = zlib.NewWriterLevel(&e.packed, zlib.BestSpeed)
	}
	e.packed.Reset()
	for y := a.y0; y < a.y1; y += tile {
		for x := a.x0; x < a.x1; x += tile {
			px := e.px[:0]
			for ty := y; ty < min(y+tile, a.y1); ty++ {
				row := pix[(ty*w+x)*4 : (ty*w+min(x+tile, a.x1))*4]
				for i := 0; i < len(row); i += 4 {
					px = append(px, binary.LittleEndian.Uint32(row[i:])&0xFFFFFF)
				}
			}
			e.plain = zrleTile(e.plain[:0], px, min(tile, a.x1-x), pf)
			e.z.Write(e.plain) // into memory: no error
		}
	}
	e.z.Flush()
	e.out = rectHeader(e.out[:0], a, encZRLE)
	e.out = binary.BigEndian.AppendUint32(e.out, uint32(e.packed.Len()))
	e.out = append(e.out, e.packed.Bytes()...)
	return e.out
}

// zrleTile appends one tile, w pixels wide, in the shortest of four forms: one colour, up to 16 colours in 1, 2 or 4
// bits, runs, or plain pixels. (RFC 6143, 7.7.6; runs with a palette are left out: zlib makes up for it.)
func zrleTile(out []byte, px []uint32, w int, pf pixelFormat) []byte {
	skip, size := -1, int(pf.bpp)/8
	if s, ok := pf.compact(); ok {
		skip, size = s, 3
	}
	var palette [16]uint32
	n, runs, last := 0, 0, ^uint32(0)
	for _, c := range px {
		if c == last {
			continue
		}
		last = c
		runs++
		if n > len(palette) {
			continue
		}
		known := false
		for _, p := range palette[:n:len(palette)] {
			known = known || p == c
		}
		if !known {
			if n < len(palette) {
				palette[n] = c
			}
			n++ // 17: too many
		}
		if n > len(palette) {
			n = len(palette) + 1
		}
	}
	switch {
	case n == 1:
		return pf.put(append(out, 1), palette[0], skip)
	case n <= len(palette):
		bits := 4
		if n == 2 {
			bits = 1
		} else if n <= 4 {
			bits = 2
		}
		out = append(out, byte(n))
		for _, c := range palette[:n] {
			out = pf.put(out, c, skip)
		}
		for ; len(px) > 0; px = px[w:] { // each row starts a new byte
			b, free := byte(0), 8
			for _, c := range px[:w] {
				i := 0
				for palette[i] != c {
					i++
				}
				free -= bits
				b |= byte(i << free)
				if free == 0 {
					out, b, free = append(out, b), 0, 8
				}
			}
			if free < 8 {
				out = append(out, b)
			}
		}
		return out
	case runs*(size+1) < len(px)*size:
		out = append(out, 128)
		for i := 0; i < len(px); {
			j := i + 1
			for j < len(px) && px[j] == px[i] {
				j++
			}
			out = pf.put(out, px[i], skip)
			left := j - i - 1
			for ; left >= 255; left -= 255 {
				out = append(out, 255)
			}
			out = append(out, byte(left))
			i = j
		}
		return out
	}
	out = append(out, 0)
	for _, c := range px {
		out = pf.put(out, c, skip)
	}
	return out
}

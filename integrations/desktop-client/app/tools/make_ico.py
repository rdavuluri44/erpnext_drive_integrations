"""Puts PNG files together as one Windows icon.  make_ico.py <out.ico> <png>..."""
import struct
import sys

out, pictures = sys.argv[1], []
for name in sys.argv[2:]:
    data = open(name, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        sys.exit(name + " is not a PNG file")
    width, height = struct.unpack(">II", data[16:24])
    if width != height or width > 256:
        sys.exit(name + " is not square, or larger than 256")
    pictures.append((width, data))
at = 6 + 16 * len(pictures)
head, body = struct.pack("<HHH", 0, 1, len(pictures)), b""
for width, data in sorted(pictures):
    head += struct.pack("<BBBBHHII", width % 256, width % 256, 0, 0, 1, 32, len(data), at + len(body))
    body += data
open(out, "wb").write(head + body)

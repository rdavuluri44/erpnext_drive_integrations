"""A made-up site map file for the load test: the server's own format and size rules, no real place, no picture.

    python3 load_test_map.py OUT.pmtiles [MB]

PMTiles version 3 with JPEG tiles named in its header, bounds in the open sea around latitude 0, longitude 0, the credit
the server asks every map for (site_map.check_map), and random bytes up to the size (the server reads the header and the
details only, and the bytes must not shrink on the way). It holds no tile, so an app would draw an empty map.
"""
import json
import os
import struct
import sys

LATITUDE, LONGITUDE = 0.01, 0.01  # the made-up sites' point: open sea (custom_hr/load_test.py)


def neutral_map(mb=5):
    details = json.dumps({'name': 'Made-up load test map: no real place',
                          'attribution': 'Made up for a load test. Contains modified Copernicus Sentinel data: none'}).encode()
    root = b'\0'  # a directory of no tiles
    at = 127 + len(root) + len(details)
    size = max(1, int(mb * (1 << 20)) - at)
    corners = [round(v * 1e7) for v in (LONGITUDE - .1, LATITUDE - .1, LONGITUDE + .1, LATITUDE + .1)]
    header = struct.pack('<7sB11Q6B4iB2i', b'PMTiles', 3, 127, len(root), 127 + len(root), len(details), at, 0, at, size,
                         0, 0, 0, 1, 1, 1, 3, 10, 16, *corners, 16, round(LONGITUDE * 1e7), round(LATITUDE * 1e7))
    return header + root + details + os.urandom(size)


if __name__ == '__main__':
    with open(sys.argv[1], 'xb') as out:
        out.write(neutral_map(float(sys.argv[2]) if len(sys.argv) > 2 else 5))

#!/usr/bin/env python3
"""The face's image steps without OpenCV: the reference answers, made by OpenCV itself on synthetic pictures.

    python -I mobile-native/tools/fas_fixture.py write    # app/src/test/resources/fas_opencv.txt (MiniFASNet input)
    python -I mobile-native/tools/fas_fixture.py quality  # app/src/test/resources/quality_opencv.txt (grey, sharpness)
    python -I mobile-native/tools/fas_fixture.py warp     # app/src/test/resources/warp_opencv.txt (face line-up, blob)
    python -I mobile-native/tools/fas_fixture.py maths    # app/src/test/resources/maths_opencv.txt (eigen, Cholesky, fit)
    python -I mobile-native/tools/fas_fixture.py homography  # homography_opencv.txt (flat-picture check)
    python -I mobile-native/tools/fas_fixture.py brighten    # brighten_opencv.txt (Lab, CLAHE, LUT: dim light)
    python -I mobile-native/tools/fas_fixture.py models   # LiteRT float32 against OpenCV DNN on the same inputs
    python -I mobile-native/tools/fas_fixture.py aura --models DIR  # AuraFace: ONNX Runtime against OpenCV DNN

Needs numpy and opencv-python 5.0 (the app's OpenCV version); `models` also needs ai-edge-litert and the four model
files in --models (MiniFASNetV2/V1SE .onnx and _float32.tflite). Every picture is computed from its case number
(no file, no person: rule P95). The same pictures are made by FasSynthetic.kt (the JVM test and the phone's
comparison in the test build), so both sides see identical bytes. Nothing here downloads anything: the network is
switched off below, before any library is imported (a converter fetched sample pictures on 1 Dec 2026).
"""
import argparse
import hashlib
import math
import pathlib
import re
import socket
import sys


def _no_network(*args, **kwargs):
    raise RuntimeError('this tool never uses the network (rule P95: no downloaded sample pictures)')


socket.socket.connect = socket.socket.connect_ex = _no_network
socket.create_connection = socket.getaddrinfo = _no_network

import cv2
import numpy as np

SEED = 20261201
CASES = 600
FRAMES = [(240, 320), (320, 240), (480, 640), (640, 480), (720, 1280), (1280, 720)]
SIZES = [2, 3, 7, 40, 79, 80, 81, 120, 159, 160, 161, 240, 320, 400, 641]  # resize alone: every pair (w, h)
SCALES = [2.7, 4.0]  # MiniFASNetV2, MiniFASNetV1SE
RES = pathlib.Path(__file__).resolve().parents[1] / 'app' / 'src' / 'test' / 'resources'
OUT = RES / 'fas_opencv.txt'
QUALITY = 300  # Trial.kt's quality(): pictures 160 pixels wide, 1 to 640 high
M = 0xFFFFFFFF


def mix(h):
    """lowbias32 (Chris Wellons): one 32-bit hash; works on ints and on numpy uint64 arrays alike."""
    h = h & M
    h ^= h >> 16
    h = (h * 0x7FEB352D) & M
    h ^= h >> 15
    h = (h * 0x846CA68B) & M
    h ^= h >> 16
    return h


def r(case, k):
    return int(mix(SEED + case * 0x9E3779B9 + k * 0x85EBCA6B))


def picture(seed, w, h, x0=0, y0=0, x1=None, y1=None):
    """BGR uint8 [h, w, 3] (or only its part x0..x1, y0..y1 inclusive); FasSynthetic.picture gives the same pixels."""
    y, x = np.mgrid[y0:(h - 1 if y1 is None else y1) + 1, x0:(w - 1 if x1 is None else x1) + 1].astype(np.uint64)
    mode = seed % 4
    out = np.zeros(x.shape + (3,), np.int64)
    for c in range(3):  # c: 0 = red, 1 = green, 2 = blue
        noise = mix(np.uint64(seed) + (y * np.uint64(w) + x) * np.uint64(3) + np.uint64(c)).astype(np.int64)
        ax = (seed >> (4 + 3 * c)) % 7 + 1
        ay = (seed >> (13 + 3 * c)) % 7 + 1
        grad = ((x.astype(np.int64) * ax + y.astype(np.int64) * ay + c * 85) >> 2) & 255
        if mode == 0:
            v = noise & 255
        elif mode == 1:
            v = grad
        elif mode == 2:
            b = (seed >> 22) % 5 + 1
            v = np.where(((x.astype(np.int64) >> b) + (y.astype(np.int64) >> b)) & 1 == 1, 255 - 30 * c, 10 * c)
        else:
            v = np.clip(grad + (noise & 63) - 32, 0, 255)
        out[:, :, 2 - c] = v
    return out.astype(np.uint8)


def frame_case(i):
    """The frame, the face box (x, y, w, h: multiples of 1/16, exact in float32) and the crop scale of case i."""
    fw, fh = FRAMES[r(i, 0) % len(FRAMES)]
    side = min(fw, fh)
    bw = 8 + r(i, 1) % side + (r(i, 5) % 16) / 16
    bh = bw * (0.9 + (r(i, 6) % 8) / 16)
    bx = -bw / 3 + r(i, 2) % fw + (r(i, 7) % 16) / 16
    by = -bh / 3 + r(i, 3) % fh + (r(i, 8) % 16) / 16
    box = [float(np.float32(v)) for v in (bx, by, bw, bh)]
    return fw, fh, box, SCALES[i % 2], r(i, 4)


def crop_box(sw, sh, box, scale):
    """Trial.kt's live(): the box widened by its scale, clamped; x2 and y2 inclusive. None when empty."""
    x, y = box[0], box[1]
    w, h = max(box[2], 1.0), max(box[3], 1.0)
    s = min(min((sh - 1) / h, (sw - 1) / w), scale)
    cx, cy = x + w / 2, y + h / 2
    x1 = max(0, int(cx - w * s / 2))
    y1 = max(0, int(cy - h * s / 2))
    x2 = min(sw - 1, int(cx + w * s / 2))
    y2 = min(sh - 1, int(cy + h * s / 2))
    return None if x2 <= x1 or y2 <= y1 else (x1, y1, x2, y2)


def cases():
    """(name, BGR 80x80 from OpenCV, the crop) for every case, in the fixture's order."""
    for i in range(CASES):
        fw, fh, box, scale, seed = frame_case(i)
        c = crop_box(fw, fh, box, scale)
        if c is None:
            yield f'frame {i}', None, None
            continue
        x1, y1, x2, y2 = c
        crop = picture(seed, fw, fh, x1, y1, x2, y2)
        yield f'frame {i}', cv2.resize(crop, (80, 80)), c
    for w in SIZES:
        for h in SIZES:
            yield f'size {w} {h}', cv2.resize(picture(mix(w * 1000 + h), w, h), (80, 80)), None


def write():
    lines = ['# MiniFASNet input, made by OpenCV ' + cv2.__version__ + ' (cv2.resize INTER_LINEAR to 80x80, BGR).',
             '# mobile-native/tools/fas_fixture.py write; the pictures are synthetic (FasSynthetic.kt). name, crop, sha256']
    for name, out, c in cases():
        lines.append(f"{name} {'-' if c is None else ' '.join(map(str, c))} "
                     f"{'-' if out is None else hashlib.sha256(out.tobytes()).hexdigest()}")
    save(OUT.name, lines)


def sha(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def save(name, lines):
    """Written with LF line ends on every system, as the repository keeps them."""
    (RES / name).write_bytes(('\n'.join(lines) + '\n').encode('utf-8'))
    print(f'wrote {name} ({len(lines)} lines)')


def quality_case(i):
    """Case i of the sharpness check: the picture's seed and height (its width is always 160)."""
    return r(i, 20), [1, 2, 3, 4][i] if i < 4 else 1 + r(i, 21) % 640


def quality():
    """Grey (COLOR_RGBA2GRAY), Laplacian (CV_64F, 3 x 3, reflect-101), its variance (meanStdDev) and the mean grey."""
    lines = ['# Trial.kt quality(), made by OpenCV ' + cv2.__version__ + ' on synthetic pictures 160 wide (FasSynthetic.kt).',
             '# mobile-native/tools/fas_fixture.py quality. case, height, sha256 of the grey bytes, brightness, sharpness']
    for i in range(QUALITY):
        seed, h = quality_case(i)
        rgba = cv2.cvtColor(picture(seed, 160, h), cv2.COLOR_BGR2RGBA)  # as Utils.bitmapToMat gives an opaque bitmap
        grey = cv2.cvtColor(rgba, cv2.COLOR_RGBA2GRAY)
        _, sd = cv2.meanStdDev(cv2.Laplacian(grey, cv2.CV_64F))
        lines.append(f'{i} {h} {sha(grey)} {float(cv2.mean(grey)[0])!r} {float(sd[0, 0] * sd[0, 0])!r}')
    save('quality_opencv.txt', lines)


WARPS = 300
ONE = 1 << 20  # the warp matrices are whole numbers of 1/2^20, so both sides read the same doubles


def warp_case(i):
    """Case i of the face line-up (Trial.kt arcCrop): frame size, picture seed, and the matrix [a -b tx; b a ty] * 2^20.
    The face's centre goes to the middle of 112 x 112 at 40 to 600 pixels across, turned up to 0.8 rad either way; the
    first cases are a plain copy, half-pixel shifts and a face entirely outside the frame."""
    fw, fh = FRAMES[r(i, 30) % len(FRAMES)]
    special = [(1.0, 0.0, 0.0, 0.0), (1.0, 0.0, -0.5, -0.5), (0.5, 0.0, 0.25, 0.25), (1.0, 0.0, -5000.0, 0.0)]
    if i < len(special):
        a, b, tx, ty = special[i]
    else:
        s = 112 / (40 + r(i, 32) % 560)
        t = ((r(i, 33) % 1601) - 800) / 1000
        a, b = s * np.cos(t), s * np.sin(t)
        cx, cy = r(i, 34) % fw + (r(i, 35) % 16) / 16, r(i, 36) % fh + (r(i, 37) % 16) / 16
        tx, ty = 56 - (a * cx - b * cy), 56 - (b * cx + a * cy)
    return fw, fh, r(i, 31), [int(round(v * ONE)) for v in (a, b, tx, ty)]


def warp():
    """warpAffine(INTER_LINEAR, constant border 0) to 112 x 112, then AuraFace's blob (RGB, NCHW, (x - 127.5) / 127.5)."""
    lines = ['# Trial.kt arcCrop() and the blob of auraEmbed(), made by OpenCV ' + cv2.__version__ + ' on synthetic frames.',
             '# mobile-native/tools/fas_fixture.py warp. case, width, height, a b tx ty (in 1/2^20), sha256 of the BGR bytes, of the blob']
    for i in range(WARPS):
        fw, fh, seed, ints = warp_case(i)
        a, b, tx, ty = (v / ONE for v in ints)
        face = cv2.warpAffine(picture(seed, fw, fh), np.array([[a, -b, tx], [b, a, ty]]), (112, 112), flags=cv2.INTER_LINEAR)
        blob = cv2.dnn.blobFromImage(face, 1 / 127.5, (112, 112), (127.5, 127.5, 127.5), True, False)
        lines.append(f"{i} {fw} {fh} {' '.join(map(str, ints))} {sha(face)} {sha(blob.astype('<f4'))}")
    save('warp_opencv.txt', lines)


POINTS, EXPRESSIONS, SIGMA_CM = 468, 20, 0.15


def unitish(k):
    """-1 .. 1 in steps of 1/1000 from a number (FasSynthetic.unitish)."""
    return ((int(mix(k)) % 2001) - 1000) / 1000.0


def quaternion_matrix(s):
    """Horn's 4 x 4 matrix of the 3 x 3 sums, written as Trial.kt's similarity() writes it."""
    (xx, xy, xz), (yx, yy, yz), (zx, zy, zz) = s
    return np.array([
        [xx + yy + zz, yz - zy, zx - xz, xy - yx],
        [yz - zy, xx - yy - zz, xy + yx, zx + xz],
        [zx - xz, xy + yx, -xx + yy - zz, yz + zy],
        [xy - yx, zx + xz, yz + zy, -xx - yy + zz]])


def similarity(src, dst, w):
    """Trial.kt similarity() with OpenCV's eigen: scale, rotation and shift that best move src onto dst (n x 3)."""
    wt = w.sum()
    ma, mb = (w[:, None] * src).sum(0) / wt, (w[:, None] * dst).sum(0) / wt
    a, b = src - ma, dst - mb
    aa = (w * (a * a).sum(1)).sum()
    _, _, vecs = cv2.eigen(quaternion_matrix((w[:, None, None] * a[:, :, None] * b[:, None, :]).sum(0)))
    q0, qx, qy, qz = vecs[0]
    r = np.array([
        [q0 * q0 + qx * qx - qy * qy - qz * qz, 2 * (qx * qy - q0 * qz), 2 * (qx * qz + q0 * qy)],
        [2 * (qy * qx + q0 * qz), q0 * q0 - qx * qx + qy * qy - qz * qz, 2 * (qy * qz - q0 * qx)],
        [2 * (qz * qx - q0 * qy), 2 * (qz * qy + q0 * qx), q0 * q0 - qx * qx - qy * qy + qz * qz]])
    sc = (w * (b * (a @ r.T)).sum(1)).sum() / aa
    return lambda p: sc * (p.reshape(-1, 3) @ r.T) + (mb - sc * (r @ ma))


def synthetic_model():
    """A made-up face model of Trial.kt's shape (FasSynthetic.model): 100 identity and 20 expression columns."""
    n = 100 + EXPRESSIONS
    cols = np.array([[unitish(10_000_000 + k * POINTS * 3 + i) / 10 for i in range(POINTS * 3)] for k in range(n)])
    neutral = np.array([unitish(1_000_000 + i) * 8 for i in range(POINTS * 3)])
    weight = np.array([(1 + int(mix(2_000_000 + p)) % 4) / 4.0 for p in range(POINTS)])
    rigid = np.array([int(mix(3_000_000 + p)) % 2 == 0 for p in range(POINTS)])
    return cols, neutral, weight, rigid


def synthetic_frames(j, cols, neutral):
    """Case j: six views of one made-up face (FasSynthetic.frames); even cases small numbers, odd ones large."""
    big = j % 2
    coef = np.array([unitish(4_000_000 + j * 200 + k) * (1.0 if big else 0.01) * (1 if k < 100 else 0.5) for k in range(len(cols))])
    face = neutral + coef @ cols
    frames = []
    for f in range(6):
        q = np.array([8.0] + [float(int(mix(5_000_000 + j * 100 + f * 10 + c)) % 5 - 2) for c in range(3)])
        q0, qx, qy, qz = q / np.sqrt((q * q).sum())
        r = np.array([
            [q0 * q0 + qx * qx - qy * qy - qz * qz, 2 * (qx * qy - q0 * qz), 2 * (qx * qz + q0 * qy)],
            [2 * (qy * qx + q0 * qz), q0 * q0 - qx * qx + qy * qy - qz * qz, 2 * (qy * qz - q0 * qx)],
            [2 * (qz * qx - q0 * qy), 2 * (qz * qy + q0 * qx), q0 * q0 - qx * qx - qy * qy + qz * qz]])
        s = 1 + (int(mix(6_000_000 + j * 10 + f)) % 5) / 10
        t = np.array([unitish(7_000_000 + j * 10 + f * 3 + c) * 10 for c in range(3)])
        noise = np.array([unitish(8_000_000 + j * 10_000 + f * 1500 + i) for i in range(POINTS * 3)]) * (0.05 if big else 0.001)
        frames.append((s * ((face + noise).reshape(-1, 3) @ r.T) + t).ravel())
    return frames


def maths():
    """OpenCV's eigen (symmetric 4 x 4) and invert(DECOMP_CHOLESKY), alone and inside Trial.kt's fuse and fit."""
    lines = ['# OpenCV ' + cv2.__version__ + ' eigen and invert(DECOMP_CHOLESKY); mobile-native/tools/fas_fixture.py maths.',
             '# eigen: case, the 9 sums (whole numbers / 1024), top value, its vector. invert: case, n, inverse times (1..n).',
             '# fit: case, rms, then the 100 identity numbers of fit(fuse(six views)) of a made-up face (FasSynthetic.model).']
    for i in range(300):
        ints = [int(mix(9_000_000 + i * 9 + k)) % 4001 - 2000 for k in range(9)]
        _, vals, vecs = cv2.eigen(quaternion_matrix(np.array(ints, float).reshape(3, 3) / 1024))
        lines.append(f"eigen {i} {' '.join(map(str, ints))} {float(vals[0, 0])!r} {' '.join(repr(float(v)) for v in vecs[0])}")
    for i, n in enumerate([1, 2, 3, 4, 10, 50, 120, 153]):
        b = np.array([[int(mix(9_500_000 + i * 100_000 + k * n + c)) % 17 - 8 for c in range(n)] for k in range(n)], float)
        ok, inv = cv2.invert(b @ b.T + n * np.eye(n), flags=cv2.DECOMP_CHOLESKY)
        assert ok
        lines.append(f"invert {i} {n} {' '.join(repr(float(v)) for v in inv @ np.arange(1.0, n + 1))}")
    cols, neutral, weight, rigid = synthetic_model()
    n = len(cols)
    sw2 = np.repeat(weight, 3) / SIGMA_CM ** 2
    m = (cols * sw2) @ cols.T + np.diag([1.0 if a < 100 else 0.5 for a in range(n)])
    _, inverse = cv2.invert(m, flags=cv2.DECOMP_CHOLESKY)
    for j in range(20):
        frames = synthetic_frames(j, cols, neutral)
        ref = neutral  # canon = neutral in the made-up model
        for _ in range(2):
            ref = sum(similarity(f.reshape(-1, 3), ref.reshape(-1, 3), weight)(f).ravel() for f in frames) / len(frames)
        shape, coef = ref, np.zeros(n)
        for _ in range(8):
            target = neutral + coef @ cols
            moved = similarity(shape.reshape(-1, 3), target.reshape(-1, 3), weight)(shape).ravel()
            coef = inverse @ (cols @ (sw2 * (moved - neutral)))
        target = neutral + coef @ cols
        d = ((moved - target).reshape(-1, 3) ** 2).sum(1)[rigid]
        lines.append(f"fit {j} {float(np.sqrt(d.sum() / max(len(d), 1)))!r} {' '.join(repr(float(v)) for v in coef[:100])}")
    save('maths_opencv.txt', lines)


HOMOGRAPHIES, IOD = 400, 60.0


def homography_case(i):
    """Case i of the flat-picture check (FasSynthetic.homographyCase): 468 points seen by a camera, then again after a
    turn (pictures 0 to 25 degrees, heads 0 to 4, so their scores cross the 0.02 line), with 0.5 pixels of noise. Kinds by i % 4: a flat picture; a head (depth +-4 cm); a head
    with 20% of the points elsewhere; a flat picture with 30% elsewhere. float32 points, as MatOfPoint2f holds them."""
    kind = i % 4
    turn = (int(mix(13_000_000 + i)) % (2501 if kind in (0, 3) else 401)) / 100 * np.pi / 180  # heads: 0 to 4 degrees
    tilt = (int(mix(13_100_000 + i)) % 1001 - 500) / 100 * np.pi / 180
    pts = np.array([[unitish(13_200_000 + i * 2000 + k * 3 + c) * s for c, s in enumerate((6, 8, 0 if kind in (0, 3) else 4))]
                    for k in range(POINTS)])
    ry = np.array([[np.cos(turn), 0, np.sin(turn)], [0, 1, 0], [-np.sin(turn), 0, np.cos(turn)]])
    rx = np.array([[1, 0, 0], [0, np.cos(tilt), -np.sin(tilt)], [0, np.sin(tilt), np.cos(tilt)]])

    def seen(p):
        return np.stack([600 * p[:, 0] / (p[:, 2] + 40) + 240, 600 * p[:, 1] / (p[:, 2] + 40) + 320], 1)

    src = seen(pts)
    dst = seen(pts @ (rx @ ry).T) + np.array([[unitish(13_300_000 + i * 2000 + k * 2 + c) * 0.5 for c in range(2)] for k in range(POINTS)])
    share = {2: 200, 3: 300}.get(kind, 0)  # in 1/1000
    for k in range(POINTS):
        if int(mix(13_400_000 + i * 1000 + k)) % 1000 < share:
            dst[k] = [int(mix(13_500_000 + i * 2000 + k * 2)) % 480, int(mix(13_500_001 + i * 2000 + k * 2)) % 640]
    return src.astype(np.float32), dst.astype(np.float32)


def flat(src, dst, h):
    """Trial.kt flatScore() for one frame: the median distance of the points moved by h, over the eye distance."""
    p = np.c_[src.astype(np.float64), np.ones(len(src))] @ h.T
    d = np.sort(np.hypot(p[:, 0] / p[:, 2] - dst[:, 0], p[:, 1] / p[:, 2] - dst[:, 1]))
    return float(d[len(d) // 2] / IOD)  # the upper median, as Trial.kt


def homography():
    """findHomography(RANSAC, 3.0) as Trial.kt flatScore() calls it, on the seeded point sets."""
    lines = ['# Trial.kt flatScore(): findHomography(RANSAC, 3.0) of OpenCV ' + cv2.__version__ + ' on seeded points (FasSynthetic.kt).',
             '# mobile-native/tools/fas_fixture.py homography. case, score (median distance / 60 px) or -']
    for i in range(HOMOGRAPHIES):
        src, dst = homography_case(i)
        h, _ = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
        lines.append(f"{i} {'-' if h is None else repr(flat(src, dst, h))}")
    save('homography_opencv.txt', lines)


BRIGHTEN_SIZES = [(8, 8), (9, 7), (33, 17), (64, 48), (100, 75), (255, 129), (480, 640), (640, 480)]


def brighten_case(i):
    """Case i of the dim-light brightening (FasSynthetic.brightenCase): seed, width, height, and how dark (1/8 to 8/8)."""
    w, h = BRIGHTEN_SIZES[i % len(BRIGHTEN_SIZES)]
    return r(i, 40), w, h, 1 + r(i, 41) % 8


def dim_rgb(seed, w, h, dark):
    """The synthetic picture as R, G, B, darkened to dark/8 of its values (rounded down)."""
    return (cv2.cvtColor(picture(seed, w, h), cv2.COLOR_BGR2RGB).astype(np.int64) * dark // 8).astype(np.uint8)


def gamma_lut(mean):
    """Trial.kt brighten()'s gamma table for a mean lightness under 110."""
    g = min(max(math.log(110 / 255.0) / math.log(mean / 255.0), 0.4), 1.0)
    return np.array([min(max(int(255 * math.pow(i / 255.0, g)), 0), 255) for i in range(256)], np.uint8)


def brighten():
    """Trial.kt brighten(): RGB2Lab, CLAHE(2.0, 8 x 8) on L, the gamma LUT when the mean is under 110, Lab2RGB. Also every
    one of the 2^24 colours through RGB2Lab, and every one of the 2^24 Lab triples through Lab2RGB."""
    lines = ['# Trial.kt brighten(), made by OpenCV ' + cv2.__version__ + '; mobile-native/tools/fas_fixture.py brighten.',
             '# all: sha256 of RGB2Lab of every colour (r, g, b = k >> 16, k >> 8, k), of Lab2RGB of every triple likewise.',
             '# case: i, sha256 of Lab, of CLAHE(L), mean of CLAHE(L), sha256 of the LUT (or -), of the brightened RGB']
    k = np.arange(1 << 24, dtype=np.uint32)
    cube = np.stack([(k >> 16) & 255, (k >> 8) & 255, k & 255], -1).astype(np.uint8).reshape(4096, 4096, 3)
    lines.append(f'all {sha(cv2.cvtColor(cube, cv2.COLOR_RGB2Lab))} {sha(cv2.cvtColor(cube, cv2.COLOR_Lab2RGB))}')
    clahe = cv2.createCLAHE(2.0, (8, 8))
    for i in range(200):
        seed, w, h, dark = brighten_case(i)
        lab = cv2.cvtColor(dim_rgb(seed, w, h, dark), cv2.COLOR_RGB2Lab)
        light = clahe.apply(np.ascontiguousarray(lab[:, :, 0]))
        mean = min(max(float(cv2.mean(light)[0]), 1.0), 254.0)
        lut = gamma_lut(mean) if mean < 110 else None
        out = lab.copy()
        out[:, :, 0] = cv2.LUT(light, lut) if lut is not None else light
        lines.append(f"case {i} {sha(lab)} {sha(light)} {mean!r} {'-' if lut is None else sha(lut)} {sha(cv2.cvtColor(out, cv2.COLOR_Lab2RGB))}")
    save('brighten_opencv.txt', lines)


def models(folder):
    from ai_edge_litert.interpreter import Interpreter
    folder = pathlib.Path(folder)
    trial = (RES.parents[1] / 'main' / 'kotlin' / 'com' / 'example' / 'erp' / 'face' / 'Trial.kt').read_text(encoding='utf-8')
    pins = dict(re.findall(r'FasModel\("([^"]+)", [0-9.]+, "([0-9a-f]{64})"\)', trial))
    assert len(pins) == 2, pins

    def find(name):
        """The file in the folder or one of its subfolders (tflite-check/out/<model>/); a .tflite must be the pinned one."""
        found = sorted(folder.rglob(name))
        if len(found) != 1:
            raise SystemExit(f'{name}: {len(found)} copies under {folder}, not 1')
        if name in pins and hashlib.sha256(found[0].read_bytes()).hexdigest() != pins[name]:
            raise SystemExit(f'{name}: not the file pinned in Trial.kt')
        return str(found[0])

    worst, changed, kinds = 0.0, 0, {}

    def decide(p):
        return 'live' if p >= 0.80 else 'not live' if p < 0.30 else 'unsure'

    def soft(v):
        e = np.exp(v.astype(np.float64) - v.max())
        return e[1] / e.sum()

    for name, scale in (('MiniFASNetV2', 2.7), ('MiniFASNetV1SE', 4.0)):
        net = cv2.dnn.readNetFromONNX(find(f'{name}.onnx'))
        lite = Interpreter(model_path=find(f'{name}_float32.tflite'), num_threads=1)
        lite.allocate_tensors()
        inp, outp = lite.get_input_details()[0]['index'], lite.get_output_details()[0]['index']
        for i, (case, small, c) in enumerate(cases()):
            if small is None or (case.startswith('frame') and SCALES[int(case.split()[1]) % 2] != scale):
                continue
            net.setInput(cv2.dnn.blobFromImage(small, 1.0, (80, 80), (0, 0, 0), False, False))
            a = soft(net.forward()[0])
            lite.set_tensor(inp, small.astype(np.float32)[None])
            lite.invoke()
            b = soft(lite.get_tensor(outp)[0])
            worst = max(worst, abs(a - b))
            changed += decide(a) != decide(b)
            kinds[(name, decide(a))] = kinds.get((name, decide(a)), 0) + 1
    print(f'max difference {worst:.3g}, decisions changed {changed}; OpenCV decisions {kinds}')


def pinned_file(folder, name, constant):
    """The one copy of name under folder, refused unless its SHA-256 is Trial.kt's constant of that name."""
    trial = (RES.parents[1] / 'main' / 'kotlin' / 'com' / 'example' / 'erp' / 'face' / 'Trial.kt').read_text(encoding='utf-8')
    pin = re.search(constant + r' = "([0-9a-f]{64})"', trial).group(1)
    found = sorted(pathlib.Path(folder).rglob(name))
    if len(found) != 1 or hashlib.sha256(found[0].read_bytes()).hexdigest() != pin:
        raise SystemExit(f'{name}: not exactly one copy pinned by {constant} under {folder}')
    return found[0]


def aura(folder):
    """AuraFace on ONNX Runtime against OpenCV DNN (MD, 1 Dec 2026: "b"), on the same blobs: the 300 synthetic faces of
    `warp`, and 40 chains of 21 blends between two of them, which cross the match line. Match decisions as the phone's
    (Trial.kt MATCH_AURA 0.45, MARGIN 0.05) against templates made by OpenCV and the 3,336 strangers."""
    import onnxruntime as ort
    model = str(pinned_file(folder, 'auraface_glintr100.onnx', 'AURA_SHA256'))
    raw = pinned_file(folder, 'strangers.bin', 'STRANGERS_SHA256').read_bytes()
    n, da, skip = np.frombuffer(raw[:12], '<i4')
    row = 4 + 4 * da + 4 * skip
    strangers = np.stack([np.frombuffer(raw[12 + i * row + 4:12 + i * row + 4 + 4 * da], '<f4') for i in range(n)])
    net = cv2.dnn.readNetFromONNX(model)
    session = ort.InferenceSession(model, providers=['CPUExecutionProvider'])

    def unit(v):
        return v / np.linalg.norm(v)

    def both(face):
        blob = cv2.dnn.blobFromImage(face, 1 / 127.5, (112, 112), (127.5, 127.5, 127.5), True, False)
        net.setInput(blob)
        return unit(net.forward()[0].astype(np.float64)), unit(session.run(None, {'data': blob})[0][0].astype(np.float64))

    faces = []
    for i in range(WARPS):
        fw, fh, seed, ints = warp_case(i)
        a, b, tx, ty = (v / ONE for v in ints)
        faces.append(cv2.warpAffine(picture(seed, fw, fh), np.array([[a, -b, tx], [b, a, ty]]), (112, 112), flags=cv2.INTER_LINEAR))
    pairs = [(int(mix(12_000_000 + k)) % WARPS, int(mix(12_500_000 + k)) % WARPS) for k in range(40)]
    worst, changed, total, kinds = 1.0, 0, 0, {}
    templates = {}
    for k in sorted({k for pair in pairs for k in pair}):
        templates[k] = both(faces[k])[0]
    gallery = np.stack([templates[k] for k in sorted(templates)] + list(strangers.astype(np.float64)))
    names = sorted(templates) + [-1] * len(strangers)

    def decide(v):
        scores = gallery @ v
        best, second = np.argsort(scores)[::-1][:2]
        return names[best] if scores[best] >= 0.45 and scores[best] - scores[second] >= 0.05 and names[best] >= 0 else None

    probes = faces + [np.rint((1 - t / 20) * faces[p] + t / 20 * faces[q]).astype(np.uint8) for p, q in pairs for t in range(21)]
    for face in probes:
        a, b = both(face)
        worst = min(worst, float(a @ b))
        da_, db_ = decide(a), decide(b)
        changed += da_ != db_
        total += 1
        kinds['match' if da_ is not None else 'no match'] = kinds.get('match' if da_ is not None else 'no match', 0) + 1
    print(f'AuraFace, {total} faces: lowest cosine ONNX Runtime {ort.__version__} to OpenCV DNN {worst:.9f}, '
          f'match decisions changed {changed}; OpenCV decisions {kinds}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('what', choices=['write', 'quality', 'warp', 'maths', 'homography', 'brighten', 'models', 'aura'])
    parser.add_argument('--models', help='for models and aura: the folder with the model files (subfolders are searched)')
    args = parser.parse_args()
    if args.what in ('models', 'aura'):
        if not args.models:
            parser.error(args.what + ' needs --models')
        (models if args.what == 'models' else aura)(args.models)
    else:
        {'write': write, 'quality': quality, 'warp': warp, 'maths': maths, 'homography': homography, 'brighten': brighten}[args.what]()
    sys.exit(0)

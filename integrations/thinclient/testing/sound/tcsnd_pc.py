#!/usr/bin/python3
"""TEST ONLY, inside the virtual PC (sndpc.sh runs it, often as another user with setpriv): ALSA's "default" opened
the way QEMU's ALSA sound for desk 1 opens it (its device name is "default"), through libasound itself; and a piece
of shared memory left behind, as a program that ended badly leaves it.

    tcsnd_pc.py play SECONDS     a 440 Hz tone on "default"; prints whether it opened and the frames written
    tcsnd_pc.py rec SECONDS      records from "default"; prints whether it opened and the frames read
    tcsnd_pc.py orphan KEY       makes shared memory with that key (mode 0600) and ends without removing it

Written with AI assistance (Claude Code).
"""
import ctypes
import ctypes.util
import math
import sys
import time

RATE = 48000
S16_LE, RW_INTERLEAVED = 2, 3
PLAYBACK, CAPTURE = 0, 1


def pcm(stream, seconds):
    lib = ctypes.CDLL('libasound.so.2')
    lib.snd_strerror.restype = ctypes.c_char_p
    handle = ctypes.c_void_p()
    rc = lib.snd_pcm_open(ctypes.byref(handle), b'default', stream, 0)
    if rc < 0:
        print(f'open default: FAILED {lib.snd_strerror(rc).decode()}')
        return 1
    rc = lib.snd_pcm_set_params(handle, S16_LE, RW_INTERLEAVED, 1, RATE, 1, 500000)
    if rc < 0:
        print(f'open default: ok; parameters FAILED {lib.snd_strerror(rc).decode()}')
        return 1
    chunk = RATE // 10
    buf = (ctypes.c_int16 * chunk)()
    if stream == PLAYBACK:
        for i in range(chunk):
            buf[i] = int(6000 * math.sin(2 * math.pi * 440 * i / RATE))
    done, end = 0, time.time() + seconds
    while time.time() < end:
        n = (lib.snd_pcm_writei if stream == PLAYBACK else lib.snd_pcm_readi)(handle, buf, chunk)
        if n < 0:
            n = lib.snd_pcm_recover(handle, n, 1)
            if n < 0:
                print(f'open default: ok; {"write" if stream == PLAYBACK else "read"} FAILED '
                      f'{lib.snd_strerror(n).decode()} after {done} frames')
                return 1
            continue
        done += n
    lib.snd_pcm_close(handle)
    print(f'open default: ok; {done} frames {"written" if stream == PLAYBACK else "read"} in {seconds} s')
    return 0


def orphan(key):
    libc = ctypes.CDLL(ctypes.util.find_library('c') or 'libc.so.6', use_errno=True)
    ident = libc.shmget(key, 4096, 0o1000 | 0o600)     # IPC_CREAT, mode 0600
    if ident < 0:
        print(f'shmget {key}: FAILED errno {ctypes.get_errno()}')
        return 1
    print(f'shared memory {key} made (id {ident}), left behind')
    return 0


def main(argv):
    if len(argv) == 3 and argv[1] in ('play', 'rec'):
        return pcm(PLAYBACK if argv[1] == 'play' else CAPTURE, float(argv[2]))
    if len(argv) == 3 and argv[1] == 'orphan':
        return orphan(int(argv[2]))
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))

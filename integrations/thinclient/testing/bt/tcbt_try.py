#!/usr/bin/env python3
"""TEST ONLY: a site's passkey prompt and the PC's Bluetooth, in one virtual PC kept on (the P415 review question:
what the browser says and shows with no adapter, a virtual adapter, an adapter switched off).

A thin layer over the kept-on PC driver tcend_try.py (and tcend_pc.py, tcbrowser_pc.py inside the PC), which this
branch does not carry: --tools names a testing folder that has them (an export of the branch that brought them), as
the sound run does (testing/sound/tcsound_try.py). This branch's tcpc.py and tclib.py are used. btpc.sh and the
virtual controller (BlueZ's btvirt, from Debian's bluez-test-tools of the image's own BlueZ version, given by
--btvirt) go into the PC with the other helpers (in the PC: /run/tc-test/bt), in the PC's memory only.

    tcbt_try.py --tools DIR --btvirt FILE [--box NAME] [--pc-mem MB] --config tc.conf --work DIR up|sh|pc|shot|keys|down ...
    tcbt_try.py ... ocr LABEL      a screenshot (DIR/shots/bt-LABEL.png) and its reading (bt-LABEL.txt beside it)

bt-run.sh runs the cases with it. Written with AI assistance (Claude Code).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTING = os.path.dirname(HERE)


def take(argv, flag, default=None):
    if flag not in argv:
        return argv, default
    i = argv.index(flag)
    return argv[:i] + argv[i + 2:], argv[i + 1]


def main(argv):
    argv, tools = take(argv, '--tools')
    argv, btvirt = take(argv, '--btvirt')
    argv, box = take(argv, '--box', 'tcd-bt-try')
    argv, pc_mem = take(argv, '--pc-mem')
    if not tools or not btvirt:
        print(__doc__, file=sys.stderr)
        return 2
    tools = os.path.abspath(tools)
    if not os.path.exists(os.path.join(tools, 'tcend_try.py')):
        print(f'no tcend_try.py in {tools}', file=sys.stderr)
        return 2
    if not os.path.isfile(btvirt):
        print(f'no virtual controller program at {btvirt}', file=sys.stderr)
        return 2
    sys.path[:0] = [TESTING, tools]       # this branch's tcpc and tclib first; the driver from the tools
    import tcpc
    base = tcpc.Box

    class Box(base):
        def __init__(self, _name, *args, **kwargs):
            super().__init__(box, *args, **kwargs)
    tcpc.Box = Box
    import tclib
    import tcend_try
    tcend_try.NAME = 'bt'
    if pc_mem:
        tcend_try.MEMORY_MB = int(pc_mem)     # the virtual PC's memory (the driver's default 3072 MB otherwise)
    tcend_try.FILES = tuple(tcend_try.FILES) + ((os.path.join(HERE, 'btpc.sh'), 'bt/btpc.sh'),
                                                (os.path.abspath(btvirt), 'bt/btvirt'))
    if len(argv) >= 2 and 'ocr' in argv:
        i = argv.index('ocr')
        conf = argv[argv.index('--config') + 1]
        work = os.path.abspath(argv[argv.index('--work') + 1])
        _box, p, _st = tcend_try.pc_of(tclib.load_config(conf), work)
        text = p.read_screen(argv[i + 1])
        print(p.path('shots', f'bt-{argv[i + 1]}.png'))
        print(text)
        return 0
    return tcend_try.main(argv)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""TEST ONLY: the shared sound's cases in one virtual PC kept on (docs/guides/thin-clients.md, "The shared sound").
A thin layer over the kept-on PC driver tcend_try.py (and tcend_pc.py, tcbrowser_pc.py inside the PC), which this
branch does not carry yet: --tools names a testing folder that has them (a checkout of the branch that brought them).
This branch's tcpc.py and tclib.py are used (the PC gets an emulated sound card: tcpc.PC.sound), and sndpc.sh plus this
branch's sound files go into the PC with the other helpers (in the PC: /run/tc-test/snd).

    tcsound_try.py --tools DIR [--box NAME] --config tc.conf --work DIR up|sh|pc|shot|down ...   (as tcend_try.py)

sound-run.sh runs the cases with it. Written with AI assistance (Claude Code).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTING = os.path.dirname(HERE)
ROOTFS = os.path.join(os.path.dirname(TESTING), 'rootfs')
# this branch's files for "sndpc.sh install" (laid over the image's in the PC's memory), and what the gate compares
SOUND_ROOTFS = ('etc/alsa/conf.d/60-thinclient-shared.conf', 'usr/local/lib/thinclient/tcsound.py',
                'usr/local/sbin/thinclient-sound', 'etc/systemd/system/thinclient-sound.service',
                'etc/systemd/system/thinclient-kiosk.service', 'usr/local/sbin/thinclient-profile-ctl')


def sound_files():
    files = [(os.path.join(HERE, 'sndpc.sh'), 'snd/sndpc.sh'), (os.path.join(HERE, 'tcsnd_pc.py'), 'snd/tcsnd_pc.py')]
    files += [(os.path.join(ROOTFS, rel), 'snd/' + os.path.basename(rel)) for rel in SOUND_ROOTFS]
    return tuple(files)


def main(argv):
    if '--tools' not in argv:
        print(__doc__, file=sys.stderr)
        return 2
    i = argv.index('--tools')
    tools = os.path.abspath(argv[i + 1])
    argv = argv[:i] + argv[i + 2:]
    box = 'tcd-snd-try'
    if '--box' in argv:
        i = argv.index('--box')
        box = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if not os.path.exists(os.path.join(tools, 'tcend_try.py')):
        print(f'no tcend_try.py in {tools}', file=sys.stderr)
        return 2
    sys.path[:0] = [TESTING, tools]       # this branch's tcpc and tclib first; the driver from the tools
    import tcpc
    tcpc.PC.sound = True
    base = tcpc.Box

    class Box(base):
        def __init__(self, _name, *args, **kwargs):
            super().__init__(box, *args, **kwargs)
    tcpc.Box = Box
    import tcend_try
    tcend_try.NAME = 'snd'
    tcend_try.FILES = tuple(tcend_try.FILES) + sound_files()
    return tcend_try.main(argv)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

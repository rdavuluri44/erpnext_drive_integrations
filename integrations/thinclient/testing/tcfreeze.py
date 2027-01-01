#!/usr/bin/env python3
"""The freeze case of the thin-client round (28 December 2026): a look for the screen that stops taking clicks and keys
while the mouse still moves (once in Personal after a long time without input, once in Work while two documents
opened), on one virtual PC started from the test stick. Not part of the full round: it is run by name
(`tc-round.sh run VERSION_DIR freeze`) while the cause is looked for.

The case starts the PC, lays on the browser case's stand-in (tcbrowser_pc.py) and this case's own helper
(tcfreeze_pc.py: the ERP's answers Personal needs, DevTools in the personal browser, state and process snapshots),
writes "freeze setup", and then takes commands, so a person or an agent can drive the PC step by step for up to
TC_FREEZE_MINUTES (default 38; the virtual-PC lock is held at most about 40 minutes at a time):

    RUN_FOLDER/freeze/cmd/NNN.cmd     one command per line; read in name order, each file once
    RUN_FOLDER/freeze/out/NNN.out     what each command gave (and freeze.log, everything in order)

Commands:
    sh SHELL...            a command on the PC's test shell (root)
    tcf ARGS...            the in-PC helper (tcfreeze_pc.py ARGS)
    tcb ARGS...            the browser case's in-PC helper (tcbrowser_pc.py ARGS)
    keys STEP...           keys through QMP (tcpc.key_events: tap:a down:ctrl up:ctrl sleep:0.5)
    click XF YF            a left click at a place of the screen (fractions of width and height)
    move XF YF             the pointer to a place, no click
    shot LABEL [HEAD]      a screenshot (shots/freeze-LABEL.png); HEAD 1: the second monitor (TC_FREEZE_HEADS=2)
    series SECONDS EVERY LABEL SHELL...
                           SHELL started on the PC's test shell in the background, then every EVERY s for SECONDS a
                           quick picture of every monitor (PPM, kept in shots/): per picture the seconds since the
                           start and, in its top right corner, how many pixels have the red of Personal's End
                           (tcpersonal-end RED, #c62828) and how many the box stand-in's blue (#ccddee)
    ocr LABEL              a screenshot and its reading
    work                   the Desk's own address in the kiosk window before any case: the start page's Work is
                           clicked when its choice shows (a box open on the start page is closed with Esc first);
                           "work: the Desk is loaded" or "work: FAIL ..."; after a FAIL the rest of that file is
                           not run (a case on the start page tells nothing about the Desk)
    push TARGZ             a tar.gz on the build machine unpacked into the PC's test folder (product files under
                           test, laid over the image with "sh cp -a"; the PC's root is in its memory, gone at power off)
    sleep SECONDS
    watch SECONDS EVERY    "tcf state" and "tcf procs" every EVERY seconds for SECONDS (no input meanwhile)
    quit                   power off and end the case

Written with AI assistance (Claude Code).
"""
import base64
import io
import os

import shutil
import tarfile
import tempfile
import time

import tcbrowser
import tclib
from tclib import FAIL, LOOK, PASS

HERE = os.path.dirname(os.path.abspath(__file__))
PC_HELPER = os.path.join(HERE, 'tcfreeze_pc.py')
SIGNIN_HOST = 'signin.tcdesk.example'   # the lock's sign-in stand-in; the same name in tcfreeze_pc.py
IN_PC = tcbrowser.IN_PC
TCF = f'python3 {IN_PC}/tcf.py'
MEMORY_MB = int(os.environ.get('TC_FREEZE_MEMORY_MB') or 3072)
MINUTES = int(os.environ.get('TC_FREEZE_MINUTES') or 38)
HEADS = int(os.environ.get('TC_FREEZE_HEADS') or 1)     # 2: two monitors (virtio-vga with two outputs, tcpc.PC.heads)
SCREEN_OFF_MIN = int(os.environ.get('TC_FREEZE_SCREEN_OFF_MIN') or 3)


def bundle(cert_dir):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tar:
        tar.add(tcbrowser.PC_HELPER, 'tcb.py')
        tar.add(PC_HELPER, 'tcf.py')
        tar.add(os.path.join(cert_dir, 'cert.pem'), 'cert.pem')
        tar.add(os.path.join(cert_dir, 'key.pem'), 'key.pem')
    return base64.b64encode(buf.getvalue()).decode()


def move(p, xf, yf):
    p.qmp([{'execute': 'input-send-event', 'arguments': {'events': [
        {'type': 'abs', 'data': {'axis': 'x', 'value': int(max(0.0, min(1.0, xf)) * 32767)}},
        {'type': 'abs', 'data': {'axis': 'y', 'value': int(max(0.0, min(1.0, yf)) * 32767)}}]}}])


# No "!" in it: the test shell is an interactive bash, where "!b" inside double quotes is history expansion ("event
# not found") and the command never runs (the virtual PC, 29 December 2026: eight Work steps in a row did nothing).
WORK_CLICK = ("(() => { const b = document.getElementById('work'); if (b === null) return 'no button'; b.click(); "
              "return 'clicked'; })()")
WORK_SECONDS = 180


def frame(p, label, head):
    """A quick picture of one monitor (QEMU's screendump as PPM): (width, height, RGB bytes), or None."""
    name = f'{p.name}-{label}.ppm'
    path = p.path('shots', name)
    with __import__('contextlib').suppress(FileNotFoundError):
        os.unlink(path)
    p.hmp(f'screendump /w/shots/{name} video0 {head}' if HEADS > 1 else f'screendump /w/shots/{name}')
    for _ in range(100):
        try:
            with open(path, 'rb') as f:
                data = f.read()
            magic, size, _depth, rest = data.split(b'\n', 3)
            w, h = (int(v) for v in size.split())
            if magic == b'P6' and len(rest) >= w * h * 3:
                return w, h, rest
        except (OSError, ValueError):
            pass
        time.sleep(0.03)
    return None


def corner_counts(fr):
    """In the top right corner (480 x 64 pixels): pixels with End's red, and with the box stand-in's blue."""
    w, h, rgb = fr
    red = blue = 0
    for y in range(0, min(h, 64), 2):
        for x in range(max(0, w - 480), w, 2):
            i = (y * w + x) * 3
            r, g, b = rgb[i], rgb[i + 1], rgb[i + 2]
            if abs(r - 0xc6) <= 28 and abs(g - 0x28) <= 28 and abs(b - 0x28) <= 28:
                red += 1
            elif abs(r - 0xcc) <= 10 and abs(g - 0xdd) <= 10 and abs(b - 0xee) <= 10:
                blue += 1
    return red, blue


def series(p, rest):
    secs, every, label, command = rest.split(' ', 3)
    secs, every = float(secs), float(every)
    # in braces: p.sh adds "; printf ..." after the command, and "&;" is a syntax error, so nothing ran (live run B,
    # 31 December 2026: no series file, no mark, the lock never asked)
    p.sh(f'{{ ( {command} ) > /run/tc-test/series-{label}.txt 2>&1 & }}', 30)
    start, lines, n = time.monotonic(), [], 0
    while time.monotonic() - start < secs:
        t = time.monotonic() - start
        for head in range(HEADS):
            fr = frame(p, f'{label}-{n:03d}-h{head}', head)
            red, blue = corner_counts(fr) if fr else (None, None)
            lines.append(f'{label} t={t:5.2f} head={head} end_red={red} blue={blue}')
        n += 1
        time.sleep(max(0.0, every - (time.monotonic() - start - t)))
    lines.append(p.sh(f'cat /run/tc-test/series-{label}.txt', 30))
    return '\n'.join(lines)


def kiosk_targets(p):
    return p.sh(f'{tcbrowser.TCB} targets {tcbrowser.KIOSK_PORT}', 30)


def work(p, desk_host, seconds=WORK_SECONDS):
    """The Desk's own address loaded in the kiosk window (checked, not assumed: after a kiosk restart the window can
    stay on the start page's Work or Personal choice, and a case run there says nothing about the Desk)."""
    desk = f'"url": "https://{desk_host}/'
    p.sh(f'{tcbrowser.WEB_CTL} call desk', 30)        # the Desk's window in front, so Esc and the click reach it
    end, tried = time.monotonic() + seconds, []
    while time.monotonic() < end:
        got = kiosk_targets(p)
        if desk in got:
            return 'work: the Desk is loaded' + (f' (after: {", ".join(tried)})' if tried else '')
        if 'start.html' in got:
            answer = p.sh(f"{tcbrowser.TCB} eval {tcbrowser.KIOSK_PORT} start.html \"{WORK_CLICK}\"", 30)
            if 'TimeoutError' in answer:            # a box stops the start page: closed first
                p.key_events(['tap:esc'])
                tried.append('Esc for a box')
            elif '"clicked"' in answer:
                tried.append('Work clicked')
            else:
                tried.append('no click: ' + tclib.one_line(answer)[:80])
        time.sleep(3)
    return f'work: FAIL: the Desk did not load in {seconds} s (tried: {", ".join(tried) or "nothing"}); ' \
           f'kiosk: {tclib.one_line(kiosk_targets(p))[:200]}'


def one(p, line, log, desk_host=''):
    """One command; its output as text."""
    word, _, rest = line.strip().partition(' ')
    if word == 'sh':
        return p.sh(rest, 300)
    if word == 'tcf':
        return p.sh(f'{TCF} {rest}', 300)
    if word == 'tcb':
        return p.sh(f'{tcbrowser.TCB} {rest}', 300)
    if word == 'keys':
        p.key_events(rest.split())
        return 'keys sent'
    if word == 'click':
        xf, yf = (float(x) for x in rest.split())
        p.click_at(xf, yf)
        return 'clicked'
    if word == 'move':
        xf, yf = (float(x) for x in rest.split())
        move(p, xf, yf)
        return 'moved'
    if word == 'shot':
        label, _, head = (rest or 'x').partition(' ')
        return p.shot(label, int(head) if head.strip() else None)
    if word == 'series':
        return series(p, rest)
    if word == 'ocr':
        return p.read_screen(rest or 'x')
    if word == 'work':
        return work(p, desk_host)
    if word == 'push':
        with open(rest.strip(), 'rb') as f:
            tcbrowser.push(p, base64.b64encode(f.read()).decode())
        return 'pushed'
    if word == 'sleep':
        time.sleep(float(rest or 1))
        return 'slept'
    if word == 'watch':
        secs, every = (float(x) for x in (rest.split() + ['30'])[:2])
        end, parts = time.monotonic() + secs, []
        while time.monotonic() < end:
            parts.append(time.strftime('%H:%M:%S ') + p.sh(f'{TCF} state', 60))
            parts.append(p.sh(f'{TCF} procs', 60))
            log('\n'.join(parts[-2:]))
            time.sleep(every)
        return '\n'.join(parts)
    return f'unknown command: {word}'


def freeze(run, case, shell_line, kiosk_line):
    helper, names = tcbrowser.stand_in_names(2)
    names = names + [SIGNIN_HOST]
    p = run.pc(case, case, 'uefi', 'stick', f'{case}-disk', memory_mb=MEMORY_MB)
    p.heads = HEADS
    p.kind, p.extra_kind = 'blank', '-'
    p.make_disks()
    tmp = tempfile.mkdtemp(prefix='tcf-', dir=run.work)
    base = os.path.join(run.work, 'freeze')
    cmd_dir, out_dir = os.path.join(base, 'cmd'), os.path.join(base, 'out')
    os.makedirs(cmd_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)
    os.chmod(cmd_dir, 0o777)        # the agent's ssh user drops command files here (the run folder is root's)
    log_path = os.path.join(base, 'freeze.log')
    started = time.monotonic()

    def log(text):
        with open(log_path, 'a') as f:
            f.write(f'[{time.strftime("%H:%M:%S")}] {text}\n')
    p.start()
    try:
        if not (p.wait(shell_line, 300) and p.wait(kiosk_line, 180)):
            run.result(f'{case} setup', FAIL, 'the PC did not reach the test shell and the kiosk in time')
            return
        tcbrowser.make_cert(tmp, names)
        tcbrowser.push(p, bundle(tmp))
        got = p.sh(f'{TCF} setup {SCREEN_OFF_MIN}', 180)
        log('setup: ' + got)
        ok = tclib.wait_for(lambda: 'up' in p.sh('systemctl is-active --quiet thinclient-kiosk && '
                                                 'test -S /run/thinclient-sway/ipc.sock && echo up', 30), 90, 3)
        run.result(f'{case} setup', PASS if ok and "'setup': 'ok'" in got.replace('"', "'") else LOOK,
                   f'stand-in and helper: {tclib.one_line(got)[-200:]}; commands in {cmd_dir}')
        done = set()
        while time.monotonic() - started < MINUTES * 60:
            todo = sorted(n for n in os.listdir(cmd_dir) if n.endswith('.cmd') and n not in done)
            if not todo:
                time.sleep(2)
                continue
            name = todo[0]
            done.add(name)
            with open(os.path.join(cmd_dir, name)) as f:
                lines = [ln for ln in f.read().splitlines() if ln.strip()]
            outs = []
            for line in lines:
                if line.strip() == 'quit':
                    log('quit')
                    return
                log('> ' + line)
                try:
                    got = one(p, line, log, helper.DESK_HOST)
                except Exception as exc:   # noqa: BLE001 - a command's trouble never ends the case
                    got = f'error: {type(exc).__name__}: {exc}'
                log(got)
                outs.append(f'> {line}\n{got}')
                if got.startswith('work: FAIL'):
                    log(f'{name}: the rest of this file is not run')
                    outs.append('(the rest of this file is not run)')
                    break
            with open(os.path.join(out_dir, name[:-4] + '.out'), 'w') as f:
                f.write('\n'.join(outs) + '\n')
        log(f'{MINUTES} minutes are up')
    finally:
        try:
            p.sh('journalctl -b --no-pager -o short-precise > /run/tc-test/journal.txt; echo ok', 60)
            text = p.sh('cat /run/tc-test/journal.txt | tail -n 4000', 120)
            with open(os.path.join(base, 'journal-tail.txt'), 'w') as f:
                f.write(text)
        except Exception as exc:   # noqa: BLE001
            log(f'journal not saved: {exc}')
        p.off()
        shutil.rmtree(tmp, ignore_errors=True)
        run.result(f'{case} end', PASS, f'log {log_path}; journal {base}/journal-tail.txt; '
                                        f'{round((time.monotonic() - started) / 60)} min')




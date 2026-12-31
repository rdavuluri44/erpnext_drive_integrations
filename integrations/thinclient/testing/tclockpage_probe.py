#!/usr/bin/env python3
"""TEST ONLY (in the virtual PC, as root): the lock page's keys, counted. The pinned Chromium, headless and on its own
(not the lock's window), opens a copy of the lock page from PAGE_DIR with an https sign-in address that goes nowhere,
through Chromium's remote-debugging pipe. Every press of Unlock is one click event on the button, counted by a listener
put in for the probe, which also keeps the page from leaving (first turn, 31 December 2026: counting the navigations
through Chromium's request interception caught none). Each situation starts from a fresh load of the page. Prints one JSON object.
Nothing reaches the network (the address is .invalid and refused before any request).
    tclockpage_probe.py PAGE_DIR
Written with AI assistance (Claude Code)."""
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

SIGNIN = 'https://signin.invalid/flow/'
ENTER = {'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13, 'nativeVirtualKeyCode': 13}


class Pipe:
    """Chromium's --remote-debugging-pipe: JSON messages ending in NUL, ours on its fd 3, its own on fd 4."""

    def __init__(self, page_dir):
        self.profile = tempfile.mkdtemp(prefix='tc-probe-', dir='/run/tc-test')
        to_r, self.to_w = os.pipe()
        self.from_r, from_w = os.pipe()

        def fds():
            os.dup2(to_r, 3)
            os.dup2(from_w, 4)
        binary = shutil.which('chromium') or '/usr/lib/chromium/chromium'
        self.proc = subprocess.Popen(
            [binary, '--headless=new', '--no-sandbox', '--remote-debugging-pipe', f'--user-data-dir={self.profile}',
             '--no-first-run', '--window-size=1024,768', 'about:blank'],
            # 3 and 4 kept open in the child too: the closing of other descriptors comes after preexec_fn
            preexec_fn=fds, pass_fds=(3, 4, to_r, from_w), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(to_r)
        os.close(from_w)
        self.buf, self.next_id, self.events, self.session = b'', 0, [], None

    def read(self, timeout):
        end = time.monotonic() + timeout
        while b'\0' not in self.buf:
            left = end - time.monotonic()
            if left <= 0 or not select.select([self.from_r], [], [], left)[0]:
                return None
            chunk = os.read(self.from_r, 65536)
            if not chunk:
                return None
            self.buf += chunk
        msg, self.buf = self.buf.split(b'\0', 1)
        return json.loads(msg)

    def call(self, method, params=None, session=True, timeout=20):
        self.next_id += 1
        msg = {'id': self.next_id, 'method': method, 'params': params or {}}
        if session and self.session:
            msg['sessionId'] = self.session
        os.write(self.to_w, json.dumps(msg).encode() + b'\0')
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            got = self.read(end - time.monotonic())
            if got is None:
                break
            if got.get('id') == self.next_id:
                if 'error' in got:
                    raise RuntimeError(f"{method}: {got['error']}")
                return got.get('result') or {}
            self.events.append(got)
        raise RuntimeError(f'{method}: no answer')

    def pump(self, seconds):
        """Events for `seconds`; each caught navigation to the sign-in address counted and refused."""
        count, end = 0, time.monotonic() + seconds
        pending, self.events = self.events, []
        while True:
            for ev in pending:
                if ev.get('method') == 'Fetch.requestPaused':
                    count += 1
                    self.call('Fetch.failRequest', {'requestId': ev['params']['requestId'], 'errorReason': 'Aborted'})
            left = end - time.monotonic()
            if left <= 0:
                return count
            got = self.read(left)
            pending = [got] if got else []
            pending += self.events
            self.events = []

    def close(self):
        self.proc.kill()
        self.proc.wait()
        shutil.rmtree(self.profile, ignore_errors=True)


def main():
    page_dir = sys.argv[1]
    url = 'file://' + os.path.join(page_dir, 'lock.html') + '#' + urllib.parse.urlencode(
        {'t': 'Locked.', 'b': 'Unlock', 'u': SIGNIN, 'f': 'Failed.'})
    p = Pipe(page_dir)
    result = {'page': page_dir}
    try:
        target = p.call('Target.createTarget', {'url': 'about:blank'}, session=False)['targetId']
        p.session = p.call('Target.attachToTarget', {'targetId': target, 'flatten': True}, session=False)['sessionId']
        p.call('Fetch.enable', {'patterns': [{'urlPattern': SIGNIN + '*'}]})
        p.call('Page.enable')

        def fresh():
            p.call('Page.navigate', {'url': 'about:blank'})
            p.pump(0.5)
            p.call('Page.navigate', {'url': url})
            p.pump(1.5)
            p.call('Runtime.evaluate', {'expression': "window.__tcn = 0; document.getElementById('unlock')"
                                        ".addEventListener('click', (e) => { window.__tcn++; e.preventDefault(); }, "
                                        "true); 1", 'returnByValue': True})

        def presses():
            return p.call('Runtime.evaluate', {'expression': 'window.__tcn', 'returnByValue': True})['result'].get(
                'value')

        def on_button():
            return p.call('Runtime.evaluate', {'expression': "document.activeElement === document.getElementById("
                                               "'unlock')", 'returnByValue': True})['result'].get('value')

        def key(down=True, repeat=False, which=ENTER, text='\r'):
            params = dict(which, type='keyDown' if down else 'keyUp', autoRepeat=repeat)
            if down and text:
                params.update(text=text, unmodifiedText=text)
            p.call('Input.dispatchKeyEvent', params)

        def click_beside():
            for kind in ('mousePressed', 'mouseReleased'):
                p.call('Input.dispatchMouseEvent', {'type': kind, 'x': 1010, 'y': 8, 'button': 'left', 'clickCount': 1})

        def held(n=8):
            key(True, False)
            for _ in range(n):
                time.sleep(0.04)
                key(True, True)
            key(False)

        def case(name, steps):
            fresh()
            focus_before = on_button()
            steps()
            p.pump(1.0)
            result[name] = {'presses': presses(), 'focus at the start': focus_before, 'focus at the end': on_button()}

        case('Enter on the button', lambda: (key(), key(False)))
        case('click beside, then Enter', lambda: (click_beside(), key(), key(False)))
        case('Enter held down', held)
        case('click beside, then Enter held down', lambda: (click_beside(), held()))
        case('click beside, then Tab, a, Space, Escape', lambda: (
            click_beside(),
            key(which={'key': 'Tab', 'code': 'Tab', 'windowsVirtualKeyCode': 9}, text=''),
            key(False, which={'key': 'Tab', 'code': 'Tab', 'windowsVirtualKeyCode': 9}),
            key(which={'key': 'a', 'code': 'KeyA', 'windowsVirtualKeyCode': 65}, text='a'),
            key(False, which={'key': 'a', 'code': 'KeyA', 'windowsVirtualKeyCode': 65}),
            key(which={'key': ' ', 'code': 'Space', 'windowsVirtualKeyCode': 32}, text=' '),
            key(False, which={'key': ' ', 'code': 'Space', 'windowsVirtualKeyCode': 32}),
            key(which={'key': 'Escape', 'code': 'Escape', 'windowsVirtualKeyCode': 27}, text=''),
            key(False, which={'key': 'Escape', 'code': 'Escape', 'windowsVirtualKeyCode': 27})))
        case('Tab on the button', lambda: (
            key(which={'key': 'Tab', 'code': 'Tab', 'windowsVirtualKeyCode': 9}, text=''),
            key(False, which={'key': 'Tab', 'code': 'Tab', 'windowsVirtualKeyCode': 9})))
        result['page still the lock page'] = p.call('Runtime.evaluate', {
            'expression': 'location.href', 'returnByValue': True})['result'].get('value', '').startswith('file://')
    except Exception as e:      # noqa: BLE001 - reported, the case grades it
        result['error'] = str(e)[:300]
    finally:
        p.close()
    print(json.dumps(result))


if __name__ == '__main__':
    main()

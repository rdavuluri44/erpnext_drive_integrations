"""The helper's viewer in the Desk (P198, P347): noVNC as its publisher released it, and our wrapper around it.
A real browser against the real relay is integrations/support-relay (TestInABrowser, on GitHub)."""
import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLACE = ROOT / 'erpnext_drive_integrations' / 'public' / 'support_help'
# The files of @novnc/novnc 1.7.0 that we ship (npm; the archive's SHA-512 was checked, 26 December 2026)
NOVNC = 'dbbf3b953855805522e9801d3ed27d041859beb4e256fa3f1285779b1a804e46'

RFB = '''
export default class RFB {
  constructor(target, channel, options) {
    globalThis.rfb = this; this.target = target; this.channel = channel; this.options = options; this.on = {}; this.got = [];
    channel.onmessage = e => this.got.push(e.data);
  }
  addEventListener(name, fn) { this.on[name] = fn; }
  disconnect() { this.gone = (this.gone || 0) + 1; if (this.on.disconnect) this.on.disconnect({}); }
}
'''
RUN = '''
class WebSocket {
  static OPEN = 1;
  constructor(url) { this.url = url; this.readyState = 0; this.sent = []; globalThis.socket = this; }
  send(x) { this.sent.push(x); }
  close(code) { if (this.readyState === 3) return; this.readyState = 3; this.code = code; }
}
globalThis.WebSocket = WebSocket;
const {open} = await import('./viewer.js');
const out = {};
async function view() {
  globalThis.rfb = null;
  const said = [], element = {emptied: 0, replaceChildren() { this.emptied++; }};
  const v = await open('wss://desk.example.com/support-relay/x', 't', element, {onCovered: x => said.push('covered ' + x), onEnded: x => said.push('ended ' + x)});
  socket.readyState = 1; socket.onopen();
  const text = x => socket.onmessage({data: typeof x === 'string' ? x : JSON.stringify(x)});
  return {v, said, text, element, socket: globalThis.socket};
}
{
  const a = await view();
  out.first = a.socket.sent;
  a.socket.onmessage({data: 1});               // a picture that is faster than its start
  out.early = !!globalThis.rfb;
  a.text({ok: true}); a.text({ok: true});
  a.socket.onmessage({data: 2});
  out.got = rfb.got; out.viewOnly = [rfb.viewOnly, rfb.focusOnClick, rfb.scaleViewport, rfb.resizeSession];
  a.text({covered: 'all'}); a.text({covered: '<b>'}); a.text({covered: 'part'}); a.text({x: 1});
  a.text({ended: 'ended_person'}); a.text({ended: 'lost'}); a.text({covered: 'none'}); a.socket.onclose({});
  out.said = a.said; out.after = [rfb.gone, a.socket.readyState, a.element.emptied];
}
for (const [name, act] of Object.entries({
  closed: a => { a.text({ok: true}); a.v.close(); a.v.close(); a.socket.onclose({}); },
  cut: a => { a.text({ok: true}); a.socket.onclose({}); },
  refused: a => { a.text({ended: 'not_allowed'}); },
  never: a => { a.socket.onclose({}); },
  noise: a => { a.text('x'); },
  strange: a => { a.text({ended: '<img>'}); },
  protocol: a => { a.text({ok: true}); rfb.on.securityfailure({}); },
})) { const a = await view(); act(a); out[name] = a.said; }
console.log(JSON.stringify(out));
'''


def tree(place):
    digest = hashlib.sha256()
    for path in sorted((p for p in place.rglob('*') if p.is_file()), key=lambda p: p.relative_to(place).as_posix()):
        digest.update(path.relative_to(place).as_posix().encode() + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


class Viewer(unittest.TestCase):
    def test_novnc_is_the_publishers_unchanged(self):
        self.assertEqual(tree(PLACE / 'novnc'), NOVNC, 'a new version: check its advisories and its archive, then change this')
        self.assertEqual(json.loads((PLACE / 'novnc/package.json').read_text(encoding='utf-8'))['version'], '1.7.0')
        listed = {p['name']: p for p in json.loads((ROOT / 'docs/open-source.json').read_text(encoding='utf-8'))['projects']}['noVNC']
        self.assertEqual(listed['status'], 'adopted')
        self.assertIn('Mozilla Public License Version 2.0', (PLACE / 'novnc/docs/LICENSE.MPL-2.0').read_text(encoding='utf-8'))

    def test_nothing_comes_from_elsewhere(self):
        for path in PLACE.rglob('*.js'):
            text = path.read_text(encoding='utf-8')
            for word in ('eval(', 'new Function', 'importScripts', 'innerHTML', "from 'http", 'from "http'):
                self.assertNotIn(word, text, path.name)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_wrapper(self):
        with tempfile.TemporaryDirectory() as folder:
            place = pathlib.Path(folder)
            (place / 'novnc/core').mkdir(parents=True)
            (place / 'package.json').write_text('{"type": "module"}')
            shutil.copy(PLACE / 'viewer.js', place)
            (place / 'novnc/core/rfb.js').write_text(RFB)
            (place / 'run.js').write_text(RUN)
            done = subprocess.run(['node', 'run.js'], cwd=folder, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual(out['first'], ['{"ticket":"t"}'], 'the ticket is the first message, not in the address')
        self.assertFalse(out['early'], 'nothing starts before the relay said ok')
        self.assertEqual(out['got'], [1, 2], 'no picture is lost, in order')
        self.assertEqual(out['viewOnly'], [True, False, True, False])
        self.assertEqual(out['said'], ['covered all', 'covered part', 'ended ended_person'], 'one end, nothing after it')
        self.assertEqual(out['after'], [1, 3, 1])
        self.assertEqual(out['closed'], [], 'the helper closed it: no word about it')
        self.assertEqual(out['refused'], ['ended not_allowed'])
        for name in ('cut', 'never', 'noise', 'strange', 'protocol'):
            self.assertEqual(out[name], ['ended lost'], name)


if __name__ == '__main__':
    unittest.main()

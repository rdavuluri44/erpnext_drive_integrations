// The build machine's own part, packed only by tools/package.py --checks: a line to the check, over which it may look into the running
// app and do what no key or mouse there can (the icon beside the clock), a made-up camera, shorter waits, sites on this computer.
'use strict';
const net = require('node:net');
const electron = require('electron');

module.exports = app => {
  const e = process.env, port = Number(e.WC_CHECK_MAIN), n = name => Number(e[name]) || undefined;
  if (e.WC_FAKE_MEDIA) app.commandLine.appendSwitch('use-fake-device-for-media-stream');
  let it = null, waiting = [];
  const line = net.connect(port, '127.0.0.1');
  line.on('error', () => {});
  const say = o => line.write(JSON.stringify(o) + '\n');
  const run = async ({ id, js }) => {
    let out;
    try { out = await new Function('it', 'electron', 'require', `return (async () => (${js}))()`)(it, electron, require); } catch (x) { out = 'error: ' + (x && x.stack); }
    try { say({ id, out: out === undefined ? null : out }); } catch { say({ id, out: 'cannot be said' }); }
  };
  let kept = '';
  line.setEncoding('utf8');
  line.on('data', d => {
    kept += d;
    for (let i; (i = kept.indexOf('\n')) >= 0; kept = kept.slice(i + 1)) { const job = JSON.parse(kept.slice(0, i)); if (it) run(job); else waiting.push(job); }
  });
  say({ pid: process.pid });
  return {
    pauseWait: n('WC_PAUSE_WAIT'), holdChat: n('WC_HOLD_CHAT'),
    filter: { lookup: async () => [{ address: '127.0.0.1', family: 4 }], inside: () => false, to: n('WC_CHECK_SITES') },
    error: x => say({ error: String((x && x.stack) || x) }),
    ready: a => { it = a; for (const job of waiting) run(job); waiting = []; },
  };
};

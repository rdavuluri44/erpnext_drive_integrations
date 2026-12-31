// The Windows client: wc.exe [--autostart]. What has to be settled before the first window, then app.js.
'use strict';
const path = require('node:path');
const fs = require('node:fs');
const { app, dialog, Menu, nativeImage } = require('electron');
const core = require('./core.js');
const win = require('./win.js');
const { Faults } = require('./faults.js');

// Left in the person's environment, these would weaken the engine; none of its other processes is there yet.
for (const name of Object.keys(process.env)) if (core.weakensUs(name)) delete process.env[name];
// Only in the build machine's own copy, which no package gets (tools/package.py leaves it out and refuses it).
let checks = {};
try { checks = require('./checks.js')(app); } catch { /* it is not there */ }

const folder = path.dirname(process.execPath), bad = core.badArguments(process.argv.slice(1));

// Installed, this folder is <root>\versions\<version>; anything else is a build that was unpacked by hand.
const installed = path.basename(path.dirname(folder)).toLowerCase() === 'versions';
const root = installed ? path.dirname(path.dirname(folder)) : path.join(process.env.LOCALAPPDATA || app.getPath('temp'), 'wc'), version = installed ? path.basename(folder) : app.getVersion();
const data = path.join(root, 'data');
// Windows' own box, before any window of ours. Only "disk full" is named: Windows says it with a code of its own.
const sayNo = (name, why) => dialog.showErrorBox(name || 'wc', why && why.code === 'ENOSPC' ? 'The disk is full. Free some space.'
  : 'The program could not start. Restart the PC. If it happens again, ask your administrator.');
try { fs.mkdirSync(data, { recursive: true }); } catch (e) { sayNo('', e); process.exit(3); }
const { text, sum } = win.settings(path.join(folder, 'config.json'), 1 << 20), read = text === null ? { problem: 'missing' } : core.parseConfig(text), config = read.config || null;
const faults = new Faults({ data, version, origin: config && config.hasNode ? config.deskOrigin : '', now: Date.now, up: win.up, read: win.readWhole, write: win.writeWhole });
const log = new win.Log(data, t => faults.line(t));

function engine() {
  app.setPath('userData', path.join(data, 'browser'));      // not data\profile: that was CEF's
  app.setPath('sessionData', path.join(data, 'browser'));
  if (config && config.product) app.setAppUserModelId(config.product);
  app.setName((config && config.name) || 'wc');
  app.enableSandbox();
  Menu.setApplicationMenu(null);
  const set = (name, value) => app.commandLine.appendSwitch(name, value);
  for (const s of ['no-first-run', 'disable-background-networking', 'disable-component-update', 'disable-domain-reliability', 'disable-breakpad', 'disable-crash-reporter', 'no-pings', 'disable-field-trial-config',
    // The Desk goes on reading its counts, and a call goes on, while the window is put away.
    'disable-background-timer-throttling', 'disable-renderer-backgrounding', 'disable-backgrounding-occluded-windows']) set(s);
  set('disable-features', 'HardwareMediaKeyHandling,DocumentPictureInPictureAPI,WebBluetooth');
  set('lang', 'en-US');
  if (!config) return;
  // The Desk and Chat each get a page process of their own. Without this, sites under one domain share one, and what takes over
  // Chat's page would be in the Desk's.
  set('isolate-origins', [config.deskOrigin, config.chat_site].filter(Boolean).join(','));
  if (config.hostNames.length) set('host-resolver-rules', core.resolverRules(config.hostNames));
}

// Exit codes: 0 ended or handed over to the one that runs, 3 the engine did not start, 4 a start argument that is not ours.
if (bad.length) {
  log.write('start: refused, a start argument that is not ours');
  app.exit(4);
} else {
  engine();
  const autostart = process.argv.includes('--autostart');
  // One window for each Windows user: a second start brings the first one to the front.
  if (!app.requestSingleInstanceLock()) app.exit(0);
  else start(autostart);
}

function start(autostart) {
  faults.starts(win.lastOf(log.file, 256 * 1024));
  const cannot = why => {
    log.write('engine: did not start, ' + String((why && why.code) || (why && why.name) || 'unknown'));
    faults.happened('start_failed', 'start');      // the next start sends it
    faults.ends();
    sayNo(config && config.name, why);
    app.exit(3);
  };
  let up = null;
  process.on('uncaughtException', e => { if (checks.error) checks.error(e); if (!up) cannot(e); else log.write(`program: an error, ${e && e.name} ${String((e && e.stack) || '').split('\n').slice(1, 3).map(x => x.trim().replace(/\(?.*[\\/]([^\\/]+\.js:\d+).*$/, '$1')).join(' ')}`); });
  process.on('unhandledRejection', e => { if (checks.error) checks.error(e); log.write('program: a promise failed, ' + String(e && e.name)); });
  const left = win.marked(data), holds = win.clearLeft(data, t => log.write(t));
  const kept = core.pauseTry.read(win.readWhole(path.join(data, 'pause.json'), 4096) || '');
  // After an update that the app started by itself (paused) the window is as it was before.
  const away = autostart || (!!kept && core.pauseTry.startsAway(kept, Math.floor(Date.now() / 1000)));
  log.write(`start: ${version}${config ? '' : ', settings ' + read.problem}`);
  log.write(win.thisSystem(version, sum));
  app.on('window-all-closed', () => {});
  app.on('second-instance', (e, args) => { if (up && !args.includes('--autostart')) up.bring(); });
  app.on('before-quit', e => { if (up && !up.state.ending) { e.preventDefault(); up.end(); } });
  app.on('web-contents-created', (e, wc) => {
    wc.on('will-attach-webview', x => x.preventDefault());
    wc.on('unresponsive', () => faults.slow(up ? up.partOf(wc) : 'start'));
    wc.on('responsive', () => log.write('page: answers again'));
  });
  app.on('render-process-gone', (e, wc, why) => faults.gone(up ? up.partOf(wc) : 'start', why.reason));
  app.on('child-process-gone', (e, why) => {
    if (why.reason !== 'clean-exit') log.write(`${why.type === 'GPU' ? 'graphics' : 'helper'}: ended by itself, ${Math.abs(why.exitCode | 0)}`);
    faults.helper(why.type, why.reason);
  });
  app.whenReady().then(async () => {
    const { App } = require('./app.js');
    const it = new App({ config, root, version, folder, pages: path.join(folder, 'pages'), away, checks, faults, holds, stuck: left && holds });
    it.icon = await app.getFileIcon(process.execPath, { size: 'normal' }).catch(() => nativeImage.createEmpty());
    await it.run();
    up = it;
    faults.isUp();
    if (checks.ready) checks.ready(it);
  }).catch(cannot);
}

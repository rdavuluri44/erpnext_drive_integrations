// What only Windows can say or do, through its own programs, and the log. Without Electron.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { spawn, execFile } = require('node:child_process');
const { weakensUs } = require('./core.js');

const SYSTEM = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32');
const up = () => os.uptime() * 1000;      // milliseconds since Windows started, sleep included
const cleanEnv = () => Object.fromEntries(Object.entries(process.env).filter(([k]) => !weakensUs(k)));

// data\app.log, 1 MB and the one before it. Never a secret, a host, a path or a person: the callers use fixed words.
class Log {
  static MOST = 1 << 20;
  constructor(folder) { this.file = path.join(folder, 'app.log'); }
  write(text) {
    const two = n => String(n).padStart(2, '0'), d = new Date();
    const line = `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())} ${String(text).replace(/[\0-\x1F\x7F]/g, ' ').slice(0, 500)}\r\n`;
    try {
      if (fs.existsSync(this.file) && fs.statSync(this.file).size > Log.MOST) { fs.rmSync(this.file + '.1', { force: true }); fs.renameSync(this.file, this.file + '.1'); }
      fs.appendFileSync(this.file, line);
    } catch { /* the program goes on without a log */ }
  }
}

// A small file as text, or null: missing, or longer than it can rightly be.
function readWhole(file, most) {
  try { if (fs.statSync(file).size > most) return null; return fs.readFileSync(file, 'utf8'); } catch { return null; }
}
// Never half of it: the new file takes the old one's place in one step.
function writeWhole(file, text) {
  try { fs.writeFileSync(file + '.new', text); fs.renameSync(file + '.new', file); return true; } catch { return false; }
}

// A program of ours without a window. done(code) once; -1 when it did not start. It lives on when we end: the updater waits for that.
function runQuietly(program, args, done) {
  let over = false;
  const end = code => { if (!over) { over = true; done(code); } };
  try {
    const p = spawn(program, args, { cwd: path.dirname(program), env: cleanEnv(), windowsHide: true, detached: true, stdio: 'ignore' });
    p.on('error', () => end(-1));
    p.on('exit', code => end(code === null ? -1 : code));
    p.unref();
  } catch { end(-1); }
}

// 'on', 'off', 'none' (no Bluetooth in this PC) or 'unknown' (Windows does not say: then nothing is shown).
const RADIO = `$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime]
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object{$_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation\`1'})[0]
$t=$as.MakeGenericMethod([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]).Invoke($null,@([Windows.Devices.Radios.Radio]::GetRadiosAsync()))
if(-not $t.Wait(5000)){exit 1}
$b=@($t.Result|Where-Object{$_.Kind -eq 'Bluetooth'})
if(-not $b.Count){'none'}elseif(@($b|Where-Object{$_.State -eq 'On'}).Count){'on'}else{'off'}`;
const bluetooth = () => new Promise(done => {
  execFile(path.join(SYSTEM, 'WindowsPowerShell', 'v1.0', 'powershell.exe'), ['-NoProfile', '-NonInteractive', '-Command', RADIO], { windowsHide: true, timeout: 15000, env: cleanEnv() },
    (error, out) => { const said = String(out || '').trim(); done(!error && ['on', 'off', 'none'].includes(said) ? said : 'unknown'); });
});

// Asks Windows to lock. Whether it did, Windows says by its own event (see app.js).
const lock = () => runQuietly(path.join(SYSTEM, 'rundll32.exe'), ['user32.dll,LockWorkStation'], () => {});

const today = () => { const d = new Date(), two = n => String(n).padStart(2, '0'); return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`; };

// The mark "nobody's data is wanted here": made at a sign-out, gone once somebody is in the Desk again. A start that finds it deletes what the engine
// kept for our sites, before the engine opens it: also what a sign-out had no time for. Returns whether something of a person may still be there.
const markOf = data => path.join(data, 'signed-out');
const markOut = data => {
  // On the disk before anything goes on: the PC may be switched off right after.
  try { const f = fs.openSync(markOf(data), 'w'); try { fs.writeSync(f, '1'); fs.fsyncSync(f); } finally { fs.closeSync(f); } return true; } catch { return false; }
};
const markIn = data => { try { fs.rmSync(markOf(data), { force: true }); } catch { /* then the next start begins with a sign-in */ } };
function clearLeft(data, log = () => {}) {
  const kept = path.join(data, 'browser', 'Partitions', 'desk'), remove = d => { try { fs.rmSync(d, { recursive: true, force: true, maxRetries: 3 }); } catch (e) { log(`files: something of the last person stays, ${e.code}`); } };
  // Versions before 27 December 2026 kept what pages loaded, opened files too.
  if (fs.existsSync(markOf(data))) remove(kept); else for (const d of ['Cache', 'Code Cache']) remove(path.join(kept, d));
  return fs.existsSync(kept);
}

module.exports = { markOut, markIn, clearLeft, up, cleanEnv, Log, readWhole, writeWhole, runQuietly, bluetooth, lock, today };

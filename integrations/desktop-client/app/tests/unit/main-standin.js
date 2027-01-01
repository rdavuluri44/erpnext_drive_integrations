// src/main.js up to the moment before its window, with a stand-in for Electron: main-standin.js <the program's folder> [start argument ...]
// Opens nothing. WC_FAILS=folder or ready: the disk is full at that moment; the box's text goes to stdout, FAILS_AS names another error. Written with AI assistance (Claude).
'use strict';
const Module = require('node:module'), path = require('node:path');
const [, , folder, ...args] = process.argv, load = Module._load, fs = require('node:fs'), fails = process.env.WC_FAILS;
const full = () => Object.assign(new Error('no'), { code: process.env.FAILS_AS || 'ENOSPC' });
if (fails === 'folder') fs.mkdirSync = () => { throw full(); };
const app = { exit: code => process.exit(code), getVersion: () => '9.9.9', getPath: () => folder, setPath() {}, setName() {}, setAppUserModelId() {}, enableSandbox() {}, on() {}, requestSingleInstanceLock: () => true, whenReady: () => (fails === 'ready' ? Promise.reject(full()) : new Promise(() => {})), commandLine: { appendSwitch() {} } };
Module._load = (name, ...more) => (name === 'electron' ? { app, dialog: { showErrorBox: (title, text) => fs.writeSync(1, text) }, nativeImage: {}, Menu: { setApplicationMenu() {} } } : load(name, ...more));
process.execPath = path.join(folder, 'wc.exe');
process.argv = [process.execPath, ...args];
require('../../src/main.js');
if (fails !== 'ready') process.exit(0);

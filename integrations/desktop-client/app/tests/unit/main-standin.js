// src/main.js up to the moment before its window, with a stand-in for Electron: main-standin.js <the program's folder> [start argument ...]
// Opens nothing. Written with AI assistance (Claude).
'use strict';
const Module = require('node:module'), path = require('node:path');
const [, , folder, ...args] = process.argv, load = Module._load;
const app = { exit: code => process.exit(code), getVersion: () => '9.9.9', getPath: () => folder, setPath() {}, setName() {}, setAppUserModelId() {}, enableSandbox() {}, on() {}, requestSingleInstanceLock: () => true, whenReady: () => new Promise(() => {}), commandLine: { appendSwitch() {} } };
Module._load = (name, ...more) => (name === 'electron' ? { app, dialog: {}, nativeImage: {}, Menu: { setApplicationMenu() {} } } : load(name, ...more));
process.execPath = path.join(folder, 'wc.exe');
process.argv = [process.execPath, ...args];
require('../../src/main.js');
process.exit(0);

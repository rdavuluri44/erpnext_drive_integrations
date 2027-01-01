// The model of ONLYOFFICE's cell editor, loaded from its source into node: no browser, no server (P61)
const fs = require('fs'), path = require('path'), vm = require('vm');
module.exports = function (root, rows, cols) {
	const cfg = JSON.parse(fs.readFileSync(path.join(root, 'configs/cell.json'), 'utf8')).sdk;
	const nothing = () => {};
	const node = new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === Symbol.iterator ? undefined : node, apply: () => node, construct: () => node, set: () => true});
	const w = {console, setTimeout, clearTimeout, setInterval: nothing, clearInterval: nothing, performance, Uint8Array, TextDecoder, TextEncoder, URL,
		navigator: {userAgent: 'node', platform: '', appVersion: '', language: 'en'}, location: {search: '', href: '', protocol: 'http:', host: ''},
		document: node, Image: function () {}, XMLHttpRequest: function () {}, requestAnimationFrame: nothing, addEventListener: nothing, removeEventListener: nothing,
		devicePixelRatio: 1, localStorage: {getItem: () => null, setItem: nothing}, atob, btoa, screen: {}, Worker: function () {}, HTMLElement: function () {}, Element: function () {}, Node: function () {}, Event: function () {}, MouseEvent: function () {}};
	w.window = w; w.self = w; w.top = w; w.parent = w; w.global = undefined;
	vm.createContext(w);
	const bad = [];
	w.jQuery = w.$ = node;
	for (const name of ['XREG', ...cfg.min, ...cfg.common]) {
		let code = fs.readFileSync(name === 'XREG' ? path.join(root, 'vendor/xregexp-all-min.js') : path.join(root, name), 'utf8').replace(/^\uFEFF/, '');
		if (rows) code = code.replace(/\b1048576\b/g, rows).replace(/\b1048575\b/g, rows - 1).replace(/\b16384\b(?=;|,)/g, cols);
		// the writer of the file is not to be had from outside
		if (/\/Serialize\.js$/.test(name)) code = code.replace('function BinaryWorksheetsTableWriter(', 'window.TRIAL_WRITER = BinaryWorksheetsTableWriter; function BinaryWorksheetsTableWriter(');
		try { vm.runInContext(code, w, {filename: name}); } catch (e) { bad.push(name + ': ' + String(e.stack).split('\n').slice(0, 2).join(' ')); }
	}
	// the page does this when it opens: without it every function is an unknown one, and each new result of a SUM is sent like a word that somebody typed
	w.AscCommonExcel.getFormulasInfo();
	return {w, bad};
};

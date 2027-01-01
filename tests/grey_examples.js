// Runs the examples of a grey.json with grey.js: node grey_examples.js <grey.js> <grey.json>; prints what differs as JSON.
// Written with AI assistance (Claude).
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const rules = JSON.parse(fs.readFileSync(process.argv[3], 'utf8')), g = require(path.resolve(process.argv[2]))(rules), e = rules.examples;
const wrong = [];
const look = (what, x, got) => { if (got !== x.gives) wrong.push({ what, x, got }); };
for (const x of e.sentence) look('sentence', x, g.sentence(x.text, x.private, x.names));
for (const x of e.log) look('log', x, g.log(x.text, x.names));
// A second run, by whoever gets the text, changes nothing.
for (const x of e.sentence) look('sentence again', { ...x, text: x.gives }, g.sentence(x.gives, [], x.names));
for (const x of e.private_page) look('private_page', x, g.privatePage(x.page));
for (const [text, gives] of [['Report error', true], ['First Person', false], ['', false], [null, false]]) look('label', { text, gives }, g.label(text));
process.stdout.write(JSON.stringify(wrong));

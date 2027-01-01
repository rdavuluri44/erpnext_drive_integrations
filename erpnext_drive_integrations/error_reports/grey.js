// The grey rule of "Report error" (docs/guides/report-error.md): this only reads grey.json, where the rule stands. For the Windows client and the
// Desk; grey.py is the same for the thin client and the server. What cannot be told is grey. Written with AI assistance (Claude).
'use strict';
(function (give) {
  function greyRule(rules) {
    const { grey, text_gone: gone, log: logs, labels } = rules, open = rules.pages.open;
    const rule = (r, flags) => [new RegExp(r.find, flags), (...m) => r.put.replace(/\$([1-9])/g, (_, n) => m[Number(n)] || '')];
    const secrets = rules.secrets.map(r => rule(r, 'gi')), personal = rules.personal.map(r => rule(r, 'gi')), links = logs.links.map(r => rule(r, 'gi'));
    const places = logs.places.map(r => rule(r, '')), reading = rule(logs.reading, ''), time = new RegExp(logs.time), quoted = new RegExp(logs.quoted, 'g');
    const all = (list, text) => list.reduce((t, [find, put]) => t.replace(find, put), text);

    // words: the private ones; [] for none; anything else, or a word that is not in the sentence: all grey.
    // names: those the caller knows, in the sentence or not, as in log. So whoever gets a grey sentence runs it again with [] and its own names.
    function sentence(text, words, names = []) {
      if (typeof text !== 'string' || !Array.isArray(words)) return grey;
      const covered = new Array(text.length).fill(false);
      for (const word of words) {
        if (typeof word !== 'string' || !text.includes(word)) return grey;
        for (let at = word ? text.indexOf(word) : -1; at >= 0; at = text.indexOf(word, at + 1)) covered.fill(true, at, at + word.length);
      }
      let out = '';
      for (let i = 0; i < text.length; i++) { if (!covered[i]) out += text[i]; else if (!covered[i - 1]) out += grey; }
      return known(all(personal, all(secrets, out)), names);
    }

    // The line, and whether a quotation in it has no end: then the next line is still part of it.
    function inside(line) {
      let unfinished = false;
      line = line.replace(quoted, found => {
        const whole = found.replace(/^[bBuUrRfF]{1,2}/, '');
        unfinished = unfinished || whole.length < 2 || whole[whole.length - 1] !== logs.closes[whole[0]] || whole[whole.length - 2] === '\\';
        return grey;
      });
      return [all(personal, all(links, line)), unfinished];
    }

    // Of a mail address only what stands before the @: its other words are the site's. names: each goes, and each of its words of three letters or more.
    function known(text, names) {
      const words = new Set(names.slice(0, 200).filter(n => typeof n === 'string').flatMap(n => [n.trim(), n.split('@')[0].trim(), ...n.split('@')[0].split(/[ .,_-]+/)]).filter(w => w.length >= 3));
      if (!words.size) return text;
      // One search for all of them, the longest first, by their first letter: a long log with many names takes no time.
      const plain = t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), starts = new Map();
      for (const word of [...words].sort((a, b) => b.length - a.length || (a < b ? -1 : 1))) {
        const first = word[0].toLowerCase();
        starts.set(first, [...(starts.get(first) || []), plain(word.slice(1))]);
      }
      const all = [...starts].map(([first, rest]) => `${plain(first)}(?:${rest.join('|')})`).join('|');
      return text.replace(new RegExp(`(?<![0-9A-Za-z])(?:${all})(?![0-9A-Za-z])`, 'gi'), grey);
    }

    // Every line stays, with its time and place; secrets, quoted texts, and the whole text of a fault from reading data go. names: those the client knows at
    // that moment (the person signed in, names on the page).
    function log(text, names = []) {
      const out = [];
      let unfinished = false;
      for (let line of known(all(secrets, text), names).split(/\r\n|\r|\n/)) {
        const at = time.exec(line);
        let head = '';
        if (at) { head = at[0]; line = line.slice(head.length); unfinished = false; } else {
          const place = places.find(([find]) => find.test(line));
          if (place) { out.push(line.replace(place[0], place[1])); unfinished = false; continue; }
        }
        const fault = reading[0].exec(line);
        if (fault && (head || !unfinished)) { out.push(head + inside(line.slice(0, fault.index))[0] + reading[1](...fault)); unfinished = true; }
        else if (unfinished && /[^ \t]/.test(line)) out.push(gone);
        else { let cleaned; [cleaned, unfinished] = inside(line); out.push(head + cleaned); }
      }
      return out.join('\n');
    }

    // Is this page covered whole? Yes for every one that the file does not name as open.
    const privatePage = page => typeof page !== 'string' || !open.includes(page);
    // May this word be drawn again on a grey page? Only a button's label from the fixed list.
    const label = text => typeof text === 'string' && labels.includes(text);
    return { sentence, log, privatePage, label };
  }
  give(greyRule);
})(typeof module === 'object' && module.exports ? f => { module.exports = f; } : f => { globalThis.greyRule = f; });

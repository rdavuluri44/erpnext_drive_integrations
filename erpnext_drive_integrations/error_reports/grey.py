"""The grey rule of "Report error" (docs/guides/report-error.md): this only reads `grey.json`, where the rule stands.

No Frappe, and nothing of ours or of others is imported, because the thin client carries this file and `grey.json` unchanged; `grey.js` is the same
for the Windows client and the Desk. What cannot be told is grey. Written with AI assistance (Claude).
"""
import json
import os
import re

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'grey.json'), encoding='utf-8') as _file:
    RULES = json.load(_file)


NAMES_MOST = 200
BEFORE, AFTER = '(?<![0-9A-Za-z])', '(?![0-9A-Za-z])'


class Grey:
    def __init__(self, rules):
        log = rules['log']
        self.grey, self.gone, self.open, self.labels = rules['grey'], rules['text_gone'], rules['pages']['open'], rules['labels']
        self.secrets = [self._rule(r, re.I) for r in rules['secrets']]
        self.personal = [self._rule(r, re.I) for r in rules['personal']]
        self.links = [self._rule(r, re.I) for r in log['links']]
        self.places = [self._rule(r, 0) for r in log['places']]
        self.reading = self._rule(log['reading'], 0)
        self.time, self.quoted, self.closes = re.compile(log['time'], re.A), re.compile(log['quoted'], re.A), log['closes']

    @staticmethod
    def _rule(rule, flags):
        parts = re.split(r'\$([1-9])', rule['put'])         # text, group, text, group, ...
        return (re.compile(rule['find'], re.A | flags),
                lambda m: ''.join((m.group(int(p)) or '') if i % 2 else p for i, p in enumerate(parts)))

    @staticmethod
    def _all(rules, text):
        for find, put in rules:
            text = find.sub(put, text)
        return text

    def sentence(self, text, private, names=()):
        """The sentence with its private words grey. `private`: the words; [] for none; anything else, or a word that is not in the sentence: all grey.
        `names`: those the caller knows, in the sentence or not, as in `log`. So whoever gets a grey sentence runs it again with [] and its own names."""
        if not isinstance(text, str) or not isinstance(private, list):
            return self.grey
        covered = [False] * len(text)
        for word in private:
            if not isinstance(word, str) or word not in text:
                return self.grey
            at = text.find(word) if word else -1
            while at >= 0:
                covered[at:at + len(word)] = [True] * len(word)
                at = text.find(word, at + 1)
        out, before = [], False
        for letter, hidden in zip(text, covered):
            if not hidden:
                out.append(letter)
            elif not before:
                out.append(self.grey)
            before = hidden
        return self._all(self.personal, self._known(self._all(self.secrets, ''.join(out)), names))

    def log(self, text, names=()):
        """Every line stays, with its time and place; secrets, quoted texts, and the whole text of a fault from reading data go. `names`: those the client knows
        at that moment (the person signed in, names on the page); each goes, and each of its words of three letters or more."""
        out, unfinished = [], False
        for line in re.split(r'\r\n|\r|\n', self._known(self._all(self.secrets, text), names)):
            time = self.time.match(line)
            if time:
                head, line, unfinished = time.group(), line[time.end():], False
            else:
                head = ''
                place = next((put(m) for find, put in self.places for m in [find.match(line)] if m), None)
                if place is not None:
                    out.append(place)
                    unfinished = False
                    continue
            find, put = self.reading
            fault = find.search(line)
            if fault and (head or not unfinished):
                out.append(head + self._words(line[:fault.start()])[0] + put(fault))
                unfinished = True
            elif unfinished and line.strip(' \t'):
                out.append(self.gone)
            else:
                line, unfinished = self._words(line)
                out.append(head + line)
        return '\n'.join(out)

    def _known(self, text, names):
        # Of a mail address only what stands before the @: its other words are the site's.
        words = {w for name in list(names)[:NAMES_MOST] if isinstance(name, str) for w in (name.strip(), name.split('@')[0].strip(), *re.split(r'[ .,_-]+', name.split('@')[0])) if len(w) >= 3}
        if not words:
            return text
        # One search for all of them, the longest first, by their first letter: a long log with many names takes no time.
        starts = {}
        for word in sorted(words, key=lambda w: (-len(w), w)):
            starts.setdefault(word[0].lower(), []).append(re.escape(word[1:]))
        return re.sub(f"{BEFORE}(?:{'|'.join(f'{re.escape(first)}(?:{chr(124).join(rest)})' for first, rest in starts.items())}){AFTER}", self.grey, text, flags=re.I)

    def _words(self, line):
        """(the line, whether a quotation in it has no end: then the next line is still part of it)"""
        unfinished = False

        def put(m):
            nonlocal unfinished
            whole = re.sub(r'^[bBuUrRfF]{1,2}', '', m.group())
            unfinished = unfinished or len(whole) < 2 or whole[-1] != self.closes[whole[0]] or whole[-2] == '\\'
            return self.grey
        return self._all(self.personal, self._all(self.links, self.quoted.sub(put, line))), unfinished

    def private_page(self, page):
        """Is this page covered whole? Yes for every one that the file does not name as open."""
        return not isinstance(page, str) or page not in self.open

    def label(self, text):
        """May this word be drawn again on a grey page? Only a button's label from the fixed list."""
        return isinstance(text, str) and text in self.labels


_own = Grey(RULES)
sentence, log, private_page, label = _own.sentence, _own.log, _own.private_page, _own.label

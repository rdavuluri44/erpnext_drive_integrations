"""The thin client's Web app as the owner's "Browser" (owner, 28 December 2026: "lets call this browser app, not web
app"; "remove 'Web' above the tiles"; then "build all of it, with picture B"). Its name where a person reads it, and no
heading above the tiles. The image's own files are read for real; Chromium and the Desk are not run.
Written with AI assistance (Claude)."""
import io
import json
import re
import tokenize
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RFS = ROOT / 'integrations' / 'thinclient' / 'rootfs'
EXT = RFS / 'usr/share/thinclient/web-extension'
SBIN = RFS / 'usr/local/sbin'
LIB = RFS / 'usr/local/lib/thinclient'
WEB_WORD = re.compile(r'\bWeb\b')


def strings(path):
    """Every string literal of a Python file, with its line, docstrings left out (they are for the code's readers)."""
    out, prev = [], None
    for tok in tokenize.generate_tokens(io.StringIO(path.read_text(encoding='utf-8')).readline):
        if tok.type == tokenize.STRING:
            doc = prev is None or prev.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE)
            if not doc:
                out.append((tok.start[0], tok.string))
        if tok.type not in (tokenize.COMMENT, tokenize.NL):
            prev = tok
    return out


class TheName(unittest.TestCase):
    """What a person reads says "Browser"; code names, files, settings keys and log lines keep "web"."""

    # the helper's messages: the Desk shows them after its own words ("The web browser did not open: ...")
    MESSAGE_FILES = (SBIN / 'thinclient-web-ctl', SBIN / 'thinclient-web-helper', LIB / 'tcweb.py')

    def messages(self, path):
        text = path.read_text(encoding='utf-8')
        found = re.findall(r"CtlError\(\s*'[a-z-]+',\s*'([^']*)'", text)
        found += re.findall(r"'message':\s*'([^']*)'", text)
        return found

    def test_the_messages_the_desk_shows_say_browser(self):
        seen = []
        for path in self.MESSAGE_FILES:
            for message in self.messages(path):
                self.assertNotRegex(message, WEB_WORD, f'{path.name}: {message}')
                seen.append(message)
        for wanted in ('the Browser is not available on this thin client', 'the Browser did not start',
                       'files over 100 MB cannot be handed to the Browser', 'not a file name the Browser accepts',
                       'the Browser could not do this', 'the Browser is not running on this thin client',
                       'the Browser did not answer', 'the Browser could not prepare its folder',
                       'the Browser window could not be prepared'):
            self.assertIn(wanted, seen)

    def test_log_lines_and_code_names_keep_web(self):
        ctl = (SBIN / 'thinclient-web-ctl').read_text(encoding='utf-8')
        self.assertIn("log('the Web app is ready'", ctl)              # a log line: a word for the logs, unchanged
        self.assertIn("'X-Thinclient-Web-Token'", (SBIN / 'thinclient-web-helper').read_text(encoding='utf-8'))
        self.assertTrue((EXT / 'tabs.js').is_file() and (SBIN / 'thinclient-web-ctl').is_file())

    def test_the_extensions_name(self):
        manifest = json.loads((EXT / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['name'], 'Thin client Browser')

    def test_no_web_in_the_texts_of_our_pages(self):
        for path in sorted(EXT.glob('*.js')) + sorted(EXT.glob('*.html')):
            for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                code = line.strip()
                if code.startswith(('//', '/*', '*', '<!--')):
                    continue
                code = re.sub(r'\s//\s.*$', '', code)       # a comment at the end of a line
                for literal in re.findall(r"'([^'\\]*)'|\"([^\"\\]*)\"|`([^`\\]*)`", code):
                    text = ''.join(literal)
                    self.assertNotRegex(text, WEB_WORD, f'{path.name}:{n}: {text}')

    def test_no_heading_above_the_tiles(self):
        tabs = (EXT / 'tabs.js').read_text(encoding='utf-8')
        body = tabs[tabs.index('function renderTiles'):tabs.index('strip.addEventListener')]
        self.assertNotIn("createElement('h1')", body)
        self.assertNotIn('#tiles h1', (EXT / 'tabs.css').read_text(encoding='utf-8'))

    def test_the_thin_clients_python_texts_for_people(self):
        # the update notice and the lock screen have no word "Web" for a person (checked once, kept so)
        for path in (LIB / 'tcupdate.py', SBIN / 'thinclient-lock'):
            for n, text in strings(path):
                if text.lstrip('rbfuRBFU').startswith(("'''", '"""')):
                    continue
                self.assertNotRegex(text, WEB_WORD, f'{path.name}:{n}')

    def test_the_guides_say_so(self):
        guide = (ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        web = (ROOT / 'docs/guides/thin-client-web.md').read_text(encoding='utf-8')
        self.assertIn('lets call this browser app, not web app', guide)
        self.assertIn('lets call this browser app, not web app', web)


if __name__ == '__main__':
    unittest.main()

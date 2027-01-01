"""The grey rule of "Report error": both readers give every example's result, no rule stands there without an example, and every page of ours
is named as open or private. Written with AI assistance (Claude)."""
import ast
import copy
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = ROOT / 'erpnext_drive_integrations'
PLACE = APP / 'error_reports'
sys.path.insert(0, str(PLACE))
import grey  # noqa: E402  as the thin client loads it: the file alone, without the app

RULES = json.loads((PLACE / 'grey.json').read_text(encoding='utf-8'))


def wrong(rules):
    """The examples whose result the rules do not give, each with what came."""
    g, e = grey.Grey(rules), rules['examples']
    tried = ([(x, g.sentence(x['text'], x['private'])) for x in e['sentence']] + [(x, g.log(x['text'], x.get('names', ()))) for x in e['log']]
             + [(x, g.private_page(x['page'])) for x in e['private_page']])
    return [(x, got) for x, got in tried if got != x['gives']]


def without(path, value):
    less = copy.deepcopy(RULES)
    at = less
    for key in path[:-1]:
        at = at[key]
    at[path[-1]] = value
    return less


def our_pages():
    """The code of every page that has a file of its own in this repository."""
    names = {'www.' + p.stem.replace('-', '_') for p in (APP / 'www').glob('*.html')}
    names |= {'page.' + p.parent.name for p in APP.glob('**/page/*/*.json')} | {'report.' + p.parent.name for p in APP.glob('**/report/*/*.json')}
    names |= {'windows.' + p.stem for p in (ROOT / 'integrations/desktop-client/app/pages').glob('*.html')}
    return names | {'thin.' + p.stem for p in (ROOT / 'integrations/thinclient/rootfs/usr/share/thinclient/pages').glob('*.html')}


class Examples(unittest.TestCase):
    def test_python(self):
        self.assertEqual(wrong(RULES), [])

    def test_javascript(self):
        node = shutil.which('node')
        self.assertTrue(node, 'node is needed: both readers must be tried')
        ran = subprocess.run([node, str(ROOT / 'tests/grey_examples.js'), str(PLACE / 'grey.js'), str(PLACE / 'grey.json')],
                             capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual((ran.returncode, ran.stderr), (0, ''))
        self.assertEqual(json.loads(ran.stdout), [])

    def test_every_rule_is_needed(self):
        never = {'name': 'never', 'find': r'(?!)', 'put': ''}
        lists = [(('secrets',), RULES['secrets']), (('personal',), RULES['personal']),
                 (('log', 'places'), RULES['log']['places']), (('log', 'links'), RULES['log']['links'])]
        takes = [((*path, i), never, rule['name']) for path, found in lists for i, rule in enumerate(found)]
        takes += [(('log', 'reading'), never, 'reading'), (('log', 'quoted'), r'(?!)', 'quoted'), (('log', 'time'), r'(?!)', 'time')]
        for path, value, name in takes:
            with self.subTest(name):
                self.assertTrue(wrong(without(path, value)), 'no example needs it')

    def test_known_names_go(self):
        # longest first, or the rest of a name would stay
        self.assertEqual(grey.log('Asha Rao Dev called', ['Asha Rao', 'Asha Rao Dev']), f"{RULES['grey']} called")
        self.assertEqual(grey.log('it is ok', ['it', None, 7, '']), 'it is ok')
        self.assertIn('Asha', grey.log('Asha called'))           # nobody quoted it and nobody named it: it can't be told (the guide says so)

    def test_a_long_line_takes_no_time(self):
        for text in ('"' + '\\' * 50000, "'" * 50000, 'a' * 50000, 'a.' * 25000, 'a@' * 25000, '1,' * 25000, '11,' * 20000, 'eyJ' * 16000,
                     'password="' + 'x' * 50000, '://' * 16000, ('-----BEGIN ' + 'PRIVATE KEY-----') * 2000):
            with self.subTest(text[:12]):
                ran = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import grey; grey.log(sys.stdin.read())', str(PLACE)],
                                     input=text, encoding='utf-8', capture_output=True, timeout=20)
                self.assertEqual(ran.returncode, 0, ran.stderr)


class Pages(unittest.TestCase):
    def test_every_page_of_ours_is_named(self):
        pages = RULES['pages']
        named = set(pages['open']) | set(pages['private'])
        self.assertEqual(sorted(our_pages() - named), [], 'name it in grey.json: open, or private with the reason')
        gone = {n for n in named - our_pages() if n.split('.')[0] in ('www', 'page', 'report', 'windows')}
        self.assertEqual(sorted(gone), [], 'this page is not there any more')
        self.assertEqual(set(pages['open']) & set(pages['private']), set())
        self.assertTrue(all(pages['private'].values()))

    def test_a_page_without_an_entry_is_covered_whole(self):
        for page in RULES['pages']['open']:
            self.assertFalse(grey.private_page(page))
            less = grey.Grey(without(('pages', 'open'), [p for p in RULES['pages']['open'] if p != page]))
            self.assertTrue(less.private_page(page), page)
        for page in RULES['pages']['private']:
            self.assertTrue(grey.private_page(page), page)

    def test_only_fixed_words_are_drawn_again(self):
        labels = RULES['labels']
        self.assertEqual(labels, sorted(set(labels)))
        self.assertTrue(all(0 < len(x) <= 40 and x.isascii() and x.isprintable() for x in labels))
        self.assertTrue(grey.label('Report error'))
        for text in ('Asha Rao', 'report error', 'Report error ', '', None, 7, ['OK']):
            self.assertFalse(grey.label(text), text)


class Carried(unittest.TestCase):
    def test_it_needs_nothing_but_its_data(self):
        tree = ast.parse((PLACE / 'grey.py').read_text(encoding='utf-8'))
        names = {n.name for node in ast.walk(tree) if isinstance(node, ast.Import) for n in node.names} | {
            node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertEqual(names, {'json', 'os', 're'})
        with tempfile.TemporaryDirectory() as alone:
            for name in ('grey.py', 'grey.json'):
                shutil.copy(PLACE / name, alone)
            ran = subprocess.run([sys.executable, '-c', 'import grey; print(grey.private_page("desk.mail"))'], cwd=alone, capture_output=True, encoding='utf-8', timeout=60)
            self.assertEqual(ran.stdout.strip(), 'True', ran.stderr)


if __name__ == '__main__':
    unittest.main()

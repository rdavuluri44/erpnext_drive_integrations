"""tools/check_repository.py refuses the private work list's numbers in public files. The numbers here are put together
while the test runs, so that this file does not hold one. Written with AI assistance (Claude)."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import check_repository  # noqa: E402

ITEM = 'P' + 'P'


class PrivateItems(unittest.TestCase):
    def found(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in files.items():
                path = Path(tmp, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(text if isinstance(text, bytes) else text.encode())
            return check_repository.check_private_items(tmp)

    def test_a_number_is_refused_wherever_it_stands(self):
        for name in ('a.md', 'docs/b.py', 'sbin/no-extension', 'c.service'):
            self.assertEqual(self.found({name: f'one\nas {ITEM}23 says\n'}), [f'{name}:2: private work item number'])
        for text in (f'({ITEM}7)', f"{ITEM}123's", f'x_{ITEM}4_y', f'{ITEM}9.', f'{ITEM} 23', f'{ITEM}#23', f'{ITEM} #23',
                     ITEM.lower() + '23', ITEM.title() + ' 7'):
            self.assertEqual(len(self.found({'a.txt': text})), 1, text)
        self.assertEqual(len(self.found({f'docs/{ITEM}8 notes.md': 'nothing'})), 1, 'a file name')

    def test_the_number_itself_is_not_repeated(self):
        self.assertNotIn('23', ' '.join(self.found({'a.md': f'{ITEM}23'})))

    def test_what_is_no_private_number(self):
        self.assertEqual(self.found({'a.md': f'P23 {ITEM} {ITEM}-1 A{ITEM}23 {ITEM}23x a{ITEM.lower()}3 {ITEM}. 23',
                                     'b.bin': b'\0' + f' {ITEM}23 '.encode()}), [])

    def test_the_phone_apps_own_labels(self):
        self.assertEqual(self.found({'mobile-native/a.kt': f'// {ITEM}1, {ITEM}6 fun {ITEM.lower()}2_x'}), [])
        self.assertEqual(len(self.found({'mobile-native/a.kt': f'// {ITEM}23'})), 1, 'another number is refused there too')
        self.assertEqual(len(self.found({'docs/a.md': f'{ITEM}1'})), 1, 'a label of the phone app elsewhere')

    def test_the_whole_check_refuses_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'a.md').write_text(f'{ITEM}23', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'a.md:1: private work item number'):
                check_repository.check(tmp)


if __name__ == '__main__':
    unittest.main()

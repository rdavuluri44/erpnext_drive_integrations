"""The table of faults per ONLYOFFICE version: what is said from which answers (P61, integrations/onlyoffice/faults.py)."""
import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'integrations/onlyoffice'))
import faults  # noqa: E402

WORDS = 'filtered by words, a view made from it'


class VerdictTests(unittest.TestCase):
    def say(self, answers, entry='OFFICE-17'):
        return faults.verdict([{'side': 'image', 'version': 'x', 'said': {'filter_trial.py clean': answers}}], 'image', entry)

    def test_one_wrong_case_means_there(self):
        self.assertEqual(self.say({WORDS: 'WRONG'}), ('there', [WORDS]))

    def test_every_case_right_means_gone(self):
        self.assertEqual(self.say({WORDS: 'ok', 'another case': 'WRONG'})[0], 'gone')

    def test_a_case_that_broke_or_was_not_tried_proves_nothing(self):
        self.assertEqual(self.say({WORDS: 'broke'})[0], 'not known')
        self.assertEqual(self.say({})[0], 'not known')
        self.assertEqual(self.say({'start clean': 'ok'}, 'OFFICE-16')[0], 'not known')          # one of its two cases is missing
        self.assertEqual(faults.verdict([], 'image', 'OFFICE-20')[0], 'not known')

    def test_the_lines_of_a_trial(self):
        self.assertEqual(faults.read(['ok    one\n', '      {"a": 1}\n', 'WRONG two: x\n', '      {}\n', 'WRONG three\n', '      {"the trial broke": "..."}\n', '  WRONG not a case\n']),
                         {'one': 'ok', 'two: x': 'WRONG', 'three': 'broke'})

    def test_the_editors_own_error_is_the_fault_and_not_a_broken_trial(self):
        self.assertEqual(faults.read(['WRONG one\n', '      {"the trial broke": "TypeError: x at y (http://localhost:8080/1/sdkjs/cell/sdk-all.js:1:2)"}\n']), {'one': 'WRONG'})

    def test_every_named_case_exists_in_its_trial(self):
        for entry, (_, (script, *parts), cases) in faults.FAULTS.items():
            path = ROOT / 'integrations/onlyoffice' / script
            if path.is_file():                                  # the trials of OFFICE-22 to 24 come with their own patches
                words = {n.value for n in ast.walk(ast.parse(path.read_text(encoding='utf-8'))) if isinstance(n, ast.Constant)}
                for word in (*parts, *cases):
                    self.assertIn(word, words, f'{entry}: {script}')


if __name__ == '__main__':
    unittest.main()

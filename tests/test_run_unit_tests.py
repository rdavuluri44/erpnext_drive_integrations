"""tools/run_unit_tests.py: every skip is counted and named, and CI fails on one that is not on the list (P312)."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import run_unit_tests as runner  # noqa: E402

SUITE = '''import unittest
class Mixed(unittest.TestCase):
    def test_runs(self): pass
    @unittest.skip('marked')
    def test_marked(self): pass
    def test_inside(self): self.skipTest('no tool')
    def test_part(self):
        with self.subTest(tool='x'): self.skipTest('no x')
@unittest.skip('whole class')
class Whole(unittest.TestCase):
    def test_a(self): pass
    def test_b(self): pass
class Setup(unittest.TestCase):
    @classmethod
    def setUpClass(cls): raise unittest.SkipTest('no server')
    def test_c(self): pass
'''


class Skips(unittest.TestCase):
    def one(self, source):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'test_made_up.py').write_text(source, encoding='utf-8')
            note = Path(tmp) / 'skips'
            run = subprocess.run([sys.executable, str(ROOT / 'tools/run_unit_tests.py'), '--one', 'test_made_up'],
                                 env=dict(os.environ, PYTHONPATH=tmp, UNIT_TEST_SKIPS=str(note)), capture_output=True)
            return run.returncode, json.loads(note.read_text(encoding='utf-8'))

    def judge(self, skips, allowed, ci=True):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = runner.judge(skips, allowed, ci)
        return code, out.getvalue()

    def test_every_kind_of_skip_is_named_and_a_skipped_class_by_the_class(self):
        code, skips = self.one(SUITE)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(name for name, _ in skips), [
            'setUpClass (test_made_up.Setup)', 'test_made_up.Mixed.test_inside', 'test_made_up.Mixed.test_marked',
            "test_made_up.Mixed.test_part (tool='x')", 'test_made_up.Whole', 'test_made_up.Whole'])

    def test_a_failing_test_still_fails_its_file(self):
        code, _ = self.one(SUITE.replace('def test_runs(self): pass', 'def test_runs(self): self.fail()'))
        self.assertEqual(code, 1)

    def test_ci_fails_on_a_skip_that_is_not_on_the_list(self):
        code, out = self.judge([['m.A.test_x', 'no tool']], {})
        self.assertEqual(code, 1)
        self.assertIn('NOT ON THE LIST: m.A.test_x (1): no tool', out)
        self.assertEqual(self.judge([['m.A.test_x', 'no tool']], {'m.A.test_x': 'why'})[0], 0)

    def test_a_whole_run_with_an_unlisted_skip_ends_with_exit_code_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            tests = Path(tmp) / 'tests'
            tests.mkdir()
            (tests / 'test_made_up.py').write_text(
                "import unittest\nclass A(unittest.TestCase):\n    def test_x(self): self.skipTest('no tool')\n",
                encoding='utf-8')
            listed = tests / 'allowed-skips.txt'
            for text, code in (('', 1), ('test_made_up.A.test_x | why\n', 0)):
                listed.write_text(text, encoding='utf-8')
                with mock.patch.multiple(runner, root=Path(tmp), ALLOWED=listed), \
                        mock.patch.dict(os.environ, {'CI': 'true'}), contextlib.redirect_stdout(io.StringIO()) as out, \
                        self.assertRaises(SystemExit) as end:
                    runner.main()
                self.assertEqual(end.exception.code, code, out.getvalue())

    def test_ci_warns_about_a_line_that_skipped_nothing(self):
        code, out = self.judge([], {'m.A.test_x': 'why'})
        self.assertEqual(code, 0)
        self.assertIn('::warning file=tests/allowed-skips.txt::m.A.test_x was not skipped', out)

    def test_elsewhere_skips_are_named_and_never_fail(self):
        code, out = self.judge([['m.A.test_x', 'Linux only']], {}, ci=False)
        self.assertEqual(code, 0)
        self.assertIn('m.A.test_x (1): Linux only', out)

    def test_a_line_needs_a_reason(self):
        self.assertEqual(runner.allowed_skips('# note\n\na.B.c | why\n'), {'a.B.c': 'why'})
        for text in ('a.B.c', 'a.B.c |', '| why', 'a.B.c | why\na.B.c | again'):
            with self.assertRaises(SystemExit):
                runner.allowed_skips(text)


if __name__ == '__main__':
    unittest.main()

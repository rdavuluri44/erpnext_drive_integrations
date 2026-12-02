"""P161: every decision written down. The check runs against a small made-up repository built in a temporary folder,
with git, so its pull-request rules are tested the way CI runs them."""
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

import check_decisions_documented as check  # noqa: E402

LOG = """# Decisions

## 2026-12-03

### A documented decision (P1)

- What and why.
- **Where:** `docs/sop/joiner.md`, `erpnext_drive_integrations/x.py`.

### A decision with no manual step (P2)

- **Where:** no manual step: the server does it by itself.

## 2026-11-20

### An older decision without a Where line (P3)

- What and why.
"""


def git(root, *args):
    subprocess.run(('git',) + args, cwd=root, check=True, capture_output=True, text=True)


class Repo:
    def __init__(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.dir.name)
        git(self.root, 'init', '-q', '-b', 'main')
        git(self.root, 'config', 'user.email', 'test@example.invalid')
        git(self.root, 'config', 'user.name', 'Test')
        self.write('docs/decisions.md', LOG)
        self.write('docs/sop/joiner.md', '# Joiner\n\nSteps.\n')
        self.write('erpnext_drive_integrations/x.py', 'X = 1\n')
        self.commit('base')
        git(self.root, 'branch', 'base')

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')

    def commit(self, message):
        git(self.root, 'add', '-A')
        git(self.root, 'commit', '-q', '-m', message)

    def run(self, base='base', body=''):
        return check.check(base=base, pr_body=body, root=self.root)

    def close(self):
        self.dir.cleanup()


class Entries(unittest.TestCase):
    def test_entries_carry_their_date_and_where_line(self):
        found = check.entries(LOG)
        self.assertEqual([e['date'] for e in found], ['2026-12-03', '2026-12-03', '2026-11-20'])
        self.assertEqual(check.references(found[0]), (['docs/sop/joiner.md'], False))
        self.assertEqual(check.references(found[1]), ([], True))
        self.assertEqual(check.references(found[2]), ([], False))

    def test_a_where_line_may_run_over_several_lines(self):
        text = ('## 2026-12-03\n\n### Long (P9)\n\n- **Where:** `x.py`, `y.py`,\n'
                '  `docs/guides/leavers.md`.\n- **Why:** because.\n')
        self.assertEqual(check.references(check.entries(text)[0])[0], ['docs/guides/leavers.md'])

    def test_bold_where_without_colon_inside_and_plain_where_both_count(self):
        for line in ('- **Where:** `docs/sop/a.md`', '- *Where:* `docs/sop/a.md`', 'Where: docs/sop/a.md'):
            entry = check.entries(f'## 2026-12-03\n\n### E (P1)\n\n{line}\n')[0]
            self.assertEqual(check.references(entry)[0], ['docs/sop/a.md'], line)


class Push(unittest.TestCase):
    """Without a base (a push), entries from START_DATE on are checked; older ones wait for P162."""

    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def test_entries_from_the_start_date_are_clean(self):
        self.assertEqual(check.check(root=self.repo.root, start_date='2026-12-01'), [])

    def test_an_older_entry_is_checked_once_the_start_date_moves_back(self):
        problems = check.check(root=self.repo.root, start_date='2026-11-01')
        self.assertEqual(len(problems), 1)
        self.assertIn('An older decision without a Where line', problems[0])

    def test_a_named_sop_that_does_not_exist_fails(self):
        self.repo.write('docs/decisions.md', LOG.replace('docs/sop/joiner.md', 'docs/sop/missing.md'))
        problems = check.check(root=self.repo.root, start_date='2026-12-01')
        self.assertEqual(len(problems), 1)
        self.assertIn('docs/sop/missing.md, which does not exist', problems[0])


class PullRequest(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def test_a_new_entry_without_a_where_line_fails_whatever_its_date(self):
        self.repo.write('docs/decisions.md', LOG.replace('## 2026-11-20\n', '## 2026-11-20\n\n### New, old date (P4)\n\n- Why.\n'))
        self.repo.commit('new entry')
        problems = self.repo.run()
        self.assertEqual(len(problems), 1)
        self.assertIn('New, old date', problems[0])

    def test_untouched_older_entries_are_not_checked(self):
        self.repo.write('docs/sop/joiner.md', '# Joiner\n\nMore steps.\n')
        self.repo.commit('sop only')
        self.assertEqual(self.repo.run(), [])

    def test_a_changed_entry_is_checked_again(self):
        self.repo.write('docs/decisions.md', LOG.replace('- What and why.\n', '- What, why and more.\n', 2))
        self.repo.commit('edit the older entry')
        problems = self.repo.run()
        self.assertTrue(any('An older decision without a Where line' in p for p in problems))

    def test_an_open_point_without_a_p_item_in_a_changed_sop_fails(self):
        self.repo.write('docs/sop/joiner.md', '# Joiner\n\n- Still open: who signs.\n- Open: how long (P7).\n')
        self.repo.commit('open points')
        problems = self.repo.run()
        self.assertEqual(len(problems), 1)
        self.assertIn('docs/sop/joiner.md:3', problems[0])

    def test_a_struck_through_open_point_is_not_open(self):
        self.repo.write('docs/sop/joiner.md', '# Joiner\n\n~~Still open: who signs.~~ Decided.\n')
        self.repo.commit('struck')
        self.assertEqual(self.repo.run(), [])

    def test_behaviour_without_an_sop_or_guide_fails(self):
        self.repo.write('erpnext_drive_integrations/x.py', 'X = 2\n')
        self.repo.commit('code only')
        problems = self.repo.run()
        self.assertEqual(len(problems), 1)
        self.assertIn('erpnext_drive_integrations/x.py', problems[0])

    def test_behaviour_with_its_sop_passes(self):
        self.repo.write('erpnext_drive_integrations/x.py', 'X = 2\n')
        self.repo.write('docs/sop/joiner.md', '# Joiner\n\nNew step.\n')
        self.repo.commit('code and sop')
        self.assertEqual(self.repo.run(), [])

    def test_behaviour_with_a_no_doc_change_line_passes(self):
        self.repo.write('deployment/stack.json', '{}\n')
        self.repo.commit('deployment only')
        self.assertEqual(self.repo.run(body='A fix.\n\nNo doc change: a typo in a log message.\n'), [])
        self.assertEqual(len(self.repo.run(body='No doc change:\n')), 1)

    def test_markdown_inside_a_module_and_tests_are_not_behaviour(self):
        self.repo.write('erpnext_drive_integrations/README.md', '# Module\n')
        self.repo.write('tests/test_x.py', 'pass\n')
        self.repo.commit('docs and tests')
        self.assertEqual(self.repo.run(), [])


class OpenPoints(unittest.TestCase):
    """Only a real open point counts: a line or item labelled "Open:" / "Still open:", or an item under an
    "Open points" heading. Ordinary words do not (false positives found on #230)."""

    def found(self, text):
        return [p.split(':')[1] for p in check.open_points('x.md', text)]

    def test_ordinary_words_are_not_open_points(self):
        text = ('5. **An incident:** what happened, when it was found, what was done, and what is still open.\n'
                '- **A file will not open: never delete it and never upload a copy.** Close the editor.\n'
                '- Runbook: "A file will not open: do not delete it" in `integrations/onlyoffice/README.md`.\n'
                'The door stays open: for a few days.\n')
        self.assertEqual(self.found(text), [])

    def test_labelled_open_points_count(self):
        text = ('Open: who signs.\n- Open: how long.\n- **Open:** where it lives.\n- **Open**: who reads.\n'
                '1. Still open: the hold.\n- still open: the days.\n')
        self.assertEqual(self.found(text), ['1', '2', '3', '4', '5', '6'])

    def test_open_is_case_sensitive(self):
        self.assertEqual(self.found('- open: lower case is an ordinary word here.\n'), [])

    def test_a_p_item_or_strike_through_closes_it(self):
        self.assertEqual(self.found('- Open: how long (P160).\n- ~~Open: who signs.~~ Decided.\n'), [])

    def test_items_under_an_open_points_heading_count(self):
        text = ('## Open points for the owner\n\n- Decided on 26 November: shared mailboxes.\n'
                '- Who may open the files afterwards.\n- How long they are kept (P160).\n\n## Next\n\n- Not open.\n')
        self.assertEqual(self.found(text), ['4'])


class WorkList(unittest.TestCase):
    def test_all_lists_every_entry_without_an_sop_or_guide_and_never_fails(self):
        repo = Repo()
        try:
            repo.write('docs/guides/a.md', '# A\n\n- Still open: x.\n')
            missing, opens = check.worklist(root=repo.root)
            self.assertEqual([e['title'] for e in missing], ['An older decision without a Where line (P3)'])
            self.assertEqual(len(opens), 1)
        finally:
            repo.close()

    def test_the_real_log_and_main_pass_on_a_push(self):
        self.assertEqual(check.check(), [])


if __name__ == '__main__':
    unittest.main()

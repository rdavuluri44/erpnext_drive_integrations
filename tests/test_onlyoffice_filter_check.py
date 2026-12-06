"""P61, register OFFICE-8: a new editor image is not accepted until the date-filter save failure is re-checked."""
import json
import re
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import onlyoffice_filter_check as check  # noqa: E402

RECORD = json.loads(check.RECORD.read_text(encoding='utf-8'))
PINNED = json.loads((ROOT / 'integrations/onlyoffice/upstream.json').read_text(encoding='utf-8'))


def xml(name):
    with zipfile.ZipFile(check.FIXTURES / name) as z:
        return ''.join(z.read(x).decode() for x in z.namelist() if re.match(r'xl/tables/[^/]+\.xml$', x))


class Recheck(unittest.TestCase):
    def test_the_pinned_image_has_been_rechecked(self):
        self.assertEqual(RECORD['image'], PINNED['image'],
                         'new editor image: run tools/onlyoffice_filter_check.py on the test host and record the '
                         'result in integrations/onlyoffice/filter-view-check.json (register OFFICE-8)')
        self.assertIn(RECORD['result'], ('broken', 'fixed'))

    def test_the_samples_hold_the_filters_they_are_named_for(self):
        self.assertIn('dateGroupItem', xml('date-filter.xlsx'))
        self.assertIn('customFilter', xml('number-filter.xlsx'))
        self.assertNotIn('dateGroupItem', xml('number-filter.xlsx'))

    def test_a_result_counts_only_when_both_controls_save(self):
        names = [case[0] for case in check.CASES]
        good = dict.fromkeys(names, check.SAVED)
        self.assertEqual(check.verdict(good), 'fixed')
        self.assertEqual(check.verdict({**good, check.SUBJECT: check.FAILED}), 'broken')
        self.assertEqual(check.verdict({**good, names[0]: check.FAILED}), 'inconclusive')
        self.assertEqual(check.verdict({**good, check.SUBJECT: 'did not load'}), 'inconclusive')


if __name__ == '__main__':
    unittest.main()

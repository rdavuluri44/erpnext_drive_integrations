"""Our changes to ONLYOFFICE's source (register OFFICE-22, OFFICE-23): marked with the date, and one function for every way a record moves."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLLOW, STAY = ((ROOT / 'integrations/onlyoffice/source' / name).read_text(encoding='utf-8')
                for name in ('10-filter-follows.patch', '15-hidden-rows-stay.patch'))


class SourcePatches(unittest.TestCase):
    def test_every_changed_file_says_so_with_the_date(self):
        # AGPL v3, section 5a
        for patch in (FOLLOW, STAY):
            for part in patch.split('diff --git ')[1:]:
                self.assertRegex(part, r'\n\+.*Changed by Unformat, \d{4}-\d\d-\d\d', part.split('\n')[0])

    def test_one_function_moves_the_marks_for_every_caller(self):
        calls = re.findall(r'\n@@[^\n]*|\n\+[^\n]*\._moveFilterMarks\(', FOLLOW)
        self.assertEqual(4, sum('_moveFilterMarks' in c for c in calls))
        self.assertEqual(1, FOLLOW.count('Worksheet.prototype._moveFilterMarks = '))
        self.assertNotIn('UndoRedo.js', FOLLOW)           # no new kind of change record
        self.assertNotIn('Serialize.js', FOLLOW)

    def test_the_table_asks_what_the_sheet_asks(self):
        self.assertIn('bIsExcludeHiddenRows(arn', STAY)
        self.assertIn('_getNoHiddenRowsArr(', STAY)


if __name__ == '__main__':
    unittest.main()

"""Our changes to ONLYOFFICE's source (register OFFICE-22, OFFICE-23, OFFICE-26): marked with the date, and one function for every way a record moves."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLLOW, STAY, NOTED = ((ROOT / 'integrations/onlyoffice/source' / name).read_text(encoding='utf-8')
                for name in ('10-filter-follows.patch', '15-hidden-rows-stay.patch', '17-only-removed-rows.patch'))


class SourcePatches(unittest.TestCase):
    def test_every_changed_file_says_so_with_the_date(self):
        # AGPL v3, section 5a
        for patch in (FOLLOW, STAY, NOTED):
            for part in patch.split('diff --git ')[1:]:
                self.assertRegex(part, r'\n\+.*Changed by Unformat, \d{4}-\d\d-\d\d', part.split('\n')[0])

    def test_one_function_moves_the_marks_for_every_caller(self):
        calls = re.findall(r'\n@@[^\n]*|\n\+[^\n]*\._moveFilterMarks\(', FOLLOW)
        self.assertEqual(4, sum('_moveFilterMarks' in c for c in calls))
        self.assertEqual(1, FOLLOW.count('Worksheet.prototype._moveFilterMarks = '))
        self.assertNotIn('UndoRedo.js', FOLLOW)           # no new kind of change record
        self.assertNotIn('Serialize.js', FOLLOW)

    def test_rows_an_undo_puts_back_are_judged_once_at_the_end(self):
        # 40-undo-own-step.patch calls these two names when it is there
        self.assertEqual(1, FOLLOW.count('Worksheet.prototype.setRowsPutBack = '))
        self.assertEqual(1, FOLLOW.count('Workbook.prototype.hideRowsPutBack = '))
        self.assertEqual(1, FOLLOW.count('+\tt.workbook.hideRowsPutBack();'))
        self.assertEqual(3, len(re.findall(r'\n\+[^\n]*this\._moveRowsPutBack\(', FOLLOW)))

    def test_reapply_leaves_closed_groups_and_other_filters_alone(self):
        self.assertIn('+\t\t\t\t\t\t\treturn inClosedGroups[row] || t._isHiddenByOtherFilter(filter, row);', FOLLOW)

    def test_the_table_asks_what_the_sheet_asks(self):
        self.assertIn('bIsExcludeHiddenRows(arn', STAY)
        self.assertIn('_getNoHiddenRowsArr(', STAY)

    def test_rows_and_columns_are_noted_where_they_move_and_nowhere_else(self):
        self.assertEqual(16, len(re.findall(r'\n-[^\n]*collaborativeEditing\.(?:add|remove)(?:Rows|Cols)', NOTED)))
        self.assertEqual({'RemoveRows', 'AddRows', 'RemoveCols', 'AddCols'},
                         set(re.findall(r'\n\+\t\tthis\._noteOwnShift\(AscCH\.historyitem_Worksheet_(\w+),', NOTED)))
        self.assertNotRegex(NOTED, r'\n\+[^\n]*collaborativeEditing\.(?:add|remove)')

    def test_every_block_of_rows_is_locked_before_it_is_deleted(self):
        self.assertRegex(NOTED, r'\n-\t+t\._isLockedCells\(lockRange, c_oAscLockTypeElemSubType\.DeleteRows,')
        self.assertRegex(NOTED, r'\n\+\t+t\._isLockedCells\(arrChangedRanges, c_oAscLockTypeElemSubType\.DeleteRows,')


if __name__ == '__main__':
    unittest.main()

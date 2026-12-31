"""Our changes to ONLYOFFICE's source (register OFFICE-22, OFFICE-23, OFFICE-26): marked with the date, and one function for every way a record moves."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLLOW, STAY, NOTED = ((ROOT / 'integrations/onlyoffice/source' / name).read_text(encoding='utf-8')
                for name in ('10-filter-follows.patch', '15-hidden-rows-stay.patch', '17-only-removed-rows.patch'))


# The compiler gives every property a new short name, but leaves alone what stands in brackets as text or in a variable: range['r1'] finds nothing in the built script, without an
# error. So each bracket that is not a plain place in a list is named here with its reason; the object must keep its names, or be a map that our own code fills by the same key.
BRACKETS = {
    'names that ONLYOFFICE keeps (its own exports)': ['window["Asc"]', '["editor"]', "window['AscCH']", "window['AscCommonExcel']"],
    'text read from a file (JSON)': ['oParsed["headerRowCount"]'],
    'maps by row number': ['newRows[row]', 'newRows[newRow]', 'res[row]', 'oSortedIndexes[row]', 'inClosedGroups[row]', 'heights[bbox.r1]', 'heights[key]'],
    'maps by a number of a kind of change': ['res[type]', 'INERT_WORKSHEET[type]', 'INERT_AUTOFILTER[type]', 'NOTHING_WORKSHEET[type]', 'NOTHING_WORKBOOK[type]', 'PUT_IN[change.nActionType]'],
    'maps by the id of a sheet or cell': ['WithFormulas[sheet]', 'sheets[change.nSheetId]', 'sheets[change.oData.sheetIdTo]', 'sheets[step.change.nSheetId]', 'sheets[step.change.oData.sheetIdTo]',
                                          "removed[change.nSheetId + '|' + change.oData.nRow + '|' + change.oData.nCol]", "removed[item.SheetId + '|' + data.nRow + '|' + data.nCol]", 'places[key]'],
    'a map by the value of a cell, as their own next line': ['Values[isText ? reader.GetString2() : reader.GetLong()]'],
    'lists, by a counted place': ['step[index]', 'Steps[steps]', 'Steps[mid]', 'Segments[lo]', 'ownChanges[index]', 'ownChanges[start]', 'reverseChanges[reverseIndex]', 'aResSerializable[firstChange]',
                                  'Changes[range.Position + range.Length - 1 - reversed.length]'],
}
PLACE = re.compile(r'\d+|[ijkz]|[ijkz] [-+] 1|[\w.]+\.length - 1')
WALKS = {'Object.keys(heights)', 'in newRows)'}          # the names of a map's keys, asked for: maps of the list above


def added(patch):
    return [line[1:] for line in patch.splitlines() if line.startswith('+') and not line.startswith('+++')]


def brackets(line):
    """Each object[key] of a line, with the object's last name."""
    line = re.sub(r'(^|\s)//.*', '', line)
    for start in (m.end() - 1 for m in re.finditer(r'[\w$)\]]\[', line)):
        depth = 0
        for end in range(start, len(line)):
            depth += {'[': 1, ']': -1}.get(line[end], 0)
            if not depth:
                yield re.search(r'[\w$]*$', line[:start])[0] + line[start:end + 1]
                break


def renamed(patch):
    """What the compiler may break in a patch: accesses by a name it does not see."""
    listed = {x for places in BRACKETS.values() for x in places}
    found = [x for line in added(patch) for x in brackets(line) if x not in listed and not PLACE.fullmatch(x[x.index('[') + 1:-1])]
    for line in added(patch):
        found += [x for x in re.findall(r'Object\.(?:keys|entries|values)\([^)]*\)|\.hasOwnProperty\([^)]*\)|\bin [\w.]+\)(?= *\{|$)', line) if x not in WALKS]
        found += re.findall(r"""[{,]\s*(?:'\w+'|"\w+")\s*:""", line)
    return found


class SourcePatches(unittest.TestCase):
    def test_no_property_is_asked_for_by_text(self):
        for path in sorted((ROOT / 'integrations/onlyoffice/source').glob('*.patch')):
            self.assertEqual([], renamed(path.read_text(encoding='utf-8')), path.name)

    def test_the_check_finds_such_places(self):
        for line in ("range['r1']", 'range[name]', 'a.b[x[i]]', 'get()[key]', 'Object.keys(range)', 'for (let k in range)', "{'r1': 2}", 'x.hasOwnProperty(n)'):
            self.assertTrue(renamed('+' + line), line)
        for line in ('ranges[i]', 'a[a.length - 1]', 'let x = [name];', "// range['r1']", 'heights[key]'):
            self.assertEqual([], renamed('+' + line), line)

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

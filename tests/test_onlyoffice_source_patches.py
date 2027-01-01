"""Our changes to ONLYOFFICE's source (register OFFICE-22, OFFICE-23, OFFICE-26): marked with the date, and one function for every way a record moves."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLLOW, STAY, NOTED = ((ROOT / 'integrations/onlyoffice/source' / name).read_text(encoding='utf-8')
                for name in ('10-filter-follows.patch', '15-hidden-rows-stay.patch', '17-only-removed-rows.patch'))


# The compiler gives every property a new short name, but leaves alone what stands in brackets as text or in a variable: range['r1'] finds nothing in the built script, without an
# error. So each bracket that is not a plain place in a list is named here, for its patch, with its reason; the object must keep its names, or be a map that our own code fills by the same key.
BRACKETS = {
    '10-filter-follows.patch': {'maps by row number': ['newRows[row]', 'newRows[newRow]', 'row in newRows', 'res[row]', 'oSortedIndexes[row]', 'inClosedGroups[row]']},
    '18-hidden-rows-keep-theirs.patch': {'a list, by a counted place': ['goneRows[i]']},
    '20-filters-kept.patch': {'a map by the value of a cell, as their own next line': ['Values[isText ? reader.GetString2() : reader.GetLong()]'],
                              'names that ONLYOFFICE keeps (its own exports)': ["window['AscCommonExcel']"], 'a list, by the place just looked up': ['namedSheetViews[index]']},
    '30-headings-stay.patch': {'text read from a file (JSON)': ['oParsed["headerRowCount"]']},
    '38-copy-keeps-to-itself.patch': {'names that ONLYOFFICE keeps, in its own line': ["Asc['editor']"]},
    '40-undo-own-step.patch': {
        'a lock as the server gets it, quoted by them too (getLockInfo)': ['lock["subType"]', 'Element["subType"]', 'Element["type"]'],
        'names that ONLYOFFICE keeps (its own exports)': ['window["Asc"]', '["editor"]', "window['AscCH']", "window['AscCommonExcel']"],
        'maps by a number of a kind of change': ['res[type]', 'INERT_WORKSHEET[type]', 'INERT_AUTOFILTER[type]', 'NOTHING_WORKSHEET[type]', 'NOTHING_WORKBOOK[type]', 'PUT_IN[change.nActionType]', 'FREE_WORKSHEET[type]', 'PROPS_WORKSHEET[type]'],
        'maps by the id of a sheet or cell': ['WithFormulas[sheet]', 'sheets[change.nSheetId]', 'sheets[change.oData.sheetIdTo]', 'sheets[step.change.nSheetId]', 'sheets[step.change.oData.sheetIdTo]',
                                              "removed[change.nSheetId + '|' + change.oData.nRow + '|' + change.oData.nCol]", "removed[item.SheetId + '|' + data.nRow + '|' + data.nCol]", 'places[key]', '[key]'],
        'maps of what listens to a sheet, by ids and places': ['sheetListeners[sheet]', 'Object.values(graph.areaMap)', 'Object.values(elem.listeners)'],
        'maps by the id of a validation': ['own[change.oData.id]', 'own[this.Changes[i].oData.id]'],
        'a map by the id of a sheet, for the last check': ['copies[id]', 'id in copies'],
        'a map by the name of a lock': ['objects[sheet + "|" + id]'],
        'characters in a regular expression, not an access': ['$[0-9]', '$[A-Z]'],
        'lists, by a counted place': ['step[index]', 'Steps[steps]', 'Steps[mid]', 'Segments[lo]', 'ownChanges[index]', 'ownChanges[start]', 'reverseChanges[reverseIndex]', 'aResSerializable[firstChange]',
                                      'Changes[range.Position + range.Length - 1 - reversed.length]', 'Changes[range.Position]', 'Changes[index]', 'ranges[index]'],
        'the search for single cells: maps by its own text of sheet and column (or kind of line)': [
            'Columns[key]', 'Lines[key]', "Lines[dead.s + '|' + ('col' === dead.line ? 'row' : 'col')]", 'Written[column]', "Written[place.s + '|' + place.c1]"],
        'the search for single cells: lists, by a counted place': [
            'all[end]', 'all[hit]', 'all[hit - 1]', 'all[last]', 'all[n]', 'blocks[hit]', 'blocks[n]', 'steps[at]', 'steps[back]', 'sums[base]', 'sums[hit]', 'sums[last + 1]', 'sums[n]'],
        "the server's answer, which ONLYOFFICE reads by this name everywhere": ['result["lock"]', 'data["locks"]', 'Object.keys(data["locks"])', '["user"]', '[key1]', '[key2]'],
    },
    '42-lists-follow.patch': {'characters in a regular expression, not an access': ['$[0-9]', '$[A-Z]'],
                              'lists, by a counted place': ['all[index - 1]', 'formulas[index]', 'starts[index + 1]'],
                              'pairs, first for rows, then for columns': ['reach[axis]', 'isFixed[axis]', 'isOwn[axis]']},
    '47-heading-filled.patch': {'a list by a counted place': ['names[index]'], 'a map by a heading\'s text': ['used[" " + name.toLowerCase()]']},
    '45-rules-follow.patch': {'names that ONLYOFFICE keeps (its own exports)': ['window["Asc"]', '["editor"]', "window['AscCH']"], 'lists, by a counted place': ['before[index]', 'after[index]', 'all[index]', 'all[index - 1]', 'starts[index + 1]', 'Points[History.Index]'],
                              'maps by an id': ['ruleIds[key]', 'listeners[parsed.getListenerId()]', 'listeners[listenerId]', 'listenerId in listeners']},
    '50-own-rules.patch': {'a map by row number': ['heights[bbox.r1]', 'heights[key]', 'Object.keys(heights)']},
    '51-arrays-stay-whole.patch': {'a map by the number of a formula in their own list (setIndexNumber), as in their line beside it': ['checked[parsed._index]']},
    '60-one-pass.patch': {
        'names that ONLYOFFICE keeps (its own exports)': ['window["Asc"]', "window['Asc']", '["editor"]', "window['AscCH']", "window['AscCommonExcel']"],
        'the mark of the server that saves, which ONLYOFFICE asks for by this name everywhere': ['window["NATIVE_EDITOR_ENJINE"]'],
        'maps by the id of a sheet, a formula or a place': ['sheetListeners[sheetId]', 'cellIndex in sheetContainer.cellMap', 'cellMap[cellIndex]', 'areaIndex in sheetContainer.areaMap', 'areaMap[areaIndex]',
                                                            'listenerId in elem.listeners', 'listenerId in listeners', 'listeners[listenerId]', 'listeners[parsed.getListenerId()]', 'listenerId in changed', 'changed[listenerId]', 'changed[parsed.getListenerId()]', 'changed[formula.getListenerId()]'],
        'lists, by a counted place': ['changes[index]', 'Points[this.History.Index]', 'Points[this.History.Index + 1]', 'aUndoRedoElems[index]', 'reverseChanges[index]', 'items[isUndo ? count - 1 - index : index]', 'blocks[mid]', 'blocks[this.next]', 'offsets[this.next]', 'sums[limit + 1]',
                                      'blocks[this.isDelete ? last : from]', 'blocks[this.isDelete ? limit : from]', 'outStack[change.index]', 'outStack[item.index]'],
    },
}
PLACE = re.compile(r'\d+|[ijkz]|[ijkz] [-+] 1|[\w.]+\.length - 1')


def added(patch):
    """The lines a patch adds, without their comments."""
    lines = '\n'.join(line[1:] for line in patch.splitlines() if line.startswith('+') and not line.startswith('+++'))
    return re.sub(r'/\*.*?\*/|^ \* [^\n]*|(?<![:\'"])//[^\n]*', '', lines, flags=re.S | re.M).split('\n')


def brackets(line):
    """Each object[key] of a line, with the object's last name; object?.[key] too."""
    for start in (m.end() - 1 for m in re.finditer(r'(?:[\w$)\]]|\?\.)\[', line)):
        depth = 0
        for end in range(start, len(line)):
            depth += {'[': 1, ']': -1}.get(line[end], 0)
            if not depth:
                yield re.search(r'[\w$]*(?:\?\.)?$', line[:start])[0] + line[start:end + 1]
                break


def renamed(patch, name=''):
    """What the compiler may break in a patch: accesses by a name it does not see, except those listed for this patch."""
    listed = {x for places in BRACKETS.get(name, {}).values() for x in places}
    found = [x for line in added(patch) for x in brackets(line) if not PLACE.fullmatch(x[x.index('[') + 1:-1])]
    for line in added(patch):
        found += re.findall(r'Object\.(?:keys|entries|values)\([^)]*\)|\.hasOwnProperty\([^)]*\)', line)
        found += re.findall(r"""[{,]\s*(?:'\w+'|"\w+")\s*:""", line)
        found += re.findall(r"""(?:'\w+'|"\w+"|[\w$.\])]+) in [\w$.]+""", re.sub(r"""'[^']* [^']*'|"[^"]* [^"]*\"""", "''", line))
    return [x for x in found if x not in listed]


class SourcePatches(unittest.TestCase):
    def test_no_property_is_asked_for_by_text(self):
        # all patches at once, each place once
        found = {path.name: sorted(set(renamed(path.read_text(encoding='utf-8'), path.name))) for path in sorted((ROOT / 'integrations/onlyoffice/source').glob('*.patch'))}
        self.assertGreater(len(found), 10)
        found = {name: places for name, places in found.items() if places}
        self.assertEqual({}, found, '\n' + '\n'.join(f'{name}: {", ".join(places)}' for name, places in found.items()))

    def test_the_check_finds_such_places(self):
        for line in ("range['r1']", 'range[name]', 'a.b[x[i]]', 'get()[key]', 'Object.keys(range)', 'for (let k in range)', "if ('r2' in range)", 'if (name in range)', "range?.['r2']", 'range?.[name]', "{'r1': 2}", 'x.hasOwnProperty(n)'):
            self.assertTrue(renamed('+' + line), line)
        for line in ('ranges[i]', 'a[a.length - 1]', 'let x = [name];', "x = 1;// range['r1'], seen in range", "say('a word in range')"):
            self.assertEqual([], renamed('+' + line), line)
        self.assertEqual([], renamed('+heights[key]', '50-own-rules.patch'))
        self.assertEqual(['heights[key]'], renamed('+heights[key]', '10-filter-follows.patch'))      # allowed there, not here

    def test_our_page_and_our_script_mean_the_same_views(self):
        """Stored private views are left out when a file opens (OFFICE-16): the script knows them by the name our page gives."""
        script = (ROOT / 'integrations/onlyoffice/source/50-own-rules.patch').read_text(encoding='utf-8')
        page = (ROOT / 'integrations/onlyoffice/editor-wopi.ejs').read_text(encoding='utf-8')
        self.assertIn('indexOf("Private - ")', script)
        self.assertIn("var name = 'Private - ' + (", page)

    def test_the_undo_goes_only_with_the_copy_that_keeps_to_itself(self):
        # without 38, what the undo works out on a copy moves the notes on the page too (OFFICE-24)
        names = {path.name for path in (ROOT / 'integrations/onlyoffice/source').glob('*.patch')}
        self.assertLessEqual({'38-copy-keeps-to-itself.patch', '40-undo-own-step.patch'}, names)
        text = (ROOT / 'integrations/onlyoffice/source/38-copy-keeps-to-itself.patch').read_text(encoding='utf-8')
        self.assertEqual(text.count('+\t\t\tworksheetView = wb === this.wb ? wb.oApi.wb.getWorksheetById(nSheetId) : null;'), 9)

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

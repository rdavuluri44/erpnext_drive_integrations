"""A saved sheet view with an empty column filter must not crash the editor (a shared workbook, 20-21 Nov 2026).

ONLYOFFICE 10.0.0 (build 169): CT_NsvFilter.IU() calls `.filter.IU()` on every column filter, but a
column filter may have no filter (saved as <columnFilter ...></columnFilter>), which throws
"Cannot read properties of null (reading 'IU')" and leaves the grid blank for everyone who opens the
file. Two defences: our build of the editor's script keeps no such entry (OFFICE-2,
integrations/onlyoffice/source/20-filters-kept.patch, tried in a real editor by filter_trial.py), and
the repair tool tested here removes them from a saved file.
"""
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations/onlyoffice"))
import sheetview_sanitize as tool  # noqa: E402

VIEW_XML = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<namedSheetViews xmlns="http://schemas.microsoft.com/office/spreadsheetml/2019/namedsheetviews">'
            '<namedSheetView name="Temporary View 1" id="{A}"></namedSheetView>'
            '<namedSheetView name="Private - Asha" id="{B}"><nsvFilter filterId="{C}" tableId="3">'
            '<columnFilter colId="5" id="{D}"></columnFilter>'
            '<columnFilter colId="2" id="{E}"><filter colId="2"><x:filters xmlns:x="u"><x:filter val="v"/></x:filters></filter></columnFilter>'
            '</nsvFilter></namedSheetView></namedSheetViews>')


def make_workbook(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet>cells</worksheet>")
        z.writestr("xl/namedSheetViews/namedSheetView1.xml", VIEW_XML)


class SanitiserTests(unittest.TestCase):
    def test_removes_only_the_empty_column_filter_and_keeps_everything_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "a.xlsx", Path(tmp) / "b.xlsx"
            make_workbook(src)
            self.assertEqual(tool.inspect(src)["empty_column_filters"], 1)
            changed = tool.sanitize(src, dst)
            self.assertEqual(changed, ["xl/namedSheetViews/namedSheetView1.xml"])
            self.assertEqual(tool.inspect(dst)["empty_column_filters"], 0)
            with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst) as b:
                self.assertEqual(a.read("xl/worksheets/sheet1.xml"), b.read("xl/worksheets/sheet1.xml"))
                text = b.read("xl/namedSheetViews/namedSheetView1.xml").decode()
            self.assertIn('name="Private - Asha"', text)       # views and their real filters stay
            self.assertIn('<x:filter val="v"/>', text)
            self.assertIn('name="Temporary View 1"', text)        # shells stay unless asked

    def test_temporary_shells_removed_only_on_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "a.xlsx", Path(tmp) / "b.xlsx"
            make_workbook(src)
            tool.sanitize(src, dst, temporary=True)
            self.assertNotIn("Temporary View", zipfile.ZipFile(dst).read("xl/namedSheetViews/namedSheetView1.xml").decode())

    def test_a_clean_workbook_is_copied_unchanged_and_the_input_is_never_modified(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, mid, dst = Path(tmp) / "a.xlsx", Path(tmp) / "b.xlsx", Path(tmp) / "c.xlsx"
            make_workbook(src)
            before = src.read_bytes()
            tool.sanitize(src, mid)
            self.assertEqual(tool.sanitize(mid, dst), [])
            self.assertEqual(src.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

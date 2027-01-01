"""The trials on a real site (tools/new_site, tools/form_copy_trial) run for many minutes before their later steps: a name no import or assignment
makes would stop them only there. Here every name they read is looked up beforehand. Written with AI assistance (Claude)."""
import builtins
import symtable
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = [file for folder in ('tools/new_site', 'tools/form_copy_trial') for file in sorted((ROOT / folder).glob('*.py'))]
KNOWN = set(dir(builtins)) | {'__file__'}


def unknown(text, name='x.py'):
    """The names that are read as global ones in this source and made nowhere in it."""
    top, read, made = symtable.symtable(text, name, 'exec'), set(), set()

    def look(table):
        for each in table.get_symbols():
            if each.is_assigned() or each.is_imported() or each.is_namespace():
                if table is top or each.is_declared_global():
                    made.add(each.get_name())
            if each.is_referenced() and (table is top or each.is_global()):
                read.add(each.get_name())
        for child in table.get_children():
            look(child)
    look(top)
    return sorted(read - made - KNOWN)


class TheTrials(unittest.TestCase):
    def test_every_name_they_read_is_made(self):
        self.assertGreater(len(FILES), 10)
        self.assertEqual({file.name: found for file in FILES if (found := unknown(file.read_text(encoding='utf-8')))}, {})

    def test_an_import_inside_another_function_does_not_count(self):
        self.assertEqual(unknown('import os\ndef a():\n    import json\n    return json, os\ndef b():\n    return json'), ['json'])


if __name__ == '__main__':
    unittest.main()

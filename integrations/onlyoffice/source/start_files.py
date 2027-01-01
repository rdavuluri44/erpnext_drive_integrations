#!/usr/bin/env python3
"""Our copies of a few files of the editors' start page (ONLYOFFICE web-apps), each with the parts it builds on named (P61, register OFFICE-37).

    start_files.py make APPS     APPS: the image's own web-apps/apps folder, or only these files of it. Writes ../editor/start
    start_files.py proves        are the files kept there the image's own and nothing but our two additions?

The browser fetches the parts of the page one by one. A part runs as soon as those it names are there; these build on one they do not name, and when they
come first the file never opens. Each gets the missing names at the end of its list, and one line that says it was changed (AGPL v3).
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent / 'editor/start'
IMAGE = json.loads((HERE.parent / 'filter-view-check.json').read_text(encoding='utf-8'))['image']      # the editor image we pin
BASE, WINDOW, UTILS, DESKTOP = (f'common/main/lib/{part}' for part in ('component/BaseView', 'component/Window', 'util/utils', 'controller/Desktop'))
# the list as it stands in their file, or its end, and what is added to it
EMPTY = 'define([], function'
FILES = {
    'common/main/lib/component/ColorPaletteExt.js': (EMPTY, [BASE]),
    'common/main/lib/component/HSBColorPicker.js': (EMPTY, [BASE]),
    'common/main/lib/component/MaskedField.js': (EMPTY, [BASE]),
    'common/main/lib/component/TextareaField.js': (EMPTY, [BASE]),
    'common/main/lib/component/DimensionPicker.js': (f"define([\n    '{BASE}'\n], function", [UTILS]),
    'common/main/lib/component/ComboBoxFonts.js': ("define([\n    'common/main/lib/component/ComboBox'\n], function", [UTILS, DESKTOP]),
    'common/main/lib/view/ExtendedColorDialog.js': ("define([\n    'text!common/main/lib/template/ExtendedColorDialog.template',\n    'common/main/lib/component/HSBColorPicker',\n"
                                                    "    'common/main/lib/component/MaskedField'\n], function", [WINDOW]),
    'pdfeditor/main/app/view/FormSettings.js': ("define([\n    'text!pdfeditor/main/app/template/FormSettings.template'\n], function", [BASE]),
    'documenteditor/main/app/controller/Main.js': ("    'common/main/lib/component/RadioBox',\n], function", [UTILS]),
    'presentationeditor/main/app/controller/Main.js': ("    'common/main/lib/view/UserNameDialog',\n], function", [UTILS]),
}
SAID = '/* Changed on 31 December 2026: names every part it builds on. The change: integrations/onlyoffice/source/start_files.py, github.com/rdavuluri44/erpnext_drive_integrations */\n'


def longer(theirs, more):
    """Their list with ours at its end: the first ones are handed to the function in their order."""
    tail = '], function'
    inside = theirs[:-len(tail)].rstrip('\n').rstrip(',')
    return inside + ('' if inside.endswith('[') else ',') + '\n' + ',\n'.join(f"    '{name}'" for name in more) + '\n' + tail


def changed(name, text):
    theirs, more = FILES[name]
    assert text.count(theirs) == 1 and SAID not in text, name + ': not the file this was made for'
    return SAID + text.replace(theirs, longer(theirs, more))


def original(name, text):
    """Their file again: ours without our two additions."""
    theirs, more = FILES[name]
    assert text.startswith(SAID) and text.count(longer(theirs, more)) == 1, name + ': not made by this script'
    return text[len(SAID):].replace(longer(theirs, more), theirs)


def checksum(text):
    return hashlib.sha256(text.encode()).hexdigest()


def read(path):
    return path.read_bytes().decode()


def make(apps):
    sums = {}
    other = [name for name, (theirs, _) in FILES.items() if not (Path(apps) / name).is_file() or read(Path(apps) / name).count(theirs) != 1]
    if other:                                                 # nothing is written, and every one of them is said at once
        raise SystemExit('not the list this was made for:\n' + '\n'.join(other))
    for name in FILES:
        own = read(Path(apps) / name)
        ours = changed(name, own)
        assert original(name, ours) == own
        (KIT / name).parent.mkdir(parents=True, exist_ok=True)
        (KIT / name).write_bytes(ours.encode())
        sums[name] = {'image': checksum(own), 'ours': checksum(ours)}
    (KIT / 'files.json').write_bytes((json.dumps({'docker_image': IMAGE, 'files': sums}, indent=2) + '\n').encode())


def proves(kit=KIT):
    """What is wrong with the kept files, as a list."""
    record = json.loads(read(kit / 'files.json'))
    there = {p.relative_to(kit).as_posix() for p in kit.rglob('*') if p.is_file()} - {'files.json'}
    wrong = [] if record['docker_image'] == IMAGE else ['made for another image']
    wrong += [name + ': more or less than the list says' for name in sorted(there ^ set(FILES)) + sorted(set(record['files']) ^ set(FILES))]
    for name in sorted(there & set(FILES) & set(record['files'])):
        text = read(kit / name)
        if checksum(text) != record['files'][name]['ours'] or checksum(original(name, text)) != record['files'][name]['image']:
            wrong.append(name + ': not the image\'s own with our additions')
    return wrong


if __name__ == '__main__':
    if sys.argv[1:2] == ['make'] and len(sys.argv) == 3:
        make(sys.argv[2])
    elif sys.argv[1:] != ['proves']:
        raise SystemExit(__doc__)
    said = proves()
    print('\n'.join(said) or f'{len(FILES)} files: the image\'s own with our additions, nothing else')
    raise SystemExit(1 if said else 0)

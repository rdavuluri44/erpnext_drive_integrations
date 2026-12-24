"""P253: the "Visible cells" plugin for ONLYOFFICE spreadsheets.

Runs the JavaScript unit tests of its logic (tests/onlyoffice_visiblecells.test.js) and checks that the plugin
folder is complete and wired into the editor stack: its config, the icons the config names, the mount that puts it
into the editor's plugin folder, and the register entry that reminds us to re-check it at every editor upgrade.
"""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'integrations/onlyoffice/plugins/visiblecells'
TARGET = '/var/www/onlyoffice/documentserver/sdkjs-plugins/visiblecells'
sys.path.insert(0, str(ROOT / 'tools'))
import runtime_mounts  # noqa: E402


class VisibleCellsPlugin(unittest.TestCase):
    def test_logic(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed (CI runs these tests with Node 24)')
        result = subprocess.run([node, '--test', str(ROOT / 'tests/onlyoffice_visiblecells.test.js')],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_config(self):
        config = json.loads((PLUGIN / 'config.json').read_text(encoding='utf-8'))
        self.assertRegex(config['guid'], r'^asc\.\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}$')
        self.assertRegex(config['version'], r'^\d+\.\d+\.\d+$')
        variation = config['variations'][0]
        self.assertEqual(variation['type'], 'background')       # starts with the document, no button needed
        self.assertEqual(variation['EditorsSupport'], ['cell'])
        self.assertIn('onContextMenuShow', variation['events'])
        self.assertIn('onContextMenuClick', variation['events'])
        self.assertTrue((PLUGIN / variation['url']).is_file())
        # the icon template expands to light and dark icons at every scale
        for theme in ('light', 'dark'):
            for scale in ('', '@1.25x', '@1.5x', '@1.75x', '@2x'):
                self.assertTrue((PLUGIN / f'resources/{theme}/icon{scale}.png').is_file(), (theme, scale))
        for scale in ('', '@1.25x', '@1.5x', '@1.75x', '@2x'):
            self.assertTrue((PLUGIN / variation['store']['icons']['light'] / f'icon{scale}.png').is_file())

    def test_pages_load_the_local_runtime_and_their_scripts(self):
        for page in ('index.html', 'paste.html', 'spaces.html'):
            text = (PLUGIN / page).read_text(encoding='utf-8')
            # installed on the document server: the runtime one folder up (no download from the internet)
            self.assertIn('src="../v1/plugins.js"', text)
            for script in re.findall(r'src="(scripts/[^"]+)"', text):
                self.assertTrue((PLUGIN / script).is_file(), script)

    def test_no_private_details_in_the_plugin(self):
        # the plugin is also offered upstream: no host names, mail addresses or our deployment's details
        for path in PLUGIN.rglob('*'):
            if path.suffix in ('.js', '.html', '.json', '.md'):
                text = path.read_text(encoding='utf-8')
                # www.w3.org/2000/svg: the SVG namespace of the colour filter (P275), not an address that is called
                self.assertNotRegex(text, r'https?://(?!onlyoffice\.github\.io|api\.onlyoffice\.com|www\.gnu\.org|'
                                          r'www\.w3\.org/2000/svg\b)',
                                    path.name)
                self.assertNotRegex(text, r'[\w.+-]+@[\w-]+\.[\w.]+', path.name)

    def test_mounted_into_the_editor(self):
        compose = json.loads((ROOT / 'deployment/stacks/editor-onlyoffice.compose.json').read_text())
        volumes = compose['services']['onlyoffice']['volumes']
        mounts = json.loads((ROOT / 'deployment/stacks/mounts.json').read_text())
        entry = next(m for m in mounts if m['target'] == TARGET)
        self.assertEqual(entry['stack'], 'editor')
        self.assertEqual(entry['source_kind'], 'directory')
        self.assertIn('${RUNTIME_ROOT:?Set RUNTIME_ROOT}/mounts/' + entry['path'] + ':' + TARGET + ':ro', volumes)
        self.assertEqual(runtime_mounts.source_of(entry), 'integrations/onlyoffice/plugins/visiblecells')

    def test_empty_value_clears_contents_only(self):
        # P272: Clear() would also drop formatting, comments, validation and conditional formatting
        code = (PLUGIN / 'scripts/code.js').read_text(encoding='utf-8')
        self.assertIn('.ClearContents()', code)
        self.assertNotRegex(code, r'\.Clear\(\)')

    def test_p272_scripts_loaded_after_their_logic(self):
        page = (PLUGIN / 'index.html').read_text(encoding='utf-8')
        order = re.findall(r'src="scripts/([^"]+)"', page)
        self.assertEqual(order, ['core.js', 'filterkeys.js', 'frozenview.js', 'sheetkeys.js', 'selectiontint.js',
                                 'spaces.js', 'code.js'])
        code = (PLUGIN / 'scripts/code.js').read_text(encoding='utf-8')
        self.assertIn('VisibleCellsFilterKeys.attach(editor)', code)
        self.assertIn('watchFrozenView(editor)', code)
        # P275: no key tips after Alt with ONLYOFFICE's own sheet, list and filter keys
        self.assertIn('VisibleCellsSheetKeys.attach(editor', code)

    def test_p275_colour_after_alt_semicolon_changes_nothing_in_the_file(self):
        # owner, 23 December 2026: "build it how i asked" (purple, then green after the command); the note of
        # 20 December 2026 is gone
        code = (PLUGIN / 'scripts/code.js').read_text(encoding='utf-8')
        self.assertIn("if (done === 'ok' && tint) {", code)
        self.assertIn('tint.selected();', code)
        self.assertIn('VisibleCellsTint.attach(editor', code)
        # attached before the keys of code.js, which stop Ctrl+D and the paste
        self.assertLess(code.index('VisibleCellsTint.attach(editor'), code.index("editor.addEventListener('keydown', onKey"))
        self.assertNotIn('showNote', code)
        self.assertNotIn('visibleRowsNote', (PLUGIN / 'scripts/core.js').read_text(encoding='utf-8'))
        tint = (PLUGIN / 'scripts/selectiontint.js').read_text(encoding='utf-8')
        # only a CSS filter on the editor's selection canvas: nothing written into the cells or the file
        self.assertIn("var OVERLAY_ID = 'ws-canvas-overlay';", tint)
        for writes in ('callCommand', 'executeMethod', 'SetFillColor', 'SetValue', 'Select(', 'getContext'):
            self.assertNotIn(writes, tint)
        # colours and times at the top of the file
        self.assertIn('var PURPLE = { r: 150, g: 70, b: 220 };', tint)
        self.assertIn('var GREEN = { r: 40, g: 175, b: 90 };', tint)
        keys = (PLUGIN / 'scripts/sheetkeys.js').read_text(encoding='utf-8')
        self.assertNotIn('postMessage', keys)
        self.assertNotIn('asc_showWorksheet', keys)

    def test_p275_extra_spaces_as_agreed_and_marked_temporary(self):
        # owner, 23 December 2026: "1= go, but if the spaces are deliberate for alignment, let user press 'undo' so the
        # spaces remain / 2= for remove, give selection dots ..."; screens agreed 24 December 2026
        logic = (PLUGIN / 'scripts/spaces.js').read_text(encoding='utf-8')
        for text in ("title: 'Extra spaces'", "none: 'No extra spaces in the selected cells.'",
                     "failed: 'Nothing was changed. Try again.'", "' extra spaces at the start or end.'",
                     "' cleaned. Ctrl+Z brings them back.'", "var NOTE_MS = 2000;"):
            self.assertIn(text, logic)
        self.assertIn('ONLYOFFICE/DocumentServer#4041', logic)  # temporary: removed when ONLYOFFICE fixes it
        page = (PLUGIN / 'spaces.html').read_text(encoding='utf-8')
        for button in ('>Review<', '>Not now<', '>Clean ticked<', '>Cancel<'):
            self.assertIn(button, page)
        window_script = (PLUGIN / 'scripts/spaceswindow.js').read_text(encoding='utf-8')
        self.assertNotIn('innerHTML', window_script)  # cell text is shown as text only
        self.assertIn('box.checked = true;', window_script)  # all lines ticked
        code = (PLUGIN / 'scripts/code.js').read_text(encoding='utf-8')
        self.assertIn('spaces.attachTyping(editor, trimTypedCell)', code)
        self.assertIn("plugin.attachContextMenuClickEvent('visiblecells-spaces', reviewSelectedSpaces);", code)
        self.assertIn('if (spaces && !viewOnly()) {', code)
        # one command for every cleaning: one Ctrl+Z brings the cells back
        self.assertIn('run(spaces.cleanCommand, { areas: scan.areas, lines: lines }, true)', code)
        register = (ROOT / 'docs/upstream-customizations.md').read_text(encoding='utf-8')
        entry = register[register.index('### OFFICE-12 '):]
        entry = entry[:entry.index('\n### ', 1)]
        self.assertIn('https://github.com/ONLYOFFICE/DocumentServer/issues/4041', entry)
        self.assertIn('- **Workaround to retire:** yes', entry)
        watch = json.loads((ROOT / 'deployment/upstream-watch.json').read_text(encoding='utf-8'))
        self.assertTrue(any('OFFICE-12' in s.get('workaround', '') for s in watch['sources'].values()))

    def test_register_entry(self):
        register = (ROOT / 'docs/upstream-customizations.md').read_text(encoding='utf-8')
        self.assertIn('Visible cells', register)
        self.assertIn('P253', register)


if __name__ == '__main__':
    unittest.main()

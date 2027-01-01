"""The islands (page pieces built with Vue) a form may name: the list of the trial "New site" and the check of a real image (BUILD-6).
Written with AI assistance (Claude)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    spec = importlib.util.spec_from_file_location('its_' + Path(path).stem, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# As Frappe HR 16.62.1 and ERPNext 16.64.2 write theirs.
BUILD = '''import { buildIslands } from "@framework/ui/vite/island";

await buildIslands({
  app: "%s",
  root: import.meta.dirname,
  entries: {
    "%s": "src/one.js",
    '%s': 'src/two.js',
  },
  production: process.argv.includes("--production"),
});
'''


class TheTrialsList(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.apps = Path(folder.name)
        self.listed = load('tools/new_site/islands.py').listed

    def put(self, path, text=''):
        file = self.apps / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding='utf-8')

    def test_what_the_apps_build_is_listed(self):
        self.put('hrms/islands/build-islands.mjs', BUILD % ('hrms', 'hrms.employee_profile', 'hrms.organizational_chart'))
        self.put('erpnext/islands/build.js', BUILD % ('erpnext', 'erpnext.project_overview', 'erpnext.project_costing'))
        self.put('some/some/desk/page/a_page/a_page.island.js')
        self.put('frappe/esbuild/build-cleanup.js', 'nothing of it')
        lines = self.listed(self.apps)
        self.assertEqual(set(lines), {'hrms.employee_profile.island.js', 'hrms.organizational_chart.island.js', 'erpnext.project_overview.island.js',
                                      'erpnext.project_costing.island.js', 'some.page.a-page.island.js'})
        self.assertEqual(lines['hrms.employee_profile.island.js'].split('/')[:3], ['', 'assets', 'hrms'])   # Frappe reads the app in it

    def test_a_build_file_written_in_another_way_stops_the_trial(self):
        self.put('hrms/islands/build-islands.mjs', 'await buildIslands({ app: "hrms", entries })')
        with self.assertRaises(SystemExit):
            self.listed(self.apps)


class TheImage(unittest.TestCase):
    def setUp(self):
        self.tool = load('tools/verify_erp_assets.py')

    def test_a_form_that_names_an_island_the_image_lacks(self):
        fields = [('Employee', 'employee_profile', 'hrms.employee_profile'), ('Project', 'overview', 'erpnext.project_overview'), ('Task', 'x', None)]
        said = self.tool.islands_missing(fields, {'erpnext.project_overview'})
        self.assertEqual(len(said), 2)
        self.assertIn('hrms.employee_profile (Employee.employee_profile)', said[0])
        self.assertEqual(self.tool.islands_missing(fields[:2], {'erpnext.project_overview', 'hrms.employee_profile'}), [])

    def test_the_list_of_the_image_before_in_the_cache(self):
        self.assertEqual(self.tool.old_list(None, {'a': 'b'}), [])
        self.assertEqual(self.tool.old_list({'a': 'b'}, {'a': 'b'}), [])
        self.assertEqual(len(self.tool.old_list({'a': 'old'}, {'a': 'b'})), 1)


if __name__ == '__main__':
    unittest.main()

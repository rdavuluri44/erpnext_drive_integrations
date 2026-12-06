"""P164: Gotenberg is reachable only by Paperless (GHSA-3v3v-7mvv-p8cw, no fix in 8.x).

A signed document makes Gotenberg's LibreOffice send requests outside its deny lists, with injected lines. So
Gotenberg sits only on its own stack's internal network and on one internal network shared with Paperless, its
only caller. These tests keep it that way: nothing else may join the documents network, Gotenberg may not join
another network, and a profile cannot add one.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import prepare_runtime as pr  # noqa: E402

STACKS = ROOT / 'deployment' / 'stacks'


def stack(name):
    return json.loads((STACKS / (name + '.compose.json')).read_text(encoding='utf-8'))


class RepositoryStacks(unittest.TestCase):
    def test_only_paperless_and_gotenberg_join_the_documents_network(self):
        members = set()
        for path in sorted(STACKS.glob('*.compose.json')):
            project = path.name.split('.')[0]
            for name, service in json.loads(path.read_text(encoding='utf-8')).get('services', {}).items():
                if 'documents' in (service.get('networks') or {}):
                    members.add((project, name))
        self.assertEqual(members, pr.DOCUMENTS_MEMBERS)

    def test_gotenberg_is_on_no_shared_network_but_the_documents_one(self):
        gotenberg = stack('processing')['services']['gotenberg']
        self.assertEqual(set(gotenberg['networks']), {'default', 'documents'})
        self.assertEqual(gotenberg['networks']['documents']['aliases'], ['office-gotenberg', 'processing-gotenberg'])
        for project in ('processing', 'dms'):
            self.assertEqual(pr.isolation_problems(stack(project), project), [])

    def test_the_documents_network_is_internal_and_owned_by_dms(self):
        dms, processing = stack('dms')['networks']['documents'], stack('processing')['networks']['documents']
        self.assertIs(dms.get('internal'), True, 'no way out of the documents network')
        self.assertNotIn('external', dms, 'DMS is deployed before processing, so it creates the network')
        self.assertIs(processing.get('external'), True)
        self.assertEqual(dms['name'], processing['name'])
        self.assertIn('${DOCUMENTS_NETWORK', dms['name'])
        self.assertIs(stack('processing')['networks']['default'].get('internal'), True)

    def test_chromium_allow_list_is_anchored(self):
        command = stack('processing')['services']['gotenberg']['command']
        allow = [c for c in command if c.startswith('--chromium-allow-list=')]
        self.assertEqual(allow, ['--chromium-allow-list=^file:///tmp/.*'])
        self.assertIn('--chromium-disable-javascript=true', command)
        self.assertFalse(any('allow-file-access-from-files' in c for c in command))


class Guard(unittest.TestCase):
    def test_another_service_on_the_documents_network_is_refused(self):
        compose = {'services': {'tika': {'networks': {'default': {}, 'documents': {}}}}}
        self.assertEqual(pr.isolation_problems(compose, 'processing'),
                         ['processing/tika may not join the documents network'])

    def test_gotenberg_on_the_workspace_network_is_refused(self):
        compose = {'services': {'gotenberg': {'networks': {'default': {}, 'documents': {}, 'workspace': {}}}}}
        self.assertTrue(pr.isolation_problems(compose, 'processing'))

    def test_a_legacy_network_from_the_profile_is_refused_too(self):
        compose = {'services': {'gotenberg': {'networks': {'default': {}, 'documents': {}, 'office_legacy': {}}}}}
        self.assertIn('office_legacy', pr.isolation_problems(compose, 'processing')[0])

    def test_network_name(self):
        self.assertEqual(pr.documents_network({'network': 'cloud-test-workspace'}), 'cloud-test-workspace-documents')
        self.assertEqual(pr.documents_network({'network': 'w', 'documents_network': 'docs-net'}), 'docs-net')
        for bad in ('w', 'bad name', ''):
            with self.assertRaises(ValueError):
                pr.documents_network({'network': 'w', 'documents_network': bad} if bad else {'network': ''})


if __name__ == '__main__':
    unittest.main()

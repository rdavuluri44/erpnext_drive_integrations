"""P124: the licence guard. A licence change to one we do not accept is a hold (stay on our version, part ways);
a change to a stronger copyleft goes to the owner; the recorded holds keep their pins. No network."""
import datetime
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import upstream_watch as uw  # noqa: E402

POLICY = json.loads((ROOT / 'deployment/licence-policy.json').read_text())
TODAY = datetime.date(2026, 11, 30)


class FakeWatch(uw.Watch):
    """GitHub answers by exact path; a missing path is a 404, as GitHub answers for an unknown ref."""

    def __init__(self, answers):
        super().__init__()
        self.answers, self.asked = answers, []

    def github(self, path):
        self.asked.append(path)
        if path not in self.answers:
            raise urllib.error.HTTPError(path, 404, 'Not Found', {}, io.BytesIO(b''))
        return self.answers[path]


def component(**fields):
    return {'key': 'example', 'name': 'Example', 'github': 'example/app', 'version': '2.0.0',
            'exposure': 'internal', **fields}


def lic(spdx):
    return {'license': {'spdx_id': spdx}}


class JudgeTests(unittest.TestCase):
    def test_a_licence_we_do_not_accept_is_a_hold(self):
        for new in ('BUSL-1.1', 'SSPL-1.0', 'Elastic-2.0', 'NOASSERTION', 'none'):
            severity, recommendation, reason, urgent = uw.judge_licence(POLICY, 'Apache-2.0', new)
            self.assertEqual((severity, recommendation, urgent), ('high', 'hold', True), new)
            self.assertIn('part ways', reason)

    def test_stronger_copyleft_goes_to_the_owner(self):
        self.assertEqual(uw.judge_licence(POLICY, 'MIT', 'AGPL-3.0')[:2], ('medium', 'schedule'))
        self.assertEqual(uw.judge_licence(POLICY, 'GPL-3.0', 'AGPL-3.0-only')[:2], ('medium', 'schedule'))

    def test_same_or_weaker_is_fine(self):
        self.assertEqual(uw.judge_licence(POLICY, 'AGPL-3.0', 'Apache-2.0')[:2], ('low', 'ignore'))
        self.assertEqual(uw.judge_licence(POLICY, 'MIT', 'BSD-3-Clause')[:2], ('low', 'ignore'))

    def test_every_licence_in_the_policy_is_in_one_group_only(self):
        seen = [s for group in POLICY['suitable'].values() for s in group]
        self.assertEqual(len(seen), len(set(seen)))
        for bad in ('BUSL-1.1', 'SSPL-1.0', 'Elastic-2.0', 'RSALv2', 'NOASSERTION', 'other', 'none'):
            self.assertIsNone(uw.licence_rank(POLICY, bad))


class WatchLicenceTests(unittest.TestCase):
    def run_check(self, answers, c=None, policy=POLICY, licences=None):
        watch = FakeWatch(answers)
        findings = uw.check(watch, c or component(), TODAY, set(), licences if licences is not None else {}, True,
                            policy)
        return [f for f in findings if f['id'].startswith('licence:')], watch

    def test_newest_release_relicensed_is_an_urgent_hold(self):
        answers = {'/repos/example/app/releases?per_page=50': [{'tag_name': 'v3.0.0', 'body': ''}],
                   '/repos/example/app': lic('BUSL-1.1'),
                   '/repos/example/app/license?ref=2.0.0': lic('Apache-2.0'),
                   '/repos/example/app/license?ref=v3.0.0': lic('BUSL-1.1')}
        found, _ = self.run_check(answers)
        self.assertEqual(len(found), 2)  # default branch and the newest release
        for f in found:
            self.assertEqual((f['recommendation'], f['severity'], f['urgent']), ('hold', 'high', True))
            self.assertIn('our version is under Apache-2.0', f['title'])
        self.assertIn('Hold', uw.render('daily digest', TODAY, found))

    def test_a_sub_module_tag_is_not_the_apps_newest_release(self):
        """Seen on the test VM, 30 November 2026: Element Web's repository also tags module/banner/v2.2.0."""
        answers = {'/repos/example/app/releases?per_page=50': [{'tag_name': 'module/banner/v2.2.0', 'body': ''},
                                                               {'tag_name': 'v2.0.1', 'body': ''}],
                   '/repos/example/app': lic('AGPL-3.0'), '/repos/example/app/license?ref=2.0.0': lic('AGPL-3.0'),
                   '/repos/example/app/license?ref=v2.0.1': lic('AGPL-3.0'),
                   '/repos/example/app/license?ref=module%2Fbanner%2Fv2.2.0': lic('NOASSERTION')}
        found, watch = self.run_check(answers)
        self.assertEqual(found, [])
        self.assertIn('/repos/example/app/license?ref=v2.0.1', watch.asked)
        for tag in ('1.2.3', 'v1.2.3', 'version/2026.8.7', 'release-1.2', 'V2.0'):
            self.assertTrue(uw.release_tag(tag), tag)
        for tag in ('module/banner/v2.2.0', '@scope/pkg@1.0.0', 'helm-chart-1.0', 'docs-v3'):
            self.assertFalse(uw.release_tag(tag), tag)
        # a repository of several apps (bitwarden/clients): only our app's tags count, by their prefix
        self.assertEqual(uw.ours_tag('browser-v2026.12.0', 'browser-v'), '2026.12.0')
        self.assertTrue(uw.release_tag(uw.ours_tag('browser-v2026.12.0', 'browser-v')))
        self.assertIsNone(uw.ours_tag('desktop-v2026.12.1', 'browser-v'))
        self.assertEqual(uw.ours_tag('v1.2.3'), 'v1.2.3')

    def test_pinned_commit_is_the_reference(self):
        c = component(version=None, commit='c' * 40, branch='develop')
        answers = {'/repos/example/app': lic('GPL-3.0'), '/repos/example/app/license?ref=' + 'c' * 40: lic('MIT')}
        found, watch = self.run_check(answers, c)
        self.assertEqual([f['recommendation'] for f in found], ['schedule'])  # MIT to GPL: owner reviews
        self.assertIn('/repos/example/app/license?ref=' + 'c' * 40, watch.asked)

    def test_unchanged_licence_gives_no_finding(self):
        answers = {'/repos/example/app/releases?per_page=50': [{'tag_name': 'v2.1.0', 'body': ''}],
                   '/repos/example/app': lic('MIT'), '/repos/example/app/license?ref=2.0.0': lic('MIT'),
                   '/repos/example/app/license?ref=v2.1.0': lic('MIT')}
        self.assertEqual(self.run_check(answers)[0], [])

    def test_unknown_ref_falls_back_to_what_was_seen_before(self):
        answers = {'/repos/example/app': lic('SSPL-1.0')}  # no tag 2.0.0 on GitHub (404)
        found, _ = self.run_check(answers, licences={'example/app': 'AGPL-3.0'})
        self.assertEqual([(f['recommendation'], f['urgent']) for f in found], [('hold', True)])

    def test_recorded_hold_turns_newer_releases_into_hold(self):
        policy = {**POLICY, 'holds': {'example': {'last_suitable': '2.0.0', 'licence': 'BUSL-1.1',
                                                  'since': '2026-12-01'}}}
        answers = {'/repos/example/app/releases?per_page=50': [{'tag_name': 'v2.0.1', 'body': ''}],
                   '/repos/example/app/security-advisories': []}
        watch = FakeWatch(answers)
        findings = uw.check(watch, component(), TODAY, set(), {}, False, policy)
        release = [f for f in findings if f['id'].startswith('release:')]
        self.assertEqual([f['recommendation'] for f in release], ['hold'])
        self.assertIn('stay on 2.0.0', release[0]['reason'])

    def test_without_a_policy_the_old_behaviour_stays(self):
        found, _ = self.run_check({'/repos/example/app': lic('BUSL-1.1')}, policy=None,
                                  licences={'example/app': 'MIT'})
        self.assertEqual([f['recommendation'] for f in found], ['schedule'])


class RecordedHoldsTests(unittest.TestCase):
    """A component on hold may not move past its last suitable version in this repository."""

    def test_pins_stay_at_or_below_their_hold(self):
        items, _ = uw.inventory(ROOT, {})
        by_key = {}
        for item in items:
            by_key.setdefault(item['key'], []).append(item)
        for key, hold in POLICY['holds'].items():
            self.assertIn(key, by_key, key + ' is on hold but no longer pinned: remove the hold or fix the key')
            limit = hold['last_suitable']
            for item in by_key[key]:
                if item.get('commit') and len(limit) == 40:
                    self.assertEqual(item['commit'], limit, key + ' moved past its licence hold')
                else:
                    self.assertLessEqual(uw.vkey(item.get('version')), uw.vkey(limit),
                                         key + ' moved past its licence hold')
            for field in ('last_suitable', 'licence', 'since', 'reason'):
                self.assertIn(field, hold, key + ': hold without ' + field)


if __name__ == '__main__':
    unittest.main()

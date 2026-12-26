"""P62: the upstream watch reads the pins, asks public sources (sample answers here, no network) and only
writes digests into its output folder. It never upgrades anything."""
import contextlib
import datetime
import io
import json
import re
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import upstream_watch as uw  # noqa: E402

uw.NVD_DELAY = 0
DIGEST = 'sha256:' + 'a' * 64
TOKEN = 'sample-token-value'
TODAY = datetime.date(2026, 11, 23)  # a Monday


def sample_source(root):
    """A minimal checkout: one ERP app, the mail pin, the build lock, one stack image, one host component."""
    def write(path, value):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(value if isinstance(value, str) else json.dumps(value))
    write('deployment/upstream-lock.json', {
        'frappe': {'url': 'https://github.com/frappe/frappe.git', 'ref': 'v16.1.0', 'commit': 'f' * 40},
        'payments': {'url': 'https://github.com/example/payments.git', 'ref': 'develop', 'commit': 'c' * 40}})
    write('integrations/mail/upstream.json', {'repository': 'https://github.com/example/webmail', 'commit': 'e' * 40,
                                              'version': '1.2.0'})
    write('deployment/build-lock.json', {'frappe_docker': {'url': 'https://github.com/frappe/frappe_docker.git',
                                                           'commit': 'd' * 40}, 'bench_version': '5.0.0',
                                         'node_version': '24.1.0', 'python_image': 'python@' + DIGEST})
    write('deployment/native-clients-lock.json', {'repository': 'https://github.com/example/konnectd', 'commit': 'b' * 40})
    write('deployment/stacks/db.compose.json', {'services': {'db': {'image': 'postgres@' + DIGEST}}})
    write('integrations/mail/overlay/Dockerfile', 'FROM node:24-alpine@' + DIGEST + ' AS builder\n')
    write('deployment/upstream-watch.json', {
        'images': {'postgres@' + DIGEST: '16.2', 'python@' + DIGEST: '3.13.1', 'node@' + DIGEST: '24.1.0'},
        'sources': {
            'frappe': {'osv': {'ecosystem': 'PyPI', 'name': 'frappe'}, 'exposure': 'public',
                       'workaround': 'integrations/example/'},
            'bulwark-webmail': {'exposure': 'public'}, 'frappe_docker': {'branch': 'main', 'exposure': 'build'},
            'frappe-bench': {'exposure': 'build'}, 'node-build': {'exposure': 'build'},
            'ocis-konnectd': {'branch': 'master', 'exposure': 'build'},
            'postgres': {'name': 'PostgreSQL', 'endoflife': 'postgresql', 'nvd': 'cpe:2.3:a:postgresql:postgresql',
                         'exposure': 'internal'},
            'python': {'name': 'Python', 'exposure': 'internal'}, 'node': {'name': 'Node.js', 'exposure': 'build'},
            'coolify': {'name': 'Coolify', 'host': True, 'github': 'coollabsio/coolify', 'exposure': 'tailnet'},
            'ubuntu': {'name': 'Ubuntu', 'host': True, 'exposure': 'public'}}})


def answers(extra_release=False):
    """Public answers keyed by URL fragment, in the shape each source publishes."""
    releases = [{'tag_name': 'v16.2.0', 'html_url': 'https://github.com/frappe/frappe/releases/tag/v16.2.0',
                 'body': 'Security fix for CVE-2026-0001. Breaking: renamed hook.'},
                {'tag_name': 'v16.3.0-rc.1', 'prerelease': True, 'body': ''},
                {'tag_name': 'v17.0.0', 'html_url': 'https://github.com/frappe/frappe/releases/tag/v17.0.0', 'body': ''},
                {'tag_name': 'v15.9.0', 'body': ''}]
    if extra_release:
        releases.insert(0, {'tag_name': 'v16.2.1', 'html_url': 'u', 'body': ''})
    return {
        'known_exploited_vulnerabilities': {'vulnerabilities': [{'cveID': 'CVE-2026-0001'}]},
        '/repos/frappe/frappe/releases': releases,
        '/repos/frappe/frappe/security-advisories': [
            {'ghsa_id': 'GHSA-crit-0001-aaaa', 'cve_id': 'CVE-2026-0001', 'summary': 'Remote code\nexecution <b>',
             'severity': 'critical', 'html_url': 'https://github.com/advisories/GHSA-crit-0001-aaaa',
             'vulnerabilities': [{'vulnerable_version_range': '>= 16.0.0, < 16.1.5', 'patched_versions': '16.1.5'}]},
            {'ghsa_id': 'GHSA-old0-0002-bbbb', 'severity': 'high', 'summary': 'Old flaw',
             'vulnerabilities': [{'vulnerable_version_range': '< 16.0.5', 'patched_versions': '16.0.5'}]},
            {'ghsa_id': 'GHSA-odd0-0003-cccc', 'severity': 'moderate', 'summary': 'Range we cannot read',
             'vulnerabilities': [{'vulnerable_version_range': 'all before the spring release', 'patched_versions': ''}]},
            {'ghsa_id': 'GHSA-past-0004-dddd', 'severity': 'high', 'summary': 'Fixed in an older line only',
             'vulnerabilities': [{'vulnerable_version_range': 'unreadable', 'patched_versions': '15.2.0'}]},
            {'ghsa_id': 'GHSA-open-0007-ffff', 'severity': 'high', 'summary': 'Range without an upper end',
             'vulnerabilities': [{'vulnerable_version_range': '>=16.0.0', 'patched_versions': '16.0.9'}]},
            {'ghsa_id': 'GHSA-unfx-0008-gggg', 'severity': 'medium', 'summary': 'Open range and no fix yet',
             'vulnerabilities': [{'vulnerable_version_range': '>= 15.0.0', 'patched_versions': ''}]},
            {'ghsa_id': 'GHSA-gone-0005-eeee', 'severity': 'critical', 'withdrawn_at': '2026-01-01', 'summary': 'x',
             'vulnerabilities': [{'vulnerable_version_range': '< 99'}]}],
        'api.osv.dev': {'vulns': [
            {'id': 'GHSA-crit-0001-aaaa', 'aliases': ['CVE-2026-0001'], 'summary': 'duplicate of the GitHub advisory',
             'affected': [{'ranges': [{'type': 'ECOSYSTEM', 'events': [{'introduced': '0'}, {'fixed': '16.1.5'}]}]}]},
            {'id': 'PYSEC-2026-7', 'summary': 'Only in OSV', 'database_specific': {'severity': 'LOW'},
             'affected': [{'ranges': [{'type': 'ECOSYSTEM', 'events': [{'introduced': '16.0.0'}, {'fixed': '16.4.0'}]}]}]},
            {'id': 'GHSA-loose-0006', 'summary': 'OSV matched loosely; its ranges say fixed long ago',
             'affected': [{'ranges': [{'type': 'SEMVER', 'events': [{'introduced': '1.0.0'}, {'fixed': '12.0.0'}]}]}]}]},
        '/repos/example/payments/compare/': {'ahead_by': 4, 'html_url': 'https://github.com/example/payments/compare'},
        '/repos/frappe/frappe_docker/compare/': {'ahead_by': 0},
        '/repos/example/konnectd/compare/': {'ahead_by': 0},
        '/repos/example/webmail/releases': [{'tag_name': 'v1.2.0', 'body': ''}],
        '/repos/coollabsio/coolify/releases': [],
        '/repos/coollabsio/coolify/git/matching-refs/tags': [{'ref': 'refs/tags/v4.0.1'}, {'ref': 'refs/tags/v4.1.0-beta.2'}],
        '/security-advisories': [],
        'endoflife.date/api/postgresql.json': [
            {'cycle': '18', 'latest': '18.1', 'eol': '2030-11-14'},
            {'cycle': '16', 'latest': '16.3', 'eol': '2026-12-01'}],
        'services.nvd.nist.gov': {'vulnerabilities': [{'cve': {
            'id': 'CVE-2026-0100', 'descriptions': [{'lang': 'en', 'value': 'Database flaw'}],
            'metrics': {'cvssMetricV31': [{'cvssData': {'baseSeverity': 'MEDIUM'}}]},
            'configurations': [{'nodes': [{'cpeMatch': [{'vulnerable': True, 'versionEndExcluding': '16.3',
                                                         'criteria': 'cpe:2.3:a:postgresql:postgresql:*'}]}]}]}}]},
        '/repos/': {'license': {'spdx_id': 'MIT'}},
    }


class FakeHTTP:
    def __init__(self, routes, fail=()):
        self.routes, self.fail, self.calls = routes, fail, []

    def __call__(self, url, data=None, headers=None):
        self.calls.append((url, data, headers or {}))
        for fragment in self.fail:
            if fragment in url:
                raise urllib.error.URLError('connection refused')
        if data and 'commit' in data:
            return {}  # OSV knows nothing about the sample branch commits
        for fragment, value in self.routes.items():  # first matching fragment wins
            if fragment in url:
                return json.loads(json.dumps(value))
        raise AssertionError('unexpected request ' + url)


class UpstreamWatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.source = Path(self.tmp.name) / 'checkout'
        self.out = Path(self.tmp.name) / 'watch'
        sample_source(self.source)
        self.profile = {'versions': {'coolify': '4.0.0'}}
        self.real_fetch = uw.fetch

    def tearDown(self):
        uw.fetch = self.real_fetch
        self.tmp.cleanup()

    def run_watch(self, http, today=TODAY, profile=None, **kw):
        uw.fetch = http
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = uw.run(self.source, self.out, profile or self.profile, today=today, **kw)
        return code, printed.getvalue()

    def test_versions_compare_and_ranges_are_read(self):
        self.assertGreater(uw.vkey('version/2026.8.6'), uw.vkey('2026.8.5'))
        self.assertEqual(uw.vkey('v1.1'), uw.vkey('1.1.0'))
        self.assertEqual(uw.line(uw.vkey('2026.8.5')), uw.line(uw.vkey('2026.8.6')))
        self.assertNotEqual(uw.line(uw.vkey('16.9')), uw.line(uw.vkey('17.0')))
        self.assertNotEqual(uw.line(uw.vkey('0.15.4')), uw.line(uw.vkey('0.16.0')))
        cases = [('1.3.0', '>= 1.2.0, < 1.4.1', True), ('1.4.1', '>= 1.2.0, < 1.4.1', False),
                 ('1.21.2', '<= 1.21.1', False), ('3.1.0', '3.0–3.3.2', True), ('3.4.0', '3.0 - 3.3.2', False),
                 ('0.15.4', '0.15.4', True), ('0.15.5', '0.15.4', False), ('v16.55.0', '< 16.37.0', False),
                 ('1.0', 'every version', None), ('1.0', '', None), (None, '< 2', None),
                 # P292: a release is not inside a range of its own pre-releases, and is after them
                 ('3.8.0', '>= v3.8.0-rc.1, <= v3.8.0-rc.3', False), ('3.8.0', '>= v3.8.0-rc.1, <= v3.8.0', True),
                 ('3.8.1', '>= v3.8.0-rc.1, <= v3.8.0-rc.3', False), ('3.8.0', '< v3.8.0-rc.2', False),
                 ('3.8.0-rc.1', '>= v3.8.0-rc.1, <= v3.8.0-rc.1', True), ('3.7.17', '>= v3.0.0, <= v3.7.17', True)]
        for version, text, expected in cases:
            self.assertIs(uw.in_range(version, text), expected, (version, text))
        self.assertIs(uw.by_fix('16.56.0', ['15.127.1', '16.60.1']), True)
        self.assertIs(uw.by_fix('1.21.2', ['1.10.0']), False)
        self.assertIs(uw.by_fix('3.4.2', ['v2.20.11']), False)
        self.assertIsNone(uw.by_fix('8.40.0', ['9.4.0']))

    def test_baseline_lists_findings_with_advice_and_writes_only_its_folder(self):
        http = FakeHTTP(answers())
        code, printed = self.run_watch(http)
        self.assertEqual(code, 2, 'an exploited critical flaw on a public component is urgent')
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         ['2026-11-23-baseline.md', 'state.json', 'status.json'])
        self.assertEqual(sorted(p.relative_to(self.source).as_posix() for p in self.source.rglob('*') if p.is_file()),
                         sorted(['deployment/upstream-lock.json', 'integrations/mail/upstream.json',
                                 'deployment/build-lock.json', 'deployment/native-clients-lock.json',
                                 'deployment/stacks/db.compose.json', 'integrations/mail/overlay/Dockerfile',
                                 'deployment/upstream-watch.json']), 'the checkout is never written')
        text = (self.out / '2026-11-23-baseline.md').read_text()
        upgrade_now = text.split('## Upgrade now')[1].split('## Schedule')[0]
        self.assertIn('URGENT: frappe v16.1.0: GHSA-crit-0001-aaaa CVE-2026-0001: Remote code execution &lt;b>', upgrade_now)
        self.assertIn('ACTIVELY EXPLOITED (CISA KEV)', upgrade_now)
        self.assertIn('fixed in: 16.1.5', upgrade_now)
        self.assertEqual(text.count('GHSA-crit-0001-aaaa CVE'), 1, 'OSV duplicate of a GitHub advisory is merged')
        self.assertNotIn('GHSA-old0', text, 'advisory for older versions only is not ours')
        self.assertNotIn('GHSA-past', text, 'fixed only in an older line: a later line has it')
        self.assertNotIn('GHSA-gone', text, 'withdrawn advisories are skipped')
        self.assertNotIn('GHSA-open', text, "an open range with a fix listed ends at the fix")
        self.assertIn('GHSA-unfx-0008-gggg: Open range and no fix yet', text)
        self.assertNotIn('GHSA-loose', text, 'OSV ranges are evaluated, not its loose match')
        self.assertIn('GHSA-odd0-0003-cccc: Range we cannot read', text)
        self.assertIn('our version affected: unknown, check by hand', text)
        self.assertIn('PYSEC-2026-7: Only in OSV', text)
        self.assertIn('newer release in our line: v16.2.0', text)
        self.assertIn('release notes mention breaking changes', text)
        self.assertIn('release notes mention security fixes', text)
        self.assertIn('check whether this retires our workaround: integrations/example/', text)
        self.assertNotIn('rc.1', text, 'pre-releases are not offered')
        ignore_now = text.split('## Ignore for now')[1]
        self.assertIn('new release line: v17.0.0', ignore_now)
        self.assertIn('PostgreSQL 16.2: release line 16 reaches end of life on 2026-12-01', text)
        self.assertIn('PostgreSQL 16.2: newer release in our line: 16.3', text)
        self.assertIn('newer release line: 18', text)
        self.assertIn('CVE-2026-0100: Database flaw', text)
        self.assertIn('fixed in: 16.3', text)
        self.assertIn('Used in: deployment/stacks/db.compose.json', text)
        self.assertIn('4 newer commits on develop', text)
        self.assertIn('Coolify 4.0.0: newer release in our line: v4.0.1', text, 'tags when a project has no releases')
        self.assertNotIn('beta', text)
        self.assertIn('Ubuntu: no version in the profile, not checked', text)
        status = json.loads((self.out / 'status.json').read_text())
        self.assertEqual(status['urgent'], ['advisory:frappe@v16.1.0:GHSA-crit-0001-aaaa'])
        self.assertEqual(status['errors'], [])
        self.assertIn('upstream-watch 2026-11-23:', printed)
        self.assertIn('1 urgent', printed)

    def test_daily_digest_only_when_something_is_new_and_weekly_roll_up(self):
        self.run_watch(FakeHTTP(answers()))
        before = set(p.name for p in self.out.iterdir())
        self.run_watch(FakeHTTP(answers()), today=TODAY + datetime.timedelta(days=1))
        self.assertEqual(set(p.name for p in self.out.iterdir()), before, 'nothing new: no digest')
        self.run_watch(FakeHTTP(answers(extra_release=True)), today=TODAY + datetime.timedelta(days=2))
        daily = (self.out / '2026-11-25.md').read_text()
        self.assertIn('newer release in our line: v16.2.1', daily)
        self.assertNotIn('GHSA-crit', daily, 'the daily digest holds only new findings')
        self.run_watch(FakeHTTP(answers(extra_release=True)), today=TODAY + datetime.timedelta(days=7))
        weekly = (self.out / '2026-W49.md').read_text()
        self.assertIn('weekly roll-up', weekly)
        self.assertIn('GHSA-crit-0001-aaaa', weekly, 'the roll-up shows everything still open')

    def test_false_positive_list_moves_findings_aside(self):
        profile = dict(self.profile, ignore=[{'id': 'CVE-2026-0001', 'reason': 'feature not enabled here'}])
        code, printed = self.run_watch(FakeHTTP(answers()), profile=profile)
        self.assertEqual(code, 0)
        text = (self.out / '2026-11-23-baseline.md').read_text()
        self.assertNotIn('URGENT', text)
        self.assertIn('## Ignored (false-positive list)', text)
        self.assertIn('`advisory:frappe@v16.1.0:GHSA-crit-0001-aaaa`: feature not enabled here', text)

    def test_debian_versions_of_a_package_we_replaced_are_reported(self):
        """THINCLIENT-24: every Debian version other than the one we replaced is a finding; at retire_at or later the
        reason says to drop our build, below it to read the changelog (Debian backports fixes)."""
        c = {'key': 'tpm2-tss', 'name': 'tpm2-tss', 'version': '4.1.7', 'exposure': 'internal', 'workaround': 'REG-1',
             'debian': {'source': 'tpm2-tss', 'suites': ['trixie', 'trixie-security'], 'known': '4.1.3-1.2',
                        'retire_at': '4.1.4'}}
        asked, real = [], uw.fetch_text

        def madison(text):
            def answer(url):
                asked.append(url)
                return text
            return answer
        try:
            uw.fetch_text = madison(' tpm2-tss | 4.1.3-1.2 | trixie | source\n')
            self.assertEqual(uw.check(uw.Watch(), c, TODAY, set(), {}, False), [])
            self.assertIn('package=tpm2-tss', asked[0])
            self.assertIn('s=trixie%2Ctrixie-security', asked[0])
            uw.fetch_text = madison(' tpm2-tss | 4.1.3-1.2 | trixie | source\n'
                                    ' tpm2-tss | 4.1.3-1.2+deb13u1 | trixie-security | source\n'
                                    ' tpm2-tss | 4.1.5-1~deb13u1 | trixie-security | source\n'
                                    ' other | 9.9 | trixie | source\n')
            found = {f['id']: f for f in uw.check(uw.Watch(), c, TODAY, set(), {}, False)}
            self.assertEqual(sorted(found), ['debian:tpm2-tss@4.1.7:trixie-security:4.1.3-1.2+deb13u1',
                                             'debian:tpm2-tss@4.1.7:trixie-security:4.1.5-1~deb13u1'])
            self.assertIn('read its changelog', found['debian:tpm2-tss@4.1.7:trixie-security:4.1.3-1.2+deb13u1']['reason'])
            late = found['debian:tpm2-tss@4.1.7:trixie-security:4.1.5-1~deb13u1']
            self.assertIn('drop our own build', late['reason'])
            self.assertEqual(late['recommendation'], 'schedule')
            self.assertIn('REG-1', ' '.join(late['notes']))
            uw.fetch_text = madison('')
            watch = uw.Watch()
            self.assertEqual(uw.check(watch, c, TODAY, set(), {}, False), [])
            self.assertTrue(any('Debian madison' in e for e in watch.errors), watch.errors)
        finally:
            uw.fetch_text = real

    def test_dry_run_writes_nothing(self):
        code, printed = self.run_watch(FakeHTTP(answers()), dry_run=True)
        self.assertFalse(self.out.exists())
        self.assertIn('=== 2026-11-23-baseline.md', printed)
        self.assertIn('dry run: nothing written', printed)

    def test_a_failing_source_is_reported_and_the_rest_still_checked(self):
        code, printed = self.run_watch(FakeHTTP(answers(), fail=['endoflife.date']))
        self.assertEqual(code, 2)
        status = json.loads((self.out / 'status.json').read_text())
        self.assertEqual(status['errors'], ['PostgreSQL (endoflife.date): <urlopen error connection refused>'.replace('<', '&lt;')])
        self.assertIn('CVE-2026-0100', (self.out / '2026-11-23-baseline.md').read_text())
        self.assertIn('## Sources that failed', (self.out / '2026-11-23-baseline.md').read_text())

    def test_failed_sources_finish_the_run_with_a_warning_not_a_failure(self):
        profile = dict(self.profile, ignore=[{'id': 'CVE-2026-0001', 'reason': 'feature not enabled here'}])
        code, printed = self.run_watch(FakeHTTP(answers(), fail=['endoflife.date']), profile=profile)
        self.assertEqual(code, 3, 'a finished run with a failed source is a warning (3); 1 is left to a broken run')
        status = json.loads((self.out / 'status.json').read_text())
        self.assertEqual(status['exit'], 3)
        self.assertTrue(status['finished_at'].endswith('+00:00'))
        self.assertEqual(len(status['errors']), 1)
        unit = (ROOT / 'deployment' / 'upstream-watch.service.example').read_text()
        self.assertIn('SuccessExitStatus=2 3', unit)
        self.assertIn('--warn-exit 3 --critical-exit 1 2', unit)

    def test_github_limit_stops_github_requests_for_the_run(self):
        http = FakeHTTP(answers())

        def limited(url, data=None, headers=None):
            if 'api.github.com' in url:
                http.calls.append((url, data, headers))
                raise urllib.error.HTTPError(url, 403, 'rate limit exceeded', {'X-RateLimit-Remaining': '0'}, None)
            return http(url, data, headers)
        code, printed = self.run_watch(limited)
        github_calls = [c for c in http.calls if 'api.github.com' in c[0]]
        self.assertEqual(len(github_calls), 1, 'one refused request; the rest are skipped')
        errors = json.loads((self.out / 'status.json').read_text())['errors']
        self.assertTrue(any('request limit reached' in e for e in errors))
        self.assertEqual(code, 2, 'OSV and the exploited list still catch the urgent flaw without GitHub')

    def test_token_is_sent_to_github_only_and_never_written_or_printed(self):
        http = FakeHTTP(answers())
        code, printed = self.run_watch(http, token=TOKEN)
        for url, data, headers in http.calls:
            if 'api.github.com' in url:
                self.assertEqual(headers.get('Authorization'), 'Bearer ' + TOKEN)
            else:
                self.assertNotIn('Authorization', headers, url)
        self.assertNotIn(TOKEN, printed)
        for path in self.out.iterdir():
            self.assertNotIn(TOKEN, path.read_text())

    def test_the_awaited_build_is_reported_the_day_it_appears_in_spite_of_the_decision_to_wait(self):
        """P198: the entry in docs/upstream-findings.json is about the hold, not about the build that ends it."""
        waits = {'finding': 'minimum:cef@156.0.35:156.0.8078.159', 'decided': '2026-11-23', 'disposition': 'wait',
                 'item': 'P198', 'until': '2027-01-07', 'reason': 'with no staff member yet'}
        (self.source / 'docs').mkdir()
        (self.source / 'docs/upstream-findings.json').write_text(json.dumps({'decisions': [waits]}))
        self.with_cef(self.CEF)
        day = TODAY + datetime.timedelta(days=1)

        def http(*builds):
            rows = [{'cef_version': '%s+g0000000+chromium-%s' % b[:2], 'chromium_version': b[1], 'channel': b[2]} for b in builds]
            return FakeHTTP({'cef-builds.spotifycdn.com/index.json': {'windows64': {'versions': rows}}, **answers()})
        quiet, _ = self.run_watch(http(*self.CEF), today=day)
        self.assertFalse((self.out / (str(day) + '.md')).exists(), 'nothing new: no digest')
        before = json.loads((self.out / 'status.json').read_text())['urgent']
        self.assertFalse([i for i in before if 'cef@' in i])
        day += datetime.timedelta(days=1)
        code, _ = self.run_watch(http(*self.CEF, ('156.0.36', '156.0.8078.159', 'stable')), today=day)
        text = (self.out / (str(day) + '.md')).read_text(encoding='utf-8')
        self.assertIn("URGENT: CEF (the Windows client's browser) 156.0.35: newer build of our branch: 156.0.36", text)
        self.assertIn('CEF has the fix we wait for', text)
        self.assertEqual(code, 2, 'an urgent finding: the alert sender tells the admin')
        self.assertIn('release:cef@156.0.35:156.0.36', json.loads((self.out / 'status.json').read_text())['urgent'])

    def with_cef(self, builds, pinned='156.0.35+gee5e2fa+chromium-156.0.8078.149'):
        """The sample checkout with the Windows client's browser pinned, and the publisher's list of builds."""
        lock = self.source / 'integrations/desktop-client/app/cef.lock.json'
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(json.dumps({'version': pinned}))
        path = self.source / 'deployment/upstream-watch.json'
        catalog = json.loads(path.read_text())
        real = json.loads((ROOT / 'deployment/upstream-watch.json').read_text(encoding='utf-8'))
        catalog['sources']['cef'] = {**real['sources']['cef'], 'chromium_minimum': {
            'version': '156.0.8078.159', 'why': 'it fixes CVE-2026-155242 (critical)'}}
        path.write_text(json.dumps(catalog))
        rows = [{'cef_version': '%s+g0000000+chromium-%s' % (cef, chromium), 'chromium_version': chromium, 'channel': channel}
                for cef, chromium, channel in builds]
        self.run_watch(FakeHTTP({'cef-builds.spotifycdn.com/index.json': {'windows64': {'versions': rows}}, **answers()}))
        return (self.out / '2026-11-23-baseline.md').read_text(encoding='utf-8')

    CEF = [('156.0.35', '156.0.8078.149', 'stable'), ('156.0.34', '156.0.8078.129', 'stable'),
           ('150.0.26', '150.0.7871.323', 'stable'), ('160.1.0', '160.0.8195.19', 'beta')]

    def test_the_windows_clients_browser_is_held_until_the_fix_is_in(self):
        text = self.with_cef(self.CEF)
        self.assertIn('Chromium 156.0.8078.149 is below 156.0.8078.159: no release to people', text)
        self.assertIn('CEF has no build of our branch with it yet', text)
        self.assertIn('CVE-2026-155242', text)
        self.assertNotIn(':cef@156.0.35:160', text, 'a beta is no newer branch')
        self.assertNotIn('newer build of our branch', text)

    def test_a_newer_build_of_the_branch_is_named_with_its_chromium(self):
        text = self.with_cef(self.CEF + [('156.0.36', '156.0.8078.159', 'stable'), ('158.0.7', '158.0.8127.108', 'stable')])
        self.assertIn('newer build of our branch: 156.0.36 with Chromium 156.0.8078.159 (ours 156.0.8078.149)', text)
        self.assertIn('CEF has it: 156.0.36', text)
        self.assertIn('newer branch: 158.0.7 with Chromium 158.0.8127.108', text)

    def test_the_hold_ends_when_our_pin_has_the_fix_and_a_missing_build_is_said(self):
        text = self.with_cef(self.CEF, pinned='156.0.36+g0000000+chromium-156.0.8078.159')
        self.assertNotIn('no release to people', text)
        self.assertIn('our build 156.0.36 is not listed', text)

    def test_output_inside_the_checkout_is_refused(self):
        with self.assertRaises(ValueError):
            uw.run(self.source, self.source / 'docs/upstream-watch', self.profile)


class RepositoryInventoryTests(unittest.TestCase):
    def test_every_pinned_image_has_a_recorded_version_and_a_source(self):
        catalog = json.loads((ROOT / 'deployment/upstream-watch.json').read_text())
        items, notices = uw.inventory(ROOT, {'versions': {k: '1.0' for k, v in catalog['sources'].items() if v.get('host')}})
        self.assertEqual(notices, [], 'a digest changed without its version in deployment/upstream-watch.json')
        used = {c['image'] for c in items if c.get('image')}
        self.assertEqual(set(catalog['images']) - used, set(), 'stale image versions in the catalog')
        for c in items:
            self.assertTrue(any(c.get(k) for k in ('github', 'endoflife', 'osv', 'nvd')), c['key'] + ' has no source')
            self.assertIn(c['exposure'], {'public', 'tailnet', 'internal', 'build'}, c['key'])
        names = {c['key'] for c in items}
        for key in ['frappe', 'erpnext', 'bulwark-webmail', 'onlyoffice/documentserver', 'ghcr.io/goauthentik/server',
                    'stalwartlabs/stalwart', 'owncloud/ocis', 'postgres', 'node', 'coolify',
                    'prom/prometheus', 'grafana/grafana', 'grafana/loki', 'grafana/alloy', 'prom/node-exporter',
                    'ghcr.io/google/cadvisor']:
            self.assertIn(key, names)
        # P198: the Windows client's browser, from its lock, with the Chromium inside it.
        lock = json.loads((ROOT / 'integrations/desktop-client/app/cef.lock.json').read_text(encoding='utf-8'))
        cef = next(c for c in items if c['key'] == 'cef')
        self.assertTrue(lock['version'].startswith(cef['version'] + '+'))
        self.assertTrue(lock['version'].endswith('chromium-' + cef['chromium']))
        # P198: a Go library built into our own program takes its version from that program's go.mod.
        relay = next(c for c in items if c['key'] == 'pion/turn')
        self.assertIn('\t' + relay['osv']['name'] + ' ' + relay['version'] + '\n',
                      (ROOT / relay['go_mod']).read_text(encoding='utf-8'))
        # P135: the build-only tools of the MiniFASNet LiteRT files take their versions from the pinned requirements.
        build = {c['key']: c for c in items if c.get('requirements')}
        self.assertEqual({k: build[k]['version'] for k in build},
                         {'playwright': '1.66.1', 'onnx2tf': '1.28.8', 'tensorflow': '2.19.0', 'ai-edge-litert': '2.4.1', 'onnx': '1.17.0',
                          'onnxruntime': '1.18.1'})
        for c in build.values():
            self.assertEqual(c['exposure'], 'build', c['key'])
            self.assertEqual(c['osv']['ecosystem'], 'PyPI', c['key'])
        # THINCLIENT-24: our own build of tpm2-tss takes its version from the release file in its build-files list,
        # the version thinclient.py's OWN_DEBS builds, and watches Debian 13's package it replaces.
        tss = next(c for c in items if c['key'] == 'tpm2-tss')
        self.assertEqual((tss['version'], tss['used_in']), ('4.1.7', ['deployment/thinclient-tpm2-tss/build-files.json']))
        sys.path.insert(0, str(ROOT / 'integrations/thinclient'))
        import thinclient
        self.assertTrue(thinclient.OWN_DEBS['tpm2-tss']['version'].startswith(tss['version'] + '-'))
        self.assertEqual(tss['debian']['suites'][0], 'trixie')
        # P91: every app with a workaround in docs/upstream-customizations.md points to its entries there.
        for key in ['insights', 'bulwark-webmail', 'onlyoffice/documentserver', 'ghcr.io/goauthentik/server',
                    'owncloud/ocis', 'stalwartlabs/stalwart', 'ghcr.io/paperless-ngx/paperless-ngx', 'coolify',
                    'traefik', 'tailscale']:
            self.assertIn('docs/upstream-customizations.md', catalog['sources'][key].get('workaround', ''), key)

    def test_service_runs_unprivileged_and_daily(self):
        service = (ROOT / 'deployment/upstream-watch.service.example').read_text()
        timer = (ROOT / 'deployment/upstream-watch.timer.example').read_text()
        self.assertIn('DynamicUser=yes', service)
        self.assertIn('tools/upstream_watch.py', service)
        self.assertIn('LoadCredential=github-token:', service)
        self.assertNotIn('push', service)
        # The root pull must not inherit UMask=0077, or the unprivileged run cannot read what it updated.
        pulls = [line for line in service.splitlines() if line.startswith('ExecStartPre=') and ' pull ' in line]
        self.assertEqual(len(pulls), 1, pulls)
        self.assertIn('umask 022 &&', pulls[0])
        self.assertRegex(timer, r'OnCalendar=\*-\*-\* \d\d:\d\d')
        self.assertIn('Persistent=true', timer)
        example = json.loads((ROOT / 'deployment/upstream-watch.example.json').read_text())
        catalog = json.loads((ROOT / 'deployment/upstream-watch.json').read_text())
        hosts = {k for k, v in catalog['sources'].items() if v.get('host')}
        self.assertEqual(set(example['versions']), hosts)
        self.assertFalse(re.search(r'(?:ghp_|github_pat_)', json.dumps(example)))


if __name__ == '__main__':
    unittest.main(verbosity=2)

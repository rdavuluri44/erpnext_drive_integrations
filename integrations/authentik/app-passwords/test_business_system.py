"""The business system's half (custom_hr/app_passwords.py) against a REAL authentik on 127.0.0.1 (P360), with a stand-in for Frappe.

    APP_PASSWORDS_THROWAWAY=yes python integrations/authentik/app-passwords/test_business_system.py <mode> <file>

mode: short, refuse, off. The file is what test_native.py left for it. `.github/workflows/full-rights-real.yml` runs it.
Written with AI assistance (Claude).
"""
import datetime
import os
import sys
import urllib.parse
from pathlib import Path

if os.environ.get('APP_PASSWORDS_THROWAWAY') != 'yes':
    raise SystemExit('only for a throwaway authentik: APP_PASSWORDS_THROWAWAY=yes')
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import test_app_passwords as offline  # noqa: E402

MODE, GIVEN = sys.argv[1], Path(sys.argv[2])
job = offline.app_passwords


class Real(offline.Base):
    def setUp(self):
        super().setUp()
        self.conf['cloud_app_passwords'] = 'refuse' if MODE == 'refuse' else True
        self.now()
        self.client = offline.signup_authentik.Client('http://127.0.0.1:9000', GIVEN.read_text().split()[0])
        self.administrator = offline.signup_authentik.Client('http://127.0.0.1:9000', GIVEN.read_text().split()[1])

    def now(self, **more):
        offline.gates.NOW[0] = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(**more)

    def runTest(self):
        self.assertEqual(job.tick(), {'code': 'done'}, self.logs)
        self.assertEqual([r for r in job._tokens() if r['identifier'].startswith(job.CHECK)], [], 'nothing of the check stays behind')
        self.now()
        self.assertEqual(job.tick(), {'code': 'done'}, self.logs)
        titles = [a['title'] for a in self.inbox.values() if a['state'] == 'open' and 'today' not in a['title']]
        self.assertEqual(titles, [job.TEXTS['gone'][0]] if MODE == 'off' else [], self.logs)
        if MODE != 'short':
            return
        # Its own one again, as if somebody else had made it: who did it is then read from the real log.
        state = job._state()
        number = state.pop('mine')[0]
        entry = self.entry(number)
        self.assertIn(entry['pk'], state['log']['seen'])
        del state['log']['seen'][entry['pk']]
        job._keep(state)
        self.now(minutes=2)
        self.assertEqual(job.tick(), {'code': 'done'}, self.logs)
        self.told()
        # One whose entry somebody deletes before it is read, which the list shows; and one whose entry is deleted afterwards.
        self.inbox.clear()
        name, number = job._make('app_password')
        self.administrator.call('DELETE', 'events/events/' + self.entry(number)['pk'] + '/', ok=(204,))
        self.now()                                            # it has not ended yet
        self.assertEqual(job.tick(), {'code': 'done'}, self.logs)
        self.told('2 app passwords made for app-pw-erp', 'The last by app-pw-erp, ')          # the second in this hour
        job._delete(name)
        name, number = job._make('app_password')
        self.now(minutes=2)
        self.assertEqual(job.tick(), {'code': 'done'}, self.logs)
        self.administrator.call('DELETE', 'events/events/' + self.entry(number)['pk'] + '/', ok=(204,))
        job._delete(name)
        self.now(minutes=3)
        self.assertEqual(job.tick(), {'code': 'done'}, self.logs)
        self.assertIn(job.TEXTS['deleted'][0], [a['title'] for a in self.inbox.values()])

    def entry(self, number):
        rows = self.client.call('GET', 'events/events/?' + urllib.parse.urlencode({'action': job.ACTION, 'ordering': '-created', 'page_size': 50}))['results']
        return next(r for r in rows if r['context'].get('token') == number)

    def told(self, title='App password made for app-pw-erp', start='By app-pw-erp, '):
        alert = next(a for a in self.inbox.values() if a['key'].startswith('app-password.'))
        self.assertEqual((alert['title'], alert['severity']), (title, 'critical'))
        self.assertTrue(alert['detail'].startswith(start), alert['detail'])


if __name__ == '__main__':
    result = offline.unittest.TextTestRunner(verbosity=2).run(Real())
    sys.exit(not result.wasSuccessful())

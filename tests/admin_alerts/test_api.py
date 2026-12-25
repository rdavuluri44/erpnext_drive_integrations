"""P72, P53: the admin alert inbox's report endpoint, mail, digest and seen-tracking (tiny fake Frappe, no site)."""
import datetime
import hashlib
import html
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
TOKEN = 'token-for-tests-only'
STATE = {}


class Dict(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


def reset(conf=None, body=None, token=TOKEN):
    STATE.update(rows={}, mails=[], count=0, now=datetime.datetime(2026, 11, 27, 9, 0),
                 headers={'X-Alert-Token': token} if token is not None else {},
                 body=json.dumps(body or {}),
                 roles={'admin@example.com': ['System Manager'], 'off@example.com': ['System Manager'],
                        'Administrator': ['System Manager'], 'staff@example.com': ['Employee'],
                        'ops@example.com': ['Ops Admin']},
                 users={'admin@example.com': 1, 'off@example.com': 0, 'staff@example.com': 1, 'ops@example.com': 1})
    frappe.conf = {'cloud_alerts': {'sources': {'web': hashlib.sha256(TOKEN.encode()).hexdigest()}}, **(conf or {})}


class ValidationError(Exception):
    pass


class PermissionError_(Exception):
    pass


def throw(message, exc=ValidationError):
    raise exc(message)


class Doc(Dict):
    def insert(self, ignore_permissions=False):
        STATE['count'] += 1
        self['name'] = f'a{STATE["count"]}'
        STATE['rows'][self['name']] = dict(self)
        return self

    def save(self, ignore_permissions=False):
        STATE['rows'][self['name']].update(self)
        return self


def get_doc(arg, name=None):
    return Doc(arg) if isinstance(arg, dict) else Doc(STATE['rows'][name])


def matches(row, filters):
    for field, want in (filters or {}).items():
        have = row.get(field)
        if isinstance(want, list):
            op, value = want
            if op == 'in' and have not in value or op == '>' and not (have and have > value):
                return False
        elif have != want:
            return False
    return True


def get_all(doctype, filters=None, fields=None, pluck=None, distinct=False, order_by=None):
    if doctype == 'Has Role':
        return [u for u, roles in STATE['roles'].items() if filters['role'] in roles]
    if doctype == 'User':
        rows = [{'name': u, 'email': u, 'enabled': on} for u, on in STATE['users'].items()]
        return [Dict(name=r['name'], email=r['email']) for r in rows if matches(r, filters)]
    rows = [r for r in STATE['rows'].values() if matches(r, filters)]
    if order_by:
        field = order_by.split()[0]
        rows.sort(key=lambda r: r.get(field) or datetime.datetime.min, reverse=order_by.endswith('desc'))
    return [Dict({f: r.get(f) for f in fields}) for r in rows]


def get_value(doctype, filters, fields=None, as_dict=False, for_update=False):
    if isinstance(filters, str):
        return STATE['rows'].get(filters, {}).get(fields)
    row = next((r for r in STATE['rows'].values() if matches(r, filters)), None)
    return Dict({f: row.get(f) for f in fields}) if row else None   # an unset field reads as None, as in Frappe


def set_value(doctype, name, field, value=None, update_modified=True):
    STATE['rows'][name].update(field if isinstance(field, dict) else {field: value})
    STATE['rows'][name]['modified_touched'] = update_modified


frappe = types.ModuleType('frappe')
frappe.conf = {}
frappe.ValidationError, frappe.PermissionError, frappe.throw = ValidationError, PermissionError_, throw
frappe.whitelist = lambda **kw: (lambda f: f)
frappe.get_doc, frappe.get_all = get_doc, get_all
frappe.db = types.SimpleNamespace(get_value=get_value, set_value=set_value)
frappe.request = types.SimpleNamespace(get_data=lambda as_text=False: STATE['body'])
frappe.get_request_header = lambda name: STATE['headers'].get(name)
frappe.session = types.SimpleNamespace(user='admin@example.com')
frappe.get_roles = lambda user: STATE['roles'].get(user, [])
def sendmail(recipients, subject, message, now=False):
    STATE['mails'].append({'to': recipients, 'subject': subject, 'message': message, 'now': now})
    return Dict(name=f'EQ-{len(STATE["mails"])}')


frappe.sendmail = sendmail
limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **kw: (lambda f: f)
utils = types.ModuleType('frappe.utils')
utils.add_days = lambda d, n: d + datetime.timedelta(days=n)
utils.escape_html = html.escape
utils.get_url = lambda path='': 'https://erp.example.com' + path
utils.now_datetime = lambda: STATE['now']
frappe.utils = utils
sys.modules.update({'frappe': frappe, 'frappe.rate_limiter': limiter, 'frappe.utils': utils})

from erpnext_drive_integrations.admin_alerts import api  # noqa: E402


def send(**fields):
    body = {'source': 'web', 'key': 'disk', 'severity': 'critical', 'title': 'Disk full', **fields}
    STATE['body'] = json.dumps(body)
    return api.report()


def later(minutes=5):
    STATE['now'] += datetime.timedelta(minutes=minutes)


class TokenTests(unittest.TestCase):
    def test_configured_source_with_its_token_is_accepted(self):
        reset()
        result = send()
        self.assertEqual(result['status'], 'Open')
        self.assertEqual(STATE['rows'][result['name']]['alert_key'], 'web:disk')

    def test_wrong_missing_or_unknown_source_tokens_are_refused(self):
        for token, source in (('wrong', 'web'), (None, 'web'), ('', 'web'), (TOKEN, 'other'), (TOKEN, None)):
            reset(token=token)
            with self.assertRaises(PermissionError_):
                send(source=source)
            self.assertEqual(STATE['rows'], {})

    def test_switched_off_feature_refuses(self):
        reset(conf={'cloud_features': {'admin_alerts': False}})
        with self.assertRaises(PermissionError_):
            send()


class ValidationTests(unittest.TestCase):
    def test_bad_fields_are_rejected(self):
        bad = [{'key': 'Disk Full'}, {'key': ''}, {'key': 'x' * 81}, {'key': 'a/b'}, {'severity': 'fatal'},
               {'state': 'gone'}, {'title': ''}, {'title': 'x' * 141}, {'detail': 'x' * 2001}, {'host': 'h' * 65},
               {'link': 'javascript:alert(1)'}, {'link': '//evil.example/x'}, {'link': '/\\evil.example'},
               {'link': 'https://x.example/' + 'a' * 300}, {'title': 5}]
        for fields in bad:
            reset()
            with self.assertRaises(ValidationError, msg=str(fields)):
                send(**fields)
            self.assertEqual(STATE['rows'], {}, fields)

    def test_control_characters_are_removed_and_good_links_kept(self):
        reset()
        name = send(title='Disk\x1b[31m full\x00', detail='line 1\nline\x07 2', host='web-1\r',
                    link='/desk/system-alert')['name']
        row = STATE['rows'][name]
        self.assertEqual((row['title'], row['detail'], row['host']), ('Disk[31m full', 'line 1\nline 2', 'web-1'))
        self.assertEqual(row['link'], '/desk/system-alert')
        reset()
        self.assertEqual(STATE['rows'][send(link='https://grafana.example.com/d/x')['name']]['link'],
                         'https://grafana.example.com/d/x')


class UpsertAndMailTests(unittest.TestCase):
    def test_new_critical_alert_opens_and_mails_enabled_admins_once(self):
        reset()
        name = send(detail='<b>sda1</b> 99%', link='/desk')['name']
        row = STATE['rows'][name]
        self.assertEqual((row['status'], row['repeat_count'], row['first_seen'], row['last_seen']),
                         ('Open', 1, STATE['now'], STATE['now']))
        self.assertEqual(len(STATE['mails']), 1)
        mail = STATE['mails'][0]
        self.assertEqual(mail['to'], ['admin@example.com'])  # disabled user and Administrator skipped
        self.assertEqual(mail['subject'], '[Alert] Disk full')
        self.assertIn('&lt;b&gt;sda1&lt;/b&gt;', mail['message'])
        self.assertIn('https://erp.example.com/admin-alerts', mail['message'])

    def test_repeat_updates_without_mail(self):
        reset()
        name = send()['name']
        later()
        self.assertEqual(send(title='Disk still full', detail='99%')['name'], name)
        row = STATE['rows'][name]
        self.assertEqual((row['repeat_count'], row['title'], row['last_seen'], row['status']),
                         (2, 'Disk still full', STATE['now'], 'Open'))
        self.assertEqual(len(STATE['mails']), 1)

    def test_warning_and_info_never_mail_on_open(self):
        reset()
        send(severity='warning')
        send(key='other', severity='info')
        self.assertEqual(STATE['mails'], [])

    def test_open_alert_turning_critical_mails(self):
        reset()
        send(severity='warning')
        send(severity='warning')
        send(severity='critical')
        self.assertEqual([m['subject'] for m in STATE['mails']], ['[Alert] Disk full'])

    def test_resolve_closes_and_mails_only_for_critical(self):
        reset()
        name = send()['name']
        later()
        result = send(state='resolved')
        self.assertEqual(result, {'ok': True, 'name': name, 'status': 'Resolved'})
        self.assertEqual(STATE['rows'][name]['resolved_at'], STATE['now'])
        self.assertEqual(STATE['mails'][-1]['subject'], '[Resolved] Disk full')
        send(state='resolved')  # already resolved: nothing more
        self.assertEqual(len(STATE['mails']), 2)
        send(key='warn', severity='warning')
        send(key='warn', severity='warning', state='resolved')
        self.assertEqual(len(STATE['mails']), 2)

    def test_resolve_of_unknown_key_does_nothing(self):
        reset()
        self.assertEqual(send(state='resolved'), {'ok': True, 'name': None, 'status': None})
        self.assertEqual(STATE['rows'], {})

    def test_reopen_counts_clears_resolved_and_seen_and_mails(self):
        reset()
        name = send()['name']
        api.mark_seen([name], 'admin@example.com')
        send(state='resolved')
        later(61)  # past the hourly mail limit (see FlappingTests)
        send(detail='again')
        row = STATE['rows'][name]
        self.assertEqual((row['status'], row['repeat_count'], row['resolved_at'], row['_seen']), ('Open', 2, None, None))
        self.assertFalse(row['modified_touched'])
        self.assertEqual([m['subject'] for m in STATE['mails']], ['[Alert] Disk full', '[Resolved] Disk full', '[Alert] Disk full'])

    def test_mail_switch_off(self):
        reset()
        frappe.conf['cloud_alerts']['mail'] = False
        send()
        send(state='resolved')
        self.assertEqual(STATE['mails'], [])

    def test_recipients_follow_the_configured_role(self):
        reset()
        self.assertEqual(api.recipients(), ['admin@example.com'])
        frappe.conf['cloud_alerts']['role'] = 'Ops Admin'
        self.assertEqual(api.recipients(), ['ops@example.com'])
        frappe.conf['cloud_alerts']['role'] = 'Nobody'
        self.assertEqual(api.recipients(), [])


class FlappingTests(unittest.TestCase):
    def test_a_flapping_critical_check_mails_at_most_once_an_hour(self):
        reset()
        send()                      # opens: mailed
        later(); send(state='resolved')   # told about the opening: resolved mail
        later(); send()             # reopens within the hour: no mail
        later(); send(state='resolved')   # the admin's last news was "resolved": no mail
        self.assertEqual([m['subject'] for m in STATE['mails']], ['[Alert] Disk full', '[Resolved] Disk full'])
        later(61); send()           # an hour after the last mail: mailed again
        self.assertEqual(STATE['mails'][-1]['subject'], '[Alert] Disk full')
        self.assertEqual(len(STATE['mails']), 3)

    def test_turning_critical_is_mailed_even_within_the_hour(self):
        reset()
        send(severity='critical'); later(); send(state='resolved')
        later(); send(severity='warning')      # reopened as a warning: no mail
        later(); send(severity='critical')     # turns critical: mailed at once
        self.assertEqual([m['subject'] for m in STATE['mails']],
                         ['[Alert] Disk full', '[Resolved] Disk full', '[Alert] Disk full'])


class DigestTests(unittest.TestCase):
    def test_no_open_alerts_no_mail(self):
        reset()
        send()
        send(state='resolved')
        STATE['mails'].clear()
        api.daily_digest()
        self.assertEqual(STATE['mails'], [])

    def test_open_alerts_of_any_severity_are_summarised_once(self):
        reset()
        send(key='a', severity='info', title='Info <x>')
        send(key='b', severity='warning', title='Backup late', host='nas')
        STATE['mails'].clear()
        api.daily_digest()
        self.assertEqual(len(STATE['mails']), 1)
        mail = STATE['mails'][0]
        self.assertEqual(mail['subject'], '[Alerts] 2 still open')
        self.assertLess(mail['message'].index('Backup late'), mail['message'].index('Info &lt;x&gt;'))  # warning first
        self.assertIn('since 2026-11-27 09:00', mail['message'])


class SeenTests(unittest.TestCase):
    def test_unread_count_and_mark_seen_without_touching_modified(self):
        reset()
        first, second = send(key='a')['name'], send(key='b', severity='info')['name']
        send(key='c', severity='info')
        send(key='c', severity='info', state='resolved')
        self.assertEqual(api.unread_count('admin@example.com'), 2)
        api.mark_seen([first], 'admin@example.com')
        api.mark_seen([first], 'admin@example.com')
        self.assertEqual(json.loads(STATE['rows'][first]['_seen']), ['admin@example.com'])
        self.assertFalse(STATE['rows'][first]['modified_touched'])
        self.assertEqual(api.unread_count('admin@example.com'), 1)
        self.assertEqual(api.unread_count('ops@example.com'), 2)
        open_alerts, resolved = api.page_alerts('admin@example.com')
        self.assertEqual({a['name']: a['unread'] for a in open_alerts}, {first: False, second: True})
        self.assertEqual(len(resolved), 1)

    def test_is_admin_uses_the_role(self):
        reset()
        self.assertTrue(api.is_admin('admin@example.com'))
        self.assertTrue(api.is_admin('Administrator'))
        self.assertFalse(api.is_admin('staff@example.com'))
        frappe.conf['cloud_alerts']['role'] = 'Ops Admin'
        self.assertTrue(api.is_admin('ops@example.com'))
        self.assertFalse(api.is_admin('admin@example.com'))


class AlertWatchTests(unittest.TestCase):
    """P351: the host-timer check, with the scheduler and every worker stopped (nothing here queues or runs a job)."""

    def setUp(self):
        reset()
        from erpnext_drive_integrations.mobile_push import alert_watch, sender
        self.watch = alert_watch
        # another test file's stub Frappe may have loaded these first: this file's stub here
        for patch in (mock.patch.object(alert_watch, 'frappe', frappe), mock.patch.object(sender, 'frappe', frappe),
                      mock.patch.object(api, 'frappe', frappe), mock.patch.dict(sys.modules, {'frappe': frappe})):
            patch.start()
            self.addCleanup(patch.stop)
        STATE.update(beat=Dict(stopped=0, last_execution=STATE['now'], creation=STATE['now']), sends=[], commits=0,
                     mail_status='Sent', logged=[], cache={}, queue_late=False)
        saved = dict(vars(frappe.db)), self.watch._queue_late
        self.addCleanup(lambda: (vars(frappe.db).clear(), vars(frappe.db).update(saved[0]),
                                 setattr(self.watch, '_queue_late', saved[1])))
        self.addCleanup(lambda: [delattr(frappe, n) for n in ('enqueue', 'log_error', 'cache') if hasattr(frappe, n)])
        self.addCleanup(lambda: [frappe.conf.pop(k, None) for k in ('workers', 'cloud_features')])

        def value(doctype, *a, **k):
            if doctype == 'Scheduled Job Type':
                return STATE['beat']
            if doctype == 'Email Queue':
                return STATE['mail_status']
            return get_value(doctype, *a, **k)
        frappe.db.get_value = value
        STATE['queue_rows'] = {}

        def set_row(doctype, name, field, value=None, update_modified=True):
            if doctype == 'Email Queue':
                STATE['queue_rows'][name] = value
            else:
                set_value(doctype, name, field, value, update_modified)
        frappe.db.set_value = set_row
        frappe.db.count = lambda doctype, filters: sum(
            1 for row in STATE['sends'] if row['state'] == filters['state'] and row['next_try'] < filters['next_try'][1])
        frappe.db.commit = lambda: STATE.update(commits=STATE['commits'] + 1)
        STATE['globals'] = {}
        frappe.db.set_global = lambda key, value: STATE['globals'].update({key: value})
        frappe.db.get_global = lambda key: STATE['globals'].get(key)
        utils.get_datetime = lambda value: datetime.datetime.fromisoformat(value) if isinstance(value, str) else value
        frappe.enqueue = lambda *a, **k: self.fail('the watch must not need a worker')
        frappe.log_error = lambda title, message: STATE['logged'].append((title, message))
        frappe.cache = types.SimpleNamespace(get_value=STATE['cache'].get,
                                             set_value=lambda k, v, expires_in_sec=None: STATE['cache'].update({k: v}),
                                             delete_value=lambda k: STATE['cache'].pop(k, None))
        self.real_late, self.watch._queue_late = self.watch._queue_late, lambda limit: STATE['queue_late']
        STATE['paused'] = False
        scheduler = types.ModuleType('frappe.utils.scheduler')
        scheduler.is_scheduler_inactive = lambda verbose=True: STATE['paused'] if not verbose else self.fail('verbose')
        patch = mock.patch.dict(sys.modules, {'frappe.utils.scheduler': scheduler})
        patch.start()
        self.addCleanup(patch.stop)

    def run_at(self, minutes_later):
        later(minutes_later)
        return self.watch.check()

    def beat_now(self):
        STATE['beat'].last_execution = STATE['now']

    def subjects(self):
        return [m['subject'] for m in STATE['mails']]

    def test_scheduler_stopped_one_alert_then_quiet_then_one_cleared_line(self):
        self.assertEqual(self.watch.check(), 'ok')
        self.assertEqual((STATE['rows'], STATE['mails']), ({}, []))
        self.assertEqual(self.run_at(5), 'stuck')          # the sweep has not started for 5 minutes
        self.assertEqual(len(STATE['mails']), 1)
        mail = STATE['mails'][0]
        self.assertEqual((mail['subject'], mail['now']), ('[Alert] Phone alerts are stuck', True))
        self.assertIn(html.escape(self.watch.STUCK), mail['message'])
        row = next(iter(STATE['rows'].values()))
        self.assertEqual((row['severity'], row['alert_key'], row['detail']),
                         ('critical', 'mobile_push:alert-watch', self.watch.STUCK))
        self.assertEqual(self.run_at(5), 'stuck')          # still stopped: no second alert, no second mail
        self.assertEqual((len(STATE['rows']), len(STATE['mails'])), (1, 1))
        later(5)
        self.beat_now()
        self.assertEqual(self.watch.check(), 'ok')         # the scheduler runs again
        self.assertEqual(len(STATE['mails']), 2)
        self.assertEqual((STATE['mails'][1]['subject'], STATE['mails'][1]['now']), ('[Resolved] Phone alerts are stuck', True))
        self.assertIn('Phone alerts are going out again.', STATE['mails'][1]['message'])
        self.assertEqual(next(iter(STATE['rows'].values()))['status'], 'Resolved')
        self.beat_now()
        self.assertEqual(self.run_at(1), 'ok')             # cleared and quiet: nothing more
        self.assertEqual(len(STATE['mails']), 2)
        self.assertGreaterEqual(STATE['commits'], 1)

    def test_a_problem_that_comes_back_within_the_hour_is_mailed_again(self):
        STATE['beat'].stopped = 1
        self.watch.check()                                 # 10:00 stuck: mailed
        STATE['beat'].stopped = 0
        later(5); self.beat_now(); self.watch.check()      # 10:05 cleared: mailed
        STATE['beat'].stopped = 1
        later(5); self.watch.check()                       # 10:10 stuck again: mailed
        self.assertEqual(self.subjects(), ['[Alert] Phone alerts are stuck', '[Resolved] Phone alerts are stuck',
                                           '[Alert] Phone alerts are stuck'])

    def test_a_mail_that_did_not_go_out_fails_the_run_and_is_sent_at_the_next(self):
        STATE['beat'].stopped = 1
        STATE['mail_status'] = 'Not Sent'                  # muted, held or refused by the mail server
        with self.assertRaises(RuntimeError):
            self.watch.check()
        row = next(iter(STATE['rows'].values()))
        self.assertEqual((row['status'], row['mailed_state']), ('Open', None))
        self.assertEqual([t for t, _ in STATE['logged']], ['Phone alerts are stuck'])
        self.assertEqual(STATE['queue_rows'], {'EQ-1': 'Error'})   # never sent later by Frappe's own queue
        STATE['mail_status'] = 'Sent'
        self.assertEqual(self.run_at(5), 'stuck')          # tried again, and now sent
        self.assertEqual(len(STATE['mails']), 2)
        self.assertEqual(row['mailed_state'], 'open')
        self.assertEqual(self.run_at(5), 'stuck')          # and then quiet
        self.assertEqual(len(STATE['mails']), 2)
        STATE['beat'].stopped = 0                          # the resolved mail fails too, then goes at the next run
        self.beat_now()
        STATE['mail_status'] = 'Not Sent'
        with self.assertRaises(RuntimeError):
            self.watch.check()
        self.assertEqual((row['status'], row['mailed_state']), ('Resolved', 'open'))
        STATE['mail_status'] = 'Sent'
        self.beat_now()
        self.assertEqual(self.watch.check(), 'ok')
        self.assertEqual(self.subjects()[-1], '[Resolved] Phone alerts are stuck')
        self.assertEqual(len(STATE['mails']), 4)
        self.watch.check()
        self.assertEqual(len(STATE['mails']), 4)

    def test_a_scheduler_paused_on_purpose_is_not_judged(self):
        """Owner's review of #470: maintenance, pause_scheduler or the scheduler switched off is no alert."""
        STATE['paused'] = True
        STATE['beat'].stopped = 1
        self.assertEqual(self.run_at(30), 'paused')
        self.assertEqual((STATE['rows'], STATE['mails']), ({}, []))
        STATE['paused'] = False                            # an alert open before a pause stays as it was
        self.assertEqual(self.watch.check(), 'stuck')
        STATE['paused'] = True
        self.assertEqual(self.run_at(5), 'paused')
        self.assertEqual((next(iter(STATE['rows'].values()))['status'], len(STATE['mails'])), ('Open', 1))

    def test_a_scheduler_left_paused_over_two_hours_is_one_warning_never_mailed(self):
        """Owner's re-review of #470: a scheduler left off after maintenance is reported once, as a warning."""
        STATE['paused'] = True
        paused = lambda: [r for r in STATE['rows'].values() if r['alert_key'] == 'mobile_push:alert-watch-paused']
        for _ in range(24):                                # two hours of runs every 5 minutes: nothing yet
            self.assertEqual(self.run_at(5), 'paused')
        self.assertEqual(paused(), [])
        for _ in range(3):                                 # past two hours: one warning, kept, never mailed
            self.assertEqual(self.run_at(5), 'paused')
        row, = paused()
        self.assertEqual((row['severity'], row['status'], row['title'], row['detail']),
                         ('warning', 'Open', self.watch.PAUSED_TITLE, self.watch.PAUSED_TEXT))
        self.assertEqual((len(STATE['rows']), STATE['mails']), (1, []))
        STATE['cache'].clear()                             # a cache flush during the pause: it stays open
        self.assertEqual(self.run_at(5), 'paused')
        self.assertEqual(paused()[0]['status'], 'Open')
        self.assertEqual(STATE['mails'], [])
        STATE['paused'] = False                            # switched on again: resolved, and counted afresh
        self.beat_now()
        self.assertEqual(self.watch.check(), 'ok')
        self.assertEqual(paused()[0]['status'], 'Resolved')
        STATE['paused'] = True
        self.assertEqual(self.run_at(5), 'paused')
        self.assertEqual(paused()[0]['status'], 'Resolved')
        for text in (self.watch.PAUSED_TITLE, self.watch.PAUSED_TEXT):
            self.assertNotRegex(text, r'\d{3,}|\.(com|in|internal)\b|@')

    def test_a_switched_off_sweep_is_a_stopped_scheduler(self):
        STATE['beat'].stopped = 1
        self.assertEqual(self.watch.check(), 'stuck')

    def test_a_send_waiting_more_than_two_minutes_alerts_a_younger_one_does_not(self):
        STATE['beat'] = Dict(stopped=0, last_execution=STATE['now'] + datetime.timedelta(minutes=10), creation=None)
        STATE['sends'] = [{'state': 'retry', 'next_try': STATE['now'] - datetime.timedelta(seconds=90)}]
        self.assertEqual(self.watch.check(), 'ok')
        self.assertEqual(STATE['mails'], [])
        STATE['sends'] = [{'state': 'retry', 'next_try': STATE['now'] - datetime.timedelta(minutes=3)}]
        self.assertEqual(self.watch.check(), 'stuck')
        self.assertEqual(len(STATE['mails']), 1)

    def test_a_push_job_waiting_on_its_queue_alerts(self):
        STATE['queue_late'] = True                         # the default worker runs the sweep; no one takes pushes
        self.assertEqual(self.watch.check(), 'stuck')

    def queues(self, queues):
        """A fake `frappe.utils.background_jobs` over {queue: [(job_name, site, enqueued_at)]}, as Frappe stores them."""
        jobs = types.ModuleType('frappe.utils.background_jobs')

        class Queue:
            def __init__(self, name):
                self.rows = queues[name]

            def get_job_ids(self, offset, length):
                return list(range(len(self.rows)))[offset:offset + length]

            def fetch_job(self, i):
                return Dict(args=Dict(job_name=self.rows[i][0], site=self.rows[i][1]), enqueued_at=self.rows[i][2])
        jobs.get_queue = lambda name: Queue(name) if name in queues else self.fail(f'{name} is not set up')
        jobs.get_queue_args = lambda job: job.args
        if 'frappe.utils.background_jobs' not in sys.modules:
            self.addCleanup(sys.modules.pop, 'frappe.utils.background_jobs', None)
            self.addCleanup(lambda: [delattr(frappe, n) for n in ('local', 'logger') if hasattr(frappe, n)])
        sys.modules['frappe.utils.background_jobs'] = jobs
        frappe.local = types.SimpleNamespace(site='site-a')
        frappe.logger = lambda name: types.SimpleNamespace(warning=lambda text: STATE['logged'].append(('log', text)))
        return jobs

    def test_only_push_jobs_of_this_site_waiting_on_short_or_push_count(self):
        now = datetime.datetime(2026, 12, 21, 10, 0, tzinfo=datetime.timezone.utc)
        limit, old, young = now - datetime.timedelta(minutes=2), now - datetime.timedelta(minutes=3), now
        deliver, resend = 'erpnext_drive_integrations.mobile_push.sender.deliver', \
            'erpnext_drive_integrations.mobile_push.sender.resend'
        short = [('frappe.face_sync', 'site-a', old), (deliver, 'site-b', old), (resend, 'site-a', young)]
        self.queues({'short': short})
        self.assertFalse(self.real_late(limit))          # a long face sync, another site's push, a young push
        short.append((resend, 'site-a', old.replace(tzinfo=None)))   # an old push (a naive time is UTC)
        self.assertTrue(self.real_late(limit))
        # the push worker died: queue() went back to short, but the jobs already on `push` are still judged
        frappe.conf['workers'] = {'push': {}}
        self.queues({'short': [], 'push': [(deliver, 'site-a', old)]})
        self.assertTrue(self.real_late(limit))
        self.queues({'short': [], 'push': [(deliver, 'site-a', young)]})
        self.assertFalse(self.real_late(limit))

    def test_a_redis_hiccup_is_logged_and_not_late_and_a_bad_time_is_not_hidden(self):
        jobs = self.queues({})
        jobs.get_queue = lambda name: (_ for _ in ()).throw(ConnectionError('redis'))
        self.assertFalse(self.real_late(datetime.datetime.now(datetime.timezone.utc)))
        self.assertEqual(STATE['logged'], [('log', 'alert watch: the job queues could not be read (ConnectionError)')])
        jobs.get_queue = lambda name: (_ for _ in ()).throw(TypeError('a programming error'))
        with self.assertRaises(TypeError):
            self.real_late(datetime.datetime.now(datetime.timezone.utc))

    def test_a_send_that_raises_after_the_commit_is_retried(self):
        STATE['beat'].stopped = 1
        commits = [0]

        def commit():
            commits[0] += 1
            if commits[0] == 2:   # the first commit is the run's stamp; the second sends the mail
                raise OSError('the mail server refused')   # the after-commit send, as an older Frappe lets it out
        frappe.db.commit = commit
        STATE['mail_status'] = 'Not Sent'
        with self.assertRaises(RuntimeError):
            self.watch.check()
        STATE['mail_status'] = 'Sent'
        row = next(iter(STATE['rows'].values()))
        self.assertEqual(row['mailed_state'], None)
        self.assertEqual(STATE['queue_rows'], {'EQ-1': 'Error'})   # the failed copy can never be sent again
        self.assertEqual(self.run_at(5), 'stuck')        # tried again
        self.assertEqual((len(STATE['mails']), row['mailed_state']), (2, 'open'))
        self.assertEqual(STATE['queue_rows'], {'EQ-1': 'Error'})   # the sent one is left alone

    def test_a_commit_that_raises_after_the_mail_went_out_counts_as_sent(self):
        STATE['beat'].stopped = 1
        commits = [0]

        def commit():
            commits[0] += 1
            if commits[0] == 2:   # the first commit is the run's stamp; the second sends the mail
                raise OSError('another after-commit callback failed')   # the mail itself went out: the row is Sent
        frappe.db.commit = commit
        self.assertEqual(self.watch.check(), 'stuck')
        row = next(iter(STATE['rows'].values()))
        self.assertEqual((row['mailed_state'], STATE['queue_rows'], STATE['logged']), ('open', {}, []))
        self.assertEqual(self.run_at(5), 'stuck')        # no second mail
        self.assertEqual(len(STATE['mails']), 1)

    def test_texts_carry_no_names_hosts_or_counts(self):
        STATE['beat'].stopped = 1
        STATE['sends'] = [{'state': 'retry', 'next_try': STATE['now'] - datetime.timedelta(minutes=9)}] * 7
        self.watch.check()
        row = next(iter(STATE['rows'].values()))
        self.assertIsNone(row.get('host'))
        self.assertIn('<b>Host:</b> -', STATE['mails'][0]['message'])
        for text in (row['title'], row['detail'], self.watch.CLEARED, STATE['mails'][0]['subject']):
            self.assertRegex(text, r"^[A-Za-z2 .,'\[\]]+$")   # words only: no count, address, site or host

    def test_without_the_inbox_one_error_log_entry_per_problem(self):
        frappe.conf['cloud_features'] = {'admin_alerts': False}
        STATE['beat'].stopped = 1
        self.assertEqual(self.watch.check(), 'stuck')
        self.assertEqual(self.run_at(5), 'stuck')
        self.assertEqual(len(STATE['logged']), 1)
        STATE['beat'].stopped = 0
        self.beat_now()
        self.assertEqual(self.watch.check(), 'ok')
        STATE['beat'].stopped = 1
        self.watch.check()
        self.assertEqual(len(STATE['logged']), 2)
        self.assertEqual((STATE['rows'], STATE['mails']), ({}, []))

    def test_a_missing_sweep_job_is_stuck_and_a_switched_off_feature_is_off(self):
        """Owner's review of #470: the sweep's job row gone (feature on) is the same failure; switched off is not."""
        STATE['beat'] = None
        self.assertEqual(self.watch.check(), 'stuck')
        self.assertEqual(len(STATE['mails']), 1)
        frappe.conf['cloud_features'] = {'mobile_push': False}
        self.assertEqual(self.watch.check(), 'off')
        self.assertEqual(len(STATE['mails']), 1)

    def test_every_run_checks_in_paused_too_without_clearing_the_site_cache(self):
        """Owner's review of #470: the stamp is in the cache; a global default (which clears the whole site cache when
        it changes) is written once, as the marker that the watch runs here."""
        writes = []
        frappe.db.set_global = lambda key, value: (writes.append(key), STATE['globals'].update({key: value}))
        STATE['paused'] = True
        self.assertEqual(self.watch.check(), 'paused')
        self.assertEqual(STATE['cache'][self.watch.LAST_RUN], str(STATE['now']))
        STATE['paused'] = False
        self.assertEqual(self.run_at(5), 'stuck')
        self.assertEqual(STATE['cache'][self.watch.LAST_RUN], str(STATE['now']))
        self.run_at(5)
        self.assertEqual(writes, [self.watch.INSTALLED])        # once, not every 5 minutes

    def test_retire_forgets_the_watch_and_resolves_its_stopped_alert(self):
        self.watch.check()
        api.upsert('mobile_push', api.validate({'key': 'alert-watch-stopped', 'severity': 'critical',
                                                'title': 'The phone alert check has stopped', 'detail': 'x'}))
        self.assertEqual(self.watch.retire(), 'retired')
        self.assertEqual(STATE['globals'][self.watch.INSTALLED], None)
        self.assertNotIn(self.watch.LAST_RUN, STATE['cache'])
        stopped = [r for r in STATE['rows'].values() if r['alert_key'] == 'mobile_push:alert-watch-stopped'][0]
        self.assertEqual(stopped['status'], 'Resolved')

    def test_partially_sent_is_sent_no_mail_storm(self):
        """Owner's review of #470: one refused address among several admins gives Partially Sent; that mail went
        out, so it is neither marked Error nor sent again every 5 minutes."""
        STATE['beat'].stopped = 1
        STATE['mail_status'] = 'Partially Sent'
        self.assertEqual(self.watch.check(), 'stuck')
        for _ in range(3):
            self.assertEqual(self.run_at(5), 'stuck')
        self.assertEqual((len(STATE['mails']), STATE['queue_rows'], STATE['logged']), (1, {}, []))
        STATE['beat'].stopped = 0                          # the resolved mail too
        self.beat_now()
        self.assertEqual(self.watch.check(), 'ok')
        self.beat_now()
        self.assertEqual(self.run_at(1), 'ok')
        self.assertEqual((len(STATE['mails']), STATE['queue_rows']), (2, {}))

    def test_other_callers_keep_their_answer_hourly_limit_and_resolved_mail(self):
        send()
        result = send(state='resolved', detail='Back to normal.')
        self.assertNotIn('mail', result)
        self.assertNotIn('Back to normal.', STATE['mails'][-1]['message'])   # only a mail_now resolve shows it
        send()                                             # reopened within the hour: no mail, as before
        self.assertEqual(len(STATE['mails']), 2)


class ShapeTests(unittest.TestCase):
    def test_doctype_and_hooks(self):
        meta = json.loads((ROOT / 'erpnext_drive_integrations/admin_alerts/doctype/system_alert/system_alert.json').read_text())
        self.assertEqual((meta['module'], meta['autoname'], meta['track_seen'], meta['sort_field']),
                         ('Admin Alerts', 'hash', 1, 'last_seen'))
        fields = {f['fieldname']: f for f in meta['fields']}
        self.assertEqual(fields['alert_key']['unique'], 1)
        self.assertEqual(set(meta['field_order']), set(fields))
        perm = meta['permissions'][0]
        self.assertEqual((perm['role'], perm['read'], perm['create'], perm['write'], perm['delete']),
                         ('System Manager', 1, 0, 0, 1))
        self.assertIn('Admin Alerts', (ROOT / 'erpnext_drive_integrations/modules.txt').read_text().splitlines())
        from erpnext_drive_integrations.admin_alerts import hooks
        self.assertIn('erpnext_drive_integrations.admin_alerts.api.daily_digest', hooks.scheduler_events['daily'])


if __name__ == '__main__':
    unittest.main()

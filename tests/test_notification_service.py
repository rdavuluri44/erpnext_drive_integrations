"""The notification service (P108) on a small fake site: the real `service` and `events` modules, a fake frappe, a
fake phone channel and a fake chat.

These checks fail if an event could be sent twice, if a decision's alert or mail could carry content, if a phone
could ring for information, if a reminder could go out at night or more often than every 4 hours, if a decided
thing could stay on a phone, or if a waiting record could be removed.
"""
import datetime
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HERE = ROOT / 'erpnext_drive_integrations/notifications'
RECORD = 'Notification Record'
SECRET = 'the-test-site-secret'


class Row(dict):
    __getattr__ = dict.get


class Duplicate(Exception):
    pass


fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='actor@x')
fake.flags = Row()
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
fake.UniqueValidationError = Duplicate
fake.AuthenticationError = type('AuthenticationError', (Exception,), {})
sys.modules['frappe'] = fake
phone = types.ModuleType('erpnext_drive_integrations.mobile_push.sender')
chat = types.ModuleType('erpnext_drive_integrations.chat_rooms.sync')
sys.modules[phone.__name__], sys.modules[chat.__name__] = phone, chat
workflow_module = types.ModuleType('frappe.model.workflow')
password_module = types.ModuleType('frappe.utils.password')
password_module.get_encryption_key = lambda: SECRET
sys.modules['frappe.utils'], sys.modules['frappe.utils.password'] = types.ModuleType('frappe.utils'), password_module
sys.modules['frappe.model'], sys.modules['frappe.model.workflow'] = types.ModuleType('frappe.model'), workflow_module

from erpnext_drive_integrations import hooks  # noqa: E402
from erpnext_drive_integrations.notifications import api, events, rules, service  # noqa: E402


def mark(user, doctype, name):
    return rules.mark(SECRET, user, doctype, name)


def at(day, hour, minute=0):
    return datetime.datetime(2026, 11, day, hour, minute)


def matches(row, filters):
    for field, want in (filters or {}).items():
        have = row.get(field)
        if isinstance(want, list):
            op, value = want
            if not {'is': lambda: have is not None, '<': lambda: have is not None and have < value,
                    '>=': lambda: have is not None and have >= value,
                    'in': lambda: have in value}[op]():
                return False
        elif have != want:
            return False
    return True


class Site:
    """Just enough frappe: the record table, people, phones, chat, workflows and documents; what was sent."""

    def __init__(self, now=at(27, 10), phones=(), in_chat=(), workflows=None, documents=None, roles=None, readable=(),
                 key=True):
        self.now, self.phones, self.in_chat, self.key = now, set(phones), set(in_chat), key
        self.workflows, self.documents = workflows or {}, documents or {}
        self.roles, self.readable = roles or {}, set(readable)
        self.records, self.jobs, self.pushes, self.signals, self.mails, self.notices, self.queries = {}, [], [], [], [], [], 0
        self.sequences = []  # S5: the seqs each push and removal was given, beside the tuples above
        self.locked_reads, self.during_push = 0, None  # N28: what happens while an alert is on its way
        fake.conf, fake.session.user = {}, 'actor@x'
        fake.utils = types.SimpleNamespace(now_datetime=lambda: self.now, escape_html=lambda s: s.replace('<', '&lt;'),
                                           get_url_to_form=lambda d, n: f'https://erp.example/desk/{d}/{n}')
        fake.db = types.SimpleNamespace(exists=self.exists, get_value=self.get_value, set_value=self.set_value,
                                        delete=self.delete)
        fake.get_all, fake.get_doc, fake.enqueue = self.get_all, self.get_doc, self.enqueue
        fake.sendmail = lambda **mail: self.mails.append(mail)
        fake.log_error = lambda *a: None
        fake.has_permission = lambda doctype, ptype, name, user: (user, name) in self.readable
        fake.get_cached_value = lambda doctype, name, field: self.workflows[name][field]
        workflow_module.get_workflow_name = lambda doctype: doctype if doctype in self.workflows else None
        phone.configured = lambda: self.key
        phone.deliver, phone.send = self.push, self.signal
        chat.notify = self.notice

    # the phone channel and chat
    def push(self, users, kind, about=None, marks=None, extra=None, seqs=None):
        reached = [u for u in users if u in self.phones]
        if reached:
            self.pushes.append((reached, kind, about, marks, extra))
            self.sequences.append(('push', kind, seqs))
        if self.during_push:
            hook, self.during_push = self.during_push, None
            hook()
        return len(reached)

    def signal(self, users, kind, about=None, marks=None, extra=None, include_actor=False, seqs=None):
        self.signals.append((sorted(users), kind, marks, include_actor))
        self.sequences.append(('signal', kind, seqs))

    def notice(self, user, key, text):
        if user in self.in_chat:
            self.notices.append((user, text))
        return user in self.in_chat

    # frappe
    def rows(self, doctype, filters):
        self.queries += 1
        if doctype == RECORD:
            return [r for r in self.records.values() if matches(r, filters)]
        raise AssertionError(doctype)

    def exists(self, doctype, filters):
        if doctype == RECORD:
            return bool(self.rows(doctype, filters))
        if doctype == 'Mobile Device':
            return filters['user'] in self.phones
        return filters in self.documents.get(doctype, {})

    def get_value(self, doctype, name, fields, as_dict=False, for_update=False):
        if doctype == RECORD:
            self.locked_reads += bool(for_update)
            return self.records.get(name)
        if doctype == 'User':
            return name['name'] if isinstance(name, dict) else 1
        if doctype == 'Field Site':
            return 'Site A'
        if doctype == 'Workflow':
            return self.workflows.get(name['document_type'], {}).get(fields)
        document = self.documents.get(doctype, {}).get(name)
        if document is None:
            return None
        return Row(document) if as_dict else document.get(fields)

    def set_value(self, doctype, name, values, update_modified=True):
        self.records[name].update(values)

    def delete(self, doctype, filters):
        for name in [r.name for r in self.rows(doctype, filters)]:
            del self.records[name]

    def get_all(self, doctype, filters=None, fields=None, pluck=None, distinct=False):
        if doctype == 'Has Role':
            return sorted(u for u, own in self.roles.items() if set(own) & set(filters['role'][1]))
        rows = self.rows(doctype, filters)
        return [r[pluck] for r in rows] if pluck else rows

    def get_doc(self, values, name=None):
        site = self
        if name is not None:  # a document itself (P118: whose it is)
            document = self.documents.get(values, {}).get(name) or {}
            return Row(dict({'owner': 'maker@x'}, **document), doctype=values, name=name)

        class Doc:
            def insert(self, ignore_permissions=False):
                if values.get('open_key') and site.rows(RECORD, {'open_key': values['open_key']}):
                    raise Duplicate()
                self.name = f'R{len(site.records) + 1}'
                site.records[self.name] = Row(dict(dict(channel=None), **values), name=self.name, last_reminder=None,
                                              reminders=0)
                return self
        return Doc()

    def enqueue(self, method, **job):
        assert job.pop('enqueue_after_commit') is True, 'nothing goes out before the save is committed'
        self.jobs.append((method, job))

    def commit(self):
        """What the background worker does after the save committed."""
        jobs, self.jobs = self.jobs, []
        for method, job in jobs:
            job.pop('queue')
            getattr(service, method.rsplit('.', 1)[1])(**job)

    def record(self, user):
        return [r for r in self.records.values() if r.user == user]


def decide(site, users, name='PO-1', state='Pending', **more):
    made = service.notify(users, rules.DECIDE, 'Purchase Order', name, reason='approval', state=state, **more)
    site.commit()
    return made


class Decisions(unittest.TestCase):
    def test_a_decision_rings_the_phone_once_and_carries_no_content(self):
        site = Site(phones={'pm@x'})
        service.notify(['pm@x'], rules.DECIDE, 'Purchase Order', 'PO-1', reason='approval', state='Pending')
        self.assertEqual(site.pushes, [], 'nothing leaves before the save is committed')
        site.commit()
        self.assertEqual(site.pushes, [(['pm@x'], 'approval', 'purchase',
                                        {'pm@x': mark('pm@x', 'Purchase Order', 'PO-1')},
                                        {'needs': 'decide', 'sound': 'ring'})])
        for word in ('Purchase Order', 'PO-1', 'Pending'):
            self.assertNotIn(word, json.dumps(site.pushes), 'the sort of thing and a mark, never the document')
        self.assertEqual(site.mails, [])
        record = site.record('pm@x')[0]
        self.assertEqual((record.channel, record.kind, record.resolved_at), ('phone', 'decide', None))
        self.assertEqual(decide(site, ['pm@x']), [], 'the same event again makes no second record')
        self.assertEqual(len(site.pushes), 1)

    def test_without_a_phone_the_decision_goes_by_mail_without_content(self):
        site = Site()
        decide(site, ['clerk@x'])
        self.assertEqual(site.pushes, [])
        mail = site.mails[0]
        self.assertEqual((mail['recipients'], mail['subject']), (['clerk@x'], 'Something waits for your decision'))
        self.assertNotIn('Pending', mail['message'])
        self.assertIn('https://erp.example/desk/Purchase Order/PO-1', mail['message'], 'only the link to the document')
        self.assertEqual(site.record('clerk@x')[0].channel, 'mail')

    def test_no_second_mail_where_the_workflow_mails_its_approvers_itself(self):
        site = Site(workflows={'Purchase Order': {'send_email_alert': 1}})
        decide(site, ['clerk@x'])
        self.assertEqual(site.mails, [])
        self.assertEqual(site.record('clerk@x')[0].channel, 'workflow mail')

    def test_no_key_or_the_phone_channel_switched_off_means_mail(self):
        for key, conf in ((False, {}), (True, {'cloud_features': {'mobile_push': False}})):
            site = Site(phones={'pm@x'}, key=key)
            fake.conf = conf
            decide(site, ['pm@x'])
            self.assertEqual((site.pushes, len(site.mails)), ([], 1))

    def test_the_person_who_caused_it_and_system_users_get_nothing(self):
        site = Site(phones={'actor@x', 'pm@x'})
        decide(site, ['actor@x', 'pm@x', 'pm@x', 'Guest', 'Administrator', None])
        self.assertEqual([r.user for r in site.records.values()], ['pm@x'])

    def test_decided_before_it_went_out_sends_nothing(self):
        site = Site(phones={'pm@x'})
        service.notify(['pm@x'], rules.DECIDE, 'Purchase Order', 'PO-1', reason='approval', state='Pending')
        service.resolve('Purchase Order', 'PO-1', 'Approved')
        site.commit()
        self.assertEqual((site.pushes, site.mails, site.signals), ([], [], []))

    def test_a_kind_that_does_not_exist_is_refused(self):
        Site()
        with self.assertRaises(rules.RuleError):
            service.notify(['pm@x'], 'urgent', 'Purchase Order', 'PO-1')


class Work(unittest.TestCase):
    def give(self, site, reason='given', state='Open'):
        made = service.notify(['a@x'], rules.WORK, 'Team Task', 'TT-1', reason=reason, state=state)
        site.commit()
        return made

    def test_work_reaches_the_phone_with_the_normal_sound_and_carries_no_content(self):
        site = Site(phones={'a@x'}, in_chat={'a@x'})
        self.give(site)
        self.assertEqual(site.pushes, [(['a@x'], 'given', 'task', {'a@x': mark('a@x', 'Team Task', 'TT-1')},
                                        {'needs': 'work', 'sound': 'normal'})])
        for word in ('Team Task', 'TT-1', 'Open'):
            self.assertNotIn(word, json.dumps(site.pushes), 'the sort of thing and a mark, never the task')
        self.assertEqual((site.notices, site.mails), ([], []), 'work is not a notice and needs no mail')
        self.assertIsNone(site.record('a@x')[0].get('subject'))
        record = site.record('a@x')[0]
        self.assertEqual((record.channel, record.kind, record.resolved_at), ('phone', 'work', None),
                         'work stays open until it is dealt with')
        self.assertEqual(self.give(site), [], 'the same event again makes no second record')
        self.assertEqual(len(site.pushes), 1)

    def test_work_without_a_phone_is_one_mail_that_says_nothing_about_it(self):
        site = Site()
        self.give(site)
        self.assertEqual(site.pushes, [])
        self.assertEqual(len(site.mails), 1)
        self.assertNotIn('decision', json.dumps(site.mails), 'work is not a decision')
        self.assertEqual(site.record('a@x')[0].channel, 'mail')

    def test_work_is_not_a_decision_that_waits_and_is_never_reminded(self):
        site = Site(phones={'a@x'})
        self.give(site)
        self.assertEqual(service.waiting('a@x')['count'], 0, '"what waits for me" counts decisions')
        site.now += datetime.timedelta(days=2)
        site.now = site.now.replace(hour=10)
        self.assertEqual(service.remind(), 0, 'the 4-hour reminder is for decisions')
        self.assertEqual(len(site.pushes), 1)

    def test_work_that_is_done_is_closed_and_its_alert_removed(self):
        site = Site(phones={'a@x'})
        self.give(site)
        self.assertEqual(service.resolve('Team Task', 'TT-1', 'Done'), 1)
        self.assertIsNotNone(site.record('a@x')[0].resolved_at)
        self.assertEqual(len(self.give(site, reason='overdue', state='Open')), 1,
                         'closed work can be raised again')


class Information(unittest.TestCase):
    def inform(self, site, state='Approved', text='Your leave was approved.'):
        made = service.notify(['a@x'], rules.INFORM, 'Leave Application', 'LAP-1', state=state, text=text)
        site.commit()
        return made

    def test_information_stays_on_its_record_for_the_inbox_and_goes_nowhere_else(self):
        """Information is read in the Inbox only (owner, 29 November 2026): its record is the notice."""
        for in_chat in (set(), {'a@x'}):
            site = Site(phones={'a@x'}, in_chat=in_chat)
            self.inform(site)
            self.assertEqual((site.notices, site.pushes, site.mails, site.jobs), ([], [], [], []),
                             'no Notices room, no phone, no mail, no job')
            record = site.record('a@x')[0]
            self.assertEqual((record.channel, record.sent_at, record.subject),
                             ('inbox', site.now, 'Your leave was approved.'))
            self.assertEqual((record.open_key, record.resolved_at, record.get('read_at')), (None, site.now, None),
                             'information waits for nobody; it is unread until the Inbox marks it read')

    def test_a_notice_without_a_text_keeps_no_subject(self):
        site = Site()
        self.inform(site, text='  ')
        self.assertIsNone(site.record('a@x')[0].subject, 'the Inbox then shows the reason, state and title')

    def test_the_same_notice_is_kept_once_and_a_new_state_is_a_new_notice(self):
        site = Site()
        self.inform(site)
        self.assertEqual(self.inform(site), [])
        self.assertEqual(len(self.inform(site, state='Cancelled', text='Cancelled.')), 1)
        self.assertEqual([r.subject for r in site.record('a@x')], ['Your leave was approved.', 'Cancelled.'])

    def test_a_decision_or_work_never_keeps_a_text(self):
        site = Site(phones={'a@x'})
        service.notify(['a@x'], rules.DECIDE, 'Purchase Order', 'PO-1', reason='approval', state='Pending',
                       text='Pay 500000 to someone')
        service.notify(['a@x'], rules.WORK, 'Team Task', 'TT-1', reason='given', state='Open', text='A task text')
        site.commit()
        self.assertEqual([r.get('subject') for r in site.record('a@x')], [None, None])
        self.assertNotIn('500000', json.dumps(site.pushes))

    def test_a_job_queued_by_the_earlier_version_still_runs(self):
        site = Site(phones={'pm@x'})
        made = service.notify(['pm@x'], rules.DECIDE, 'Purchase Order', 'PO-1', reason='approval', state='Pending')
        site.jobs = []
        service.deliver(made, text='an old job carried a text')
        self.assertEqual(len(site.pushes), 1)


class NoticeMail(unittest.TestCase):
    """A notice not read in the Inbox is mailed once after 4 hours, between 07:00 and 21:00 (owner, 29 November 2026)."""

    def notice(self, site, name='LAP-1', text='Your leave was approved.', user='a@x'):
        made = service.notify([user], rules.INFORM, 'Leave Application', name, state='Approved', text=text)
        site.commit()
        return made[0]

    def test_an_unread_notice_is_mailed_once_after_four_hours(self):
        site = Site(now=at(27, 9))
        name = self.notice(site)
        site.now = at(27, 12, 59)
        self.assertEqual((service.mail_notices(), site.mails), (0, []), 'not before 4 hours')
        site.now = at(27, 13)
        self.assertEqual(service.mail_notices(), 1)
        mail = site.mails[0]
        self.assertEqual((mail['recipients'], mail['subject']), (['a@x'], 'Notices you have not read yet'))
        self.assertIn('Your leave was approved.', mail['message'])
        self.assertIn('https://erp.example/desk/Leave Application/LAP-1', mail['message'])
        self.assertEqual(site.records[name].mailed_at, site.now)
        site.now = at(27, 18)
        self.assertEqual((service.mail_notices(), len(site.mails)), (0, 1), 'mailed once')

    def test_a_read_notice_is_not_mailed(self):
        site = Site(now=at(27, 9))
        name = self.notice(site)
        site.records[name]['read_at'] = at(27, 10)
        site.now = at(27, 14)
        self.assertEqual((service.mail_notices(), site.mails), (0, []))

    def test_one_mail_per_person_for_all_their_notices_and_the_text_made_safe(self):
        site = Site(now=at(27, 8))
        self.notice(site, 'LAP-1', 'First.')
        self.notice(site, 'LAP-2', 'Returned <b>today</b>')
        self.notice(site, 'LAP-3', 'For someone else.', user='b@x')
        site.now = at(27, 13)
        self.assertEqual(service.mail_notices(), 2)
        mine = [m for m in site.mails if m['recipients'] == ['a@x']]
        self.assertEqual(len(mine), 1)
        self.assertLess(mine[0]['message'].index('First.'), mine[0]['message'].index('Returned &lt;b>today'))
        self.assertNotIn('For someone else.', mine[0]['message'])

    def test_never_at_night_and_waits_for_the_morning(self):
        site = Site(now=at(27, 18))
        self.notice(site)
        site.now = at(27, 22)
        self.assertEqual(service.mail_notices(), 0, 'not after 21:00')
        site.now = at(28, 6, 59)
        self.assertEqual(service.mail_notices(), 0, 'not before 07:00')
        site.now = at(28, 7)
        self.assertEqual(service.mail_notices(), 1)

    def test_notices_older_than_two_days_are_not_mailed(self):
        site = Site(now=at(25, 9))
        self.notice(site)
        site.now = at(27, 10)
        self.assertEqual((service.mail_notices(), site.mails), (0, []), 'no pile of old notices at once')

    def test_decisions_and_work_are_never_in_this_mail(self):
        site = Site(now=at(27, 8))
        decide(site, ['a@x'])
        service.notify(['a@x'], rules.WORK, 'Team Task', 'TT-1', reason='given', state='Open')
        site.commit()
        before = len(site.mails)
        site.now = at(27, 13)
        self.assertEqual((service.mail_notices(), len(site.mails)), (0, before))

    def test_a_person_without_an_address_is_skipped_and_nothing_is_marked(self):
        site = Site(now=at(27, 8))
        name = self.notice(site)
        fake.db.get_value = lambda doctype, *a, **k: None if doctype == 'User' else site.get_value(doctype, *a, **k)
        site.now = at(27, 13)
        self.assertEqual((service.mail_notices(), site.mails), (0, []))
        self.assertIsNone(site.records[name].get('mailed_at'))


class Decided(unittest.TestCase):
    def test_a_decided_thing_is_closed_and_removed_from_the_phones(self):
        site = Site(phones={'pm@x', 'actor@x'})
        decide(site, ['pm@x', 'clerk@x'])
        fake.session.user = 'other@x'
        decide(site, ['actor@x'])  # the actor of this test also holds an alert, from someone else's action
        fake.session.user = 'actor@x'
        self.assertEqual(service.resolve('Purchase Order', 'PO-1', 'Approved'), 3)
        self.assertTrue(all(r.resolved_at == site.now and r.open_key is None for r in site.records.values()))
        marks = {user: mark(user, 'Purchase Order', 'PO-1') for user in ('actor@x', 'pm@x')}
        self.assertEqual(site.signals, [(['actor@x', 'pm@x'], 'remove', marks, True)],
                         'phones only, the deciding person included; a kind and each phone\'s own mark, nothing else')
        self.assertEqual(site.pushes[0][3]['pm@x'], marks['pm@x'], 'the mark the alert carried removes it')
        self.assertNotEqual(marks['pm@x'], marks['actor@x'], 'two people waiting for one thing cannot be linked')

    def test_a_thing_decided_while_its_alert_was_on_its_way_is_removed_from_the_phone(self):
        site = Site(phones={'pm@x'})
        made = service.notify(['pm@x'], rules.DECIDE, 'Purchase Order', 'PO-1', reason='approval', state='Pending')
        site.jobs = []
        site.during_push = lambda: service.resolve('Purchase Order', 'PO-1', 'Approved')
        service.deliver(made)
        self.assertEqual(len(site.pushes), 1)
        own = {'pm@x': mark('pm@x', 'Purchase Order', 'PO-1')}
        self.assertEqual(site.signals, [(['pm@x'], 'remove', own, True)],
                         'the closing saw no channel yet and sent nothing; the sending job removes it')
        self.assertEqual(site.sequences[-1][2], site.sequences[0][2], 'with the alert\'s own sequence')
        self.assertEqual(site.locked_reads, 1, 'read as it is now, not as this job first saw it')

    def test_an_alert_whose_thing_still_waits_is_not_removed(self):
        site = Site(phones={'pm@x'})
        made = service.notify(['pm@x'], rules.DECIDE, 'Purchase Order', 'PO-1', reason='approval', state='Pending')
        site.jobs = []
        service.deliver(made)
        self.assertEqual((len(site.pushes), site.signals), (1, []))

    def test_records_of_the_current_state_stay(self):
        site = Site(phones={'pm@x', 'dir@x'})
        decide(site, ['pm@x'], state='Pending')
        decide(site, ['dir@x'], state='Pending Director')
        self.assertEqual(service.resolve('Purchase Order', 'PO-1', 'Pending Director'), 1)
        self.assertIsNotNone(site.record('pm@x')[0].resolved_at)
        self.assertIsNone(site.record('dir@x')[0].resolved_at)

    def test_it_can_wait_for_the_same_person_again_later(self):
        site = Site(phones={'pm@x'})
        decide(site, ['pm@x'])
        service.resolve('Purchase Order', 'PO-1', 'Returned')
        self.assertEqual(len(decide(site, ['pm@x'])), 1)
        self.assertEqual(len(site.pushes), 2)

    def test_a_late_removal_cannot_take_away_the_newer_alert(self):
        # S5 on #225 (2 December 2026): a removal goes at normal priority and a new alert at high, so the removal of an
        # alert can arrive after the same thing waited again. Every message for a mark carries the order of its
        # record (`seq`); the removal carries the highest of the records it closed, the new alert a higher one.
        site = Site(phones={'pm@x'})
        decide(site, ['pm@x'])
        site.now = at(27, 10, 5)
        service.resolve('Purchase Order', 'PO-1', 'Returned')
        site.now = at(27, 10, 6)
        decide(site, ['pm@x'], state='Returned again')
        first, removal, again = site.sequences
        self.assertEqual((first[:2], removal[:2], again[:2]), (('push', 'approval'), ('signal', 'remove'),
                                                                 ('push', 'approval')))
        seq = rules.sequence
        self.assertEqual(first[2], {'pm@x': seq(at(27, 10))})
        self.assertEqual(removal[2], {'pm@x': seq(at(27, 10))}, 'the removal names the alert it is meant for')
        self.assertEqual(again[2], {'pm@x': seq(at(27, 10, 6))})
        self.assertLess(removal[2]['pm@x'], again[2]['pm@x'], 'the phone keeps the newer alert')
        self.assertEqual(seq(at(27, 10)) + 1, seq(at(27, 10) + datetime.timedelta(microseconds=1)), 'microseconds')
        self.assertEqual(seq('2026-11-27 10:00:00'), seq(at(27, 10)))
        self.assertIsNone(seq(None))

    def test_a_removal_names_the_newest_record_it_closes(self):
        site = Site(phones={'pm@x', 'b@x'})
        decide(site, ['pm@x'])
        site.now = at(27, 11)
        service.notify(['pm@x', 'b@x'], rules.WORK, 'Purchase Order', 'PO-1', reason='given', state='Pending')
        site.commit()
        service.resolve('Purchase Order', 'PO-1', None)
        removal = site.sequences[-1]
        self.assertEqual(removal[:2], ('signal', 'remove'))
        self.assertEqual(removal[2], {'pm@x': rules.sequence(at(27, 11)), 'b@x': rules.sequence(at(27, 11))},
                         "each person's own highest, for their own mark")

    def test_a_disabled_person_waits_for_nothing(self):
        site = Site(phones={'pm@x'})
        decide(site, ['pm@x'])
        events.on_user_update(types.SimpleNamespace(name='pm@x', enabled=0))
        self.assertIsNotNone(site.record('pm@x')[0].resolved_at)
        self.assertEqual(site.signals, [])

    def test_the_hourly_run_closes_what_the_events_missed_and_only_its_own(self):
        site = Site(phones={'pm@x'}, workflows={'Purchase Order': {'workflow_state_field': 'workflow_state'}},
                    documents={'Purchase Order': {'PO-1': {'workflow_state': 'Approved'}, 'PO-2': {'workflow_state': 'Pending'}},
                               rules.ATTENDANCE: {'FAE-1': {'state': 'Submitted'}}})
        decide(site, ['pm@x'], 'PO-1')   # approved meanwhile
        decide(site, ['pm@x'], 'PO-2')   # still waits
        decide(site, ['pm@x'], 'PO-3')   # deleted
        service.notify(['pm@x'], rules.DECIDE, rules.ATTENDANCE, 'FAE-1', reason='verify', state='Pending Verification')
        service.notify(['pm@x'], rules.DECIDE, 'Task', 'T-1', reason='review', state='Open')  # another module's
        site.commit()
        self.assertEqual(service.heal(), 3)
        still = sorted(r.reference_name for r in site.records.values() if r.resolved_at is None)
        self.assertEqual(still, ['PO-2', 'T-1'])


class Reminders(unittest.TestCase):
    def waiting(self):
        site = Site(now=at(27, 9), phones={'pm@x', 'dir@x'},
                    workflows={'Purchase Order': {'workflow_state_field': 'workflow_state'}},
                    documents={'Purchase Order': {'PO-1': {'workflow_state': 'Pending'},
                                                  'PO-2': {'workflow_state': 'Pending'}}})
        decide(site, ['pm@x', 'clerk@x'], 'PO-1')
        site.now = at(27, 11)
        decide(site, ['pm@x', 'dir@x'], 'PO-2')
        site.pushes.clear()
        site.mails.clear()
        return site

    def test_one_reminder_per_person_with_a_count_and_hours_only(self):
        site = self.waiting()
        site.now = at(27, 13, 5)
        self.assertEqual(service.remind(), 1)
        self.assertEqual(site.pushes, [(['pm@x'], 'reminder', None, None, {'count': 2, 'oldest_hours': 4})],
                         'dir@x waits only two hours; clerk@x has no phone and got a mail at the start')
        self.assertEqual(site.mails, [])
        self.assertEqual({(r.last_reminder, r.reminders) for r in site.record('pm@x')}, {(site.now, 1)})

    def test_a_move_rings_or_mails_once_and_is_never_reminded_p230(self):
        site = self.waiting()
        service.notify(['pm@x', 'clerk@x'], rules.DECIDE, 'Phone Sign-up Request', 'PSU-1', reason='verify',
                       state='Approved')
        site.commit()
        self.assertEqual([(p[0], p[1], p[2]) for p in site.pushes], [(['pm@x'], 'verify', 'signup')],
                         'one alert on the phone; the move is in the Inbox')
        self.assertEqual([m['recipients'] for m in site.mails], [['clerk@x']],
                         'the owner on #349: a confirmer without the app gets one mail; one with the app none')
        self.assertEqual(site.mails[0]['subject'], 'Something waits for your decision')
        self.assertNotIn('Approved', site.mails[0]['message'])
        self.assertIn('https://erp.example/desk/Phone Sign-up Request/PSU-1', site.mails[0]['message'])
        self.assertEqual([r.channel for r in site.record('clerk@x') if r.reference_name == 'PSU-1'], ['mail'])
        site.pushes.clear()
        site.mails.clear()
        site.now = at(28, 13, 5)
        self.assertEqual(service.remind(), 2, 'the purchase orders are still reminded')
        self.assertEqual(site.mails, [], 'never mailed again')
        self.assertEqual(sorted((p[0][0], p[4]['count']) for p in site.pushes), [('dir@x', 1), ('pm@x', 2)],
                         'the move is not counted in a reminder')
        self.assertTrue(rules.told_once({'reference_doctype': 'Phone Sign-up Request', 'state': 'Approved'}))
        for state in ('Pending', 'Confirmed', 'Face matched'):
            self.assertFalse(rules.told_once({'reference_doctype': 'Phone Sign-up Request', 'state': state}))

    def test_never_more_often_than_every_four_hours_per_person(self):
        site = self.waiting()
        site.now = at(27, 13, 5)
        service.remind()
        site.now = at(27, 15, 30)   # PO-2 now waits more than 4 hours, but pm@x was reminded at 13:05
        site.pushes.clear()
        service.remind()
        self.assertEqual([p[0] for p in site.pushes], [['dir@x']])
        site.now = at(27, 17, 5)
        site.pushes.clear()
        service.remind()
        self.assertEqual([p[0] for p in site.pushes], [['pm@x']])

    def test_never_at_night_and_then_at_seven(self):
        site = self.waiting()
        for hour in (21, 23):
            site.now = at(27, hour)
            self.assertEqual(service.remind(), 0)
        site.now = at(28, 6, 59)
        self.assertEqual(service.remind(), 0)
        site.now = at(28, 7)
        self.assertEqual(service.remind(), 2)

    def test_what_was_decided_is_not_reminded(self):
        site = self.waiting()
        service.resolve('Purchase Order', 'PO-1', 'Approved')
        service.resolve('Purchase Order', 'PO-2', 'Approved')
        site.now = at(27, 16)
        self.assertEqual(service.remind(), 0)


class Keeping(unittest.TestCase):
    def test_closed_records_go_after_ninety_days_and_waiting_ones_never(self):
        site = Site(now=at(1, 9), phones={'pm@x'})
        decide(site, ['pm@x'], 'PO-1')
        decide(site, ['pm@x'], 'PO-2')
        service.resolve('Purchase Order', 'PO-1', 'Approved')
        site.now = at(1, 9) + datetime.timedelta(days=90)
        service.purge()
        self.assertEqual(len(site.records), 2, 'ninety days exactly: still kept')
        site.now += datetime.timedelta(days=300)
        service.purge()
        self.assertEqual([r.reference_name for r in site.records.values()], ['PO-2'])


class WhatWaitsForMe(unittest.TestCase):
    def test_numbers_per_kind_and_site_for_the_signed_in_person_only(self):
        site = Site(now=at(27, 8), phones={'pm@x'})
        decide(site, ['pm@x', 'other@x'], 'PO-1')
        site.now = at(27, 10)
        decide(site, ['pm@x'], 'PO-2', deadline=at(29, 18))
        service.notify(['pm@x'], rules.DECIDE, rules.ATTENDANCE, 'FAE-1', reason='verify', state='Pending Verification',
                       site='S1')
        service.notify(['pm@x'], rules.INFORM, 'Leave Application', 'LAP-1', state='Approved', text='Approved.')
        site.commit()
        site.now = at(27, 13, 30)
        fake.session.user = 'pm@x'
        answer = api.waiting()
        self.assertEqual({k: answer[k] for k in ('count', 'waiting_since', 'longest_wait_hours', 'nearest_deadline')},
                         {'count': 3, 'waiting_since': '2026-11-27 08:00:00', 'longest_wait_hours': 5,
                          'nearest_deadline': '2026-11-29 18:00:00'})
        self.assertEqual([(k['reason'], k['doctype'], k['count'], k['longest_wait_hours']) for k in answer['kinds']],
                         [('approval', 'Purchase Order', 2, 5), ('verify', rules.ATTENDANCE, 1, 3)])
        self.assertEqual([(s['site'], s['count']) for s in answer['sites']], [('S1', 1)])
        self.assertEqual(answer['items'], [
            {'mark': mark('pm@x', 'Purchase Order', 'PO-1'), 'reason': 'approval', 'about': 'purchase',
             'doctype': 'Purchase Order', 'docname': 'PO-1', 'site': None, 'waiting_since': '2026-11-27 08:00:00',
             'deadline': None, 'path': '/desk/purchase-order/PO-1', 'state': 'Pending'},
            {'mark': mark('pm@x', rules.ATTENDANCE, 'FAE-1'), 'reason': 'verify', 'about': 'attendance',
             'doctype': rules.ATTENDANCE, 'docname': 'FAE-1', 'site': 'S1', 'waiting_since': '2026-11-27 10:00:00',
             'deadline': None, 'path': '/desk/field-attendance-entry/FAE-1',
             'state': 'Pending Verification'},
            {'mark': mark('pm@x', 'Purchase Order', 'PO-2'), 'reason': 'approval', 'about': 'purchase',
             'doctype': 'Purchase Order', 'docname': 'PO-2', 'site': None, 'waiting_since': '2026-11-27 10:00:00',
             'deadline': '2026-11-29 18:00:00', 'path': '/desk/purchase-order/PO-2',
             'state': 'Pending'}],
            'the things, oldest first, each with the mark its alert carried and the Desk link (P118)')
        self.assertEqual(answer['items'][0]['mark'], site.pushes[0][3]['pm@x'])
        self.assertNotIn('other@x', json.dumps(answer), 'nobody else who waits')
        fake.session.user = 'nobody@x'
        self.assertEqual(api.waiting(), {'count': 0, 'waiting_since': None, 'longest_wait_hours': 0,
                                         'nearest_deadline': None, 'kinds': [], 'sites': [], 'items': []})

    def test_the_call_is_read_only_and_refuses_a_guest(self):
        source = (HERE / 'api.py').read_text(encoding='utf-8')
        self.assertRegex(source, r"@frappe\.whitelist\(methods=\['GET'\]\)\s*def waiting\(\)")
        self.assertNotIn('user=', source.split('def waiting')[1], 'nobody asks for someone else')
        Site()
        fake.session.user = 'Guest'
        fake.throw = lambda message, error: (_ for _ in ()).throw(error(message))
        with self.assertRaises(fake.AuthenticationError):
            api.waiting()


def action(**values):
    row = {'status': 'Open', 'reference_doctype': 'Purchase Order', 'reference_name': 'PO-1', 'user': None,
           'workflow_state': 'Pending', 'permitted_roles': [types.SimpleNamespace(role='Purchase Manager')]}
    row.update(values)
    return types.SimpleNamespace(get=row.get, **row)


class Triggers(unittest.TestCase):
    def test_an_approval_is_for_role_holders_who_may_read_it_phone_or_not(self):
        site = Site(phones={'pm@x', 'other@x'},
                    roles={'pm@x': ['Purchase Manager'], 'other@x': ['Purchase Manager'], 'clerk@x': ['Purchase Manager'],
                           'actor@x': ['Purchase Manager'], 'hr@x': ['HR Manager']},
                    readable={('pm@x', 'PO-1'), ('clerk@x', 'PO-1'), ('actor@x', 'PO-1')})
        events.on_workflow_action(action())
        site.commit()
        # other@x may not read it (user permissions), hr@x lacks the role, actor@x moved it there.
        self.assertEqual(sorted((r.user, r.channel, r.state, r.reason) for r in site.records.values()),
                         [('clerk@x', 'mail', 'Pending', 'approval'), ('pm@x', 'phone', 'Pending', 'approval')])
        events.on_workflow_action(action(status='Completed'))
        events.on_workflow_action(action(reference_name=None))
        events.on_workflow_action(action(user='hr@x'))  # named, but may not read it
        self.assertEqual(len(site.records), 2)

    def test_an_approval_never_waits_for_those_the_document_belongs_to(self):
        """P118: nobody approves their own document, so it does not wait for them either."""
        site = Site(roles={'pm@x': ['Purchase Manager'], 'clerk@x': ['Purchase Manager']},
                    readable={('pm@x', 'PO-1'), ('clerk@x', 'PO-1')},
                    documents={'Purchase Order': {'PO-1': {'owner': 'clerk@x'}}})
        events.on_workflow_action(action())
        site.commit()
        self.assertEqual([r.user for r in site.records.values()], ['pm@x'])

    def test_a_document_that_cannot_be_read_leaves_nobody_out(self):
        site = Site(roles={'pm@x': ['Purchase Manager']}, readable={('pm@x', 'PO-1')})
        plain = site.get_doc

        def failing(values, name=None):
            if name is not None:
                raise RuntimeError('cannot be read here')
            return plain(values)
        fake.get_doc = failing
        events.on_workflow_action(action())
        site.commit()
        self.assertEqual([r.user for r in site.records.values()], ['pm@x'])

    def notice(self, state):
        site = Site(phones={'pm@x'}, documents={rules.ATTENDANCE: {'FAE-1': {'state': state, 'site': 'S1'}}})
        events.on_notification(types.SimpleNamespace(document_type=rules.ATTENDANCE, document_name='FAE-1', for_user='pm@x'))
        events.on_notification(types.SimpleNamespace(document_type='ToDo', document_name='T1', for_user='pm@x'))
        site.commit()
        return site

    def test_attendance_alerts_only_when_it_waits_or_was_returned_and_the_site_stays_on_the_server(self):
        site = self.notice('Submitted')
        self.assertEqual(site.pushes, [(['pm@x'], 'approval', 'attendance',
                                        {'pm@x': mark('pm@x', rules.ATTENDANCE, 'FAE-1')},
                                        {'needs': 'decide', 'sound': 'ring'})])
        self.assertEqual(site.record('pm@x')[0].site, 'S1', 'the record keeps the site for "what waits for me"')
        for word in ('S1', 'Site A', 'FAE-1', rules.ATTENDANCE):
            self.assertNotIn(word, json.dumps(site.pushes), word)
        self.assertEqual(self.notice('Pending Verification').pushes[0][1], 'verify')
        self.assertEqual(self.notice('Returned').pushes[0][1], 'returned')
        for quiet in ('Approved', 'Draft'):
            self.assertEqual(self.notice(quiet).records, {})

    def test_a_day_waiting_for_hr_waits_once_as_hr_confirm_and_closes_when_hr_decides(self):
        """4.5 on #225 (owner, 2 December 2026): a project manager's own day that waits for HR's confirmation is one
        item, `hr_confirm`, never an `approval` the site's approvals do not list; an approved day's check-out waits
        too; HR's decision closes it."""
        for state, confirmed_at in (('Submitted', None), ('Approved', None)):
            site = Site(phones={'hr@x'}, documents={rules.ATTENDANCE: {'FAE-1': {
                'state': state, 'site': 'S1', 'hr_confirmation_required': 1, 'hr_confirmed_at': confirmed_at}}})
            events.on_notification(types.SimpleNamespace(document_type=rules.ATTENDANCE, document_name='FAE-1',
                                                         for_user='hr@x'))
            site.commit()
            (record,) = site.record('hr@x')
            self.assertEqual((record.reason, record.state), ('hr_confirm', rules.WAITING_FOR_HR), state)
            saved = types.SimpleNamespace(doctype=rules.ATTENDANCE, name='FAE-1', get=dict(
                state='Approved', hr_confirmation_required=1, hr_confirmed_at=datetime.datetime(2026, 12, 2, 9)).get)
            events.on_document_update(saved)
            self.assertTrue(site.record('hr@x')[0].resolved_at, 'HR decided: it waits no more')

    def test_a_saved_document_that_left_its_state_closes_its_records(self):
        site = Site(phones={'pm@x'}, workflows={'Purchase Order': {'workflow_state_field': 'workflow_state'}})
        decide(site, ['pm@x'])
        service.notify(['pm@x'], rules.DECIDE, rules.ATTENDANCE, 'FAE-1', reason='verify', state='Pending Verification')
        site.commit()
        saved = lambda doctype, name, **fields: types.SimpleNamespace(doctype=doctype, name=name, get=fields.get)  # noqa: E731
        events.on_document_update(saved('Purchase Order', 'PO-1', workflow_state='Pending'))
        self.assertEqual(site.signals, [], 'saved in the same state: it still waits')
        events.on_document_update(saved('Purchase Order', 'PO-1', workflow_state='Approved'))
        events.on_document_update(saved(rules.ATTENDANCE, 'FAE-1', state='Verified'))
        self.assertEqual([s[1:3] for s in site.signals],
                         [('remove', {'pm@x': mark('pm@x', 'Purchase Order', 'PO-1')}),
                          ('remove', {'pm@x': mark('pm@x', rules.ATTENDANCE, 'FAE-1')})])
        decide(site, ['pm@x'], 'PO-9')
        events.on_document_trash(saved('Purchase Order', 'PO-9'))
        self.assertTrue(all(r.resolved_at for r in site.records.values()))

    def test_other_saves_cost_no_query_and_nothing_runs_during_a_migrate(self):
        site = Site(workflows={'Purchase Order': {'workflow_state_field': 'workflow_state'}})
        saved = types.SimpleNamespace(doctype='ToDo', name='T1', get={}.get)
        events.on_document_update(saved)
        events.on_document_update(types.SimpleNamespace(doctype=RECORD, name='R1', get={}.get))
        fake.flags = Row(in_migrate=True)
        try:
            events.on_document_update(types.SimpleNamespace(doctype='Purchase Order', name='PO-1', get={}.get))
            events.on_document_trash(saved)
        finally:
            fake.flags = Row()
        self.assertEqual(site.queries, 0)


class Surface(unittest.TestCase):
    def test_the_record_list_is_read_only_for_system_managers(self):
        doc = json.loads((HERE / 'doctype/notification_record/notification_record.json').read_text(encoding='utf-8'))
        self.assertEqual(doc['permissions'], [{'role': 'System Manager', 'read': 1, 'delete': 1, 'report': 1}])
        fields = {f['fieldname']: f for f in doc['fields']}
        self.assertEqual(set(fields), set(doc['field_order']))
        self.assertTrue(fields['open_key']['unique'], 'the database refuses a second open record')
        self.assertTrue(all(f.get('read_only') for f in fields.values()))
        self.assertFalse({'text', 'message', 'content'} & set(fields), 'no text but the sentence of a notice')
        self.assertEqual((fields['subject']['fieldtype'], fields['read_at']['fieldtype']), ('Small Text', 'Datetime'),
                         'the Inbox shows the sentence of a notice and clears it once read (P121)')
        self.assertEqual(doc['module'], 'Notifications')
        self.assertIn('Notifications', (ROOT / 'erpnext_drive_integrations/modules.txt').read_text(encoding='utf-8').splitlines())

    def test_hooks_are_composed_and_the_phone_channel_has_no_triggers_of_its_own(self):
        base = 'erpnext_drive_integrations.notifications.'
        self.assertIn(base + 'events.on_workflow_action', hooks.doc_events['Workflow Action']['after_insert'])
        self.assertIn(base + 'events.on_notification', hooks.doc_events['Notification Log']['after_insert'])
        composed = json.dumps(hooks.doc_events)
        self.assertNotIn('mobile_push.events.on_workflow_action', composed, 'one trigger, or phones ring twice')
        self.assertNotIn('mobile_push.events.on_notification', composed)
        self.assertIn(base + 'events.on_user_update', hooks.doc_events['User']['on_update'])
        guard = [base + 'approvals.guard_own_approval']
        presence = 'erpnext_drive_integrations.custom_hr.presence.'  # P172, loaded always, after the features
        self.assertEqual(hooks.doc_events['*'], dict(
            {'on_update': [base + 'events.on_document_update'], 'on_trash': [base + 'events.on_document_trash']},
            **{event: guard + [presence + 'on_save'] for event in ('validate', 'before_update_after_submit',
                                                                    'before_cancel')},
            before_submit=guard + [base + 'entry_points.hold_submit', base + 'entry_points.refuse_import_submit',
                                   presence + 'on_submit'], on_submit=[presence + 'on_submit']))
        self.assertEqual(hooks.doc_events['Data Import']['validate'], [base + 'entry_points.check_data_import',
                                                                       presence + 'on_data_import'])
        bank = 'erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool.'
        for name in ('create_journal_entry_bts', 'create_payment_entry_bts', 'create_internal_transfer',
                     'create_bulk_internal_transfer'):
            self.assertTrue(hooks.override_whitelisted_methods[bank + name].startswith(base + 'entry_points.'), name)
        from erpnext_drive_integrations.notifications import entry_points
        for path, name, *_ in entry_points.WRAPPED:
            self.assertEqual(hooks.override_whitelisted_methods[path], base + 'entry_points.' + name, path)
            self.assertTrue(callable(getattr(entry_points, name)), name)
        self.assertEqual(hooks.doc_events['HR Settings']['validate'], [base + 'setup.keep_self_approval_blocks'])
        self.assertEqual(hooks.doc_events['Workflow']['validate'], [base + 'setup.check_marks'])
        self.assertIn(base + 'entry_points.check_rest', hooks.auth_hooks, 'after the caller is signed in')
        self.assertNotIn(base + 'entry_points.check_rest', hooks.before_request)
        for method in ('frappe.client.submit', 'frappe.client.cancel', 'frappe.desk.form.save.savedocs',
                       'frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs', 'run_doc_method'):
            target = hooks.override_whitelisted_methods[method]
            self.assertTrue(target.startswith(base + 'entry_points.'), method)
            from erpnext_drive_integrations.notifications import entry_points
            self.assertTrue(callable(getattr(entry_points, target.rsplit('.', 1)[1])), target)
        self.assertIn(base + 'setup.install', hooks.after_migrate)
        self.assertIn(base + 'service.remind', hooks.scheduler_events['hourly'])
        self.assertIn(base + 'service.mail_notices', hooks.scheduler_events['hourly'])
        self.assertIn(base + 'service.purge', hooks.scheduler_events['daily'])

    def test_logs_and_the_removal_signal_carry_no_content(self):
        source = (HERE / 'service.py').read_text(encoding='utf-8')
        for line in (part.split('\n')[0] for part in source.split('frappe.log_error(')[1:]):
            self.assertNotIn('text', line)
            self.assertNotIn('user', line)
        self.assertIn('sender.send(phones, rules.REMOVE, marks=', source)
        self.assertNotIn('site_label', source, 'a site\'s name never goes to a phone')


class Settings(unittest.TestCase):
    """Notification Service Settings: the admin's values are used; a missing or bad one never stops the service."""

    def settings(self, **values):
        logged = []
        fake.get_cached_doc = lambda doctype: types.SimpleNamespace(get=values.get) if doctype == 'Notification Service Settings'             else (_ for _ in ()).throw(AssertionError(doctype))
        fake.log_error = lambda *a: logged.append(a)
        self.addCleanup(lambda: delattr(fake, 'get_cached_doc'))
        return logged

    def notice(self, site):
        made = service.notify(['a@x'], rules.INFORM, 'Leave Application', 'LAP-9', state='Approved', text='Approved.')
        site.commit()
        return made[0]

    def test_the_admin_chooses_when_notices_are_mailed(self):
        site = Site(now=at(27, 9))
        self.settings(notice_mail=1, notice_mail_after_hours=1)
        self.notice(site)
        site.now = at(27, 10)
        self.assertEqual(service.mail_notices(), 1)

    def test_notice_mail_switched_off_sends_nothing(self):
        site = Site(now=at(27, 9))
        self.settings(notice_mail=0)
        self.notice(site)
        site.now = at(27, 14)
        self.assertEqual((service.mail_notices(), site.mails), (0, []))

    def test_a_bad_stored_value_is_logged_and_the_defaults_apply(self):
        Site()
        logged = self.settings(reminder_hours=0)
        self.assertEqual(service.timing(), rules.DEFAULT)
        self.assertEqual(len(logged), 1)

    def test_without_the_settings_record_the_defaults_apply(self):
        Site()
        fake.get_cached_doc = lambda doctype: (_ for _ in ()).throw(LookupError(doctype))
        self.addCleanup(lambda: delattr(fake, 'get_cached_doc'))
        self.assertEqual(service.timing(), rules.DEFAULT)

    def test_the_settings_page_checks_the_limits_on_save(self):
        import json
        path = ROOT / 'erpnext_drive_integrations/notifications/doctype/notification_service_settings/notification_service_settings.json'
        doctype = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual((doctype['issingle'], doctype['track_changes']), (1, 1))
        names = {f['fieldname'] for f in doctype['fields']}
        self.assertTrue(set(service.SETTING_FIELDS) <= names)
        defaults = {f['fieldname']: f.get('default') for f in doctype['fields']}
        self.assertEqual(rules.timing({k: defaults[k] for k in service.SETTING_FIELDS}), rules.DEFAULT)

    def test_the_settings_page_does_not_take_a_frappe_name(self):
        # Frappe has its own "Notification Settings" (each person's notification choices). A DocType of ours with
        # that name replaced Frappe's on migrate and broke clearing the cache (test site, 30 November 2026).
        import json
        path = ROOT / 'erpnext_drive_integrations/notifications/doctype/notification_service_settings/notification_service_settings.json'
        doctype = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(doctype['name'], 'Notification Service Settings')
        self.assertEqual(service.SETTINGS, doctype['name'])


if __name__ == '__main__':
    unittest.main()

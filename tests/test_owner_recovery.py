"""P398: getting ownership back (`custom_hr/owner_recovery.py`) over the real new-phone flow of `test_phone_signup`.

These fail if anything but the owner's own ways gives the owner's account a new phone key; if a step works without the
owner's own fresh, live face or with a face changed since the owner accepted it; if a wrong master password is not
counted, or a sixth try works within the hour; if a code, the address or the password is kept or shown anywhere; if the
24 hours can be cut short or not be stopped, also after the master password (26 December 2026); if fewer than 3 of 4 votes are enough, or pausing or removing someone
makes the vote smaller; if administrators can learn that a master password exists; or if any way through it ends with
another person being the owner.
"""
import json
import sys
import types
import unittest
from datetime import timedelta, timezone
from pathlib import Path
from unittest import mock

import test_phone_signup as base
from test_phone_signup import INSTALL, NOW, OTHER_INSTALL, SERVICE, TABLES, code_of, fake, mobile_signup, rules, signup

sessions = types.ModuleType('frappe.sessions')
sessions.clear_sessions = None
sys.modules.setdefault('frappe.sessions', sessions)
base.utils.getdate = lambda value=None: base.utils.get_datetime(value or NOW[0]).date()

from erpnext_drive_integrations.custom_hr import (owner_api, owner_hooks, owner_recovery, owner_rules, ownership,  # noqa: E402
                                                  presence, request_log, send_token, work_from_home)
from erpnext_drive_integrations.portal import sso  # noqa: E402

OWNER, PASSWORD, MAIL = 'ravi@example.com', 'Quartz!Lemon7&Otter', 'ravi@mail.example.net'
INDIA = timezone(timedelta(hours=5, minutes=30))   # what base.utils.get_system_timezone names
ADMINS = sorted(['admin@example.com', 'admin2@example.com', 'admin3@example.com', 'admin4@example.com'])
FACE = 'Field Face Enrolment'


class Doc(dict):
    __getattr__ = dict.get


class Site(unittest.TestCase):
    ask, cue, face = base.Rekey.ask, base.Rekey.cue, base.Rekey.face

    def setUp(self):
        base.reset()
        self.faces, before = base.FakeFaces(), signup._face_service
        signup._face_service = lambda: self.faces
        self.addCleanup(setattr, signup, '_face_service', before)
        SERVICE[0].key('old-key', 7)
        TABLES['Notification Log'], TABLES['Activity Log'], TABLES['Company'] = {}, {}, {}
        TABLES['Email Domain'] = {'d': {'name': 'example.com'}}
        TABLES['Email Account'] = {}
        TABLES['Phone Sign-up Request']['PSU-FIRST'] = {
            'name': 'PSU-FIRST', 'state': rules.ENROLLED, 'kind': rules.FIRST, 'account': OWNER, 'user': OWNER,
            'employee': 'EMP-1', 'signup_hash': 'first', 'modified': NOW[0]}
        for user in ADMINS[1:3]:
            TABLES['User'][user] = dict(TABLES['User']['admin@example.com'], name=user, email=user)
            base.ROLES[user] = ['System Manager']
        TABLES['User'][OWNER]['full_name'] = 'Ravi Kumar'
        TABLES[FACE] = {'EMP-1': {'name': 'EMP-1', 'employee': 'EMP-1', 'templates': 'locked:[1]', 'model_id': 'm'}}
        self.mails, self.paused = [], set()
        fake.local.site = 'site1'
        ownership.forget()
        fake.db.sql = lambda query, values=None, **_: [[TABLES['Owner Record']['owner']['sealed']]]
        TABLES['Owner Record'] = {'owner': {'name': 'owner', 'sealed': ownership.seal(ownership.EMPTY)}}
        for patch in (
                mock.patch.object(ownership, '_clock', create=True, side_effect=lambda: NOW[0].replace(tzinfo=INDIA)),
                mock.patch.object(ownership, 'zone', create=True, side_effect=lambda: INDIA),
                mock.patch.object(base.password, 'decrypt', create=True, side_effect=lambda text: text[len('locked:'):]),
                mock.patch.object(owner_recovery, '_send', side_effect=lambda *m: self.mails.append(m) or True),
                mock.patch.object(ownership, 'require_app', side_effect=lambda: fake.session.user),
                mock.patch.object(ownership, 'signed', side_effect=lambda: fake.session.user),
                mock.patch.object(presence, 'guard'),
                mock.patch.object(presence, 'suspended', return_value=False),
                mock.patch.object(sso, 'session_subject', side_effect=lambda: 'sub-' + fake.session.user),
                mock.patch.object(send_token, 'end'),
                mock.patch.object(owner_rules, 'SCRYPT', {'n': 2 ** 4, 'r': 8, 'p': 1}),
                mock.patch.object(owner_rules.password_problem, '__defaults__', ((), lambda *_: False)),
                mock.patch.object(work_from_home, 'same_human',
                                  side_effect=lambda user, employee: TABLES['Employee'][employee]['user_id'] == user)):
            patch.start()
            self.addCleanup(patch.stop)
        with ownership.change() as state:
            state.update(admins=list(ADMINS), owner={'user': OWNER, 'sub': 'sub-' + OWNER, 'employee': 'EMP-1', 'since': None},
                         private={'password': owner_rules.password_hash(PASSWORD), 'mail': MAIL})
            owner_recovery.keep_face(state)

    # ---------- the new phone ----------
    def phone(self, install=INSTALL):
        """The owner's new phone after its face check: its sign-up ID and its request."""
        self.answer = self.ask(install=install)
        self.assertEqual(self.face(self.answer, install=install)['state'], 'face_matched')
        self.name = next(n for n, r in TABLES['Phone Sign-up Request'].items()
                         if r['signup_hash'] == rules.signup_hash(self.answer['signup_id']))
        return self.answer['signup_id']

    def face_again(self):
        self.assertEqual(self.face(self.answer)['state'], 'face_matched')

    def row(self):
        return TABLES['Phone Sign-up Request'][self.name]

    def new(self, call, *args, install=INSTALL, signup_id=None):
        """A call of the phone without a key."""
        fake.session.user = 'Guest'
        fake.local.response = {}
        ownership.forget()
        return self.stored(call(signup_id or self.answer['signup_id'], install, *args))

    def stored(self, answer):
        """What follows once the call is stored: its own next step, then the job for the mails."""
        request_log.then()
        owner_recovery.send_mails()
        ownership.forget()
        return answer

    def refused(self, call, *args, **more):
        code = code_of(lambda: self.new(call, *args, **more))[0]
        ownership.forget()
        return code

    def as_(self, user, call, *args):
        fake.session.user = user
        fake.local.response = {}
        ownership.forget()
        return self.stored(call(*args))

    def as_refused(self, user, call, *args):
        code = code_of(lambda: self.as_(user, call, *args))[0]
        ownership.forget()
        return code

    def step(self):
        return self.new(owner_api.owner_recover_state)

    def notices(self, code):
        text = owner_rules.TEXTS[code]
        return sorted(n['for_user'] for n in TABLES['Notification Log'].values() if n['subject'] == text)

    def code_mailed(self):
        return [m[2] for m in self.mails if m[1] == owner_rules.TEXTS['mail_code_subject']][-1].split()[3].strip('.')

    def everything_stored(self):
        return json.dumps([TABLES, base.LOGGED, base.SENT, fake.cache.store], default=str)


class NobodyElse(Site):
    def test_the_owners_new_phone_is_nobody_elses_to_confirm(self):
        self.phone()
        self.assertEqual(base.TOLD, [], 'nobody is asked')
        self.assertEqual(self.row()['identity_checkers'], '')
        self.assertFalse(self.row().get('photo'), 'and no photo is kept for anybody')
        for user in ('pm@example.com', 'hrhead@example.com', *ADMINS):
            base.as_user(user)
            self.assertIsNotNone(code_of(lambda: signup.confirm_rekey(self.name, base.version(self.name)))[0], user)
        doc = fake.get_doc('Phone Sign-up Request', self.name)
        self.assertEqual(code_of(lambda: signup._approve_rekey(doc, 'pm@example.com', 'project_manager'))[0], 'owner_only')
        self.assertEqual(self.row()['state'], rules.FACE_MATCHED)

    def test_a_full_sign_up_is_no_way_round(self):
        doc = types.SimpleNamespace(state=rules.CONFIRMED, account=OWNER)
        with mock.patch.object(signup, 'config', side_effect=AssertionError('too late')):
            self.assertEqual(code_of(lambda: signup._grant(doc, ADMINS[0], OWNER))[0], 'owner_only')

    def test_it_only_ever_works_for_the_owners_own_account(self):
        # An administrator's own re-key, right password or not, right code or not: not found, as for nobody.
        TABLES['Employee']['EMP-A'] = {'name': 'EMP-A', 'user_id': ADMINS[0], 'status': 'Active', 'cell_number': '9111111111',
                                       'employee_name': 'Admin'}
        self.phone()
        self.row().update(account=ADMINS[0], user=ADMINS[0], employee='EMP-A')
        for call, *args in ((owner_api.owner_recover_state,), (owner_api.owner_recover_password, PASSWORD),
                            (owner_api.owner_recover_code_send,), (owner_api.owner_recover_code, '1'),
                            (owner_api.owner_recover_vote_ask,)):
            self.assertEqual(self.refused(call, *args), 'not_found', call.__name__)
        self.row().update(account=OWNER, user=OWNER, employee='EMP-A')
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD), 'not_found', 'the pinned employee only')
        self.assertEqual(ownership.current()['owner']['user'], OWNER)

    def test_another_phone_cannot_use_the_request(self):
        signup_id = self.phone()
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD, install=OTHER_INSTALL), 'not_found')
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD, signup_id=signup_id[:-2] + ('yy' if signup_id.endswith('zz') else 'zz')), 'not_found')

    def test_no_step_ever_changes_who_the_owner_is(self):
        before = dict(ownership.current()['owner'])
        self.phone()
        self.new(owner_api.owner_recover_password, PASSWORD)
        ownership.forget()
        self.assertEqual(ownership.current()['owner'], before)
        source = Path(owner_recovery.__file__).read_text(encoding='utf-8')
        self.assertNotIn("state['owner'] =", source)
        self.assertNotIn("['sub']", source)
        self.assertNotIn('owner=', source)


class TheFace(Site):
    def test_no_step_without_a_fresh_face(self):
        self.phone()
        NOW[0] += timedelta(minutes=61)
        for call, *args in ((owner_api.owner_recover_password, PASSWORD), (owner_api.owner_recover_code_send,),
                            (owner_api.owner_recover_code, '1'), (owner_api.owner_recover_vote_ask,)):
            self.assertEqual(self.refused(call, *args), 'face_needed', call.__name__)
        self.assertEqual(self.as_refused(OWNER, owner_recovery.by_old_phone), 'face_needed')
        self.assertEqual(self.step()['state'], 'face_needed')
        self.face_again()
        self.assertEqual(self.new(owner_api.owner_recover_password, PASSWORD)['state'], 'waiting')

    def test_a_face_changed_since_the_owner_accepted_it_opens_nothing(self):
        self.phone()
        TABLES[FACE]['EMP-1']['templates'] = 'locked:[2]'      # written around the guards
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD), 'face_not_usable')
        answer = self.ask(install=OTHER_INSTALL)
        self.assertEqual(code_of(lambda: self.face(answer, install=OTHER_INSTALL))[0], 'face_not_usable')

    def test_without_a_registered_face_there_is_no_way_here(self):
        self.phone()
        TABLES[FACE].clear()
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD), 'face_not_usable')


class OldPhone(Site):
    def test_the_owner_accepts_the_new_phone_on_the_old_one(self):
        self.phone()
        for user in (*ADMINS, 'pm@example.com'):
            self.assertEqual(self.as_refused(user, owner_recovery.by_old_phone), 'owner_only')
        self.as_(OWNER, owner_recovery.by_old_phone)
        self.assertEqual(self.row()['state'], rules.APPROVED)
        self.assertEqual(self.step()['state'], 'accepted')

    def test_the_new_key_ends_the_story_and_the_administrators_hear_of_it(self):
        signup_id = self.phone()
        self.as_(OWNER, owner_recovery.by_old_phone)
        fake.session.user = 'Guest'
        self.assertIn('invitation_url', json.dumps(mobile_signup.status(signup_id=signup_id, install_id=INSTALL)))
        SERVICE[0].key('new-key', 7)
        NOW[0] += timedelta(minutes=1)
        self.stored(mobile_signup.status(signup_id=signup_id, install_id=INSTALL))
        self.assertEqual(self.row()['state'], rules.ENROLLED)
        self.assertEqual(self.notices('new_phone'), sorted([*ADMINS, OWNER]))
        self.assertEqual([k['pk'] for k in SERVICE[0].keys], ['new-key'], 'the old phone key is gone')
        self.assertIn((MAIL, owner_rules.TEXTS['new_phone']), [m[:2] for m in self.mails])
        self.assertEqual(self.notices('notice_new_phone_reason'), [], 'no password was used')
        ownership.forget()
        self.assertIsNone(ownership.current()['recovery'])


class MasterPassword(Site):
    def test_right_at_once_wrong_counted_and_closed_for_an_hour(self):
        self.phone()
        for _ in range(4):
            self.assertEqual(self.refused(owner_api.owner_recover_password, 'Wrong!Lemon7&Otter'), 'password_wrong')
        self.assertEqual(self.notices('asked'), [])
        self.assertEqual(self.refused(owner_api.owner_recover_password, 'Wrong!Lemon7&Otter'), 'password_locked')
        self.assertEqual(self.notices('notice_owner_tries'), sorted([*ADMINS, OWNER]), 'the administrators hear that somebody tries')
        self.assertEqual(self.notices('asked'), [], 'nothing runs that they could stop')
        self.assertEqual(self.as_refused(ADMINS[0], owner_recovery.stop), 'nothing_to_stop')
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD), 'password_locked', 'the right one too')
        self.assertEqual(len(self.notices('notice_owner_tries')), len(ADMINS) + 1, 'once for each lock')
        NOW[0] += timedelta(minutes=59)
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD), 'password_locked')
        NOW[0] += timedelta(minutes=2)
        self.assertEqual(self.step()['state'], 'face_needed')
        self.face_again()
        self.assertEqual(self.new(owner_api.owner_recover_password, PASSWORD)['state'], 'waiting')
        self.assertEqual(self.row()['state'], rules.FACE_MATCHED, 'nothing is accepted yet')

    def test_the_right_one_waits_24_hours_and_everybody_is_told(self):
        self.phone()
        answer = self.new(owner_api.owner_recover_password, PASSWORD)
        self.assertEqual((answer['state'], answer['text']), ('waiting', owner_rules.TEXTS['waiting']))
        self.assertEqual(self.notices('asked'), sorted([*ADMINS, OWNER]))
        self.assertIn(MAIL, [m[0] for m in self.mails if m[1] == owner_rules.TEXTS['asked']])
        self.assertEqual(self.notices('notice_new_phone_reason'), [OWNER], 'the old phone alone hears what it was')
        self.assertIn(MAIL, [m[0] for m in self.mails if m[1] == owner_rules.TEXTS['notice_new_phone_reason']])
        self.assertNotIn('password', json.dumps(base.SENT, default=str).lower(), 'no such mail lies in the queue')
        NOW[0] += timedelta(hours=23, minutes=59)
        self.assertEqual((self.step()['state'], self.row()['state']), ('waiting', rules.FACE_MATCHED))
        for again in (lambda: self.refused(owner_api.owner_recover_password, PASSWORD),
                      lambda: self.refused(owner_api.owner_recover_code_send)):
            self.assertIn(again(), ('request_running', 'face_needed'), 'asking again shortens nothing')
        NOW[0] += timedelta(minutes=2)
        self.assertEqual(self.step()['state'], 'face_needed')
        self.face_again()
        self.assertEqual((self.step()['state'], self.row()['state']), ('accepted', rules.APPROVED))

    def test_the_old_phone_or_any_administrator_stops_it_until_the_new_key(self):
        for late in (False, True):
            for user in (OWNER, ADMINS[3]):
                with self.subTest(user=user, late=late):
                    self.doCleanups()
                    self.setUp()
                    self.phone()
                    self.new(owner_api.owner_recover_password, PASSWORD)
                    if late:
                        NOW[0] += timedelta(hours=24, minutes=1)
                        self.step()
                        self.face_again()
                        self.assertEqual(self.step()['state'], 'accepted')
                    pending = self.as_(ADMINS[0], owner_recovery.pending)
                    self.assertTrue(pending['may_stop'])
                    self.assertNotIn('password', json.dumps(pending).lower())
                    self.as_(user, owner_recovery.stop)
                    self.assertEqual((self.step()['state'], self.row()['state']), ('stopped', rules.REFUSED))

    def test_the_count_holds_for_another_request_too(self):
        self.phone()
        for _ in range(4):
            self.refused(owner_api.owner_recover_password, 'Wrong!Lemon7&Otter')
        self.phone(install=OTHER_INSTALL)
        self.assertEqual(self.refused(owner_api.owner_recover_password, 'x', install=OTHER_INSTALL), 'password_locked')

    def test_the_count_is_written_before_the_refusal(self):
        self.phone()
        base.COMMITS.clear()
        self.refused(owner_api.owner_recover_password, 'Wrong!Lemon7&Otter')
        self.assertEqual(len(base.COMMITS), 1)

    def test_nobody_else_learns_that_one_exists(self):
        self.phone()
        for _ in range(5):
            self.refused(owner_api.owner_recover_password, 'Wrong!Lemon7&Otter')
        NOW[0] += timedelta(minutes=61)
        self.step()
        self.face_again()
        self.new(owner_api.owner_recover_password, PASSWORD)
        pending = self.as_(ADMINS[0], owner_recovery.pending)
        theirs = [n for n in TABLES['Notification Log'].values() if n['for_user'] != OWNER]
        told = json.dumps([pending, theirs, list(TABLES['Activity Log'].values()), self.row()], default=str).lower()
        self.assertNotIn('password', told)
        self.assertNotIn('master', told)

    def test_the_text_itself_is_kept_nowhere(self):
        self.phone()
        self.refused(owner_api.owner_recover_password, 'Wrong!Lemon7&Otter')
        self.new(owner_api.owner_recover_password, PASSWORD)
        for text in (PASSWORD, 'Wrong!Lemon7'):
            self.assertNotIn(text, self.everything_stored())

    def test_the_owner_changes_it(self):
        self.assertEqual(self.as_refused(ADMINS[0], owner_recovery.set_password, 'Another!Lemon7&Otter'), 'owner_only')
        self.assertEqual(self.as_refused(OWNER, owner_recovery.set_password, 'Kumar!Kumar7&Kumar'), 'password_common', 'the own name')
        self.as_(OWNER, owner_recovery.set_password, 'Another!Lemon7&Otter')
        self.phone()
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD), 'password_wrong')
        self.assertEqual(self.new(owner_api.owner_recover_password, 'Another!Lemon7&Otter')['state'], 'waiting')


class RecoveryMail(Site):
    def test_an_address_outside_our_own_mail_confirmed_with_its_code(self):
        for address, code in (('ravi@example.com', 'mail_not_outside'), ('x@mail.example.com', 'mail_not_outside'),
                              ('nothing', 'mail_invalid')):
            self.assertEqual(self.as_refused(OWNER, owner_recovery.set_mail, address), code, address)
        self.assertEqual(self.as_refused(ADMINS[0], owner_recovery.set_mail, 'x@mail.example.net'), 'owner_only')
        self.as_(OWNER, owner_recovery.set_mail, 'new@mail.example.net')
        self.assertEqual(ownership.read()['private']['mail'], MAIL, 'not before its code was entered')
        self.assertEqual(self.as_refused(OWNER, owner_recovery.confirm_mail, '00000000'), 'code_wrong')
        self.as_(OWNER, owner_recovery.confirm_mail, self.code_mailed())
        ownership.forget()
        self.assertEqual(ownership.read()['private']['mail'], 'new@mail.example.net')

    def test_the_code_then_24_hours_then_a_face_again(self):
        self.phone()
        answer = self.new(owner_api.owner_recover_code_send)
        self.assertEqual(answer['text'], 'We sent a code to your recovery email. Enter it here.')
        self.assertNotIn(MAIL, json.dumps(answer))
        self.assertNotIn(self.code_mailed(), self.everything_stored())
        self.assertEqual(self.refused(owner_api.owner_recover_code, '00000000'), 'code_wrong')
        answer = self.new(owner_api.owner_recover_code, self.code_mailed())
        self.assertEqual((answer['state'], answer['text']), (
            'waiting', 'Your request is accepted. You are the owner again in 24 hours, unless someone stops it.'))
        self.assertEqual(self.notices('asked'), sorted([*ADMINS, OWNER]))
        self.assertIn(MAIL, [m[0] for m in self.mails if m[1] == owner_rules.TEXTS['asked']])
        NOW[0] += timedelta(hours=23, minutes=59)
        self.assertEqual((self.step()['state'], self.row()['state']), ('waiting', rules.FACE_MATCHED))
        NOW[0] += timedelta(minutes=2)
        self.assertEqual(self.step()['state'], 'face_needed')
        self.face_again()
        self.assertEqual((self.step()['state'], self.row()['state']), ('accepted', rules.APPROVED))

    def test_a_code_is_for_one_request_once_and_five_tries(self):
        self.phone()
        self.new(owner_api.owner_recover_code_send)
        code = self.code_mailed()
        for _ in range(5):
            self.assertEqual(self.refused(owner_api.owner_recover_code, '00000000'), 'code_wrong')
        self.assertEqual(self.refused(owner_api.owner_recover_code, code), 'code_expired')
        self.new(owner_api.owner_recover_code_send)
        NOW[0] += timedelta(minutes=16)
        self.assertEqual(self.refused(owner_api.owner_recover_code, self.code_mailed()), 'code_expired')
        for _ in range(3):
            self.new(owner_api.owner_recover_code_send)
        self.assertEqual(self.refused(owner_api.owner_recover_code_send), 'code_limit')

    def test_no_address_no_way(self):
        with ownership.change() as state:
            state['private']['mail'] = None
        self.phone()
        self.assertNotIn('recovery_email', self.step()['ways'])
        self.assertEqual(self.refused(owner_api.owner_recover_code_send), 'way_not_available')

    def test_a_request_too_old_to_end_is_refused(self):
        self.phone()
        self.row()['expires_at'] = NOW[0] + timedelta(hours=24)
        self.assertEqual(self.refused(owner_api.owner_recover_code_send), 'request_too_old')


    def test_a_last_vote_at_the_very_end_still_gives_the_owner_the_whole_time(self):
        self.phone()
        self.new(owner_api.owner_recover_vote_ask)
        began, epoch = NOW[0], base.time.time()
        self.assertEqual(self.row()['expires_at'], began + timedelta(hours=72))

        def later(**more):
            NOW[0] = began + timedelta(**more)
            clock = mock.patch.object(signup.time, 'time', return_value=epoch + timedelta(**more).total_seconds())
            clock.start()
            self.addCleanup(clock.stop)
        for user in ADMINS[:2]:
            self.as_(user, owner_recovery.vote)
        self.assertEqual(self.row()['expires_at'], began + timedelta(hours=72), 'nothing counts yet')
        later(hours=71, minutes=55)
        self.assertTrue(self.as_(ADMINS[2], owner_recovery.vote)['reached'])
        later(hours=80)
        signup.sweep()
        self.assertEqual((self.row()['state'], self.step()['state']), (rules.FACE_MATCHED, 'waiting'))
        self.assertTrue(self.as_(ADMINS[0], owner_recovery.pending)['running'], 'it can still be stopped')
        later(hours=71 + 24 + 20)
        signup.sweep()
        self.assertEqual(self.step()['state'], 'face_needed')
        self.face_again()      # past the time that is written in the request's own ID
        self.assertEqual(self.step()['state'], 'accepted')

    def test_every_way_waits_a_day_for_the_owner_after_its_24_hours_and_not_longer(self):
        self.phone()
        NOW[0] += timedelta(hours=46)
        self.assertEqual(self.step()['state'], 'face_needed')
        self.face_again()
        self.assertEqual(self.new(owner_api.owner_recover_password, PASSWORD)['state'], 'waiting')
        self.assertEqual(self.row()['expires_at'], NOW[0] + timedelta(hours=48))
        NOW[0] += timedelta(hours=48, minutes=1)
        signup.sweep()
        self.assertEqual(self.row()['state'], rules.EXPIRED)
        self.assertEqual(self.refused(owner_api.owner_recover_state), 'not_found')

    def test_a_vote_for_a_request_that_has_ended_starts_nothing(self):
        self.phone()
        self.new(owner_api.owner_recover_vote_ask)
        for user in ADMINS[:2]:
            self.as_(user, owner_recovery.vote)
        NOW[0] += timedelta(hours=72, minutes=1)
        self.assertEqual(self.as_refused(ADMINS[2], owner_recovery.vote), 'not_found', 'before the sweep')
        signup.sweep()
        self.assertEqual(self.as_refused(ADMINS[2], owner_recovery.vote), 'not_found', 'and after it')
        self.assertEqual(self.notices('asked'), [OWNER])

    def test_nobody_elses_request_outlives_the_time_in_its_id(self):
        self.phone()
        self.row()['expires_at'] = NOW[0] + timedelta(hours=200)
        with mock.patch.object(owner_recovery, 'handles', return_value=False), \
                mock.patch.object(signup.time, 'time', return_value=base.time.time() + 73 * 3600):
            self.assertEqual(code_of(lambda: self.cue(self.answer))[0], 'not_found')

    def test_who_administers_the_sign_in_service_hears_it_at_the_first_step_of_every_way(self):
        self.phone()
        SERVICE[0].users[OWNER]['is_superuser'] = True
        for call, more in ((owner_api.owner_recover_password, [PASSWORD]), (owner_api.owner_recover_code_send, []),
                           (owner_api.owner_recover_vote_ask, [])):
            self.assertEqual(self.refused(call, *more), 'signin_admin_account', call.__name__)
        self.assertEqual(self.as_refused(OWNER, owner_recovery.by_old_phone), 'signin_admin_account')
        self.assertEqual((self.mails, self.notices('asked'), self.notices('vote')), ([], [], []))
        self.assertIsNone(ownership.current()['recovery'])
        SERVICE[0].users[OWNER]['is_superuser'] = False
        self.assertEqual(self.new(owner_api.owner_recover_password, PASSWORD)['state'], 'waiting')

    def test_without_an_active_account_there_no_way_begins(self):
        self.phone()
        there = SERVICE[0].users.pop(OWNER)
        SERVICE[0].users[ADMINS[1]] = {'pk': 91, 'username': ADMINS[1], 'is_active': True}
        for users in ({}, {OWNER: dict(there, is_active=False)}):
            SERVICE[0].users.update(users)
            for call, more in ((owner_api.owner_recover_password, [PASSWORD]), (owner_api.owner_recover_code_send, []),
                               (owner_api.owner_recover_vote_ask, [])):
                self.assertEqual(self.refused(call, *more), 'no_signin_account', call.__name__)
        self.assertEqual((self.mails, self.notices('asked'), self.notices('vote')), ([], [], []))
        self.assertIsNone(ownership.current()['recovery'])

    def test_a_sign_in_service_that_shows_us_nobody_delays_no_first_step(self):
        self.phone()
        SERVICE[0].users.clear()
        self.assertEqual(self.new(owner_api.owner_recover_password, PASSWORD)['state'], 'waiting')

    def test_a_sign_in_service_that_is_away_delays_no_first_step(self):
        self.phone()
        from erpnext_drive_integrations.custom_hr import signin_service
        away = signup.authentik.SigninServiceError('away')
        with mock.patch.object(signin_service, 'client', side_effect=away), mock.patch.object(signup, 'client', side_effect=away):
            self.assertIsNone(signup.signin_administrator(OWNER))
            self.assertEqual(self.new(owner_api.owner_recover_password, PASSWORD)['state'], 'waiting')

    def test_the_owners_page_can_warn_long_before(self):
        for full in (True, False):
            SERVICE[0].users[OWNER]['is_superuser'] = full
            fake.cache.delete_value('p398:signin_administrator:' + OWNER)
            self.assertIs(owner_recovery.signin_administrator(OWNER), full)
        SERVICE[0].users[OWNER]['is_superuser'] = True
        self.assertIs(owner_recovery.signin_administrator(OWNER), False, 'kept for ten minutes')
        fake.cache.delete_value('p398:signin_administrator:' + OWNER)
        self.assertIsNone(owner_recovery.signin_administrator(OWNER, ask=False), 'nothing is asked while the record is held')
        self.assertIs(self.as_(OWNER, owner_api.owner_state)['signin_administrator'], True)
        self.assertNotIn('signin_administrator', self.as_(ADMINS[0], owner_api.owner_state), 'nobody else hears of it')

    def test_the_mail_of_the_first_step_names_nobody_who_confirms(self):
        sent = []
        with mock.patch.object(fake, 'sendmail', side_effect=lambda **more: sent.append(more), create=True):
            self.phone()
            with mock.patch.object(owner_recovery, 'handles', return_value=False):
                signup.tell_person(signup.lock(self.name), 'rekey_asked')
        self.assertEqual(len(sent), 2)
        self.assertNotIn('project manager', sent[0]['message'])
        self.assertIn('It needs a live check of your face. If this was not you, tell HR at once.', sent[0]['message'])
        self.assertIn('project manager', sent[1]['message'], 'everybody else reads what they read before')


class NothingSecretInALog(Site):
    """What Frappe keeps of a request is `frappe.local.form_dict`: its Recorder stores it as it is, its logs hide some fields by their name. The same is
    asked on a real site by tools/new_site/secrets_in_logs.py."""

    def test_the_fields_are_gone_before_a_call_does_anything(self):
        seen = []

        def look(*_, **__):
            seen.append(dict(fake.local.form_dict))
            raise ZeroDivisionError('unexpected')
        for call, field, value, inside in (
                (lambda: owner_api.owner_confirm(PASSWORD, 'r' * 20), 'master_password', PASSWORD, (request_log, 'once')),
                (lambda: owner_api.owner_password_set(PASSWORD, 'r' * 20), 'master_password', PASSWORD, (request_log, 'once')),
                (lambda: owner_api.owner_mail_set(MAIL, 'r' * 20), 'address', MAIL, (request_log, 'once')),
                (lambda: owner_api.owner_mail_confirm('12345678', 'r' * 20), 'code', '12345678', (request_log, 'once')),
                (lambda: owner_api.owner_recover_password('s', 'i', PASSWORD), 'master_password', PASSWORD, (owner_recovery, '_request')),
                (lambda: owner_api.owner_recover_code('s', 'i', '12345678'), 'code', '12345678', (owner_recovery, '_request'))):
            fake.local.form_dict = {field: value, 'request_id': 'r' * 20}
            with mock.patch.object(*inside, side_effect=look), self.assertRaises(ZeroDivisionError):
                call()
            self.assertEqual(seen.pop(), {field: '********', 'request_id': 'r' * 20})

    def test_a_request_refused_before_its_call_keeps_none_either(self):
        path = types.SimpleNamespace(path='/api/method/erpnext_drive_integrations.custom_hr.owner_api.owner_confirm')
        self.assertIn('erpnext_drive_integrations.custom_hr.ownership.hide_secrets', owner_hooks.after_request)
        fake.local.form_dict = {'master_password': PASSWORD, 'code': '1', 'address': MAIL, 'user': 'x'}
        ownership.hide_secrets(response=None, request=path)
        self.assertEqual(fake.local.form_dict, {'master_password': '********', 'code': '********', 'address': '********', 'user': 'x'})
        fake.local.form_dict = {'master_password': PASSWORD, 'code': '1', 'address': 'Street 1'}
        ownership.hide_secrets(response=None, request=types.SimpleNamespace(path='/api/method/other'))
        self.assertEqual(fake.local.form_dict, {'master_password': '********', 'code': '1', 'address': 'Street 1'}, 'other calls keep theirs')

    def test_what_names_a_request_of_a_new_phone_goes_too(self):
        self.assertIn('erpnext_drive_integrations.custom_hr.ownership.hide_secrets', owner_hooks.after_request)
        for call, hidden in (('custom_hr.owner_api.owner_recover_state', True), ('phone_app.mobile_signup.rekey_face', True),
                             ('phone_app.mobile_signup.status', True), ('other.call', False)):
            fake.local.form_dict = {'signup_id': 's', 'install_id': 'i', 'code': 'c', 'key_proof': 'p'}
            ownership.hide_secrets(response=None, request=types.SimpleNamespace(path='/api/method/erpnext_drive_integrations.' + call))
            self.assertEqual([fake.local.form_dict[each] for each in ('signup_id', 'install_id', 'key_proof')], ['********'] * 3 if hidden else ['s', 'i', 'p'], call)
            self.assertEqual(fake.local.form_dict['code'], '********' if 'owner_api' in call else 'c')

    def test_an_error_before_the_call_begins_writes_none_of_it(self):
        import copy
        logger = types.ModuleType('frappe.utils.logger')
        logger.sanitized_dict = lambda form: copy.deepcopy(form)
        with mock.patch.dict(sys.modules, {'frappe.utils.logger': logger}), mock.patch.object(base.utils, 'logger', logger, create=True):
            ownership.quiet_logs()
            once = logger.sanitized_dict
            ownership.quiet_logs()
            self.assertIs(logger.sanitized_dict, once)
            sent = {'signup_id': 's', 'install_id': 'i', 'code': 'c', 'address': MAIL, 'master_password': PASSWORD, 'user': 'x'}
            for path, more, clear in (('/api/method/' + ownership.CALLS + 'owner_mail_set', {}, {'user'}),
                                      ('/api/v2/method/erpnext_drive_integrations.phone_app.mobile_signup.status', {}, {'user', 'code', 'address'}),
                                      ('/', {'cmd': ownership.CALLS + 'owner_recover_code'}, {'user', 'cmd'}),
                                      ('/api/method/other', {}, set(sent) - {'master_password'})):
                form = dict(sent, **more)
                with mock.patch.object(fake.local, 'request', types.SimpleNamespace(path=path), create=True):
                    shown = logger.sanitized_dict(form)
                self.assertEqual({each for each in shown if shown[each] != '********'}, clear, path)
                self.assertEqual(form, dict(sent, **more), 'the call itself still has them')
            self.assertIsNone(logger.sanitized_dict(None))

    def test_the_recorders_copy_of_the_signature_goes_too(self):
        def after(path, **form):
            fake.local._recorder = types.SimpleNamespace(headers={'X-Signed-Decision': 'body.signature', 'Accept': 'x'})
            fake.local.form_dict = form
            try:
                ownership.hide_secrets(response=None, request=types.SimpleNamespace(path=path))
                return fake.local._recorder.headers
            finally:
                del fake.local._recorder
        for path, form in ((ownership.CALLS + 'owner_password_set', {}), ('/api/method/erpnext_drive_integrations.phone_app.mobile_signup.rekey_start', {}), ('/api/method/other', {'master_password': PASSWORD})):
            self.assertEqual(after(path, **form), {'X-Signed-Decision': '********', 'Accept': 'x'})
        self.assertEqual(after('/api/method/other')['X-Signed-Decision'], 'body.signature')

    def test_a_check_that_breaks_says_neither_the_password_nor_where_it_was(self):
        import traceback

        def breaks(value, *_):
            raise ValueError(f'cannot read {value}')
        self.phone()
        for call, which in ((lambda: self.new(owner_api.owner_recover_password, PASSWORD), 'password_matches'),
                            (lambda: self.as_(OWNER, owner_recovery.set_password, PASSWORD), 'password_problem'),
                            (lambda: self.as_(OWNER, owner_recovery.set_password, PASSWORD), 'password_hash')):
            with mock.patch.object(owner_rules, which, breaks):
                try:
                    call()
                    self.fail(which)
                except RuntimeError:
                    text = traceback.format_exc()
            self.assertNotIn(PASSWORD, text)
            self.assertIn('The password could not be checked (ValueError)', text)
            ownership.forget()


class TheTimeZone(Site):
    """An administrator can change the site's time zone; that shortens nothing the owner has, and lengthens nothing."""

    def moved(self, hours):
        """The site's clock as Frappe gives it (`now_datetime`) after such a change; the real time is the same."""
        zone = timezone(timedelta(hours=5.5 + hours))
        for patch in (mock.patch.object(base.utils, 'now_datetime', lambda: NOW[0] + timedelta(hours=hours)),
                      mock.patch.object(ownership, 'zone', create=True, side_effect=lambda: zone)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_24_hours_stay_24_hours(self):
        for hours in (-18, 0):                       # asked in the zone furthest behind; then moved to the furthest ahead
            with self.subTest(hours=hours):
                self.doCleanups()
                self.setUp()
                self.moved(hours)
                self.phone()
                before = self.new(owner_api.owner_recover_password, PASSWORD)
                self.assertEqual(before['accepted_from'], (NOW[0] + timedelta(hours=24 + hours)).isoformat(), 'told in the site\'s time, as before')
                self.moved(8.5)
                self.assertEqual((self.step()['state'], self.row()['state']), ('waiting', rules.FACE_MATCHED))
                NOW[0] += timedelta(hours=23, minutes=59)
                self.assertEqual(self.step()['state'], 'waiting')
                self.assertEqual(self.step()['accepted_from'], (NOW[0] + timedelta(hours=8.5, minutes=1)).isoformat())
                NOW[0] += timedelta(minutes=2)
                self.assertEqual(self.step()['state'], 'face_needed')

    def test_nor_do_the_password_lock_and_the_code_end_sooner_or_live_longer(self):
        self.phone()
        for _ in range(5):
            self.refused(owner_api.owner_recover_password, 'Wrong!Lemon7&Otter')
        self.moved(8.5)
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD), 'password_locked')
        self.new(owner_api.owner_recover_code_send)
        NOW[0] += timedelta(minutes=16)
        self.moved(-18)
        self.assertEqual(self.refused(owner_api.owner_recover_code, self.code_mailed()), 'code_expired')

    def test_an_old_face_check_does_not_become_fresh(self):
        self.phone()
        NOW[0] += timedelta(minutes=61)
        self.moved(-18)
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD), 'face_needed')
        self.moved(0)
        self.assertEqual(self.step()['state'], 'face_needed')
        self.face_again()
        self.moved(8.5)
        self.assertEqual(self.step()['state'], 'choose', 'and a fresh one stays fresh')

    def test_a_face_check_counts_for_its_own_request(self):
        self.phone()
        with ownership.change() as state:
            state['private']['face_at']['request'] = 'PSU-OTHER'
        self.assertEqual(self.refused(owner_api.owner_recover_password, PASSWORD), 'face_needed')

    def test_what_was_stored_before_is_kept_as_the_same_moment(self):
        local = NOW[0].isoformat()
        with ownership.change() as state:
            state['private'].update(locked_until=local, code={'until': local, 'mark': 'x'})
            state.update(recovery={'request': 'r', 'at': local, 'from': local}, next={'user': 'x', 'at': local}, made=local,
                         stops=[{'by': 'x', 'at': local}], paused={'x': {'by': 'y', 'at': local, 'reason': 'z'}, 'w': {'by': 'y', 'at': None}})
            state['owner']['since'] = local
        self.assertEqual(ownership.when(local), NOW[0].replace(tzinfo=INDIA), 'read rightly before the update too')
        with mock.patch.object(owner_recovery, '_send'), mock.patch('erpnext_drive_integrations.custom_hr.administrators.check'):
            for _ in range(2):
                ownership.forget()
                ownership.setup()
        ownership.forget()
        state, utc = ownership.current(), '2026-12-02T04:30:00+00:00'
        self.assertEqual(NOW[0].hour, 10)
        self.assertEqual([state['private']['locked_until'], state['private']['code']['until'], state['recovery']['at'], state['recovery']['from'],
                          state['next']['at'], state['made'], state['stops'][0]['at'], state['paused']['x']['at'], state['owner']['since']], [utc] * 9)
        self.assertIsNone(state['paused']['w']['at'])
        self.assertEqual(ownership.shown(utc), local)

    def test_the_change_is_written_down(self):
        saved = types.SimpleNamespace(time_zone='Pacific/Kiritimati', has_value_changed=lambda field: field == 'time_zone',
                                      get_doc_before_save=lambda: types.SimpleNamespace(time_zone='Asia/Kolkata'))
        self.assertEqual(owner_hooks.doc_events['System Settings'], {'on_update': owner_hooks.O + 'zone_changed'})
        fake.session.user = ADMINS[0]
        with mock.patch.object(ownership, 'tell') as told, mock.patch('erpnext_drive_integrations.custom_hr.app_settings.alert') as inbox:
            ownership.zone_changed(saved)
        text = owner_rules.text('notice_time_zone', **told.call_args.kwargs)
        self.assertTrue(text.endswith(' changed the time zone from Kolkata to Kiritimati.'), text)
        self.assertEqual((told.call_args.args[0], inbox.call_args.args[1:]), (ownership.users(), (text, '')))
        self.assertIn('Asia/Kolkata to Pacific/Kiritimati', json.dumps([TABLES['Activity Log'], base.LOGGED], default=str))
        before = len(TABLES['Activity Log'])
        saved.has_value_changed = lambda field: False
        ownership.zone_changed(saved)
        self.assertEqual(len(TABLES['Activity Log']), before)


class TheVote(Site):
    def asked(self):
        self.phone()
        self.assertEqual(self.new(owner_api.owner_recover_vote_ask)['needed'], 3)

    def test_three_of_four_then_24_hours(self):
        self.asked()
        self.assertEqual(self.notices('vote'), [])
        text = 'Ravi Kumar lost their phone and asks to be the owner again. Call them first to be sure. Approve?'
        self.assertEqual(sorted(n['for_user'] for n in TABLES['Notification Log'].values() if n['subject'] == text), ADMINS)
        self.assertEqual(self.as_(ADMINS[0], owner_recovery.pending)['text'], text)
        self.assertFalse(self.as_(ADMINS[0], owner_recovery.vote)['reached'])
        self.assertEqual(self.as_refused(ADMINS[0], owner_recovery.vote), 'already_voted')
        self.assertFalse(self.as_(ADMINS[1], owner_recovery.vote)['reached'])
        self.assertEqual(self.step()['state'], 'voting')
        self.assertTrue(self.as_(ADMINS[2], owner_recovery.vote)['reached'])
        self.assertEqual(self.step()['state'], 'waiting')
        NOW[0] += timedelta(hours=24, minutes=1)
        self.assertEqual(self.step()['state'], 'face_needed')
        self.face_again()
        self.assertEqual(self.step()['state'], 'accepted')

    def test_only_an_administrator_who_was_asked_votes(self):
        self.asked()
        for user in (OWNER, 'pm@example.com'):
            self.assertEqual(self.as_refused(user, owner_recovery.vote), 'not_allowed', user)
        with ownership.change() as state:
            state['admins'].append('hrhead@example.com')
        self.assertEqual(self.as_refused('hrhead@example.com', owner_recovery.vote), 'not_allowed', 'added since')

    def test_pausing_or_removing_somebody_makes_the_vote_no_smaller(self):
        self.asked()
        with ownership.change() as state:
            state['paused'] = {ADMINS[3]: {'by': ADMINS[0], 'at': None, 'reason': 'x'}}
        self.assertEqual(self.as_refused(ADMINS[3], owner_recovery.vote), 'not_allowed')
        self.as_(ADMINS[0], owner_recovery.vote)
        with ownership.change() as state:
            state['admins'], state['paused'] = ADMINS[:3], {}
        self.assertEqual(self.as_(ADMINS[1], owner_recovery.vote), {'code': 'done', 'votes': 2, 'needed': 3, 'reached': False})

    def test_paused_ones_count_from_the_start(self):
        with ownership.change() as state:
            state['paused'] = {ADMINS[3]: {'by': ADMINS[0], 'at': None, 'reason': 'x'},
                               ADMINS[2]: {'by': ADMINS[0], 'at': None, 'reason': 'x'}}
        self.asked()   # still 3 of 4, though two can vote

    def test_a_vote_of_one_paused_since_no_longer_counts(self):
        self.asked()
        self.as_(ADMINS[0], owner_recovery.vote)
        with ownership.change() as state:
            state['paused'] = {ADMINS[0]: {'by': ADMINS[1], 'at': None, 'reason': 'x'}}
        self.as_(ADMINS[1], owner_recovery.vote)
        self.assertFalse(self.as_(ADMINS[2], owner_recovery.vote)['reached'])

    def test_who_has_left_does_not_vote_and_makes_the_vote_no_smaller(self):
        self.asked()
        self.as_(ADMINS[0], owner_recovery.vote)

        def staff(user):
            return {'user_id': user, 'status': 'Active', 'relieving_date': (NOW[0] - timedelta(days=2)).date()}
        with mock.patch.dict(TABLES['Employee'], {'GONE-0': staff(ADMINS[0]), 'GONE-3': staff(ADMINS[3])}):
            self.assertEqual(self.as_refused(ADMINS[3], owner_recovery.vote), 'not_allowed')
            self.assertEqual(self.as_(ADMINS[1], owner_recovery.vote), {'code': 'done', 'votes': 1, 'needed': 3, 'reached': False})

    def test_the_owner_under_another_account_never_votes(self):
        with ownership.change() as state:
            state['admins'].append(OWNER)
        self.asked()


class Stopping(Site):
    def waiting(self):
        self.phone()
        self.new(owner_api.owner_recover_code_send)
        self.new(owner_api.owner_recover_code, self.code_mailed())

    def test_the_old_phone_or_any_administrator_stops_it(self):
        for user in (OWNER, ADMINS[3]):
            with self.subTest(user):
                self.doCleanups()
                self.setUp()
                self.waiting()
                self.assertEqual(self.as_refused('pm@example.com', owner_recovery.stop), 'not_allowed')
                self.assertEqual(self.as_(user, owner_recovery.stop)['text'], 'The request was stopped. Nothing was changed.')
                self.assertEqual((self.step()['state'], self.row()['state']), ('stopped', rules.REFUSED))
                NOW[0] += timedelta(hours=25)
                self.assertEqual(self.step()['state'], 'stopped')
                self.assertEqual(self.as_refused(user, owner_recovery.stop), 'nothing_to_stop')

    def test_an_administrator_whose_staff_record_says_they_left_still_stops_it(self):
        """Others write the staff records: they could silence the administrators first. Stopping only takes something away."""
        self.waiting()
        with mock.patch.dict(TABLES['Employee'], {'GONE-3': {'user_id': ADMINS[3], 'status': 'Left', 'relieving_date': (NOW[0] - timedelta(days=9)).date()}}):
            self.assertEqual(self.as_(ADMINS[3], owner_recovery.stop)['code'], 'stopped')

    def test_a_leaving_date_silences_no_warning(self):
        """Who writes staff records could else give every administrator a leaving date and then ask for the owner's new phone."""
        gone = {f'GONE-{n}': {'user_id': user, 'status': 'Active', 'relieving_date': (NOW[0] - timedelta(days=9)).date()} for n, user in enumerate(ADMINS)}
        with mock.patch.dict(TABLES['Employee'], gone):
            self.waiting()
            told = {n['for_user'] for n in TABLES['Notification Log'].values()}
        self.assertLessEqual(set(ADMINS), told)

    def test_a_paused_one_stops_nothing(self):
        self.waiting()
        with ownership.change() as state:
            state['paused'] = {ADMINS[3]: {'by': ADMINS[0], 'at': None, 'reason': 'x'}}
        self.assertEqual(self.as_refused(ADMINS[3], owner_recovery.stop), 'not_allowed')

    def test_also_between_the_acceptance_and_the_new_key(self):
        signup_id = self.phone()
        self.as_(OWNER, owner_recovery.by_old_phone)
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=signup_id, install_id=INSTALL)
        self.assertTrue(SERVICE[0].invitations)
        self.as_(OWNER, owner_recovery.stop)
        self.assertFalse(SERVICE[0].invitations, 'the link no longer works')
        self.assertEqual(self.row()['state'], rules.REFUSED)

    def test_one_slow_way_at_a_time(self):
        self.waiting()
        self.assertEqual(self.refused(owner_api.owner_recover_vote_ask), 'request_running')

    def test_a_new_owner_ends_what_ran(self):
        self.waiting()
        with ownership.change() as state:
            owner_recovery.cancel(state)
        self.assertEqual(self.step()['state'], 'choose')


class NobodyKeepsTheOwnerOut(Site):
    """The security review of 25 December 2026: one administrator, or HR, could."""

    def test_no_administrator_refuses_the_owners_new_phone(self):
        self.phone()
        for state in (rules.FACE_NEEDED, rules.FACE_MATCHED, rules.APPROVED):
            self.row()['state'] = state
            for user in (*ADMINS, 'pm@example.com', 'hrhead@example.com'):
                base.as_user(user)
                ownership.forget()
                doc = fake.get_doc('Phone Sign-up Request', self.name)
                self.assertEqual(signup.actions(doc, user), [], (state, user))
                self.assertEqual(code_of(lambda: signup.refuse_request(self.name, 'not today', base.version(self.name)))[0],
                                 'not_allowed', (state, user))
            self.assertEqual(self.row()['state'], state)

    def test_an_accept_at_once_is_not_undone_once_the_person_is_the_owner(self):
        self.phone()
        self.row().update(state=rules.APPROVED, rekey_confirmer_role=rules.AUTO, identity_checkers='pm@example.com',
                          rekey_undo_until=NOW[0] + timedelta(hours=1))
        base.as_user('pm@example.com')
        ownership.forget()
        self.assertEqual(signup.actions(fake.get_doc('Phone Sign-up Request', self.name), 'pm@example.com'), [])
        self.assertEqual(code_of(lambda: signup.rekey_undo(self.name, 'not today'))[0], 'owner_only')

    def test_what_the_old_phone_accepted_is_stopped_by_the_owner_alone(self):
        self.phone()
        self.as_(OWNER, owner_recovery.by_old_phone)
        for user in ADMINS:
            self.assertEqual(self.as_refused(user, owner_recovery.stop), 'nothing_to_stop', user)
            self.assertEqual(self.as_(user, owner_recovery.pending), {'running': False, 'stops': []},
                             'they do not see that a way without 24 hours was used')
        self.assertEqual(self.row()['state'], rules.APPROVED)
        self.assertTrue(self.as_(OWNER, owner_recovery.pending)['may_stop'])
        self.as_(OWNER, owner_recovery.stop)
        self.assertEqual(self.row()['state'], rules.REFUSED)

    def test_the_old_phone_is_the_only_way_at_once(self):
        self.assertEqual(owner_recovery.AT_ONCE, (owner_recovery.BY_PHONE,))
        source = Path(owner_recovery.__file__).read_text(encoding='utf-8')
        self.assertEqual(source.count('_grant(doc, state, '), 3, 'its definition, the old phone, and the end of the 24 hours')

    def test_the_24_hour_ways_are_stopped_by_an_administrator_until_the_new_key(self):
        self.phone()
        self.new(owner_api.owner_recover_code_send)
        self.new(owner_api.owner_recover_code, self.code_mailed())
        NOW[0] += timedelta(hours=24, minutes=1)
        self.step()
        self.face_again()
        self.assertEqual(self.step()['state'], 'accepted')
        self.assertEqual(self.as_(ADMINS[0], owner_recovery.pending)['state'], 'accepted')
        self.as_(ADMINS[0], owner_recovery.stop)
        self.assertEqual(self.row()['state'], rules.REFUSED)

    def test_every_stop_is_told_and_names_who_did_it(self):
        for turn in (1, 2):
            self.phone()
            self.new(owner_api.owner_recover_code_send)
            self.new(owner_api.owner_recover_code, self.code_mailed())
            self.as_(ADMINS[1], owner_recovery.stop)
            self.assertEqual(len(self.notices('stopped')), turn * len([*ADMINS, OWNER]))
            for user in (OWNER, ADMINS[0]):
                stops = self.as_(user, owner_recovery.pending)['stops']
                self.assertEqual([s['by'] for s in stops], [ADMINS[1]] * turn)
                self.assertEqual(sorted(stops[0]), ['at', 'by', 'by_name'], 'never which way')

    def test_the_kept_stops_stay_few(self):
        for _ in range(owner_rules.STOPS_KEPT + 3):
            self.phone()
            self.new(owner_api.owner_recover_vote_ask)
            self.as_(ADMINS[1], owner_recovery.stop)
        self.assertEqual(len(ownership.read()['stops']), owner_rules.STOPS_KEPT)

    def test_the_password_works_after_any_number_of_stops_and_requests(self):
        most = signup.settings()['requests_per_person_day']
        for _ in range(most + 2):
            self.phone()
            self.new(owner_api.owner_recover_vote_ask)
            self.as_(ADMINS[0], owner_recovery.stop)
        self.phone()
        self.assertEqual(self.new(owner_api.owner_recover_password, PASSWORD)['state'], 'waiting')

    def test_a_short_life_of_requests_closes_no_way(self):
        kept = signup.settings
        with mock.patch.object(signup, 'settings', side_effect=lambda: dict(kept(), request_expiry_hours=1)):
            self.phone()
            self.assertEqual(self.new(owner_api.owner_recover_vote_ask)['state'], 'voting')

    def test_somebody_elses_face_uses_up_nothing_of_the_owners(self):
        with mock.patch.object(signup, 'alert') as alerts:
            for _ in range(signup.settings()['rekey_face_tries_day'] + 1):
                signup.count('rekey-face', 'EMP-1', signup.FACE_TRIES_DAY, 99)
            self.phone()
        self.assertIn('-face-tries', str(alerts.call_args_list), 'it is told')
        self.assertEqual(self.new(owner_api.owner_recover_password, PASSWORD)['state'], 'waiting')

    def test_everybody_elses_daily_number_stands(self):
        with ownership.change() as state:
            state['owner'] = None
        most = signup.settings()['requests_per_person_day']
        for _ in range(most + 2):
            self.ask()
        self.assertEqual(len([r for r in TABLES['Phone Sign-up Request'].values() if r.get('kind') == rules.REKEY]), most)

    def test_the_owners_number_or_mail_on_another_record_hides_nobody(self):
        TABLES['Employee']['EMP-X'] = {'name': 'EMP-X', 'user_id': 'pm@example.com', 'status': 'Active', 'employee_name': 'X',
                                       'cell_number': '9876543210', 'personal_email': OWNER}
        self.phone()
        self.assertEqual((self.row()['account'], self.row()['employee']), (OWNER, 'EMP-1'))
        self.assertEqual(self.new(owner_api.owner_recover_password, PASSWORD)['state'], 'waiting')

    def test_stop_locks_the_request_before_the_record_as_every_other_step(self):
        self.phone()
        self.new(owner_api.owner_recover_code_send)
        self.new(owner_api.owner_recover_code, self.code_mailed())
        order, lock, change = [], signup.lock, ownership.change
        with mock.patch.object(signup, 'lock', side_effect=lambda name: order.append('request') or lock(name)), \
                mock.patch.object(ownership, 'change', side_effect=lambda: order.append('record') or change()):
            self.as_(ADMINS[0], owner_recovery.stop)
        self.assertEqual(order[:2], ['request', 'record'])

    def test_a_stop_never_ends_another_request_than_the_one_it_saw(self):
        self.phone()
        self.new(owner_api.owner_recover_vote_ask)
        lock = signup.lock

        def meanwhile(name):
            doc = lock(name)
            ownership.forget()
            with ownership.change() as state:
                state['recovery'] = dict(state['recovery'], request='PSU-OTHER')
            return doc
        with mock.patch.object(signup, 'lock', side_effect=meanwhile):
            self.assertEqual(self.as_refused(ADMINS[0], owner_recovery.stop), 'nothing_to_stop')
        self.assertEqual(self.row()['state'], rules.FACE_MATCHED)


class WhatIsTold(Site):
    def test_asked_goes_out_only_while_a_request_can_be_stopped(self):
        told, tell = [], owner_recovery._tell_all

        def noted(state, code):
            told.append((code, bool(state['recovery'] and not state['recovery']['granted'])))
            tell(state, code)
        with mock.patch.object(owner_recovery, '_tell_all', side_effect=noted):
            self.phone()
            for _ in range(5):
                self.refused(owner_api.owner_recover_password, 'Wrong!Lemon7&Otter')
            self.new(owner_api.owner_recover_code_send)
            self.new(owner_api.owner_recover_code, self.code_mailed())
            self.as_(ADMINS[0], owner_recovery.stop)
            self.phone()
            self.new(owner_api.owner_recover_vote_ask)
            for user in ADMINS[:3]:
                self.as_(user, owner_recovery.vote)
            self.as_(ADMINS[0], owner_recovery.stop)
        self.assertEqual(told, [('notice_owner_tries', False), ('asked', True), ('stopped', False), ('asked', True), ('stopped', False)])


class AfterItIsStored(Site):
    """What reaches outside the database waits for the commit, and is repeated or reported when it fails."""

    def accepted(self):
        signup_id = self.phone()
        self.as_(OWNER, owner_recovery.by_old_phone)
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=signup_id, install_id=INSTALL)
        return signup_id

    def asked_mails(self):
        return [m for m in self.mails if m[1] == owner_rules.TEXTS['asked']]

    def test_a_mail_goes_only_after_the_commit_and_comes_again_until_it_went(self):
        self.phone()
        fake.session.user, fake.local.response = 'Guest', {}
        ownership.forget()
        base.QUEUED.clear()
        with mock.patch.object(owner_recovery, '_send', return_value=False) as send:
            owner_recovery.ask_vote(self.answer['signup_id'], INSTALL)
            self.assertEqual(send.call_count, 0, 'nothing is sent inside the change')
            jobs = [each for each in base.QUEUED if each[0].endswith('owner_recovery.send_mails')]
            self.assertEqual([each[1] for each in jobs], [{'queue': 'short', 'enqueue_after_commit': True}], 'neither an address nor a text')
            for minutes, tries in ((0, 1), (1, 1), (4, 2), (9, 2), (1, 3)):
                NOW[0] += timedelta(minutes=minutes)
                owner_recovery.send_mails()
                self.assertEqual(send.call_count, tries, minutes)
        self.assertEqual(self.asked_mails(), [])
        NOW[0] += timedelta(minutes=20)
        for _ in range(2):
            owner_recovery.send_mails()
        self.assertEqual(self.asked_mails(), [(MAIL, *[owner_rules.TEXTS['asked']] * 2)], 'once')
        self.assertEqual(ownership.read()['mails'], [])

    def waits(self):
        with ownership.change() as state:
            owner_recovery._mail_later(state, MAIL, 'asked')

    def test_two_jobs_do_not_send_the_same_mail(self):
        self.waits()

        def meanwhile(*mail):
            self.mails.append(mail)
            if len(self.mails) == 1:
                owner_recovery.send_mails()
            return True
        with mock.patch.object(owner_recovery, '_send', meanwhile):
            owner_recovery.send_mails()
        self.assertEqual(len(self.mails), 1)

    def test_a_mail_that_never_goes_is_given_up_with_a_line(self):
        self.waits()
        NOW[0] += timedelta(hours=24, minutes=1)
        base.LOGGED.clear()
        owner_recovery.send_mails()
        self.assertEqual((self.mails, ownership.read()['mails']), ([], []))
        self.assertIn('The recovery email was not sent', str(base.LOGGED))
        self.assertNotIn(MAIL, str(base.LOGGED))

    def test_a_code_that_cannot_be_sent_was_never_asked_for(self):
        self.phone()
        self.new(owner_api.owner_recover_code_send)
        first = self.code_mailed()
        with mock.patch.object(owner_recovery, '_send', return_value=False):
            for _ in range(6):
                self.assertEqual(self.refused(owner_api.owner_recover_code_send), 'mail_not_sent')
        self.assertEqual(list(ownership.read()['private']['codes_sent'].values()), [1])
        self.assertEqual(self.new(owner_api.owner_recover_code, first)['state'], 'waiting', 'the code from before still counts')

    def test_the_code_is_stored_before_it_is_sent(self):
        self.phone()
        base.COMMITS.clear()
        seen = []
        with mock.patch.object(owner_recovery, '_send', side_effect=lambda *m: seen.append(len(base.COMMITS)) or True):
            self.new(owner_api.owner_recover_code_send)
        self.assertEqual(seen, [1])

    def test_a_new_address_whose_code_cannot_be_sent_keeps_no_answer(self):
        taken, rid = [], '4f1c1a52-6f0e-4a63-9d5c-0c3b7f4f2a14'
        with mock.patch.object(owner_recovery, '_send', return_value=False), \
                mock.patch.object(request_log, 'once', side_effect=lambda method, rid, action, content=None: action()), \
                mock.patch.object(fake.db, 'delete', lambda *a: taken.append(a), create=True):
            self.assertEqual(self.as_refused(OWNER, lambda: owner_api.owner_mail_set('new@mail.example.net', request_id=rid)), 'mail_not_sent')
        self.assertEqual(taken, [(request_log.LOG, {'request_id': rid, 'user': OWNER})], 'so the same ID is carried out when it comes again')
        self.assertIsNone(ownership.read()['private'].get('code'))

    def test_the_stop_stands_when_the_sign_in_service_is_away_and_the_old_invitation_gives_nothing(self):
        signup_id = self.accepted()
        self.assertFalse(signup.key_on_hold(OWNER, 'late-key'))
        from erpnext_drive_integrations.custom_hr import signin_service
        with mock.patch.object(signup, 'client', side_effect=base.authentik.SigninServiceError('away')), \
                mock.patch.object(signin_service, 'forget_key') as forgets:
            self.assertEqual(self.as_(OWNER, owner_recovery.stop)['code'], 'stopped')
        forgets.assert_called_with(OWNER)
        self.assertEqual(self.row()['state'], rules.REFUSED)
        self.assertTrue(SERVICE[0].invitations and self.row()['invitation_name'], 'still there, and not forgotten')
        self.assertTrue(signup.key_on_hold(OWNER, 'late-key'), 'a key that comes of it signs nothing')
        self.assertFalse(signup.key_on_hold(OWNER, 'old-key'), 'the phone the owner has goes on')
        fake.session.user = 'Guest'
        self.assertNotIn('invitation_url', json.dumps(mobile_signup.status(signup_id=signup_id, install_id=INSTALL)))
        SERVICE[0].key('late-key', 7)
        with mock.patch.object(signup, 'end_access') as ends:
            signup.sweep()
        self.assertFalse(SERVICE[0].invitations, 'the sweep removed it')
        self.assertEqual([k['pk'] for k in SERVICE[0].keys], ['old-key'], 'and the key that came of it')
        self.assertEqual(ends.call_args.args, (OWNER,))

    def test_the_stop_forgets_the_key_before_it_asks_the_sign_in_service_and_looks_for_a_late_key_at_once(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        self.accepted()
        SERVICE[0].key('late-key', 7)
        order, client = [], signup.client
        with mock.patch.object(signin_service, 'forget_key', side_effect=lambda user: order.append(user)), \
                mock.patch.object(signup, 'client', side_effect=lambda *a: order.append('service') or client(*a)), \
                mock.patch.object(signup, 'end_access') as ends:
            self.assertEqual(self.as_(OWNER, owner_recovery.stop)['code'], 'stopped')
        self.assertEqual(order[:2], [OWNER, 'service'])
        self.assertEqual([k['pk'] for k in SERVICE[0].keys], ['old-key'], 'removed without waiting for the sweep')
        self.assertEqual(ends.call_args.args, (OWNER,))

    def test_a_look_for_a_late_key_that_fails_stops_no_stop(self):
        self.accepted()
        with mock.patch.object(signup, 'watch_undone', side_effect=ValueError) as looks:
            self.assertEqual(self.as_(OWNER, owner_recovery.stop)['code'], 'stopped')
        looks.assert_called_once_with(name=self.name)
        self.assertEqual(self.row()['state'], rules.REFUSED)

    def test_nobody_else_is_watched_for_a_refusal(self):
        self.accepted()
        self.as_(OWNER, owner_recovery.stop)
        self.assertEqual(signup.taken_back(), [self.name])
        self.row()['rekey_confirmer_role'] = 'project_manager'
        self.assertEqual(signup.taken_back(), [])

    def test_what_a_new_acceptance_replaces_is_removed_after_the_commit(self):
        order, later = [], []
        doc = types.SimpleNamespace(name='PSU-OLD', get=lambda key, default=None: 'invitation')
        with mock.patch.object(signup, 'remove_invitation', side_effect=lambda each, **_: order.append('removed')), \
                mock.patch.object(signup, 'save', side_effect=lambda each: order.append('stored')), \
                mock.patch.object(signup, 'drop_photo'), mock.patch.object(signup, 'settle'):
            signup.close(doc, rules.EXPIRED, 'x', later.append)
            self.assertEqual((order, later), (['stored'], ['PSU-OLD']))
            signup.close(doc, rules.EXPIRED, 'x')
        self.assertEqual(order, ['stored', 'removed', 'stored'], 'for everybody else as it was')

    def test_an_undone_enrolment_is_refused_and_not_logged(self):
        class Busy(Exception):
            pass
        self.accepted()
        doc = fake.get_doc('Phone Sign-up Request', self.name)

        def in_progress():
            request_log.refuse(request_log.IN_PROGRESS, 'in_progress', fake.DuplicateEntryError)

        def below():
            try:
                raise Busy
            except Busy as error:
                raise RuntimeError from error
        base.LOGGED.clear()
        with mock.patch.object(fake, 'QueryDeadlockError', Busy, create=True):
            for fails in (in_progress, below):
                with mock.patch.object(owner_recovery, '_tell_all', side_effect=lambda *a: fails()):
                    ownership.forget()
                    self.assertRaises(Exception, owner_recovery.enrolled, doc)
            self.assertNotIn('could not be told', str(base.LOGGED))
            ownership.forget()
            with mock.patch.object(owner_recovery, '_tell_all', side_effect=ValueError):
                owner_recovery.enrolled(doc)   # a notice that fails for its own reason undoes no enrolment
        self.assertIn('could not be told', str(base.LOGGED))


class TheLocksOfTheStop(Site):
    def held(self, user, changes=0):
        """The statements of `hold_for_stop`, as this person; `changes`: how often the request became another one while it waited for the lock."""
        from erpnext_drive_integrations.custom_hr import signin_service
        order, sql, commit, read = [], fake.db.sql, fake.db.commit, fake.db.get_value

        def asks(query, values=None, **more):
            order.append('record' if 'Owner Record' in query else 'request')
            if order[-1] == 'record' and order.count('record') <= changes:
                with mock.patch.object(fake.db, 'sql', sql):
                    ownership.forget()
                    with ownership.change() as state:
                        state['recovery']['request'] += 'x'
            return sql(query, values, **more)

        def reads(doctype, *args, **more):
            if doctype == ownership.DOCTYPE:
                order.append('read')
            return read(doctype, *args, **more)
        fake.session.user, fake.local.response = user, {}
        ownership.forget()
        with mock.patch.object(fake.db, 'sql', asks), mock.patch.object(fake.db, 'commit', lambda: (order.append('commit'), commit())), \
                mock.patch.object(fake.db, 'get_value', reads), mock.patch.object(signin_service, 'phone_public_key', return_value={}):
            try:
                owner_recovery.hold_for_stop()
            except Exception:  # noqa: BLE001 - its code is looked at
                return order, fake.local.response['code']
        return order, None

    def test_they_are_the_first_statements_of_a_transaction_in_the_order_of_every_step(self):
        self.phone()
        self.new(owner_api.owner_recover_vote_ask)
        for user in (OWNER, ADMINS[0]):
            order, code = self.held(user)
            first = order.index('commit')
            self.assertEqual(order[first:first + 4], ['commit', 'request', 'record', 'read'], user)
            self.assertIsNone(code)

    def test_who_has_nothing_to_stop_gets_none(self):
        for user in (OWNER, ADMINS[0], 'pm@example.com'):
            self.assertNotIn('request', self.held(user)[0], user)
        self.phone()
        self.new(owner_api.owner_recover_vote_ask)
        self.assertNotIn('request', self.held('pm@example.com')[0])

    def test_another_request_meanwhile_is_locked_anew_and_not_for_ever(self):
        self.phone()
        self.new(owner_api.owner_recover_vote_ask)
        order, code = self.held(OWNER, changes=1)
        self.assertEqual((order.count('request'), code), (2, None))
        self.assertEqual(self.held(OWNER, changes=9)[1], 'in_progress')

    def test_the_call_takes_them_before_its_id_is_looked_at(self):
        order = []
        with mock.patch.object(owner_recovery, 'hold_for_stop', side_effect=lambda: order.append('locks')), \
                mock.patch.object(request_log, 'once', side_effect=lambda *a, **k: order.append('once') or {}):
            owner_api.owner_recovery_stop(request_id='x')
        self.assertEqual(order, ['locks', 'once'])


class TheOwnersEmployeeRecord(Site):
    def hook(self, doctype, event, doc, *names):
        module, name = owner_hooks.doc_events[doctype][event].rsplit('.', 1)
        return getattr(owner_recovery, name)(doc, event, *names)

    def refused_for(self, code, doctype, event, doc, *names):
        for user in ('hrhead@example.com', ADMINS[0], OWNER):
            self.assertEqual(self.as_refused(user, self.hook, doctype, event, doc, *names), code, (user, names))

    def setUp(self):
        super().setUp()
        fake.local.request = types.SimpleNamespace(path='/api/method/x', method='POST')
        self.addCleanup(setattr, fake.local, 'request', None)
        TABLES['Employee']['EMP-9'] = {'name': 'EMP-9', 'user_id': None, 'status': 'Active', 'employee_name': 'Nine'}

    def test_it_is_not_renamed_nor_merged_with_another(self):
        for doctype in ('Employee', FACE):
            self.refused_for('server_only', doctype, 'before_rename', Doc(name='EMP-1', employee='EMP-1'), 'EMP-1', 'NEW', False)
            self.refused_for('server_only', doctype, 'before_rename', Doc(name='EMP-9', employee='EMP-9'), 'EMP-9', 'EMP-1', True)
            self.as_('hrhead@example.com', self.hook, doctype, 'before_rename', Doc(name='EMP-9', employee='EMP-9'), 'EMP-9', 'NEW', False)

    def test_the_owners_leaving_date_is_the_owners(self):
        """An HR person or an administrator could else make the owner count as gone."""
        for was, now in ((None, '2026-12-01'), ('2030-01-01', None), ('2030-01-01', '2026-12-01')):
            doc = Doc(name='EMP-1', user_id=OWNER, status='Active', relieving_date=now, is_new=lambda: False,
                      get_doc_before_save=lambda was=was: Doc(name='EMP-1', user_id=OWNER, status='Active', relieving_date=was))
            for user in ('hrhead@example.com', ADMINS[0]):
                self.assertEqual(self.as_refused(user, owner_recovery.guard_employee, doc), 'owner_only', (was, now, user))
            self.as_(OWNER, owner_recovery.guard_employee, doc)
        same = Doc(name='EMP-1', user_id=OWNER, status='Active', relieving_date=NOW[0].date(), is_new=lambda: False,
                   get_doc_before_save=lambda: Doc(name='EMP-1', user_id=OWNER, status='Active', relieving_date=str(NOW[0].date())))
        self.as_('hrhead@example.com', owner_recovery.guard_employee, same)

    def test_the_owners_face_row_is_not_given_to_another_record(self):
        doc = Doc(name='EMP-1', employee='EMP-9', templates='locked:[1]', model_id='m', is_new=lambda: False)
        self.refused_for('face_owner_only', FACE, 'validate', doc)
        TABLES[FACE]['EMP-9'] = {'name': 'EMP-9', 'employee': 'EMP-9', 'templates': 'locked:[3]', 'model_id': 'm'}
        doc = Doc(name='EMP-9', employee='EMP-1', templates='locked:[3]', model_id='m', is_new=lambda: False)
        self.refused_for('face_owner_only', FACE, 'validate', doc)


class TheOpenCalls(unittest.TestCase):
    def test_exactly_the_five_open_calls_pass_the_sign_in_gateway(self):
        import re
        import yaml
        root = Path(__file__).resolve().parents[1]
        routers = yaml.safe_load((root / 'deployment/config/proxy/cloud-native-clients.yaml').read_text(encoding='utf-8'))['http']['routers']
        mine = {n: r for n, r in routers.items() if 'owner_api' in r['rule']}
        source = (root / 'erpnext_drive_integrations/custom_hr/owner_api.py').read_text(encoding='utf-8')
        is_open = re.findall(r"allow_guest=True, methods=\['POST'\]\)\ndef (\w+)", source)
        self.assertEqual((source.count('allow_guest=True)') + len(is_open), len(is_open)), (5, 5))
        self.assertEqual(sorted(is_open), sorted(re.search(r'owner_api\.(\w+)`', r['rule']).group(1) for r in mine.values()))
        for name, router in mine.items():
            self.assertIn('Method(`POST`)', router['rule'], name)
            self.assertNotIn('PathPrefix', router['rule'])
            self.assertEqual(router['middlewares'], ['cloud-native-clean-headers'])

    def test_every_call_and_code_is_in_the_page_for_the_app(self):
        import re
        folder = Path(owner_api.__file__).parent
        page = (folder / 'API.md').read_text(encoding='utf-8')
        source = (folder / 'owner_api.py').read_text(encoding='utf-8')
        for name in re.findall(r'\ndef ([a-z]\w+)\(', source):
            self.assertIn(f'`{name}`', page)
        for code in [*(code for codes in owner_rules.REFUSALS for code in codes), 'password_needed', 'password_weak', 'password_common', 'password_wrong', 'password_locked', 'owner_phone_needed']:
            self.assertIn(f'`{code}`', page)


if __name__ == '__main__':
    unittest.main()

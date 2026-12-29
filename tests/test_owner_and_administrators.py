"""P398: the owner and the administrators (`custom_hr/ownership.py`, `administrators.py`, `owner_rules.py`).

These fail if the owner record can be read, made, put back older or emptied by whoever writes to the database; if
anybody becomes the owner without being named, confirming on their own key phone and a good master password; if anyone
but the owner makes or removes an administrator, by any form, row, profile, permission, script or import; if two people
acting at the same moment leave nobody; if the owner can be paused or blocked, or a pause can be lifted by anyone else,
or a paused person still does anything; if a text a person sees is not the agreed one.
"""
import json
import threading
import types
import unittest
from unittest import mock

from owner_site import (A, B, C, OWNER, PASSWORD, PERSON, Account, OwnerSite, Row, access, administrators, admin_tools,
                        app_settings,
                        fake, gates, owner_hooks, owner_recovery, owner_rules, ownership, password, presence, signin_service)

from erpnext_drive_integrations.portal import sso


class Rules(unittest.TestCase):
    def test_the_vote_needs_three_quarters_rounded_up(self):
        self.assertEqual([owner_rules.votes_needed(n) for n in range(9)], [None, 1, 2, 3, 3, 4, 5, 6, 6])

    def test_the_master_password_rules(self):
        problem = lambda text, names=(), common=False: owner_rules.password_problem(text, names, lambda *_: common)
        self.assertIsNone(problem('Quartz!Lemon7&Otter'))
        for weak in (None, '', 'Aa1!' * 3 + 'Aa1', 'quartz!lemon7&otter', 'QUARTZ!LEMON7&OTTER', 'Quartz!Lemon&Otters',
                     'Quartz7Lemon7Otters', 'Quartz Lemon7 Otters', 'Quartz!Lemon7&Ott\ner', 'Aa1!' * 51, 12345):
            self.assertEqual(problem(weak), 'password_weak', weak)
        self.assertEqual(problem('Quartz!Lemon7&Otter', common=True), 'password_common')
        for named in ('Sunshine!Marlowe7&x', 'Quartz!M4rl0we7&Otter'):
            self.assertEqual(problem(named, ['Dana Marlowe']), 'password_common', named)

    def test_the_kept_password_is_a_slow_salted_hash(self):
        first, second = owner_rules.password_hash(PASSWORD), owner_rules.password_hash(PASSWORD)
        self.assertNotEqual(first, second)
        self.assertNotIn(PASSWORD, first)
        self.assertEqual(first.split('$')[:3], ['65536', '8', '2'])
        self.assertTrue(owner_rules.password_matches(PASSWORD, first))
        for wrong in (PASSWORD + ' ', PASSWORD.lower(), '', None, 'x' * 201):
            self.assertFalse(owner_rules.password_matches(wrong, first))
        self.assertFalse(owner_rules.password_matches(PASSWORD, None))

    def test_a_recovery_address_is_outside_our_own_domains(self):
        own = ['example.com', 'mail.example.org']
        for domain in ('example.com', 'sub.example.com', 'example.org', 'mail.example.org'):
            self.assertFalse(owner_rules.outside(domain, own), domain)
        for domain in ('myexample.com', 'example.net'):
            self.assertTrue(owner_rules.outside(domain, own), domain)
        for wrong in ('', 'x', 'a@b', 'a@example.com, b@example.com', 'a@example.com\nBcc: b@example.com'):
            self.assertIsNone(owner_rules.mail_domain(wrong), wrong)

    def test_every_text_is_the_agreed_one_word_for_word(self):
        agreed = {
            'make_password': 'Make your master password. You need it only if you lose your phone. Write it down and keep it in a safe place.',
            'password_weak': 'Use at least 16 characters, with capital and small letters, a number and a sign.',
            'password_common': 'This password is easy to guess. Choose another one.',
            'password_wrong': 'This is not the master password. Nothing was changed.',
            'password_locked': 'Too many tries. Try again in 1 hour.',
            'new_phone': 'The owner now uses a new phone. If you did not expect this, call the owner.',
            'add_mail': "Add a recovery email outside this company's mail. It helps you if you lose your phone and your master password.",
            'mail_code_sent': 'We sent a code to your recovery email. Enter it here.',
            'vote': '{name} lost their phone and asks to be the owner again. Call them first to be sure. Approve?',
            'waiting': 'Your request is accepted. You are the owner again in 24 hours, unless someone stops it.',
            'asked': 'Someone asks to become the owner again. If this is not right, stop it now.',
            'stopped': 'The request was stopped. Nothing was changed.',
            'owner_is_admin': 'You are now the administrator, because the last one left.',
            'owner_phone_needed': "The owner's phone is not set up yet. Set it up first, then you can leave."}
        # The owner's page and its messages, agreed on 26 December 2026.
        for codes, sentence in (
                ('owner_only face_owner_only not_allowed', 'Only the owner can do this.'),
                ('owner_phone_only leave_on_phone_only phone_only', 'Do this in the phone app, with your fingerprint.'),
                ('phone_not_confirmed signature_needed', 'Your phone is not set up for this yet.'),
                ('administrator_protected', 'Only the owner can change an administrator.'),
                ('admin_paused', 'This administrator is paused. Only the owner can lift it.'),
                ('admin_not_confirmed', 'The owner has not confirmed this administrator.'),
                ('already_admin not_admin already_paused not_paused owner_exists area_already area_not_in', 'This is already done.'),
                ('own_request area_not_for_yourself', 'Choose another person.'),
                ('two_roles', 'One person cannot be administrator and HR Head. Choose another person.'),
                ('not_found person_inactive', 'This person was not found or cannot sign in.'),
                ('role_profile', "This person's roles come from a role profile. Change the profile first."),
                ('last_admin', 'This is the last administrator who can sign in.'),
                ('no_owner not_named', 'There is no owner yet.'),
                ('owner_named_already', 'An owner has already been named.'),
                ('several_owners owner_record_unreadable server_only', 'This needs the person who runs the server.'),
                ('mail_invalid mail_not_outside', 'Use a mail address outside this company.'),
                ('mail_not_sent', 'The code could not be sent. Try again.'),
                ('code_wrong code_expired', 'This code is wrong or too old. Ask for a new one.'),
                ('code_limit', 'Too many codes today. Try again tomorrow.'),
                ('face_needed', 'Do the face check first.'),
                ('face_not_usable', 'Your face check cannot be used here. Try another way.'),
                ('way_not_available area_not_on', 'This way is not set up. Try another way.'),
                ('request_running', 'A request is already running.'),
                ('request_too_old', 'This request is too old. Start again.'),
                ('nothing_to_stop', 'There is nothing to stop.'),
                ('already_voted', 'You have already answered.')):
            agreed.update({code: sentence + ' Nothing was changed.' for code in codes.split()})
        agreed.update({
            'password_needed': agreed['make_password'],
            'notice_owner_named': 'You were named as the owner. Confirm it on your phone.',
            'notice_owner_named_others': 'An owner has already been named.',
            'notice_owner_changed': '{name} is now the owner.',
            'notice_owner_was': 'You are no longer the owner.',
            'notice_admin_added': '{name} is now an administrator.',
            'notice_admin_removed': '{name} is no longer an administrator.',
            'notice_admin_paused': '{name} was paused by {by}.',
            'notice_admin_lifted': '{name} is active again.',
            'notice_you_are_admin': 'You are now an administrator.',
            'notice_no_hr_head': 'There is no HR Head. Choose one.',
            'notice_owner_tries': 'Someone tried five times to become the owner again and failed. Call the owner.',
            'notice_tampering': 'Someone tried to change the owner or an administrator outside the allowed way.',
            'notice_new_phone_reason': 'Your master password was used to ask for a new phone. If this was not you, stop it now.',
            'mail_code': 'Your code is {code}. It works for 15 minutes. Give it to nobody.',
            'mail_code_subject': 'It works for 15 minutes. Give it to nobody.',
            'notice_browser_pass': '{by} gave {name} a pass for normal browsers until {until}. Reason: {reason}.',
            'browser_block_off': 'Normal browsers are open again for everybody. This was done on the server. Did you know about this?',
            'notice_pass_untold': "{name}'s pass works, but the owner could not be told. Please tell them.",
            'acting_refused': 'You cannot open the Desk as {name}. Sign in as yourself.',
            'notice_acting_refused': '{by} tried to open the Desk as {name} on {day} at {time}. It was refused.',
            'notice_time_zone': '{by} changed the time zone from {before} to {after}.',
            # Agreed with the MD and the owner on 27 December 2026 (team_tasks/areas.py).
            'area_head_only': 'Only the head of {area} can do this. Nothing was changed.',
            'area_manager_only': 'Only the project manager of project {area} can do this. Nothing was changed.',
            'area_hr_head_only': 'Only the HR Head can do this. Nothing was changed.',
            'notice_area_let_in': '{by} let you into {area}.',
            'notice_mailbox_opened': 'Your mailbox was opened for {name} from {start} to {end}. Reason: {reason}. Questions? Ask HR.',
            'list_changed': 'The list has changed. Please look again. Nothing was changed.',
            'list_merged': '{old} is now part of {new}. Its head was taken off. Please look at the list again.',
            'list_uncounted': 'What was done during set-up could not be counted completely. Call the person who runs the server.',
            'notice_left_administrator': 'By the staff record, {name} has left and no longer counts as administrator. If this is wrong, ask HR.',
            'notice_left_hr_head': 'By the staff record, {name} has left and no longer counts as HR Head. If this is wrong, ask HR.',
            'notice_mailbox_open_now': 'Your mailbox is open for {name} until {end}. Reason: {reason}. Questions? Ask HR.',
            'notice_mailbox_left_ends': '{name} can read the mailbox of {whose}, who has left, until {until}. Extend it if {name} still needs it.',
            # Agreed by the owner on 27 December 2026: "yes, these texts are fine, put them in", "... send them".
            'notice_content_impersonate': 'Administrators can sign in as other people again. Have it switched off.',
            'notice_content_drive_admin': "{name} became Drive's administrator without your approval.",
            'notice_content_groups': '{name} is now in: {value}. Do you agree?',
            'notice_content_rules': 'The rules for opening mail, files and chat were changed. Did you know about this?',
            'notice_content_setup': '{by} changed how people sign in. Did you know about this?',
            'notice_content_account': "{by} changed {name}'s account in the sign-in service. Did you know about this?",
            'notice_content_recovery': '{name} signed in with a recovery link. Did you know about this?',
            'notice_content_lowered': 'The protection of mailboxes was turned down. If this was not you, call the person who runs the server.',
            'notice_content_silent': 'We could not check for 1 hour who may open mail and files. Call the person who runs the server.',
            'notice_content_unreadable': 'The list of who may open mail and files is missing or was changed. Call the person who runs the server.',
            'notice_content_log': "Part of the sign-in service's record is missing. Call the person who runs the server.",
            'notice_mailbox_two_roles': '{name} is HR Head and administrator. That must be two people. Until then {name} cannot decide about mailboxes.',
            'notice_mailbox_shrunk': 'The mail server suddenly names far fewer mailboxes than before. Call the person who runs the server.',
            'notice_mailbox_special': 'The shared mailbox {mailbox} gives its members other rights too. It is not opened for anybody. Call the person who runs the server.',
            'notice_mailbox_hold_asked': '{by} asks not to tell {whose} yet that the mailbox was opened. Do you agree?',
            'notice_mailbox_hold_again': '{whose} still does not know that the mailbox was opened. Hold the message back longer?',
            'mailbox_hr_head_only': 'Only the HR Head decides this. Nothing was changed.',
            'mailbox_no_hr_head': 'There is no HR Head yet. Ask the owner. Nothing was changed.',
            'mailbox_two_roles': 'You are HR Head and administrator. Ask the owner to change one of the two. Nothing was changed.',
            'mailbox_owner_decides': 'Only the owner decides about this mailbox. Nothing was changed.',
            'mailbox_not_for_yourself': 'You cannot decide this for yourself. Ask another HR Head or the owner. Nothing was changed.',
            'mailbox_reason': 'Please write why. Nothing was changed.',
            'mailbox_still_here': 'This person still works here. It opens only in an emergency. Nothing was changed.',
            'mailbox_open_already': 'This mailbox is already open for this person. Nothing was changed.',
            'mailbox_own_already': "This is already the person's own mailbox. Nothing was changed.",
            'mailbox_reader_own': 'This person needs a mailbox of their own first. Nothing was changed.',
            'mailbox_reader_admin': "An administrator cannot open somebody's personal mailbox. Nothing was changed.",
            'mailbox_second_only': 'This could not be done. Nothing was changed.',
            'mailbox_of_the_owner': 'This mailbox cannot be opened. Nothing was changed.',
            'mailbox_not_one_person': 'This mailbox cannot be opened. Nothing was changed.',
            'mailbox_not_ready': 'This does not work at the moment. Try again in a few minutes. Nothing was changed.',
            'mailbox_name_waits': 'A name or mail address was changed and the owner has not answered yet. Try again after that. Nothing was changed.',
            'mailbox_not_longer': 'Only the mailbox of somebody who has left can stay open longer. Nothing was changed.'})
        self.assertEqual(owner_rules.TEXTS, agreed)
        waiting = ['notice_content_' + kind for kind in ('username', 'email', 'mailbox', 'chat', 'secret', 'more')]
        waiting += ['notice_mailbox_waits'] + ['line_mailbox_' + kind for kind in (
            'title', 'shared', 'emergency', 'ended', 'closed', 'own', 'unknown', 'listed', 'again', 'no_answer', 'when')]
        self.assertEqual(list(owner_rules.NO_TEXT_YET), waiting, 'content_guard.py and mailbox_access.py: they wait for the owner; every other one has its text')
        with self.assertRaises(KeyError):
            owner_rules.text('a_code_nobody_knows')

    def test_every_code_the_modules_use_is_known(self):
        import re
        from pathlib import Path
        folder = Path(owner_rules.__file__).parent
        for name in ('ownership', 'administrators', 'installed', 'owner_recovery', 'owner_rules'):
            code = (folder / f'{name}.py').read_text(encoding='utf-8')
            for used in re.findall(r"(?<![.\w])(?:ownership\.)?refuse\('(\w+)'", code) + re.findall(r"rules\.text\('(\w+)'", code) \
                    + re.findall(r"'(notice_\w+)'", code):
                self.assertIn(used, {**owner_rules.TEXTS, **dict.fromkeys(owner_rules.NO_TEXT_YET)})


class TheRecord(OwnerSite):
    def test_the_stored_text_shows_nothing_and_is_always_as_long(self):
        self.make_owner()
        with mock.patch.object(ownership, 'require_app', return_value=OWNER):
            pass
        first = self.world.committed['Owner Record']['owner']['sealed']
        for secret in (OWNER, A, 'sub-', 'password'):
            self.assertNotIn(secret, first)
        self.done(OWNER, owner_recovery.set_password, 'Another!Lemon7&Otter')
        self.assertEqual(len(first), len(self.world.committed['Owner Record']['owner']['sealed']))

    def test_a_row_put_back_emptied_or_written_by_hand_does_not_count(self):
        before = self.world.committed['Owner Record']['owner']['sealed']
        self.make_owner()
        for row in (before, '', 'gAAAAABnonsense', None):
            self.world.committed['Owner Record']['owner']['sealed'] = row
            self.world.alerts.clear()
            state = self.state()
            self.assertEqual(state['owner']['user'], OWNER, row)
            self.assertTrue(self.world.alerts, 'and somebody hears of it')
        self.world.committed['Owner Record'].clear()
        self.assertEqual(self.state()['owner']['user'], OWNER)

    def test_a_record_that_cannot_be_read_makes_nobody_the_owner_and_still_protects(self):
        self.make_owner()
        fake.conf.custom_hr_owners = [{'user': OWNER, 'sub': 'sub-' + OWNER}]
        self.world.committed['Owner Record']['owner']['sealed'] = 'broken'
        with sso.registry() as db:
            db.execute('DELETE FROM owner_record')
        self.act(OWNER)
        self.assertFalse(access.is_owner(OWNER))
        self.assertTrue(ownership.is_owner_account('Owner@X'))
        self.assertEqual(self.code(administrators.add, PERSON), 'owner_record_unreadable')
        self.act(A)
        self.assertEqual(self.code(ownership.name_owner, PERSON), 'owner_record_unreadable')

    def damage(self):
        """The row and the copy outside the database, both unreadable."""
        self.world.rollback()
        self.world.committed['Owner Record']['owner']['sealed'] = 'broken'
        with sso.registry() as db:
            db.execute("UPDATE owner_record SET sealed='broken'")

    def no_record(self):
        """A site before its first record: no row, no copy."""
        self.world.rollback()
        self.world.committed['Owner Record'].clear()
        with sso.registry() as db:
            db.execute('DELETE FROM owner_record')

    def test_a_damaged_record_is_a_refusal_of_its_own_and_never_none(self):
        self.make_owner()
        self.done(A, administrators.pause, B, 'the phone was stolen')
        self.damage()
        self.assertIs(self.state(), ownership.UNREADABLE)
        for ask in (ownership.current, ownership.owner, lambda: administrators.paused(B), lambda: administrators.paused(A),
                    lambda: administrators.is_admin(A), lambda: administrators.is_admin(PERSON), administrators.people,
                    lambda: administrators.add(PERSON), lambda: administrators.pause(C, 'a good reason'),
                    lambda: ownership.is_owner_account(OWNER), lambda: owner_recovery.handles(OWNER)):
            self.act(A)
            self.assertEqual(self.code(ask), 'owner_record_unreadable')
        for user in (A, B, C):   # who is paused is not known
            self.act(user)
            self.assertEqual(self.code(administrators.check_request), 'owner_record_unreadable', user)
        self.act(PERSON)
        administrators.check_request()   # everybody else works on
        with self.on_server():
            self.assertEqual(administrators.check(), ['unreadable'])

    def test_a_damaged_copy_beside_a_good_row_and_a_damaged_copy_alone(self):
        self.make_owner()
        with sso.registry() as db:
            db.execute("UPDATE owner_record SET sealed='broken'")
        self.assertEqual(self.state()['owner']['user'], OWNER)
        self.world.committed['Owner Record'].clear()
        self.assertIs(self.state(), ownership.UNREADABLE, 'a missing row beside a broken copy is damage')
        with self.on_server(), mock.patch.object(ownership, '_insert', side_effect=AssertionError('started again')):
            ownership.setup()

    def test_a_damaged_record_lets_the_built_in_account_make_no_first_administrator(self):
        self.damage()
        for user in (A, B, C):
            self.world.committed['User'][user]['roles'] = []
        self.act('Administrator')
        doc = fake.get_doc('User', PERSON)
        doc.append('roles', {'role': 'System Manager'})
        self.assertIn(self.code(doc.save), ('owner_phone_only', 'owner_record_unreadable'))

    def test_a_site_that_never_had_a_record_works_as_before(self):
        self.no_record()
        self.assertIsNone(self.state())
        self.act(A)
        administrators.check_request()
        self.assertTrue(administrators.is_admin(A))
        self.assertFalse(administrators.is_admin(PERSON))
        self.assertFalse(administrators.paused(A))
        self.assertFalse(ownership.is_owner_account(OWNER))
        self.assertFalse(owner_recovery.handles(OWNER))

    def test_the_way_back_from_a_damaged_record_is_the_server(self):
        self.make_owner()
        self.damage()
        fake.conf.custom_hr_owners = [{'user': C, 'sub': 'sub-' + C}]
        self.act(C)
        self.assertFalse(access.is_owner(C), 'not before the server took it back')
        self.world.rollback()
        with self.on_server():
            self.assertEqual(ownership.take_from_server(), [C])
        self.act(C)
        self.assertTrue(access.is_owner(C))
        administrators.check_request()
        self.assertEqual(self.state()['admins'], sorted([A, B, C]))
        self.assertEqual(self.state()['private'], {})
        self.assertTrue(self.state()['handed'] and self.state()['rebuilt'], 'when set-up ended is not known any more')

    def test_after_a_test_refresh_productions_record_counts_for_nothing(self):
        """The restored row is sealed with production's key; the copy is the test site's own, from before."""
        self.make_owner()
        self.done(A, administrators.pause, B, 'the phone was stolen')
        kept = dict(self.state(), v=900, admins=[PERSON])
        with mock.patch.object(password, 'get_encryption_key', return_value='the key of another site'):
            theirs = ownership.seal(kept)
        self.world.rollback()
        self.world.committed['Owner Record']['owner']['sealed'] = theirs
        self.world.committed['User'][A]['roles'] = []   # production's people: B and C hold the role there
        with self.on_server():
            self.assertEqual(self.code(ownership.after_test_refresh), 'server_only', 'never on a site that is no test copy')
            fake.conf.cloud_test_copy = True
            self.addCleanup(lambda: fake.conf.pop('cloud_test_copy', None))
            self.assertEqual(ownership.after_test_refresh(), [B, C])
            self.world.commit()
        state = self.state()
        self.assertEqual((state['owner'], state['admins'], state['paused'], state['private']), (None, [B, C], {}, {}))
        self.act(B)
        administrators.check_request()
        self.assertEqual(ownership.users(), [])
        fake.conf.custom_hr_owners = [{'user': OWNER, 'sub': 'sub-' + OWNER}]   # the test site's own config
        self.act(OWNER)
        self.assertTrue(access.is_owner(OWNER))
        self.act(B)
        fake.conf.pop('cloud_test_copy')
        self.assertEqual(self.code(ownership.after_test_refresh), 'server_only', 'and never by a request')

    def test_the_refresh_runs_it_before_anything_starts(self):
        from pathlib import Path
        source = (Path(ownership.__file__).parents[1] / 'operations' / 'quarantine.py').read_text(encoding='utf-8')
        self.assertLess(source.index("cloud_test_copy"), source.index('ownership.after_test_refresh()'))
        self.assertLess(source.index('ownership.after_test_refresh()'), source.index('frappe.db.commit()'))

    def test_a_refused_step_writes_nothing(self):
        before = self.world.committed['Owner Record']['owner']['sealed']
        self.act(A)
        with self.assertRaises(RuntimeError), ownership.change() as state:
            state['admins'] = []
            raise RuntimeError
        self.world.commit()
        self.assertEqual(self.world.committed['Owner Record']['owner']['sealed'], before)

    def test_a_site_with_the_config_entry_needs_no_step(self):
        fake.conf.custom_hr_owners = [{'user': OWNER, 'sub': 'sub-' + OWNER}]
        self.act(OWNER)
        self.assertTrue(access.is_owner(OWNER))
        self.act(A)
        self.assertFalse(access.is_owner(A))
        self.assertEqual(self.code(ownership.name_owner, A), 'owner_exists', 'an administrator names nobody over it')
        # The person of the entry confirms without being named; then the record alone counts.
        self.done(OWNER, ownership.confirm, PASSWORD)
        fake.conf.custom_hr_owners = [{'user': A, 'sub': 'sub-' + A}]
        self.act(A)
        self.assertFalse(access.is_owner(A))
        self.act(OWNER)
        self.assertTrue(access.is_owner(OWNER))

    def test_the_servers_last_resort(self):
        self.make_owner()
        fake.conf.custom_hr_owners = [{'user': B, 'sub': 'sub-' + B}]
        self.act(A)
        self.assertEqual(self.code(ownership.take_from_server), 'server_only')
        self.assertEqual(self.code(ownership.accept_on_server), 'server_only')
        with self.on_server():
            fake.local.job = object()
            self.assertEqual(self.code(ownership.take_from_server), 'server_only', 'a background job is no server work')
            del fake.local.job
            self.assertEqual(ownership.take_from_server(), [B])
        self.act(B)
        self.assertTrue(access.is_owner(B))
        self.act(OWNER)
        self.assertFalse(access.is_owner(OWNER))


class BecomingTheOwner(OwnerSite):
    def test_named_once_by_an_administrator_and_confirmed_on_the_own_phone(self):
        self.act(PERSON)
        self.assertEqual(self.code(ownership.name_owner, PERSON), 'not_allowed')
        self.done(A, ownership.name_owner, OWNER)
        self.act(B)
        self.assertEqual(self.code(ownership.name_owner, B), 'owner_named_already')
        self.act(OWNER)
        self.assertFalse(access.is_owner(OWNER), 'named is not the owner')
        self.act(B)
        self.assertEqual(self.code(ownership.confirm, PASSWORD), 'not_named')
        for claim, app in (('qr', True), ('tablet', True), ('phone', False)):
            self.act(OWNER, claim, app)
            self.assertEqual(self.code(ownership.confirm, PASSWORD), 'phone_only', (claim, app))
        self.act(OWNER)
        for text, code in ((None, 'password_needed'), ('short', 'password_weak'), ('MyPassword!2026&more', 'password_common')):
            self.assertEqual(self.code(ownership.confirm, text), code)
            self.act(OWNER)
        self.signatures.clear()
        answer = self.done(OWNER, ownership.confirm, PASSWORD)
        self.assertEqual((answer['owner'], answer['master_password'], self.signatures), (True, True, [OWNER]))
        self.assertEqual(self.state()['owner']['sub'], 'sub-' + OWNER)
        self.assertEqual(answer['master_password_at'], ownership.shown(ownership.now().isoformat()))
        gates.NOW[0] += __import__('datetime').timedelta(hours=3)
        from erpnext_drive_integrations.custom_hr import owner_recovery
        self.done(OWNER, owner_recovery.set_password, 'Another!Lemon7&Otter')
        self.act(OWNER)
        self.assertEqual(ownership.view()['master_password_at'], ownership.shown(ownership.now().isoformat()), 'which one counts')
        self.act(A)
        self.assertNotIn('master_password_at', ownership.view())
        self.act(A)
        self.assertEqual(self.code(ownership.name_owner, A), 'owner_exists', 'the seat is taken')

    def test_the_owner_is_the_sign_in_not_the_account(self):
        self.make_owner()
        self.act(OWNER)
        self.assertTrue(access.is_owner(OWNER))
        fake.flags.cloud_oidc_claims = None
        with mock.patch.object(sso, 'session_subject', return_value='sub-of-somebody-else'):
            self.assertFalse(access.is_owner(OWNER))

    def test_no_signature_no_step(self):
        self.done(A, ownership.name_owner, OWNER)
        self.act(OWNER)
        with mock.patch.object(presence, 'signed_decisions_on', return_value=False):
            self.assertEqual(self.code(ownership.confirm, PASSWORD), 'signature_needed')
        self.act(OWNER)
        with mock.patch.object(presence, 'require_signed_decision', side_effect=fake.PermissionError('signature_invalid')):
            self.assertIn('signature_invalid', self.code(ownership.confirm, PASSWORD))
        self.assertIsNone(self.state()['owner'])

    def test_typed_words_stay_words_in_a_notice_and_a_mail(self):
        """A reason (or a name) with a link in it: no link in the mail and none in the bell, which the Desk shows as HTML."""
        self.make_owner()
        typed = 'broken <a href="https://evil.example.net">open</a> & \'so\''
        for told in (lambda: ownership.tell([OWNER], 'notice_browser_pass', by='Anna', name='<img src=x>', until='14:30', reason=typed),
                     lambda: app_settings.tell_owners('Changed by <b>Anna</b>', typed)):
            logs, mails, real = [], [], fake.get_doc
            with mock.patch.object(fake, 'get_doc', side_effect=lambda *a, **k: logs.append(a[0]) or real(*a, **k)), \
                    mock.patch.object(fake, 'sendmail', side_effect=lambda **mail: mails.append(mail)):
                self.assertEqual(told(), 1)
            log, mail = next(row for row in logs if isinstance(row, dict) and row.get('doctype') == 'Notification Log'), mails[0]
            for html in (log['subject'], log['email_content'], mail['message']):
                self.assertNotRegex(html, '[<>]')
            for html in (log['email_content'], mail['message']):
                self.assertIn('broken &lt;a href=', html)
            self.assertIn('<', mail['subject'], 'a subject is no HTML')

    def test_a_naming_ends_after_a_week_or_is_taken_back(self):
        self.done(A, ownership.name_owner, OWNER)
        self.act(PERSON)
        self.assertEqual(self.code(ownership.withdraw_name), 'not_allowed')
        self.act(B)
        from erpnext_drive_integrations.custom_hr import owner_api
        for form in ({'user': PERSON}, {'user': ''}):   # somebody else was meant
            with mock.patch.object(fake.local, 'form_dict', form, create=True):
                self.assertEqual(self.code(owner_api.owner_name_withdraw, 'r' * 20), 'request_too_old')
                self.act(B)
        self.assertEqual(self.state()['next']['user'], OWNER)
        for rid, form in (('r' * 20, {'user': OWNER.upper()}), ('s' * 20, {})):   # an app made for the call as it is declared sends no person
            if not self.state()['next']:
                self.done(A, ownership.name_owner, OWNER)
            with mock.patch.object(fake.local, 'form_dict', form, create=True):
                self.done(B, owner_api.owner_name_withdraw, rid)
            self.assertIsNone(self.state()['next'])
        self.act(OWNER)
        self.assertEqual(self.code(ownership.confirm, PASSWORD), 'not_named')
        self.done(A, ownership.name_owner, OWNER)
        gates.NOW[0] += __import__('datetime').timedelta(days=8)
        self.act(OWNER)
        self.assertEqual(self.code(ownership.confirm, PASSWORD), 'not_named')

    def test_only_the_owner_passes_it_on_and_the_next_one_confirms(self):
        self.make_owner()
        for user in (A, PERSON):
            self.act(user)
            self.assertEqual(self.code(ownership.pass_on, user), 'owner_only')
        self.act(OWNER)
        self.assertEqual(self.code(ownership.pass_on, OWNER), 'own_request')
        self.done(OWNER, ownership.pass_on, PERSON)
        self.act(OWNER)
        self.assertTrue(access.is_owner(OWNER), 'until the next one confirmed')
        self.done(PERSON, ownership.confirm, 'Another!Lemon7&Otter')
        self.act(OWNER)
        self.assertFalse(access.is_owner(OWNER))
        self.act(PERSON)
        self.assertTrue(access.is_owner(PERSON))
        kept = self.state()['private']
        self.assertTrue(owner_rules.password_matches('Another!Lemon7&Otter', kept['password']))
        self.assertNotIn('mail', kept, "nothing of the earlier owner's recovery is left")

    def test_only_the_owner_hears_of_the_master_password(self):
        self.make_owner()
        self.act(A)
        self.assertNotIn('password', json.dumps([ownership.view(), administrators.people()]))
        self.assertNotIn('password', json.dumps([self.world.notices, self.world.logs]))
        self.act(OWNER)
        self.assertTrue(ownership.view()['master_password'])


class Administrators(OwnerSite):
    def test_only_the_owner_adds_and_removes(self):
        self.make_owner()
        for user in (A, PERSON):
            self.act(user)
            self.assertEqual(self.code(administrators.add, PERSON), 'owner_only')
            self.act(user)
            self.assertEqual(self.code(administrators.remove, B), 'owner_only')
        self.assertEqual(self.done(OWNER, administrators.add, PERSON)['code'], 'done')
        self.assertIn('System Manager', self.roles(PERSON))
        self.assertIn(PERSON, self.state()['admins'])
        self.act(OWNER)
        self.assertEqual(self.code(administrators.add, PERSON), 'already_admin')
        self.done(OWNER, administrators.remove, PERSON)
        self.assertEqual((self.roles(PERSON), PERSON in self.state()['admins']), (['Employee'], False))

    def test_the_last_one_leaving_makes_the_owner_the_administrator_at_once(self):
        self.make_owner()
        for user in (C, B):
            self.assertFalse(self.done(user, administrators.leave)['owner_is_administrator'])
        self.enrolled.discard(OWNER)
        self.act(A)
        self.assertEqual(self.code(administrators.leave), 'owner_phone_needed')
        self.assertEqual(self.roles(A), ['System Manager'])
        self.enrolled.add(OWNER)
        self.assertTrue(self.done(A, administrators.leave)['owner_is_administrator'])
        self.assertEqual((self.roles(A), self.roles(OWNER), self.state()['admins']), ([], ['Employee', 'System Manager'], [OWNER]))
        self.assertIn((OWNER, 'You are now the administrator, because the last one left.'), self.world.notices)
        self.act(OWNER)
        self.assertEqual(self.code(administrators.leave), 'last_admin')

    def test_without_an_owner_the_last_one_cannot_leave(self):
        for user in (C, B):
            self.act(user)
            administrators.leave()
            self.world.commit()
        self.act(A)
        self.assertEqual(self.code(administrators.leave), 'no_owner')

    def test_one_without_a_phone_or_paused_or_switched_off_is_nobody_to_stay(self):
        self.make_owner()
        self.enrolled.discard(B)
        self.done(A, administrators.pause, C, 'taken over by somebody')
        self.assertTrue(self.done(A, administrators.leave)['owner_is_administrator'])

    def test_a_sign_in_service_that_cannot_be_read_stops_the_leaving(self):
        self.make_owner()
        self.act(A)
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            self.assertEqual(self.code(administrators.leave), 'signin_service_error')
        self.assertEqual(self.roles(A), ['System Manager'])

    def test_the_roles_and_the_record_are_compared_every_hour(self):
        self.make_owner()
        self.world.committed['User'][PERSON]['roles'].append('System Manager')   # written straight to the table
        self.act(PERSON)
        self.assertEqual(self.code(administrators.check_request), 'admin_not_confirmed')
        self.assertEqual(self.code(administrators.require_admin), 'not_allowed')
        self.world.rollback()
        self.assertEqual(administrators.check(), [PERSON])
        self.assertIn((OWNER, owner_rules.TEXTS['notice_tampering']), self.world.notices)


class AtTheSameMoment(OwnerSite):
    """Threads with a transaction each, over one row lock. The stand-in database keeps InnoDB's two rules (a snapshot
    per transaction, the newest row for a locking read); a real MariaDB is not part of these tests."""

    def together(self, *steps):
        """Run each (user, call, args) in its own thread; all have read what they need before one gets the lock."""
        answers, sessions = {}, gates.Bag
        waiting = threading.Barrier(len(steps))
        self.world.at_lock = lambda: waiting.wait(5) if not getattr(self.world.local, 'met', False) and not setattr(
            self.world.local, 'met', True) else None
        real_session, sessions = fake.session, threading.local()

        class Session:
            def __getattr__(self, name):
                return getattr(sessions, name)

        fake.session = Session()
        self.addCleanup(setattr, fake, 'session', real_session)
        making = threading.Lock()

        def run(user, call, args):
            sessions.user, sessions.sid = user, f'phone-{user}'
            with making:   # signed in one after the other; only the calls run together
                self.sign_in_thread(user)
            fake.local.app = gates._Row(device='phone')
            try:
                self.world.rows('User')   # its snapshot, before the other one commits
                ownership.read()
                answers[user] = call(*args)['code']
                self.world.commit()
            except Exception as error:  # noqa: BLE001
                answers[user] = fake.local.response.get('code') or repr(error)
                self.world.rollback()
        threads = [threading.Thread(target=run, args=step) for step in steps]
        [t.start() for t in threads]
        [t.join(20) for t in threads]
        self.world.at_lock = lambda: None
        self.assertEqual(len(answers), len(steps), 'nobody hangs')
        return answers

    def sign_in_thread(self, user):
        fake.local.request = types.SimpleNamespace(path='/api/method/x', method='POST', cookies=types.SimpleNamespace(
            get=lambda k, d='': ''))

    def setUp(self):
        super().setUp()
        self.make_owner()
        self.world.rollback()
        for patch in (mock.patch.object(presence, 'request_device', return_value='phone'),
                      mock.patch.object(presence, 'guard', side_effect=lambda *a, **k: None),
                      mock.patch.object(sso, 'session_subject', side_effect=lambda: 'sub-' + fake.session.user)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_last_two_leaving_together_leave_the_owner(self):
        self.done(C, administrators.leave)
        self.world.rollback()
        answers = self.together((A, administrators.leave, ()), (B, administrators.leave, ()))
        self.assertEqual(set(answers.values()), {'done'}, answers)
        self.assertEqual(self.state()['admins'], [OWNER])
        self.assertEqual((self.roles(A), self.roles(B), self.roles(OWNER)), ([], [], ['Employee', 'System Manager']))

    def test_two_who_pause_each_other_the_first_one_wins(self):
        answers = self.together((A, administrators.pause, (B, 'taken over by somebody')),
                                (B, administrators.pause, (A, 'taken over by somebody')))
        self.assertEqual(sorted(answers.values()), ['admin_paused', 'done'], answers)
        self.assertEqual(len(self.state()['paused']), 1)

    def test_one_leaves_while_the_owner_removes_the_other(self):
        self.done(C, administrators.leave)
        self.world.rollback()
        self.together((A, administrators.leave, ()), (OWNER, administrators.remove, (B,)))
        self.assertEqual(self.state()['admins'], [OWNER])


class ThePause(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()

    def pause(self, by=A, whom=B):
        return self.done(by, administrators.pause, whom, 'taken over by somebody')

    def test_it_ends_everything_the_paused_one_has(self):
        self.world.committed['User'][B]['api_key'] = 'k'
        self.act(B)
        self.world.rollback()
        answer = self.pause()
        self.assertEqual((answer['code'], answer['paused']), ('done', True), answer)
        self.assertEqual({k: v['outcome'] for k, v in answer['steps'].items()},
                         {'face_phones': 'nothing_to_do', 'phone_key': 'done', 'sessions': 'done', 'chat': 'nothing_to_do', 'api_key': 'done'})
        self.assertIn(('suspend', B), self.calls)
        self.assertIn(('end_other', B), self.calls)
        self.assertIn(B, gates.CLEARED)
        self.assertIsNone(self.world.committed['User'][B]['api_key'])
        self.assertIn((OWNER, 'Bina was paused by Anna.'), self.world.notices, 'the owner is told at once')
        self.act(B)   # even with a session that somehow lived on, or a new one
        self.assertEqual(self.code(administrators.check_request), 'admin_paused')
        self.assertEqual(self.code(administrators.refuse_login, types.SimpleNamespace(user=B)), 'admin_paused')

    def test_never_the_owner_oneself_a_stranger_or_twice(self):
        self.act(A)
        for whom, code in ((OWNER, 'owner_only'), ('OWNER@X', 'owner_only'), (A, 'own_request'), (PERSON, 'not_admin')):
            self.assertEqual(self.code(administrators.pause, whom, 'taken over by somebody'), code, whom)
            self.act(A)
        self.assertEqual(self.code(administrators.pause, B, 'no'), 'reason_needed')
        self.pause()
        self.act(C)
        self.assertEqual(self.code(administrators.pause, B, 'taken over by somebody'), 'already_paused')
        self.act(PERSON)
        self.assertEqual(self.code(administrators.pause, A, 'taken over by somebody'), 'not_allowed')

    def test_not_even_when_the_owner_is_an_administrator_too(self):
        self.done(OWNER, administrators.add, OWNER)
        self.act(A)
        self.assertEqual(self.code(administrators.pause, OWNER, 'taken over by somebody'), 'owner_only')

    def test_the_paused_one_pauses_nobody_and_does_not_leave_the_seat(self):
        self.pause()
        self.act(B)
        self.assertEqual(self.code(administrators.pause, A, 'taken over by somebody'), 'admin_paused')
        self.act(B)
        self.assertEqual(self.code(administrators.leave), 'not_allowed')

    def test_only_the_owner_lifts_it_by_any_way(self):
        self.pause()
        for user in (A, C, B):
            self.act(user)
            self.assertEqual(self.code(administrators.lift, B), 'owner_only')
        fake.db.incidents = {}
        self.assertTrue(administrators.paused(B))
        self.assertEqual(self.done(OWNER, administrators.lift, B)['code'], 'done')
        self.assertIn(('lift', B), self.calls)
        self.act(B)
        administrators.check_request()

    def test_a_failing_step_never_undoes_the_pause(self):
        with mock.patch.object(signin_service, 'suspend_key', side_effect=signin_service.Unavailable('down')):
            self.assertEqual(self.pause()['code'], 'partly')
        self.assertIn(B, self.state()['paused'])
        self.act(B)
        self.assertEqual(self.code(administrators.check_request), 'admin_paused')

    def test_removed_while_paused_stays_shut_out_until_the_owner_lifts(self):
        self.pause()
        self.done(OWNER, administrators.remove, B)
        self.act(B)
        self.assertEqual(self.code(administrators.check_request), 'admin_paused')
        self.act(OWNER)
        self.assertEqual(self.code(administrators.add, B), 'already_paused')

    def test_the_older_block_call_is_the_pause(self):
        self.act(A)
        answer = admin_tools.block_person(B, 'taken over by somebody')
        self.world.commit()
        self.assertTrue(answer['paused'])
        self.act(A)
        self.assertEqual(self.code(admin_tools.block_person, OWNER, 'taken over by somebody'), 'owner_only')


class WaysRound(OwnerSite):
    """Each one through the hook that owner_hooks.py registers, as an administrator (and the owner) on a screen."""

    def setUp(self):
        super().setUp()
        self.make_owner()

    def refused(self, code, doctype, events, doc, users=(A, OWNER), **more):
        for user in users:
            for event in events:
                self.act(user, 'qr', app=False)
                self.assertEqual(self.code(self.world.event, doctype, event, doc, **more), code, (user, doctype, event))

    def account(self, name=PERSON, **changes):
        doc = Account(self.world, name)
        for field, value in changes.items():
            doc.set(field, value)
        return doc

    def test_the_user_form_import_rest_and_bulk_update(self):
        roles = lambda *names: [Row(role=n) for n in names]
        for user in (A, OWNER, 'Administrator'):
            for power in ('System Manager', 'Administrator', 'Script Manager', 'User Maker'):
                self.act(user, 'qr')
                doc = self.account(roles=roles('Employee', power))
                self.assertEqual(self.code(doc.save), 'owner_phone_only', (user, power))
            self.act(user, 'qr')
            self.assertEqual(self.code(self.account(B, roles=[]).save), 'owner_phone_only', 'taking it is the same')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.account(A, roles=[]).save), 'leave_on_phone_only')
        new = Account(self.world, 'new@x', {'enabled': 1, 'roles': ['System Manager']})
        self.act(A, 'qr')
        self.assertEqual(self.code(new.save), 'owner_phone_only', 'a new account made with it')
        self.act(A, 'qr')
        self.account(roles=roles('Employee', 'Sales User')).save()   # everything else works as before

    def test_a_background_job_and_a_scheduled_one_are_held_too(self):
        self.act(A, 'qr')
        fake.local.request, fake.local.job = None, object()
        self.assertEqual(self.code(self.account(roles=[Row(role='System Manager')]).save), 'owner_phone_only')
        del fake.local.job

    def test_another_administrators_the_owners_and_the_built_in_account_are_left_alone(self):
        self.world.committed['User']['Administrator'] = {'enabled': 1, 'roles': [], 'email': 'admin'}
        for whom in (B, OWNER, 'Administrator'):
            for change in ({'enabled': 0}, {'email': 'x@x'}, {'new_password': 'x'}, {'api_key': 'x'}, {'api_secret': 'x'},
                           {'user_type': 'Website User'}, {'module_profile': 'None'}, {'restrict_ip': '192.0.2.1'},
                           {'roles': [Row(role=r) for r in self.world.committed['User'][whom]['roles'] + ['HR User']]},
                           {'block_modules': [Row(module='Setup')]}, {'social_logins': [Row(provider='authentik', userid='x')]}):
                self.act(A, 'qr')
                self.assertEqual(self.code(self.account(whom, **change).save), 'administrator_protected', (whom, change))
            for event in ('on_trash', 'before_rename'):
                self.act(A, 'qr')
                self.assertEqual(self.code(self.world.event, 'User', event, self.account(whom)), 'administrator_protected')
        self.act(A, 'qr')
        self.account(B, full_name='Bina New').save()

    def test_nobody_is_merged_or_renamed_into_an_administrator(self):
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'User', 'before_rename', self.account(), old=PERSON, new=B, merge=True),
                         'administrator_protected')

    def test_an_administrator_does_not_switch_themselves_off_around_the_leaving(self):
        self.act(A, 'qr')
        self.assertEqual(self.code(self.account(A, enabled=0).save), 'administrator_protected')

    def test_rows_written_on_their_own(self):
        for role, code in (('System Manager', 'owner_phone_only'), ('User Maker', 'owner_phone_only')):
            for parenttype in ('User', 'Role Profile'):
                self.refused(code, 'Has Role', ('before_insert', 'validate', 'on_trash'),
                             Row(role=role, parenttype=parenttype, parent=PERSON))
        self.refused('administrator_protected', 'Has Role', ('before_insert',), Row(role='HR User', parenttype='User', parent=B))
        self.world.profiles['Boss'] = ['System Manager']
        self.refused('owner_phone_only', 'User Role Profile', ('before_insert', 'validate'), Row(role_profile='Boss', parent=PERSON))
        self.refused('administrator_protected', 'User Role Profile', ('on_trash',), Row(role_profile='Boss', parent=B))
        for doctype in ('User Social Login', 'Block Module', 'User Email'):
            self.refused('administrator_protected', doctype, ('before_insert', 'validate', 'on_trash'),
                         Row(parent=B, parenttype='User'))

    def test_role_profiles_and_roles(self):
        self.world.profiles.update(Boss=['System Manager'], Clerk=['HR User'])
        boss = Row(name='Boss', roles=[Row(role='System Manager')], is_new=lambda: False)
        self.refused('server_only', 'Role Profile', ('validate', 'before_rename', 'on_trash'), boss)
        clerk = Row(name='Clerk', roles=[Row(role='HR User'), Row(role='Script Manager')], is_new=lambda: False)
        self.refused('server_only', 'Role Profile', ('validate',), clerk)
        self.refused('server_only', 'Role Profile', ('before_rename',), Row(name='Clerk', roles=[], is_new=lambda: False),
                     old='Clerk', new='Boss', merge=True)
        self.act(A, 'qr')
        self.assertEqual(self.code(self.account(role_profiles=[Row(role_profile='Boss')]).save), 'owner_phone_only',
                         'an account given such a profile')
        for role in ('System Manager', 'User Maker'):
            self.refused('server_only', 'Role', ('validate', 'before_rename', 'on_trash'), Row(name=role))
        self.refused('server_only', 'Role', ('before_rename',), Row(name='HR User'), old='HR User', new='System Manager')
        self.act(A, 'qr')
        self.world.event('Role', 'validate', Row(name='HR User'))
        # Frappe writes a merged or renamed role into every account by a query: no rule about giving a role is asked.
        for role in ('Accounts User', 'Auditor', 'accounts user', 'Field Supervisor', 'Leave Approver', 'Employee', 'HR User', 'Sales User'):
            self.refused('server_only', 'Role', ('before_rename',), Row(name='Empty'), old='Empty', new=role, merge=True)
        for role in ('Accounts Manager', 'Field Attendance Approver', 'Expense Approver', 'HR User'):
            self.refused('server_only', 'Role', ('before_rename',), Row(name='Empty'), old='Empty', new=role)
            self.refused('server_only', 'Role', ('before_rename',), Row(name=role), old=role, new='Other')
        self.act(A, 'qr')
        self.world.event('Role', 'before_rename', Row(name='Empty'), old='Empty', new='Better Name')
        with self.on_server():
            self.world.event('Role', 'before_rename', Row(name='Empty'), old='Empty', new='Sales User', merge=True)

    def test_permissions_shares_and_record_types(self):
        for doctype in ('User', 'Has Role', 'Role', 'Owner Record', 'Field Face Enrolment', 'OAuth Client'):
            self.refused('server_only', 'Custom DocPerm', ('validate', 'on_trash'), Row(parent=doctype, role='HR User'))
            self.refused('server_only', 'DocType', ('validate', 'before_rename', 'on_trash'), Row(name=doctype))
            self.refused('server_only', 'DocShare', ('validate',), Row(share_doctype=doctype, write=1))
        for doctype in ('Journal Entry', 'GL Entry', 'Payment Entry', 'Bank Account', 'Bank Transaction', 'Payment Ledger Entry', 'Contract',
                        'Advance Payment Ledger Entry', 'Payment Reconciliation'):   # what an employee is paid stands there too
            self.refused('server_only', 'Custom DocPerm', ('validate', 'on_trash'), Row(parent=doctype, role='Employee'))
            self.refused('server_only', 'Custom Role', ('validate', 'on_trash'), Row(report='Any', ref_doctype=doctype))
            self.refused('server_only', 'DocType', ('validate',), Row(name=doctype))
        self.act(A, 'qr')
        self.world.event('Custom DocPerm', 'validate', Row(parent='Sales Invoice', role='HR User'))
        self.world.event('Custom Role', 'validate', Row(report='Sales Register', ref_doctype='Sales Invoice'))
        self.world.event('Custom DocPerm', 'validate', Row(parent='ToDo', role='HR User'))
        self.world.event('DocShare', 'validate', Row(share_doctype='User', read=1))
        # P403: Frappe shares each account with its own person at every save (User.share_with_self); refused, no account could be saved.
        own = dict(share_doctype='User', share_name=PERSON, user=PERSON, read=1, write=1, share=1)
        self.world.event('DocShare', 'validate', Row(own))
        for other in ({'user': A}, {'share_name': A}, {'everyone': 1}, {'user': None, 'share_name': None}, {'share_doctype': 'Role'}):
            self.refused('server_only', 'DocShare', ('validate',), Row({**own, **other}))

    def test_code_sign_ins_and_packages(self):
        for doctype in ('Server Script', 'Package Import', 'Social Login Key', 'LDAP Settings'):
            self.refused('server_only', doctype, ('validate', 'before_rename', 'on_trash'), Row(name='x'))
        with mock.patch('erpnext_drive_integrations.portal.mobile.clients', return_value={'app-client'}):
            self.refused('server_only', 'OAuth Client', ('validate', 'on_trash'), Row(name='app-client', is_new=lambda: False))
        self.act(A, 'qr')
        with mock.patch.dict('sys.modules', self.console()):
            self.assertEqual(self.code(administrators.console_execute, json.dumps({'type': 'Python', 'console': 'x'})), 'server_only')
            self.assertEqual(self.code(administrators.console_execute, json.dumps({'console': 'x'})), 'server_only')
            self.act(A, 'qr')   # a query reads every table past every right (27 December 2026)
            self.assertEqual(self.code(administrators.console_execute, json.dumps({'type': 'SQL'})), 'server_only')
            with self.on_server():
                self.assertEqual(administrators.console_execute(json.dumps({'type': 'SQL'})), 'ran')

    def console(self):
        module = types.ModuleType('system_console')
        module.execute_code = lambda doc: 'ran'
        package = types.ModuleType('frappe.desk.doctype.system_console')
        package.system_console = module
        fake.parse_json = json.loads
        return {'frappe.desk': types.ModuleType('frappe.desk'), 'frappe.desk.doctype': types.ModuleType('frappe.desk.doctype'),
                'frappe.desk.doctype.system_console': package, 'frappe.desk.doctype.system_console.system_console': module}

    def test_user_permissions_and_other_peoples_sign_ins(self):
        self.refused('administrator_protected', 'User Permission', ('validate', 'on_trash'), Row(user=B, allow='Branch'), users=(A,))
        self.act(A, 'qr')
        for whom, code in ((B, 'administrator_protected'), (OWNER, 'administrator_protected'), ('Administrator', 'server_only')):
            self.assertEqual(self.code(administrators.refuse_login, types.SimpleNamespace(user=whom)), code)
            self.act(A, 'qr')
        self.assertEqual(self.code(administrators.refuse_login, types.SimpleNamespace(user=PERSON)), 'owner_only')   # nobody, since 27 December
        self.act(A, 'qr')
        administrators.refuse_login(types.SimpleNamespace(user=A))

    def test_a_sign_in_with_an_empty_cache_is_nobody_acting_as_somebody_else(self):
        """`frappe.init` leaves Administrator in the session then, before any session of the request (New site, 27 December 2026)."""
        self.act('Administrator', 'qr')
        fake.local.session_obj = None
        administrators.refuse_login(types.SimpleNamespace(user=PERSON))
        for whom, code in ((PERSON, 'owner_only'), (B, 'administrator_protected')):   # signed in as Administrator, for example "Impersonate"
            self.act('Administrator', 'qr')
            self.assertEqual(self.code(administrators.refuse_login, types.SimpleNamespace(user=whom)), code)

    def test_the_site_config_among_the_backups_never_leaves_by_the_web(self):
        for path in ('/backups/20261225-site_config_backup.json', '/BACKUPS/x-Site_Config_backup-enc.json'):
            fake.local.request = types.SimpleNamespace(path=path)
            self.assertEqual(self.code(administrators.refuse_backup_download), 'server_only')

    def test_no_backup_leaves_by_the_web(self):
        """The names Frappe v16.63.1 gives (`BackupGenerator.set_backup_file_name`), and ways to write round them."""
        stamp = '/backups/20261225_020000-site1_example'
        files = '20261225_020000-site1_example-files.tar'
        for path in (stamp + '-database.sql.gz', stamp + '-database-enc.sql.gz', stamp + '-partial-database.sql.gz',
                     stamp + '-database-mariadb.sql.gz', stamp + '-DATABASE.sql.gz', '/backups', '/backups/', '/backupsx',
                     '/backups/other.db', f'/backups/x-database.sql.gz/../{files}', f'/backups/x-database.sql.gz?{files}',
                     f'/backups/x-database.sql.gz#{files}', f'/backups/{files}/../x-database.sql.gz', f'/backups/{files}\n',
                     f'/backups/x-database.sql.gz\x00{files}', '/x/backups/a-database.sql.gz',
                     # The archives of files: everybody's documents at once (owner, 26 December 2026).
                     stamp + '-files.tar', stamp + '-files.tgz', stamp + '-private-files.tar',
                     stamp + '-private-files-enc.tgz'):
            for user in (A, OWNER, 'Administrator'):
                with self.subTest(path=path, user=user):
                    self.act(user, 'qr', app=False)
                    fake.local.request = types.SimpleNamespace(path=path)
                    self.assertEqual(self.code(administrators.refuse_backup_download), 'server_only')
        # An ordinary page is no backup.
        for path in ('/desk/backups', '/files/backups.txt', '/api/method/ping'):
            fake.local.request = types.SimpleNamespace(path=path)
            administrators.refuse_backup_download()

    def test_the_hosts_backup_links_are_refused(self):
        """Frappe's "Cloud Settings" forwards to the host's own backups; everything else there goes on."""
        ran = []
        module = types.ModuleType('frappe.integrations.frappe_providers.cloud_settings')
        module.pilot_request = lambda **sent: ran.append(sent) or 'ran'
        parents = {n: types.ModuleType(n) for n in ('frappe.integrations', 'frappe.integrations.frappe_providers')}
        parents['frappe.integrations.frappe_providers'].cloud_settings = module
        with mock.patch.dict('sys.modules', dict(parents, **{module.__name__: module})):
            for method, path in (('GET', 'backups'), ('GET', '/backups/20261225_020000/download-links/'), ('POST', 'Backups')):
                self.act(A, 'qr', app=False)
                self.assertEqual(self.code(administrators.pilot_request, method, path), 'server_only')
            self.assertEqual(ran, [])
            self.act(A, 'qr', app=False)
            self.assertEqual(administrators.pilot_request('GET', 'uptime'), 'ran')
        self.assertIn('frappe.integrations.frappe_providers.cloud_settings.pilot_request', owner_hooks.override_whitelisted_methods)

    def test_our_own_backup_job_uses_nothing_that_is_refused(self):
        """It dumps from the database container on the host: no page, no call and no code of Frappe."""
        import ast
        import importlib.util
        from pathlib import Path
        path = Path(owner_hooks.__file__).resolve().parents[2] / 'integrations/backup/backup.py'
        source = path.read_text(encoding='utf-8')
        named = {a.name for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Import) for a in n.names} | {
            n.module for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)}
        self.assertFalse({n.split('.')[0] for n in named} & {'frappe', 'erpnext_drive_integrations', 'requests', 'urllib', 'http'})
        for text in ('/backups', '/api/', 'bench', *owner_hooks.override_whitelisted_methods):
            self.assertNotIn(text, source)
        with mock.patch.dict('sys.modules', fcntl=types.ModuleType('fcntl')):    # a Linux module; nothing here locks
            spec = importlib.util.spec_from_file_location('p398_backup', path)
            job = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(job)
        command = job.dump_command({'kind': 'mariadb', 'container': 'db'})
        self.assertEqual(command[:3], ['docker', 'exec', 'db'])
        self.assertIn('mariadb-dump', command[-1])
        with self.on_server():      # Frappe's own `bench backup` and its nightly job have no request
            administrators.refuse_backup_download()

    def test_insights_reads_no_sessions_tokens_or_passwords(self):
        """Every query of a data source goes through its connection's `query` (mysqlclient: `Cursor._query`)."""
        sent = []

        class Connection:
            def query(self, text):
                sent.append(text)

        class Source:     # as Insights v3.51.0
            name, is_site_db = 'Site DB', 1
            made = types.SimpleNamespace(con=Connection())

            def _get_ibis_backend(self):
                return self.made

        class Extended(administrators.InsightsSource, Source):
            pass

        self.assertEqual(owner_hooks.extend_doctype_class,
                         {'Insights Data Source v3': 'erpnext_drive_integrations.custom_hr.administrators.InsightsSource',
                          'Employee Transfer': 'erpnext_drive_integrations.custom_hr.administrators.TransferKeepsAccount',
                          'Customize Form': 'erpnext_drive_integrations.custom_hr.administrators.CustomizeGuard'})
        for is_site_db in (1, 0):       # a second source may point at this same database
            Extended.is_site_db = is_site_db
            for query in (b'SELECT `t0`.`sid` FROM `tabSessions` AS `t0`', 'select * from `tabOAuth Bearer Token`',
                          bytearray(b'DESCRIBE `tabOAuth Authorization Code`'), 'select password from `__Auth`'):
                self.act(A, 'qr', app=False)
                db = Extended()._get_ibis_backend()
                self.assertEqual(self.code(db.con.query, query), 'server_only')
        self.assertEqual(sent, [])
        self.world.committed['DocType'] = {'Customer': {}}
        self.act(A, 'qr', app=False)
        Extended()._get_ibis_backend().con.query(b'SELECT 1 FROM `tabCustomer`')
        self.assertEqual(sent, [b'SELECT 1 FROM `tabCustomer`'], 'once, however often the connection was asked for')
        with self.on_server():
            fake.local.job = {'method': 'an import into the data store'}
            self.assertEqual(self.code(Extended()._get_ibis_backend().con.query, 'select 1 from tabSessions'), 'server_only')
            fake.local.job = None

        Extended.is_site_db, Extended.made = 1, types.SimpleNamespace(con=object())
        self.act(A, 'qr', app=False)
        self.assertEqual(self.code(Extended()._get_ibis_backend), 'server_only', 'the site database over an unknown driver')
        Extended.is_site_db = 0
        self.assertIs(Extended()._get_ibis_backend(), Extended.made)

    def test_no_record_type_is_laid_over_the_sessions_table(self):
        """A new record type takes a table that is there already: `Sessions` would list everybody's session."""
        for name in ('Sessions', 'sessions', ' SESSIONS '):
            for event, more in (('validate', {}), ('before_rename', {'old': 'x', 'new': name})):
                self.act(A, 'qr', app=False)
                doc = Row(name=name if event == 'validate' else 'x')
                self.assertEqual(self.code(self.world.event, 'DocType', event, doc, **more), 'server_only')
        self.act(A, 'qr', app=False)
        self.world.event('DocType', 'validate', Row(name='Training Sessions'))

    def test_the_server_itself_can_still_repair(self):
        with self.on_server():
            self.world.rollback()
            self.account(roles=[Row(role='System Manager')]).save()
            self.world.commit()
        self.assertIn(PERSON, self.state()['admins'], 'and the record follows')

    def test_the_owners_face_and_employee_record(self):
        face = {'templates': 'locked:[1]', 'model_id': 'm'}
        self.world.committed['Field Face Enrolment'][f'EMP-{OWNER}'] = dict(face, employee=f'EMP-{OWNER}')
        row = lambda **more: Row(dict({'employee': f'EMP-{OWNER}'}, **{**face, **more}))
        self.act(A)
        self.world.event('Field Face Enrolment', 'validate', row())    # nothing of the face changes
        for event, doc in (('validate', row(templates='locked:[2]')), ('validate', row(templates=None)), ('on_trash', row())):
            self.act(A)
            self.assertEqual(self.code(self.world.event, 'Field Face Enrolment', event, doc), 'face_owner_only')
        for event, doc in (('validate', row(templates=None)), ('on_trash', row())):   # the owner themselves may
            self.act(OWNER)
            self.world.event('Field Face Enrolment', event, doc)
        self.act(OWNER)
        self.assertEqual(self.code(self.world.event, 'Field Face Enrolment', 'validate', row(templates='locked:[2]')),
                         'face_owner_only', 'another face only by accepting it')
        # A new face waits; the owner accepts exactly that one; then the project manager's confirmation goes through.
        self.world.committed['Field Face Enrolment'][f'EMP-{OWNER}'].update(pending_templates='locked:[3]', pending_model_id='m')
        self.assertTrue(self.done(OWNER, owner_recovery.accept_face)['waiting'])
        self.act(A)
        self.assertEqual(self.code(self.world.event, 'Field Face Enrolment', 'validate', row(templates='locked:[2]')), 'face_owner_only')
        self.act(A)
        self.world.event('Field Face Enrolment', 'validate', row(templates='locked:[3]'))
        self.world.commit()
        self.world.committed['Field Face Enrolment'][f'EMP-{OWNER}'].update(templates='locked:[3]')
        self.assertTrue(owner_recovery.face_ready(self.state()))
        employee = lambda **now: Row(dict({'name': f'EMP-{OWNER}', 'user_id': OWNER, 'status': 'Active'}, **now),
                                     is_new=lambda: False, get_doc_before_save=lambda: Row(user_id=OWNER, status='Active'))
        for doc in (employee(status='Left'), employee(user_id=PERSON), employee(user_id=None)):
            self.act(A, 'qr')
            self.assertEqual(self.code(self.world.event, 'Employee', 'validate', doc), 'owner_only')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'Employee', 'on_trash', employee()), 'owner_only')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'Employee', 'validate', Row(name='EMP-NEW', user_id=OWNER, is_new=lambda: True)),
                         'owner_only', 'a second record on the owner')
        self.act(A, 'qr')
        self.world.event('Employee', 'validate', employee(cell_number='1'))


class TheReview(OwnerSite):
    """The security review of 25 December 2026: each test is one of its findings."""

    def account(self, name=PERSON, row=None, **changes):
        doc = Account(self.world, name, row)
        for field, value in changes.items():
            doc.set(field, value)
        return doc

    def new_admin(self, name='evil@x'):
        return self.account(name, row={'enabled': 1, 'user_type': 'System User', 'email': name, 'roles': ['System Manager']})

    def test_no_flag_makes_a_request_or_a_job_the_server(self):
        for flag in ('in_setup_wizard', 'in_migrate', 'in_install', 'in_patch', 'in_import', 'in_test', 'in_fixtures'):
            for user in (A, 'Administrator'):
                with self.subTest(flag=flag, user=user):
                    self.act(user, 'qr', app=False)
                    fake.flags[flag] = True
                    try:
                        self.assertFalse(ownership.console())
                        self.assertFalse(access.is_owner('Administrator'))
                        self.assertEqual(self.code(self.new_admin().save), 'owner_phone_only')
                        with self.on_server():
                            fake.local.job = {'method': 'x'}
                            self.assertFalse(ownership.console(), 'a background job')
                            self.assertFalse(access.is_owner('Administrator'))
                            fake.local.job = None
                            self.assertTrue(ownership.console(), 'the server itself')
                    finally:
                        fake.flags.pop(flag)

    def test_the_setup_wizard_does_not_run_again_on_a_site_in_use(self):
        ran = []
        with mock.patch.dict('sys.modules', self.wizard(ran)):
            for user in (A, 'Administrator'):
                for call in (administrators.setup_complete, administrators.initialize_system_settings_and_user,
                             administrators.complete_app_setup):
                    self.act(user, 'qr', app=False)
                    self.assertEqual(self.code(call), 'server_only', call.__name__)
            for doctype in ('Installed Applications', 'Installed Application'):
                for event in ('validate', 'on_trash'):
                    self.act(A, 'qr', app=False)
                    self.assertEqual(self.code(self.world.event, doctype, event, Row(name='frappe', is_setup_complete=0)),
                                     'server_only')
            self.assertEqual(ran, [])
        for call in ('setup_complete', 'complete_app_setup', 'initialize_system_settings_and_user'):
            self.assertIn('frappe.desk.page.setup_wizard.setup_wizard.' + call, owner_hooks.override_whitelisted_methods)

    def test_a_new_site_runs_its_wizard_and_gets_its_first_administrator(self):
        for user in (A, B, C):
            self.world.committed['User'].pop(user)
        with self.on_server(), ownership.change() as state:
            state['admins'] = []
        self.world.commit()
        ran = []
        with mock.patch.dict('sys.modules', self.wizard(ran)):
            self.act('Administrator', 'qr', app=False)
            administrators.setup_complete(args='{}')
            administrators.initialize_system_settings_and_user(system_settings_data='{}', user_data='{}')
            administrators.complete_app_setup(country='x')
        self.assertEqual(ran, ['setup_complete', 'initialize_system_settings_and_user', 'complete_app_setup'])
        self.act('Administrator', 'qr', app=False)
        fake.flags['in_setup_wizard'] = True
        self.addCleanup(fake.flags.pop, 'in_setup_wizard', None)
        self.new_admin('first@x').save()
        self.world.commit()
        self.act('Administrator', 'qr', app=False)
        self.assertEqual(self.code(self.new_admin('second@x').save), 'owner_phone_only', 'once')

    def wizard(self, ran):
        module = types.ModuleType('frappe.desk.page.setup_wizard.setup_wizard')
        for name in ('setup_complete', 'initialize_system_settings_and_user', 'complete_app_setup'):
            setattr(module, name, lambda name=name, **_: ran.append(name))
        names = ('frappe.desk', 'frappe.desk.page', 'frappe.desk.page.setup_wizard')
        parents = {name: types.ModuleType(name) for name in names}
        parents[names[-1]].setup_wizard = module
        return dict(parents, **{module.__name__: module})

    def new_site(self):
        for user in (A, B, C):
            self.world.committed['User'].pop(user, None)
        with self.on_server(), ownership.change() as state:
            state['admins'] = []
        self.world.commit()

    def login_as(self, user):
        """Frappe's `LoginManager.login_as`: the on_login hooks first, then the session is that person's."""
        administrators.refuse_login(types.SimpleNamespace(user=user))
        fake.session.user = user

    def real_order(self, email='first@x', stages=(), logins=1):
        """`setup_complete` in the order of Frappe v16.63.1: `create_or_update_user` (one insert with its roles), the
        apps' stages, then, outside the wizard's own try, `run_setup_success` with `login_as_first_user`."""
        def setup_complete(args=None):
            fake.flags['in_setup_wizard'] = True
            try:
                if email not in self.world.rows('User'):
                    self.new_admin(email).save()
                for stage in stages:
                    stage()
                for _ in range(logins):
                    self.login_as(email)
                return {'status': 'ok'}
            finally:
                fake.flags['in_setup_wizard'] = False
        modules = self.wizard([])
        modules['frappe.desk.page.setup_wizard.setup_wizard'].setup_complete = setup_complete
        return mock.patch.dict('sys.modules', modules)

    def test_the_report_rights_of_a_country_are_made_as_the_apps_ship_them_and_no_others(self):
        """P403: Frappe HR and ERPNext write these rows for the first company of a country, in the wizard or later over the web."""
        def rights(report, roles, new=True, page=None):
            self.act(A, 'qr')
            self.world.event('Custom Role', 'validate', Row(report=report, page=page, ref_doctype='Salary Slip', roles=[Row(role=r) for r in roles], is_new=lambda: new))
        shipped = {'Income Tax Deductions': ('HR User', 'HR Manager', 'Employee'), 'UAE VAT 201': ('Accounts User', 'Accounts Manager', 'Auditor'),
                   'VAT Audit Report': ('Accounts User', 'Accounts Manager', 'Auditor'), 'Electronic Invoice Register': ('Accounts User', 'Accounts Manager')}
        for report, roles in shipped.items():
            rights(report, roles)
            for wrong in ((*roles, 'System Manager'), roles[1:], ()):
                self.assertEqual(self.code(rights, report, wrong), 'server_only', (report, wrong))
            self.assertEqual(self.code(rights, report, roles, new=False), 'server_only', 'a row that is there stays as it is')
        self.assertEqual(self.code(rights, 'Salary Register', shipped['Income Tax Deductions']), 'server_only')
        self.assertEqual(self.code(rights, None, ()), 'server_only', 'no report named')

    def test_the_wizard_signs_in_as_the_account_it_made(self):
        self.new_site()
        with self.real_order():
            self.act('Administrator', 'qr', app=False)
            self.assertEqual(administrators.setup_complete(args='{}'), {'status': 'ok'})
            self.assertEqual(fake.session.user, 'first@x')
            self.world.commit()
            self.assertEqual(self.state()['admins'], ['first@x'])
            # The site is in use now: the same call, and the same sign-in outside it, stay refused.
            self.act('Administrator', 'qr', app=False)
            self.assertEqual(self.code(administrators.setup_complete, args='{}'), 'server_only')
            self.act('Administrator', 'qr', app=False)
            self.assertEqual(self.code(self.login_as, 'first@x'), 'administrator_protected')

    def test_the_wizards_sign_in_is_for_that_account_once_and_in_that_request(self):
        self.new_site()

        def again():
            self.login_as('first@x')
            fake.session.user = 'Administrator'
        with self.real_order(stages=[again]):      # a second time
            self.act('Administrator', 'qr', app=False)
            self.assertEqual(self.code(administrators.setup_complete, args='{}'), 'administrator_protected')
        def as_the_built_in_one():
            fake.session.user = 'someone@x'
            self.login_as('Administrator')
        with self.real_order(stages=[as_the_built_in_one]):      # another account
            self.act('Administrator', 'qr', app=False)
            self.assertEqual(self.code(administrators.setup_complete, args='{}'), 'administrator_protected')
        # After a wizard that failed, nothing is left open in the same request.
        def fails():
            raise ValueError('a stage failed')
        with self.real_order(stages=[fails]):
            self.act('Administrator', 'qr', app=False)
            with self.assertRaises(ValueError):
                administrators.setup_complete(args='{}')
            self.assertEqual(self.code(self.login_as, 'first@x'), 'administrator_protected')
        # An account made outside the wizard opens nothing, nor does a value from the request.
        self.act('Administrator', 'qr', app=False)
        fake.flags['in_setup_wizard'] = True
        self.addCleanup(fake.flags.pop, 'in_setup_wizard', None)
        self.new_admin('first@x').save()
        self.assertEqual(self.code(self.login_as, 'first@x'), 'administrator_protected')

    def test_the_wizard_never_signs_in_as_an_account_that_was_there(self):
        """`create_or_update_user` only sets a new password on an existing account."""
        self.new_site()
        with self.real_order(email=PERSON, stages=[lambda: self.new_admin('first@x').save()]):
            self.act('Administrator', 'qr', app=False)
            administrators.setup_complete(args='{}')       # an ordinary account: as Frappe always did
        self.world.rollback()
        self.world.committed['User']['Administrator'] = {'enabled': 1, 'roles': ['System Manager']}
        with self.real_order(email='Administrator', stages=[lambda: setattr(fake.session, 'user', 'someone@x')]):
            self.act('Administrator', 'qr', app=False)
            self.assertEqual(self.code(administrators.setup_complete, args='{}'), 'administrator_protected')

    def test_an_account_name_counts_in_whatever_letters_it_is_written(self):
        self.done(A, ownership.name_owner, OWNER)
        self.done(OWNER, ownership.confirm, PASSWORD)
        for whom in (B.upper(), OWNER.upper(), 'ADMINISTRATOR'):
            self.act(A, 'qr')
            self.assertEqual(self.code(administrators.refuse_login, types.SimpleNamespace(user=whom)),
                             'server_only' if whom == 'ADMINISTRATOR' else 'administrator_protected', whom)
            self.act(A, 'qr')
            self.assertEqual(self.code(self.world.event, 'User Social Login', 'before_insert',
                                       Row(parent=whom, parenttype='User')), 'administrator_protected', whom)
        self.done(A, administrators.pause, B.upper(), 'phone was stolen')
        self.act(A, 'qr')
        self.assertEqual(self.code(administrators.refuse_login, types.SimpleNamespace(user=B.upper())), 'admin_paused')
        with mock.patch.object(fake, 'get_roles', side_effect=lambda user=None: ['System Manager']):
            self.act(B.upper(), 'qr')
            self.assertEqual(self.code(administrators.check_request), 'admin_paused')
            self.act(A.upper(), 'qr')
            administrators.check_request()
        state = ownership.current()
        self.assertTrue(administrators.is_admin(A.upper(), state))
        self.assertTrue(administrators.paused(B.upper()))

    def test_a_name_the_database_takes_for_another_is_that_other(self):
        """MariaDB also reads `anna@x ` and `ánna@x` as `anna@x`."""
        found = fake.db.get_value
        same = lambda doctype, filters, *more, **named: found(
            doctype, {'name': B} if filters == {'name': 'bína@x '} else filters, *more, **named)
        with mock.patch.object(fake.db, 'get_value', side_effect=same):
            self.act(A, 'qr')
            self.assertEqual(self.code(administrators.refuse_login, types.SimpleNamespace(user='bína@x ')),
                             'administrator_protected')

    def test_no_sign_in_client_that_asks_nobody(self):
        for doc in (Row(name='c', skip_authorization=1, is_new=lambda: True),
                    Row(name='c', skip_authorization=0, is_new=lambda: False)):   # its return address could change
            for user in (A, OWNER):
                self.act(user, 'qr', app=False)
                self.assertEqual(self.code(self.world.event, 'OAuth Client', 'validate', doc), 'server_only')
        for event in ('before_rename', 'on_trash'):
            self.act(A, 'qr', app=False)
            self.assertEqual(self.code(self.world.event, 'OAuth Client', event, Row(name='c', is_new=lambda: False)), 'server_only')
        self.act(A, 'qr', app=False)
        self.world.event('OAuth Client', 'validate', Row(name='c', skip_authorization=0, is_new=lambda: True))
        with self.on_server():
            self.world.event('OAuth Client', 'validate', Row(name='c', skip_authorization=1, is_new=lambda: True))

    def test_another_persons_token_is_shown_to_nobody(self):
        for doctype in ('OAuth Bearer Token', 'OAuth Authorization Code'):
            allowed = owner_hooks.has_permission[doctype].rsplit('.', 1)[1]
            shown = owner_hooks.permission_query_conditions[doctype].rsplit('.', 1)[1]
            self.act(A, 'qr', app=False)
            self.assertFalse(getattr(administrators, allowed)(Row(user=OWNER), 'read', A))
            self.assertTrue(getattr(administrators, allowed)(Row(user=A), 'read', A))
            with mock.patch.object(fake.db, 'escape', create=True, side_effect=lambda text: f"'{text}'"):
                self.assertEqual(getattr(administrators, shown)(A, doctype=doctype), f"`tab{doctype}`.`user` = '{A}'")

    def test_no_query_reads_sessions_or_tokens(self):
        queries = ('select sid from tabSessions', 'select password from __Auth', 'SELECT * FROM `tabOAuth Bearer Token`',
                   'select 1 from `TABOAUTH AUTHORIZATION CODE`', 'select sid from tabsessions s')
        with mock.patch.dict('sys.modules', WaysRound.console(self)):
            self.world.committed['DocType'] = {'Customer': {}}
            self.world.rollback()
            for query in queries:
                self.act(A, 'qr', app=False)
                self.assertEqual(self.code(administrators.console_execute, json.dumps({'type': 'SQL', 'console': query})), 'server_only')
                self.act(A, 'qr', app=False)
                self.assertEqual(self.code(self.world.event, 'Report', 'validate', Row(query=query)), 'server_only')
            self.act(A, 'qr', app=False)
            self.world.event('Report', 'validate', Row(query='select name from tabCustomer'))

    def test_a_personal_data_request_neither_switches_off_nor_renames_an_administrator(self):
        """Frappe's own steps: `disable_user` in the request, then a job that renames the account."""
        self.done(A, ownership.name_owner, OWNER)
        self.done(OWNER, ownership.confirm, PASSWORD)
        for user in (A, 'Administrator'):
            for whom in (B, OWNER):
                self.act(user, 'qr', app=False)
                self.assertEqual(self.code(self.account(whom, enabled=False).save), 'administrator_protected')
                with self.on_server():
                    fake.local.job = {'method': 'x'}
                    fake.session.user = user
                    fake.flags['in_personal_data_deletion'] = True
                    self.assertEqual(self.code(self.world.event, 'User', 'before_rename', self.account(whom), old=whom,
                                               new='deleted-user-0001@x', merge=False), 'administrator_protected')
                    fake.flags.pop('in_personal_data_deletion')
                    fake.local.job = None


class Wiring(unittest.TestCase):
    def test_every_registered_handler_exists_and_loads_always(self):
        import importlib
        from pathlib import Path
        paths = [p for events in owner_hooks.doc_events.values() for each in events.values()
                 for p in ([each] if isinstance(each, str) else each)]
        paths += owner_hooks.auth_hooks + owner_hooks.before_request + owner_hooks.on_login + owner_hooks.after_install
        paths += list(owner_hooks.has_permission.values()) + list(owner_hooks.permission_query_conditions.values())
        paths += owner_hooks.scheduler_events['hourly'] + list(owner_hooks.override_whitelisted_methods.values())
        for path in paths:
            module, name = path.rsplit('.', 1)
            self.assertTrue(callable(getattr(importlib.import_module(module), name)), path)
        hooks = Path(owner_hooks.__file__).resolve().parents[1].joinpath('hooks.py').read_text(encoding='utf-8')
        always = hooks.split('_ALWAYS = {', 1)[1].split('}', 1)[0]
        self.assertIn('"owner": "erpnext_drive_integrations.custom_hr.owner_hooks"', always)

    def test_the_real_hooks_file_registers_them_with_every_feature_off(self):
        import runpy
        import sys
        from pathlib import Path
        with mock.patch.dict(sys.modules):
            hooks = runpy.run_path(str(Path(owner_hooks.__file__).resolve().parents[1] / 'hooks.py'))
        registered = hooks['doc_events']['User']['validate']
        self.assertIn('erpnext_drive_integrations.custom_hr.administrators.guard_user',
                      registered if isinstance(registered, list) else [registered])
        self.assertEqual(hooks['auth_hooks'][-2:], ['erpnext_drive_integrations.custom_hr.administrators.check_request',
                                                    'erpnext_drive_integrations.admin_record.service.before_request'], 'the record only notes, and only what passed')
        self.assertEqual(hooks['after_request'][0], 'erpnext_drive_integrations.admin_record.service.after_request')


if __name__ == '__main__':
    unittest.main()

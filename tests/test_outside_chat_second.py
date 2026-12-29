"""Outside communication through the company's Telegram bot (P178, second part), on the small Frappe, Telegram
and chat server of `tests/test_outside_chat.py`: the real `outside_chat` modules and the real chat bot run; only
Frappe, Telegram (the one function `telegram.http`), the chat server and the mail queue are stood in for.

These checks fail if a consent can be answered twice, by an account that has not verified its number, after its
time, by another person or on another message, or if the wording that was sent is not the wording that is kept;
if a thread can be moved by someone who is not a member of its room, or to a department the contact's kind may
not reach, or if messages go along that the mover did not ask for, or the outsider's next message does not go to
the new room, or the outsider is shown who moved them; if a message of the business system with a sensitive word
reaches Telegram or a mail; if the mail fallback is missing when the person has not started the bot, has blocked
it, or Telegram is away; if the front desk's waiting alert counts nights and days off, is raised twice, or stays
open after an answer or a move; if a member's edit or deletion reaches the outsider after the window or from
someone who did not write the message, or leaves no trace in the log; if the monthly reminder comes twice; or if
a secret or a message's text shows up in a log line, an alert or an error.
"""
import json
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_outside_chat as base  # noqa: E402 - the small Frappe, Telegram and chat server of the first part
from test_outside_chat import (ACCOUNTS, ADMIN, ALERTS, ASHA, BEN, BOT, CHAT, FAY, LOGGED, MAIL_FAILS, MAILS,  # noqa: E402
                               MODULE, NOW, PURCHASE, ROOT, SAM, SECRET, SERVER, SINGLES, TABLES, TG, TOKEN,
                               api, by_hand, contact_of, everything_written, fake, hook, log, message, room_id,
                               rooms, rules, run_jobs, service, telegram, thread_of, verified)

PO = ('Purchase Order', 'PO-0001')
MAIL = 'orders@example.com'
BOT_NAME = 'example_company_bot'


def tg(method):
    return [payload for name, payload in TG[0].calls if name == method]


def press(sender, data, message_id, callback='cb-7'):
    return {'callback_query': {'id': callback, 'from': {'id': sender, 'is_bot': False, 'first_name': 'Ravi'},
                               'data': data,
                               'message': {'message_id': int(message_id), 'chat': {'id': sender, 'type': 'private'}}}}


def said(room, sender=None):
    """What stands in a room (or in one outsider's thread of it), in order, as (who, text)."""
    thread = sender and thread_of(sender, room)
    return CHAT[0].thread_texts(room_id(room), thread['root_event'] if thread else None)


def write(room, who, text, sender):
    """A member types in an outsider's thread; then the minute's run reads the room."""
    event = CHAT[0].say(room_id(room), '@%s:%s' % (who, SERVER),
                        rules.thread_content(text, thread_of(sender, room)['root_event']))
    rooms.pull()
    return event


def edit(room, who, target, text):
    """A member edits a message with their chat app (an `m.replace` entry); then the minute's run."""
    event = CHAT[0].say(room_id(room), '@%s:%s' % (who, SERVER), {
        'msgtype': 'm.text', 'body': '* ' + text, 'm.new_content': {'msgtype': 'm.text', 'body': text},
        'm.relates_to': {'rel_type': 'm.replace', 'event_id': target}})
    rooms.pull()
    return event


def remove(room, who, target):
    """A member removes a message with their chat app (an `m.room.redaction` entry); then the minute's run."""
    event = CHAT[0].redact(room_id(room), '@%s:%s' % (who, SERVER), target)
    rooms.pull()
    return event


def minute():
    """Everything the scheduler runs each minute."""
    rooms.pull()
    service.heal()
    service.expire_consents()
    waiting = service.check_waiting()
    run_jobs()
    return waiting


class Second(base.Site):
    def setUp(self):
        super().setUp()
        TABLES['Purchase Order'] = {'PO-0001': {'name': 'PO-0001'}, 'SECRET-1': {'name': 'SECRET-1'}}
        TABLES['Supplier']['SUP-1']['email_id'] = MAIL
        fake.conf['cloud_outside_chat']['bot_username'] = BOT_NAME
        fake.session.user = 'Guest'
        self.addCleanup(lambda: setattr(fake.session, 'user', 'Guest'))

    def supplier(self, sender=5001, number='+919876500001'):
        """A supplier who verified their number and wrote once: they have a thread in Purchase."""
        verified(sender, number)
        hook(message(sender, 'When is the delivery?'))
        TG[0].calls.clear()

    def stranger(self, sender=5010):
        """Someone the business system does not know, at the front desk."""
        verified(sender, '+919876509999')
        hook(message(sender, 'I want to become a supplier'))
        TG[0].calls.clear()

    def notify(self, text='Your order PO-0001 is ready for dispatch.', party='SUP-1', **more):
        answer = service.notify_outsider(*PO, 'Supplier', party, text, **dict({'room': 'PUR', 'triggered_by': ADMIN},
                                                                             **more))
        run_jobs()
        return answer

    def ask(self, question='Do you accept purchase order PO-0001 as sent?', **more):
        answer = service.ask_consent(*PO, 'Supplier', 'SUP-1', question, **dict({'room': 'PUR', 'triggered_by': ADMIN},
                                                                                **more))
        run_jobs()
        consent = TABLES[rules.CONSENT][answer['consent']]
        return consent, TABLES[rules.MESSAGE][consent['request_message']]

    def consent(self, name):
        return TABLES[rules.CONSENT][name]


# ---------- the rules, without a site ----------

class SecondRules(unittest.TestCase):
    def test_a_line_that_starts_with_an_exclamation_mark_is_a_command_never_a_message(self):
        self.assertIsNone(rules.room_command('Move it to Accounts please'))
        self.assertEqual(rules.room_command('!move Accounts'), {'command': 'move', 'target': 'Accounts', 'take': 0})
        self.assertEqual(rules.room_command(' !MOVE  Front   desk +3 '),
                         {'command': 'move', 'target': 'Front desk', 'take': 3})
        for wrong in ('!mvoe Accounts', '!move', '!', '!help', '!move  '):
            self.assertEqual(rules.room_command(wrong), {'command': None}, wrong)
        all_rooms = [{'name': 'PUR', 'label': 'Purchase', 'enabled': True}, {'name': 'ACC', 'label': 'Accounts', 'enabled': True},
                     {'name': 'OLD', 'label': 'Stores', 'enabled': False}, {'name': 'P2', 'label': 'purchase', 'enabled': True}]
        self.assertEqual(rules.find_room('accounts', all_rooms)['name'], 'ACC')
        self.assertEqual(rules.find_room('acc', all_rooms)['name'], 'ACC', 'the record name works too')
        self.assertIsNone(rules.find_room('Stores', all_rooms), 'a room that is switched off')
        self.assertIsNone(rules.find_room('Purchase', all_rooms), 'two rooms fit: nothing is guessed')
        self.assertIsNone(rules.find_room('', all_rooms))

    def test_who_may_move_a_thread_and_where(self):
        pur, hr, desk = ({'name': 'PUR'}, {'name': 'HR'}, {'name': 'DESK', 'front_desk': True})
        move = lambda **v: rules.move_problem(**dict({  # noqa: E731
            'member': True, 'state': 'Open', 'source': 'DESK', 'target': pur, 'kinds': set(), 'allowed': [],
            'take': 0, 'take_max': 10}, **v))
        self.assertIsNone(move(), 'the front desk assigns a department to someone the business system does not know')
        self.assertEqual(move(member=False), 'move_not_member')
        self.assertEqual(move(state='Moved'), 'move_thread_closed')
        self.assertEqual(move(target=None), 'move_unknown_room')
        self.assertEqual(move(source='PUR'), 'move_same_room')
        self.assertEqual(move(kinds={'Supplier'}, allowed=['PUR'], target=hr), 'move_not_allowed')
        self.assertIsNone(move(kinds={'Supplier'}, allowed=['PUR']))
        self.assertIsNone(move(kinds={'Supplier'}, allowed=['PUR'], source='PUR', target=desk), 'anyone may go to the front desk')
        self.assertEqual(move(take=11), 'move_count_invalid')
        self.assertIsNone(move(take=10))

    def test_a_moved_person_s_next_message_goes_where_they_were_moved(self):
        desk = {'name': 'DESK', 'label': 'Front desk'}
        one = [{'name': 'PUR', 'label': 'Purchase'}]
        two = one + [{'name': 'ACC', 'label': 'Accounts'}]
        land = rules.landing
        self.assertEqual(land(None, rules.NO_MATCH, [], None, desk, 'PUR'), (rules.LAND_ASSIGNED, 'PUR'))
        self.assertEqual(land(None, rules.MATCHED, two, None, desk, 'ACC'), (rules.LAND_ASSIGNED, 'ACC'))
        self.assertEqual(land(None, rules.MATCHED, one, None, desk, 'DESK'), (rules.LAND_ASSIGNED, 'DESK'))
        self.assertEqual(land(None, rules.MATCHED, one, None, desk, 'HR'), (rules.LAND_ONE, 'PUR'),
                         'a move to a room the routes no longer allow does not count')
        self.assertEqual(land('HR', rules.NO_MATCH, [], None, desk, 'PUR'), (rules.LAND_REPLY, 'HR'), 'a reply still wins')
        self.assertEqual(land(None, rules.NO_MATCH, [], None, desk, None), (rules.LAND_FRONT, 'DESK'))

    def test_a_press_counts_once_for_the_right_verified_account_in_time(self):
        good = {'found': True, 'own': True, 'same_message': True, 'place_ok': True, 'verified': True,
                'state': rules.ASKED, 'late': False}
        problem = lambda **v: rules.press_problem(**dict(good, **v))  # noqa: E731
        self.assertIsNone(problem())
        for forged in ('found', 'own', 'same_message', 'place_ok'):
            self.assertEqual(problem(**{forged: False}), 'consent_not_yours', forged)
        self.assertEqual(problem(verified=False), 'consent_not_verified')
        self.assertEqual(problem(state=rules.ANSWERED), 'consent_answered')
        self.assertEqual(problem(state=rules.ANSWERED, late=True), 'consent_answered')
        self.assertEqual(problem(late=True), 'consent_expired')
        for ended in (rules.EXPIRED, rules.UNDELIVERED, None, ''):
            self.assertEqual(problem(state=ended), 'consent_expired', ended)
        self.assertEqual(rules.consent_press('consent:oc00012:1'), ('oc00012', 1))
        for wrong in ('room:PUR', 'consent:', 'consent:x', 'consent:x:12', 'consent:x:-1', 'consent:a b:1', None):
            self.assertIsNone(rules.consent_press(wrong), wrong)

    def test_a_consent_has_two_to_four_short_different_answers_and_says_it_is_not_a_signature(self):
        self.assertEqual(rules.consent_options(('Yes', ' No ')), ['Yes', 'No'])
        for wrong in ((), ('Yes',), ('Yes', 'yes'), ('a', 'b', 'c', 'd', 'e'), ('Yes', ''), ('Yes', 'x' * 31),
                      ('Yes', 5), 'Yes,No', None):
            with self.assertRaises(rules.OutsideChatError, msg=wrong) as caught:
                rules.consent_options(wrong)
            self.assertEqual(caught.exception.code, 'consent_options_invalid')
        wording = rules.consent_wording('Purchase', ' Do you accept? ', 500)
        self.assertEqual(wording, 'Purchase: Do you accept?\n\n' + rules.CONSENT_NOTE)
        self.assertIn('not a signature', rules.CONSENT_NOTE)
        self.assertIn('not a signature', rules.CONSENT_SHOWN)
        self.assertLessEqual(len(rules.consent_wording('Purchase', 'x' * 380, 500)), 500)
        with self.assertRaises(rules.OutsideChatError):
            rules.consent_wording('Purchase', 'x' * 480, 500)
        buttons = rules.consent_keyboard('oc00012', ['Yes', 'No'])['inline_keyboard']
        self.assertEqual(buttons, [[{'text': 'Yes', 'callback_data': 'consent:oc00012:0'}],
                                   [{'text': 'No', 'callback_data': 'consent:oc00012:1'}]])
        self.assertLessEqual(len('consent:' + 'x' * 40 + ':3'), 64, 'Telegram keeps at most 64 bytes of button data')

    def test_a_sensitive_word_is_found_as_a_whole_word_in_any_case(self):
        words = rules.sensitive_words(rules.checked_words(None))
        self.assertIn('salary', words)
        for text in ('Your SALARY is ready', 'the bank\n account number', 'Send your Aadhaar.', 'OTP: 4455',
                     'salary'):
            self.assertIsNotNone(rules.sensitive_word(text, words), text)
        for text in ('The laptop is on its way', 'A bankable offer', 'Your order is ready', ''):
            self.assertIsNone(rules.sensitive_word(text, words), text)
        self.assertEqual(rules.web_link(' https://files.example.com/l/abc '), 'https://files.example.com/l/abc')
        for wrong in ('http://files.example.com/l/abc', 'https://a b', 'files.example.com', '', None,
                      'https://' + 'x' * 500):
            self.assertIsNone(rules.web_link(wrong), wrong)
        self.assertEqual(rules.mail_address(' orders@example.com '), MAIL)
        for wrong in ('orders', 'a@b', 'a b@example.com', 'a@example.com, b@example.com', None):
            self.assertIsNone(rules.mail_address(wrong), wrong)

    def test_the_days_and_the_words_are_checked_and_empty_means_the_default(self):
        self.assertEqual(rules.checked_days(None), 'Mon,Tue,Wed,Thu,Fri,Sat')
        self.assertEqual(rules.checked_days('sun, MON;tuesday'), 'Mon,Tue,Sun')
        self.assertEqual(rules.working_days('Mon,Sun'), {0, 6})
        for wrong in ('Someday', 'Mon,Funday', '1,2'):
            with self.assertRaises(ValueError, msg=wrong):
                rules.checked_days(wrong)
        self.assertEqual(rules.checked_words(' Tender Price,\nbank  account , tender price'), 'tender price, bank account')
        self.assertEqual(rules.checked_words('  '), ', '.join(rules.SENSITIVE_DEFAULT), 'the list cannot be emptied')
        for wrong in ('x', 'y' * 41, ','.join('word%d' % i for i in range(201))):
            with self.assertRaises(ValueError):
                rules.checked_words(wrong)
        values = rules.settings_from({'working_days': 'Funday', 'working_start_hour': 20, 'working_end_hour': 8})
        self.assertEqual((values['working_days'], values['working_start_hour'], values['working_end_hour']),
                         ('Mon,Tue,Wed,Thu,Fri,Sat', 9, 18), 'stored values that make no sense fall back to the defaults')

    def test_a_number_that_was_never_stored_is_its_default_and_a_stored_zero_stays(self):
        """Frappe's get_single_value answers 0 for a number without a row, and here 0 is a value of its own."""
        def read(doctype, key):
            value = SINGLES.get(doctype, {}).get(key)
            return int(value or 0) if key in rules.SETTING else value
        with unittest.mock.patch.object(fake.db, 'get_single_value', read):
            for stored, wanted in (
                    ({}, (9, 18, 10)),                              # a page that was never made
                    ({'delivery_tries': '5'}, (9, 18, 10)),         # settings that came with an update
                    ({'working_start_hour': '0', 'move_messages_max': '0'}, (0, 18, 0)),
                    ({'working_end_hour': '8'}, (0, 8, 10)),        # a saved end is kept, as before
                    ({'working_start_hour': '20', 'working_end_hour': '8'}, (9, 18, 10))):
                SINGLES[rules.SETTINGS_DOCTYPE] = stored
                values = service.settings()
                self.assertEqual((values['working_start_hour'], values['working_end_hour'], values['move_messages_max']),
                                 wanted, stored)

    def test_only_minutes_inside_working_hours_of_working_days_count(self):
        count = lambda a, b, days={0, 1, 2, 3, 4, 5}: rules.working_minutes(a, b, 9, 18, days)  # noqa: E731
        saturday = datetime(2026, 12, 5)
        at = lambda day, hour, minute=0: saturday + timedelta(days=day, hours=hour, minutes=minute)  # noqa: E731
        self.assertEqual(count(at(0, 10), at(0, 10, 31)), 31)
        self.assertEqual(count(at(0, 17, 50), at(0, 19)), 10, 'the evening does not count')
        self.assertEqual(count(at(0, 19), at(1, 23)), 0, 'a night and a Sunday')
        self.assertEqual(count(at(0, 17, 45), at(2, 9, 15)), 30, 'Saturday evening to Monday morning')
        self.assertEqual(count(at(0, 8), at(0, 20)), 9 * 60)
        self.assertEqual(count(at(1, 10), at(1, 12), {6}), 120, 'Sunday when the admin makes it a working day')
        self.assertEqual(count(at(0, 10), at(0, 9)), 0)
        self.assertEqual(rules.working_minutes(at(0, 10), at(0, 12), 18, 9, {5}), 0)

    def test_an_edit_or_a_deletion_counts_only_for_the_writer_inside_the_window(self):
        change = rules.change_problem
        self.assertIsNone(change(True, True, False, 15, 15))
        self.assertEqual(change(False, False, False, 0, 15), 'edit_nothing')
        self.assertEqual(change(True, False, False, 0, 15), 'edit_not_writer')
        self.assertEqual(change(True, True, True, 0, 15), 'edit_already_deleted')
        self.assertEqual(change(True, True, False, 15.1, 15), 'edit_window_passed')
        for code in ('edit_nothing', 'edit_not_writer', 'edit_already_deleted', 'edit_window_passed'):
            self.assertTrue(rules.CHANGE_REFUSED[code].format(minutes=15))

    def test_an_edit_and_a_removal_in_the_room_are_told_apart(self):
        who = '@asha.d:' + SERVER
        read = lambda event: rules.room_event(dict({'sender': who, 'event_id': '$9'}, **event), BOT)  # noqa: E731
        changed = read({'type': 'm.room.message', 'content': {
            'msgtype': 'm.text', 'body': '* On Tuesday', 'm.new_content': {'msgtype': 'm.text', 'body': 'On Tuesday'},
            'm.relates_to': {'rel_type': 'm.replace', 'event_id': '$1'}}})
        self.assertEqual((changed['how'], changed['root'], changed['text']), ('edit', '$1', 'On Tuesday'),
                         'the new text, not the fallback line with a star')
        for removal in ({'type': 'm.room.redaction', 'redacts': '$1', 'content': {}},
                        {'type': 'm.room.redaction', 'content': {'redacts': '$1'}}):   # older and newer rooms
            self.assertEqual((read(removal)['how'], read(removal)['root']), ('delete', '$1'))
        self.assertIsNone(read({'type': 'm.room.redaction', 'content': {}}))
        self.assertIsNone(rules.room_event({'type': 'm.room.redaction', 'redacts': '$1', 'sender': BOT, 'event_id': '$9'}, BOT))
        self.assertIsNone(read({'type': 'm.room.member', 'content': {'membership': 'join'}}))


# ---------- consent and approval by buttons ----------

class Consent(Second):
    def test_the_question_goes_out_with_buttons_and_the_exact_wording_sent_is_kept(self):
        self.supplier()
        consent, row = self.ask()
        sent = TG[0].sent(5001)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]['text'], 'Purchase: Do you accept purchase order PO-0001 as sent?\n\n' + rules.CONSENT_NOTE)
        self.assertEqual(consent['wording'], sent[0]['text'], 'the wording kept is not the wording sent')
        self.assertEqual(row['text'], sent[0]['text'])
        self.assertIn('It is not a signature', sent[0]['text'])
        self.assertEqual(sent[0]['reply_markup'], {'inline_keyboard': [
            [{'text': 'Yes', 'callback_data': 'consent:%s:0' % consent['name']}],
            [{'text': 'No', 'callback_data': 'consent:%s:1' % consent['name']}]]})
        self.assertEqual((consent['state'], consent['outsider'], consent['room'], consent['reference_doctype'],
                          consent['reference_name'], consent['asked_by'], consent['asked_at'], consent['expires_at'],
                          json.loads(consent['options']), consent.get('answer')),
                         (rules.ASKED, contact_of(5001)['name'], 'PUR', 'Purchase Order', 'PO-0001', ADMIN, NOW[0],
                          NOW[0] + timedelta(hours=72), ['Yes', 'No'], None))
        self.assertEqual((row['kind'], row['triggered_by'], row['reference_name'], row['delivery'], row['thread']),
                         (rules.KIND_CONSENT_ASKED, ADMIN, 'PO-0001', rules.DELIVERED, thread_of(5001, 'PUR')['name']))
        told = said('PUR', 5001)[-1]
        self.assertEqual(told, (BOT, 'Consent asked by the bot for %s about Purchase Order PO-0001: "%s"\n'
                                     'Delivered on Telegram.' % (ADMIN, sent[0]['text'])),
                         'the department\'s room is told what was asked and whose action asked it')
        self.assertNotIn(ADMIN, json.dumps(TG[0].calls), 'the outsider is shown who asked')
        self.assertEqual(MAILS, [])

    def test_a_press_stores_the_answer_the_time_the_account_and_the_wording_and_the_buttons_go(self):
        self.supplier()
        consent, row = self.ask(options=('I accept', 'I do not accept', 'Call me'))
        wording = consent['wording']
        TG[0].calls.clear()
        NOW[0] += timedelta(minutes=7)
        answer = hook(press(5001, 'consent:%s:0' % consent['name'], row['telegram_message_id']))
        self.assertEqual(answer, {'ok': True})
        consent = self.consent(consent['name'])
        self.assertEqual((consent['state'], consent['answer'], consent['answered_at'], consent['answered_account'],
                          consent['answered_number'], consent['wording']),
                         (rules.ANSWERED, 'I accept', NOW[0], '5001', '919876500001', wording))
        self.assertEqual(tg('answerCallbackQuery'), [{'callback_query_id': 'cb-7'}])
        self.assertEqual(tg('editMessageText'), [{
            'chat_id': 5001, 'message_id': int(row['telegram_message_id']), 'disable_web_page_preview': True,
            'text': wording + '\n\nYour answer: I accept. Kept as a record of your consent; it is not a signature.',
            'reply_markup': {'inline_keyboard': []}}], 'the buttons are gone and the choice is shown')
        self.assertEqual(TG[0].sent(5001), [], 'a new message instead of the edited one')
        pressed = TABLES[rules.MESSAGE][consent['answer_message']]
        self.assertEqual((pressed['direction'], pressed['kind'], pressed['reference_name'], pressed['room']),
                         ('In', rules.KIND_CONSENT_ANSWER, 'PO-0001', 'PUR'))
        self.assertEqual(said('PUR', 5001)[-1], (BOT, '[Consent answered with the button "I accept" about Purchase '
                                                      'Order PO-0001. A record of consent, not a signature.]'))

    def test_one_answer_only_a_second_press_changes_nothing(self):
        self.supplier()
        consent, row = self.ask()
        hook(press(5001, 'consent:%s:0' % consent['name'], row['telegram_message_id']))
        first = dict(self.consent(consent['name']))
        TG[0].calls.clear()
        NOW[0] += timedelta(minutes=3)
        for place in (1, 0):
            hook(press(5001, 'consent:%s:%d' % (consent['name'], place), row['telegram_message_id']))
        self.assertEqual(self.consent(consent['name']), first, 'a second press changed the recorded answer')
        self.assertEqual(tg('editMessageText'), [])
        self.assertEqual([p['text'] for p in TG[0].sent(5001)], [rules.PRESS_REFUSED['consent_answered']] * 2)
        self.assertEqual(len(log(kind=rules.KIND_CONSENT_ANSWER)), 1)
        self.assertEqual([r['text'] for r in log(kind=rules.KIND_CHOICE)],
                         ['[consent button refused: consent_answered]'] * 2, 'the refused presses are in the log too')

    def test_an_account_that_has_not_verified_its_number_cannot_answer_or_be_asked(self):
        self.supplier()
        consent, row = self.ask()
        TABLES[rules.CONTACT][contact_of(5001)['name']]['state'] = rules.UNKNOWN   # as if it had never shared a number
        TG[0].calls.clear()
        hook(press(5001, 'consent:%s:0' % consent['name'], row['telegram_message_id']))
        self.assertEqual((self.consent(consent['name'])['state'], self.consent(consent['name']).get('answer')),
                         (rules.ASKED, None))
        self.assertEqual(TG[0].sent(5001)[-1]['text'], rules.ASK_NUMBER)
        self.assertEqual(tg('editMessageText'), [])
        # Nobody verified a number of this supplier: there is no account to ask.
        self.refused('outsider_not_verified', lambda: service.ask_consent(*PO, 'Supplier', 'SUP-2', 'Do you accept?',
                                                                         room='PUR'))
        self.assertEqual(len(TABLES[rules.CONSENT]), 1)

    def test_a_consent_not_answered_in_time_is_marked_expired_and_cannot_be_answered_any_more(self):
        self.supplier()
        consent, row = self.ask()
        other, other_row = self.ask('And the delivery date of 12 January?')
        hook(press(5001, 'consent:%s:1' % other['name'], other_row['telegram_message_id']))
        TG[0].calls.clear()
        NOW[0] += timedelta(hours=72)
        self.assertEqual(service.expire_consents(), 0, 'ended before its time')
        NOW[0] += timedelta(minutes=1)
        self.assertEqual(service.expire_consents(), 1)
        run_jobs()
        ended = self.consent(consent['name'])
        self.assertEqual((ended['state'], ended.get('answer'), ended['closed_at']), (rules.EXPIRED, None, NOW[0]))
        self.assertEqual(self.consent(other['name'])['state'], rules.ANSWERED, 'an answered consent expired')
        self.assertEqual(tg('editMessageText'), [{
            'chat_id': 5001, 'message_id': int(row['telegram_message_id']), 'disable_web_page_preview': True,
            'text': consent['wording'] + '\n\n' + rules.CONSENT_EXPIRED_SHOWN, 'reply_markup': {'inline_keyboard': []}}])
        self.assertEqual(said('PUR', 5001)[-1],
                         (BOT, 'The consent request about Purchase Order PO-0001 ended without an answer.'))
        self.assertEqual(service.expire_consents(), 0, 'expired twice')
        # A press that still arrives (an old screen) records nothing.
        hook(press(5001, 'consent:%s:0' % consent['name'], row['telegram_message_id']))
        self.assertEqual(self.consent(consent['name']).get('answer'), None)
        self.assertEqual(TG[0].sent(5001)[-1]['text'], rules.PRESS_REFUSED['consent_expired'])

    def test_a_press_after_the_time_but_before_the_minute_s_run_expires_it_and_records_nothing(self):
        self.supplier()
        consent, row = self.ask()
        SINGLES[rules.SETTINGS_DOCTYPE] = {'consent_expiry_hours': 1}   # changed later: this consent keeps its 72 hours
        NOW[0] += timedelta(hours=72, seconds=1)
        hook(press(5001, 'consent:%s:0' % consent['name'], row['telegram_message_id']))
        ended = self.consent(consent['name'])
        self.assertEqual((ended['state'], ended.get('answer')), (rules.EXPIRED, None))
        self.assertEqual(len(tg('editMessageText')), 1)
        self.assertIn(rules.CONSENT_EXPIRED_SHOWN, tg('editMessageText')[0]['text'])

    def test_a_forged_press_records_nothing(self):
        self.supplier()
        verified(5003, '+919876500003')                    # another verified person (a customer)
        consent, row = self.ask()
        mine = 'consent:%s:0' % consent['name']
        sent_as = int(row['telegram_message_id'])
        # A call that does not come from Telegram.
        self.assertEqual(hook(press(5001, mine, sent_as), secret='wrong-' + 'q' * 40), {'ok': False, 'code': 'not_permitted'})
        theirs = int(TG[0].sent(5003)[-1] and log(direction='Out', outsider=contact_of(5003)['name'])[-1]['telegram_message_id'])
        forged = (press(5003, mine, sent_as),          # another person presses, naming the message it was sent in
                  press(5003, mine, theirs),           # another person, on a message of their own chat
                  press(5001, mine, sent_as + 500),    # the right person, but not on the consent's message
                  press(5001, 'consent:%s:7' % consent['name'], sent_as),    # an answer that was never offered
                  press(5001, 'consent:%s:2' % consent['name'], sent_as),
                  press(5001, 'consent:nosuchone:0', sent_as))
        for payload in forged:
            sender = payload['callback_query']['from']['id']
            hook(payload)
            self.assertEqual(TG[0].sent(sender)[-1]['text'], rules.PRESS_REFUSED['consent_not_yours'], payload)
        self.assertEqual((self.consent(consent['name'])['state'], self.consent(consent['name']).get('answer')),
                         (rules.ASKED, None), 'a forged press was recorded as an answer')
        self.assertEqual(tg('editMessageText'), [])
        self.assertEqual(log(kind=rules.KIND_CONSENT_ANSWER), [])
        # The right press still counts afterwards.
        hook(press(5001, mine, sent_as))
        self.assertEqual(self.consent(consent['name'])['answer'], 'Yes')

    def test_a_consent_is_written_only_by_the_service_fixed_once_closed_and_never_deleted(self):
        self.supplier()
        consent, row = self.ask()
        name = consent['name']
        doc = fake.get_doc(rules.CONSENT, name)
        doc.answer = 'Yes'
        self.refused('service_only', doc.save, fake.PermissionError)
        self.refused('service_only', lambda: fake.get_doc({'doctype': rules.CONSENT, 'answer': 'Yes'}).insert(),
                     fake.PermissionError)
        self.refused('kept_record', fake.get_doc(rules.CONSENT, name).delete, fake.PermissionError)
        for field, value in (('wording', 'Purchase: Do you accept everything?'), ('options', '["Yes"]'),
                             ('outsider', 'someone-else'), ('reference_name', 'PO-0002'), ('expires_at', NOW[0])):
            doc = fake.get_doc(rules.CONSENT, name)
            doc.set(field, value)
            doc.flags.outside_chat_service = True
            self.refused('consent_closed', doc.save, fake.PermissionError)
        hook(press(5001, 'consent:%s:1' % name, row['telegram_message_id']))
        for field, value in (('answer', 'Yes'), ('state', rules.ASKED), ('answered_at', NOW[0] + timedelta(days=1)),
                             ('answered_account', '5003'), ('wording', 'x')):
            doc = fake.get_doc(rules.CONSENT, name)
            doc.set(field, value)
            doc.flags.outside_chat_service = True
            self.refused('consent_closed', doc.save, fake.PermissionError)
        self.assertEqual(self.consent(name)['answer'], 'No')
        definition = json.loads((MODULE / 'doctype/outside_chat_consent/outside_chat_consent.json').read_text('utf-8'))
        self.assertEqual(definition['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1}])
        fields = [f for f in definition['fields'] if f['fieldtype'] not in ('Section Break', 'Column Break')]
        for field in fields:
            self.assertEqual(field.get('read_only'), 1, field['fieldname'])
        self.assertEqual(sorted(f['fieldname'] for f in fields),
                         sorted(rules.CONSENT_FIXED_FIELDS + rules.CONSENT_ONCE_FIELDS + ('state',)))
        self.assertEqual(next(f for f in fields if f['fieldname'] == 'state')['options'].split('\n'),
                         list(rules.CONSENT_STATES))
        self.assertIn('not a signature', definition['description'])

    def test_a_question_telegram_does_not_deliver_is_closed_as_not_delivered_and_mailed(self):
        self.supplier()
        TG[0].fail = 'blocked'
        consent, row = self.ask()
        self.assertEqual((consent['state'], row['delivery'], row['failure'], row['fallback']),
                         (rules.UNDELIVERED, rules.FAILED, 'telegram_blocked', rules.MAIL_SENT))
        self.assertEqual([m['to'] for m in MAILS], [[MAIL]])
        self.assertIn('can be answered only in our Telegram bot', MAILS[0]['message'])
        self.assertIn('https://t.me/' + BOT_NAME, MAILS[0]['message'])
        self.assertIn('Not delivered on Telegram (the person has blocked or not started the bot). Sent by mail instead.',
                      said('PUR', 5001)[-1][1])
        TG[0].fail = None
        self.assertEqual(service.expire_consents(), 0)
        self.assertEqual(tg('editMessageText'), [], 'a message that never arrived was edited')

    def test_a_question_with_a_sensitive_word_or_wrong_answers_is_refused(self):
        self.supplier()
        ask = lambda question, **more: service.ask_consent(*PO, 'Supplier', 'SUP-1', question, room='PUR', **more)  # noqa: E731
        self.refused('sensitive_text', lambda: ask('Do you confirm your bank account 1234?'))
        self.refused('consent_options_invalid', lambda: ask('Do you accept?', options=('Yes',)))
        self.refused('text_empty', lambda: ask('  '))
        self.refused('room_unknown', lambda: service.ask_consent(*PO, 'Supplier', 'SUP-1', 'Do you accept?', room='DESK'))
        self.refused('record_needed', lambda: service.ask_consent('Purchase Order', 'PO-9999', 'Supplier', 'SUP-1',
                                                                  'Do you accept?', room='PUR'))
        self.assertEqual(TABLES[rules.CONSENT], {})
        self.assertEqual(TG[0].calls, [])


# ---------- moving a thread; the front desk assigning a department ----------

class Moves(Second):
    def test_the_front_desk_assigns_a_department_and_nothing_goes_along_unless_asked(self):
        self.stranger()
        old = thread_of(5010, 'DESK')
        NOW[0] += timedelta(minutes=4)
        command = write('DESK', 'fay.r', '!move Purchase', 5010)
        self.assertEqual([p['text'] for p in TG[0].sent(5010)],
                         ['Your conversation with Front desk has been passed on to Purchase. Purchase will answer you here.'])
        for hidden in ('fay', 'Fay', FAY, '!move'):
            self.assertNotIn(hidden, json.dumps(TG[0].calls), 'the outsider is shown who moved them, or the command')
        old = TABLES[rules.THREAD][old['name']]
        new = thread_of(5010, 'PUR')
        self.assertEqual((old['state'], old['moved_to'], old['moved_by'], old['moved_at'], old['waiting_since']),
                         (rules.MOVED, new['name'], FAY, NOW[0], None), 'who, when, from and to are on the thread')
        moved = log(kind=rules.KIND_MOVED)
        self.assertEqual([(r['direction'], r['written_by'], r['room'], r['thread'], r['matrix_event_id'], r['at'])
                          for r in moved], [('Out', FAY, 'PUR', new['name'], command, NOW[0])])
        self.assertEqual(said('DESK', 5010)[-1], (BOT, 'Moved to Purchase by %s. This thread is closed here: what is '
                                                       'typed in it is no longer sent to the outsider.' % FAY))
        there = [text for _, text in said('PUR', 5010)]
        self.assertEqual(there[0], 'Ravi · +919876509999 · no supplier or customer has this number')
        self.assertEqual(there[1:], ['Moved here by %s. The outsider was told: "%s"\nDelivered on Telegram.'
                                     % (FAY, TG[0].sent(5010)[0]['text'])])
        self.assertNotIn('I want to become a supplier', json.dumps(there), 'a message went along that nobody selected')
        self.assertEqual(new['waiting_since'], thread_of(5010, 'DESK')['opened_at'], 'the person still waits for an answer')

    def test_the_outsider_s_next_message_goes_to_the_new_room(self):
        self.stranger()
        write('DESK', 'fay.r', '!move Purchase', 5010)
        before = len(said('DESK'))
        hook(message(5010, 'Here are my company details'))
        self.assertEqual(said('PUR', 5010)[-1], (BOT, 'Here are my company details'))
        self.assertEqual(len(said('DESK')), before, 'the next message went back to the front desk')
        self.assertEqual(log(direction='In', text='Here are my company details')[0]['room'], 'PUR')
        # A reply to something the front desk wrote earlier does not reopen the closed thread either.
        earlier = next(r for r in log(direction='Out', outsider=contact_of(5010)['name'], room='DESK')
                       if r['telegram_message_id'])
        hook(message(5010, 'Answering the front desk', reply_to=int(earlier['telegram_message_id'])))
        self.assertEqual(said('PUR', 5010)[-1], (BOT, 'Answering the front desk'))
        self.assertEqual(thread_of(5010, 'DESK')['state'], rules.MOVED)
        # Once the business system knows the number, its records decide again.
        TABLES['Customer']['CUS-9'] = {'name': 'CUS-9', 'mobile_no': '+91 98765 09999', 'disabled': 0}
        hook(message(5010, 'I am a customer now'))
        self.assertEqual(said('ACC', 5010)[-1], (BOT, 'I am a customer now'))
        self.assertIsNone(contact_of(5010).get('assigned_room'))

    def test_a_person_who_is_not_a_member_of_the_room_cannot_move_a_thread(self):
        self.stranger()
        thread = thread_of(5010, 'DESK')
        CHAT[0].room(room_id('DESK'))['members']['@ben.k:' + SERVER] = 'join'   # in the room, but not on its list
        ALERTS.clear()
        write('DESK', 'ben.k', '!move Accounts', 5010)
        self.assertEqual(said('DESK', 5010)[-1], (BOT, rules.NOT_A_MEMBER))
        self.assertIn(('intruder-desk', 'critical'), [(a[1], a[2]) for a in ALERTS])
        for mover in (BEN, SAM, ADMIN, 'nobody@example.com', None):   # another room's member, project staff, the admin
            with self.assertRaises(rules.OutsideChatError, msg=mover) as caught:
                service.move_thread(thread['name'], 'Purchase', mover)
            self.assertEqual(caught.exception.code, 'move_not_member')
        self.assertEqual(thread_of(5010, 'DESK')['state'], rules.OPEN)
        self.assertIsNone(thread_of(5010, 'PUR'))
        self.assertEqual(TG[0].calls, [])
        self.assertEqual(log(kind=rules.KIND_MOVED), [])

    def test_a_known_contact_is_moved_only_where_their_kind_may_go(self):
        self.supplier()                                   # a supplier: the routes allow Purchase only
        for target in ('Accounts', 'HR', 'acc'):
            write('PUR', 'asha.d', '!move ' + target, 5001)
            self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.MOVE_REFUSED['move_not_allowed'].format(rooms='Front desk')),
                             target)
        write('PUR', 'asha.d', '!move Stores', 5001)
        self.assertEqual(said('PUR', 5001)[-1],
                         (BOT, rules.MOVE_REFUSED['move_unknown_room'].format(rooms='Accounts, Front desk, HR')))
        write('PUR', 'asha.d', '!move Purchase', 5001)
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.MOVE_REFUSED['move_same_room']))
        write('PUR', 'asha.d', '!mvoe Accounts', 5001)
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.COMMAND_UNKNOWN))
        write('PUR', 'asha.d', '!move Front desk +11', 5001)
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.MOVE_REFUSED['move_count_invalid'].format(limit=10)))
        self.assertEqual(TG[0].calls, [], 'a command, or a refused move, reached the outsider')
        self.assertEqual(thread_of(5001, 'PUR')['state'], rules.OPEN)
        self.assertEqual(log(kind=rules.KIND_MOVED), [])
        # Anyone may be sent to the front desk; and the admin's route opens another department.
        write('PUR', 'asha.d', '!move front desk', 5001)
        self.assertEqual(thread_of(5001, 'PUR')['state'], rules.MOVED)
        self.assertEqual(TG[0].sent(5001)[-1]['text'],
                         'Your conversation with Purchase has been passed on to Front desk. Front desk will answer you here.')
        by_hand({'doctype': rules.ROUTE, 'contact_type': 'Supplier', 'room': 'HR'})
        write('DESK', 'fay.r', '!move HR', 5001)
        self.assertEqual(thread_of(5001, 'HR')['state'], rules.OPEN)

    def test_only_the_messages_the_mover_asks_for_go_along_as_copies(self):
        verified(5004, '+919876500004')                    # a supplier and a customer: the menu
        hook(base.press(5004, 'room:ACC'))
        for text in ('First: about March', 'Second: the invoice number is 77', 'Third: please pass this on'):
            hook(message(5004, text))
        write('ACC', 'ben.k', 'This is for Purchase.', 5004)
        TG[0].calls.clear()
        write('ACC', 'ben.k', '!move Purchase +2', 5004)
        there = [text for _, text in said('PUR', 5004)]
        self.assertEqual(there[1:3], ['[Passed on from Accounts] Second: the invoice number is 77',
                                      '[Passed on from Accounts] Third: please pass this on'])
        self.assertNotIn('First: about March', json.dumps(there), 'more went along than the mover asked for')
        self.assertNotIn('This is for Purchase.', json.dumps(there), 'the old department\'s own answer went along')
        copies = log(direction='In', kind=rules.KIND_MOVED)
        originals = [log(direction='In', text=text)[0] for text in ('Second: the invoice number is 77',
                                                                     'Third: please pass this on')]
        self.assertEqual([(r['replaces'], r['room'], r['written_by']) for r in copies],
                         [(o['name'], 'PUR', BEN) for o in originals], 'a copy names the message it copies and who took it')
        self.assertEqual({o['room'] for o in originals}, {'ACC'}, 'the first rows stay where they were said')
        self.assertEqual(len(TG[0].sent(5004)), 1, 'the copies were sent to the outsider')

    def test_a_thread_moved_away_is_closed_in_the_old_room_and_used_again_when_the_person_comes_back(self):
        verified(5004, '+919876500004')
        hook(base.press(5004, 'room:ACC'))
        hook(message(5004, 'About March'))
        write('ACC', 'ben.k', '!move Purchase', 5004)
        TG[0].calls.clear()
        write('ACC', 'ben.k', 'One more thing for you', 5004)
        self.assertEqual(said('ACC', 5004)[-1], (BOT, rules.THREAD_CLOSED))
        write('ACC', 'ben.k', '!move Purchase', 5004)
        self.assertEqual(said('ACC', 5004)[-1], (BOT, rules.MOVE_REFUSED['move_thread_closed']))
        self.assertEqual(TG[0].calls, [], 'something typed in a closed thread reached the outsider')
        old = thread_of(5004, 'ACC')['name']
        write('PUR', 'asha.d', '!move Accounts', 5004)
        back = thread_of(5004, 'ACC')
        self.assertEqual((back['name'], back['state'], back['moved_to']), (old, rules.OPEN, None),
                         'one permanent thread per outsider and department')
        self.assertEqual(thread_of(5004, 'PUR')['state'], rules.MOVED)
        self.assertEqual(len([t for t in TABLES[rules.THREAD].values() if t['outsider'] == contact_of(5004)['name']]), 2)
        hook(message(5004, 'Back with Accounts'))
        self.assertEqual(said('ACC', 5004)[-1], (BOT, 'Back with Accounts'))
        # The person's own choice from the menu replaces a member's move.
        hook(message(5004, '/department'))
        hook(base.press(5004, 'room:PUR'))
        hook(message(5004, 'I chose Purchase myself'))
        self.assertEqual(said('PUR', 5004)[-1], (BOT, 'I chose Purchase myself'))


# ---------- a message about a record, from the business system ----------

class Notify(Second):
    def test_a_verified_outsider_gets_it_through_the_bot_and_the_room_is_told_what_and_for_whom(self):
        self.supplier()
        answer = self.notify()
        self.assertEqual((answer['ok'], answer['channel']), (True, 'telegram'))
        self.assertEqual(TG[0].sent(5001), [{'chat_id': 5001, 'disable_web_page_preview': True,
                                             'text': 'Purchase: Your order PO-0001 is ready for dispatch.'}])
        row = TABLES[rules.MESSAGE][answer['message']]
        self.assertEqual((row['kind'], row['direction'], row['room'], row['thread'], row['triggered_by'],
                          row['reference_doctype'], row['reference_name'], row['delivery'], row['room_copy'],
                          row.get('fallback'), row['mail_to']),
                         (rules.KIND_ALERT, 'Out', 'PUR', thread_of(5001, 'PUR')['name'], ADMIN, 'Purchase Order',
                          'PO-0001', rules.DELIVERED, rules.COPY_POSTED, None, MAIL))
        self.assertEqual(said('PUR', 5001)[-1],
                         (BOT, 'Sent by the bot for %s about Purchase Order PO-0001: "Purchase: Your order PO-0001 is '
                               'ready for dispatch."\nDelivered on Telegram.' % ADMIN))
        self.assertEqual(MAILS, [], 'mail was sent although Telegram delivered it')
        self.assertNotIn(ADMIN, json.dumps(TG[0].calls))
        before = len(said('PUR'))
        service.heal()
        service.heal()
        self.assertEqual(len(said('PUR')), before, 'the room was told twice')
        # The department is named by its department too; an answer with "reply" comes back to it.
        service.notify_outsider(*PO, 'Supplier', 'SUP-1', 'Thank you.', department=base.HR_DEPT, triggered_by=ADMIN)
        run_jobs()
        hook(message(5001, 'You are welcome', reply_to=int(log(text='HR: Thank you.')[0]['telegram_message_id'])))
        self.assertEqual(said('HR', 5001)[-1], (BOT, 'You are welcome'))

    def test_someone_who_has_not_started_the_bot_gets_a_mail_with_the_bot_s_link(self):
        TABLES['Supplier']['SUP-2']['email_id'] = 'sales@example.com'
        answer = self.notify(party='SUP-2')
        self.assertEqual((answer['channel'], answer['reason']), ('mail', 'not_started'))
        self.assertEqual(TG[0].calls, [], 'the bot cannot write to someone who has not started it')
        self.assertEqual([(m['to'], m['subject']) for m in MAILS], [(['sales@example.com'], 'A message from Purchase')])
        self.assertIn('Purchase: Your order PO-0001 is ready for dispatch.', MAILS[0]['message'])
        self.assertIn('https://t.me/' + BOT_NAME, MAILS[0]['message'])
        row = TABLES[rules.MESSAGE][answer['message']]
        self.assertEqual((row['delivery'], row['failure'], row['fallback'], row.get('outsider'), row['room']),
                         (rules.FAILED, 'not_started', rules.MAIL_SENT, None, 'PUR'), 'kept as not delivered on Telegram')
        self.assertEqual(said('PUR')[-1],
                         (BOT, 'Sent by the bot for %s about Purchase Order PO-0001: "Purchase: Your order PO-0001 is '
                               'ready for dispatch."\nNot delivered on Telegram (the person has not verified a number '
                               'with the bot). Sent by mail instead.' % ADMIN))
        # A number that is known but whose owner never shared it with the bot counts the same.
        hook(message(5002, '/start'))
        TG[0].calls.clear()
        self.assertEqual(self.notify(party='SUP-2')['channel'], 'mail')
        self.assertEqual(TG[0].calls, [])
        # Without a mail address on the record the room is told to reach the person another way.
        TABLES['Supplier']['SUP-2']['email_id'] = 'not an address'
        answer = self.notify(party='SUP-2')
        self.assertEqual((answer['channel'], TABLES[rules.MESSAGE][answer['message']]['fallback']), ('none', rules.MAIL_NONE))
        self.assertIn('the record has no mail address', said('PUR')[-1][1])
        self.assertEqual(len(MAILS), 2)
        self.assertEqual(self.notify(party='SUP-2', email='owner@example.com')['channel'], 'mail')
        self.assertEqual(MAILS[-1]['to'], ['owner@example.com'])

    def test_a_blocked_bot_falls_back_to_mail_at_once_and_an_unreachable_telegram_after_the_tries(self):
        self.supplier()
        TG[0].fail = 'blocked'
        answer = self.notify()
        row = TABLES[rules.MESSAGE][answer['message']]
        self.assertEqual((row['delivery'], row['failure'], row['tries'], row['fallback']),
                         (rules.FAILED, 'telegram_blocked', 1, rules.MAIL_SENT))
        self.assertEqual([m['to'] for m in MAILS], [[MAIL]])
        self.assertIn('Not delivered on Telegram (the person has blocked or not started the bot). Sent by mail instead.',
                      said('PUR', 5001)[-1][1])
        MAILS.clear()
        for fail in ('down', 'error'):                     # Telegram answers 502; the connection fails
            TG[0].fail = fail
            answer = self.notify('Second notice about PO-0001.')
            for tries in range(2, 6):
                self.assertEqual(MAILS, [], 'mailed before the tries were used up')
                self.assertEqual(TABLES[rules.MESSAGE][answer['message']]['delivery'], rules.WAITING)
                minute()
                minute()    # both jobs, and again in the same minute: one try
                base.next_minute()
                service.heal()
            row = TABLES[rules.MESSAGE][answer['message']]
            self.assertEqual((row['delivery'], row['failure'], row['tries'], row['fallback']),
                             (rules.FAILED, 'telegram_unreachable', 5, rules.MAIL_SENT), fail)
            self.assertEqual(len(MAILS), 1)
            self.assertIn('Second notice about PO-0001.', MAILS[0]['message'])
            self.assertIn('Not delivered on Telegram (Telegram could not be reached). Sent by mail instead.',
                          said('PUR', 5001)[-1][1])
            service.heal()
            self.assertEqual(len(MAILS), 1, 'mailed twice')
            MAILS.clear()
        # Telegram comes back in time: no mail.
        TG[0].fail = 'down'
        answer = self.notify('Third notice.')
        TG[0].fail = None
        service.heal()
        self.assertEqual((TABLES[rules.MESSAGE][answer['message']]['delivery'], MAILS), (rules.DELIVERED, []))

    def waiting(self, *people):
        """One message to each of these people waits, and none was tried."""
        names = []
        for who in people:
            contact = fake.get_doc(rules.CONTACT, contact_of(who)['name'])
            names.append(service.send_text(contact, f'Purchase: for {who}', room='PUR', kind=rules.KIND_ALERT).name)
        base.JOBS.clear()
        TG[0].calls.clear()
        return names

    def people(self):
        who = (5001, 5010, 5011, 5012)
        self.supplier()
        for each in who[1:]:
            hook(message(each, '/start'))
        return who

    def test_one_person_telegram_is_silent_about_keeps_nobody_back(self):
        who = self.people()
        names = self.waiting(who[0], *who)
        TG[0].silent = {who[0]}
        service.flush()
        rows = [TABLES[rules.MESSAGE][name] for name in names]
        self.assertEqual([r['delivery'] for r in rows], [rules.WAITING] * 2 + [rules.DELIVERED] * 3)
        self.assertEqual([r['tries'] for r in rows], [1] * 5)
        self.assertEqual(len(TG[0].sent(who[0])), 1, 'the silence was waited for once')

    def test_a_silent_telegram_costs_two_waits_a_minute_and_every_message_ends_in_its_minutes(self):
        names = self.waiting(*self.people())
        TG[0].fail, asked = 'silent', []
        for minutes in range(1, 6):
            TG[0].calls.clear()
            service.heal()
            service.heal()
            service.flush(contact_of(5012)['name'])     # as after each message that comes in
            self.assertEqual(len(TG[0].calls), 2)
            asked += [payload['chat_id'] for _, payload in TG[0].calls]
            rows = [TABLES[rules.MESSAGE][name] for name in names]
            self.assertEqual([r['tries'] for r in rows], [minutes] * 4)
            self.assertEqual({r['delivery'] for r in rows}, {rules.FAILED if minutes == 5 else rules.WAITING})
            base.next_minute()
        self.assertEqual(set(asked[:4]), {5001, 5010, 5011, 5012}, 'each has a real try of its own')

    def test_two_silent_people_in_front_keep_the_reachable_ones_back_for_a_minute_only(self):
        who = self.people()
        names = self.waiting(*who)
        TG[0].silent = set(who[:2])
        for minute_ in range(6):
            service.heal()
            service.heal()
            if minute_ == 1:
                self.assertEqual([TABLES[rules.MESSAGE][n]['delivery'] for n in names], [rules.WAITING] * 2 + [rules.DELIVERED] * 2)
            base.next_minute()
        self.assertEqual([TABLES[rules.MESSAGE][n]['delivery'] for n in names], [rules.FAILED] * 2 + [rules.DELIVERED] * 2)
        self.assertEqual([p['chat_id'] for p in TG[0].sent()].count(who[2]), 1)

    def test_no_message_fails_without_a_real_try_of_its_own(self):
        """One try allowed, and twelve people: whoever was not asked goes on waiting; the end comes for all, two a minute."""
        SINGLES[rules.SETTINGS_DOCTYPE] = {'delivery_tries': 1}
        self.supplier()
        who = [5001] + list(range(5020, 5031))
        for each in who[1:]:
            hook(message(each, '/start'))
        names, asked = self.waiting(*who), set()
        TG[0].fail = 'silent'
        for minutes in range(1, 7):
            TG[0].calls.clear()
            service.heal()
            asked |= {p['chat_id'] for p in TG[0].sent()}
            self.assertEqual({w for w, n in zip(who, names) if TABLES[rules.MESSAGE][n]['delivery'] == rules.FAILED}, asked)
            self.assertEqual(len(asked), 2 * minutes)
            base.next_minute()

    def test_what_the_members_could_not_be_told_is_said_later_once(self):
        self.supplier()
        self.stranger()
        sent = write('PUR', 'asha.d', 'On Monday.', 5001)
        row = log(direction='Out', text='Purchase: On Monday.')[0]
        words = 'Not delivered on Telegram (the person has blocked or not started the bot). The outsider has not received this message.'
        for silent in ({'all'}, None):
            text = 'On Tuesday.' if silent else 'On Wednesday.'
            CHAT[0].say(room_id('PUR'), '@asha.d:' + SERVER, rules.thread_content(text, thread_of(5001, 'PUR')['root_event']))
            TG[0].fail = 'blocked'
            with base.mock.patch.object(service, 'flush', lambda *a, **k: 0):
                rooms.pull()
            CHAT[0].silent, CHAT[0].down = silent or set(), not silent        # no answer; or an answer that refuses
            before = [t for _, t in said('PUR', 5001)].count(words)
            service.flush()
            failed = log(direction='Out', text='Purchase: ' + text)[0]
            self.assertEqual((failed['delivery'], failed['room_copy']), (rules.FAILED, rules.COPY_WAITING))
            CHAT[0].silent, CHAT[0].down = set(), False
            for _ in range(3):
                base.next_minute()
                service.flush()
            self.assertEqual(TABLES[rules.MESSAGE][failed['name']]['room_copy'], rules.COPY_POSTED)
            self.assertEqual([t for _, t in said('PUR', 5001)].count(words), before + 1)
        # Two other rooms were silent in the run in which a removal reached the outsider: said later too.
        TG[0].fail = None
        remove_ = lambda silence: service._notice(silence, fake.get_doc(rules.MESSAGE, row['name']))  # noqa: E731
        silence = service.Silence()
        silence.note(service.CHAT, 'ACC', False)
        silence.note(service.CHAT, 'HR', False)
        TABLES[rules.MESSAGE][row['name']]['kind'] = rules.KIND_DELETED
        remove_(silence)
        self.assertNotIn(rules.DELETED_DONE, [t for _, t in said('PUR', 5001)])
        service.flush()
        service.flush()
        self.assertEqual([t for _, t in said('PUR', 5001)].count(rules.DELETED_DONE), 1)
        self.assertTrue(sent)

    def test_a_silent_chat_server_is_waited_for_twice_at_most_whatever_there_is_to_say(self):
        """Messages into rooms, the bot's words about failed ones, and the copies for the rooms, in one run."""
        self.supplier()
        self.stranger()
        CHAT[0].silent = {'all'}
        for number in range(3):
            hook(message(5001, f'Question {number}'))
            hook(message(5010, f'Another {number}'))
        self.waiting(5001, 5001, 5010)
        TG[0].fail = 'blocked'
        base.next_minute()
        for _ in range(3):
            CHAT[0].waits.clear()
            service.flush()
            self.assertLessEqual(len(CHAT[0].waits), service.SILENT_AFTER)
            self.assertTrue(CHAT[0].waits)
            base.next_minute()
        CHAT[0].silent = set()
        service.flush()
        self.assertEqual({r['delivery'] for r in log(direction='In')} & {rules.WAITING, rules.FAILED}, set())

    def test_a_run_that_took_too_long_stops_and_no_message_pays_for_it(self):
        names = self.waiting(*self.people())
        TG[0].fail = 'late'
        LOGGED.clear()
        with self.assertRaises(base.TooLong):
            service.flush()
        self.assertEqual(len(TG[0].calls), 1)
        self.assertEqual([(TABLES[rules.MESSAGE][n]['delivery'], int(TABLES[rules.MESSAGE][n].get('tries') or 0)) for n in names], [(rules.WAITING, 0)] * 4)
        self.assertEqual(LOGGED, [])
        TG[0].calls.clear()
        with self.assertRaises(base.TooLong):
            service.flush()
        self.assertEqual([p['chat_id'] for p in TG[0].sent()], [5010], 'the next run begins after the one the time ran out at')
        TG[0].fail = None
        service.flush()
        self.assertEqual({TABLES[rules.MESSAGE][n]['delivery'] for n in names}, {rules.DELIVERED})

    def test_a_bot_that_is_not_set_up_and_a_mail_that_fails_lose_nothing_and_log_no_text(self):
        self.supplier()
        fake.conf['cloud_outside_chat'] = {'webhook_secret': SECRET}      # no token: the bot is not set up
        answer = self.notify()
        for _ in range(5):
            base.next_minute()
            service.heal()
        row = TABLES[rules.MESSAGE][answer['message']]
        self.assertEqual((row['delivery'], row['failure'], row['fallback']), (rules.FAILED, 'not_configured', rules.MAIL_SENT))
        self.assertNotIn('t.me', MAILS[0]['message'], 'a bot link without a bot')
        LOGGED.clear()
        MAIL_FAILS.append(1)
        answer = self.notify('A fourth notice about PO-0001.', party='SUP-2', email='sales@example.com')
        row = TABLES[rules.MESSAGE][answer['message']]
        self.assertEqual((answer['channel'], row['fallback']), ('none', rules.MAIL_FAILED))
        self.assertEqual(LOGGED, [((), {'title': 'Outside chat: a fallback mail was not sent', 'message': 'RuntimeError'})])
        self.assertIn('the mail could not be sent', said('PUR')[-1][1])

    def test_a_sensitive_word_is_never_sent_in_a_bot_message_only_a_link_is(self):
        self.supplier()
        for text in ('Your salary for November is 52,000.', 'Send us your BANK   ACCOUNT details', 'Aadhaar 1234 5678'):
            self.refused('sensitive_text', lambda t=text: self.notify(t))
        self.assertEqual((TG[0].calls, MAILS, log(kind=rules.KIND_ALERT)), ([], [], []))
        link = 'https://files.example.com/l/Zx81'
        answer = self.notify('Your salary for November is 52,000.', link=link)
        self.assertEqual(answer['link_only'], True)
        self.assertEqual(TG[0].sent(5001), [{'chat_id': 5001, 'disable_web_page_preview': True, 'text':
                                             'Purchase: We have a message for you. For your safety it is not sent here. '
                                             'Open it on our secure page: ' + link}])
        # Mail is no safer: when Telegram does not deliver it, the mail carries the link only, too.
        TG[0].fail = 'blocked'
        self.notify('Your salary for December is 53,000.', link=link)
        self.assertEqual(len(MAILS), 1)
        for where, text in (('Telegram', json.dumps(TG[0].calls)), ('a mail', json.dumps(MAILS)),
                            ('the records, logs and rooms', everything_written())):
            for word in ('salary', '52,000', '53,000'):
                self.assertNotIn(word, text, f'the sensitive text reached {where}')
        # An ordinary text may carry a link; a link that is not https is refused.
        TG[0].fail = None
        self.notify('The laptop order is on its way.', link=link)
        self.assertEqual(TG[0].sent(5001)[-1]['text'], 'Purchase: The laptop order is on its way.\n' + link)
        self.refused('link_invalid', lambda: self.notify('Open this.', link='http://files.example.com/x'))
        # The list is the admin's.
        doc = fake.get_doc({'doctype': rules.SETTINGS_DOCTYPE, 'sensitive_words': 'Tender Price, bid amount'}).insert()
        SINGLES[rules.SETTINGS_DOCTYPE] = {'sensitive_words': doc.sensitive_words}
        self.refused('sensitive_text', lambda: self.notify('Your tender price was accepted.'))
        self.assertEqual(self.notify('Your salary slip is ready.')['channel'], 'telegram')

    def test_several_verified_accounts_of_one_supplier_are_not_guessed_between(self):
        TABLES['Contact Phone']['p2b'] = {'name': 'p2b', 'parent': 'C-2', 'parenttype': 'Contact', 'phone': '9876500012'}
        TABLES['Supplier']['SUP-2']['email_id'] = 'sales@example.com'
        verified(5002, '+919876500002')
        verified(5012, '+919876500012')
        TG[0].calls.clear()
        answer = self.notify(party='SUP-2')
        self.assertEqual((answer['channel'], answer['reason']), ('mail', 'several_accounts'))
        self.assertEqual(TG[0].calls, [])
        self.assertIn('several Telegram accounts are verified for this record', said('PUR')[-1][1])
        answer = self.notify(party='SUP-2', number='98765 00012')
        self.assertEqual(answer['channel'], 'telegram')
        self.assertEqual({p['chat_id'] for p in TG[0].sent()}, {5012})

    def test_a_member_sends_one_from_a_record_in_the_desk_and_nobody_else_can(self):
        self.supplier()
        send = lambda **v: api.send_from_record(**dict({  # noqa: E731
            'reference_doctype': 'Purchase Order', 'reference_name': 'PO-0001', 'party_type': 'Supplier',
            'party': 'SUP-1', 'text': 'Please confirm the delivery address.', 'room': 'PUR'}, **v))
        for outsider in ('Guest', BEN, SAM, ADMIN, FAY):   # no login, another room's member, project staff, the admin
            fake.session.user = outsider
            self.refused('not_a_member', send, fake.PermissionError)
        fake.session.user = ASHA
        self.refused('record_not_permitted', lambda: send(reference_name='SECRET-1'), fake.PermissionError)
        self.refused('record_needed', lambda: send(reference_name='PO-9999'))
        self.refused('not_a_member', lambda: send(room='NOWHERE'), fake.PermissionError)
        fake.session.user = FAY                            # a member of the front desk: it sends nothing by itself
        self.refused('room_unknown', lambda: send(room='DESK'))
        fake.session.user = ASHA
        self.refused('party_unknown', lambda: send(party='SUP-6'))          # a disabled supplier
        self.refused('party_unknown', lambda: send(party_type='Employee', party='EMP-1'))
        self.refused('sensitive_text', lambda: send(text='Your password is hunter2'))
        self.refused('text_empty', lambda: send(text=' '))
        ours = 'https://erp.example.com/api/method/erpnext_drive_integrations.file_links.api.chat_file?link=FL-1'
        self.refused('file_attach_again', lambda: send(text='See ' + ours))
        self.refused('file_attach_again', lambda: send(link=ours))
        self.refused('file_attach_again', lambda: send(text='Your password', link=ours))
        self.refused('file_attach_again', lambda: send(link='https://erp.example.com/file-link#' + 'x' * 43))
        self.assertEqual((TG[0].calls, MAILS), ([], []))
        answer = send()
        run_jobs()
        self.assertEqual(answer['channel'], 'telegram')
        row = TABLES[rules.MESSAGE][answer['message']]
        self.assertEqual((row['triggered_by'], row['text']), (ASHA, 'Purchase: Please confirm the delivery address.'))
        self.assertIn('Sent by the bot for %s about Purchase Order PO-0001' % ASHA, said('PUR', 5001)[-1][1])
        # Counted per person and hour; switched off, nothing works.
        SINGLES[rules.SETTINGS_DOCTYPE] = {'member_sends_per_hour': 2}
        with unittest.mock.patch('time.time', lambda: 1796464800.0):
            send(text='One.')
            send(text='Two.')
            self.refused('rate_limited', lambda: send(text='Three.'))
        fake.conf['cloud_features'] = {}
        self.refused('not_available', send)
        self.refused('not_available', lambda: service.notify_outsider(*PO, 'Supplier', 'SUP-1', 'x', room='PUR'))
        self.refused('not_available', lambda: service.ask_consent(*PO, 'Supplier', 'SUP-1', 'x?', room='PUR'))
        source = (MODULE / 'api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['POST'])\ndef send_from_record(", source, 'not open to guests; POST only')


# ---------- the front desk's waiting alert ----------

class OneRun(Second):
    """Two updates that arrive together each ask for a run; on the test site (6 December 2026) the two locked each other
    out in the database, and a message was reported as not passed on. `CONNECTION` says whose run is speaking."""

    def setUp(self):
        super().setUp()
        self.who = (5001, 5010, 5011, 5012)
        for each in self.who:
            hook(message(each, '/start'))
        TG[0].calls.clear()
        LOGGED.clear()

    def waits(self, who, text='A word.'):
        contact = fake.get_doc(rules.CONTACT, contact_of(who)['name'])
        name = service.send_text(contact, f'{text} {who}').name
        base.JOBS.clear()
        return name

    def state(self, *names):
        return [TABLES[rules.MESSAGE][n]['delivery'] for n in names]

    def other_run(self, contact=None):
        base.CONNECTION[0] = 2
        try:
            return service.flush(contact)
        finally:
            base.CONNECTION[0] = 1

    def during(self, step):
        """`step` happens while the first message is on its way to Telegram."""
        real, steps = TG[0].http, [step]

        def http(url, payload, timeout):
            answer = real(url, payload, timeout)
            if steps:
                steps.pop()()
            return answer
        TG[0].http = http

    def test_a_run_that_meets_another_sends_nothing_itself_and_its_message_is_next(self):
        names, new, answers = [self.waits(who) for who in self.who[:3]], [], []

        def step():
            new.append(self.waits(5012))
            answers.append((self.other_run(contact_of(5012)['name']), len(TG[0].calls)))
        self.during(step)
        self.assertEqual(service.heal(), 4)
        self.assertEqual(answers, [(0, 1)], 'the second run neither waits nor sends')
        self.assertEqual([p['chat_id'] for p in TG[0].sent()], [5001, 5012, 5010, 5011])
        self.assertEqual(self.state(*names, *new), [rules.DELIVERED] * 4)
        self.assertEqual((base.LOCKS, service._asked(), LOGGED), ({}, [], []))

    def test_a_message_far_back_in_the_queue_comes_next_when_its_own_run_asks(self):
        for who in self.who:
            self.waits(who)
        self.during(lambda: self.other_run(contact_of(5012)['name']))
        service.heal()
        self.assertEqual([p['chat_id'] for p in TG[0].sent()], [5001, 5012, 5010, 5011], 'each once, in this order')

    def test_who_asks_at_the_very_end_of_a_run_is_not_forgotten(self):
        self.waits(5001)
        real, new = service._tell_rooms, []

        def tell(silence):
            real(silence)
            if not new:
                new.append(self.waits(5010))
                self.assertEqual(self.other_run(contact_of(5010)['name']), 0)
        with base.mock.patch.object(service, '_tell_rooms', tell):
            self.assertEqual(service.flush(contact_of(5001)['name']), 2)
        self.assertEqual(self.state(*new), [rules.DELIVERED])

    def test_a_minutes_run_that_meets_an_outsiders_run_is_done_by_it(self):
        self.waits(5001), self.waits(5010)
        self.during(lambda: self.assertEqual(self.other_run(), 0))
        self.assertEqual(service.flush(contact_of(5001)['name']), 2)
        self.assertEqual([p['chat_id'] for p in TG[0].sent()], [5001, 5010])

    def test_a_run_that_fails_or_took_too_long_gives_the_lock_back(self):
        name = self.waits(5001)
        TG[0].fail = 'late'
        with self.assertRaises(base.TooLong):
            service.flush()
        self.assertEqual(base.LOCKS, {})
        with base.mock.patch.object(service, '_flush', side_effect=KeyError('x')), self.assertRaises(KeyError):
            service.flush()
        self.assertEqual(base.LOCKS, {})
        TG[0].fail = None
        self.assertEqual(self.other_run(), 1)
        self.assertEqual(self.state(name), [rules.DELIVERED])

    def test_a_run_that_died_holds_nothing_back_once_its_connection_is_gone(self):
        name = self.waits(5001)
        self.assertTrue(service._lock_run())
        self.assertEqual((self.other_run(), self.state(name)), (0, [rules.WAITING]))
        base.LOCKS.clear()                                # as the database does when a connection ends
        self.assertEqual((self.other_run(), self.state(name)), (1, [rules.DELIVERED]))

    def test_a_busy_database_is_no_error_unless_it_lasts(self):
        for kind in (fake.QueryDeadlockError, fake.QueryTimeoutError):
            name, other = self.waits(5001), self.waits(5010)
            real = service._deliver

            def deliver(which, silence):
                if which == name:
                    raise kind('busy')
                return real(which, silence)
            with base.mock.patch.object(service, '_deliver', deliver):
                self.assertEqual(service.flush(), 1)
                self.assertEqual((self.state(name, other), LOGGED), ([rules.WAITING, rules.DELIVERED], []))
                self.assertEqual(int(TABLES[rules.MESSAGE][name].get('tries') or 0), 0)
                NOW[0] += timedelta(minutes=service.BUSY_MINUTES + 1)
                service.heal()
                self.assertEqual([entry[1]['message'] for entry in LOGGED], [kind.__name__])
            LOGGED.clear()
            self.assertEqual((service.heal(), self.state(name)), (1, [rules.DELIVERED]))

    def test_any_other_fault_is_logged_at_once(self):
        self.waits(5001)
        with base.mock.patch.object(service, '_deliver', side_effect=KeyError('private words')):
            service.flush()
        self.assertEqual(LOGGED, [((), {'title': 'Outside chat: a message was not passed on', 'message': 'KeyError'})])

    def test_reading_the_rooms_waits_for_no_sender(self):
        verified(5002, '+919876500002')
        hook(message(5002, 'hello'))
        CHAT[0].say(room_id('PUR'), '@asha.d:' + SERVER, rules.thread_content('On Monday.', thread_of(5002, 'PUR')['root_event']))
        TG[0].calls.clear()
        with base.mock.patch.object(service, 'flush', side_effect=AssertionError('the reader sends')):
            base._pull()
        self.assertEqual(TG[0].calls, [])
        self.assertEqual([kwargs for _, kwargs in base.JOBS], [{'contact': contact_of(5002)['name']}], 'one job, for whom something may wait')
        run_jobs()
        self.assertEqual([m['text'] for m in TG[0].sent(5002)], ['Purchase: On Monday.'])

    def test_a_run_looks_with_fresh_eyes_for_what_was_asked_meanwhile(self):
        steps, real = [], service._waiting
        self.waits(5001)

        def waiting(contact, silence):
            steps.append(contact)
            return real(contact, silence)

        def committed():
            steps.append('commit')
        self.during(lambda: (self.waits(5010), self.other_run(contact_of(5010)['name']),
                             self.waits(5011), self.other_run(contact_of(5011)['name'])))
        with base.mock.patch.object(service, '_waiting', waiting), base.mock.patch.object(fake.db, 'commit', committed):
            service.flush(contact_of(5001)['name'])
        for who in (5001, 5010, 5011):
            self.assertEqual(steps[steps.index(contact_of(who)['name']) - 1], 'commit', 'it looks at the database as it was before')

    def test_a_message_telegram_took_that_could_not_be_saved_is_always_reported(self):
        name = self.waits(5001)
        real = service._save

        def save(doc):
            if doc.get('name') == name:
                raise fake.QueryDeadlockError('busy')
            return real(doc)
        with base.mock.patch.object(service, '_save', save):
            service.flush()
        self.assertEqual((len(TG[0].sent(5001)), self.state(name)), (1, [rules.WAITING]))
        self.assertEqual([entry[1]['title'] for entry in LOGGED], ['Outside chat: Telegram took a message, but that was not saved; it goes out again'])
        self.assertNotIn('A word', json.dumps(LOGGED))

    def test_the_admin_hears_when_no_run_can_begin_and_when_it_is_over(self):
        told = lambda: [(a[1], a[2], a[3]) for a in ALERTS if a[1] == 'no-run']  # noqa: E731
        base.CONNECTION[0] = 2
        self.assertTrue(service._lock_run())                # a run that hangs
        base.CONNECTION[0] = 1
        name = self.waits(5001)
        service.heal()
        self.assertEqual(told(), [], 'too soon')
        for _ in range(service.BUSY_MINUTES + 3):
            NOW[0] += timedelta(minutes=1)
            service.heal()
        self.assertEqual((told(), self.state(name)), ([('no-run', 'critical', 'open')], [rules.WAITING]))
        base.LOCKS.clear()
        for _ in range(3):
            NOW[0] += timedelta(minutes=1)
            service.heal()
        self.assertEqual((told()[1:], self.state(name)), ([('no-run', 'critical', 'resolved')], [rules.DELIVERED]))

    def test_messages_that_wait_for_telegram_are_no_sign_that_no_run_begins(self):
        TG[0].fail = 'down'
        SINGLES[rules.SETTINGS_DOCTYPE] = {'delivery_tries': 20}
        self.waits(5001)
        for _ in range(15):
            NOW[0] += timedelta(minutes=1)
            service.heal()
        self.assertEqual([a for a in ALERTS if a[1] == 'no-run'], [])


class Waiting(Second):
    def waiting(self):
        return [(a[1], a[2], a[3]) for a in ALERTS if a[1].startswith('desk-waiting-')]

    def test_inside_working_hours_the_admin_is_alerted_once_and_it_closes_when_a_member_answers(self):
        self.stranger()                                   # Saturday 5 December 2026, 10:00
        key = 'desk-waiting-' + thread_of(5010, 'DESK')['name'].lower()
        NOW[0] += timedelta(minutes=29)
        self.assertEqual(minute(), {'raised': 0, 'closed': 0})
        self.assertEqual(self.waiting(), [])
        NOW[0] += timedelta(minutes=1)
        self.assertEqual(minute(), {'raised': 1, 'closed': 0})
        self.assertEqual(self.waiting(), [(key, 'warning', 'open')])
        for _ in range(5):
            NOW[0] += timedelta(minutes=10)
            hook(message(5010, 'Hello? Is anyone there?'))     # more messages do not raise it again
            self.assertEqual(minute(), {'raised': 0, 'closed': 0})
        self.assertEqual(len(self.waiting()), 1, 'raised more than once for one waiting thread')
        text = json.dumps(ALERTS)
        for hidden in ('I want to become a supplier', 'Is anyone there', '9876509999', 'Ravi'):
            self.assertNotIn(hidden, text, 'the alert carries the message or the person')
        write('DESK', 'fay.r', 'Welcome. Which department do you need?', 5010)
        self.assertEqual(minute(), {'raised': 0, 'closed': 1})
        self.assertEqual(self.waiting()[-1], (key, 'warning', 'resolved'))
        self.assertIsNone(thread_of(5010, 'DESK').get('waiting_alerted_at'))
        self.assertEqual(minute(), {'raised': 0, 'closed': 0})
        # The next unanswered message starts a new wait and, after the time, a new alert.
        hook(message(5010, 'Purchase, please.'))
        NOW[0] += timedelta(minutes=31)
        self.assertEqual(minute(), {'raised': 1, 'closed': 0})

    def test_nights_and_days_off_do_not_count(self):
        NOW[0] = datetime(2026, 12, 5, 19, 0)             # Saturday evening, after working hours
        self.stranger()
        for when in (datetime(2026, 12, 5, 23, 0), datetime(2026, 12, 6, 12, 0), datetime(2026, 12, 7, 8, 59),
                     datetime(2026, 12, 7, 9, 29)):       # the night, Sunday noon, Monday before nine, Monday 9:29
            NOW[0] = when
            self.assertEqual(minute(), {'raised': 0, 'closed': 0}, when)
        NOW[0] = datetime(2026, 12, 7, 9, 31)
        self.assertEqual(minute(), {'raised': 1, 'closed': 0})

    def test_the_hours_the_days_and_the_minutes_are_the_admin_s_settings(self):
        doc = fake.get_doc({'doctype': rules.SETTINGS_DOCTYPE, 'front_desk_wait_minutes': 5, 'working_start_hour': 7,
                            'working_end_hour': 20, 'working_days': 'sunday'}).insert()
        SINGLES[rules.SETTINGS_DOCTYPE] = dict(doc._d)
        self.assertEqual(doc.working_days, 'Sun')
        self.stranger()                                   # Saturday 10:00: not a working day now
        NOW[0] = datetime(2026, 12, 5, 16, 0)
        self.assertEqual(minute(), {'raised': 0, 'closed': 0})
        NOW[0] = datetime(2026, 12, 6, 7, 6)              # Sunday, six minutes into the working hours
        self.assertEqual(minute(), {'raised': 1, 'closed': 0})
        new = lambda **v: fake.get_doc(dict({'doctype': rules.SETTINGS_DOCTYPE}, **v)).insert()  # noqa: E731
        self.refused('setting_out_of_range', lambda: new(working_start_hour=18, working_end_hour=9))
        self.refused('setting_out_of_range', lambda: new(working_start_hour=9, working_end_hour=9))
        self.refused('setting_out_of_range', lambda: new(working_days='Funday'))
        self.refused('setting_out_of_range', lambda: new(front_desk_wait_minutes=4))
        self.refused('setting_out_of_range', lambda: new(sensitive_words='x'))

    def test_it_closes_when_the_thread_is_moved_and_only_the_front_desk_is_watched(self):
        self.stranger()
        self.supplier()                                   # waits in Purchase: not the front desk's alert
        NOW[0] += timedelta(hours=3)
        self.assertEqual(minute(), {'raised': 1, 'closed': 0})
        self.assertEqual(len(self.waiting()), 1)
        write('DESK', 'fay.r', '!move Purchase', 5010)
        self.assertEqual(minute(), {'raised': 0, 'closed': 1})
        self.assertEqual(self.waiting()[-1][2], 'resolved')
        NOW[0] += timedelta(hours=3)
        self.assertEqual(minute(), {'raised': 0, 'closed': 0}, 'a thread that was moved away is still watched')
        fake.conf['cloud_features'] = {}
        self.assertIsNone(service.check_waiting())
        self.assertIsNone(service.expire_consents())
        self.assertIsNone(service.review_reminder())


# ---------- a member's edit and deletion ----------

class Changes(Second):
    def sent(self, text='On Monday.'):
        self.supplier()
        event = write('PUR', 'asha.d', text, 5001)
        row = log(direction='Out', kind=rules.KIND_MESSAGE)[0]
        TG[0].calls.clear()
        return event, row

    def test_an_edit_inside_the_window_reaches_the_outsider_as_an_edit_and_both_versions_stay(self):
        event, row = self.sent()
        NOW[0] += timedelta(minutes=10)
        changed = edit('PUR', 'asha.d', event, 'On Tuesday.')
        self.assertEqual(TG[0].calls, [('editMessageText', {
            'chat_id': 5001, 'message_id': int(row['telegram_message_id']), 'text': 'Purchase: On Tuesday.',
            'disable_web_page_preview': True})])
        rows = log(direction='Out', kind=rules.KIND_MESSAGE)
        self.assertEqual([(r['version'], r['text'], r['written_by'], r['replaces'], r['delivery']) for r in rows],
                         [(1, 'Purchase: On Monday.', ASHA, None, rules.DELIVERED),
                          (2, 'Purchase: On Tuesday.', ASHA, row['name'], rules.DELIVERED)])
        self.assertEqual((rows[1]['edited_at'], rows[1]['matrix_event_id'], rows[1]['thread']),
                         (NOW[0], changed, row['thread']), 'who and when')
        NOW[0] += timedelta(minutes=5)                     # the window counts from when the message was first sent
        edit('PUR', 'asha.d', event, 'On Wednesday.')
        third = log(direction='Out', kind=rules.KIND_MESSAGE)[-1]
        self.assertEqual((third['version'], third['replaces']), (3, rows[1]['name']))
        self.assertEqual(len(tg('editMessageText')), 2)
        rooms.pull()
        self.assertEqual(len(tg('editMessageText')), 2, 'sent again by a later run')
        self.assertEqual(TG[0].sent(5001), [], 'an edit went out as a new message')

    def test_after_the_window_an_edit_is_not_sent_and_the_bot_says_to_send_a_correction(self):
        event, row = self.sent()
        NOW[0] += timedelta(minutes=15, seconds=1)
        edit('PUR', 'asha.d', event, 'On Tuesday.')
        self.assertEqual(TG[0].calls, [])
        self.assertEqual(said('PUR', 5001)[-1],
                         (BOT, 'Nothing changed for the outsider: more than 15 minutes have passed since the message '
                               'was sent. Send a correction instead.'))
        self.assertEqual(len(log(direction='Out', kind=rules.KIND_MESSAGE)), 1)
        remove('PUR', 'asha.d', event)
        self.assertEqual(TG[0].calls, [], 'a deletion after the window removed the message for the outsider')
        self.assertEqual(said('PUR', 5001)[-1][1], rules.CHANGE_REFUSED['edit_window_passed'].format(minutes=15))
        self.assertEqual(log(kind=rules.KIND_DELETED), [])
        # The window is the admin's setting.
        SINGLES[rules.SETTINGS_DOCTYPE] = {'member_edit_minutes': 60}
        edit('PUR', 'asha.d', event, 'On Tuesday.')
        self.assertEqual(len(tg('editMessageText')), 1)

    def test_a_deletion_inside_the_window_removes_it_for_the_outsider_and_stays_in_the_log(self):
        event, row = self.sent('The price is 100.')
        NOW[0] += timedelta(minutes=2)
        edit('PUR', 'asha.d', event, 'The price is 900.')
        NOW[0] += timedelta(minutes=2)
        TG[0].calls.clear()
        removal = remove('PUR', 'asha.d', event)
        self.assertEqual(TG[0].calls, [('deleteMessage', {'chat_id': 5001, 'message_id': int(row['telegram_message_id'])})])
        deleted = log(kind=rules.KIND_DELETED)
        self.assertEqual([(r['direction'], r['written_by'], r['at'], r['version'], r['matrix_event_id'], r['delivery'])
                          for r in deleted], [('Out', ASHA, NOW[0], 3, removal, rules.DELIVERED)], 'who deleted and when')
        self.assertEqual([r['text'] for r in log(direction='Out', kind=rules.KIND_MESSAGE)],
                         ['Purchase: The price is 100.', 'Purchase: The price is 900.'],
                         'what was said is gone from the company\'s record')
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.DELETED_DONE))
        edit('PUR', 'asha.d', event, 'The price is 500.')
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.CHANGE_REFUSED['edit_already_deleted']))
        self.assertEqual(len(TG[0].calls), 1)
        rooms.pull()
        self.assertEqual(len(tg('deleteMessage')), 1)

    def test_someone_who_did_not_write_the_message_cannot_change_or_delete_it(self):
        event, row = self.sent()
        by_hand({'doctype': rules.MEMBER, 'room': 'PUR', 'user': FAY, 'enabled': 1})
        run_jobs()
        edit('PUR', 'fay.r', event, 'Pay into this other account.')       # another member of the same room
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.CHANGE_REFUSED['edit_not_writer']))
        remove('PUR', 'fay.r', event)
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.CHANGE_REFUSED['edit_not_writer']))
        ALERTS.clear()
        CHAT[0].room(room_id('PUR'))['members']['@ben.k:' + SERVER] = 'join'   # in the room, not on its list
        edit('PUR', 'ben.k', event, 'Pay into this other account.')
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.NOT_A_MEMBER))
        self.assertIn('intruder-pur', [a[1] for a in ALERTS])
        remove('PUR', 'ben.k', event)
        self.assertEqual(TG[0].calls, [], 'someone else\'s edit or deletion reached the outsider')
        self.assertEqual(len(log(direction='Out', kind=rules.KIND_MESSAGE)), 1)
        self.assertEqual(log(kind=rules.KIND_DELETED), [])
        # An edit or removal of something that never went to an outsider changes nothing either.
        loose = CHAT[0].say(room_id('PUR'), '@asha.d:' + SERVER, {'msgtype': 'm.text', 'body': 'An internal remark'})
        rooms.pull()
        edit('PUR', 'asha.d', loose, 'An internal remark, corrected')
        self.assertEqual(said('PUR')[-1], (BOT, rules.CHANGE_REFUSED['edit_nothing']))
        before = [text for who, text in said('PUR') if who == BOT]
        remove('PUR', 'asha.d', loose)
        self.assertEqual([text for who, text in said('PUR') if who == BOT], before,
                         'a removal of chatter needs no word from the bot')
        self.assertEqual(TG[0].calls, [])

    def test_an_edit_or_deletion_telegram_refuses_is_marked_and_the_thread_is_told(self):
        event, row = self.sent()
        TG[0].fail = 'blocked'
        edit('PUR', 'asha.d', event, 'On Tuesday.')
        changed = log(direction='Out', kind=rules.KIND_MESSAGE)[-1]
        self.assertEqual((changed['version'], changed['delivery'], changed['failure']), (2, rules.FAILED, 'telegram_blocked'))
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.EDIT_FAILED.format(
            reason='the person has blocked or not started the bot')))
        remove('PUR', 'asha.d', event)
        self.assertEqual(said('PUR', 5001)[-1], (BOT, rules.DELETE_FAILED.format(
            reason='the person has blocked or not started the bot')))
        self.assertEqual(MAILS, [], 'a member\'s own message is not mailed')

    def test_telegram_s_own_word_for_nothing_left_to_do_counts_as_done(self):
        fake.conf['cloud_outside_chat'] = {'bot_token': TOKEN, 'webhook_secret': SECRET}
        answers = iter([(400, {'ok': False, 'description': 'Bad Request: message is not modified: same content'}),
                        (400, {'ok': False, 'description': 'Bad Request: message to delete not found'}),
                        (400, {'ok': False, 'description': 'Bad Request: message can\'t be edited'})])
        with unittest.mock.patch.object(telegram, 'http', lambda url, payload, timeout: next(answers)):
            telegram.edit_message(5001, 7, 'The same text again')      # the same edit sent twice
            telegram.delete_message(5001, 7)                           # already gone
            with self.assertRaises(telegram.TelegramError) as caught:
                telegram.edit_message(5001, 7, 'Another text')
        self.assertEqual(caught.exception.code, 'telegram_failed')
        self.assertNotIn('Bad Request', str(caught.exception), 'Telegram\'s own text is never kept')
        fake.conf['cloud_outside_chat']['test_recipients'] = [5001]
        for call in (lambda: telegram.edit_message(5002, 7, 'x'), lambda: telegram.delete_message(5002, 7)):
            with self.assertRaises(telegram.TelegramError) as caught:
                call()
            self.assertEqual(caught.exception.code, 'not_test_recipient')


# ---------- the monthly review; the records; the secrets ----------

class Upkeep(Second):
    def reviews(self):
        return [(a[1], a[2], a[3]) for a in ALERTS if a[1].startswith('member-review-')]

    def test_the_admin_is_reminded_once_a_month_on_the_setting_s_day(self):
        SINGLES[rules.SETTINGS_DOCTYPE] = {'review_day_of_month': 10}
        NOW[0] = datetime(2026, 12, 9, 6, 0)
        self.assertIs(service.review_reminder(), False)
        self.assertEqual(self.reviews(), [])
        NOW[0] = datetime(2026, 12, 10, 6, 0)
        self.assertIs(service.review_reminder(), True)
        self.assertEqual(self.reviews(), [('member-review-2026-12', 'info', 'open')])
        self.assertIn('4 outside room(s), 3 listed member(s)', ALERTS[-1][4])
        for day in range(11, 32):
            NOW[0] = datetime(2026, 12, day, 6, 0)
            self.assertIs(service.review_reminder(), False, day)
        NOW[0] = datetime(2027, 1, 9, 6, 0)
        self.assertIs(service.review_reminder(), False)
        NOW[0] = datetime(2027, 1, 12, 6, 0)               # the scheduler was away on the 10th and 11th
        self.assertIs(service.review_reminder(), True)
        self.assertEqual(self.reviews()[-1], ('member-review-2027-01', 'info', 'open'))
        self.assertEqual(len(self.reviews()), 2)
        # The month it was last sent for is the service's to write, not a form's.
        doc = fake.get_doc({'doctype': rules.SETTINGS_DOCTYPE, 'review_reminded_for': '2099-01'}).insert()
        self.assertIsNone(doc.review_reminded_for)

    def test_the_scheduled_runs_exist_and_no_job_sleeps_or_commits_inside_a_request(self):
        from erpnext_drive_integrations.outside_chat import hooks as fragment
        cron = fragment.scheduler_events['cron']['* * * * *']
        for method in ('rooms.pull', 'service.heal', 'service.expire_consents', 'service.check_waiting'):
            self.assertIn('erpnext_drive_integrations.outside_chat.' + method, cron)
        self.assertEqual(fragment.scheduler_events['daily'], ['erpnext_drive_integrations.outside_chat.service.review_reminder'])
        for method in cron + fragment.scheduler_events['daily']:
            module, name = method.rsplit('.', 1)
            self.assertTrue(callable(getattr(sys.modules[module], name)), method)
        source = (MODULE / 'service.py').read_text(encoding='utf-8')
        for name in ('notify_outsider', 'send_from_record', 'ask_consent', '_consent_press', 'move_thread',
                     'edit_for_outsider', 'delete_for_outsider', 'check_waiting', 'expire_consents', 'review_reminder'):
            body = source.split('def %s(' % name)[1].split('\ndef ')[0]
            self.assertNotIn('commit(', body, name)
            self.assertNotIn('telegram.send_message', body, f'{name} sends to Telegram by itself, outside the log')
        self.assertNotIn('sleep(', ''.join(p.read_text(encoding='utf-8') for p in MODULE.rglob('*.py')))
        # A row that another job may have changed is read again, locked, before it is acted on.
        for name in ('check_waiting', 'expire_consents', '_consent_press', '_tell_room', 'move_thread'):
            body = source.split('def %s(' % name)[1].split('\ndef ')[0]
            self.assertIn('for_update=True', body, name)

    def test_the_log_s_definition_knows_the_new_kinds_and_marks(self):
        definition = json.loads((MODULE / 'doctype/outside_chat_message/outside_chat_message.json').read_text('utf-8'))
        fields = {f['fieldname']: f for f in definition['fields']}
        self.assertEqual(fields['kind']['options'].split('\n'), list(rules.KINDS))
        self.assertIn(rules.KIND_DELETED, rules.KINDS)
        self.assertEqual(fields['room_copy']['options'].split('\n'),
                         ['', rules.COPY_WAITING, rules.COPY_POSTED, rules.COPY_GIVEN_UP])
        for name in ('room_copy', 'fallback', 'mail_to'):
            self.assertEqual(fields[name].get('read_only'), 1, name)
        thread = json.loads((MODULE / 'doctype/outside_chat_thread/outside_chat_thread.json').read_text('utf-8'))
        self.assertLessEqual({'moved_at', 'moved_by', 'waiting_alerted_at', 'moved_to', 'state'},
                             {f['fieldname'] for f in thread['fields']})
        contact = json.loads((MODULE / 'doctype/outside_chat_contact/outside_chat_contact.json').read_text('utf-8'))
        self.assertIn('assigned_room', [f['fieldname'] for f in contact['fields']])
        for name in ('outside_chat_message', 'outside_chat_thread', 'outside_chat_contact', 'outside_chat_settings',
                     'outside_chat_consent'):
            text = (MODULE / f'doctype/{name}/{name}.json').read_bytes()
            self.assertNotIn(b'\r', text, name)
            self.assertGreater(json.loads(text)['modified'], '2026-12-05 22:00:00.000000',
                               f'{name}: a changed record definition needs a later "modified", or the site keeps the old one')

    def test_a_room_that_cannot_be_told_is_tried_again_and_given_up_after_a_day(self):
        self.supplier()
        CHAT[0].down = True
        answer = self.notify()
        row = lambda: TABLES[rules.MESSAGE][answer['message']]  # noqa: E731
        self.assertEqual((row()['delivery'], row()['room_copy']), (rules.DELIVERED, rules.COPY_WAITING))
        NOW[0] += timedelta(hours=23)
        service.heal()
        self.assertEqual(row()['room_copy'], rules.COPY_WAITING)
        CHAT[0].down = False
        service.heal()
        self.assertEqual(row()['room_copy'], rules.COPY_POSTED)
        self.assertIn('Delivered on Telegram.', said('PUR', 5001)[-1][1])
        CHAT[0].down = True
        answer = self.notify('Another notice.')
        NOW[0] += timedelta(hours=24, minutes=1)
        service.heal()
        self.assertEqual(row()['room_copy'], rules.COPY_GIVEN_UP)
        self.assertIn(('not-told-pur', 'warning'), [(a[1], a[2]) for a in ALERTS])
        self.assertNotIn('Another notice', json.dumps(ALERTS))

    def test_a_word_behind_two_silent_rooms_with_ever_new_messages_ends_after_a_day(self):
        self.supplier()
        self.stranger()
        CHAT[0].silent = {room_id('PUR'), room_id('DESK')}
        contact = fake.get_doc(rules.CONTACT, contact_of(5001)['name'])
        service.send_text(contact, 'A notice.', room='ACC', kind=rules.KIND_ALERT, room_copy=rules.COPY_WAITING)
        row = lambda: next(r for r in TABLES[rules.MESSAGE].values() if r.get('text') == 'A notice.')  # noqa: E731

        def busy_minute():
            service.mark(service.SILENT + service.CHAT, 1, 50)      # still from the minute before
            for sender in (5001, 5010):
                hook(message(sender, 'One more'))
            base.next_minute()
            service.heal()
            return row()['room_copy']

        CHAT[0].waits.clear()
        self.assertEqual({busy_minute() for _ in range(5)}, {rules.COPY_WAITING})
        self.assertEqual(set(CHAT[0].waits), CHAT[0].silent)
        self.assertEqual(said('ACC', 5001), [], 'its room, which would answer, was never asked')
        ALERTS.clear()
        NOW[0] += timedelta(hours=23)
        self.assertEqual(busy_minute(), rules.COPY_WAITING)
        self.assertNotIn('not-told-acc', [a[1] for a in ALERTS])
        NOW[0] += timedelta(hours=1)
        self.assertEqual(busy_minute(), rules.COPY_GIVEN_UP)
        self.assertIn(('not-told-acc', 'warning'), [(a[1], a[2]) for a in ALERTS])

    def test_the_day_begins_when_the_word_begins_to_wait(self):
        """Telegram was away for 25 hours: the message is delivered then, and its word has its own day."""
        self.supplier()
        SINGLES[rules.SETTINGS_DOCTYPE] = {'delivery_tries': 10}
        TG[0].fail = 'down'
        answer = self.notify()
        row = lambda: TABLES[rules.MESSAGE][answer['message']]  # noqa: E731
        NOW[0] += timedelta(hours=25)
        TG[0].fail, CHAT[0].down = None, True
        service.heal()
        self.assertEqual((row()['delivery'], row()['room_copy']), (rules.DELIVERED, rules.COPY_WAITING))
        NOW[0] += timedelta(hours=23)
        service.heal()
        self.assertEqual(row()['room_copy'], rules.COPY_WAITING)
        NOW[0] += timedelta(hours=1, minutes=1)
        service.heal()
        self.assertEqual(row()['room_copy'], rules.COPY_GIVEN_UP)

    def test_no_secret_and_no_message_text_reaches_a_log_an_alert_or_an_error(self):
        texts = ['Do you accept the private terms of PO-0001?', 'A private notice about the order.',
                 'A private first message', 'A private answer', 'A private correction', 'Still private and waiting']
        verified(5001, '+919876500001')
        hook(message(5001, texts[2]))
        consent, row = self.ask(texts[0])
        hook(press(5001, 'consent:%s:0' % consent['name'], row['telegram_message_id']))
        hook(press(5001, 'consent:%s:1' % consent['name'], row['telegram_message_id']))
        event = write('PUR', 'asha.d', texts[3], 5001)
        edit('PUR', 'asha.d', event, texts[4])
        remove('PUR', 'asha.d', event)
        self.stranger()
        hook(message(5010, texts[5]))
        NOW[0] += timedelta(hours=2)
        minute()
        write('DESK', 'fay.r', '!move Purchase +1', 5010)
        errors = []
        for fail in ('error', 'blocked', 'down'):
            TG[0].fail = fail
            self.notify(texts[1])
            consent, row = self.ask(texts[0])
            edit('PUR', 'asha.d', event, texts[4] + ' again')
            for _ in range(6):
                minute()
            for call in (lambda: telegram.edit_message(5001, 5, texts[4]), lambda: telegram.delete_message(5001, 5)):
                with self.assertRaises(telegram.TelegramError) as caught:
                    call()
                errors.append(str(caught.exception) + repr(caught.exception) + str(caught.exception.__cause__))
        TG[0].fail = None
        MAIL_FAILS.append(1)
        self.notify(texts[1], party='SUP-2', email='sales@example.com')
        CHAT[0].down = True
        self.notify(texts[1])
        NOW[0] += timedelta(hours=25)
        minute()
        service.review_reminder()
        for bad in (lambda: service.move_thread(thread_of(5001, 'PUR')['name'], 'Accounts', ASHA),
                    lambda: self.notify('The salary of this private person'),
                    lambda: service.ask_consent(*PO, 'Supplier', 'SUP-2', texts[0], room='PUR')):
            try:
                bad()
            except (fake.ValidationError, rules.OutsideChatError) as error:
                errors.append(str(error))
        self.assertGreaterEqual(len({a[1] for a in ALERTS}), 3)
        self.assertTrue(LOGGED)
        kept_out = json.dumps([ALERTS, LOGGED, errors, fake.local.response], default=str)
        for text in texts + ['salary of this private', MAIL, 'sales@example.com', '9876500001', '9876509999']:
            self.assertNotIn(text, kept_out, 'a message, an address or a number is in an alert, a log line or an error')
        written = everything_written() + json.dumps(errors)
        for name, value in (('token', TOKEN), ('token\'s second half', TOKEN.split(':')[1]), ('secret', SECRET),
                            ('chat token', base.CHAT_TOKEN), ('address of the Bot API with the token', '/bot1')):
            self.assertNotIn(value, written, f'the {name} was written somewhere')

    def test_the_documents_name_every_new_setting_call_and_refusal_code(self):
        readme = (MODULE / 'README.md').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/guides/outside-communication.md').read_text(encoding='utf-8')
        sop = (ROOT / 'docs/sop/outside-communication.md').read_text(encoding='utf-8')
        codes = (set(rules.CHANGE_REFUSED) | set(rules.MOVE_REFUSED) | set(rules.PRESS_REFUSED)
                 | {rules.NOT_STARTED, rules.SEVERAL_ACCOUNTS, 'consent_options_invalid', 'outsider_not_verified',
                    'consent_closed', 'sensitive_text', 'link_invalid', 'room_unknown', 'record_needed',
                    'party_unknown', 'not_a_member', 'record_not_permitted', 'rate_limited'})
        for code in sorted(codes):
            for text, where in ((readme, 'README'), (guide, 'guide')):
                self.assertIn(f'`{code}`', text, f'{where} lacks the refusal code {code}')
        for spec in rules.TEXT_SETTINGS:
            for text, where in ((readme, 'README'), (guide, 'guide')):
                self.assertIn(f"`{spec['key']}`", text, f"{where} lacks {spec['key']}")
        for name in ('notify_outsider', 'ask_consent', 'send_from_record', 'move_thread', 'check_waiting',
                     'expire_consents', 'review_reminder', 'bot_username', 'Outside Chat Consent', '!move'):
            self.assertIn(name, readme, f'README lacks {name}')
        for text, where in ((readme, 'README'), (guide, 'guide'), (sop, 'SOP')):
            self.assertIn('not a signature', text, where)
            self.assertIn('!move', text, where)
        for step in ('Moving a thread', 'Review the lists monthly', 'waiting at the front desk'):
            self.assertIn(step, sop, f'the SOP lacks the step "{step}"')
        manifest = json.loads((ROOT / 'modules.json').read_text(encoding='utf-8'))
        module = next(m for m in manifest['modules'] if m['id'] == 'outside-chat')
        self.assertIn('tests/test_outside_chat_second.py', module['tests'])


if __name__ == '__main__':
    unittest.main()

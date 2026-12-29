"""Who opens a file that came in a mail (P17): `file_links/mail_boxes.py`, on the stand-ins of `test_mail_files_erp`.

These checks fail if a received file opens for somebody who has none of its mailboxes now; if somebody who left can let
themselves in again; if an address given to a new person opens an old file; if a mailbox loses its files with a new name; or
if anybody is let in while the mail server does not say who has which mailbox.
Written with AI assistance (Claude).
"""
import hashlib
import sys
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_mail_files_erp as erp  # noqa: E402  (as a module, so its tests run once, there)

from erpnext_drive_integrations.custom_hr import mail_reach  # noqa: E402
from erpnext_drive_integrations.file_links import (kept_files, mail_arrivals, mail_boxes, old_files,  # noqa: E402
                                                   request_rules as asks, rules, service, who_opens)

setUpModule, tearDownModule = erp.setUpModule, erp.tearDownModule
base, fake, RAVI, PRIYA, BLIND, CLIENT = erp.base, erp.fake, erp.RAVI, erp.PRIYA, erp.BLIND, erp.CLIENT
HR, TEAM, STORES = 'hr@example.com', 'team@example.com', 'stores@example.com'
NOBODY = frozenset()


def settle_old(case):
    """The patch right after the deploy, twice, and the job's next minute."""
    from erpnext_drive_integrations.file_links.patches import old_file_mailboxes
    written = []

    def rows(doctype, filters=None, fields=None, **_):
        case.assertEqual(filters, {'boxes': ['is', 'not set']})
        return [{f: row.get(f) for f in fields} for row in base.TABLES.get(doctype, {}).values() if not row.get('boxes')]

    def write(doctype, name, values, update_modified=True):
        case.assertFalse(update_modified)
        base.TABLES[doctype][name].update(values)
        written.append(name)
    with mock.patch.object(who_opens.frappe, 'get_all', rows), mock.patch.object(who_opens.frappe.db, 'set_value', write, create=True):
        old_file_mailboxes.execute()
        once = list(written)
        old_file_mailboxes.execute()
    case.assertEqual(written, once, 'a second run changes nothing')
    mail_arrivals.settle()
    return once


class WhoOpens(erp.Case):
    def who(self, link):
        return [u for u in (RAVI, PRIYA, BLIND) if not kept_files.find(link, u)[1]]

    def code(self, link, user):
        return kept_files.find(link, user)[1]

    def came(self, to):
        _, (link,) = self.arrive(to=(to,))
        mail_arrivals.settle()
        return link

    def to_hr(self):
        self.boxes.joins(RAVI, HR)
        return self.came(HR)

    def share(self, link, by, *to, quoted=False):
        digest = hashlib.sha256(link.encode()).hexdigest()
        self.filter.remember({'links': [digest], 'recipients': list(to), 'by': by, 'quoted': [digest] if quoted else []})
        self.assertTrue(self.filter.beat())
        mail_arrivals.settle()

    def away(self, away):
        self.boxes.away = away
        self.boxes.changed()

    def test_who_has_the_mailbox_who_left_it_and_who_joined_later(self):
        link = self.to_hr()
        self.assertEqual(self.who(link), [RAVI])
        self.boxes.joins(BLIND, HR)
        self.assertEqual(self.who(link), [RAVI, BLIND], 'who has the mailbox now, whenever they got it')
        self.boxes.joins(RAVI)
        self.assertEqual(self.who(link), [BLIND], 'he left: the link he kept has ended for him')
        self.assertEqual(self.code(link, RAVI), 'not_recipient')

    def test_a_link_pasted_in_chat_opens_nothing(self):
        link = self.to_hr()
        self.assertEqual(self.code(link, PRIYA), 'not_recipient')
        kept_files.open_file(link, RAVI)[1].close()
        self.assertEqual(self.code(kept_files.personal(self.kept()[0]['name'], RAVI), PRIYA), 'file_not_found')

    def test_who_is_sent_it_on_opens_it_also_after_the_sender_left(self):
        link = self.to_hr()
        self.share(link, RAVI, PRIYA, CLIENT)
        self.assertEqual(self.who(link), [RAVI, PRIYA])
        self.assertNotIn(CLIENT, self.kept()[0]['boxes'])
        self.boxes.joins(RAVI)
        self.assertEqual(self.who(link), [PRIYA])
        self.share(link, PRIYA, BLIND)
        self.assertEqual(self.who(link), [PRIYA, BLIND])

    def test_who_cannot_open_it_cannot_share_it_nor_let_themselves_in(self):
        link = self.to_hr()
        self.share(link, PRIYA, BLIND, PRIYA)
        self.share(link, '', PRIYA)
        self.share(link, 'nobody@example.com', PRIYA)
        self.assertEqual(self.who(link), [RAVI])
        self.boxes.joins(RAVI)
        self.share(link, RAVI, RAVI, PRIYA)
        self.assertEqual(self.who(link), [], 'he left, and mailing it to himself does not help')

    def test_a_reply_with_the_link_only_in_its_quote_does_not_let_in_who_sent_it_without_access(self):
        link = self.to_hr()
        self.boxes.add(STORES, kind='Group')
        self.boxes.joins(PRIYA, STORES)
        self.share(link, PRIYA, RAVI)
        self.share(link, RAVI, PRIYA, STORES, quoted=True)
        self.assertEqual(self.who(link), [RAVI], 'neither her own mailbox nor one she is a member of')
        self.share(link, RAVI, PRIYA, BLIND, quoted=True)
        self.assertEqual(self.who(link), [RAVI, BLIND], 'who is added by the reply gets the quoted files')
        self.share(link, RAVI, PRIYA)
        self.assertEqual(self.who(link), [RAVI, PRIYA, BLIND], 'he put the link in himself')

    def test_nor_does_it_let_in_whom_that_mail_had_gone_to(self):
        for quoted_to, who in (((PRIYA, BLIND), [RAVI]), ((TEAM,), [RAVI])):
            link = self.to_hr()
            self.boxes.lists[:] = [{'id': 'l1', 'name': 'team', 'domainId': 'd1', 'aliases': [], 'recipients': {BLIND: True, RAVI: True}}]
            self.boxes.changed()
            self.share(link, PRIYA, RAVI, BLIND if BLIND in quoted_to else TEAM)
            self.share(link, RAVI, *quoted_to, quoted=True)
            self.assertEqual(self.who(link), who, quoted_to)
        self.share(link, RAVI, BLIND)
        self.assertEqual(self.who(link), [RAVI, BLIND], 'he sends it to them himself')

    def test_a_customer_who_copied_a_colleague_in_changes_nothing(self):
        link = self.to_hr()
        self.share(link, '', RAVI, BLIND)
        self.assertEqual(self.who(link), [RAVI])
        self.share(link, RAVI, BLIND, CLIENT, quoted=True)
        self.assertEqual(self.who(link), [RAVI, BLIND], 'an ordinary answer to all')

    def test_a_quote_waits_while_nobody_can_say_whether_the_sender_could_open_it(self):
        link = self.to_hr()

        def lent(found, own):
            if own == found.of_login(PRIYA):
                raise mail_boxes.Unknown
            return NOBODY
        with mock.patch.object(mail_boxes, '_lent', lent):
            self.share(link, PRIYA, RAVI)
            self.share(link, RAVI, PRIYA, BLIND, quoted=True)
            self.assertIsNone(self.code(link, BLIND), 'the others need not wait')
            self.assertEqual(self.code(link, PRIYA), 'mailbox_unknown')
        mail_arrivals.settle()
        self.assertEqual(self.who(link), [RAVI, BLIND])
        self.assertEqual(self.kept()[0]['boxes_wait'], 0)

    def test_an_account_without_the_moment_it_was_made(self):
        own, listed = self.came(RAVI), self.to_hr()
        for lost in (None, 'nonsense'):
            self.boxes.accounts[PRIYA]['createdAt'] = lost
            self.boxes.changed()
            link = self.came(PRIYA)
            self.assertEqual((self.code(link, PRIYA), self.code(own, PRIYA)), ('mailbox_unknown',) * 2, 'try again, not no')
            self.assertEqual((self.who(own), self.who(listed)), ([RAVI], [RAVI]), 'the others are let in as before')
            self.assertEqual([self.code(one, BLIND) for one in (own, listed, link)], ['not_recipient'] * 3, 'and get a plain no as before')
            self.assertEqual(mail_boxes.without_a_birth(), ['priya', PRIYA, 'priya@example.org'])
        self.boxes.accounts[HR]['createdAt'] = None
        self.boxes.changed()
        self.assertEqual(self.code(listed, RAVI), 'mailbox_unknown', 'so too for a member of such a shared mailbox')
        for seconds in (0, 400):
            with mock.patch.object(mail_arrivals.time, 'time', lambda now=time.time() + seconds: now):
                mail_arrivals.settle()
        self.assertEqual(self.told[-2:], [('mail-files-no-birth', True), ('mail-files-boxes', False)], 'the administrators hear of it, and of nothing else')
        text = self.details['mail-files-no-birth']
        self.assertTrue(text.startswith('Mail accounts: 2\n') and 'mail_boxes.without_a_birth' in text and '@' not in text, text)
        self.away(True)
        for seconds in (0, 400):
            with mock.patch.object(mail_arrivals.time, 'time', lambda now=time.time() + seconds: now):
                mail_arrivals.settle()
        self.assertEqual(self.told[-1], ('mail-files-boxes', True), 'a mail server that is away is still told by itself')
        self.away(False)
        for address in (PRIYA, HR):
            self.boxes.add(address)
        mail_arrivals.settle()
        self.assertEqual((self.code(link, PRIYA), self.told[-2:]), (None, [('mail-files-no-birth', False), ('mail-files-boxes', False)]))
        self.assertEqual(mail_boxes.without_a_birth(), [])

    def test_what_such_an_account_sends_on_or_gets_without_access_opens_nothing(self):
        link = self.to_hr()
        self.boxes.accounts[PRIYA]['createdAt'] = None
        self.boxes.changed()
        self.share(link, PRIYA, BLIND)
        self.assertEqual(self.code(link, BLIND), 'mailbox_unknown', 'not settled whether she could open it')
        self.share(link, BLIND, PRIYA)
        self.share(link, RAVI, PRIYA, BLIND, quoted=True)
        self.boxes.add(PRIYA)
        mail_arrivals.settle()
        self.assertEqual((self.who(link), self.kept()[0]['boxes_wait']), ([RAVI], 0))

    def test_records_that_wait_for_long_do_not_hold_up_the_others(self):
        self.boxes.accounts[PRIYA]['createdAt'] = None
        self.boxes.changed()
        for _ in range(3):
            self.came(PRIYA)
        with mock.patch.object(mail_arrivals, 'SETTLED_AT_ONCE', 1):
            _, (link,) = self.arrive(to=(RAVI,))
            for _ in range(200):
                mail_arrivals.settle()
        self.assertEqual(sum(row['boxes_wait'] for row in base.TABLES[asks.DOCTYPE].values()), 3)
        self.assertEqual(self.who(link), [RAVI])

    def test_such_an_account_on_a_list_holds_up_nobody_else(self):
        self.boxes.lists.append({'id': 'l1', 'name': 'team', 'domainId': 'd1', 'aliases': [], 'recipients': {RAVI: True, PRIYA: True}})
        self.boxes.accounts[PRIYA]['createdAt'] = None
        self.boxes.changed()
        link = self.came(TEAM)
        self.assertEqual((self.who(link), self.code(link, PRIYA)), ([RAVI], 'mailbox_unknown'))
        self.boxes.lists[0]['recipients'] = {BLIND: True}
        self.boxes.add(PRIYA)
        mail_arrivals.settle()
        self.assertEqual(self.who(link), [RAVI, PRIYA], 'and the list still counts as it was')

    def test_a_mail_from_before_the_rule_is_looked_up_once(self):
        link = self.to_hr()
        mail, = base.TABLES[asks.DOCTYPE].values()
        mail.update(boxes=None, boxes_wait=0)
        self.assertEqual((self.code(link, RAVI), self.code(link, PRIYA)), ('mailbox_unknown',) * 2)
        self.share(link, RAVI, BLIND)
        settle_old(self)
        self.assertEqual(self.who(link), [RAVI, BLIND], 'also what was sent on in between')
        mail, = base.TABLES[asks.DOCTYPE].values()
        self.assertTrue(mail_boxes.read(mail['boxes'])['ids'])

    def test_a_removed_mailbox_and_its_address_given_out_again(self):
        link, sent_on = self.came(PRIYA), self.came(RAVI)
        self.share(sent_on, RAVI, PRIYA)
        self.assertEqual((self.who(link), self.who(sent_on)), ([PRIYA], [RAVI, PRIYA]))
        del self.boxes.accounts[PRIYA]
        self.boxes.changed()
        self.assertEqual((self.who(link), self.who(sent_on)), ([], [RAVI]), 'locked, and open for who has it another way')
        for row in base.TABLES[asks.DOCTYPE].values():
            row['archived'] = 1
        born = base.NOW[0]
        kept_files.forget_old(365, born + timedelta(days=364))
        self.assertEqual(len(self.kept()), 2, 'nothing is deleted before its time')
        self.boxes.add(PRIYA, days=1)
        self.assertEqual((self.who(link), self.who(sent_on)), ([], [RAVI]), 'a new person with the old address')
        self.share(link, PRIYA, PRIYA)
        self.assertEqual(self.who(link), [])
        kept_files.forget_old(365, base.NOW[0] + timedelta(days=366))
        self.assertEqual(self.kept(), [], 'and all of it goes when the time is over')

    def test_also_when_the_address_was_given_again_before_it_was_looked_up(self):
        self.away(True)
        link = self.came(PRIYA)
        self.away(False)
        self.boxes.add(PRIYA, days=1)
        mail_arrivals.settle()
        self.assertEqual(self.who(link), [])

    def test_the_same_id_on_a_server_set_up_anew_is_another_mailbox(self):
        link = self.came(PRIYA)
        self.boxes.accounts[RAVI].update(id=self.boxes.accounts.pop(PRIYA)['id'], createdAt='2020-01-01T00:00:00Z')
        self.boxes.changed()
        self.assertEqual(self.who(link), [])

    def test_a_mailbox_with_a_new_name_keeps_its_files(self):
        link = self.to_hr()
        self.boxes.accounts[HR].update(name='people', emailAddress='people@example.com')
        self.boxes.changed()
        self.assertEqual(self.who(link), [RAVI])
        self.boxes.add('hr2@example.com', kind='Group')
        self.boxes.accounts['hr2@example.com'].update(emailAddress=HR, name='hr')
        self.boxes.joins(PRIYA, 'hr2@example.com')
        self.assertEqual(self.who(link), [RAVI], 'who gets the old name gets no old file')

    def test_a_list_a_second_address_and_the_mailbox_for_unknown_addresses(self):
        team = {'id': 'l1', 'name': 'team', 'domainId': 'd1', 'aliases': [], 'recipients': dict.fromkeys((RAVI, HR, CLIENT), True)}
        self.boxes.lists.append(team)
        self.boxes.domains[0]['catchAllAddress'] = BLIND
        self.boxes.add('second@example.com', aliases=('info',))
        self.boxes.joins(PRIYA, HR)
        for to, who in ((TEAM, [RAVI, PRIYA]), ('team@example.org', [RAVI, PRIYA]), (RAVI.replace('@', '+plan@'), [RAVI]),
                        ('no.such@example.com', [BLIND]), ('info@example.com', [])):
            self.assertEqual(self.who(self.came(to)), who, to)
        link = self.came(TEAM)
        team['recipients'] = {BLIND: True}
        self.boxes.changed()
        self.assertEqual(self.who(link), [RAVI, PRIYA], 'the list as it was when the mail came')

    def test_while_nobody_can_say_it_the_file_stays_closed_and_the_person_is_asked_to_try_again(self):
        link = self.to_hr()
        self.away(True)
        for user in (RAVI, PRIYA):
            self.assertEqual(self.code(link, user), 'mailbox_unknown', 'nobody by their address alone')
        self.away(False)
        self.assertEqual(self.who(link), [RAVI])

    def test_without_the_right_to_read_lists_a_file_that_came_through_one_stays_closed(self):
        self.boxes.lists, self.boxes.domains = None, None
        self.boxes.changed()
        own, link = self.came(RAVI), self.came(TEAM)
        self.assertEqual((self.who(own), self.who(link)), ([RAVI], []))
        self.assertEqual(self.code(link, RAVI), 'mailbox_unknown')
        self.assertEqual(self.code(own, PRIYA), 'not_recipient')

    def test_the_sign_in_service_decides_and_while_it_is_away_nobody_is_let_in(self):
        link = self.to_hr()
        for login, code in ((HR, None), ('', 'not_recipient')):
            with mock.patch.object(mail_reach, 'signin_login', lambda user: login):
                self.assertEqual(self.code(link, PRIYA), code, login)
        fake.cache.set_value(mail_reach.CACHE_ATTRIBUTE + RAVI, mail_reach.FAILED)
        self.addCleanup(fake.cache.delete_value, mail_reach.CACHE_ATTRIBUTE + RAVI)
        self.assertEqual(self.code(link, RAVI), 'mailbox_unknown')

    def test_a_personal_mailbox_opened_for_somebody_for_a_time(self):
        link = self.came(RAVI)
        for lent, who in ((lambda found, own: NOBODY, [RAVI]),
                          (lambda found, own: found.of_login(RAVI) if own == found.of_login(PRIYA) else NOBODY, [RAVI, PRIYA])):
            with mock.patch.object(mail_boxes, '_lent', lent):
                self.assertEqual(self.who(link), who)
        with mock.patch.object(mail_boxes, '_lent', side_effect=mail_boxes.Unknown):
            self.assertEqual((self.who(link), self.code(link, PRIYA)), ([RAVI], 'mailbox_unknown'))

    def test_a_forward_that_could_not_be_judged_yet_is_judged_later(self):
        link = self.to_hr()
        self.away(True)
        self.share(link, RAVI, PRIYA)
        self.assertEqual(self.kept()[0]['boxes_wait'], 1)
        self.away(False)
        self.assertEqual(self.who(link), [RAVI, PRIYA])
        mail_arrivals.settle()
        self.assertEqual(self.kept()[0]['boxes_wait'], 0)

    def test_the_administrators_hear_when_the_mail_server_does_not_say_it(self):
        self.away(True)
        for seconds, told in ((0, False), (200, False), (400, True)):
            with mock.patch.object(mail_arrivals.time, 'time', lambda now=time.time() + seconds: now):
                mail_arrivals.settle()
            self.assertEqual(self.told[-1], ('mail-files-boxes', told), seconds)
        self.away(False)
        mail_arrivals.settle()
        self.assertEqual(self.told[-1], ('mail-files-boxes', False))

    def test_the_archive_asks_the_same_rule(self):
        link = self.to_hr()
        kept_files.open_file(link, RAVI)[1].close()
        name = self.kept()[0]['name']
        self.assertTrue(old_files.may_open(name, RAVI))
        self.boxes.joins(RAVI)
        self.assertFalse(old_files.may_open(name, RAVI))

    def test_a_file_without_its_mail_opens_for_nobody(self):
        link = self.to_hr()
        base.TABLES[asks.DOCTYPE].clear()
        self.assertEqual(self.who(link), [])

    def test_a_link_sent_on_before_the_first_mailbox_is_known_is_not_forgotten(self):
        self.boxes.away = True
        self.boxes.changed()
        _, (link,) = self.arrive(to=(RAVI,))
        self.share(link, RAVI, PRIYA)
        self.share(link, PRIYA, BLIND)
        self.away(False)
        mail_arrivals.settle()
        self.assertEqual(self.who(link), [RAVI, PRIYA, BLIND])

    def test_no_setting_loosens_the_rule(self):
        for key in ('mail_files_open_for', 'mail_strict_mailboxes'):
            self.assertNotIn(key, {**rules.SETTING, **rules.TEXT_SETTING})
            self.settings[key] = 0
        self.assertEqual(self.who(self.to_hr()), [RAVI])

    def test_the_page_says_to_try_again_only_when_it_is_not_known(self):
        page = (erp.APP / 'www/received_file.html').read_text(encoding='utf-8')
        self.assertIn('"mailbox_unknown": "We can\'t check your mailbox right now. Try again in a few minutes."', page)
        self.assertIn('.get(code, "This link has ended.")', page)



class SentByAColleague(erp.Case):
    """A file one of ours sends by mail: the same answer, on a record of `File Link`."""

    def setUp(self):
        super().setUp()
        self.addCleanup(base.TABLES.pop, rules.DOCTYPE, None)
        self.rows = base.TABLES[rules.DOCTYPE] = {}
        self.digest = hashlib.sha256(b'the link').hexdigest()
        self.put('L1', link_digest=self.digest)

    def put(self, name, **more):
        self.rows[name] = dict({'doctype': rules.DOCTYPE, 'name': name, 'made_by': RAVI, 'made_at': base.NOW[0], 'inside_only': 1,
                                'recipients': '', 'boxes_wait': 0}, **more)

    def who(self, name='L1'):
        return [u for u in (RAVI, PRIYA, BLIND) if who_opens.may_open(who_opens.SENT, name, u) is None]

    def on(self, by, *to, quoted=False):
        self.filter.remember({'links': [self.digest], 'recipients': list(to), 'by': by, 'quoted': [self.digest] if quoted else []})
        self.assertTrue(self.filter.beat())
        mail_arrivals.settle()

    def test_the_sender_and_who_has_a_mailbox_it_was_sent_to(self):
        self.assertEqual(self.who(), [RAVI], 'the mail has not left')
        who_opens.sent_to(['L1'], [HR, 'client@outside.example'])
        self.assertEqual(self.who(), [RAVI])
        self.boxes.joins(BLIND, HR)
        self.assertEqual(self.who(), [RAVI, BLIND])
        self.boxes.joins(BLIND)
        self.assertEqual(self.who(), [RAVI], 'who left the mailbox does not')
        self.assertEqual(who_opens.may_open(who_opens.SENT, 'L1', PRIYA), who_opens.NO)

    def test_sent_on_by_who_may_open_it(self):
        who_opens.sent_to(['L1'], [PRIYA])
        self.on(BLIND, BLIND)
        self.assertEqual(self.who(), [RAVI, PRIYA], 'whoever may not open it cannot let themselves in')
        self.on('', BLIND)
        self.assertEqual(self.who(), [RAVI, PRIYA], 'nor a mail from outside')
        self.on(PRIYA, BLIND)
        self.assertEqual(self.who(), [RAVI, PRIYA, BLIND])

    def test_a_colleague_s_quote_does_not_let_in_who_mailed_the_link_without_access(self):
        self.on(BLIND, RAVI)
        self.on(RAVI, BLIND, PRIYA, quoted=True)
        self.assertEqual(self.who(), [RAVI, PRIYA])
        self.on(RAVI, BLIND)
        self.assertEqual(self.who(), [RAVI, PRIYA, BLIND])

    def test_the_sender_sends_it_on_without_having_got_it(self):
        self.on(RAVI, BLIND)
        self.assertEqual(self.who(), [RAVI, BLIND])

    def test_an_address_given_again_opens_nothing_old(self):
        who_opens.sent_to(['L1'], [PRIYA])
        mail_arrivals.settle()
        self.boxes.accounts.pop(PRIYA)
        self.boxes.add(PRIYA, days=1)
        self.assertEqual(self.who(), [RAVI])

    def test_a_link_from_before_the_rule_follows_it_too(self):
        self.put('L1', boxes='{"ids": [], "wait": []}')
        self.put('old', recipients=f'{PRIYA}\nclient@outside.example')
        self.put('seed', recipients=PRIYA, token_seed='a seed')
        self.put('one', recipients=None, recipient_email=PRIYA)
        self.put('chat', chat_room='!room', recipients=PRIYA)
        self.put('two', sent_through='Chat', recipients=PRIYA)
        self.assertEqual(self.who('old'), [RAVI])
        self.assertEqual(who_opens.may_open(who_opens.SENT, 'old', PRIYA), who_opens.AGAIN, 'not looked up at an opening')
        with mock.patch.object(service, 'secret', lambda: 's' * 32):
            self.assertEqual(settle_old(self), ['old', 'seed', 'one'])
            self.assertEqual(self.rows['seed']['link_digest'], kept_files.digest(rules.token('s' * 32, 'a seed')))
        self.assertFalse(self.rows['old'].get('link_digest'), 'without a seed nothing fails')
        self.assertEqual(self.who('old'), [RAVI, PRIYA])
        self.assertEqual(self.who('one'), [RAVI, PRIYA], 'made for one address of ours, as a new link')
        who_opens.sent_to(['old'], [BLIND])
        self.assertEqual(self.who('old'), [RAVI, PRIYA, BLIND])
        self.boxes.accounts.pop(PRIYA)
        self.boxes.add(PRIYA, days=1)
        self.assertEqual(self.who('old'), [RAVI, BLIND], 'the address belongs to somebody else now')

    def test_a_record_that_can_no_longer_be_saved_is_settled_all_the_same(self):
        """Its contact, its project or its mail may be gone since; Frappe then refuses to save it."""
        self.put('old', recipients=PRIYA, contact='gone')
        with mock.patch.object(service, '_save', side_effect=ValueError('Could not find Contact')), \
                mock.patch.object(kept_files, 'write', side_effect=ValueError):
            settle_old(self)
        self.assertEqual((self.who('old'), self.rows['old']['boxes_wait'], self.rows['old']['contact']), ([RAVI, PRIYA], 0, 'gone'))

    def test_nobody_can_say_is_not_no(self):
        who_opens.sent_to(['L1'], [PRIYA])
        self.boxes.away = True
        self.boxes.changed()
        self.assertEqual(who_opens.may_open(who_opens.SENT, 'L1', PRIYA), who_opens.AGAIN)
        self.assertIsNone(who_opens.may_open(who_opens.SENT, 'L1', RAVI), 'the sender needs nobody asked')

    def test_an_outsiders_link_follows_the_same_mails_link_for_our_own_people(self):
        same = {'mail_sending': 'S1', 'file_id': 'f', 'sha256': 'x'}
        outside = hashlib.sha256(b'the outsider').hexdigest()
        self.put('Out', inside_only=0, link_digest=outside, **same)
        self.put('Other file', link_digest='-', **dict(same, sha256='y'))
        self.assertEqual(self.who('Out'), [RAVI], 'the mail went to outsiders only')
        self.put('L1', link_digest=self.digest, **same)
        who_opens.sent_to(['L1'], [PRIYA])
        self.assertEqual(self.who('Out'), [RAVI, PRIYA])
        self.digest = outside
        self.on(PRIYA, BLIND)       # the outsider's answer, with the link in it, sent on by somebody who may open it
        self.assertEqual((self.who('Out'), self.who('L1')), ([RAVI, PRIYA, BLIND],) * 2)
        self.assertEqual(self.who('Other file'), [RAVI])

    def test_a_chat_file_is_no_business_of_this_rule(self):
        self.put('chat', chat_room='!room')
        self.put('two', sent_through='Chat', chat_private='{}', recipients=PRIYA, boxes=mail_boxes.fresh([PRIYA], time.time()))
        for name in ('chat', 'two', 'gone'):
            self.assertEqual(who_opens.may_open(who_opens.SENT, name, PRIYA), who_opens.NO, name)
            self.assertEqual(who_opens.may_open(who_opens.SENT, name, RAVI), who_opens.NO, name)

    def test_many_at_once_ask_for_the_person_once(self):
        who_opens.sent_to(['L1'], [PRIYA])
        _, (link,) = self.arrive(to=(RAVI,))
        kept = self.kept()[0]['name']
        asked = []
        with mock.patch.object(mail_boxes, 'login_of', lambda user: asked.append(user) or user):
            found = who_opens.may_open_many([(who_opens.SENT, 'L1'), (who_opens.KEPT, kept), (who_opens.KEPT, 'gone')], PRIYA)
        self.assertEqual((found, asked), ({'L1': None, kept: who_opens.NO, 'gone': who_opens.NO}, [PRIYA]))


if __name__ == '__main__':
    unittest.main()

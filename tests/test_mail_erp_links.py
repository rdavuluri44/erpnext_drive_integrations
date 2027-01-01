"""Files in mail and on ERP records (P17, P20): the rules (`file_links.mail_rules`) and the real `mail_links`,
`erp_mail`, `erp_files` and `api` on the small Frappe of `test_file_links` (an in-memory table store). Drive is
stood in for at its client functions (`drive_files._propfind`, `_open`; `drive.create_space`, `ensure_folders`,
`put_file`), Frappe's own mail and upload calls at `frappe.get_attr`, and the PDF maker at `frappe.attach_print`.

These checks fail if a person gets a link to a file, or reads a file, of a record they may not read; if a
sensitive file leaves without its one-time code, or to a hidden recipient; if a payslip can be mailed to somebody else; if a full copy goes inside the company, without a listed
reason, or without its record; if Drive's address, its token or a file's place reaches an answer, a mail or a log;
if a limit does not hold; if anything answers while the switch is off; or if an ERP record's pointer does not say
what is in Drive, or its read-back hands over something else.
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_file_links as links  # noqa: E402  (its small Frappe and Drive; imported, so its tests run once, there)

links.base.utils.extract_email_id = lambda text: text
links.base.utils.add_to_date = lambda value, **more: value + links.timedelta(**more)

from erpnext_drive_integrations.drive_store import drive  # noqa: E402
from erpnext_drive_integrations.file_links import (  # noqa: E402
    api, erp_files, erp_mail, erp_queue, guards, mail_links, mail_rules, rules, service)

base, fake = links.base, links.fake
APP = ROOT / 'erpnext_drive_integrations'
SUP, OTHER_SUP, ACCOUNTS, ADMIN, RAVI = links.SUP, links.OTHER_SUP, links.ACCOUNTS, links.ADMIN, links.RAVI
BUYER = 'buyer@example.com'           # may read, write and mail purchase orders; holds no maker role
A, B, C = 'vendor@example.com', 'engineer@example.net', 'audit@example.org'
INSIDE = 'colleague@ours.example'
WORKER = 'worker@example.net'
DISK = b'the terms, on the disk'
PO, SLIP = ('Purchase Order', 'PO-0001'), ('Salary Slip', 'SLIP-0001')
PERMS, UPSTREAM, PRINTS = {}, [], []
ERP_SPACE = 'erp-space$1'

_insert, _save = base.Doc.insert, base.Doc.save


def _insert_checked(self, ignore_permissions=False):
    """Our two records are written by the service only; a Desk file row keeps the address it was given."""
    if self.doctype in (mail_rules.POINTER, mail_rules.FULL_COPY):
        assert getattr(self.flags, 'file_links_service', False), 'written around the service'
    asked = self._d.get('file_url') if self.doctype == 'File' else None
    out = _insert(self, ignore_permissions)
    if asked:
        self._d['file_url'] = asked
        self._store()
    return out


def _save_checked(self, ignore_permissions=False):
    if self.doctype == mail_rules.POINTER:
        assert getattr(self.flags, 'file_links_service', False), 'changed around the service'
        self.flags.signup_service = True
    return _save(self, ignore_permissions)


base.Doc.insert, base.Doc.save = _insert_checked, _save_checked


def has_permission(doctype, ptype='read', doc=None, user=None, throw=False):
    return ptype in PERMS.get((fake.session.user, doctype, doc), ())


def create_space(name, description):
    links.CALLS.append(('SPACE', name))
    if links.DRIVE_DOWN[0]:
        raise drive.DriveError('Drive could not be reached (ConnectionError).')
    return ERP_SPACE


def put_file(space_id, path, content, content_type='image/jpeg'):
    links.CALLS.append(('PUT', space_id, path))
    if links.DRIVE_DOWN[0]:
        raise drive.DriveError('Drive could not be reached (ConnectionError).')
    assert (space_id, path) not in links.FILES, 'a file in Drive was overwritten'
    links.FILES[(space_id, path)] = content
    return f'{space_id}!{len(links.FILES)}'


def upstream_make(**kwargs):
    UPSTREAM.append(('make', kwargs, fake.flags.erp_full_copy))
    return {'name': 'COMM-1', 'emails_not_sent_to': ''}


def upstream_upload():
    UPSTREAM.append(('upload', dict(fake.local.form_dict)))
    return {'name': 'FILE-ON-DISK'}


def attach_print(doctype, name, **more):
    PRINTS.append((doctype, name, more))
    return {'fname': f'{name}.pdf', 'fcontent': b'%PDF the purchase order as printed'}


def setup(feature=True):
    links.setup(feature)
    PERMS.clear(), UPSTREAM.clear(), PRINTS.clear()
    fake.conf['cloud_features'] = {'file_links': True, 'erp_mail_links': True} if feature else {}
    fake.has_permission = has_permission
    fake.attach_print = attach_print
    fake.get_attr = lambda path: {erp_mail.UPSTREAM: upstream_make, erp_files.UPSTREAM_UPLOAD: upstream_upload}[path]
    fake.db.set_single_value = lambda doctype, key, value: base.TABLES[doctype][doctype].update({key: value})
    fake.local.form_dict = {}
    fake.local.uploaded_file = fake.local.uploaded_filename = None
    tables = base.TABLES
    tables[mail_rules.POINTER], tables[mail_rules.FULL_COPY] = {}, {}
    tables['Purchase Order'] = {'PO-0001': {'name': 'PO-0001'}, 'PO-0002': {'name': 'PO-0002'}}
    tables['Salary Slip'] = {'SLIP-0001': {'name': 'SLIP-0001', 'employee': 'EMP-1'}}
    tables['Employee'] = {'EMP-1': {'name': 'EMP-1', 'personal_email': WORKER, 'prefered_email': WORKER, 'status': 'Active'}}
    fake.flags.erp_full_copy = None
    tables['User'][BUYER] = {'name': BUYER, 'email': BUYER, 'enabled': 1, 'user_type': 'System User'}
    base.ROLES[BUYER] = ['Purchase User']
    for user in (BUYER, SUP):
        PERMS[(user, *PO)] = ('read', 'write', 'email')
    PERMS[(ACCOUNTS, *SLIP)] = ('read', 'write', 'email')
    PERMS[(BUYER, 'File', 'DISK-1')] = ('read',)
    tables['File']['DISK-1'] = {'name': 'DISK-1', 'file_name': 'terms.pdf', 'file_url': '/private/files/terms.pdf'}
    links.set_settings(erp_record_types='Purchase Order\nSalary Slip')


def upload(user=BUYER, record=PO, name='drawing.pdf', content=b'%PDF the drawing, revision B'):
    """A file attached to an ERP record, as Frappe's upload call hands it to `attach`."""
    base.as_user(user)
    fake.local.uploaded_file, fake.local.uploaded_filename = content, name
    try:
        return erp_files.attach(doctype=record[0], docname=record[1])
    finally:
        fake.local.uploaded_file = fake.local.uploaded_filename = None


def code():
    return fake.local.response.get('code')


def request_id(tag='r'):
    return f'req-{tag}-{len(links.KEPT):04d}-' + 'x' * 16


def link_rows():
    return sorted(base.TABLES[rules.DOCTYPE].values(), key=lambda row: row['modified'])


def mail(user=BUYER, record=PO, attachments=(), recipients=f'{A}, Site Engineer <{B}>', **more):
    base.as_user(user)
    UPSTREAM.clear()
    args = dict(doctype=record[0], name=record[1], content='<p>Please find the order.</p>', subject='Order',
                recipients=recipients, send_email='1', attachments=json.dumps(list(attachments)), cmd=erp_mail.UPSTREAM)
    args.update(more)
    answer = erp_mail.make(**args)
    return answer, (UPSTREAM[-1][1] if UPSTREAM else None)


class Site(links.Site):
    def setUp(self):
        super().setUp()
        setup()
        for patch in (mock.patch.object(drive, 'create_space', create_space),
                      mock.patch.object(drive, 'ensure_folders', lambda space_id, folder: None),
                      mock.patch.object(erp_queue, 'bytes_of', lambda file: DISK),
                      mock.patch.object(drive, 'put_file', put_file)):
            patch.start()
            self.addCleanup(patch.stop)

    def refused(self, call, wanted, exc=None):
        with self.assertRaises(exc or Exception, msg=wanted):
            call()
        self.assertEqual(code(), wanted)


class Rules(unittest.TestCase):
    def test_recipients_are_read_from_lists_and_text_and_a_wrong_one_is_refused(self):
        self.assertEqual(mail_rules.addresses(f'{A}; Site Engineer <{B.upper()}>', [A, C], None), [A, B, C])
        with self.assertRaises(rules.LinkError) as refused:
            mail_rules.addresses('not an address')
        self.assertEqual(refused.exception.code, 'email_invalid')
        many = [f'person{i}@example.com' for i in range(30)]
        self.assertLessEqual(len(mail_rules.whom(many)), rules.FOR_WHOM_MAX)
        self.assertEqual(rules.for_whom(mail_rules.whom(many)), mail_rules.whom(many), 'it fits the link\'s field')
        self.assertIn('more', mail_rules.whom(many))

    def test_one_link_for_the_mail_or_one_for_each_recipient_when_a_code_is_needed(self):
        self.assertEqual(mail_rules.plan([A, B], [C], False, 20), [[A, B, C]])
        self.assertEqual(mail_rules.plan([A, B], [], True, 20), [[A], [B]],
                         'the code goes to one address, so the link is for one')
        for args, wanted in ((([A], [C], True, 20), 'sensitive_bcc'), (([], [], False, 20), 'recipients_needed'),
                             (([A, B], [C], False, 2), 'too_many_recipients')):
            with self.assertRaises(rules.LinkError) as refused:
                mail_rules.plan(*args)
            self.assertEqual(refused.exception.code, wanted)

    def test_a_full_copy_needs_the_admins_lists_a_reason_a_note_and_only_outside_recipients(self):
        reasons, ours = ['Notice under the contract'], mail_rules.domains('Ours.Example\n@example.io\nnot a domain')
        self.assertEqual(ours, ['ours.example', 'example.io'])
        ok = ([A], 'Notice under the contract', 'Clause 14 asks for the document itself.', reasons, ours)
        self.assertEqual(mail_rules.full_copy(*ok)[0], 'Notice under the contract')
        for change, wanted in (({3: []}, 'legal_copy_not_set_up'), ({4: []}, 'legal_copy_not_set_up'),
                               ({1: 'Because'}, 'legal_reason_needed'), ({1: ''}, 'legal_reason_needed'),
                               ({2: 'no'}, 'legal_note_needed'), ({2: 'x' * 501}, 'legal_note_needed'),
                               ({0: [A, INSIDE]}, 'legal_copy_inside'),
                               ({0: ['x@mail.ours.example']}, 'legal_copy_inside'), ({0: []}, 'recipients_needed')):
            args = list(ok)
            for index, value in change.items():
                args[index] = value
            with self.assertRaises(rules.LinkError, msg=change) as refused:
                mail_rules.full_copy(*args)
            self.assertEqual(refused.exception.code, wanted, change)
        self.assertTrue(mail_rules.outside('x@notours.example', ours), 'a look-alike domain is outside')

    def test_the_folder_rule_keeps_every_file_inside_its_records_folder(self):
        self.assertEqual(mail_rules.folder('Purchase Order', 'PO-0001'), 'Purchase Order/PO-0001')
        path = mail_rules.file_path('Purchase Order', '../../other', '../x/..\\evil name?.pdf', 'ab12')
        self.assertEqual(drive.clean_path(path), path)
        self.assertEqual(path.count('/'), 2, 'record type, record, file: nothing climbs out')
        self.assertTrue(path.startswith('Purchase Order/'))
        self.assertFalse(mail_rules.listed('Purchase Order', ''), 'the list starts empty')
        self.assertEqual(rules.TEXT_SETTING['erp_record_types']['default'], '')
        self.assertTrue(mail_rules.listed('Purchase Order', 'Sales Order\nPurchase Order'))

    def test_only_our_own_read_address_is_a_pointer(self):
        self.assertEqual(mail_rules.pointer_of(mail_rules.read_url('abc123def4')), 'abc123def4')
        for other in ('/private/files/a.pdf', 'https://example.com' + mail_rules.read_url('abc123def4'),
                      mail_rules.READ_URL + 'abc123&x=1', mail_rules.READ_URL, None):
            self.assertIsNone(mail_rules.pointer_of(other), other)

    def test_what_goes_into_the_mail_is_escaped(self):
        item = {'file_name': '<b>plan</b>.pdf', 'size': 2048, 'address': 'https://erp.example.com/file-link#abc"x',
                'valid_text': 'This link is valid for 30 days, until 4 January 2027.', 'needs_code': True, 'for': [A]}
        block = mail_rules.links_html([item])
        self.assertNotIn('<b>plan', block)
        self.assertNotIn('abc"x', block)
        self.assertIn('This link is valid for 30 days', block)
        self.assertIn('one-time code', block)
        self.assertIn(item['address'], mail_rules.links_text([item]))


class MailLinks(Site):
    def ask(self, user=SUP, **more):
        base.as_user(user)
        args = dict(project='PROJ-1', path=links.PLAN, to=[A, B], request_id=request_id('mail'))
        args.update(more)
        return api.mail_links(**args)

    def test_an_ordinary_file_gets_one_link_for_the_mails_recipients_with_the_validity_line(self):
        answer = self.ask(cc=C)
        self.assertEqual(len(answer['links']), 1)
        link = answer['links'][0]
        self.assertEqual((link['for'], link['needs_code']), ([A, B, C], False))
        self.assertTrue(link['address'].startswith('https://erp.example.com/file-link#'))
        self.assertEqual(link['valid_text'], 'This link is valid for 30 days, until 1 January 2027.')
        for ready in (answer['text'], answer['html']):
            self.assertIn(link['address'], ready)
            self.assertIn(link['valid_text'], ready)
        row = link_rows()[0]
        self.assertEqual((row['sent_through'], row['recipients'], row['made_by']), ('Mail', f'{A}\n{B}\n{C}', SUP),
                         'the link keeps what it was sent through and to whom')
        # The link works for a recipient.
        links.visitor()
        self.assertTrue(links.public.look(link['address'].split('#')[1])['ok'])

    def test_the_kept_answer_holds_no_address_and_a_resend_makes_no_second_link(self):
        rid = request_id('same')
        first, again = self.ask(request_id=rid), self.ask(request_id=rid)
        self.assertEqual(first['links'][0]['link'], again['links'][0]['link'])
        self.assertEqual(first['links'][0]['address'], again['links'][0]['address'])
        self.assertEqual(len(link_rows()), 1)
        secret = first['links'][0]['address'].split('#')[1]
        self.assertNotIn(secret, links.everything_kept(), 'the secret is kept nowhere')

    def test_a_sensitive_file_gets_one_link_for_each_recipient_and_always_asks_for_the_code(self):
        answer = self.ask(path=links.PAYSLIP, needs_code='0')
        self.assertEqual([(link['for'], link['needs_code']) for link in answer['links']], [([A], True), ([B], True)])
        self.assertEqual([(row['recipient_email'], row['needs_code']) for row in link_rows()], [(A, 1), (B, 1)])
        self.assertIn(f'(for {A})', answer['text'])
        # Without the code nothing is handed over, and the code goes to that recipient only.
        links.visitor()
        token = answer['links'][0]['address'].split('#')[1]
        self.assertEqual(links.public.download(token)['code'], 'code_needed')
        links.public.send_code(token)
        self.assertEqual(links.MAILS[-1]['to'], (A,))
        # A hidden recipient gets no link to a sensitive file, and an ordinary file takes a code when asked.
        self.refused(lambda: self.ask(path=links.PAYSLIP, bcc=C), 'sensitive_bcc')
        asked = self.ask(needs_code=1)
        self.assertEqual([link['needs_code'] for link in asked['links']], [True, True])

    def test_nobody_links_a_file_they_may_not_read_or_without_a_maker_role(self):
        before = len(link_rows())
        self.refused(lambda: self.ask(user=OTHER_SUP), 'no_access', fake.PermissionError)
        self.refused(lambda: self.ask(path='North Yard/../South Gate/gate.pdf'), 'path_invalid')
        self.refused(lambda: self.ask(user=RAVI), 'not_allowed', fake.PermissionError)
        self.refused(lambda: self.ask(user='Guest'), 'not_signed_in', fake.AuthenticationError)
        # A Drive-kept file of an ERP record: only for someone who may read that record.
        pointer = upload()['attachment']
        self.refused(lambda: self.ask(user=OTHER_SUP, project=None, path=None, attachment=pointer), 'no_access',
                     fake.PermissionError)
        self.refused(lambda: self.ask(project=None, path=None, attachment='no-such-pointer'), 'not_found',
                     fake.DoesNotExistError)
        self.assertEqual(len(link_rows()), before)
        answer = self.ask(project=None, path=None, attachment=pointer)
        self.assertEqual(answer['links'][0]['file_name'], 'drawing.pdf')
        self.assertEqual((link_rows()[-1]['reference_doctype'], link_rows()[-1]['reference_name']), PO)

    def test_the_limits_hold(self):
        links.set_settings(mail_recipients_max=2)
        self.refused(lambda: self.ask(cc=C), 'too_many_recipients')
        self.refused(lambda: self.ask(to=[]), 'recipients_needed')
        self.refused(lambda: self.ask(to='someone'), 'email_invalid')
        # Every link counts against the person's links of the day, one for each recipient of a sensitive file.
        links.set_settings(links_per_person_day=3)
        self.ask(path=links.PAYSLIP)
        self.ask()
        self.refused(lambda: self.ask(), 'rate_limited')

    def test_a_full_copy_from_a_mail_client_is_recorded_once_and_only_for_outside_recipients(self):
        ask = lambda **more: (base.as_user(SUP), api.mail_full_copy(**dict(dict(  # noqa: E731
            project='PROJ-1', path=links.PLAN, to=[A], reason='Notice under the contract',
            note='Clause 14 asks for the document itself.', request_id=request_id('copy')), **more)))[1]
        self.refused(ask, 'legal_copy_not_set_up')
        links.set_settings(legal_reasons='Notice under the contract', company_mail_domains='ours.example')
        self.refused(lambda: ask(to=[A, INSIDE]), 'legal_copy_inside', fake.PermissionError)
        self.refused(lambda: ask(reason='I want to'), 'legal_reason_needed')
        self.refused(lambda: ask(note=''), 'legal_note_needed')
        base.as_user(OTHER_SUP)
        self.refused(lambda: api.mail_full_copy(project='PROJ-1', path=links.PLAN, to=[A],
                                                reason='Notice under the contract', note='Clause 14 asks for it.',
                                                request_id=request_id('copy')), 'no_access', fake.PermissionError)
        self.assertEqual(base.TABLES[mail_rules.FULL_COPY], {})
        rid = request_id('copy')
        answer, again = ask(request_id=rid), ask(request_id=rid)
        self.assertEqual(answer['record'], again['record'])
        self.assertEqual(answer['sha256'], links.sha(links.FILES[(links.SPACE, links.PLAN)]))
        (row,) = base.TABLES[mail_rules.FULL_COPY].values()
        self.assertEqual((row['sent_by'], row['recipients'], row['reason'], row['sent_through']),
                         (SUP, A, 'Notice under the contract', 'Mail'))
        self.assertIn(answer['sha256'], row['files'])


class ErpFiles(Site):
    def test_an_attached_file_lives_in_drive_and_the_record_keeps_a_pointer(self):
        content = b'%PDF the drawing, revision B'
        answer = upload(content=content)
        (pointer,) = base.TABLES[mail_rules.POINTER].values()
        self.assertEqual((pointer['reference_doctype'], pointer['reference_name'], pointer['file_name'],
                          pointer['size'], pointer['sha256'], pointer['space_id'], pointer['attached_by'],
                          pointer['kind']),
                         (*PO, 'drawing.pdf', len(content), links.sha(content), ERP_SPACE, BUYER, 'Attachment'))
        self.assertTrue(pointer['path'].startswith('Purchase Order/PO-0001/'))
        self.assertTrue(pointer['path'].endswith('-drawing.pdf'))
        self.assertTrue(pointer['file_id'])
        self.assertEqual(links.FILES[(ERP_SPACE, pointer['path'])], content, 'the file is in Drive')
        # The Desk's file row points at the signed-in call, not at a file on the ERP's disk.
        row = base.TABLES['File'][answer['name']]
        self.assertEqual(row['file_url'], mail_rules.READ_URL + pointer['name'])
        self.assertEqual((row['attached_to_doctype'], row['attached_to_name'], row['is_private']), (*PO, 1))
        self.assertNotIn('content', row)
        self.assertEqual(answer['file_url'], row['file_url'])
        # Nothing of Drive's place in the answers.
        listed = erp_files.attachments(*PO)
        self.assertEqual([a['attachment'] for a in listed['attachments']], [pointer['name']])
        for said in (json.dumps(answer), json.dumps(listed)):
            for secret in (ERP_SPACE, pointer['path'], pointer['file_id'], links.DRIVE_URL, links.DRIVE_TOKEN):
                self.assertNotIn(secret, said)
        # The space is made once.
        upload(name='second.pdf')
        self.assertEqual([c for c in links.CALLS if c[0] == 'SPACE'], [('SPACE', mail_rules.SPACE_NAME)])
        # Two files of the same name never overwrite each other (put_file above refuses an overwrite).
        upload(), upload()

    def test_the_read_back_is_for_people_who_may_read_the_record_and_hands_over_exactly_what_was_attached(self):
        content = b'%PDF the drawing, revision B'
        pointer = upload(content=content)['attachment']
        base.as_user(SUP)
        self.assertEqual(erp_files.read(pointer), ('file', 'drawing.pdf', len(content), content))
        for user, wanted, exc in ((ACCOUNTS, 'no_access', fake.PermissionError),
                                  (ADMIN, 'no_access', fake.PermissionError),
                                  ('Guest', 'not_signed_in', fake.AuthenticationError)):
            base.as_user(user)
            self.refused(lambda: erp_files.read(pointer), wanted, exc)
            self.refused(lambda: erp_files.attachments(*PO), wanted, exc)
        base.as_user(SUP)
        self.refused(lambda: erp_files.read('../' + pointer), 'not_found', fake.DoesNotExistError)
        self.refused(lambda: erp_files.attachments('Purchase Order', 'PO-9999'), 'record_not_found',
                     fake.DoesNotExistError)
        # Changed in Drive behind the ERP's back: not handed over.
        path = base.TABLES[mail_rules.POINTER][pointer]['path']
        links.FILES[(ERP_SPACE, path)] = b'%PDF something else entirely!!'
        self.refused(lambda: erp_files.read(pointer), 'file_changed')
        del links.FILES[(ERP_SPACE, path)]
        self.refused(lambda: erp_files.read(pointer), 'file_not_found', fake.DoesNotExistError)
        links.DRIVE_DOWN[0] = True
        self.refused(lambda: erp_files.read(pointer), 'drive_unavailable')
        logged = json.dumps([str(entry) for entry in base.LOGGED])
        for secret in (links.DRIVE_URL, links.DRIVE_TOKEN, ERP_SPACE, path):
            self.assertNotIn(secret, logged)
        self.assertEqual(self.sent, [('drawing.pdf', len(content), content)], 'only the right file was sent')

    def test_who_may_attach_what(self):
        self.refused(lambda: upload(user=ACCOUNTS), 'no_access', fake.PermissionError)
        self.refused(lambda: upload(user='Guest'), 'not_signed_in', fake.AuthenticationError)
        self.refused(lambda: upload(record=('Purchase Order', 'PO-9999')), 'record_not_found',
                     fake.DoesNotExistError)
        self.refused(lambda: upload(record=('Sales Order', 'SO-1')), 'record_type_not_listed')
        self.refused(lambda: upload(content=b''), 'file_needed')
        links.set_settings(erp_attachment_max_mb=1)
        self.refused(lambda: upload(content=b'x' * (1024 * 1024 + 1)), 'file_too_large')
        links.set_settings(erp_attachments_per_person_day=2)
        upload(), upload()
        self.refused(upload, 'rate_limited')
        self.assertEqual(len(base.TABLES[mail_rules.POINTER]), 2)
        links.DRIVE_DOWN[0] = True
        self.refused(lambda: upload(user=SUP), 'drive_unavailable')
        self.assertEqual(len(base.TABLES[mail_rules.POINTER]), 2, 'no pointer without its file')

    def test_the_upload_call_goes_to_drive_only_for_a_listed_record_type_and_is_frappes_own_otherwise(self):
        def sent(user=BUYER, **form):
            base.as_user(user)
            UPSTREAM.clear()
            fake.local.form_dict = dict(form)
            erp_files.upload_file()
            return UPSTREAM[-1][1].get('method')
        po = dict(doctype='Purchase Order', docname='PO-0001')
        self.assertEqual(sent(**po), erp_files.ATTACH)
        for form in (dict(po, fieldname='image'), dict(po, file_url='https://example.com/a.pdf'),
                     dict(po, library_file_name='DISK-1'), dict(doctype='Purchase Order', docname='new-purchase-1'),
                     dict(doctype='Sales Order', docname='SO-1'), dict(doctype='Purchase Order'), {}):
            self.assertIsNone(sent(**form), form)
        self.assertEqual(sent(method='some.other.call', **po), 'some.other.call', 'a named method is left alone')
        # Frappe then calls `attach` without arguments: the record is read from the request's form.
        fake.local.form_dict = dict(po, method=erp_files.ATTACH)
        fake.local.uploaded_file, fake.local.uploaded_filename = b'%PDF from the form', 'form.pdf'
        answer = erp_files.attach()
        fake.local.uploaded_file = fake.local.uploaded_filename = None
        pointer = base.TABLES[mail_rules.POINTER][answer['attachment']]
        self.assertEqual((pointer['reference_doctype'], pointer['reference_name']), PO)
        fake.local.form_dict = dict(doctype='Salary Slip', docname='SLIP-0001')
        self.refused(lambda: upload(record=(None, None)), 'no_access', fake.PermissionError)
        self.assertIsNone(sent(user='Guest', **po))
        links.set_settings(erp_record_types='')
        self.assertIsNone(sent(**po), 'the list starts empty: nothing goes to Drive')
        links.set_settings(erp_record_types='Purchase Order')
        fake.conf['cloud_features'] = {}
        self.assertIsNone(sent(**po), 'the switch is off')

    def test_a_file_row_deleted_in_the_desk_marks_the_pointer_removed_and_the_file_stays(self):
        answer = upload()
        pointer = answer['attachment']
        path = base.TABLES[mail_rules.POINTER][pointer]['path']
        row = base.get_doc('File', answer['name'])
        copy = base.Doc({'doctype': 'File', 'name': 'COPY-1', 'file_url': row.file_url})
        base.as_user(SUP)
        erp_files.file_removed(copy)
        self.assertFalse(base.TABLES[mail_rules.POINTER][pointer]['removed'], 'a copy of the row is not the row')
        erp_files.file_removed(base.Doc({'doctype': 'File', 'name': 'DISK-1', 'file_url': '/private/files/t.pdf'}))
        erp_files.file_removed(row)
        kept = base.TABLES[mail_rules.POINTER][pointer]
        self.assertEqual((kept['removed'], kept['removed_by']), (1, SUP))
        self.assertIn((ERP_SPACE, path), links.FILES, 'the file stays in Drive')
        self.refused(lambda: erp_files.read(pointer), 'not_found', fake.DoesNotExistError)
        self.assertEqual(erp_files.attachments(*PO), {'attachments': []})


class ErpMail(Site):
    """What is checked while a person writes the mail. That its files become links: tests/test_erp_queue.py and tools/new_site/erp_mails.py."""

    def test_the_mail_goes_to_frappe_as_it_is_and_the_queue_makes_the_links(self):
        attached = upload()
        answer, given = mail(attachments=[attached['name'], 'DISK-1'], print_format='Standard')
        self.assertEqual(answer['name'], 'COMM-1')
        self.assertEqual((given['attachments'], given['print_format'], given['content']),
                         (json.dumps([attached['name'], 'DISK-1']), 'Standard', '<p>Please find the order.</p>'))
        self.assertNotIn('cmd', given)
        self.assertEqual((link_rows(), PRINTS, UPSTREAM[-1][2]), ([], [], None))
        # Three files for two recipients are six links of this person's day.
        links.set_settings(erp_mail_links_per_person_day=11)
        self.refused(lambda: mail(attachments=[attached['name'], 'DISK-1'], print_format='Standard'), 'rate_limited')

    def test_nobody_mails_a_file_they_may_not_read_or_a_record_they_may_not_mail(self):
        slip = upload(user=ACCOUNTS, record=SLIP, name='november.pdf', content=b'%PDF pay')
        own = upload()
        # The buyer names the salary slip's file among a purchase order's attachments, or somebody's file on the disk.
        self.refused(lambda: mail(attachments=[own['name'], slip['name']]), 'no_access', fake.PermissionError)
        self.refused(lambda: mail(attachments=[{'fid': slip['name']}]), 'no_access', fake.PermissionError)
        PERMS.pop((BUYER, 'File', 'DISK-1'))
        self.refused(lambda: mail(attachments=['DISK-1']), 'no_access', fake.PermissionError)
        self.refused(lambda: mail(attachments=['NO-SUCH']), 'not_found', fake.DoesNotExistError)
        # Read, but not mail.
        PERMS[(OTHER_SUP, *PO)] = ('read',)
        self.refused(lambda: mail(user=OTHER_SUP, attachments=[own['name']]), 'no_access', fake.PermissionError)
        self.refused(lambda: mail(user=OTHER_SUP, print_format='Standard'), 'no_access', fake.PermissionError)
        self.refused(lambda: mail(user='Guest', attachments=[own['name']]), 'not_signed_in', fake.AuthenticationError)
        links.set_settings(mail_files_max=1)
        self.refused(lambda: mail(attachments=[own['name']], print_format='Standard'), 'too_many_files')
        links.set_settings(mail_recipients_max=1)
        self.refused(lambda: mail(attachments=[own['name']]), 'too_many_recipients')
        self.assertEqual((UPSTREAM, link_rows(), PRINTS), ([], [], []), 'nothing was sent, linked or printed')

    def test_a_payslip_goes_to_nobody_but_its_employee(self):
        attached = upload(user=ACCOUNTS, record=SLIP, name='november.pdf', content=b'%PDF pay')
        for how in ({'attachments': [attached['name']]}, {'print_format': 'Standard'}):
            for people in ({'recipients': A}, {'recipients': f'{WORKER}, {A}'}, {'recipients': WORKER, 'bcc': INSIDE}, {'recipients': ACCOUNTS}):
                self.refused(lambda: mail(user=ACCOUNTS, record=SLIP, **how, **people), 'payslip_other', fake.PermissionError)
            _, given = mail(user=ACCOUNTS, record=SLIP, recipients=WORKER, **how)
            self.assertEqual(given['recipients'], WORKER)
        # Its file, put on another record's mail by somebody who may read it.
        PERMS[(ACCOUNTS, *PO)] = ('read', 'email')
        self.refused(lambda: mail(user=ACCOUNTS, attachments=[attached['name']]), 'payslip_other', fake.PermissionError)

    def test_without_the_switch_or_without_sending_the_call_is_frappes_own(self):
        attached = upload()
        for features in ({'file_links': True}, {'erp_mail_links': True}, {'file_links': True, 'erp_mail_links': 1}, {}):
            fake.conf['cloud_features'] = features
            _, given = mail(attachments=[attached['name']], print_format='Standard', legal_copy=1)
            self.assertEqual((given['attachments'], given['print_format'], given['content']),
                             (json.dumps([attached['name']]), 'Standard', '<p>Please find the order.</p>'), features)
            self.assertNotIn('legal_copy', given)
            self.assertIsNone(UPSTREAM[-1][2])
        fake.conf['cloud_features'] = {'file_links': True, 'erp_mail_links': True}
        PERMS[(BUYER, *PO)] = ('read',)
        _, given = mail(attachments=[attached['name']], send_email='0')
        self.assertEqual(given['attachments'], json.dumps([attached['name']]), 'nothing leaves: a note on the record')
        _, given = mail(attachments=[])
        self.assertEqual(link_rows(), [])

    def test_a_full_copy_goes_only_outside_with_a_listed_reason_and_its_record_has_every_file(self):
        content = b'%PDF the drawing, revision B'
        attached = upload(content=content)
        legal = dict(attachments=[attached['name'], 'DISK-1'], legal_copy='1', legal_reason='Notice under the contract',
                     legal_note='Clause 14 asks for the document itself.', recipients=A, print_format='Standard', send_me_a_copy=1)
        self.refused(lambda: mail(**legal), 'legal_copy_not_set_up')
        links.set_settings(legal_reasons='Notice under the contract', company_mail_domains='ours.example')
        self.refused(lambda: mail(**dict(legal, recipients=f'{A}, {INSIDE}')), 'legal_copy_inside', fake.PermissionError)
        self.refused(lambda: mail(**dict(legal, cc=INSIDE)), 'legal_copy_inside', fake.PermissionError)
        self.refused(lambda: mail(**dict(legal, bcc=INSIDE)), 'legal_copy_inside', fake.PermissionError)
        self.refused(lambda: mail(**dict(legal, legal_reason='Because')), 'legal_reason_needed')
        self.refused(lambda: mail(**dict(legal, legal_note='')), 'legal_note_needed')
        self.assertEqual((UPSTREAM, base.TABLES[mail_rules.FULL_COPY], PRINTS), ([], {}, []))
        _, given = mail(**legal)
        (row,) = base.TABLES[mail_rules.FULL_COPY].values()
        full = UPSTREAM[-1][2]
        whole = [('PO-0001.pdf', b'%PDF the purchase order as printed'), ('drawing.pdf', content), ('terms.pdf', DISK)]
        self.assertEqual((full['record'], full['recipients'], full['files']), (row['name'], A, whole))
        self.assertEqual(given['send_me_a_copy'], 0)
        self.assertIsNone(fake.flags.erp_full_copy, 'no other mail of this request is a full copy')
        self.assertEqual(link_rows(), [])
        self.assertEqual((row['sent_by'], row['recipients'], row['reason'], row['sent_through'], row['reference_doctype'], row['reference_name']),
                         (BUYER, A, 'Notice under the contract', 'ERP mail', *PO))
        self.assertEqual(row['files'].split('\n'), [f'{name}\t{len(data)}\t{links.sha(data)}' for name, data in whole])
        # The record is written once and never changed or deleted.
        doc = lambda new, flag: mock.Mock(flags={'file_links_service': flag}, is_new=lambda: new)  # noqa: E731
        with self.assertRaises(fake.PermissionError):
            guards.event_write(doc(False, True))
        with self.assertRaises(fake.PermissionError):
            guards.pointer_write(doc(False, False))
        with self.assertRaises(fake.PermissionError):
            guards.keep(doc(False, True))

    def test_drives_address_and_token_are_in_no_answer_mail_or_log(self):
        attached = upload()
        base.as_user(SUP)
        answer = api.mail_links(attachment=attached['attachment'], to=[A], request_id=request_id('leak'))
        _, given = mail(attachments=[attached['name']], print_format='Standard')
        pointer = base.TABLES[mail_rules.POINTER][attached['attachment']]
        said = json.dumps([answer, given, links.KEPT, [str(entry) for entry in base.LOGGED]], default=str)
        for secret in (links.DRIVE_URL, links.DRIVE_TOKEN, ERP_SPACE, pointer['path'], pointer['file_id']):
            self.assertNotIn(secret, said)
        self.assertNotIn(links.DRIVE_TOKEN, links.everything_kept())
        self.assertNotIn(links.DRIVE_URL, links.everything_kept())


class SwitchedOff(Site):
    def test_nothing_answers_while_the_switch_is_off(self):
        attached = upload()
        for features in ({}, {'file_links': False}, {'file_links': 'yes'}, {'erp_mail_links': True}):
            fake.conf['cloud_features'] = features
            base.as_user(SUP)
            for call in (lambda: api.mail_links(project='PROJ-1', path=links.PLAN, to=[A], request_id=request_id()),
                         lambda: api.mail_full_copy(project='PROJ-1', path=links.PLAN, to=[A], reason='x',
                                                    note='a note', request_id=request_id()),
                         upload, lambda: erp_files.attachments(*PO),
                         lambda: erp_files.read(attached['attachment'])):
                self.refused(call, 'not_available', fake.PermissionError)
        self.assertEqual(len(base.TABLES[mail_rules.POINTER]), 1)


class SettingsRecord(unittest.TestCase):
    def test_the_new_settings_have_limits_and_a_listed_record_type_exists(self):
        setup()
        from erpnext_drive_integrations.custom_hr import access
        from erpnext_drive_integrations.file_links.doctype.file_link_settings.file_link_settings import (
            FileLinkSettings)

        class Form(FileLinkSettings):
            def __init__(self, **values):
                self.values = values

            def get(self, key, default=None):
                return self.values.get(key, default)

            def set(self, key, value):
                self.values[key] = value

        base.TABLES['Role'] = {r: {'name': r} for r in rules.MAKER_ROLES}
        with mock.patch.object(access, 'is_owner', lambda: False):
            form = Form(erp_record_types=' Purchase Order \nPurchase Order', company_mail_domains='Ours.Example')
            form.validate()
            self.assertEqual((form.values['erp_record_types'], form.values['mail_recipients_max'],
                              form.values['erp_report_in_text'], form.values['legal_reasons']),
                             ('Purchase Order', 20, 0, ''))
            for wrong in ({'erp_record_types': 'No Such Record'}, {'company_mail_domains': 'not a domain'},
                          {'mail_recipients_max': 101}, {'mail_files_max': 0}, {'erp_attachment_max_mb': 2001},
                          {'erp_attachments_per_person_day': 0}, {'erp_report_in_text': 2}, {'erp_mail_waiting_alert_minutes': 9},
                          {'legal_reasons': '\n'.join(f'Reason {i}' for i in range(31))}):
                with self.assertRaises(fake.ValidationError, msg=wrong):
                    Form(**wrong).validate()
        self.assertEqual(rules.settings_from({'erp_report_in_text': 1})['erp_report_in_text'], 1,
                         'an administrator can put the table back')
        self.assertEqual(rules.settings_from({})['erp_report_in_text'], 0, 'nothing stored: only the link')


class Wiring(unittest.TestCase):
    NEW = ('mail_rules.py', 'mail_links.py', 'erp_mail.py', 'erp_files.py', 'erp_mail_rules.py', 'erp_senders.py')

    def test_the_two_calls_stand_in_front_of_frappes_own_and_are_in_the_register(self):
        source = (APP / 'file_links' / 'hooks.py').read_text(encoding='utf-8')
        for line in ('"frappe.core.doctype.communication.email.make": "erpnext_drive_integrations.file_links.erp_mail.make"',
                     '"upload_file": "erpnext_drive_integrations.file_links.erp_files.upload_file"',
                     '"File": {"on_trash": "erpnext_drive_integrations.file_links.erp_files.file_removed"}'):
            self.assertIn(line, source)
        register = (ROOT / 'docs/upstream-customizations.md').read_text(encoding='utf-8')
        for entry in ('### FRAPPE-38 ', '### FRAPPE-39 '):
            self.assertIn(entry, register)
        self.assertEqual(erp_files.ATTACH, 'erpnext_drive_integrations.file_links.erp_files.attach')
        self.assertTrue(mail_rules.READ_URL.startswith('/api/method/erpnext_drive_integrations.file_links.erp_files.read?'))

    def test_no_commit_and_no_sleep_in_a_request_and_the_rules_run_without_frappe(self):
        for name in self.NEW:
            text = (APP / 'file_links' / name).read_text(encoding='utf-8')
            self.assertNotIn('frappe.db.commit(', text, name)
            self.assertNotIn('sleep(', text, name)
        self.assertNotIn('import frappe', (APP / 'file_links' / 'mail_rules.py').read_text(encoding='utf-8'))

    def test_the_two_records_are_read_only_in_the_desk_and_guarded(self):
        for folder, call in (('drive_attachment', 'guards.pointer_write(self)'),
                             ('full_copy_record', 'guards.event_write(self)')):
            source = (APP / 'file_links' / 'doctype' / folder / f'{folder}.py').read_text(encoding='utf-8')
            self.assertIn(call, source)
            self.assertIn('guards.keep(self)', source)
            record = json.loads((APP / 'file_links' / 'doctype' / folder / f'{folder}.json').read_text(encoding='utf-8'))
            self.assertEqual(record['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1}])
            for field in record['fields']:
                if field['fieldtype'] not in ('Section Break', 'Column Break'):
                    self.assertEqual(field.get('read_only'), 1, field['fieldname'])
        names = [f['fieldname'] for f in json.loads((APP / 'file_links/doctype/drive_attachment/drive_attachment.json')
                                                    .read_text(encoding='utf-8'))['fields']]
        for name in ('space_id', 'path', 'file_id', 'file_name', 'size', 'sha256', 'reference_doctype', 'reference_name'):
            self.assertIn(name, names)
        self.assertNotIn('content', names)
        settings = json.loads((APP / 'file_links/doctype/file_link_settings/file_link_settings.json')
                              .read_text(encoding='utf-8'))
        fields = [f['fieldname'] for f in settings['fields']]
        for spec in rules.SETTINGS + rules.TEXT_SETTINGS:
            self.assertIn(spec['key'], fields)

    def test_the_readme_and_the_guides_list_every_setting_and_refusal_code(self):
        readme = (APP / 'file_links' / 'README.md').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/guides/files-and-links.md').read_text(encoding='utf-8')
        mail_guide = (ROOT / 'docs/guides/mail.md').read_text(encoding='utf-8')
        sources = ''.join((APP / 'file_links' / name).read_text(encoding='utf-8') for name in self.NEW)
        for code_ in sorted(set(mail_rules.MESSAGES) | {'record_not_found', 'no_access', 'not_found'}):
            self.assertIn(f'`{code_}`', readme, code_)
            self.assertIn(f'`{code_}`', guide, code_)
            self.assertIn(code_, sources, code_)
        for key in ('erp_record_types', 'company_mail_domains', 'legal_reasons', 'erp_report_in_text', 'erp_mail_waiting_alert_minutes',
                    'mail_recipients_max', 'mail_files_max'):
            self.assertIn(f'`{key}`', guide, key)
        for word in ('erp_mail_links', 'mail_links', 'legal_reasons'):
            self.assertIn(word, mail_guide, word)
        self.assertIn('tests/test_mail_erp_links.py', (ROOT / 'modules.json').read_text(encoding='utf-8'))
        sop = (ROOT / 'docs/sop/legal-copy-by-email.md').read_text(encoding='utf-8')
        self.assertIn('legal_reasons', sop)


class OwnDataMail(unittest.TestCase):
    """"Download your data" goes to the account's mail address, which need not be the account's name (Frappe 16.69.1 tells the two apart)."""

    def test_it_goes_to_the_address_and_never_to_the_name(self):
        sent, kept = [], mock.MagicMock()
        kept.name, kept.file_url = 'F1', '/private/files/data.json'
        given = dict(formatdate=str, getdate=str, get_url=lambda path='': 'https://erp.example.com' + path,
                     get_email_address=lambda user: {'ravi.k': RAVI}[user], get_user_display_id=lambda user: {'ravi.k': RAVI}[user])
        with mock.patch.multiple(base.utils, create=True, **given), mock.patch.dict(sys.modules):
            sys.modules.pop('erpnext_drive_integrations.file_links.erp_senders', None)
            from erpnext_drive_integrations.file_links import erp_senders
            request = type('Request', (erp_senders.OwnData,), dict(user='ravi.k', user_name='Ravi K', name='PDR-1', doctype='Personal Data Download Request',
                                                                   db_set=lambda self, *a: None))()
            with mock.patch.multiple(fake, create=True, get_doc=lambda values: kept, sendmail=lambda **mail: sent.append(mail), _=str, db=mock.MagicMock()), \
                    mock.patch.object(fake.local, 'site', 'erp.example.com', create=True), mock.patch.object(erp_senders.erp_mail, 'on', lambda: True):
                request.generate_file_and_send_mail({'mine': 1})
        self.assertEqual([m['recipients'] for m in sent], [RAVI])
        self.assertEqual(sent[0]['args']['link'], 'https://erp.example.com/private/files/data.json')
        self.assertNotIn('ravi.k', str(sent[0]))


if __name__ == '__main__':
    unittest.main()

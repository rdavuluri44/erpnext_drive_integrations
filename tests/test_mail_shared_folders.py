"""integrations/mail/shared_folders.py: a shared mailbox never stays without Drafts or Sent, and nobody gets two."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'integrations/mail'))
import shared_folders as tool  # noqa: E402
import stalwart_bootstrap  # noqa: E402


class Server:
    def __init__(self, **boxes):
        self.boxes = {name: [dict(row, id=f'{name}{n}') for n, row in enumerate(rows)] for name, rows in boxes.items()}
        self.writes = []

    def call(self, method, args, using=None):
        if method == 'x:Account/get':
            return {'list': [{'id': name, '@type': 'Group', 'name': name, 'emailAddress': f'{name}@example.com', 'roles': {'@type': 'Default'}}
                             for name in self.boxes] + [{'id': 'asha', '@type': 'User', 'name': 'asha', 'roles': {'@type': 'User'}}]}
        rows = self.boxes[args['accountId']]
        if method == 'Mailbox/get':
            return {'list': [dict(row) for row in rows]}
        self.writes.append(args)
        for row in args.get('create', {}).values():
            rows.append(dict(row, id=f'new{len(rows)}'))
        for ident, change in args.get('update', {}).items():
            next(row for row in rows if row['id'] == ident).update(change)
        return {}


INBOX, DRAFTS, SENT = ({'name': n, 'role': r} for n, r in (('Inbox', 'inbox'), ('Entwurf', 'drafts'), ('Gesendet', 'sent')))


class Folders(unittest.TestCase):
    def test_known_by_the_role_not_by_the_name(self):
        server = Server(hr=[INBOX, DRAFTS, SENT])
        self.assertEqual((tool.make(server, 'hr'), server.writes), ([], []))
        self.assertEqual(tool.missing([INBOX, {'name': 'Drafts'}, {'name': 'Sent Items'}]), ['drafts', 'sent'])

    def test_what_is_missing_is_made_once(self):
        server = Server(hr=[INBOX, DRAFTS])
        self.assertEqual((tool.make(server, 'hr'), tool.make(server, 'hr')), (['sent'], []))
        self.assertEqual([(r['name'], r['role']) for r in server.boxes['hr'][2:]], [('Sent Items', 'sent')])

    def test_a_folder_of_that_name_gets_the_role_instead_of_a_second_one(self):
        inner = {'name': 'Sent Items', 'parentId': 'hr0'}
        server = Server(hr=[INBOX, DRAFTS, inner, {'name': 'SENT'}])
        tool.make(server, 'hr')
        self.assertEqual([r.get('role') for r in server.boxes['hr']], ['inbox', 'drafts', None, 'sent'])

    def test_a_refusal_is_not_taken_for_done(self):
        server = Server(hr=[INBOX])
        with mock.patch.object(server, 'call', lambda method, args, using=None: {'list': [INBOX]}), self.assertRaises(RuntimeError):
            tool.make(server, 'hr')

    def test_the_check_lists_and_writes_nothing(self):
        server = Server(hr=[INBOX, DRAFTS], site=[INBOX, DRAFTS, SENT])
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / 'p.json'
            profile.write_text(json.dumps({'admin_url': 'x', 'recovery_credential': 'a:b'}))

            def run(command):
                out = io.StringIO()
                with mock.patch.object(stalwart_bootstrap, 'Client', lambda *a: server), contextlib.redirect_stdout(out):
                    return tool.main([command, '--profile', str(profile)]), json.loads(out.getvalue())
            self.assertEqual(run('check'), (1, {'shared_mailboxes': 2, 'without': {'hr@example.com': ['sent']}}))
            self.assertEqual(server.writes, [])
            self.assertEqual(run('make'), (0, {'made': {'hr@example.com': ['sent']}}))
            self.assertEqual(run('check')[0], 0)


if __name__ == '__main__':
    unittest.main()

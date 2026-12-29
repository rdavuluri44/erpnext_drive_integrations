"""File cards (P182): the real calls on the small Frappe of `test_mail_sending`, and the real picture maker in its own process.

These checks fail if a card or a picture says anything of a file its reader may not open; if one bad id spoils the others; if a refusal of a
picture can pass for a file; if a name decides what a file is; if many large files keep others waiting; or if a file that takes over the picture
maker can reach a file, the network or another program.
"""
import hashlib
import io
import json
import os
import subprocess
import sys
import textwrap
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_mail_sending as sendings  # noqa: E402

from erpnext_drive_integrations import file_links as module  # noqa: E402
from erpnext_drive_integrations.file_links import cards, inside, kinds, mail_sending_rules as mails, pictures, service, who_opens  # noqa: E402

base, fake, links = sendings.base, sendings.fake, sendings.links
ME, OTHER, PDF = sendings.ME, sendings.OTHER, b'%PDF-1.7 the offer'
PNG = b'\x89PNG\r\n\x1a\n' + b'x' * 60
JPEG = b'\xff\xd8\xff picture'


class Kinds(unittest.TestCase):
    def test_the_bytes_decide_and_the_name_only_picks_within_them(self):
        for head, name, kind, show in (
                (b'%PDF-1.7', 'plan.pdf', 'pdf', 'app'), (b'%PDF-1.7', 'plan.xlsx', 'pdf', 'app'),
                (PNG, 'a.png', 'picture', 'app'), (b'II*\x00', 'scan.tif', 'picture', 'computer'),
                (b'PK\x03\x04', 'a.xlsx', 'sheet', 'computer'), (b'PK\x03\x04', 'a.pdf', 'archive', 'computer'),
                (b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1', 'a.doc', 'document', 'computer'), (b'AC1032', 'a.dwg', 'drawing', 'computer'),
                (b'one;two', 'a.csv', 'sheet', 'computer'), (b'words', 'a.txt', 'document', 'app'),
                (b'<html><script>', 'a.html', 'other', 'computer'), (b'<html><script>', 'a.pdf', 'other', 'computer'),
                (b'\x00\x01\x02', 'a.pdf', 'other', 'computer'), (b'', 'a.pdf', 'other', 'computer')):
            found = kinds.describe(name, kinds.family(head))
            self.assertEqual((found['kind'], found['show']), (kind, show), (head, name))
        for head in (b'MZ\x90', b'\x7fELF', b'#!/bin/sh'):
            self.assertEqual(kinds.family(head), 'program')

    def test_a_file_nobody_has_read_gets_its_icon_from_the_name_and_a_computer(self):
        self.assertEqual(kinds.describe('a.pdf', None), {'type': 'application/pdf', 'kind': 'pdf', 'show': 'computer'})
        self.assertEqual(kinds.describe('sound', None)['kind'], 'other')
        self.assertEqual(kinds.describe('a.zip', None)['kind'], 'archive')

    def test_the_first_bytes_are_kept_while_a_file_goes_by(self):
        out = io.BytesIO()
        head = kinds.Head(out)
        for piece in (b'a' * 4000, b'b' * 4000):
            head.write(piece)
        self.assertEqual((head.bytes, len(out.getvalue())), (b'a' * 4000 + b'b' * 96, 8000))


class Cards(sendings.Mails):
    def setUp(self):
        super().setUp()
        base.TABLES.setdefault(kinds.KIND, {}).clear()
        self.no, self.made = {}, []
        rule, real = who_opens.may_open, fake.db.exists     # the real rule, unless a test says otherwise

        def exists(doctype, name=None, *more, **options):
            return True if (doctype, name) == ('DocType', kinds.KIND) else real(doctype, name, *more, **options)

        def make(stream):
            stream.seek(0)
            self.made.append(stream.read())
            return JPEG
        for patch in (mock.patch.object(who_opens, 'may_open', lambda kind, name, user, person=None:
                                        self.no.get((name, user)) or rule(kind, name, user, person)),
                      mock.patch.object(fake.db, 'exists', exists), mock.patch.object(pictures, 'make', make)):
            patch.start()
            self.addCleanup(patch.stop)

    def inside(self, name='Offer.pdf', content=PDF, to=OTHER):
        """The id of a file sent to a colleague, and its link's record."""
        found = self.prepare([self.upload(name, content)], [to])
        answer = self.hand_over(found, [to])
        ident = answer['replace']['text']['put'].partition('received-file?id=')[2][:43]
        return 'mail:' + ident, service.company_link(ident)

    def card(self, ident):
        return cards.cards([ident])['cards'][0]

    def picture(self, ident):
        fake.local.response = {}
        response = types.ModuleType('werkzeug.wrappers')
        response.Response = lambda content, **more: types.SimpleNamespace(content=content, headers={}, **more)
        with mock.patch.dict(sys.modules, {'werkzeug': types.ModuleType('werkzeug'), 'werkzeug.wrappers': response}):
            return cards.picture(ident)

    def refused(self, ident):
        said = self.picture(ident)
        self.assertIs(said['ok'], False)
        return said['code'], fake.local.response['http_status_code'], said['again']

    def test_a_colleague_sees_the_file(self):
        ident, _ = self.inside()
        base.as_user(OTHER)
        card = self.card(ident)
        self.assertEqual({k: v for k, v in card.items() if k != 'file'},
                         {'id': ident, 'may_open': True, 'again': False, 'name': 'Offer.pdf', 'size': len(PDF), 'type': 'application/pdf',
                          'kind': 'pdf', 'show': 'app', 'picture': True})
        said = self.picture(ident)
        self.assertEqual((said.status, said.content_type, said.content, said.headers['Cache-Control']), (200, 'image/jpeg', JPEG, 'no-store'))
        self.assertEqual(self.made, [PDF])
        self.picture(ident)
        self.assertEqual(len(self.made), 1, 'kept, so made once')
        self.assertEqual(self.card(ident)['file'], card['file'])
        self.assertFalse([e for e in base.TABLES['File Link Event'].values() if e.get('kind') == 'Download'], 'looking is no opening')

    def test_nothing_is_said_of_a_file_the_reader_may_not_open(self):
        ident, name = self.inside()
        base.as_user(OTHER)
        self.picture(ident)
        for code, status, again in (('no_access', 403, False), ('mailbox_unknown', 503, True)):
            self.no[(name, OTHER)] = code
            self.assertEqual(self.card(ident), {'id': ident, 'may_open': False, 'code': code, 'message': cards.message(code), 'again': again})
            self.assertEqual(self.refused(ident), (code, status, again), 'also when the picture is kept')
        self.no.clear()
        base.TABLES['File Link'][name]['state'] = 'Revoked'
        self.assertEqual((self.card(ident)['code'], self.refused(ident)), ('link_revoked', ('link_revoked', 404, False)))
        links.visitor()
        self.assertTrue(self.code(cards.cards, [ident]))
        self.assertTrue(self.code(cards.picture, ident))

    def test_one_bad_id_never_spoils_the_others(self):
        ident, _ = self.inside()
        asked = ['mail:' + 'z' * 43, ident, 'nothing', 'mail:../x', 'sent:File-1', ident]
        said = cards.cards(json.dumps(asked))['cards']
        self.assertEqual([c['id'] for c in said], asked)
        self.assertEqual([c['may_open'] for c in said], [False, True, False, False, False, True])
        for wrong in (None, [], 'x', [1], ['a'] * 51, {'a': 1}):
            self.assertEqual(self.code(cards.cards, wrong), 'files_invalid')

    def test_my_own_file_and_nobody_elses(self):
        file = self.upload()
        self.assertTrue(self.card('sent:' + file)['may_open'])
        base.as_user(OTHER)
        self.assertEqual(self.card('sent:' + file)['code'], 'no_access')
        base.as_user(ME)
        base.TABLES[mails.FILE][file].update(state=mails.GONE, scan='Eicar')
        self.assertEqual(self.card('sent:' + file)['code'], 'file_unsafe')
        base.TABLES[mails.FILE][file].update(state=mails.REMOVED, scan='')
        self.assertEqual(self.card('sent:' + file)['code'], 'file_gone')

    def test_a_sensitive_file_has_an_icon_until_the_setting_says_otherwise(self):
        ident, _ = self.inside('Passport Ravi.pdf')
        self.assertIs(self.card(ident)['picture'], False)
        self.assertEqual(self.refused(ident), ('no_picture', 404, False))
        self.settings(company_mail_domains='example.com', mail_put_links=1, card_picture_sensitive=1)
        self.assertIs(self.card(ident)['picture'], True)

    def test_the_name_does_not_make_a_picture(self):
        ident, _ = self.inside('Plan.pdf', b'PK\x03\x04 a zip')
        card = self.card(ident)
        self.assertEqual((card['kind'], card['show'], card['picture']), ('archive', 'computer', False))
        self.assertEqual(self.refused(ident)[0], 'no_picture')
        self.assertEqual(self.made, [])

    def test_a_program_under_another_name_is_not_taken(self):
        content = b'MZ program'
        file = sendings.mail_files.start('Plan.pdf', len(content), self.request())['file']
        self.piece(file, 0, content)
        self.assertEqual(self.code(sendings.mail_files.finish, file, hashlib.sha256(content).hexdigest()), 'type_refused')

    def test_a_file_that_has_no_picture_is_tried_once(self):
        ident, _ = self.inside()
        with mock.patch.object(pictures, 'make', lambda stream: b''):
            self.assertEqual(self.refused(ident)[0], 'no_picture')
        self.assertIs(self.card(ident)['picture'], False)
        self.assertEqual((self.refused(ident)[0], self.made), ('no_picture', []))

    def test_a_maker_that_broke_is_asked_again(self):
        ident, _ = self.inside()
        with mock.patch.object(pictures, 'make', mock.Mock(side_effect=RuntimeError('x'))):
            self.assertEqual(self.refused(ident)[0], 'no_picture')
        self.assertEqual(self.picture(ident).content, JPEG)

    @unittest.skipUnless(sys.platform == 'linux', 'the real lock is the kernel\'s')
    def test_nobody_waits_in_line(self):
        ident, _ = self.inside()
        said = mock.Mock()
        with mock.patch.object(fake, 'log_error', said, create=True):
            with pictures.place('one'), pictures.place('two'):
                with self.assertRaises(pictures.Busy), pictures.place('three'):
                    self.fail('a third')
                started = time.time()
                self.assertEqual(self.refused(ident), ('busy', 503, True))
                self.assertLess(time.time() - started, 1)
                self.assertEqual(self.picture(ident)['wait'], pictures.WAIT)
            with pictures.place('one'), self.assertRaises(pictures.Busy), pictures.place('one'):
                self.fail('two for one person')
            with self.assertRaises(ZeroDivisionError), pictures.place('one'):
                raise ZeroDivisionError
            self.assertEqual(self.picture(ident).content, JPEG)
        said.assert_not_called()

    @unittest.skipUnless(sys.platform == 'linux', 'the real lock is the kernel\'s')
    def test_a_place_counts_for_every_process_and_ends_with_it(self):
        code = ('import fcntl, sys\nheld = [open(one, "r+") for one in sys.argv[1:]]\n[fcntl.flock(one, fcntl.LOCK_EX) for one in held]\n'
                'print("held", flush=True)\nsys.stdin.read()')
        with pictures.place('one'), pictures.place('two'):
            pass
        names = [os.path.join(self.folder, 'locks', f'card-picture-{number}.lock') for number in range(pictures.AT_ONCE)]
        other = subprocess.Popen([sys.executable, '-c', code, *names], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            self.assertEqual(other.stdout.readline().strip(), b'held')
            with self.assertRaises(pictures.Busy), pictures.place('one'):
                self.fail('the other process has them')
        finally:
            other.kill()
            other.communicate()
        with pictures.place('one'):
            pass

    def test_a_maker_that_was_stopped_is_left_alone_for_a_day(self):
        ident, _ = self.inside()
        with mock.patch.object(pictures, 'make', mock.Mock(side_effect=pictures.Stopped)) as make:
            self.assertEqual(self.refused(ident)[0], 'no_picture')
            self.assertEqual(self.refused(ident)[0], 'no_picture')
        self.assertEqual(make.call_count, 1)
        self.assertIs(self.card(ident)['picture'], False)
        mark = pictures._path(hashlib.sha256(PDF).hexdigest()) + '.stopped'
        os.utime(mark, (time.time() - 86000,) * 2)
        self.card(ident)
        self.assertLess(os.stat(mark).st_mtime, time.time() - 80000, 'a look does not renew it')
        os.utime(mark, (time.time() - 86401,) * 2)
        self.assertEqual(self.picture(ident).content, JPEG)
        pictures.sweep()
        self.assertFalse(os.path.exists(mark))

    def test_a_file_that_grew_is_not_read(self):
        ident, _ = self.inside()
        with mock.patch.object(cards.service, 'MB', 0):
            self.assertEqual(self.refused(ident)[0], 'no_picture')
        self.assertEqual(self.made, [])

    def test_limits_say_when_to_ask_again(self):
        ident, _ = self.inside()
        for what, call in (('file-card-ids', lambda: cards.cards([ident])), ('chat-preview', lambda: self.picture(ident))):
            with mock.patch.object(cards.signup, 'count', lambda kind, *a, **k: kind != what):
                fake.local.response = {}
                said = call()
            self.assertEqual((said['code'], said['again'], fake.local.response['http_status_code']), ('rate_limited', True, 429))
            self.assertTrue(0 < said['wait'] <= 3600)

    def test_a_chat_is_not_joined_yet(self):
        ident, _ = self.inside()
        said = cards.cards([ident, 'chat:LINK-0001', 'chat:LINK-0002'])['cards']
        self.assertEqual([one.get('code') for one in said], [None, 'chat_unavailable', 'chat_unavailable'])
        self.assertEqual(self.refused('chat:LINK-0001'), ('chat_unavailable', 503, True))

    def test_a_chat_between_people_keeps_no_picture(self):
        def look(asked, user):
            row = {'file_name': 'a.pdf', 'size': 9, 'sha256': 'a' * 64, 'path': 'x'}
            return {asked[0]: cards._Found(row, lambda: (io.BytesIO(PDF), None), private=True)}
        with mock.patch.dict(cards._LOOK, chat=look):
            for _ in range(2):
                self.assertEqual(self.picture('chat:LINK-0001').content, JPEG)
            with mock.patch.object(pictures, 'make', mock.Mock(side_effect=pictures.Stopped)):
                self.assertEqual(self.refused('chat:LINK-0001')[0], 'no_picture')
        self.assertEqual((len(self.made), pictures.kept('a' * 64)), (2, None))
        with mock.patch.dict(cards._LOOK, chat=lambda asked, user: {}):
            self.assertEqual(self.refused('chat:LINK-0009')[0], 'no_access', 'one that is not there looks like one of another room')

    def test_a_picture_goes_with_the_last_record_of_its_content(self):
        ident, name = self.inside()
        self.picture(ident)
        path = pictures._path(hashlib.sha256(PDF).hexdigest())
        pictures.sweep()
        self.assertTrue(os.path.exists(path))
        fake.db.set_value(service.DOCTYPE, name, 'state', 'Ended')
        for row in base.TABLES['Mail File'].values():
            row['state'] = 'Gone'
        pictures.sweep()
        self.assertFalse(os.path.exists(path))

    def test_old_pictures_go(self):
        ident, _ = self.inside()
        self.picture(ident)
        folder = os.path.join(self.folder, 'private', 'card_pictures')
        path = os.path.join(folder, os.listdir(folder)[0])
        pictures.sweep()
        self.assertTrue(os.path.exists(path))
        os.utime(path, (time.time() - 31 * 86400,) * 2)
        pictures.sweep()
        self.assertFalse(os.path.exists(path))

    def test_every_code_is_in_the_guide(self):
        guide = (ROOT / 'docs/guides/files-and-links.md').read_text(encoding='utf-8').partition('### File cards')[2]
        for code in ('no_access', 'link_not_found', 'link_ended', 'link_revoked', 'file_gone', 'in_archive', *cards.MESSAGES):
            self.assertIn(f'`{code}`', guide)


def _libraries():
    try:
        import PIL  # noqa: F401
        import pypdfium2  # noqa: F401
    except ImportError:
        return False
    return sys.platform == 'linux'


@unittest.skipUnless(_libraries(), 'needs Linux, Pillow and pypdfium2')
class Maker(unittest.TestCase):
    def png(self, side):
        from PIL import Image
        out = io.BytesIO()
        Image.new('RGB', (side, side // 2), 'red').save(out, 'PNG')
        out.seek(0)
        return out

    def test_a_picture_and_a_pdf(self):
        from PIL import Image
        import pypdfium2
        paper, out = pypdfium2.PdfDocument.new(), io.BytesIO()
        paper.new_page(512, 1024)
        paper.save(out)
        for stream, size in ((self.png(1200), (256, 128)), (out, (128, 256))):
            made = Image.open(io.BytesIO(pictures.make(stream)))
            self.assertEqual((made.format, made.size), ('JPEG', size))

    def test_a_broken_file_has_none(self):
        for content in (b'\xff\xd8\xff' + bytes(range(256)) * 2, b'%PDF-1.4 nothing', b''):
            self.assertEqual(pictures.make(io.BytesIO(content)), b'')

    def test_a_picture_of_too_many_pixels_has_none(self):
        with mock.patch.object(pictures, 'PIXELS', 1000):
            self.assertEqual(pictures.make(self.png(400)), b'')

    def test_whoever_takes_it_over_reaches_nothing(self):
        """The same limits, then what a hostile file would try."""
        code = textwrap.dedent('''
            import importlib.util, os, signal, socket, sys, threading
            spec = importlib.util.spec_from_file_location('child', sys.argv[1])
            child = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(child)
            child.warm()
            child.shut(1024, 10)
            tries = {'read': lambda: open('/etc/hostname').read(), 'write': lambda: open('/tmp/p182', 'w'), 'net': lambda: socket.socket(),
                     'unix': lambda: socket.socket(socket.AF_UNIX), 'fork': os.fork, 'run': lambda: os.execv('/bin/true', ['true']),
                     'list': lambda: os.listdir('/'), 'kill': lambda: os.kill(os.getppid(), 0), 
                     'thread': lambda: signal.pthread_kill(threading.get_ident(), 0), 'gone': lambda: os.unlink('/tmp/p182')}
            got = []
            for name, call in tries.items():
                try:
                    call()
                    got.append(name)
                except OSError as error:
                    if error.errno != 1:
                        got.append(name + str(error.errno))
            os.write(1, ('reached:' + ','.join(got)).encode())
            os._exit(0)
        ''')
        child = str(ROOT / 'erpnext_drive_integrations/file_links/picture_child.py')
        run = subprocess.run([sys.executable, '-c', code, child], capture_output=True)
        self.assertEqual((run.stdout, run.returncode), (b'reached:', 0), run.stderr[-500:])

    def test_a_file_that_takes_too_long_is_stopped(self):
        with mock.patch.object(pictures, 'SECONDS', 0.01):
            started = time.time()
            with self.assertRaises(pictures.Stopped):
                pictures.make(self.png(300))
            self.assertLess(time.time() - started, 5)

    def test_it_is_started_with_nothing_of_the_site(self):
        with mock.patch.object(pictures.subprocess, 'Popen', side_effect=ZeroDivisionError) as run:
            with self.assertRaises(ZeroDivisionError):
                pictures.make(io.BytesIO(b'x'))
        self.assertEqual((run.call_args.kwargs['env'], run.call_args.args[0][1]), ({'LANG': 'C.UTF-8'}, '-I'))


if __name__ == '__main__':
    unittest.main()

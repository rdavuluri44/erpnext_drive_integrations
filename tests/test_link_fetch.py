"""Files behind links in mail (P397): the fetcher's rules. No test here reaches the internet."""
import importlib.util
import io
import os
import socket
import tempfile
import threading
import unittest
import zipfile
from email.message import Message
from pathlib import Path
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    'link_fetch', Path(__file__).resolve().parents[1] / 'integrations/mail/link_fetch.py')
lf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lf)

ALL = set(lf.SERVICES)
FILE_ID = '1AbCdEfGhIjKlMnOpQrStUvWxYz012345'
ATTACHED = {'Content-Disposition': 'attachment; filename="plan.pdf"'}


class Answer:
    def __init__(self, status=200, headers=None, body=b''):
        self.status, self.body, self.headers = status, io.BytesIO(body), Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value

    def read1(self, size):
        return self.body.read(size)


def to(location):
    return Answer(302, {'Location': location})


def zipped(**files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        for name, content in files.items():
            archive.writestr(name.replace('__', '/').replace('_dot_', '.'), content)
    return out.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = os.path.join(folder.name, 'in')
        self.asked = []

    def refused(self, code, call, *args, **kw):
        with self.assertRaises(lf.Refused) as caught:
            call(*args, **kw)
        self.assertEqual(caught.exception.code, code)
        self.assertFalse(os.path.exists(self.target), 'a refused file was left behind')

    def fetch(self, *answers, link='https://www.dropbox.com/scl/fi/abc/plan.pdf?rlkey=k&dl=0', key=None, **kw):
        answers = list(answers)

        def open_url(url, headers, left):
            self.asked.append((url, headers))
            return answers.pop(0), lambda: None
        return lf.fetch(lf.plan(link, ALL, key), self.target, open_url=open_url, **kw)


class Links(Case):
    def test_dropbox_asks_for_the_file_itself(self):
        for link, asked in (
                ('https://www.dropbox.com/scl/fi/ab12/a.pdf?rlkey=k1&st=x&dl=0', '/scl/fi/ab12/a.pdf?rlkey=k1&dl=1'),
                ('https://dropbox.com/s/ab12/a%20b.pdf', '/s/ab12/a%20b.pdf?dl=1'),
                ('https://www.dropbox.com/scl/fo/ab12/h?rlkey=k1&raw=1', '/scl/fo/ab12/h?rlkey=k1&dl=1')):
            request = lf.plan(link, ALL)
            self.assertEqual((request.url, request.headers), ('https://www.dropbox.com' + asked, {}))

    def test_google_goes_through_the_api_with_the_key_in_a_header(self):
        for link in ('https://drive.google.com/file/d/%s/view?usp=sharing&resourcekey=0-r' % FILE_ID,
                     'https://drive.google.com/open?id=%s&resourcekey=0-r' % FILE_ID,
                     'https://drive.google.com/uc?export=download&id=%s&resourcekey=0-r' % FILE_ID):
            request = lf.plan(link, ALL, 'the-key')
            self.assertEqual(request.url, 'https://www.googleapis.com/drive/v3/files/%s?alt=media' % FILE_ID)
            self.assertEqual(request.headers, {'X-Goog-Api-Key': 'the-key',
                                               'X-Goog-Drive-Resource-Keys': FILE_ID + '/0-r'})

    def test_links_without_a_file_to_fetch(self):
        drive = 'https://drive.google.com'
        for code, link in (
                ('ask_sender', '%s/file/d/%s/view' % (drive, FILE_ID)),  # no key set
                ('folder', drive + '/drive/folders/' + FILE_ID), ('folder', drive + '/drive/u/0/folders/' + FILE_ID),
                ('online_document', 'https://docs.google.com/document/d/%s/edit' % FILE_ID),
                ('ask_sender', drive + '/file/d/..%2F..%2Fabout/view'), ('ask_sender', drive + '/'),
                ('ask_sender', 'https://we.tl/t-abc'), ('ask_sender', 'https://wetransfer.com/downloads/a/b'),
                ('ask_sender', 'https://company.wetransfer.com/downloads/a/b'),
                ('ask_sender', 'https://1drv.ms/u/s!abc'), ('ask_sender', 'https://x-my.sharepoint.com/:b:/g/a'),
                ('ask_sender', 'https://www.dropbox.com/request/abc'), ('ask_sender', 'https://www.dropbox.com/t/abc'),
                ('ask_sender', 'https://www.dropbox.com/s/../../home')):
            with self.subTest(link=link):
                self.refused(code, lf.plan, link, ALL)

    def test_a_service_that_is_switched_off(self):
        self.refused('not_on_list', lf.plan, 'https://www.dropbox.com/s/a/b.pdf', {'google-drive'})

    def test_other_sites_and_look_alikes(self):
        for link in ('https://example.com/a', 'https://www.dropbox.com.example.com/s/a/b', 'https://notdropbox.com/s/a',
                     'https://evil-sharepoint.com/a', 'https://sharepoint.com/a',
                     'https://uc1.dl.dropboxusercontent.com/a'):
            with self.subTest(link=link):
                self.refused('not_on_list', lf.plan, link, ALL)

    def test_addresses_that_are_not_plain_https(self):
        for link in ('http://www.dropbox.com/s/a/b', 'https://www.dropbox.com:8443/s/a/b', 'https://127.0.0.1/a',
                     'https://a@www.dropbox.com/s/a/b', 'https://www.dropbox.com\\@example.com/s/a', 'https://[::1]/a',
                     'https://www.dropbox.com/s/a\r\nHost: x', 'https://2130706433/a', 'https://0x7f.1/a',
                     'https://localhost/a', 'https://www.dropbox.com./s/a/b', 'https://www.dropb\u043ex.com/s/a',
                     'file:///etc/hosts', 'https://[bad/', '', None, 'https://www.dropbox.com/' + 'a' * 5000):
            with self.subTest(link=link):
                self.refused('not_a_link', lf.plan, link, ALL)


class Addresses(Case):
    def test_only_public_addresses(self):
        for address in ('8.8.8.8', '162.125.1.18', '2606:4700::1111'):
            self.assertTrue(lf.is_public(address), address)
        for address in ('127.0.0.1', '10.1.2.3', '172.30.252.10', '192.168.1.1', '169.254.169.254', '100.64.0.1',
                        '0.0.0.0', '255.255.255.255', '224.0.0.1', '192.0.2.1', '198.18.0.1', '::1', '::', 'fe80::1',
                        'fe80::1%eth0', 'fd7a:115c:a1e0::1', 'ff02::1', '::ffff:10.0.0.1', '::ffff:8.8.8.8',
                        '64:ff9b::a00:1', '2002:a00:1::', '2001:0:a00:1::', 'fec0::1'):
            self.assertFalse(lf.is_public(address), address)

    def test_one_private_answer_refuses_the_host(self):
        def answers(*found):
            return lambda *a, **k: [(0, 0, 0, '', (f, 443)) for f in found]
        self.assertEqual(lf.public_address('x', answers('2606:4700::1111', '8.8.8.8')), '8.8.8.8')
        self.refused('private_address', lf.public_address, 'x', answers('8.8.8.8', '10.0.0.1'))
        self.refused('unreachable', lf.public_address, 'x', answers())
        self.refused('unreachable', lf.public_address, 'x', mock.Mock(side_effect=socket.gaierror))

    def test_the_connection_goes_to_the_checked_address_and_checks_the_name(self):
        looked_up = [(0, 0, 0, '', ('8.8.8.8', 443))]
        with mock.patch.object(lf.socket, 'getaddrinfo', side_effect=[looked_up]) as lookup, \
                mock.patch.object(lf.socket, 'create_connection', side_effect=OSError) as connect:
            with self.assertRaises(OSError):
                lf._open('https://www.dropbox.com/s/a', {}, 5)
        self.assertEqual((connect.call_args[0][0], lookup.call_count), (('8.8.8.8', 443), 1))
        tls = mock.Mock(check_hostname=True)
        with mock.patch.object(lf.socket, 'create_connection'):
            lf.PinnedConnection('www.dropbox.com', '8.8.8.8', 5, context=tls).connect()
        self.assertEqual(tls.wrap_socket.call_args[1], {'server_hostname': 'www.dropbox.com'})
        real = lf.PinnedConnection('www.dropbox.com', '8.8.8.8', 5).tls
        self.assertTrue(real.check_hostname and real.verify_mode == lf.ssl.CERT_REQUIRED)

    def test_a_private_answer_stops_before_any_connection(self):
        with mock.patch.object(lf.socket, 'getaddrinfo', return_value=[(0, 0, 0, '', ('10.0.0.1', 443))]), \
                mock.patch.object(lf.socket, 'create_connection') as connect:
            self.refused('private_address', lf.fetch, lf.plan('https://www.dropbox.com/s/a/b', ALL), self.target)
        connect.assert_not_called()

    def test_a_server_that_drips_bytes_is_cut_off(self):
        server = socket.create_server(('127.0.0.1', 0))
        self.addCleanup(server.close)
        stop = threading.Event()
        self.addCleanup(stop.set)

        def drip():
            conn, _ = server.accept()
            with conn:
                try:
                    conn.sendall(b'HTTP/1.1 200 OK\r\nX: ')
                    while not stop.wait(0.05):
                        conn.sendall(b'a')
                except OSError:
                    pass
        threading.Thread(target=drip, daemon=True).start()

        class Plain(lf.PinnedConnection):
            def connect(self):
                self.sock = socket.create_connection(server.getsockname(), self.timeout)
        started = lf.time.monotonic()
        with mock.patch.object(lf, 'public_address', return_value='8.8.8.8'):
            with self.assertRaises((OSError, lf.http.client.HTTPException)):
                lf._open('https://www.dropbox.com/s/a', {}, 0.5, connection=Plain)
        self.assertLess(lf.time.monotonic() - started, 5)


class Redirects(Case):
    def test_to_the_services_own_file_host(self):
        got = self.fetch(to('/scl/fi/new/plan.pdf?rlkey=k&dl=1'), to('https://uc12.dl.dropboxusercontent.com/f'),
                         Answer(headers={**ATTACHED, 'Content-Length': '4'}, body=b'%PDF'))
        self.assertEqual((got.name, got.size), ('plan.pdf', 4))
        self.assertEqual(got.hosts, ('www.dropbox.com', 'www.dropbox.com', 'uc12.dl.dropboxusercontent.com'))
        self.assertEqual(Path(self.target).read_bytes(), b'%PDF')

    def test_anywhere_else(self):
        for place in ('https://example.com/f', 'http://uc12.dl.dropboxusercontent.com/f', 'https://127.0.0.1/f',
                      'https://uc12.dl.dropboxusercontent.com.example.com/f', 'https://dl.dropboxusercontent.com/f',
                      'https://uc12.dl.dropboxusercontent.com:22/f', 'file:///etc/passwd', '//example.com/f',
                      'https://[bad/f'):
            with self.subTest(place=place):
                self.asked = []
                self.refused('left_service', self.fetch, to(place))
                self.assertEqual(len(self.asked), 1)

    def test_round_and_round(self):
        self.refused('too_many_redirects', self.fetch, *[to('/s/a/b?dl=1')] * 9)
        self.assertEqual(len(self.asked), lf.MAX_REDIRECTS + 1)

    def test_the_key_never_leaves_the_api_host(self):
        self.refused('left_service', self.fetch, to('https://www.googleapis.com.example.com/'), key='the-key',
                     link='https://drive.google.com/file/d/%s/view' % FILE_ID)
        self.assertEqual([url.split('/')[2] for url, _ in self.asked], ['www.googleapis.com'])
        widened = lf.Service(('drive.google.com',), ('www.googleapis.com', 'other.example.com'))
        with mock.patch.dict(lf.SERVICES, {'google-drive': widened}):
            self.fetch(to('https://other.example.com/f'), Answer(headers=ATTACHED, body=b'x'), key='the-key',
                       link='https://drive.google.com/file/d/%s/view' % FILE_ID)
        self.assertEqual(self.asked[-1], ('https://other.example.com/f', {}))


class Limits(Case):
    def test_size_announced_and_counted(self):
        self.refused('too_large', self.fetch, Answer(headers={**ATTACHED, 'Content-Length': str(lf.MIB + 1)}), max_mb=1)
        self.refused('too_large', self.fetch, Answer(headers=ATTACHED, body=b'a' * (lf.MIB + 1)), max_mb=1)
        self.assertEqual(self.fetch(Answer(headers=ATTACHED, body=b'a' * lf.MIB), max_mb=1).size, lf.MIB)

    def test_time(self):
        ticks = iter([0, 1, 2, 31, 31, 31])
        self.refused('too_slow', self.fetch, Answer(headers=ATTACHED, body=b'abc'), seconds=30,
                     clock=lambda: next(ticks))

    def test_broken_off(self):
        self.refused('unreachable', self.fetch, Answer(headers={**ATTACHED, 'Content-Length': '9'}, body=b'abc'))

    def test_what_the_service_says(self):
        for status, code in ((401, 'needs_sign_in'), (403, 'needs_sign_in'), (404, 'gone'), (410, 'gone'),
                             (429, 'busy'), (500, 'unreachable'), (206, 'unreachable')):
            self.refused(code, self.fetch, Answer(status, ATTACHED))
        self.refused('no_file', self.fetch, Answer(headers={'Content-Type': 'text/html'}, body=b'<html>'))
        self.refused('no_file', self.fetch, Answer(headers={'Content-Disposition': 'inline'}, body=b'x'))
        self.refused('unreachable', self.fetch, Answer(headers={**ATTACHED, 'Content-Encoding': 'gzip'}, body=b'x'))

    def test_a_file_that_was_there_is_never_touched(self):
        Path(self.target).write_bytes(b'mine')
        with self.assertRaises(lf.Refused):
            self.fetch(Answer(headers=ATTACHED, body=b'x'))
        self.assertEqual(Path(self.target).read_bytes(), b'mine')

    def test_settings_have_a_default_and_a_range(self):
        self.assertEqual([lf.setting(n) for n in lf.SETTINGS], [100, 300])
        for name, value in (('max_mb', 0), ('max_mb', 1001), ('seconds', 29), ('seconds', 901), ('seconds', True),
                            ('max_mb', '5')):
            with self.assertRaises(ValueError):
                lf.setting(name, value)

    def test_one_at_a_time_per_person(self):
        running = lf.OneEach()
        with running.person('a'):
            with running.person('b'):
                self.refused('one_at_a_time', running.person('a').__enter__)
        with running.person('a'):
            pass


class Names(Case):
    def test_cleaned(self):
        for given, clean in (
                ('../../etc/plan.pdf', 'plan.pdf'), ('C:\\x\\plan.pdf', 'plan.pdf'), ('%2e%2e%2fplan.pdf', 'plan.pdf'),
                ('a\r\nb\x00.pdf', 'a b.pdf'), ('invoice\u202efdp.exe', 'invoicefdp.exe'), ('a:b?.pdf', 'a-b-.pdf'),
                ('CON.pdf', '_CON.pdf'), ('com1', '_com1'), ('  .plan.pdf. ', 'plan.pdf'), ('', 'file'), ('..', 'file'),
                ('Plan \u0928\u0915\u094d\u0936\u093e.pdf', 'Plan \u0928\u0915\u094d\u0936\u093e.pdf')):
            self.assertEqual(lf.clean_name(given), clean)
        long = lf.clean_name('a' * 300 + '.pdf')
        self.assertTrue(len(long) == 150 and long.endswith('.pdf'))

    def test_from_the_header(self):
        for header, name in (("attachment; filename=\"x\"; filename*=UTF-8''pl%C3%A4n.pdf", 'pl\u00e4n.pdf'),
                             ('attachment; filename="pl\u00c3\u00a4n.pdf"', 'pl\u00e4n.pdf'), ('attachment', ''),
                             ('inline', None), ('', None), (None, None)):
            self.assertEqual(lf.disposition_name(header), name)

    def test_programs_by_name(self):
        for name in ('a.exe', 'plan.pdf.exe', 'a.EXE', 'a.exe .', 'a.js', 'a.lnk', 'a.docm', 'a.iso', 'a.html',
                     'a.apk'):
            header = {'Content-Disposition': 'attachment; filename="%s"' % name}
            self.refused('refused_kind', self.fetch, Answer(headers=header, body=b'x'))
        for name in ('a.pdf', 'a.docx', 'a.xlsx', 'a.dwg', 'a.jpg', 'a.mp4', 'a.csv', 'exe'):
            lf.refuse_name(name)

    def test_programs_by_their_first_bytes(self):
        for body in (b'MZ\x90', b'\x7fELF', b'#!/bin/sh', b'Rar!\x1a\x07', b"7z\xbc\xaf'\x1c"):
            self.refused('refused_kind', self.fetch, Answer(headers=ATTACHED, body=body))

    def test_inside_a_zip(self):
        header = {'Content-Disposition': 'attachment; filename="all.zip"'}
        body = zipped(a_dot_pdf='x', d__b_dot_jpg='y')
        self.assertEqual(self.fetch(Answer(headers=header, body=body)).name, 'all.zip')
        os.unlink(self.target)
        self.refused('refused_kind', self.fetch, Answer(headers=header, body=zipped(d__a_dot_exe='x')))
        self.refused('locked_archive', self.fetch, Answer(headers=header, body=zipped(a_dot_zip='x')))
        self.refused('locked_archive', self.fetch, Answer(headers=header, body=b'PK\x03\x04 broken'))
        locked = bytearray(zipped(a_dot_pdf='x'))
        locked[locked.index(b'PK\x01\x02') + 8] |= 1  # the "encrypted" flag
        self.refused('locked_archive', self.fetch, Answer(headers=header, body=bytes(locked)))
        with mock.patch.object(lf, 'MAX_ZIP_NAMES', 1):
            self.refused('locked_archive', self.fetch, Answer(headers=header, body=zipped(a='x', b='y')))

    def test_office_files_with_and_without_a_macro(self):
        header = {'Content-Disposition': 'attachment; filename="a.docx"'}
        self.fetch(Answer(headers=header, body=zipped(word__printerSettings1_dot_bin='x', word__document_dot_xml='x')))
        os.unlink(self.target)
        self.refused('refused_kind', self.fetch, Answer(headers=header, body=zipped(word__vbaProject_dot_bin='x')))


class Codes(unittest.TestCase):
    def test_every_code_in_the_code_is_listed(self):
        source = Path(lf.__file__).read_text(encoding='utf-8')
        used = set(lf.re.findall(r"Refused\('([a-z_]+)'", source)) | set(lf._STATUS.values())
        used |= {'too_slow', 'unreachable'}  # chosen in one expression
        self.assertEqual(used, set(lf.REFUSALS))
        with self.assertRaises(ValueError):
            lf.Refused('unknown')


if __name__ == '__main__':
    unittest.main()

"""The thin client's "Report error", first step (P107; docs/guides/thin-clients.md, "Report error").

tcreport (the Desk's message, the secrets, the grey rule's seam, the log, the cover, the queue and the ERP's answers),
thinclient-faults (a press on its socket), thinclient-consent-host (what it passes on and tells the Desk) and the
consent extension's files are imported or read for real; the clock, the network, the ticket and the journal are faked.
The seam is also tested with stand-in readers planted in a temporary folder, beside the carried grey.json and grey.py.
Taking the picture is tested in test_thinclient_capture.py; here the press takes none. Written with AI assistance
(Claude)."""
import base64
import hashlib
import hmac
import importlib.machinery
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
RFS = ROOT / 'integrations' / 'thinclient' / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
SBIN = RFS / 'usr/local/sbin'
EXTENSION = RFS / 'usr/share/thinclient/consent-extension'
sys.path.insert(0, str(LIB))

import tcfaults  # noqa: E402
import tcmark  # noqa: E402
import tcreport  # noqa: E402

RID = 'a' * 32
NAME = 'tc-office-1'
ORIGIN = 'https://erp.example.com'
# Planted where a careless report would let them through: none may leave the PC.
SECRETS = ('hunter2-password', 'tskey-auth-kAbCdEf123-XyZ', 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghij',
           'wifi-passphrase-42')


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def desk(**fields):
    msg = {'source': 'desk', 'type': 'report', 'id': RID, 'kind': 'page_not_open', 'page': 'hr.leave',
           'code': 'PAGE_TIMEOUT', 'message': 'The page did not open.', 'all': False, 'boxes': [[10, 20, 30, 40]]}
    msg.update(fields)
    return msg


def safe():
    return tcreport.Grey(str(Path(tempfile.gettempdir()) / 'no-such-folder' / 'grey.json'))


class FromDesk(unittest.TestCase):
    def test_a_good_report_is_rebuilt_with_its_own_fields(self):
        got = tcreport.from_desk(desk(extra='x'))
        self.assertEqual(got, {'id': RID, 'kind': 'page_not_open', 'page': 'hr.leave', 'code': 'PAGE_TIMEOUT',
                               'message': 'The page did not open.', 'all': False, 'boxes': [(10, 20, 40, 60)],
                               'labels': [], 'message_box': None, 'names': []})

    def test_the_press_time_goes_through_as_a_finite_number_only(self):
        self.assertEqual(tcreport.from_desk(desk(at=1_800_000_000_123))['at'], 1_800_000_000_123.0)
        for bad in ('1800000000123', True, None, float('nan'), float('inf'), [1]):
            self.assertNotIn('at', tcreport.from_desk(desk(at=bad)), bad)
        self.assertNotIn('at', tcreport.from_desk(desk()))

    def test_no_report_without_an_id_or_a_known_kind(self):
        for bad in (desk(id='A' * 32), desk(id='a' * 31), desk(id=None), desk(kind='crash'), desk(kind=None), [], None):
            self.assertIsNone(tcreport.from_desk(bad), bad)

    def test_everything_is_grey_unless_all_is_exactly_false(self):
        for value in (True, None, 0, 'false', []):
            self.assertTrue(tcreport.from_desk(desk(all=value))['all'], value)
        msg = desk()
        del msg['all']
        self.assertTrue(tcreport.from_desk(msg)['all'])

    def test_more_than_32_boxes_or_one_of_another_form_covers_everything(self):
        self.assertFalse(tcreport.from_desk(desk(boxes=[[0, 0, 1, 1]] * 32))['all'])
        self.assertTrue(tcreport.from_desk(desk(boxes=[[0, 0, 1, 1]] * 33))['all'], 'more than 32: all, not refused')
        for bad in ([[0, 0, 1]], [[0, 0, -1, 1]], [['0', 0, 1, 1]], [[0, 0, float('nan'), 1]], [[True, 0, 1, 1]],
                    [[0, 0, 1, 1 << 21]], 'boxes'):
            got = tcreport.from_desk(desk(boxes=bad))
            self.assertTrue(got['all'], bad)
            self.assertEqual(got['boxes'], [])

    def test_boxes_are_rounded_outwards(self):
        self.assertEqual(tcreport.from_desk(desk(boxes=[[10.5, 20.2, 3.1, 4.9]]))['boxes'], [(10, 20, 14, 26)])

    def test_page_code_and_message(self):
        got = tcreport.from_desk(desk(page='https://erp.example.com/app/x', code='lower', message='x ' * 400))
        self.assertEqual(got['page'], 'unknown')
        self.assertNotIn('code', got)
        self.assertEqual(len(got['message']), tcreport.MESSAGE_MOST)
        got = tcreport.from_desk(desk(message='Sign-in failed: password=hunter2-password'))
        self.assertNotIn('hunter2-password', got['message'])
        self.assertNotIn('message', tcreport.from_desk(desk(message='   ')))

    def test_labels_and_the_message_box(self):
        got = tcreport.from_desk(desk(labels=[{'text': 'Try again', 'box': [1, 2, 80, 30]},
                                              {'text': '', 'box': [1, 2, 3, 4]}, {'text': 'x' * 41, 'box': [1, 2, 3, 4]},
                                              {'text': 'Close', 'box': [1, 2, 3]}, 'Close'],
                                      message_box=[5, 6, 300, 60]))
        self.assertEqual(got['labels'], [('Try again', (1, 2, 81, 32))])
        self.assertEqual(got['message_box'], (5, 6, 305, 66))
        self.assertEqual(tcreport.from_desk(desk(labels=[{'text': 'A', 'box': [0, 0, 1, 1]}] * 33))['labels'], [],
                         'more than 32 labels: none is drawn')
        self.assertIsNone(tcreport.from_desk(desk(message_box=[1, 2]))['message_box'])

    def test_the_desks_names(self):
        got = tcreport.from_desk(desk(names=['Jane Example', ' Sam Sample ', 'J', 'x' * 81, 7, None]))
        self.assertEqual(got['names'], ['Jane Example', 'Sam Sample'])
        self.assertEqual(len(tcreport.from_desk(desk(names=['Name %d' % i for i in range(250)]))['names']),
                         tcreport.NAMES_MOST, 'more than 200: the first ones')
        self.assertEqual(tcreport.from_desk(desk(names='Jane Example'))['names'], [])


class Names(unittest.TestCase):
    """The Desk's error sentence greyed again on the thin client, and the names in the log (contract version 4)."""

    def test_the_names_this_pc_knows(self):
        self.assertEqual(tcreport.known_names(WORK, ['Jane Example', 'PERSON@example.org']),
                         ['person@example.org', 'person', 'Jane Example'])
        self.assertEqual(tcreport.known_names(None, ['Jane Example']), ['Jane Example'])
        self.assertEqual(tcreport.known_names({'user': 'a'}, []), [], 'too short to look for')

    def test_the_names_and_their_words(self):
        self.assertEqual(tcreport.name_words(['Jane Example', 'first.person@example.com', 'Al']),
                         ['first.person@example.com', 'Jane Example', 'first.person', 'Example', 'person', 'first', 'Jane', 'Al'])
        self.assertEqual(tcreport.grey_names('Leave for JANE EXAMPLE refused; personal stays', ['Jane Example']),
                         'Leave for ' + tcreport.GREY_MARK + ' refused; personal stays')
        self.assertEqual(tcreport.grey_names('personal data', ['person']), 'personal data', 'not inside a longer word')
        self.assertEqual(tcreport.grey_names('nothing', []), 'nothing')

    def test_200_names_and_3000_lines_in_one_pass(self):
        names = ['Given%03d Family%03d' % (i, i) for i in range(200)]
        rows = [(1_800_000_000.0 + i, 'thinclient-kiosk', 'line %d for Given%03d Family%03d and more words here'
                 % (i, i % 250, i % 250)) for i in range(3000)]
        started = time.monotonic()
        text = tcreport.log_text(rows, safe(), names=names)
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertNotIn('Given001', text)
        self.assertIn('Given201', text, 'a name not given stays')
        self.assertEqual(len(text.splitlines()), 3000)

    def test_a_name_the_desk_missed_is_greyed_here(self):
        names = tcreport.known_names(WORK, [])
        got = tcreport.grey_message(safe(), 'Leave of person@example.org refused, password=hunter2-password', names)
        self.assertEqual(got, 'Leave of ' + tcreport.GREY_MARK + ' refused, password=[removed]')
        self.assertEqual(tcreport.grey_message(safe(), 'The page did not open.', names), 'The page did not open.',
                         'no name in it: stays readable')
        self.assertEqual(len(tcreport.grey_message(safe(), 'x ' * 400, names)), tcreport.MESSAGE_MOST)
        self.assertEqual(tcreport.grey_message(safe(), '', names), '')

    def reader(self, sentence_args):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / 'grey.json').write_text('{}', encoding='utf-8')
        (folder / 'grey.py').write_text(
            f'def sentence({sentence_args}):\n    return "S:" + text\n'
            'def log(text, names):\n    return "L:" + text\n'
            'def private_page(code):\n    return True\n'
            'def label(text):\n    return False\n', encoding='utf-8')
        return tcreport.Grey(str(folder / 'grey.json'))

    def test_the_reader_gets_the_message_with_an_empty_list_and_the_names(self):
        grey = self.reader('text, private, names=()')
        self.assertTrue(grey.sentence_names and grey.log_names)
        names = ['Sam Sample', 'Jane Example']
        with mock.patch.object(grey.reader, 'sentence', wraps=grey.reader.sentence) as sentence:
            got = tcreport.grey_message(grey, 'Leave for Jane Example refused', names)
        sentence.assert_called_once_with('Leave for Jane Example refused', [], names)
        self.assertEqual(got, 'S:Leave for ' + tcreport.GREY_MARK + ' refused', 'and ours after it, all the same')
        self.assertEqual(grey.log('x Jane Example', names), 'L:x ' + tcreport.GREY_MARK)

    def test_an_older_reader_without_names(self):
        grey = self.reader('text, private')
        self.assertFalse(grey.sentence_names)
        self.assertEqual(tcreport.grey_message(grey, 'Leave for Jane Example refused', ['Jane Example']),
                         'S:Leave for ' + tcreport.GREY_MARK + ' refused')

    def test_names_in_the_log(self):
        text = tcreport.log_text([(1_800_000_000.0, 'desk', 'no leave for Jane Example today')], safe(),
                                 names=['Jane Example'])
        self.assertEqual(text, '2027-01-15 08:00:00 desk: no leave for ' + tcreport.GREY_MARK + ' today\n')


class Secrets(unittest.TestCase):
    def test_named_values_keys_and_tokens_are_removed(self):
        # the key header is split in two: the repository check refuses a file that holds one whole
        for text in ('login failed password=hunter2-password for x', 'psk: wifi-passphrase-42',
                     'Passphrase="wifi-passphrase-42"', 'Authorization: Bearer hunter2-password',
                     'joined with tskey-auth-kAbCdEf123-XyZ', 'ticket=hunter2-password&x=1',
                     'header ' + SECRETS[2], 'api_key: hunter2-password', 'session_key=hunter2-password',
                     '-----BEGIN ' + 'PRIVATE KEY-----hunter2-password-----END ' + 'PRIVATE KEY-----',
                     'key ' + 'ab12' * 16, 'key ' + 'Zm9vYmFyQmF6MTIzNDU2Nzg5MGFiY2RlZmdoaWprbG1u'):
            cleaned = tcreport.scrub(text)
            for secret in SECRETS:
                self.assertNotIn(secret, cleaned, text)
            self.assertIn('[removed]', cleaned, text)

    def test_the_name_of_a_wifi_network_in_a_path(self):
        for name in ('Jane-Phone', 'Home_Net-5G', '=4a616e652773206950686f6e65'):   # as iwd writes names (=hex)
            text = tcreport.scrub(f"FileNotFoundError: [Errno 2] No such file: '/var/lib/iwd/{name}.psk.new'")
            self.assertNotIn(name, text)
            self.assertIn("/var/lib/iwd/[removed].psk.new'", text)
        self.assertEqual(tcreport.scrub('/var/lib/iwd/ read again'), '/var/lib/iwd/ read again')

    def test_ordinary_lines_stay_as_they_are(self):
        for text in ('thinclient-kiosk.service: Main process exited, code=exited, status=0/SUCCESS',
                     'Started thinclient-wifi.service - Wi-Fi.', 'report a1b2c3 waits: page_hung, part desk',
                     'read /usr/share/thinclient/consent-extension/background.js again'):
            self.assertEqual(tcreport.scrub(text), text)


class GreySeam(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_without_the_server_sides_file_the_safe_side(self):
        grey = safe()
        self.assertIsNone(grey.reader)
        self.assertTrue(grey.private_page('hr.leave'))
        self.assertTrue(grey.private_page('unknown'))
        self.assertEqual(grey.sentence('Leave for Jane Example was refused.', None), tcreport.GREY_MARK)
        self.assertEqual(grey.sentence('Leave for Jane Example was refused.', ['Jane Example']),
                         'Leave for ' + tcreport.GREY_MARK + ' was refused.')
        self.assertEqual(grey.sentence('Nothing private.', []), 'Nothing private.')
        self.assertEqual(grey.log('desk: fault "Jane Example" in x password=hunter2-password'),
                         'desk: fault ' + tcreport.GREY_MARK + ' in x password=[removed]')
        self.assertFalse(grey.label('Try again'), 'no label is drawn without the list')

    def test_a_reader_drops_in_beside_its_file(self):
        (self.dir / 'grey.json').write_text(json.dumps({'labels': ['Try again', 'Close']}), encoding='utf-8')
        (self.dir / 'grey.py').write_text(
            'def sentence(text, private):\n    return "S:" + text\n'
            'def log(text):\n    return "L:" + text\n'
            'def private_page(code):\n    return code != "open.page"\n'
            'def label(text):\n    return text in ("Try again", "Close")\n', encoding='utf-8')
        grey = tcreport.Grey(str(self.dir / 'grey.json'))
        self.assertIsNotNone(grey.reader)
        self.assertFalse(grey.private_page('open.page'))
        self.assertTrue(grey.private_page('hr.leave'))
        self.assertEqual(grey.log('x token=hunter2-password'), 'L:x token=[removed]', 'our secrets go first, always')
        self.assertEqual(grey.sentence('a', []), 'S:a')
        self.assertTrue(grey.label('Try again'))
        self.assertFalse(grey.label('try again'), 'exactly so')
        self.assertFalse(grey.label('Delete'))

    def test_a_broken_file_is_the_safe_side(self):
        (self.dir / 'grey.json').write_text('{not json', encoding='utf-8')
        self.assertIsNone(tcreport.Grey(str(self.dir / 'grey.json')).reader)
        (self.dir / 'grey.json').write_text('{}', encoding='utf-8')
        self.assertIsNone(tcreport.Grey(str(self.dir / 'grey.json')).reader, 'no grey.py beside it')
        (self.dir / 'grey.py').write_text('def log(text):\n    return text\n', encoding='utf-8')
        self.assertIsNone(tcreport.Grey(str(self.dir / 'grey.json')).reader, 'a reader without its four calls')
        (self.dir / 'grey.py').write_text('raise RuntimeError("no")\n', encoding='utf-8')
        self.assertIsNone(tcreport.Grey(str(self.dir / 'grey.json')).reader, 'a reader that fails')

    def test_the_path_in_the_image(self):
        self.assertEqual(tcreport.GREY_FILE, '/usr/local/lib/thinclient/grey/grey.json')


CARRIED = LIB / 'grey'
SERVER = ROOT / 'erpnext_drive_integrations' / 'error_reports'


def reader_log(reader, example):
    """The carried reader's `log` for one of its examples: with the example's names when the reader takes them
    (contract version 4: log(text, names)), else the text alone."""
    if tcreport.Grey(str(CARRIED / 'grey.json')).log_names:
        return reader.log(example['text'], example.get('names', []))
    return reader.log(example['text'])


def reader_sentence(reader, example):
    """The same for `sentence` (contract version 6: sentence(text, private, names))."""
    if tcreport.Grey(str(CARRIED / 'grey.json')).sentence_names:
        return reader.sentence(example['text'], example['private'], example.get('names', []))
    return reader.sentence(example['text'], example['private'])


class CarriedGrey(unittest.TestCase):
    """The server side's grey.json and grey.py, carried unchanged in the image's grey/ folder and swapped whole when
    the server side makes a new one: every example of the file gives its result on the thin client too, so the readers
    can't drift apart. Nothing here names a page, a label or a sample of one particular copy: all of it is read from
    the carried file."""

    def setUp(self):
        self.grey = tcreport.Grey(str(CARRIED / 'grey.json'))
        self.rules = json.loads((CARRIED / 'grey.json').read_text(encoding='utf-8'))

    def test_the_copy_is_the_server_sides_unchanged(self):
        if not (SERVER / 'grey.json').exists():
            self.skipTest('the server side\'s files are not on this branch')
        for name in ('grey.json', 'grey.py'):
            self.assertEqual((CARRIED / name).read_bytes(), (SERVER / name).read_bytes(), name)

    def test_the_reader_is_taken(self):
        self.assertIsNotNone(self.grey.reader)

    def test_every_example(self):
        reader, e = self.grey.reader, self.rules['examples']
        for x in e['sentence']:
            self.assertEqual(reader_sentence(reader, x), x['gives'], x)
        for x in e['log']:
            self.assertEqual(reader_log(reader, x), x['gives'], x)
        for x in e['private_page']:
            self.assertEqual(reader.private_page(x['page']), x['gives'], x)

    def test_through_the_seam(self):
        e = self.rules['examples']
        for x in e['sentence']:
            names = x.get('names', [])
            if tcreport.scrub(x['text']) == x['text'] and tcreport.grey_names(x['gives'], names) == x['gives']:
                self.assertEqual(self.grey.sentence(x['text'], x['private'], names), x['gives'], x)
        for x in e['log']:
            names = x.get('names', [])
            if tcreport.scrub(x['text']) == x['text'] and tcreport.grey_names(x['gives'], names) == x['gives']:
                self.assertEqual(self.grey.log(x['text'], names), x['gives'], x)
        for x in e['private_page']:
            self.assertEqual(self.grey.private_page(x['page']), x['gives'], x)

    def test_the_labels_of_the_file(self):
        labels = self.rules['labels']
        self.assertTrue(labels, 'the file names the words that may be drawn again')
        for word in labels:
            self.assertTrue(self.grey.label(word), word)
            if word.swapcase() not in labels:
                self.assertFalse(self.grey.label(word.swapcase()), 'exactly so: ' + word)
        self.assertFalse(self.grey.label('Approve salary of the month'), 'a word not on the list')

    def test_the_pages_of_the_file(self):
        pages = self.rules['pages']
        for page in pages['open']:
            self.assertFalse(self.grey.private_page(page), page)
        for page in pages['private']:
            self.assertTrue(self.grey.private_page(page), page)
        self.assertTrue(self.grey.private_page('no.such-page'), 'a page without an entry is covered whole')

    def test_an_open_page_keeps_its_picture_but_the_boxes(self):
        open_pages = [p for p in self.rules['pages']['open'] if tcreport.PAGE.match(p)]
        if not open_pages:
            self.skipTest('this copy of grey.json names no page as open')
        request = tcreport.from_desk(desk(page=open_pages[0], boxes=[[0, 0, 5, 5]]))
        pixels = bytearray(b'\xff\x00\x00' * 100)
        data = tcreport.covered_picture((10, 10, pixels), request, self.grey)
        self.assertEqual(pixel(pixels, 10, 0, 0), tcreport.GREY)
        self.assertEqual(pixel(pixels, 10, 9, 9), (255, 0, 0))
        self.assertTrue(data.startswith(b'\x89PNG'))

    def test_the_log_keeps_its_time_with_the_reader(self):
        text = tcreport.log_text([(1_800_000_000.0, 'thinclient-wifi', 'mail to person@example.org refused')], self.grey)
        self.assertTrue(text.startswith('2027-01-15 08:00:00 thinclient-wifi: mail to '), text)
        self.assertNotIn('person@example.org', text)


class Log(unittest.TestCase):
    def test_lines_with_time_and_place_newest_last(self):
        rows = [(1_800_000_060.0, 'thinclient-wifi', 'second'), (1_800_000_000.0, 'thinclient-kiosk', 'first')]
        self.assertEqual(tcreport.log_text(rows, safe()),
                         '2027-01-15 08:00:00 thinclient-kiosk: first\n2027-01-15 08:01:00 thinclient-wifi: second\n')

    def test_the_older_lines_are_cut_at_the_limit(self):
        rows = [(1_800_000_000.0 + n, 'unit', f'line {n:04d} ' + 'x' * 80) for n in range(100)]
        text = tcreport.log_text(rows, safe(), most=2000)
        self.assertLessEqual(len(text.encode('utf-8')), 2000)
        self.assertIn('line 0099', text)
        self.assertNotIn('line 0000', text)
        self.assertEqual(tcreport.LOG_MOST, 256 * 1024)
        self.assertEqual(tcreport.log_text([], safe()), '')

    def test_no_secret_and_no_control_character_leaves(self):
        rows = [(1_800_000_000.0, 'thinclient-wifi', 'joined: psk=wifi-passphrase-42\x1b[31m'),
                (1_800_000_001.0, 'thinclient-tailnet', 'up with tskey-auth-kAbCdEf123-XyZ'),
                (1_800_000_002.0, 'thinclient-kiosk', 'line one\nline two')]
        text = tcreport.log_text(rows, safe())
        for secret in SECRETS:
            self.assertNotIn(secret, text)
        self.assertNotIn('\x1b', text)
        self.assertEqual(len(text.splitlines()), 3, 'one line stays one line')

    def test_the_journal_and_the_fault_queue(self):
        out = '\n'.join([
            json.dumps({'__REALTIME_TIMESTAMP': '1800000000000000', 'MESSAGE': 'hello', 'SYSLOG_IDENTIFIER': 'x'}),
            json.dumps({'__REALTIME_TIMESTAMP': '1800000001000000', 'MESSAGE': list(b'raw \xff'),
                        '_SYSTEMD_UNIT': 'thinclient-wifi.service'}),
            json.dumps({'MESSAGE': 'no time'}), 'not json'])
        self.assertEqual(tcreport.journal_rows(out), [(1_800_000_000.0, 'x', 'hello'),
                                                      (1_800_000_001.0, 'thinclient-wifi.service', 'raw \ufffd')])
        rows = tcreport.fault_rows([{'id': 'b' * 32, 'at': 1_800_000_000.0, 'kind': 'page_hung', 'part': 'desk',
                                     'mode': 'work', 'again': 2}, {'no': 'id'}])
        self.assertEqual(rows, [(1_800_000_000.0, 'thinclient-faults',
                                 'automatic report ' + 'b' * 32 + ' waits: page_hung, part desk, mode work, 2 more')])


def font_or_skip(case):
    try:
        return tcmark.Font.load()
    except Exception:   # noqa: BLE001 a machine without the image's font
        case.skipTest('DejaVu Sans Bold (or the other fonts tcmark knows) is not on this machine')


def pixel(pixels, width, x, y):
    at = (y * width + x) * 3
    return tuple(pixels[at:at + 3])


class Cover(unittest.TestCase):
    W, H = 200, 120

    def picture(self):
        return bytearray(b'\xff\x00\x00' * (self.W * self.H))      # all red: anything not grey shows

    def test_boxes_are_painted_solid_grey(self):
        pixels = self.picture()
        self.assertEqual(tcreport.cover(pixels, self.W, self.H, False, [(10, 10, 20, 20), (190, 110, 400, 400)]), 0)
        self.assertEqual(pixel(pixels, self.W, 10, 10), tcreport.GREY)
        self.assertEqual(pixel(pixels, self.W, 19, 19), tcreport.GREY)
        self.assertEqual(pixel(pixels, self.W, 20, 20), (255, 0, 0))
        self.assertEqual(pixel(pixels, self.W, 199, 119), tcreport.GREY, 'a box past the edge is cut at the edge')

    def test_everything_grey_without_a_font_draws_nothing(self):
        pixels = self.picture()
        self.assertEqual(tcreport.cover(pixels, self.W, self.H, True, [], [('Try again', (0, 0, 50, 20))]), 0)
        self.assertEqual(set(bytes(pixels)), set(tcreport.GREY))

    def test_words_are_drawn_again_inside_their_boxes_only(self):
        font = font_or_skip(self)
        pixels = self.picture()
        box, mbox = (20, 10, 100, 40), (10, 50, 190, 110)
        drawn = tcreport.cover(pixels, self.W, self.H, True, [], [('Try again', box), ('Off', (150, 100, 260, 130))],
                               'The page did not open for \u2587\u2587\u2587 and a long sentence that must wrap.',
                               mbox, font)
        self.assertEqual(drawn, 2, 'the label outside the picture is left out')
        inked = [(x, y) for y in range(self.H) for x in range(self.W) if pixel(pixels, self.W, x, y) != tcreport.GREY]
        self.assertTrue(inked)
        self.assertNotIn((255, 0, 0), {pixel(pixels, self.W, x, y) for x, y in inked}, 'nothing of the picture')
        for x, y in inked:
            self.assertTrue(box[0] <= x < box[2] and box[1] <= y < box[3] or mbox[0] <= x < mbox[2] and
                            mbox[1] <= y < mbox[3], (x, y))

    def test_a_word_too_long_for_its_box_is_cut_not_drawn_outside(self):
        font = font_or_skip(self)
        pixels = self.picture()
        box = (50, 50, 70, 60)
        tcreport.cover(pixels, self.W, self.H, True, [], [('A very long button word', box)], font=font)
        for y in range(self.H):
            for x in range(self.W):
                if not (box[0] <= x < box[2] and box[1] <= y < box[3]):
                    self.assertEqual(pixel(pixels, self.W, x, y), tcreport.GREY, (x, y))

    def test_the_picture_as_it_may_leave(self):
        grey = safe()
        request = tcreport.from_desk(desk(boxes=[[0, 0, 5, 5]]))
        data = tcreport.covered_picture((self.W, self.H, self.picture()), request, grey)
        self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertEqual(struct.unpack('>II', data[16:24]), (self.W, self.H))
        raw = zlib.decompress(data[data.index(b'IDAT') + 4:data.index(b'IEND') - 8])
        self.assertNotIn(b'\xff\x00\x00', raw, 'without grey.py every page is private: all grey')
        self.assertIsNone(tcreport.png(bytearray(os.urandom(self.W * self.H * 3)), self.W, self.H, most=100),
                          'it stops as soon as it is too big')
        self.assertIsNone(tcreport.covered_picture(None, request, grey))
        self.assertIsNone(tcreport.covered_picture((0, 10, bytearray()), request, grey))
        self.assertIsNone(tcreport.covered_picture((10, 10, bytearray(5)), request, grey))


class Offer(unittest.TestCase):
    def test_the_button_follows_the_offer(self):
        on = tcreport.read_offer({'ok': True, 'on': True, 'sms': False})
        self.assertEqual(on, {'on': True, 'sms': False})
        self.assertTrue(tcreport.button_shown(on, signed_in=True))
        self.assertFalse(tcreport.button_shown(on, signed_in=False), 'nobody signed in and no SMS: no button')
        self.assertTrue(tcreport.button_shown({'on': True, 'sms': True}, signed_in=False))
        self.assertFalse(tcreport.button_shown({'on': False, 'sms': True}, signed_in=True))
        for bad in ({}, {'ok': True}, {'ok': True, 'on': 1, 'sms': False}, {'ok': False, 'on': True, 'sms': True}, None):
            self.assertIsNone(tcreport.read_offer(bad))
            self.assertFalse(tcreport.button_shown(tcreport.read_offer(bad), True))


class Network:
    """The ERP, faked: each call's answer in turn; every call is kept."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, origin, name, body=None):
        self.calls.append((origin, name, body))
        return self.answers.pop(0) if self.answers else (0, {})


WORK = {'ticket': 'T' * 40, 'device': NAME, 'user': 'person@example.org', 'session_id': 's1'}
KEY = bytes(range(32))


class Queue(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.clock = Clock()
        self.work = dict(WORK)
        self.net = Network()
        self.key = KEY

    def reports(self):
        return tcreport.Reports(str(self.dir), '20270101-abc1234', lambda: ORIGIN,
                                lambda: dict(self.work) if self.work else None, call_fn=self.net, clock=self.clock,
                                key=self.key)

    def press(self, r, rid=RID, log='2027-01-15 08:00:00 unit: line\n', picture=None):
        return r.take(tcreport.from_desk(desk(id=rid)), log, picture, fault='c' * 32)

    def test_the_press_time_is_neither_kept_nor_sent(self):
        r = self.reports()
        at = 1_799_999_999_777.0
        r.take(tcreport.from_desk(desk(at=at)), 'line\n', None, fault='c' * 32)
        kept = json.loads((self.dir / 'error-reports.json').read_text(encoding='utf-8'))
        self.assertEqual(kept['queue'][0]['at'], self.clock.now, "the queue's own time, not the press's `at`")
        self.assertNotIn(str(int(at)), json.dumps(kept))
        self.net.answers = [(200, {'ok': True, 'case': 'T-1', 'state': 'open', 'joined': False}), (200, {'ok': True})]
        r.send_one()
        self.assertNotIn('at', json.loads(self.net.calls[0][2]['report']))
        self.assertNotIn(str(int(at)), json.dumps(self.net.calls))

    def test_open_then_attach_then_gone(self):
        r = self.reports()
        self.assertEqual(self.press(r, picture=b'\x89PNGpicture'), 'waiting')
        self.assertEqual(r.state(RID), ('waiting', ''))
        self.clock.now += 42
        self.net.answers = [(200, {'ok': True, 'case': 'T-1042', 'state': 'open', 'joined': False}),
                            (200, {'ok': True}), (200, {'ok': True})]
        self.assertEqual(r.send_one(), 0)
        origin, name, body = self.net.calls[0]
        self.assertEqual((origin, name, set(body)), (ORIGIN, 'open', {'report', 'ticket'}))
        report = json.loads(body['report'])
        self.assertEqual(report, {'v': 1, 'id': RID, 'client': 'thin', 'name': NAME, 'version': '20270101-abc1234',
                                  'kind': 'page_not_open', 'page': 'hr.leave', 'code': 'PAGE_TIMEOUT',
                                  'message': 'The page did not open.', 'ago_s': 42, 'fault': 'c' * 32})
        self.assertNotIn('person@example.org', body['report'], 'the ERP takes the person from the ticket')
        self.assertEqual(r.state(RID), ('sent', 'T-1042'))
        r.send_one()
        r.send_one()
        parts = {b['part']: b for _, n, b in self.net.calls if n == 'attach'}
        self.assertEqual(set(parts), {'log', 'picture'})
        data = base64.b64decode(parts['log']['data'])
        self.assertEqual(data, b'2027-01-15 08:00:00 unit: line\n')
        self.assertEqual(parts['log']['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(parts['log']['ticket'], WORK['ticket'])
        self.assertEqual((parts['log']['client'], parts['log']['name']), ('thin', NAME), 'a ticket counts with them')
        self.assertEqual(r.send_one(), 0)
        self.assertEqual(r.waiting, 0)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['error-reports.json'], 'a sent one is deleted')
        self.assertEqual(r.state(RID), ('sent', 'T-1042'))
        self.assertNotIn(WORK['ticket'], (self.dir / 'error-reports.json').read_text(), 'the ticket is never kept')
        self.assertNotIn('person@example.org', (self.dir / 'error-reports.json').read_text())

    def test_the_same_press_again_sends_nothing_new(self):
        r = self.reports()
        self.press(r)
        self.assertEqual(self.press(r), 'waiting')
        self.assertEqual(r.waiting, 1)

    def test_nobody_signed_in_nothing_is_kept(self):
        self.work = None
        r = self.reports()
        self.assertEqual(self.press(r), 'failed')
        self.assertEqual(r.waiting, 0)

    def test_five_at_most_the_oldest_goes(self):
        r = self.reports()
        for n in range(6):
            self.press(r, rid=f'{n:032x}')
        self.assertEqual(r.waiting, tcreport.KEPT)
        self.assertEqual(r.state(f'{0:032x}'), ('failed', ''))

    def test_kept_across_a_restart_and_gone_after_seven_days(self):
        self.press(self.reports())
        r = self.reports()
        self.assertEqual(r.state(RID), ('waiting', ''))
        self.clock.now += tcreport.KEPT_SECONDS + 1
        self.assertEqual(r.send_one(), tcreport.HOUR)
        self.assertEqual(r.state(RID), ('failed', ''))
        self.assertEqual(self.net.calls, [])

    def test_the_person_is_a_keyed_value(self):
        r = self.reports()
        self.press(r)
        kept = json.loads((self.dir / 'error-reports.json').read_text(encoding='utf-8'))
        entry = kept['queue'][0]
        self.assertEqual(entry['who'], hmac.new(KEY, b'person@example.org', hashlib.sha256).hexdigest())
        self.assertNotEqual(entry['who'], hashlib.sha256(b'person@example.org').hexdigest(), 'not a plain hash')
        self.assertEqual(kept['key'], tcreport.key_id(KEY))
        self.assertNotIn(KEY.hex(), json.dumps(kept), 'the key is never in the queue')
        self.assertEqual(tcreport.who(dict(WORK, user=' Person@Example.org '), KEY), entry['who'], 'in lower case')
        self.assertNotEqual(tcreport.who(WORK, b'k' * 32), entry['who'], 'another PC, another value')

    def test_a_new_key_drops_the_kept_reports(self):
        self.press(self.reports(), picture=b'\x89PNGpicture')
        self.key = b'n' * 32
        r = self.reports()
        self.assertEqual(r.waiting, 0, 'they can no longer be matched to their person')
        self.assertEqual(r.state(RID), ('failed', ''))
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['error-reports.json'], 'the parts go too')
        self.assertEqual(r.send_one(), tcreport.HOUR)
        self.assertEqual(self.net.calls, [], 'never sent with no owner binding')
        self.key = KEY
        self.assertEqual(self.reports().waiting, 0, 'the old key back does not bring them back')

    def test_stray_parts_are_deleted_at_the_start(self):
        self.press(self.reports())
        for name in ('b' * 32 + '.log.b64', 'c' * 32 + '.png.b64', RID + '.png.b64.new', RID + '.log.b64.new'):
            (self.dir / name).write_text('x')
        (self.dir / 'reports.json').write_text('{}')        # the fault queue's own file stays
        self.reports()
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()),
                         sorted(['error-reports.json', RID + '.log.b64', 'reports.json']))

    def test_the_key_of_this_pc(self):
        path = self.dir / 'vault' / 'error-reports' / 'key'
        vault = str(self.dir / 'vault')
        key, kept = tcreport.report_key(str(path), vault, mounted=lambda folder: folder == vault)
        self.assertTrue(kept)
        self.assertEqual(len(key), 32)
        self.assertEqual(path.read_bytes(), key)
        if hasattr(os, 'getuid'):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(tcreport.report_key(str(path), vault, mounted=lambda folder: True), (key, True), 'made once')
        path.write_bytes(b'short')
        new, kept = tcreport.report_key(str(path), vault, mounted=lambda folder: True)
        self.assertTrue(kept)
        self.assertNotEqual(new, key, 'a key of another length is replaced')
        other, kept = tcreport.report_key(str(self.dir / 'none' / 'key'), vault, mounted=lambda folder: False)
        self.assertFalse(kept, 'no vault open: for this start only')
        self.assertEqual(len(other), 32)
        self.assertFalse((self.dir / 'none').exists(), 'nothing written without the vault')

    def test_only_with_the_same_persons_ticket(self):
        r = self.reports()
        self.press(r)
        self.work = dict(WORK, user='someone-else', ticket='U' * 40)
        self.assertEqual(r.send_one(), tcreport.HOUR)
        self.assertEqual(self.net.calls, [])
        self.work = dict(WORK, ticket='V' * 40, session_id='s2')        # the same person, signed in again
        self.net.answers = [(200, {'ok': True, 'case': 'T-7'})]
        r.send_one()
        self.assertEqual(self.net.calls[0][2]['ticket'], 'V' * 40)

    def test_the_refusals(self):
        r = self.reports()
        self.press(r)
        self.net.answers = [(409, {'ok': False, 'code': 'id_taken'})]
        r.send_one()
        self.assertEqual(r.state(RID), ('failed', ''))
        for code in ('bad_request', 'too_big'):
            r = self.reports()
            rid = hashlib.md5(code.encode()).hexdigest()
            self.press(r, rid=rid)
            self.net.answers = [(400, {'ok': False, 'code': code})]
            r.send_one()
            self.assertEqual(r.state(rid), ('failed', ''), code)

    def test_not_known_waits_for_the_next_sign_in(self):
        r = self.reports()
        self.press(r)
        self.net.answers = [(403, {'ok': False, 'code': 'not_known'})]
        r.send_one()
        self.assertEqual(r.send_one(), tcreport.HOUR, 'not again with the same session')
        self.assertEqual(len(self.net.calls), 1)
        self.work = dict(WORK, ticket='W' * 40, session_id='s3')
        self.net.answers = [(200, {'ok': True, 'case': 'T-8'})]
        r.send_one()
        self.assertEqual(r.state(RID), ('sent', 'T-8'))

    def test_limits_and_off_wait(self):
        r = self.reports()
        self.press(r)
        self.net.answers = [(429, {'ok': False, 'code': 'too_many', 'wait_s': 120})]
        r.send_one()
        self.assertEqual(r.send_one(), 120)
        self.clock.now += 121
        self.net.answers = [(404, {'ok': False, 'code': 'off'})]
        r.send_one()
        self.assertEqual(r.send_one(), tcreport.HOUR)
        self.assertEqual(len(self.net.calls), 2)

    def test_no_answer_tries_again_after_1_5_15_then_60_minutes(self):
        r = self.reports()
        self.press(r)
        waits = [r.send_one() for _ in range(5)]
        self.assertEqual(waits, [60, 300, 900, 3600, 3600])
        self.assertEqual(r.state(RID), ('waiting', ''), 'never "sent" before the ERP said ok')

    def test_every_case_is_opened_first_and_a_stuck_part_holds_up_no_other(self):
        r = self.reports()
        self.press(r, rid='a' * 32)
        self.press(r, rid='b' * 32)
        self.net.answers = [(200, {'ok': True, 'case': 'T-1'}), (200, {'ok': True, 'case': 'T-2'}),
                            (503, {}), (200, {'ok': True})]
        for _ in range(4):
            r.send_one()
            self.clock.now += 1
        self.assertEqual([(n, json.loads(b['report'])['id'] if n == 'open' else b['id']) for _, n, b in self.net.calls],
                         [('open', 'a' * 32), ('open', 'b' * 32), ('attach', 'a' * 32), ('attach', 'b' * 32)])
        self.assertEqual(r.state('b' * 32), ('sent', 'T-2'))

    def test_a_part_the_erp_refuses_does_not_undo_the_case(self):
        r = self.reports()
        self.press(r)
        self.net.answers = [(200, {'ok': True, 'case': 'T-9'}), (413, {'ok': False, 'code': 'too_big'})]
        r.send_one()
        r.send_one()
        self.assertEqual(r.send_one(), 0)
        self.assertEqual(r.state(RID), ('sent', 'T-9'))


class FaultsService(unittest.TestCase):
    """thinclient-faults: a press on its socket."""

    def setUp(self):
        self.script = load('thinclient_faults_report', SBIN / 'thinclient-faults')
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        svc = self.script.Service.__new__(self.script.Service)
        svc.faults = mock.Mock(quiet=False, queue=[], last={}, lock=threading.RLock())
        svc.reports = tcreport.Reports(str(self.dir), '20270101-abc1234', lambda: ORIGIN, lambda: dict(WORK),
                                       call_fn=Network(), clock=Clock(), key=KEY)
        svc.grey, svc.units, svc.font = safe(), ['thinclient-wifi'], None
        self.svc = svc
        no_wait = mock.patch.object(tcreport, 'LOOK_GAP', 0)      # the looks' wait is tested in LookedFrame
        no_wait.start()
        self.addCleanup(no_wait.stop)

    def press(self, msg):
        conn = mock.Mock()
        with mock.patch.object(tcreport, 'capture', return_value=None), \
                mock.patch.object(tcreport, 'desk_alone', return_value=False), \
                mock.patch.object(self.script, 'journal_lines', return_value=json.dumps(
                {'__REALTIME_TIMESTAMP': '1800000000000000', 'MESSAGE': 'psk=wifi-passphrase-42',
                 'SYSLOG_IDENTIFIER': 'thinclient-wifi'})):
            self.svc.report(conn, {'what': 'report', 'report': msg})
        conn.close.assert_called_once()
        return [json.loads(line) for call in conn.sendall.call_args_list for line in call.args[0].splitlines()]

    def press_frame(self, msg, alone, arrived=None, age=0.05):
        """A press with a frame of red, the Desk alone or not at the three looks, `age` seconds after it reached
        desk-support.js (None: no `at`); the request the cover got (None: no picture was covered)."""
        if age is not None and 'at' not in msg:
            msg = dict(msg, at=(time.time() - age) * 1000)
        seen = []
        real = tcreport.covered_picture

        def spy(taken, request, grey, font=None):
            seen.append(json.loads(json.dumps(request)))
            return real(taken, request, grey, font)
        conn = mock.Mock()
        with mock.patch.object(tcreport, 'capture', return_value=(10, 10, bytearray(b'\xff\x00\x00' * 100))), \
                mock.patch.object(tcreport, 'desk_alone', side_effect=list(alone)), \
                mock.patch.object(tcreport, 'covered_picture', side_effect=spy), \
                mock.patch.object(self.script, 'journal_lines', return_value=''):
            self.svc.report(conn, {'what': 'report', 'report': msg}, arrived)
        return seen[0] if seen else None

    def test_the_desk_not_alone_before_or_after_the_frame_all_grey_and_no_words(self):
        self.svc.grey = tcreport.Grey(str(CARRIED / 'grey.json'))
        rules = json.loads((CARRIED / 'grey.json').read_text(encoding='utf-8'))
        page = next(p for p in rules['pages']['open'] if tcreport.PAGE.match(p))
        words = dict(labels=[{'text': 'Report error', 'box': [1, 1, 5, 5]}], message_box=[0, 0, 9, 9])
        for n, alone in enumerate(([False, True, True], [True, False, True], [True, True, False],
                                   [False, False, False])):
            got = self.press_frame(desk(id='%x' % (n + 1) * 32, page=page, **words), alone)
            self.assertEqual((got['all'], got['boxes'], got['labels'], got['message_box']), (True, [], [], None), alone)
        got = self.press_frame(desk(id='e' * 32, page=page, **words), [True, True, True])
        self.assertFalse(got['all'], 'alone at every look: the open page keeps its picture but the boxes')
        self.assertEqual(len(got['labels']), 1)

    def test_no_picture_without_a_good_press_time_the_case_goes(self):
        for n, (age, at) in enumerate(((None, None), (-1, None), (tcreport.FRAME_SECONDS + 0.2, None),
                                       (None, 'soon'), (None, float('nan')))):
            rid = '%x' % (n + 1) * 32
            msg = desk(id=rid) if at is None else desk(id=rid, at=at)
            self.assertIsNone(self.press_frame(msg, [True, True, True], age=age), (age, at))
            self.assertFalse((self.dir / (rid + '.png.b64')).exists())
        kept = json.loads((self.dir / 'error-reports.json').read_text(encoding='utf-8'))
        self.assertEqual(len(kept['queue']), 5, 'each case goes all the same')
        self.assertIsNotNone(self.press_frame(desk(id='e' * 32), [True, True, True], age=1.0), 'a second old: taken')

    def test_a_press_that_reached_the_service_too_long_ago_goes_without_a_picture(self):
        got = self.press_frame(desk(), [True, True, True], arrived=time.monotonic() - tcreport.FRAME_SECONDS - 1)
        self.assertIsNone(got, 'no frame is covered or kept: the Desk may already show another page')
        kept = json.loads((self.dir / 'error-reports.json').read_text(encoding='utf-8'))
        self.assertEqual(len(kept['queue']), 1, 'the case goes all the same')
        self.assertFalse((self.dir / (RID + '.png.b64')).exists())

    def test_taken_first_then_kept(self):
        self.assertEqual(self.press(desk()), [{'taken': True}, {'state': 'waiting'}])
        self.assertEqual(self.svc.reports.waiting, 1)
        kept = base64.b64decode((self.dir / (RID + '.log.b64')).read_text())
        self.assertIn(b'thinclient-wifi: psk=[removed]', kept)
        self.assertNotIn(b'wifi-passphrase-42', kept)
        self.assertEqual(self.press(desk()), [{'taken': True}, {'state': 'waiting'}], 'the same press: nothing new')

    def asked(self, *people):
        """reports.work answering these in turn, then somebody else: who is asked, and how often."""
        other = dict(WORK, user='someone-else@example.org', ticket='U' * 40)
        answers, calls = list(people), []

        def work():
            calls.append(1)
            return dict(answers.pop(0)) if answers else dict(other)
        self.svc.reports.work = work
        return calls

    def test_who_is_asked_once_at_the_press(self):
        calls = self.asked(WORK, WORK)          # at the press, and the same person when the picture is taken
        self.assertEqual(self.press(desk()), [{'taken': True}, {'state': 'waiting'}])
        self.assertEqual(len(calls), 2, 'not asked again while the log is read or the report kept')
        kept = json.loads((self.dir / 'error-reports.json').read_text(encoding='utf-8'))
        self.assertEqual(kept['queue'][0]['who'], tcreport.who(WORK, KEY), 'the person at the press, not a later one')

    def test_somebody_else_in_by_the_picture_nothing_is_kept(self):
        self.asked(WORK)
        self.assertEqual(self.press(desk()), [{'taken': True}, {'state': 'failed'}])
        self.assertEqual(self.svc.reports.waiting, 0)
        self.assertEqual(list(self.dir.iterdir()), [], 'nothing written')

    def test_the_message_and_the_log_lose_the_names(self):
        self.press(desk(message='No leave for person@example.org', names=['Jane Example']))
        kept = (self.dir / 'error-reports.json').read_text(encoding='utf-8')
        self.assertIn('No leave for ' + tcreport.GREY_MARK, json.loads(kept)['queue'][0]['message'])
        self.assertNotIn('person@example.org', kept)
        self.assertNotIn('Jane Example', kept, 'the names are never kept')

    def test_not_while_personal_runs_and_not_a_report(self):
        self.svc.faults.quiet = 'personal'
        self.assertEqual(self.press(desk()), [{'taken': True}, {'state': 'failed'}])
        self.svc.faults.quiet = False
        self.assertEqual(self.press(desk(kind='x')), [{'taken': True}, {'state': 'failed'}])
        self.assertEqual(self.svc.reports.waiting, 0)

    def test_the_administrators_ssh_lines_do_not_go(self):
        with mock.patch.object(self.script, 'SUPPORT_REPORT', str(SBIN / 'thinclient-support-report')):
            units = self.script.journal_units()
        self.assertNotIn('thinclient-ssh', units)
        self.assertIn('thinclient-wifi', units)
        self.assertEqual(units[-1], 'thinclient-faults')

    def test_the_socket_takes_a_report_with_its_labels(self):
        text = (SBIN / 'thinclient-faults').read_text(encoding='utf-8')
        self.assertIn("raw.get('what') == 'report'", text)
        self.assertIn('self.reports.run', text)
        self.assertIn('self.reports.soon()', text)
        self.assertGreater(self.script.WORD_MOST, len(json.dumps(
            {'what': 'report', 'report': desk(labels=[{'text': 'x' * 40, 'box': [1000.5, 1000.5, 1000.5, 1000.5]}] * 32,
                                               boxes=[[1000.5] * 4] * 32, message='x' * 300,
                                               names=['\u0c30' * 80] * 200)})))


class LookedFrame(unittest.TestCase):
    """tcreport.looked_frame: look, wait, look, the frame, look; all within one deadline from the press's arrival."""
    FRAME = (2, 2, bytearray(12))

    def run_looks(self, alone=(True, True, True), cost=0.01, frame_cost=0.2, frame=FRAME):
        clock, steps, answers = Clock(100.0), [], list(alone)

        def look(seconds=None):
            steps.append(('look', round(clock.now - 100, 3), seconds))
            clock.now += cost
            return answers.pop(0)

        def take(seconds=None):
            steps.append(('frame', round(clock.now - 100, 3), seconds))
            clock.now += frame_cost
            return frame

        def sleep(seconds):
            steps.append(('wait', round(clock.now - 100, 3), seconds))
            clock.now += seconds
        with mock.patch.object(tcreport, 'desk_alone', side_effect=look), \
                mock.patch.object(tcreport, 'capture', side_effect=take):
            got = tcreport.looked_frame(100.0, clock=clock, sleep=sleep)
        return got, steps

    def test_look_wait_look_frame_look(self):
        got, steps = self.run_looks()
        self.assertEqual(got, (self.FRAME, True))
        self.assertEqual([s[0] for s in steps], ['look', 'wait', 'look', 'frame', 'look'])
        self.assertEqual(steps[1][2], tcreport.LOOK_GAP)
        self.assertEqual(tcreport.LOOK_GAP, 0.25)

    def test_the_frame_comes_after_a_closed_windows_last_pixels_are_gone(self):
        _, steps = self.run_looks()
        first = steps[0][1]
        frame = next(s for s in steps if s[0] == 'frame')[1]
        self.assertGreaterEqual(frame - first, 0.25, 'a window sway no longer lists stays about 200 ms on the screen')

    def test_any_look_that_says_no_greys_all_of_it(self):
        for alone in ([False, True, True], [True, False, True], [True, True, False]):
            got, _ = self.run_looks(alone)
            self.assertEqual(got, (self.FRAME, False), alone)

    def test_every_step_is_given_only_the_time_left(self):
        _, steps = self.run_looks()
        for kind, at, seconds in steps:
            if kind != 'wait':
                self.assertAlmostEqual(seconds, tcreport.FRAME_SECONDS - at, places=6, msg=kind)

    def test_past_the_deadline_no_picture(self):
        got, steps = self.run_looks(frame_cost=tcreport.FRAME_SECONDS)
        self.assertEqual(got, (None, False), 'the frame was ready too late: the Desk may already show another page')
        got, steps = self.run_looks(cost=0.8)
        self.assertEqual(got, (None, False), 'slow looks: no time left for the frame')
        self.assertNotIn('frame', [s[0] for s in steps])
        got, steps = self.run_looks(cost=tcreport.FRAME_SECONDS)
        self.assertEqual(got, (None, False))
        self.assertEqual([s[0] for s in steps], ['look'], 'no wait when no time is left for it')

    def test_no_frame_no_picture(self):
        got, _ = self.run_looks(frame=None)
        self.assertEqual(got, (None, False))

    def test_the_deadline_is_before_the_desk_paints_again(self):
        self.assertLessEqual(tcreport.FRAME_SECONDS, 1.8, 'the Desk paints again 2 seconds after the press')
        self.assertGreater(tcreport.FRAME_SECONDS, tcreport.LOOK_GAP + 0.9)

    def test_the_service_passes_when_the_press_arrived(self):
        text = (SBIN / 'thinclient-faults').read_text(encoding='utf-8')
        self.assertIn('args=(conn.dup(), raw, time.monotonic(), time.time())', text)
        self.assertIn("tcreport.press_arrived(request.get('at'), arrived, wall)", text)
        self.assertIn('tcreport.looked_frame(pressed)', text)

    def test_a_second_on_the_way_leaves_0_7_seconds(self):
        wall, mono = 1_800_000_000.0, 100.0
        pressed = tcreport.press_arrived((wall - 1) * 1000, mono, wall)
        self.assertAlmostEqual(pressed, 99.0, places=6)
        clock, asked = Clock(mono), []

        def look(seconds=None):
            asked.append(seconds)
            return True
        with mock.patch.object(tcreport, 'desk_alone', side_effect=look), \
                mock.patch.object(tcreport, 'capture', return_value=self.FRAME):
            tcreport.looked_frame(pressed, clock=clock, sleep=lambda s: None)
        self.assertAlmostEqual(asked[0], 0.7, places=6)

    def test_missing_negative_or_too_old_no_deadline(self):
        wall = 1_800_000_000.0
        for at in (None, 'x', True, float('inf'), float('nan'), (wall + 0.5) * 1000,
                   (wall - tcreport.FRAME_SECONDS - 0.01) * 1000):
            self.assertIsNone(tcreport.press_arrived(at, 100.0, wall), at)
        self.assertAlmostEqual(tcreport.press_arrived(wall * 1000, 100.0, wall), 100.0)


class ConsentHost(unittest.TestCase):
    def setUp(self):
        self.host = load('thinclient_consent_host_report', SBIN / 'thinclient-consent-host')

    def test_a_report_with_200_names_is_read(self):
        msg = json.dumps(desk(labels=[{'text': 'x' * 40, 'box': [1000.5] * 4}] * 32, boxes=[[1000.5] * 4] * 32,
                              message='x' * 300, names=['\u0c30' * 80] * 200), ensure_ascii=False).encode('utf-8')
        self.assertGreater(self.host.IN_MOST, len(msg))

    def test_the_full_name_the_desk_showed_goes_with_the_names(self):
        self.host.lock_name({'name': 'Jane Example', 'user': 'person@example.org'}, call=lambda verb, args: None)
        word = self.host.report_word(desk(names=['Sam Sample']))
        self.assertEqual(word['report']['names'], ['Jane Example', 'Sam Sample'])
        self.assertEqual(self.host.report_word(desk(names=['Jane Example']))['report']['names'], ['Jane Example'])

    def test_report_is_in_can(self):
        self.assertIn('report', self.host.CAN)
        self.assertIn('report', self.host.tc_info('boot=live')['can'])

    def test_the_press_time_is_passed_on_as_a_finite_number(self):
        self.assertEqual(self.host.report_word(desk(at=1_800_000_000_123))['report']['at'], 1_800_000_000_123)
        for bad in ('x', float('nan'), True):
            self.assertNotIn('at', self.host.report_word(desk(at=bad))['report'], bad)

    def test_the_word_for_thinclient_faults(self):
        self.assertEqual(self.host.report_word(desk(extra='x', source='desk')),
                         {'what': 'report', 'report': {k: v for k, v in desk().items() if k not in ('source', 'type')}})
        self.assertIsNone(self.host.report_word(desk(id='x')))

    def test_what_the_desk_is_told(self):
        told = []
        lines = (x for x in [{'taken': True}, {'state': 'waiting'}])
        states = iter([('waiting', ''), ('sent', 'T-1042')])
        with mock.patch.object(self.host, '_faults_lines', return_value=lines), \
                mock.patch.object(self.host, 'report_state', side_effect=lambda rid, path=None: next(states)):
            self.host.report_tell(desk(), told.append, sleep=lambda s: None)
        self.assertEqual(told, [{'type': 'report-taken', 'id': RID},
                                {'type': 'report-state', 'id': RID, 'state': 'waiting', 'case': ''},
                                {'type': 'report-state', 'id': RID, 'state': 'sent', 'case': 'T-1042'}])

    def test_without_thinclient_faults_it_failed(self):
        told = []
        with mock.patch.object(self.host, 'FAULTS_SOCK', str(Path(tempfile.gettempdir()) / 'no-such-faults.sock')):
            self.host.report_tell(desk(), told.append, sleep=lambda s: None)
        self.assertEqual(told, [{'type': 'report-taken', 'id': RID},
                                {'type': 'report-state', 'id': RID, 'state': 'failed', 'case': ''}])


class Extension(unittest.TestCase):
    def test_the_desks_page_only_and_the_two_answers_back(self):
        background = (EXTENSION / 'background.js').read_text(encoding='utf-8')
        self.assertIn("const DESK_ONLY = ['cover-ok', 'support-state', 'support-ended', 'report-taken', 'report-state'];",
                      background)
        branch = background[background.index("if (msg && msg.type === 'report') {"):]
        self.assertIn('origin !== deskOrigin || sender.frameId !== 0', branch[:branch.index('return;')])
        support = (EXTENSION / 'desk-support.js').read_text(encoding='utf-8')
        self.assertIn("if (d.type === 'report') return reportShape(d);", support)
        self.assertIn("m.type === 'report-taken'", support)
        self.assertIn("m.type === 'report-state'", support)
        for text in (background, support):
            self.assertIn("'page_not_open', 'sign_in_failed', 'start_failed', 'other'", text)
            self.assertIn('d.boxes.length <= MAX_BOXES' if text is support else 'm.boxes.length <= MAX_BOXES', text)
        self.assertEqual(tcreport.BOXES_MOST, 32)
        self.assertNotIn('report-hello', background + support, 'dropped in the contract, version 2')


# The background with a fake chrome API: the Desk at DESK, windows and frames as the case says; every error event and
# frame-status message fed in turn; what was sent to which tab's top frame comes back (contract section 24).
FRAME_HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const sent = []; const errors = []; const messages = []; let clock = 0;
const ev = () => ({addListener: () => {}});
const chrome = {
  runtime: {onConnect: ev(), connectNative: () => ({onMessage: ev(), onDisconnect: ev(), postMessage: () => {}}),
            onMessage: {addListener: (f) => messages.push(f)}, getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: () => {}, sendMessage: (id, m, o, cb) => { sent.push([id, m, o]); if (cb) cb(); }, update: () => {},
         onCreated: ev(), onUpdated: ev(), onRemoved: ev()},
  webNavigation: {onErrorOccurred: {addListener: (f) => errors.push(f)}, onCommitted: ev(),
                  getFrame: (q, cb) => cb(c.frames[String(q.frameId)] || null)},
  webRequest: {onCompleted: ev()},
  windows: {onCreated: ev(), getAll: (q, cb) => cb(c.windows), remove: () => {}},
};
const desk = Promise.resolve({json: () => ({desk: c.desk})});
const sandbox = {chrome, fetch: () => desk, setTimeout: (f) => f(), setInterval: () => 0, Map, Set,
                 Date: {now: () => clock}, URL, console};
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), sandbox);
(async () => {
  for (const e of c.events) {
    clock = e.at || 0;
    if (e.error) errors.forEach((f) => f(e.error));
    if (e.status) messages.forEach((f) => f({type: 'frame-status', status: e.status}, e.sender, () => {}));
    await new Promise((r) => setImmediate(r)); await new Promise((r) => setImmediate(r));
  }
  process.stdout.write(JSON.stringify(sent));
})();
"""

# frame-status.js in a fake frame: where it stands, its document's answer; what it tells the background comes back.
STATUS_HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const told = []; let ready = null;
const top = {}; const parent = c.where === 'nested' ? {} : top;
const win = c.where === 'top' ? top : {};
win.top = top; win.parent = c.where === 'top' ? top : parent;
const sandbox = {
  window: win,
  performance: {getEntriesByType: () => (c.entry ? [c.entry] : [])},
  document: {addEventListener: (name, f) => { ready = f; }},
  chrome: {runtime: {sendMessage: (m, cb) => { told.push(m); if (cb) cb(); }, lastError: undefined}},
};
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), sandbox);
if (c.later) { sandbox.performance.getEntriesByType = () => [c.later]; if (ready) ready(); }
process.stdout.write(JSON.stringify(told));
"""

DESK = 'https://erp.example.com/app/home'
KIOSK_WINDOW = {'id': 1, 'type': 'app', 'tabs': [{'id': 10, 'url': DESK}]}


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class FrameFailed(unittest.TestCase):
    """Contract section 24: the Desk's page is told when a page directly inside it did not open."""

    def run_case(self, events, windows=(KIOSK_WINDOW,), frames=None):
        case = {'desk': DESK, 'events': events, 'windows': list(windows), 'frames': frames or {}}
        out = subprocess.run(['node', '-e', FRAME_HARNESS, str(EXTENSION / 'background.js'), json.dumps(case)],
                             capture_output=True, text=True, check=True, timeout=30)
        return [(tab, m['message'], m['origin'], o) for tab, m, o in json.loads(out.stdout)
                if m.get('type') == 'support-to-desk']

    @staticmethod
    def error(error='net::ERR_CONNECTION_REFUSED', frame=5, parent=0, tab=10,
              url='https://mail.example.com/some/path?who=person@example.org', at=0):
        return {'at': at, 'error': {'tabId': tab, 'frameId': frame, 'parentFrameId': parent, 'url': url, 'error': error}}

    def test_no_answer_goes_to_the_desks_page_with_the_origin_only(self):
        self.assertEqual(self.run_case([self.error()]),
                         [(10, {'type': 'frame-failed', 'origin': 'https://mail.example.com', 'code': 'NO_ANSWER'},
                           'https://erp.example.com', {'frameId': 0})])

    def test_not_for_a_stopped_load_or_the_thin_clients_own_blocks(self):
        for error in ('net::ERR_ABORTED', 'net::ERR_BLOCKED_BY_ADMINISTRATOR', 'net::ERR_BLOCKED_BY_CLIENT',
                      'net::ERR_HTTP_RESPONSE_CODE_FAILURE'):
            self.assertEqual(self.run_case([self.error(error=error)]), [], error)

    def test_only_a_frame_directly_inside_the_desks_page(self):
        self.assertEqual(self.run_case([self.error(parent=3)]), [], 'deeper inside')
        self.assertEqual(self.run_case([self.error(frame=0, parent=-1)]), [], 'the top frame itself')
        other = {'id': 1, 'type': 'app', 'tabs': [{'id': 10, 'url': 'https://elsewhere.example.com/'}]}
        self.assertEqual(self.run_case([self.error()], windows=[other]), [], 'not the Desk in that tab')
        popup = {'id': 2, 'type': 'popup', 'tabs': [{'id': 20, 'url': DESK}]}
        self.assertEqual(self.run_case([self.error(tab=20)], windows=[KIOSK_WINDOW, popup]), [], 'another window')

    def test_server_error_from_the_frames_own_answer(self):
        sender = {'tab': {'id': 10}, 'frameId': 5, 'origin': 'https://drive.example.com'}
        frames = {'5': {'parentFrameId': 0, 'url': 'https://drive.example.com/x'}}
        self.assertEqual(self.run_case([{'status': 502, 'sender': sender}], frames=frames),
                         [(10, {'type': 'frame-failed', 'origin': 'https://drive.example.com', 'code': 'SERVER_ERROR'},
                           'https://erp.example.com', {'frameId': 0})])
        self.assertEqual(self.run_case([{'status': 404, 'sender': sender}], frames=frames), [], 'below 500')
        sandboxed = dict(sender, origin='null')
        self.assertEqual(self.run_case([{'status': 500, 'sender': sandboxed}], frames=frames)[0][1]['origin'],
                         'https://drive.example.com', 'a sandboxed frame: its own address')
        self.assertEqual(self.run_case([{'status': 503, 'sender': sender}],
                                       frames={'5': {'parentFrameId': 2}}), [], 'deeper inside')

    def test_the_same_once_in_ten_seconds(self):
        got = self.run_case([self.error(at=0), self.error(at=5000), self.error(at=11000)])
        self.assertEqual(len(got), 2)

    def test_no_permission_to_watch_other_sites(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['host_permissions'], ['https://*/outpost.goauthentik.io/callback*'], 'P252')
        [entry] = [cs for cs in manifest['content_scripts'] if 'frame-status.js' in cs['js']]
        self.assertTrue(entry['all_frames'])


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class FrameStatus(unittest.TestCase):
    def run_case(self, **case):
        out = subprocess.run(['node', '-e', STATUS_HARNESS, str(EXTENSION / 'frame-status.js'), json.dumps(case)],
                             capture_output=True, text=True, check=True, timeout=30)
        return json.loads(out.stdout)

    def test_a_frame_directly_inside_the_top_answered_500_or_above(self):
        self.assertEqual(self.run_case(where='child', entry={'responseStatus': 503}), [{'type': 'frame-status', 'status': 503}])
        self.assertEqual(self.run_case(where='child', entry={'responseStatus': 200}), [])
        self.assertEqual(self.run_case(where='top', entry={'responseStatus': 500}), [], 'the top frame: not its part')
        self.assertEqual(self.run_case(where='nested', entry={'responseStatus': 500}), [], 'deeper inside')
        self.assertEqual(self.run_case(where='child', entry={}, later={'responseStatus': 500}),
                         [{'type': 'frame-status', 'status': 500}], 'read again once the document is there')
        self.assertEqual(self.run_case(where='child', entry={'responseStatus': 0}, later={'responseStatus': 502}),
                         [{'type': 'frame-status', 'status': 502}], 'a 0 at the start is no answer yet')
        self.assertEqual(self.run_case(where='child', entry={'responseStatus': 0}, later={'responseStatus': 0}), [])


# desk-support.js in a fake top frame: the Desk's page posts a report; what goes to the background comes back.
SUPPORT_HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const sent = []; const listeners = {};
const win = {addEventListener: (name, f) => { listeners[name] = f; }, postMessage: () => {}};
win.top = win;
const sandbox = {window: win, location: {origin: c.origin},
                 chrome: {runtime: {id: 'x', sendMessage: (m, cb) => { sent.push(m); if (cb) cb(); },
                                    lastError: undefined, onMessage: {addListener: () => {}}}},
                 Date: {now: () => c.now}};
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), sandbox);
listeners.message({source: win, origin: c.origin, data: c.data});
process.stdout.write(JSON.stringify(sent));
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class DeskSupportReport(unittest.TestCase):
    def run_case(self, data, now=1_800_000_000_500):
        case = {'origin': 'https://erp.example.com', 'now': now, 'data': data}
        out = subprocess.run(['node', '-e', SUPPORT_HARNESS, str(EXTENSION / 'desk-support.js'), json.dumps(case)],
                             capture_output=True, text=True, check=True, timeout=30)
        return json.loads(out.stdout)

    def test_the_press_time_is_the_scripts_own_never_the_pages(self):
        [sent] = self.run_case(desk(at=1))
        self.assertEqual(sent['at'], 1_800_000_000_500, "the page's `at` is never used")
        [sent] = self.run_case(desk())
        self.assertEqual(sent['at'], 1_800_000_000_500)


class BackgroundReport(unittest.TestCase):
    def test_the_press_time_passes_as_a_finite_number(self):
        background = (EXTENSION / 'background.js').read_text(encoding='utf-8')
        shape = background[background.index('function reportShape(m) {'):]
        shape = shape[:shape.index('\n}\n')]
        self.assertIn("if (typeof m.at === 'number' && Number.isFinite(m.at)) out.at = m.at;", shape)


class DeskSupportFrame(unittest.TestCase):
    def test_the_desks_page_gets_the_origin_and_the_code_only(self):
        support = (EXTENSION / 'desk-support.js').read_text(encoding='utf-8')
        branch = support[support.index("if (m.type === 'frame-failed') {"):]
        branch = branch[:branch.index('    }')]
        self.assertIn("{type: 'frame-failed', origin: m.origin, code: m.code}", branch)
        self.assertIn("FRAME_ORIGIN = /^https?:\\/\\/[a-z0-9.-]{1,253}(:[0-9]{1,5})?$/", support)
        self.assertIn("const FRAME_CODES = ['SERVER_ERROR', 'NO_ANSWER'];", support)


if __name__ == '__main__':
    unittest.main()

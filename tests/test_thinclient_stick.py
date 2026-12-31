import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
import stick_manifest  # noqa: E402
import thinclient as tc  # noqa: E402

HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-stick'


def load(cmdline):
    sys.dont_write_bytecode = True   # a compiled copy must never land in the folder that is copied into the image
    os.environ['THINCLIENT_CMDLINE'] = cmdline
    loader = importlib.machinery.SourceFileLoader('thinclient_stick', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_stick', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Stick(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live toram tc_slot=A quiet\n', encoding='utf-8')
        self.mod = load(str(cmd))
        self.parts = {name: self.root / name for name in ('TC_EFI', 'TC_A', 'TC_B')}
        for name, path in self.parts.items():
            path.mkdir()
        (self.parts['TC_EFI'] / 'EFI/debian').mkdir(parents=True)
        self.state = self.parts['TC_EFI'] / 'EFI/debian/grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v1', 'version_b': ''})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.parts[label])
        self.patch = mock.patch.object(self.mod, 'mounted', mounted)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def serve(self, version='v2', corrupt=None):
        site = self.root / 'site'
        (site / version).mkdir(parents=True)
        for name, data in (('vmlinuz', b'k' * 100), ('initrd.img', b'i' * 200), ('filesystem.squashfs', b's' * 5000)):
            (site / version / name).write_bytes(data)
        info = stick_manifest.manifest(site, version)
        if corrupt:
            (site / version / corrupt).write_bytes(b'tampered' * 5)
        (site / 'latest.json').write_text(json.dumps(info), encoding='utf-8')
        (site / 'latest.json.sig').write_bytes(b'sig')
        return {'update_url': site.as_uri(), 'update_max_kbps': 0}

    def test_the_state_file_is_exactly_1024_bytes_and_round_trips(self):
        self.assertEqual(self.state.stat().st_size, 1024)
        self.assertEqual(self.mod.read_state(str(self.state))['version_a'], 'v1')
        self.assertTrue(self.state.read_bytes().startswith(b'# GRUB Environment Block\n'))

    def test_good_clears_a_trial_of_this_slot(self):
        self.mod.write_state(str(self.state), {'slot': 'B', 'trial': 'A', 'tries': '1'})
        self.mod.good()
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial'], state['tries']), ('A', '', '0'))

    def test_a_trial_without_its_company_back_is_not_marked_good_until_enrolled(self):
        """P235 fix (14 December 2026): a Universal Client trial whose earlier system's company was not taken shows the
        enrolment page; marked good there, the PC would stay on that page at every start with no way back."""
        run = self.root / 'run'
        run.mkdir()
        self.mod.ENROL_NEEDED, self.mod.NOT_MIGRATED = str(run / 'enrol-needed'), str(run / 'earlier-company-not-taken')
        (run / 'enrol-needed').write_text('')
        (run / 'earlier-company-not-taken').write_text('unverified no signed list in this slot\n')
        self.mod.write_state(str(self.state), {'slot': 'B', 'trial': 'A', 'tries': '1'})
        self.mod.good()
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial'], state['tries']), ('B', 'A', '1'), 'the trial keeps counting')
        (run / 'enrol-needed').unlink()   # enrolled on the page
        self.mod.good()
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial']), ('A', ''))

    def test_a_device_with_no_company_to_take_is_marked_good_as_before(self):
        """A new stick, a weak PC (no vault) or an update from one Universal Client to the next: no company to take,
        so the enrolment page does not hold the good mark (else such a PC could never update)."""
        run = self.root / 'run'
        run.mkdir()
        self.mod.ENROL_NEEDED, self.mod.NOT_MIGRATED = str(run / 'enrol-needed'), str(run / 'earlier-company-not-taken')
        (run / 'enrol-needed').write_text('')
        self.mod.write_state(str(self.state), {'slot': 'B', 'trial': 'A', 'tries': '1'})
        self.mod.good()
        self.assertEqual(self.mod.read_state(str(self.state))['slot'], 'A')

    def good_with_note(self, data, folder=None):
        """good() with a refused start's note beside the boot state: (stdout, stderr, note still there)."""
        note = (folder or self.parts['TC_EFI'] / 'EFI/debian') / 'start-refused.txt'
        note.write_bytes(data)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.mod.good()
        return out.getvalue(), err.getvalue(), note.exists()

    def test_good_logs_the_note_of_a_refused_start_and_deletes_it(self):
        # owner, 31 December 2026: the reason of a refused start goes to the administrator at the next good start
        out, err, there = self.good_with_note(b'Neither version on this stick passed its check. Slot A: refused '
                                              b'file. Slot B: refused file.')
        self.assertIn('a start before this one was refused: "Neither version on this stick passed its check. Slot A: '
                      'refused file. Slot B: refused file."', out)
        self.assertFalse(there)
        self.assertEqual(self.mod.read_state(str(self.state))['slot'], 'A', 'the good mark as always')
        out, err, there = self.good_with_note(b'x' * 512 + b'\r\n')   # 512 and a line ending: still one line
        self.assertIn('x' * 512, out)
        self.assertFalse(there)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.mod.good()   # no note: nothing said
        self.assertNotIn('refused', out.getvalue())

    def test_a_note_that_is_not_one_printable_line_of_at_most_512_is_not_read_but_deleted(self):
        # the boot partition can be written by anybody: the note is foreign text
        for data in (b'x' * 513, b'two\nlines', b'escape \x1b[2J', b'tab\there', b'caf\xc3\xa9', b'', b'\n',
                     b'x' * 4096):
            with self.subTest(data=data[:20]):
                out, err, there = self.good_with_note(data)
                self.assertNotIn('a start before this one was refused: "', out)
                self.assertIn('is not read', err)
                self.assertFalse(there, 'deleted all the same')
                self.assertEqual(self.mod.read_state(str(self.state))['slot'], 'A')

    @unittest.skipIf(os.name == 'nt', 'symbolic links')
    def test_a_note_that_is_a_link_is_not_followed(self):
        target = self.root / 'elsewhere.txt'
        target.write_text('secret line', encoding='utf-8')
        note = self.parts['TC_EFI'] / 'EFI/debian/start-refused.txt'
        note.symlink_to(target)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.mod.good()
        self.assertNotIn('secret line', out.getvalue())
        self.assertIn('is not read', err.getvalue())
        self.assertFalse(os.path.lexists(note))
        self.assertTrue(target.exists(), 'only the link is deleted')

    def told(self, data, answer=True, mtime=None):
        """good() with a note and a stand-in for the faults service: (its calls, stdout, stderr, note still there)."""
        note = self.parts['TC_EFI'] / 'EFI/debian/start-refused.txt'
        note.write_bytes(data)
        if mtime is not None:
            os.utime(note, (mtime, mtime))
        calls = []

        def tell(code, at, path=None):
            calls.append((code, at))
            return answer
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(self.mod, 'faults_tell', tell), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            self.mod.good()
        return calls, out.getvalue(), err.getvalue(), note.exists()

    def test_a_notes_code_word_goes_to_one_fault_report_and_then_the_note_is_deleted(self):
        # owner, 31 December 2026: the report holds the code alone; the reason goes to the log only
        when = time.time() - 600
        calls, out, _, there = self.told(b'refused_check Neither version on this stick passed its check. Slot A: '
                                         b'refused file. Slot B: refused file.', mtime=when)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], 'refused_check')
        self.assertAlmostEqual(calls[0][1], when, delta=2)    # the note's own time
        self.assertIn('Neither version on this stick passed its check', out)
        self.assertIn('the fault report of the refused start is queued (refused_check)', out)
        self.assertFalse(there)
        calls, _, _, there = self.told(b'refused_start_line The start line asks for a system from elsewhere '
                                       b'(module=evil).')
        self.assertEqual([c for c, _ in calls], ['refused_start_line'])
        self.assertFalse(there)

    def test_a_note_whose_report_was_not_taken_stays_for_the_next_good_start(self):
        calls, _, err, there = self.told(b'refused_check why', answer=False)
        self.assertEqual(len(calls), 1)
        self.assertIn('the note stays for the next good start', err)
        self.assertTrue(there)
        self.assertEqual(self.mod.read_state(str(self.state))['slot'], 'A', 'the good mark as always')

    def test_only_an_exact_first_word_counts_as_a_code(self):
        for data in (b'refused_checkX why', b'Refused_check why', b' refused_check why', b'why refused_check',
                     b'refused_check\twhy', b'refused_start_lines why', b'other why', b'x' * 600, b'refused_check'
                     b'\x00'):
            with self.subTest(data=data[:24]):
                calls, _, _, there = self.told(data)
                self.assertEqual(calls, [], 'nothing is sent')
                self.assertFalse(there)
        calls, _, _, _ = self.told(b'refused_check')     # the code alone is a note too
        self.assertEqual([c for c, _ in calls], ['refused_check'])

    def test_the_reports_time_is_the_good_starts_when_the_notes_is_not_plausible(self):
        for mtime in (time.time() + 86400, time.time() - 8 * 86400):
            with self.subTest(mtime=mtime):
                before = time.time()
                calls, _, _, _ = self.told(b'refused_check why', mtime=mtime)
                self.assertGreaterEqual(calls[0][1], before - 1)
                self.assertLessEqual(calls[0][1], time.time() + 1)

    @unittest.skipIf(os.name == 'nt', 'a Unix socket')
    def test_the_socket_message_holds_the_code_and_the_time_only(self):
        sock_path = self.root / 'f.sock'
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(sock_path))
        server.listen(1)
        self.addCleanup(server.close)
        got = []

        def serve():
            conn, _ = server.accept()
            with conn:
                data = b''
                while not data.endswith(b'\n'):
                    data += conn.recv(4096)
                got.append(json.loads(data))
                conn.sendall(b'1')
        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        self.assertTrue(self.mod.faults_tell('refused_check', 1234.5, path=str(sock_path)))
        worker.join(5)
        self.assertEqual(got, [{'what': 'refused', 'code': 'refused_check', 'at': 1234.5}])
        self.assertFalse(self.mod.faults_tell('refused_check', 1.0, path=str(self.root / 'none.sock')))
        # and the note's words never reach it: good() gives only refused_code's word and refused_at's time
        text = HELPER.read_text(encoding='utf-8')
        note = text[text.index('\ndef refused_note('):text.index('\ndef gave_way_line(')]
        self.assertIn('faults_tell(code, tcfaults.refused_at(mtime,', note)
        self.assertEqual(note.count('faults_tell('), 1)

    def test_a_folder_named_like_the_note_is_removed_when_empty_and_said_when_not(self):
        note = self.parts['TC_EFI'] / 'EFI/debian/start-refused.txt'
        note.mkdir()
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.mod.good()
        self.assertFalse(os.path.lexists(note))
        self.assertIn('is not read', err.getvalue())
        note.mkdir()
        (note / 'inside').write_text('x', encoding='utf-8')
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.mod.good()
        self.assertTrue((note / 'inside').exists())
        self.assertIn('stays until an administrator removes it', err.getvalue())
        self.assertEqual(self.mod.read_state(str(self.state))['slot'], 'A', 'the good mark as always')

    def test_only_the_good_mark_reads_the_note(self):
        text = HELPER.read_text(encoding='utf-8')
        self.assertEqual(text.count('refused_read('), 2)   # its definition and refused_note
        self.assertEqual(text.count('refused_note('), 2)   # its definition and good()
        good = text[text.index('\ndef good():'):text.index('\ndef trial_pending(')]
        self.assertIn('refused_note(efi)', good)

    def test_a_signed_update_goes_into_the_idle_slot_as_a_trial(self):
        conf = self.serve()
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 0)
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial'], state['tries'], state['version_b']), ('A', 'B', '2', 'v2'))
        self.assertTrue((self.parts['TC_B'] / 'live/filesystem.squashfs').exists())
        self.assertEqual((self.parts['TC_B'] / 'version').read_text(encoding='utf-8').strip(), 'v2')
        self.assertEqual(list(self.parts['TC_A'].iterdir()), [])   # the good slot is never touched

    def test_an_unsigned_update_is_refused_and_nothing_is_written(self):
        conf = self.serve()
        with mock.patch.object(self.mod, 'verify_manifest', return_value=False):
            self.assertEqual(self.mod.update(conf), 3)
        self.assertEqual(list(self.parts['TC_B'].iterdir()), [])
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')

    def test_a_file_that_does_not_match_its_checksum_is_refused_and_cleared(self):
        conf = self.serve(corrupt='filesystem.squashfs')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 3)
        self.assertEqual(list(self.parts['TC_B'].iterdir()), [])
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')

    def test_no_second_update_while_a_trial_runs_or_when_already_there(self):
        conf = self.serve()
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.mod.update(conf)
            before = sorted(p.name for p in self.parts['TC_B'].rglob('*'))
            self.assertEqual(self.mod.update(conf), 0)
        self.assertEqual(sorted(p.name for p in self.parts['TC_B'].rglob('*')), before)

    def test_an_update_written_before_the_good_mark_keeps_its_trial(self):
        """P259: an update started by hand in the first 90 seconds wrote slot B as the next start's trial; the good
        mark that follows used to clear it, and the PC never tried that version ("already on it")."""
        conf = self.serve()
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 0)
        self.mod.good()
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial'], state['tries']), ('A', 'B', '2'), 'the trial stays')

    def test_a_started_trial_of_the_other_slot_is_still_cleared(self):
        # GRUB counted it down (tries 1): it was started and the PC came back to A, so it is over, as before.
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': 'B', 'tries': '1', 'version_b': 'v2'})
        self.mod.good()
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial']), ('A', ''))

    def test_on_systemd_boot_a_used_trial_line_is_cleared_and_an_unused_one_kept(self):
        entries = self.root / 'entries'
        entries.mkdir()

        @contextlib.contextmanager
        def esp():
            yield str(self.root), 'stick'

        @contextlib.contextmanager
        def sd(_esp, _kind):
            yield str(entries)
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live tc_slot=A tc_loader=sdboot\n', encoding='utf-8')
        with mock.patch.object(self.mod, 'boot_esp', esp), mock.patch.object(self.mod, 'sd_entries', sd):
            (entries / 'tc-z2-trial-B+2-0.conf').write_text('x')
            self.assertEqual(self.mod.trial_pending({'slot': 'A', 'trial': 'B', 'tries': '2'}, 'A'), 'B')
            (entries / 'tc-z2-trial-B+2-0.conf').rename(entries / 'tc-z2-trial-B+0-2.conf')
            self.assertEqual(self.mod.trial_pending({'slot': 'A', 'trial': 'B', 'tries': '2'}, 'A'), '',
                             'systemd-boot started it twice and came back: over')

    def test_a_version_whose_trial_was_cleared_unstarted_is_tried_again_without_fetching(self):
        conf = self.serve()
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            with mock.patch.object(self.mod, 'sealed_for_next', return_value=False):
                self.assertEqual(self.mod.update(conf), 5)   # held: the vault could not be sealed for it
            state = self.mod.read_state(str(self.state))
            self.assertEqual((state['trial'], state.get('untried')), ('', 'B'))
            with mock.patch.object(self.mod, 'fetch_file', side_effect=AssertionError('not fetched again')):
                self.assertEqual(self.mod.update(conf), 0)
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['trial'], state['tries'], state.get('untried')), ('B', '2', None))

    def test_a_version_that_failed_its_trial_is_not_tried_again(self):
        conf = self.serve()
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.mod.update(conf)
            self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v1',
                                                   'version_b': 'v2'})   # GRUB ran its tries out
            self.assertEqual(self.mod.update(conf), 0)
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')

    def test_the_manifest_lists_sizes_and_checksums(self):
        self.serve()
        info = json.loads((self.root / 'site/latest.json').read_text(encoding='utf-8'))
        data = (self.root / 'site/v2/vmlinuz').read_bytes()
        self.assertEqual(info['files']['vmlinuz'], {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()})


class RangeServer:
    """A local web server for the resume tests (P225): it answers byte ranges (206) unless told not to, and can cut
    a file off after a number of bytes, once per path, the way a flaky line does."""

    def __init__(self, folder, ranges=True, cut=None):
        import http.server
        import threading
        server_self = self
        self.folder, self.ranges, self.cut, self.requests = Path(folder), ranges, dict(cut or {}), []

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *args):
                pass

            def do_GET(self):
                path = server_self.folder / self.path.lstrip('/')
                if not path.is_file():
                    self.send_response(404)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                data = path.read_bytes()
                header = self.headers.get('Range')
                server_self.requests.append((self.path, header))
                start = 0
                if header and server_self.ranges:
                    start = int(header.split('=')[1].split('-')[0])
                    if start >= len(data):
                        self.send_response(416)
                        self.send_header('Content-Range', f'bytes */{len(data)}')
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    self.send_response(206)
                    self.send_header('Content-Range', f'bytes {start}-{len(data) - 1}/{len(data)}')
                else:
                    self.send_response(200)
                body = data[start:]
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                limit = server_self.cut.pop(self.path, None)
                if limit is not None:
                    self.wfile.write(body[:limit])
                    self.wfile.flush()
                    self.close_connection = True
                    self.connection.shutdown(2)
                    return
                self.wfile.write(body)

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}'

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class Resume(Stick):
    """P225 (owner, 12 December 2026: "project sites has flaky internet. make the download resumable")."""

    def setUp(self):
        super().setUp()
        os.environ['THINCLIENT_DOWNLOAD_PAUSE'] = '0'
        self.mod.DOWNLOAD_PAUSE = 0
        self.mod.DOWNLOAD_TRIES = 1   # one try per run, so a cut is seen as a break the next run continues

    def http(self, version='v2', **kw):
        conf = self.serve(version)
        server = RangeServer(self.root / 'site', **kw)
        self.addCleanup(server.close)
        return dict(conf, update_url=server.url), server

    def run_update(self, conf):
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            return self.mod.update(conf)

    def test_a_cut_download_continues_where_it_stopped(self):
        conf, server = self.http(cut={'/v2/filesystem.squashfs': 1200})
        self.assertEqual(self.run_update(conf), 5)
        part = self.parts['TC_B'] / 'live/filesystem.squashfs.part'
        self.assertEqual(part.stat().st_size, 1200)
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')   # nothing to start yet
        self.assertEqual(self.run_update(conf), 0)
        self.assertIn(('/v2/filesystem.squashfs', 'bytes=1200-'), server.requests)
        self.assertEqual((self.parts['TC_B'] / 'live/filesystem.squashfs').read_bytes(), b's' * 5000)
        self.assertFalse(part.exists())
        self.assertFalse((self.parts['TC_B'] / '.download.json').exists())
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['trial'], state['version_b']), ('B', 'v2'))

    def test_files_already_complete_are_not_fetched_again(self):
        conf, server = self.http(cut={'/v2/filesystem.squashfs': 10})
        self.assertEqual(self.run_update(conf), 5)
        server.requests.clear()
        self.assertEqual(self.run_update(conf), 0)
        self.assertEqual([p for p, _ in server.requests], ['/latest.json', '/latest.json.sig', '/v2/filesystem.squashfs'])

    def test_several_breaks_within_one_run_are_continued(self):
        self.mod.DOWNLOAD_TRIES = 3
        conf, server = self.http(cut={'/v2/filesystem.squashfs': 700})
        self.assertEqual(self.run_update(conf), 0)
        self.assertEqual((self.parts['TC_B'] / 'live/filesystem.squashfs').read_bytes(), b's' * 5000)

    def test_a_server_that_ignores_ranges_makes_it_start_over(self):
        conf, server = self.http(cut={'/v2/filesystem.squashfs': 1200})
        self.assertEqual(self.run_update(conf), 5)
        server.ranges = False
        self.assertEqual(self.run_update(conf), 0)
        self.assertEqual((self.parts['TC_B'] / 'live/filesystem.squashfs').read_bytes(), b's' * 5000)

    def test_a_part_from_another_version_is_cleared(self):
        conf, server = self.http(cut={'/v2/filesystem.squashfs': 1200})
        self.assertEqual(self.run_update(conf), 5)
        conf3, server3 = self.http(version='v3')
        self.assertEqual(self.run_update(conf3), 0)
        self.assertEqual(self.mod.read_state(str(self.state))['version_b'], 'v3')
        self.assertFalse(list(self.parts['TC_B'].rglob('*.part')))
        self.assertNotIn(('/v3/filesystem.squashfs', 'bytes=1200-'), server3.requests)

    def test_a_part_longer_than_the_file_starts_over(self):
        conf, server = self.http(cut={'/v2/filesystem.squashfs': 1200})
        self.assertEqual(self.run_update(conf), 5)
        part = self.parts['TC_B'] / 'live/filesystem.squashfs.part'
        part.write_bytes(b's' * 6000)
        self.assertEqual(self.run_update(conf), 0)
        self.assertEqual((self.parts['TC_B'] / 'live/filesystem.squashfs').read_bytes(), b's' * 5000)

    def test_a_tampered_part_is_refused_and_the_slot_cleared(self):
        conf, server = self.http(cut={'/v2/filesystem.squashfs': 1200})
        self.assertEqual(self.run_update(conf), 5)
        part = self.parts['TC_B'] / 'live/filesystem.squashfs.part'
        part.write_bytes(b'X' * 1200)   # what arrived was changed on the way or on the disk
        self.assertEqual(self.run_update(conf), 3)
        self.assertEqual(list(self.parts['TC_B'].iterdir()), [])
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')

    def test_a_server_that_sends_more_than_the_signed_size_is_refused(self):
        conf, server = self.http()
        (self.root / 'site/v2/filesystem.squashfs').write_bytes(b's' * 9000)
        self.assertEqual(self.run_update(conf), 3)
        self.assertEqual(list(self.parts['TC_B'].iterdir()), [])

    def test_the_service_tries_again_after_a_pause_but_not_after_a_refusal(self):
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-stick-update.service').read_text(encoding='utf-8')
        self.assertIn('Restart=on-failure', unit)
        self.assertIn('RestartPreventExitStatus=3 4', unit)
        self.assertIn('RestartSec=15min', unit)


class Desktop(unittest.TestCase):
    """The office desktop (owner, 10 December 2026: updates for the Windows option too): its slots are folders on its
    one partition, TC_DATA, and nothing else on that partition is touched."""
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live toram tc_route=desktop tc_slot=A tc_data=1A2B-3C4D quiet\n', encoding='utf-8')
        self.mod = load(str(cmd))
        self.data = self.root / 'TC_DATA'
        (self.data / 'live').mkdir(parents=True)
        for name in ('vmlinuz', 'initrd.img', 'filesystem.squashfs'):
            (self.data / 'live' / name).write_bytes(b'old')
        (self.data / 'vault.img').write_bytes(b'v' * 64)
        (self.data / 'wifi-start.log').write_text('note\n', encoding='utf-8')
        self.state = self.data / 'grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v1', 'version_b': ''})
        seen = self.seen = []

        @contextlib.contextmanager
        def mounted(label, rw=True):
            seen.append(label)
            yield str(self.data)
        self.patch = mock.patch.object(self.mod, 'mounted', mounted)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_the_partition_is_found_by_its_id(self):
        self.assertTrue(self.mod.desktop())
        self.assertEqual(self.mod.data_device(), '/dev/disk/by-uuid/1A2B-3C4D')
        self.assertEqual(self.mod.state_path(str(self.data)), str(self.state))

    def test_an_update_goes_into_live_b_as_a_trial_and_keeps_everything_else(self):
        conf = Stick.serve(self, 'v2')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 0)
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial'], state['tries'], state['version_b']), ('A', 'B', '2', 'v2'))
        for name in ('vmlinuz', 'initrd.img', 'filesystem.squashfs', 'version'):
            self.assertTrue((self.data / 'live-b' / name).exists(), name)
        self.assertEqual((self.data / 'live' / 'vmlinuz').read_bytes(), b'old', 'the slot in use is never touched')
        self.assertEqual((self.data / 'vault.img').read_bytes(), b'v' * 64, 'the vault, so the approval, is kept')
        self.assertTrue((self.data / 'wifi-start.log').exists())
        self.assertEqual(set(self.seen), {'TC_DATA'}, 'no stick partition is ever mounted on a desktop')

    def test_a_bad_file_clears_only_the_idle_folder(self):
        conf = Stick.serve(self, 'v2', corrupt='vmlinuz')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 3)
        self.assertEqual(list((self.data / 'live-b').iterdir()), [])
        self.assertTrue((self.data / 'vault.img').exists())
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')

    def test_good_marks_the_desktop_slot(self):
        self.mod.write_state(str(self.state), {'slot': 'B', 'trial': 'A', 'tries': '1'})
        self.mod.good()
        self.assertEqual(self.mod.read_state(str(self.state))['slot'], 'A')

    def test_good_logs_and_deletes_the_note_on_tc_data(self):
        out, _, there = Stick.good_with_note(self, b'The start line asks for a system from elsewhere (module=evil).',
                                             folder=self.data)
        self.assertIn('a start before this one was refused: "The start line asks for a system from elsewhere '
                      '(module=evil)."', out)
        self.assertFalse(there)
        self.assertTrue((self.data / 'vault.img').exists(), 'nothing else on TC_DATA is touched')

    def test_a_desktop_set_up_before_the_state_file_counts_as_slot_a(self):
        self.state.unlink()
        self.assertEqual(self.mod.read_state(str(self.state)), {})


class StickDrivers(unittest.TestCase):
    def profile(self, **extra):
        base = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
        return tc.check_profile(base | extra)

    def test_a_stick_image_has_the_disk_drivers_and_a_network_image_does_not(self):
        self.assertNotIn('etc/initramfs-tools/modules', tc.rootfs_files(self.profile()))
        text = tc.rootfs_files(self.profile(stick=True))['etc/initramfs-tools/modules']
        for name in ('usb_storage', 'sd_mod', 'ext4', 'xhci_pci'):
            self.assertIn(name, text.split())


class VmdDriver(unittest.TestCase):
    """P270: disks behind Intel VMD need the vmd driver, in the start-up image and in the running system."""

    def test_the_start_up_image_loads_vmd(self):
        self.assertIn('vmd', tc.STICK_MODULES)

    def test_the_running_system_loads_vmd(self):
        conf = MODULE / 'rootfs/etc/modules-load.d/thinclient-disks.conf'
        lines = [l.strip() for l in conf.read_text(encoding='utf-8').splitlines() if l.strip() and not l.startswith('#')]
        self.assertEqual(lines, ['vmd'])

    def test_a_profile_cannot_drop_the_vmd_driver(self):
        self.assertTrue(any('kernel/drivers/pci/controller'.startswith(k) for k in tc.KEEP_MODULE_DIRS))


class UpdateSettings(unittest.TestCase):
    def profile(self, **extra):
        base = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
        return tc.check_profile(base | extra)

    def test_no_update_address_means_no_update_file(self):
        self.assertNotIn('etc/thinclient/update.json', tc.rootfs_files(self.profile()))

    def test_an_update_address_needs_https_and_a_key(self):
        for bad in ({'update_url': 'http://u.example.com/x', 'update_keyring_b64': 'aw=='},
                    {'update_url': 'https://u.example.com/x'}, {'update_max_kbps': -1}):
            with self.assertRaises(tc.ProfileError):
                self.profile(**bad)
        s = self.profile(update_url='https://u.example.com/x', update_keyring_b64='aw==')
        self.assertEqual(json.loads(tc.rootfs_files(s)['etc/thinclient/update.json'])['update_max_kbps'], 512)


if __name__ == '__main__':
    unittest.main()

import http.client
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
import thinclient as tc  # noqa: E402
os.environ.setdefault('TC_WEB_NEVER', str(ROOT / 'tests/fixtures/thinclient_web_never.json'))  # P374: an image needs its never-list

HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-downloads'
ORIGIN = 'https://desk.example.com'


def load(folder, origin_file):
    sys.dont_write_bytecode = True   # a compiled copy must never land in the folder that is copied into the image
    os.environ['THINCLIENT_DOWNLOADS'] = folder
    os.environ['THINCLIENT_DESK_ORIGIN_FILE'] = origin_file
    loader = importlib.machinery.SourceFileLoader('thinclient_downloads', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_downloads', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Helper(unittest.TestCase):
    """P190: the helper answers only the Desk's own address, lists only finished files, and cannot leave its folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / 'Downloads'
        self.folder.mkdir()
        origin_file = Path(self.tmp.name) / 'desk-origin'
        origin_file.write_text(ORIGIN + '\n')
        self.mod = load(str(self.folder), str(origin_file))
        self.mod.SETTLE_SECONDS = 0.2
        self.server = self.mod.ThreadingHTTPServer(('127.0.0.1', 0), self.mod.Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.tmp.cleanup)

    def ask(self, method, path, origin=ORIGIN, header=True):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        headers = {}
        if origin:
            headers['Origin'] = origin
        if header:
            headers['X-Thinclient'] = '1'
        conn.request(method, path, headers=headers)
        response = conn.getresponse()
        return response.status, response.read(), dict(response.getheaders())

    def test_another_page_cannot_read_anything(self):
        (self.folder / 'report.xlsx').write_bytes(b'x')
        time.sleep(0.4)
        for origin in ('https://other.example.net', None):
            self.assertEqual(self.ask('GET', '/files', origin=origin)[0], 403)
        self.assertEqual(self.ask('GET', '/files', header=False)[0], 403)

    def test_it_lists_only_finished_files(self):
        (self.folder / 'report.xlsx').write_bytes(b'abc')
        (self.folder / 'big.xlsx.crdownload').write_bytes(b'partial')
        (self.folder / '.hidden').write_bytes(b'x')
        (self.folder / 'sub').mkdir()
        (self.folder / 'fresh.csv').write_bytes(b'new')
        os.utime(self.folder / 'report.xlsx', (time.time() - 5, time.time() - 5))
        status, body, headers = self.ask('GET', '/files')
        self.assertEqual(status, 200)
        self.assertEqual([f['name'] for f in json.loads(body)], ['report.xlsx'])
        self.assertEqual(headers['Access-Control-Allow-Origin'], ORIGIN)
        self.assertEqual(headers['Access-Control-Allow-Private-Network'], 'true')

    def test_read_and_remove_a_file_and_nothing_outside_the_folder(self):
        (self.folder / 'ledger.csv').write_bytes(b'a,b\n')
        (Path(self.tmp.name) / 'secret.txt').write_bytes(b'no')
        time.sleep(0.4)
        status, body, _ = self.ask('GET', '/file/ledger.csv')
        self.assertEqual((status, body), (200, b'a,b\n'))
        for bad in ('/file/..%2Fsecret.txt', '/file/%2Fetc%2Fpasswd', '/file/.hidden', '/file/nothing.csv'):
            self.assertEqual(self.ask('GET', bad)[0], 404, bad)
        self.assertEqual(self.ask('DELETE', '/file/ledger.csv')[0], 200)
        self.assertFalse((self.folder / 'ledger.csv').exists())
        self.assertTrue((Path(self.tmp.name) / 'secret.txt').exists())

    def test_the_preflight_is_answered_for_the_desk_only(self):
        self.assertEqual(self.ask('OPTIONS', '/files')[0], 204)
        self.assertEqual(self.ask('OPTIONS', '/files', origin='https://other.example.net')[0], 403)

    def test_it_listens_on_this_machine_only(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')


class Image(unittest.TestCase):
    def render(self):
        settings = tc.check_profile(json.loads((MODULE / 'profile.example.json').read_text()))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tc.render(settings, tmp.name, '20261205-test')
        return settings, Path(tmp.name)

    def test_the_browser_never_shows_a_basic_login_box_and_downloads_to_memory(self):
        settings, out = self.render()
        policy = json.loads((out / 'rootfs/etc/chromium/policies/managed/thinclient.json').read_text())
        self.assertEqual(policy['AuthSchemes'], 'negotiate')
        self.assertEqual(policy['DownloadDirectory'], '${home}/Downloads')
        self.assertIs(policy['PromptForDownloadLocation'], False)

    def test_the_helper_is_told_the_desk_address_and_is_installed(self):
        settings, out = self.render()
        self.assertEqual((out / 'rootfs/etc/thinclient/desk-origin').read_text(), 'https://desk.example.com\n')
        self.assertIn('thinclient-downloads', (MODULE / 'customize.sh').read_text())
        self.assertIn('python3', tc.CORE_PACKAGES)
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-downloads.service').read_text()
        self.assertIn('User=kiosk', unit)


if __name__ == '__main__':
    unittest.main()

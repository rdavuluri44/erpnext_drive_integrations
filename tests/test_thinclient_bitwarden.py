"""Bitwarden in Personal (owner, 28 December 2026): the build tool (bitwarden.py) that fetches the extension's
open-source build, checks it and packs it as a CRX with our fixed key, and the lock it reads. No network: the release
files are stood in by small zips. That Chromium 156 installs the packed file by policy, sets the server and leaves the
admin's lists to us was tried with the image's own Chromium (guide docs/guides/thin-client-personal.md, section 7).
Written with AI assistance (Claude Code)."""
import copy
import hashlib
import io
import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.dont_write_bytecode = True
import bitwarden  # noqa: E402


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def extension_zip(version='2026.11.2', **manifest):
    m = {'manifest_version': 3, 'name': 'Bitwarden', 'version': version,
         'storage': {'managed_schema': 'managed_schema.json'}}
    m.update(manifest)
    return make_zip({'manifest.json': json.dumps(m), 'background.js': '//'})


class TheLock(unittest.TestCase):
    def test_the_lock_is_the_open_source_build_of_one_release(self):
        lock = bitwarden.load_lock()
        self.assertEqual(lock['licence'], 'GPL-3.0-only')
        self.assertEqual(lock['tag'], 'browser-v' + lock['version'])
        self.assertEqual(lock['crx_id'], bitwarden.crx_id())
        names = [f['url'].rsplit('/', 1)[1] for f in lock['files']]
        self.assertEqual(names, [f"oss-dist-chrome-{lock['version']}.zip", f"oss-browser-source-{lock['version']}.zip"])

    def test_a_wrong_lock_is_refused(self):
        lock = json.loads(bitwarden.LOCK.read_text(encoding='utf-8'))
        bad = []
        b = copy.deepcopy(lock); b['licence'] = 'GPL-3.0-or-later'; bad.append(b)
        b = copy.deepcopy(lock); b['files'][0]['url'] = b['files'][0]['url'].replace('oss-dist', 'bit-dist'); bad.append(b)
        b = copy.deepcopy(lock); b['files'][0]['url'] = b['files'][0]['url'].replace(lock['tag'], 'browser-v1.0.0')
        bad.append(b)
        b = copy.deepcopy(lock); b['files'] = b['files'][:1]; bad.append(b)
        b = copy.deepcopy(lock); b['crx_id'] = 'a' * 32; bad.append(b)
        b = copy.deepcopy(lock); b['version'] = '2026.1.1'; bad.append(b)
        with tempfile.TemporaryDirectory() as tmp:
            for n, b in enumerate(bad):
                path = Path(tmp, f'{n}.json')
                path.write_text(json.dumps(b), encoding='utf-8')
                with self.assertRaises(SystemExit, msg=n):
                    bitwarden.load_lock(path)

    def test_the_repository_list_of_copies_agrees_with_the_lock(self):
        lock = bitwarden.load_lock()
        listed = json.loads(bitwarden.COPIES.read_text(encoding='utf-8'))['files']
        self.assertEqual([(f['name'], f['url'], f['sha256'], f['licence']) for f in listed],
                         [(f['name'], f['url'], f['sha256'], f['licence']) for f in bitwarden.copies_list(lock)])
        watch = json.loads((ROOT / 'deployment/upstream-watch.json').read_text(encoding='utf-8'))
        spec = watch['sources']['bitwarden-browser']
        self.assertEqual((spec['github'], spec['tag_prefix'], spec['pins']),
                         ('bitwarden/clients', 'browser-v', 'deployment/thinclient-bitwarden/build-files.json'))


class TheKeyAndTheCrx(unittest.TestCase):
    def test_the_key_is_fixed_and_signs(self):
        n, e, _d = bitwarden.key()
        self.assertEqual((n.bit_length(), e), (2048, 65537))
        self.assertEqual(bitwarden.crx_id(), 'albhgegaefdkjkplcfadmglgdpeidmcj')   # never changes
        self.assertTrue(bitwarden.verify(b'message', bitwarden.sign(b'message')))
        self.assertFalse(bitwarden.verify(b'other', bitwarden.sign(b'message')))
        der = bitwarden.public_key_der()
        self.assertEqual(der[:2], b'\x30\x82')                                    # a SEQUENCE, long form
        self.assertEqual(bitwarden.id_of(der), bitwarden.crx_id())

    def test_the_crx_holds_the_zip_unchanged_and_names_our_key(self):
        z = extension_zip()
        crx = bitwarden.pack_crx(z)
        self.assertEqual(crx[:4], b'Cr24')
        self.assertEqual(struct.unpack('<I', crx[4:8])[0], 3)
        size = struct.unpack('<I', crx[8:12])[0]
        self.assertEqual(crx[12 + size:], z)
        self.assertEqual(bitwarden.read_crx(crx), (bitwarden.crx_id(), z))
        self.assertEqual(crx, bitwarden.pack_crx(z))                              # the same file at every build
        self.assertIn(hashlib.sha256(bitwarden.public_key_der()).digest()[:16], crx[12:12 + size])
        tampered = crx[:12 + size] + extension_zip(version='2026.11.3')
        with self.assertRaises(SystemExit):
            bitwarden.read_crx(tampered)

    def test_the_update_manifest(self):
        xml = bitwarden.update_manifest('a' * 32, '2026.11.2')
        self.assertIn("appid='" + 'a' * 32 + "'", xml)
        self.assertIn("codebase='file:///usr/share/thinclient/personal/bitwarden/bitwarden.crx'", xml)
        self.assertIn("version='2026.11.2'", xml)


class TheBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = Path(self.tmp.name, 'src')
        self.src.mkdir()
        self.lock = copy.deepcopy(bitwarden.load_lock())
        self.files = {'extension': extension_zip(self.lock['version']),
                      'source': make_zip({'browser-source/LICENSE_GPL.txt': 'GPL v3', 'browser-source/LICENSE.txt': 'x',
                                          'browser-source/apps/x/LICENSE_GPL.txt': 'deeper'})}
        self.write()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self):
        for f in self.lock['files']:
            data = self.files[f['role']]
            Path(self.src, f['url'].rsplit('/', 1)[1]).write_bytes(data)
            f['sha256'] = hashlib.sha256(data).hexdigest()

    def test_build_writes_the_folder(self):
        dest = Path(self.tmp.name, 'out')
        ext_id = bitwarden.build(dest, self.lock, self.src)
        self.assertEqual(ext_id, bitwarden.crx_id())
        self.assertEqual((dest / 'id').read_text().strip(), ext_id)
        self.assertEqual(bitwarden.read_crx((dest / 'bitwarden.crx').read_bytes())[1], self.files['extension'])
        self.assertIn(f"appid='{ext_id}'", (dest / 'updates.xml').read_text())
        self.assertEqual((dest / 'LICENSE_GPL.txt').read_text(), 'GPL v3')
        notice = (dest / 'NOTICE').read_text()
        for words in ('GNU General Public License version 3 only', 'oss-browser-source', 'unchanged', ext_id):
            self.assertIn(words, notice)

    def test_build_refuses_a_changed_file_or_an_unfit_extension(self):
        Path(self.src, self.lock['files'][0]['url'].rsplit('/', 1)[1]).write_bytes(b'not the pinned file')
        with self.assertRaises(SystemExit):
            bitwarden.build(Path(self.tmp.name, 'a'), self.lock, self.src)
        for bad in (extension_zip('2026.1.0'), extension_zip(storage={}), extension_zip(manifest_version=2)):
            self.files['extension'] = bad
            self.write()
            with self.assertRaises(SystemExit):
                bitwarden.build(Path(self.tmp.name, 'b'), self.lock, self.src)
        self.files['extension'] = extension_zip(self.lock['version'])
        self.files['source'] = make_zip({'README.md': 'no licence'})
        self.write()
        with self.assertRaises(SystemExit):
            bitwarden.build(Path(self.tmp.name, 'c'), self.lock, self.src)

    def test_the_build_script_runs_it(self):
        build = (MODULE / 'build.sh').read_text(encoding='utf-8')
        self.assertIn('bitwarden.py" build --dest "$work/render/rootfs/usr/share/thinclient/personal/bitwarden"', build)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('the personal profile\'s Bitwarden is missing (bitwarden.py build)', customize)


if __name__ == '__main__':
    unittest.main()

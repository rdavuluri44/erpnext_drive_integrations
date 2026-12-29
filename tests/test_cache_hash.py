"""Every hash in the cache is read through `cache_hash.read`: Redis answers a hash's keys as bytes, and a look-up by text in
them finds nothing, without an error."""
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations import cache_hash  # noqa: E402

APP = ROOT / 'erpnext_drive_integrations'
# What answers keys or members as Redis has them (`incoming.scan` is the virus scanner)
RAW = re.compile(r'(?<!\bincoming)\.(hgetall|hkeys|hscan|hscan_iter|get_keys|scan|scan_iter|smembers|sscan_iter|lrange|zrange|zrangebyscore|zrevrange|spop|lpop|rpop)\(')


class CacheHash(unittest.TestCase):
    def test_the_keys_are_text_and_the_values_as_they_were(self):
        kept = {b'a:1': {'at': 1}, 'b': b'raw'}
        fake = types.SimpleNamespace(cache=types.SimpleNamespace(hgetall=lambda name: kept if name == 'there' else None))
        with mock.patch.dict(sys.modules, {'frappe': fake}):
            self.assertEqual(cache_hash.read('there'), {'a:1': {'at': 1}, 'b': b'raw'})
            self.assertEqual(cache_hash.read('gone'), {})

    def test_the_members_of_a_set_are_text(self):
        fake = types.SimpleNamespace(cache=types.SimpleNamespace(smembers=lambda name: {b'b', b'a'} if name == 'there' else None))
        with mock.patch.dict(sys.modules, {'frappe': fake}):
            self.assertEqual((cache_hash.members('there'), cache_hash.members('gone')), (['a', 'b'], []))

    def test_nothing_else_reads_raw_keys(self):
        found = [f'{path.relative_to(ROOT).as_posix()}:{n}' for path in sorted(APP.rglob('*.py')) if path.name != 'cache_hash.py'
                 for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1) if RAW.search(line)]
        self.assertEqual(found, [], 'read it with cache_hash.read or cache_hash.members, which give text')


if __name__ == '__main__':
    unittest.main()

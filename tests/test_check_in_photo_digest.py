"""custom-hr: the key phone signs the photo's bytes exactly as it sends them (P172, `photo_sha256`).

The server re-encodes every photo it keeps (`decode_photo`: EXIF turned, RGB, at most 1280 px, JPEG quality 82), so a
digest of those bytes can never equal what the phone signed. The check-in proof must hash the bytes as sent:
base64-decoded from the data URL, before any re-encoding. Found while answering the developer's N15 (2 December 2026).
"""
import base64
import hashlib
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from test_custom_hr_face_rules import Base  # noqa: E402


def jpeg_data_url():
    try:
        from PIL import Image
    except ImportError:
        raise unittest.SkipTest('Pillow is not installed here')
    out = io.BytesIO()
    Image.new('RGB', (200, 160), (120, 80, 40)).save(out, format='JPEG', quality=97)
    raw = out.getvalue()
    return raw, 'data:image/jpeg;base64,' + base64.b64encode(raw).decode()


class SentBytes(Base):
    def test_the_sent_bytes_are_the_base64_decoded_photo(self):
        raw, url = jpeg_data_url()
        self.assertEqual(self.m.service.sent_photo_bytes(url), raw)

    def test_the_kept_photo_differs_so_it_must_not_be_hashed(self):
        raw, url = jpeg_data_url()
        kept = self.m.service.decode_photo(url)
        self.assertNotEqual(hashlib.sha256(kept).hexdigest(), hashlib.sha256(raw).hexdigest())

    def test_bad_input_gives_nothing(self):
        for bad in (None, '', 'no comma', 'data:image/jpeg;base64,***'):
            self.assertIsNone(self.m.service.sent_photo_bytes(bad))

    def test_both_proof_calls_hash_the_sent_bytes(self):
        source = (ROOT / 'erpnext_drive_integrations/custom_hr/service.py').read_text(encoding='utf-8')
        calls = [line for line in source.splitlines() if 'presence.check_in_proof(' in line]
        self.assertEqual(len(calls), 2, calls)
        for line in calls:
            self.assertIn('sent_photo_bytes(', line, line)


if __name__ == '__main__':
    unittest.main()

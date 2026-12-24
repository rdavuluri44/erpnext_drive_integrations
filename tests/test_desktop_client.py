"""The Windows client (P198): what must hold for every file of the module, whatever part it belongs to.
Written with AI assistance (Claude)."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = 'integrations/desktop-client'
# WebView2 is closed source and was set aside (decision log, 24 December 2026): no reference to its package or loader.
WEBVIEW2 = re.compile(r'Microsoft\.Web\.WebView2|WebView2Loader|CoreWebView2')
# A pre-authentication key of the control server, or a private key.
SECRET = re.compile(r'hskey-auth-[A-Za-z0-9_-]{12,}|tskey-[a-z]+-[A-Za-z0-9]{8,}|-----BEGIN [A-Z ]*PRIVATE KEY-----')


def problems(text):
    return [name for name, pattern in (('WebView2', WEBVIEW2), ('a key', SECRET)) if pattern.search(text)]


def module_texts():
    out = subprocess.run(['git', 'ls-files', MODULE], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    for name in out.splitlines():
        try:
            yield name, (ROOT / name).read_text(encoding='utf-8')
        except (UnicodeDecodeError, FileNotFoundError):
            continue   # a picture, or a file deleted but not committed yet


class DesktopClient(unittest.TestCase):
    def test_no_webview2_and_no_key_in_the_module(self):
        self.assertEqual([(name, found) for name, text in module_texts() if (found := problems(text))], [])

    def test_the_check_finds_what_it_looks_for(self):
        self.assertEqual(problems('<PackageReference Include="Microsoft.Web.WebView2" />'), ['WebView2'])
        self.assertEqual(problems('hskey-auth-' + 'a' * 20), ['a key'])
        self.assertEqual(problems('WebView2 was set aside'), [])


if __name__ == '__main__':
    unittest.main()

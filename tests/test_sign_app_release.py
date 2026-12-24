"""P228: tools/sign_app_release.sh refuses what it must and never shows the key's password.

The Android tools are stand-ins here (the real apksigner and zipalign are tried by hand, see the pull request); the
script itself runs for real in bash. The check that a commit is on main needs GitHub and is covered by
--not-a-release being required to skip it.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools' / 'sign_app_release.sh'
BASH = shutil.which('bash')
COMMIT = 'a' * 40
PASSWORD = 'not-the-real-password-4711'

ZIPALIGN = '#!/usr/bin/env bash\n# stand-in: zipalign -f -p 4 IN OUT\ncp "$4" "$5"\n'
APKSIGNER = '''#!/usr/bin/env bash
# stand-in for apksigner: "sign" copies --out, "verify" prints what the test asks for
case " $* " in *" $APP_SIGNING_PASSWORD "*) echo "password on the command line" >&2; exit 9 ;; esac
if [ "$1" = sign ]; then
  [ -n "$APP_SIGNING_PASSWORD" ] || { echo "no password in the environment" >&2; exit 8; }
  while [ $# -gt 0 ]; do case "$1" in --out) out="$2"; shift 2 ;; *) last="$1"; shift ;; esac; done
  cp "$last" "$out"; exit 0
fi
if [ "$1" = verify ]; then
  echo "Verified using v2 scheme (APK Signature Scheme v2): false"
  echo "Verified using v3 scheme (APK Signature Scheme v3): true"
  echo "Number of signers: ${TWO_SIGNERS:+2}${TWO_SIGNERS:-1}"
  echo "Signer #1 certificate SHA-256 digest: $(printf 'ab%.0s' $(seq 32))"
  [ -n "$TWO_SIGNERS" ] && echo "Signer #2 certificate SHA-256 digest: $(printf 'cd%.0s' $(seq 32))"
  exit 0
fi
exit 1
'''


@unittest.skipUnless(BASH, 'bash is needed')
class SignAppRelease(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        tools = self.tmp / 'build-tools'
        tools.mkdir()
        for name, body in (('zipalign', ZIPALIGN), ('apksigner', APKSIGNER)):
            (tools / name).write_text(body, newline='\n')
            (tools / name).chmod(0o755)
        self.release = self.tmp / 'release'
        self.release.mkdir()
        apk = self.release / 'app-1.0.0-aaaaaaaa-unsigned.apk'
        apk.write_bytes(b'PK\x03\x04 not really an apk')
        self.record = dict(commit=COMMIT, apk=apk.name, sha256=hashlib.sha256(apk.read_bytes()).hexdigest(),
                           version='1.0.0', production=True, run='1')
        self.write_record()
        self.keystore = self.tmp / 'k.p12'
        self.keystore.write_bytes(b'key store stand-in')
        self.out = self.tmp / 'out'
        self.out.mkdir()
        self.env = dict(os.environ, ANDROID_BUILD_TOOLS=str(tools), APP_SIGNING_PASSWORD=PASSWORD)
        self.env.pop('TWO_SIGNERS', None)

    def write_record(self):
        (self.release / 'release.json').write_text(json.dumps(self.record))

    def run_script(self, *args, **env):
        default = ('--dir', str(self.release), '--keystore', str(self.keystore), '--alias', 'release',
                   '--not-a-release', '--out', str(self.out))
        result = subprocess.run([BASH, str(SCRIPT), *(args or default)], capture_output=True, text=True,
                                env=dict(self.env, **env), timeout=60)
        self.assertNotIn(PASSWORD, result.stdout + result.stderr)
        return result

    def assertRefused(self, result, words):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn('REFUSED', result.stderr)
        self.assertIn(words, result.stderr)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_signs_and_reports_the_signer(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        signed = self.out / 'app-1.0.0-aaaaaaaa-NOT-A-RELEASE-signed.apk'
        self.assertTrue(signed.is_file())
        self.assertIn('Signer SHA-256:    ' + 'ab' * 32, result.stdout)
        self.assertIn('File SHA-256:      ' + hashlib.sha256(signed.read_bytes()).hexdigest(), result.stdout)

    def test_refuses_a_file_that_is_not_the_build(self):
        self.record['sha256'] = '0' * 64
        self.write_record()
        self.assertRefused(self.run_script(), 'not the one recorded by its build')

    def test_refuses_a_path_instead_of_a_file_name(self):
        self.record['apk'] = '../k.p12'
        self.write_record()
        self.assertRefused(self.run_script(), 'names a path')

    def test_refuses_a_short_commit(self):
        self.record['commit'] = 'abc123'
        self.write_record()
        self.assertRefused(self.run_script(), 'not a full commit id')

    def test_refuses_a_test_build_as_a_release(self):
        self.record['production'] = False
        self.write_record()
        args = ('--dir', str(self.release), '--keystore', str(self.keystore), '--alias', 'release', '--out', str(self.out))
        # A release run needs gh before it reads the record; a stand-in (never called here) so the test does not depend
        # on gh being installed (the test ERP image has none).
        bin_dir = self.tmp / 'bin'
        bin_dir.mkdir()
        (bin_dir / 'gh').write_text('#!/bin/sh\nexit 1\n', newline='\n')
        (bin_dir / 'gh').chmod(0o755)
        path = str(bin_dir) + os.pathsep + self.env.get('PATH', '')
        self.assertRefused(self.run_script(*args, PATH=path), 'production: false')

    def test_refuses_two_signers(self):
        self.assertRefused(self.run_script(TWO_SIGNERS='1'), 'not exactly one')

    def test_refuses_no_key(self):
        self.assertRefused(self.run_script('--dir', str(self.release), '--not-a-release'), '--bitwarden ITEM or --keystore')

    def test_refuses_both_sources(self):
        self.assertRefused(self.run_script('--dir', str(self.release), '--run', '1', '--keystore', str(self.keystore)),
                           'not both')

    def test_refuses_a_missing_tool(self):
        result = self.run_script(ANDROID_BUILD_TOOLS=str(self.tmp / 'nowhere'), PATH=os.path.dirname(BASH))
        self.assertRefused(result, 'missing')

    def test_does_not_overwrite(self):
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual(self.run_script().returncode, 2)

    def test_the_main_check_is_skipped_only_by_name(self):
        text = SCRIPT.read_text()
        self.assertIn('repos/$MAIN_REPO/compare/$commit...main', text)
        self.assertIn('ahead|identical', text)
        self.assertIn('NOT-A-RELEASE', text)


if __name__ == '__main__':
    unittest.main()

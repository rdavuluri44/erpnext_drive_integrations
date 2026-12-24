"""The thin client's locale (owner, 22 December 2026: "build 'locale' as configurable item with default set to india /
force date format in dd-mmm-yy format as far as possible").

| Setting | Gives |
| locale india (default) | browsers in en-IN, time zone Asia/Kolkata |
| locale uk | en-GB, Europe/London |
| language or timezone set | that value wins over the locale |
| any other locale | refused (profile check and signed file) |

The image's own files are imported for real. Written with AI assistance.
"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import tcsettings  # noqa: E402
import thinclient as tc  # noqa: E402

DESK = {'desk_url': 'https://desk.example.com/'}


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class TheLocale(unittest.TestCase):
    def test_india_by_default(self):
        s = tcsettings.check(dict(DESK))
        self.assertEqual((s['locale'], tcsettings.language(s), tcsettings.timezone(s)), ('india', 'en-IN', 'Asia/Kolkata'))
        self.assertIn('--lang=en-IN', tcsettings.chromium_flags(s))
        self.assertIn('--lang=en-IN', tcsettings.web_flags(s))
        self.assertEqual(tcsettings.files(s)['etc/timezone'], ('Asia/Kolkata\n', 'locale'))

    def test_uk_and_own_values(self):
        s = tcsettings.check(dict(DESK, locale='uk'))
        self.assertEqual((tcsettings.language(s), tcsettings.timezone(s)), ('en-GB', 'Europe/London'))
        s = tcsettings.check(dict(DESK, language='hi-IN', timezone='UTC'))
        self.assertEqual((tcsettings.language(s), tcsettings.timezone(s)), ('hi-IN', 'UTC'), 'set values win')

    def test_refused(self):
        for bad in [{'locale': 'us'}, {'locale': ''}, {'language': 'english'}, {'timezone': '../etc/passwd'},
                    {'timezone': 5}]:
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check(dict(DESK, **bad))
            with self.assertRaises(tc.ProfileError, msg=bad):
                tc.check_profile(dict(DESK, **bad))

    def test_the_image_and_the_signed_file(self):
        s = tc.check_profile(dict(DESK))
        env = tc.build_env(s, version='v1').splitlines()
        self.assertIn('TC_LANGUAGE=en-IN', env)
        self.assertIn('TC_TIMEZONE=Asia/Kolkata', env)
        env = tc.build_env(tc.check_profile(dict(DESK, locale='uk', timezone='Asia/Dubai')), version='v1').splitlines()
        self.assertIn('TC_LANGUAGE=en-GB', env)
        self.assertIn('TC_TIMEZONE=Asia/Dubai', env)
        self.assertIn('--lang=en-IN', tc.chromium_flags(s))
        op = tc.operational(s)
        self.assertEqual((op['locale'], op['language'], op['timezone']), ('india', '', ''))
        tcsettings.check(op)
        signed = tc.settings_file(s, 7)
        self.assertEqual(signed['language'], 'en-IN', 'older images refuse "" and take en-IN')
        self.assertNotIn('locale', signed)
        self.assertNotIn('timezone', signed)
        self.assertEqual(tcsettings.timezone(tcsettings.check(signed)), 'Asia/Kolkata')
        signed = tc.settings_file(tc.check_profile(dict(DESK, locale='uk')), 7)
        self.assertEqual((signed['locale'], signed['language']), ('uk', 'en-GB'))

    def test_apply_points_localtime_and_restarts_nothing(self):
        root = tempfile.mkdtemp()
        zone = Path(root, 'usr/share/zoneinfo/Asia/Kolkata')
        zone.parent.mkdir(parents=True)
        zone.write_bytes(b'TZif')
        Path(root, 'etc').mkdir()
        try:
            changed = tcsettings.point_localtime(root, 'Asia/Kolkata')
        except NotImplementedError:
            self.skipTest('no symbolic links here')
        if not changed and not os.path.islink(os.path.join(root, 'etc/localtime')):
            self.skipTest('no symbolic links here')
        self.assertTrue(changed)
        self.assertEqual(os.readlink(os.path.join(root, 'etc/localtime')), '/usr/share/zoneinfo/Asia/Kolkata')
        self.assertFalse(tcsettings.point_localtime(root, 'Asia/Kolkata'), 'the same zone again changes nothing')
        self.assertFalse(tcsettings.point_localtime(root, 'Europe/Nowhere'), 'a zone not in the image is left alone')
        restart = load('thinclient_settings_locale', RFS / 'usr/local/sbin/thinclient-settings').RESTART
        self.assertEqual(restart['locale'], [])

    def test_the_personal_browser_gets_the_locale_language(self):
        ctl = load('thinclient_profile_ctl_locale', RFS / 'usr/local/sbin/thinclient-profile-ctl')
        self.assertEqual(ctl.kiosk_look(os.path.join(tempfile.mkdtemp(), 'none'))['language'], 'en-IN')


if __name__ == '__main__':
    unittest.main()

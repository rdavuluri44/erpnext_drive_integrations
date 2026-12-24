"""The site's locale, default India (owner, 22 December 2026).

"build 'locale' as configurable item with default set to india / force date format in dd-mmm-yy format as far as
possible / give thousand separator in indian style (lakhs and crores, not in millions) xx,xx,xx,xxx / add few more
locale parameters specific to india / let all this captured and configured in onlyoffice / as default".

These tests pin the setting (default and allowed values), the System Settings it writes and the ones it keeps, the
patch and the install hook, the dates on our own pages, and the region the office editor gets.
"""
import datetime
import importlib.util
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'erpnext_drive_integrations'
SETTINGS_JSON = APP / 'cloud_integrations/doctype/desk_web_settings/desk_web_settings.json'
EDITOR = (ROOT / 'integrations/onlyoffice/editor-wopi.ejs').read_text(encoding='utf-8')
DRIVE = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
DESK = (APP / 'www/place_holder.html').read_text(encoding='utf-8')
DESK_CODE = (APP / 'www/place_holder.py').read_text(encoding='utf-8')


def load():
    spec = importlib.util.spec_from_file_location('site_locale_test', APP / 'portal/site_locale.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


site_locale = load()


class TheSetting(unittest.TestCase):
    def test_default_is_india_and_the_offered_values_are_a_short_list(self):
        self.assertEqual(site_locale.DEFAULT, 'India')
        self.assertEqual(list(site_locale.LOCALES), ['India', 'United Kingdom'])

    def test_india_carries_the_indian_formats(self):
        india = site_locale.LOCALES['India']
        self.assertEqual(india['number_format'], '#,##,###.##')  # lakhs and crores
        self.assertEqual(india['date_format'], 'dd-mm-yyyy')     # Frappe offers no dd-MMM-yy
        self.assertEqual(india['first_day_of_the_week'], 'Monday')
        self.assertEqual((india['country'], india['currency'], india['time_zone']), ('India', 'INR', 'Asia/Kolkata'))
        self.assertEqual(india['region'], 'en-IN')

    def test_every_value_is_one_the_pinned_frappe_offers(self):
        # System Settings' options in the pinned Frappe (v16.63.1).
        offered = {
            'date_format': {'yyyy-mm-dd', 'dd-mm-yyyy', 'dd/mm/yyyy', 'dd.mm.yyyy', 'mm/dd/yyyy', 'mm-dd-yyyy'},
            'number_format': {'#,###.##', '#.###,##', '# ###.##', '# ###,##', "#'###.##", '#, ###.##', '#,##,###.##',
                              '#,###.###', '#.###', '#,###'},
            'first_day_of_the_week': {'Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'},
        }
        for name, values in site_locale.LOCALES.items():
            for key, allowed in offered.items():
                self.assertIn(values[key], allowed, (name, key))
            self.assertRegex(values['region'], r'^[a-z]{2}-[A-Z]{2}$')

    def test_a_save_with_a_locale_not_offered_is_refused_with_its_code(self):
        site_locale.check('India')
        site_locale.check('')
        site_locale.check(None)
        for value in ('india', 'USA', 'en-IN', 1):
            with self.assertRaises(site_locale.SettingError) as caught:
                site_locale.check(value)
            self.assertEqual(caught.exception.code, 'locale_not_offered')

    def test_reading_falls_back_to_india(self):
        self.assertEqual(site_locale.clean('Mars'), 'India')
        self.assertEqual(site_locale.clean(None), 'India')
        self.assertEqual(site_locale.clean('United Kingdom'), 'United Kingdom')

    def test_the_screen_offers_the_same_list_and_default(self):
        screen = json.loads(SETTINGS_JSON.read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in screen['fields']}
        self.assertEqual(fields['locale']['fieldtype'], 'Select')
        self.assertEqual(fields['locale']['options'].split('\n'), list(site_locale.LOCALES))
        self.assertEqual(fields['locale']['default'], site_locale.DEFAULT)
        self.assertIn('locale', screen['field_order'])
        self.assertEqual(screen['track_changes'], 1)  # who changed it, and when


class SystemSettings(unittest.TestCase):
    """A value is written only while it is untouched; a choice an admin made is kept."""

    def test_a_fresh_site_gets_the_indian_formats(self):
        self.assertEqual(site_locale.changes({}, 'India'), {
            'date_format': 'dd-mm-yyyy', 'number_format': '#,##,###.##', 'first_day_of_the_week': 'Monday',
            'country': 'India', 'currency': 'INR', 'time_zone': 'Asia/Kolkata'})

    def test_frappes_own_fallbacks_count_as_untouched(self):
        current = {'date_format': 'yyyy-mm-dd', 'number_format': '#,###.##', 'first_day_of_the_week': 'Sunday',
                   'country': 'India', 'currency': 'INR', 'time_zone': 'Asia/Kolkata'}
        self.assertEqual(site_locale.changes(current, 'India'), {
            'date_format': 'dd-mm-yyyy', 'number_format': '#,##,###.##', 'first_day_of_the_week': 'Monday'})

    def test_an_admins_choice_is_kept(self):
        current = {'date_format': 'dd/mm/yyyy', 'number_format': '#.###,##', 'first_day_of_the_week': 'Saturday',
                   'country': 'India', 'currency': 'INR', 'time_zone': 'Asia/Kolkata'}
        self.assertEqual(site_locale.changes(current, 'India'), {})

    def test_country_currency_and_time_zone_are_only_filled_never_changed(self):
        current = {'country': 'India', 'currency': 'INR', 'time_zone': 'Asia/Kolkata'}
        out = site_locale.changes(current, 'United Kingdom', previous='India')
        for key in ('country', 'currency', 'time_zone'):
            self.assertNotIn(key, out)

    def test_a_new_locale_replaces_the_old_locales_formats(self):
        current = {'date_format': 'dd-mm-yyyy', 'number_format': '#,##,###.##', 'first_day_of_the_week': 'Monday',
                   'country': 'India', 'currency': 'INR', 'time_zone': 'Asia/Kolkata'}
        self.assertEqual(site_locale.changes(current, 'United Kingdom', previous='India'),
                         {'number_format': '#,###.##'})
        self.assertEqual(site_locale.changes({**current, 'number_format': '#,###.##'}, 'India', previous='United Kingdom'),
                         {'number_format': '#,##,###.##'})


def fake_frappe(stored_locale=None, system=None, save_fails=False):
    frappe = types.ModuleType('frappe')
    calls = types.SimpleNamespace(set_single=[], saved=[], errors=[])
    rows = [] if stored_locale is None else [(stored_locale,)]

    class Doc(dict):
        def get(self, key):
            return dict.get(self, key)

        def save(self, ignore_permissions=False):
            if save_fails:
                raise RuntimeError('a value no longer validates')
            calls.saved.append(dict(self))

    doc = Doc(system or {})
    frappe.db = types.SimpleNamespace(
        sql=lambda query, values: rows,
        set_single_value=lambda doctype, field, value: calls.set_single.append((doctype, field, value)),
        get_singles_dict=lambda doctype: {'locale': stored_locale} if stored_locale else {})
    frappe.get_single = lambda doctype: doc
    frappe.log_error = lambda title=None: calls.errors.append(title)
    return frappe, calls


class InstallAndPatch(unittest.TestCase):
    def test_a_site_without_a_locale_gets_india_and_its_formats(self):
        frappe, calls = fake_frappe()
        with mock.patch.dict(sys.modules, {'frappe': frappe}):
            site_locale.install_defaults()
        self.assertEqual(calls.set_single, [('Desk Web Settings', 'locale', 'India')])
        self.assertEqual(calls.saved[0]['number_format'], '#,##,###.##')

    def test_a_stored_locale_is_kept(self):
        frappe, calls = fake_frappe(stored_locale='United Kingdom')
        with mock.patch.dict(sys.modules, {'frappe': frappe}):
            site_locale.install_defaults()
        self.assertEqual(calls.set_single, [])
        self.assertEqual(calls.saved[0]['number_format'], '#,###.##')

    def test_nothing_to_change_saves_nothing(self):
        system = dict(site_locale.LOCALES['India'])
        frappe, calls = fake_frappe(stored_locale='India', system=system)
        with mock.patch.dict(sys.modules, {'frappe': frappe}):
            self.assertEqual(site_locale.apply(), {})
        self.assertEqual(calls.saved, [])

    def test_a_failing_save_is_logged_and_does_not_stop_the_update(self):
        frappe, calls = fake_frappe(save_fails=True)
        with mock.patch.dict(sys.modules, {'frappe': frappe}):
            site_locale.install_defaults()
        self.assertEqual(calls.errors, ['Locale: System Settings not changed'])

    def test_the_patch_runs_once_and_the_install_hook_once_never_at_every_migrate(self):
        patches = (APP / 'patches.txt').read_text(encoding='utf-8')
        self.assertIn('erpnext_drive_integrations.portal.patches.locale_defaults', patches.split('[post_model_sync]')[1])
        self.assertIn('site_locale.install_defaults()', (APP / 'portal/patches/locale_defaults.py').read_text())
        hooks = (APP / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('after_install.append("erpnext_drive_integrations.portal.site_locale.install_defaults")', hooks)
        self.assertNotIn('after_migrate.append("erpnext_drive_integrations.portal.site_locale', hooks)

    def test_a_changed_setting_applies_with_the_previous_locale(self):
        code = (APP / 'cloud_integrations/doctype/desk_web_settings/desk_web_settings.py').read_text()
        self.assertIn('site_locale.check(self.get(site_locale.FIELD))', code)
        self.assertIn('site_locale.apply(previous=previous, name=self.get(site_locale.FIELD))', code)


class OurDates(unittest.TestCase):
    def test_dates_read_dd_mmm_yy(self):
        self.assertEqual(site_locale.display_date(datetime.date(2026, 12, 22)), '22-Dec-26')
        self.assertEqual(site_locale.display_date('2026-01-05 09:07:00.123456'), '05-Jan-26')
        self.assertEqual(site_locale.display_datetime(datetime.datetime(2026, 12, 22, 14, 5)), '22-Dec-26, 14:05')
        self.assertEqual(site_locale.display_datetime('2027-03-01T08:30:00'), '01-Mar-27, 08:30')
        self.assertEqual(site_locale.display_date(None), '')
        self.assertEqual(site_locale.display_date('soon'), '')

    def test_onboarding_mails_and_pages_use_them(self):
        code = (APP / 'onboarding/respond.py').read_text(encoding='utf-8')
        self.assertNotIn('dd MMM yyyy', code)
        self.assertIn('display_date(req.expires_on)', code)
        self.assertIn('display_datetime(answered_on)', code)

    def test_our_pages_no_longer_use_the_browsers_date_style(self):
        for path in ('public/team_tasks/inbox.js', 'public/private_network/devices.js',
                     'public/private_network/waiting.js', 'public/thin_client_sessions/sessions.js',
                     'public/test-refresh.js', 'www/file_link.html'):
            text = (APP / path).read_text(encoding='utf-8')
            self.assertNotRegex(text, r'toLocaleDateString|toLocaleString\(|Intl\.DateTimeFormat', path)
            self.assertRegex(text, r"MONTHS = \[['\"]Jan['\"]", path)


class TheOfficeEditor(unittest.TestCase):
    """The region reaches ONLYOFFICE: Desk -> Drive (look) -> the editor's start page (answer to "mode?")."""

    def test_the_desk_page_gets_the_region_and_sends_it_with_the_look(self):
        self.assertIn('context.locale = site_locale.for_desk()', DESK_CODE)
        self.assertIn('<script id="ph-locale-data" type="application/json">{{ (locale or {}) | tojson }}</script>', DESK)
        self.assertIn("REGION?{region:REGION}:{}", DESK)

    def test_drive_keeps_it_and_hands_it_to_the_editor(self):
        self.assertIn("keepRegion(d.region);", DRIVE)
        self.assertIn("localStorage.setItem('cloud-desk-region',r)", DRIVE)
        self.assertRegex(DRIVE, r"type==='mode\?'\)\{.*localStorage\.getItem\('cloud-desk-region'\)")

    def test_the_start_page_uses_it_and_falls_back_to_india(self):
        self.assertIn('var CLOUD_REGION_DEFAULT = "en-IN"', EDITOR)
        self.assertIn('"region": cloudRegion || queryParams.rs || CLOUD_REGION_DEFAULT,', EDITOR)
        self.assertIn("/^[a-z]{2}-[A-Z]{2}$/.test(e.data.region)) cloudRegion = e.data.region;", EDITOR)
        self.assertEqual(site_locale.LOCALES[site_locale.DEFAULT]['region'],
                         re.search(r'CLOUD_REGION_DEFAULT = "([^"]+)"', EDITOR).group(1))


if __name__ == '__main__':
    unittest.main()

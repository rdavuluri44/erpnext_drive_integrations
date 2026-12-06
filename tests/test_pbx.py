"""P167: the office phone system's install is pinned, carries no secret, and never opens it to the internet."""
from pathlib import Path
import json
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import pbx_seed  # noqa: E402

MODULE = ROOT / 'integrations' / 'pbx'
LOCK = json.loads((MODULE / 'pbx-lock.json').read_text())
INSTALL = (MODULE / 'install.sh').read_text()
HARDEN = (MODULE / 'harden.sh').read_text()
FIREWALL = (MODULE / 'pbx-firewall.sh').read_text()
TEMPLATE = (MODULE / 'user-data.template.yaml').read_text()
README = (MODULE / 'README.md').read_text()
SSO = (MODULE / 'enable_sso.sh').read_text()
CLIENT = (MODULE / 'authentik_test_client.py').read_text()
COMMIT = re.compile(r'^[0-9a-f]{40}$')
KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGq7example0nlyForTests0000000000000000000 test'


def version(text):
    return tuple(int(n) for n in text.split('.'))


class PinsTests(unittest.TestCase):
    def test_every_source_is_pinned_to_a_full_commit(self):
        for name in ('installer', 'fusionpbx', 'freeswitch', 'sofia_sip', 'spandsp', 'libks', 'open_id_app'):
            self.assertRegex(LOCK[name]['commit'], COMMIT, name)
            self.assertTrue(LOCK[name]['repo'].startswith('https://github.com/'), name)

    def test_os_image_is_a_dated_image_with_its_checksum(self):
        image = LOCK['os_image']
        self.assertRegex(image['sha512'], r'^[0-9a-f]{128}$')
        self.assertRegex(image['url'], r'/trixie/\d{8}-\d+/debian-13-genericcloud-amd64-\d{8}-\d+\.qcow2$')
        self.assertNotIn('/latest/', image['url'])

    def test_freeswitch_and_sofia_carry_the_october_2026_fixes(self):
        # GHSA-mg63-h38w-8p9p (critical) is fixed in FreeSWITCH 1.11.3, the others in 1.11.2;
        # GHSA-4x4p-fmgg-f2rr and GHSA-whfw-c3jj-99rp in sofia-sip 1.13.18.
        self.assertGreaterEqual(version(LOCK['freeswitch']['version']), (1, 11, 3))
        self.assertGreaterEqual(version(re.match(r'[\d.]+', LOCK['sofia_sip']['version']).group(0)), (1, 13, 18))

    def test_cloud_and_ai_extras_are_off(self):
        for key in ('application_transcribe', 'application_speech', 'application_language_model'):
            self.assertEqual(LOCK['settings'][key], 'false', key)


class InstallTests(unittest.TestCase):
    def test_every_installer_clone_is_followed_by_our_checkout(self):
        for key in ('libks', 'sofia_sip', 'spandsp', 'fusionpbx', 'freeswitch'):
            self.assertIn('.' + key + '.commit', INSTALL, key)
        # and the result is checked, not assumed
        for checked in ('check /var/www/fusionpbx', 'check "$SRC/libks"', 'check "$SRC/sofia-sip"',
                        'check "$SRC/spandsp"', 'check "$SRC/freeswitch-'):
            self.assertIn(checked, INSTALL)

    def test_the_admin_password_never_reaches_the_screen_or_stays_in_the_log(self):
        self.assertIn('umask 077', INSTALL)
        self.assertIn('/root/pbx-secrets', INSTALL)
        self.assertIn("password:).*/\\1 <removed>/I", INSTALL)
        self.assertIn('system_password=random', INSTALL)
        self.assertNotRegex(INSTALL, r'(echo|printf)[^\n]*cat "\$SECRETS')

    def test_installer_runs_with_the_usual_umask(self):
        # Under umask 077 the installer made /etc/fusionpbx root-only and FreeSWITCH started no SIP profile.
        head = INSTALL.split('HERE=')[0]
        self.assertIn('umask 022', head)
        self.assertNotRegex(head, r'(?m)^umask 077')

    def test_install_ends_with_both_sip_profiles_running(self):
        self.assertIn('sh "$HERE/harden.sh"', INSTALL)
        self.assertIn("sofia status", HARDEN)
        self.assertIn('(internal|external)', HARDEN)

    def test_snmp_is_removed(self):
        self.assertIn('apt-get purge -y -q snmpd', HARDEN)

    def test_event_socket_default_password_is_replaced_off_the_command_line(self):
        self.assertIn('$ENV{ESL_PASSWORD}', HARDEN)
        self.assertIn('export ESL_PASSWORD', HARDEN)
        self.assertIn("grep -q 'ClueCon'", HARDEN)
        self.assertNotRegex(HARDEN, r'sed[^\n]*ESL_PASSWORD')

    def test_settings_file_with_the_database_password_is_not_world_readable(self):
        self.assertIn('chown root:www-data "$CONF"; chmod 640 "$CONF"', HARDEN)


class SignInTests(unittest.TestCase):
    def test_the_client_secret_never_reaches_a_command_line_or_the_screen(self):
        # psql reads the secret from a root-only file on standard input, which is then removed.
        self.assertIn('<"$SQL"', SSO)
        self.assertIn('chmod 600 "$SQL"', SSO)
        self.assertIn('shred -u "$SQL"', SSO)
        self.assertNotRegex(SSO, r'echo[^\n]*client_secret')
        self.assertNotRegex(CLIENT, r'print\([^\n]*client_secret')

    def test_only_the_generic_plugin_is_on_and_users_are_matched_by_mail(self):
        self.assertIn("('open_id_google', 'open_id_okta')", SSO)
        self.assertIn("'email=user_email'", SSO)

    def test_the_sign_in_client_is_test_only_with_one_exact_redirect(self):
        self.assertIn("SLUG = 'test-pbx'", CLIENT)
        self.assertIn("'matching_mode': 'strict'", CLIENT)
        self.assertIn('Refusing to edit the template provider', CLIENT)


class FirewallTests(unittest.TestCase):
    def test_nothing_is_accepted_without_a_source_network(self):
        for line in FIREWALL.splitlines():
            line = line.strip()
            if '-j ACCEPT' in line and '-A INPUT' in line:
                self.assertTrue(' -i lo ' in line or '--ctstate' in line or ' -s ' in line, line)

    def test_default_policy_drops_and_the_whole_internet_is_refused(self):
        self.assertIn('iptables -P INPUT DROP', FIREWALL)
        self.assertIn('ip6tables -P INPUT DROP', FIREWALL)
        self.assertIn('0.0.0.0/0|::/0', FIREWALL)

    def test_installer_extras_stay_closed(self):
        # The installer also opens 7443 (WebRTC over Verto, not built) and 1194 (OpenVPN, not installed).
        self.assertNotIn('7443', FIREWALL)
        self.assertNotIn('1194', FIREWALL)


class SeedTests(unittest.TestCase):
    def test_key_only_sign_in(self):
        self.assertIn('ssh_pwauth: false', TEMPLATE)
        self.assertIn('disable_root: true', TEMPLATE)
        self.assertIn('lock_passwd: true', TEMPLATE)
        self.assertIn('PasswordAuthentication no', TEMPLATE)

    def test_render_takes_a_public_key_only(self):
        user_data, meta_data = pbx_seed.render('pbx', KEY)
        self.assertIn(KEY, user_data)
        self.assertIn('local-hostname: pbx', meta_data)
        with self.assertRaises(ValueError):
            pbx_seed.render('pbx', '-----BEGIN OPENSSH ' + 'PRIVATE KEY-----')
        with self.assertRaises(ValueError):
            pbx_seed.render('Bad_Host', KEY)


class ReadmeTests(unittest.TestCase):
    def test_readme_names_the_pins_and_the_backup_door(self):
        self.assertIn(LOCK['fusionpbx']['commit'][:12], README)
        self.assertIn(LOCK['freeswitch']['version'], README)
        self.assertIn('/root/pbx-secrets/admin-password', README)
        self.assertIn('never on the internet', README)


if __name__ == '__main__':
    unittest.main()

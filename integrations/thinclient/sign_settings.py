#!/usr/bin/env python3
"""Make and sign the thin clients' settings file (P194; owner, 7 December 2026).

    python3 sign_settings.py --profile PROFILE.json --key KEY_ID --out DIR [--gnupghome DIR] [--serial N]
                             [--enrol-server HOST]
    python3 sign_settings.py --profile PROFILE.json --show-enrolment [--enrol-server HOST] [--out DIR]

Takes the operational part of a thin-client profile (the Desk, hosts, printers, control server, consent rules, update
address and the rest; see tcsettings.DEFAULTS), checks it with the same rules the thin client applies, gives it a
serial (default: the current time in seconds, so a newer file always has a higher one; the thin client never applies
a lower serial than the one it has), and writes DIR/settings.json and its detached signature DIR/settings.json.sig.
Publish both at the address built into the image (settings.url), for example in a folder of the private network's server.

The signing key stays with the administrator (gpg's own key store; --gnupghome for a separate one). Its public key,
exported as a keyring and base64-encoded, is the image's settings.keyring_b64. Nothing secret is in the file:
never put a network key, a password or a token in a profile.

The Universal Client (P235; owner, 13 December 2026): beside the settings it writes the company's enrolment bundle,
DIR/enrol.json (the settings address, the public key that signs the settings and its spare, the private network's
server, the update address, the name and the logo), signed with the same key (DIR/enrol.json.sig), and prints the
company's enrolment code: the fingerprint of that public key, which a new Universal Client asks for at its first start.
It also writes DIR/enrolment.txt (the server address, the code and the QR code's text) and, when zxing-cpp's
ZXingWriter is installed (Debian and Ubuntu: zxing-cpp-tools), DIR/enrol-qr.svg to print on the sheet the person
setting up the PC uses. The server address is the host of settings.url unless --enrol-server names another. The code is
no secret, but the sheet belongs to the company: keep it with the company's records, never in this repository.
--show-enrolment prints the code and writes the sheet's files without signing anything. Written with AI assistance
(Claude).
"""
import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import shutil
import time
from pathlib import Path
from urllib.parse import urlsplit

import thinclient
import tcenrol   # thinclient.py puts the image's library folder on the path


def make(profile, serial, logo=None):
    """The settings to sign. logo: the logo's bytes and its published name (logo.svg or logo.png), or None."""
    s = thinclient.check_profile(profile)
    out = thinclient.settings_file(s, serial)
    if logo is not None:
        blob, name = logo
        out['start_screen'] = dict(out.get('start_screen') or thinclient.tcsettings.DEFAULTS['start_screen'],
                                   logo=name, logo_sha256=hashlib.sha256(blob).hexdigest())
        out = thinclient.leave_out_defaults(thinclient.tcsettings.check(out))   # P207: older images still take it
    return out


def read_logo(profile, profile_path):
    """The profile's start_screen.logo_file (relative to the profile), checked: an SVG or PNG of at most 2 MB."""
    rel = (profile.get('start_screen') or {}).get('logo_file') or ''
    if not rel:
        return None
    path = (Path(profile_path).parent / rel).resolve()
    blob = path.read_bytes()
    if len(blob) > thinclient.tcsettings.LOGO_MAX_BYTES:
        raise ValueError('start_screen.logo_file: larger than 2 MB')
    if path.suffix.lower() == '.png' and blob.startswith(b'\x89PNG\r\n\x1a\n'):
        return blob, 'logo.png'
    if path.suffix.lower() == '.svg' and b'<svg' in blob[:4096]:
        return blob, 'logo.svg'
    raise ValueError('start_screen.logo_file: an .svg or .png file')


def sign(settings, key_id, out, gnupghome=None, name='settings.json'):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(settings, indent=2) + '\n').encode('utf-8')
    fd, tmp = tempfile.mkstemp(dir=out, prefix='.settings-')
    with os.fdopen(fd, 'wb') as handle:
        handle.write(data)
    env = dict(os.environ, **({'GNUPGHOME': str(gnupghome)} if gnupghome else {}))
    sig = out / f'.{name}.sig'
    done = subprocess.run(['gpg', '--batch', '--yes', '--local-user', key_id, '--detach-sign', '--output', str(sig), tmp],
                          env=env, capture_output=True, text=True)
    if done.returncode != 0:
        os.unlink(tmp)
        raise SystemExit('gpg could not sign: ' + (done.stderr.strip().splitlines() or ['no message'])[-1])
    # Published files: the web server reads them under another user. mkstemp makes 0600, so without this the first
    # signing by a publisher running as root answered 403 until somebody set the mode (test site, 28 December 2026).
    os.chmod(tmp, 0o644)
    os.chmod(sig, 0o644)
    os.replace(tmp, out / name)
    os.replace(sig, out / f'{name}.sig')
    return out / name


def enrolment(s, logo=None):
    """P235: the company's enrolment bundle from its profile, and its code. ValueError when the profile has no
    settings address or key (a Universal Client then has nothing to enrol with)."""
    st = s['settings']
    if not st['url'] or not st['keyring_b64']:
        raise ValueError('the enrolment needs settings.url and settings.keyring_b64')
    keyring = base64.b64decode(thinclient.keyring_with_spare(st['keyring_b64'], st['spare_keyring_b64']))
    logo_name, logo_sha = (logo[1], hashlib.sha256(logo[0]).hexdigest()) if logo else ('', '')
    bundle = tcenrol.make_bundle(st['url'], keyring, login_server=s['tailnet']['login_server'],
                                 update_url=s['update_url'], name=s['brand_name'], logo=logo_name,
                                 logo_sha256=logo_sha)
    return bundle, tcenrol.code_for(keyring)


def enrol_server(s, given):
    """The address people type: --enrol-server, else the settings address's host (and port)."""
    if given:
        return tcenrol.normalise_server(given)
    u = urlsplit(s['settings']['url'])
    return tcenrol.normalise_server(u.hostname + (f':{u.port}' if u.port and u.scheme == 'https' else ''))


def write_sheet(out, server, code):
    """enrolment.txt and, with ZXingWriter, enrol-qr.svg: what the person setting up a PC types or scans."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    text = tcenrol.qr_text(server, code)
    (out / 'enrolment.txt').write_text(f'Universal Client enrolment\nServer: {server}\nCode: {code}\nQR: {text}\n',
                                       encoding='utf-8', newline='\n')
    writer = shutil.which('ZXingWriter')
    if writer:
        done = subprocess.run([writer, '-size', '480', 'QRCode', text, str(out / 'enrol-qr.svg')], capture_output=True)
        if done.returncode == 0:
            return out / 'enrol-qr.svg'
    return None


def check_bundle_signature(out, keyring):
    """The bundle's signature, checked with the bundle's own keyring as a thin client checks it: a signing key that is
    not in settings.keyring_b64 would be refused by every device."""
    data = (Path(out) / tcenrol.BUNDLE_NAME).read_bytes()
    sig = (Path(out) / tcenrol.SIGNATURE_NAME).read_bytes()
    with tempfile.TemporaryDirectory() as work:
        return tcenrol.gpgv_ok(data, sig, keyring, work)


def front_page(settings):
    """Whether desk_url names a site's front ("/") and not the Desk's own page. A static page can stand there: its link loses the thin
    client's mark (the Desk then shows no Browser), and the lock finds no sign-in page. Only a warning: on some sites the front is the Desk."""
    url = settings.get('desk_url') or ''
    return bool(url) and urlsplit(url).path in ('', '/')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--profile', required=True)
    ap.add_argument('--key', help='the signing key (gpg key id or fingerprint)')
    ap.add_argument('--out')
    ap.add_argument('--enrol-server', help='P235: the server address people type at enrolment')
    ap.add_argument('--show-enrolment', action='store_true', help='P235: print the code and write the sheet only')
    ap.add_argument('--gnupghome')
    ap.add_argument('--serial', type=int, default=None)
    a = ap.parse_args(argv)
    if not a.show_enrolment and (not a.key or not a.out):
        ap.error('--key and --out are needed to sign')
    try:
        profile = json.loads(Path(a.profile).read_text(encoding='utf-8'))
        logo = read_logo(profile, a.profile)
        s = thinclient.check_profile(profile)
        bundle, code = enrolment(s, logo) if (s['settings']['url'] or a.show_enrolment) else (None, '')
        server = enrol_server(s, a.enrol_server) if bundle else ''
        if a.show_enrolment:
            sheet = write_sheet(a.out, server, code) if a.out else None
            print(f'enrolment: server {server}, code {code}' + (f'; QR code {sheet}' if sheet else ''))
            return 0
        settings = make(profile, a.serial if a.serial is not None else int(time.time()), logo)
    except (thinclient.ProfileError, thinclient.tcsettings.SettingsError, tcenrol.EnrolError, ValueError,
            OSError) as exc:
        print(exc, file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if logo is not None:
        # The logo first: a thin client that reads the new settings finds the logo they name already there.
        blob, name = logo
        fd, tmp = tempfile.mkstemp(dir=out, prefix='.logo-')
        with os.fdopen(fd, 'wb') as handle:
            handle.write(blob)
        os.chmod(tmp, 0o644)
        os.replace(tmp, out / name)
        print(f'logo published as {name}')
    if front_page(settings):
        print('warning desk_url_front_page: desk_url is the front of the site. Write the Desk\'s own page: the same address with /place_holder', file=sys.stderr)
    path = sign(settings, a.key, a.out, a.gnupghome)
    # Never print the settings themselves (addresses are private): the serial and the file names only.
    print(f"signed settings serial {settings['serial']}: {path} and {path.name}.sig")
    if bundle:
        sign(bundle, a.key, a.out, a.gnupghome, name=tcenrol.BUNDLE_NAME)
        if not check_bundle_signature(a.out, tcenrol.keyring_of(bundle)):
            for name in (tcenrol.BUNDLE_NAME, tcenrol.SIGNATURE_NAME):
                (Path(a.out) / name).unlink()
            print('the signing key is not in settings.keyring_b64: a Universal Client would refuse the enrolment; '
                  'enrol.json was not published', file=sys.stderr)
            return 3
        sheet = write_sheet(a.out, server, code)
        print(f'enrolment bundle signed: {tcenrol.BUNDLE_NAME}; server {server}, code {code}'
              + (f'; QR code {sheet}' if sheet else ' (install zxing-cpp-tools for the QR code)'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

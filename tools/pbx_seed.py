#!/usr/bin/env python3
"""P167: write the cloud-init NoCloud seed for the phone system's VM.

    python3 tools/pbx_seed.py --key ~/.ssh/pbx.pub --hostname pbx --out pbx-seed.iso

Fills integrations/pbx/user-data.template.yaml with the host name and the SSH public key and writes an ISO
labelled "cidata" (needs the pycdlib package), or, with --dir, the plain user-data and meta-data files for
cloud-localds or genisoimage. Only a public key goes in; the seed holds nothing secret.
"""
import argparse
import io
import re
import string
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'integrations' / 'pbx' / 'user-data.template.yaml'
KEY = re.compile(r'^(ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa) [A-Za-z0-9+/=]+( [^\n]*)?$')
HOST = re.compile(r'^[a-z][a-z0-9-]{0,62}$')


def render(hostname, key):
    if not HOST.match(hostname):
        raise ValueError('host name: lower-case letters, digits and hyphens, starting with a letter')
    key = key.strip()
    if not KEY.match(key) or 'PRIVATE KEY' in key:
        raise ValueError('expected one SSH public key line')
    user_data = string.Template(TEMPLATE.read_text()).substitute(HOSTNAME=hostname, SSH_PUBLIC_KEY=key)
    meta_data = 'instance-id: {}-{}\nlocal-hostname: {}\n'.format(hostname, uuid.uuid4().hex[:8], hostname)
    return user_data, meta_data


def write_iso(path, user_data, meta_data):
    import pycdlib
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=3, joliet=3, rock_ridge='1.09', vol_ident='cidata')
    for name, text in (('user-data', user_data), ('meta-data', meta_data)):
        data = text.encode()
        iso.add_fp(io.BytesIO(data), len(data), '/' + name.upper().replace('-', '') + '.;1',
                   rr_name=name, joliet_path='/' + name)
    iso.write(str(path))
    iso.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--key', required=True, help='SSH public key file')
    parser.add_argument('--hostname', default='pbx')
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--out', help='seed ISO to write')
    target.add_argument('--dir', help='folder for plain user-data and meta-data')
    args = parser.parse_args(argv)
    user_data, meta_data = render(args.hostname, Path(args.key).read_text())
    if args.dir:
        folder = Path(args.dir)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'user-data').write_text(user_data)
        (folder / 'meta-data').write_text(meta_data)
    else:
        write_iso(Path(args.out), user_data, meta_data)
    print('seed written for', args.hostname)


if __name__ == '__main__':
    sys.exit(main())

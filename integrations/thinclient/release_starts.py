#!/usr/bin/env python3
"""What a released thin-client version starts with, for the ERP's TPM proofs (P366, condition c).

    python3 release_starts.py DIR/VERSION [--out starts.json]

A thin client approves itself with its TPM only when its start log shows programs, a kernel, start-up files and a
command line that we released (private_network/tpm_proof.py). This reads them from the release folder the build
writes (build.sh, build_stick.sh): the Authenticode SHA-256 the firmware measures into PCR 4 for shim and systemd-boot
(boot.tar's shimx64.efi and grubx64.efi, P223) and for the kernel (vmlinuz), the SHA-256 the kernel's EFI stub
measures into PCR 9 for the start-up files (initrd.img, one initrd line: no padding, tcseal.initrd_digest) and the
version's own command line (boot.tar's cmdline, else stick-cmdline.txt). The ERP keeps the line without what a start
adds (tpm_proof.base_cmdline). The release registers the file in the ERP (tpm.register_released_start) when it
publishes the version. Nothing secret. Written with AI assistance (Claude).
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'rootfs/usr/local/lib/thinclient'))
import tcseal  # noqa: E402  the same Authenticode hash the vault's seal predicts with


def member(archive, name):
    for item in archive.getmembers():
        if item.isfile() and item.name.lstrip('./') == name:
            return archive.extractfile(item).read()
    raise SystemExit(f'boot.tar has no {name}')


def starts(folder):
    version = os.path.basename(os.path.normpath(folder))
    if not re.fullmatch(r'[0-9]{8}-[0-9a-f]{7,40}[a-z]?', version):
        raise SystemExit(f'{folder}: the folder must be named by its release id (such as 20261224-cd6037f)')
    with open(os.path.join(folder, 'vmlinuz'), 'rb') as handle:
        kernel = tcseal.authenticode(handle.read())
    with open(os.path.join(folder, 'initrd.img'), 'rb') as handle:
        initrd = tcseal.initrd_digest([handle.read()])
    with tarfile.open(os.path.join(folder, 'boot.tar'), 'r:') as archive:
        shim = tcseal.authenticode(member(archive, 'shimx64.efi'))
        loader = tcseal.authenticode(member(archive, 'grubx64.efi'))
        try:
            cmdline = member(archive, 'cmdline').decode('utf-8').strip()
        except SystemExit:
            with open(os.path.join(folder, 'stick-cmdline.txt'), encoding='utf-8') as handle:
                cmdline = handle.read().strip()
    return {'version': version, 'shim': shim.hex(), 'loader': loader.hex(), 'kernel': kernel.hex(),
            'initrd': initrd.hex(), 'cmdline': cmdline}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('folder')
    parser.add_argument('--out')
    args = parser.parse_args(argv)
    text = json.dumps(starts(args.folder), indent=1, sort_keys=True) + '\n'
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())

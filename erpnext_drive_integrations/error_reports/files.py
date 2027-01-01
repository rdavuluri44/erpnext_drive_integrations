"""The picture and the log of a report, each encrypted with the site's key in a folder of its own: no public file, no File record, no route.

`private/error-reports/<the report's id>/picture.enc` and `log.enc`. Written with AI assistance (Claude).
"""
import base64
import os
import re
import secrets
import shutil
import time

import frappe

FOLDER = ('private', 'error-reports')
ID = re.compile(r'[0-9a-f]{32}')
NAMES = ('picture', 'log')
SEAL = re.compile(r'(picture|log)\.[0-9a-f]{64}\.enc')
UNFINISHED_SECONDS = 3600


def _folder(report_id=None):
    if report_id is not None and not ID.fullmatch(report_id):
        raise ValueError('not a report')
    return frappe.get_site_path(*FOLDER, *([report_id] if report_id else []))


def digest(report_id, kind):
    """The SHA-256 of the part as the client sent it, or None without that part."""
    try:
        found = [n for n in os.listdir(_folder(report_id)) if SEAL.fullmatch(n) and n.startswith(kind + '.')]
    except FileNotFoundError:
        return None
    return found[0].split('.')[1] if found else None


def put(report_id, kind, sha256, raw):
    from frappe.utils.password import encrypt
    place = _folder(report_id)
    os.makedirs(place, mode=0o700, exist_ok=True)
    work = os.path.join(place, f'.new-{secrets.token_hex(8)}')
    try:
        with os.fdopen(os.open(work, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as out:
            out.write(encrypt(base64.b64encode(raw).decode()).encode())
        os.replace(work, os.path.join(place, f'{kind}.{sha256}.enc'))
    except BaseException:
        if os.path.exists(work):
            os.remove(work)
        raise


def get(report_id, kind):
    """The bytes, or None: never sent, or deleted after its days."""
    from frappe.utils.password import decrypt
    found = digest(report_id, kind) if kind in NAMES else None
    if not found:
        return None
    with open(os.path.join(_folder(report_id), f'{kind}.{found}.enc'), encoding='utf-8') as stored:
        return base64.b64decode(decrypt(stored.read()))


def used():
    """The bytes of all parts."""
    return sum(os.path.getsize(os.path.join(root, name)) for root, _, names in os.walk(_folder()) for name in names)


def clean_up(days):
    """Each part goes after its days, by the time it came."""
    base, now = _folder(), time.time()
    if not os.path.isdir(base):
        return
    for report_id in os.listdir(base):
        if not ID.fullmatch(report_id):
            continue
        place = os.path.join(base, report_id)
        for name in os.listdir(place):
            path = os.path.join(place, name)
            if os.path.getmtime(path) < now - (days * 86400 if SEAL.fullmatch(name) else UNFINISHED_SECONDS):
                os.remove(path)
        if not os.listdir(place) and os.path.getmtime(place) < now - UNFINISHED_SECONDS:
            shutil.rmtree(place, ignore_errors=True)

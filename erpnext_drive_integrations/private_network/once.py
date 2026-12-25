"""Something kept for a short time under a random word, and given back once (P198, P394): the challenges a device signs."""
import hashlib
import re
import secrets

import frappe

SECONDS = 120
WORD = re.compile(r'[0-9a-f]{64}')


def _key(kind, word):
    return f'once:{kind}:{hashlib.sha256(word.encode("ascii")).hexdigest()}'


def keep(kind, data):
    word = secrets.token_hex(32)
    frappe.cache.set_value(_key(kind, word), data, expires_in_sec=SECONDS)
    return word


def take(kind, word):
    """What was kept under this word, or None; of two requests with the same word only one gets it."""
    if not isinstance(word, str) or not WORD.fullmatch(word):
        return None
    key = _key(kind, word)
    kept = frappe.cache.get_value(key)
    if not isinstance(kept, dict) or not frappe.cache.set(frappe.cache.make_key(key + ':used'), 1, nx=True, ex=2 * SECONDS):
        return None
    frappe.cache.delete_value(key)
    return kept

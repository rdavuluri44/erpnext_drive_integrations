"""The signed calls of our own mail server (P17): its filter (`integrations/mail/filter/`) and its report of queued mails.

Private site config `cloud_mail_files` (never in this repository; docs/guides/files-in-mail.md):
- `signature_key_file` and, while the key is being changed, `previous_signature_key_file`: files readable by the Frappe
  user only and outside the site folder, each with a key of at least 32 characters;
- `networks`: the mail server's source addresses as this site sees them.

`frappe.whitelist` lets these methods be called without a sign-in, so nothing of a call is looked at before its address
and its signature fit. A call never raises: Frappe would write its values into the error log, and they hold a file or
a person's address.
"""
import ipaddress
import json
import time

import frappe

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.notifications import mail_rules

CLOCK_SECONDS = 300
BODY_MAX = 8 * 1024 * 1024      # one piece of a file (4 MB) in base64, with room
BUSY = {'ok': False, 'code': 'busy', 'retry': True}


def config():
    return frappe.conf.get('cloud_mail_files') or {}


def _keys():
    found = []
    for name in ('signature_key_file', 'previous_signature_key_file'):
        if config().get(name):
            try:
                with open(config()[name], encoding='utf-8') as handle:
                    found.append(handle.read().strip())
            except (OSError, ValueError):
                log(f'the file named by {name} could not be read')
    return [key for key in found if len(key) >= 32]


def _from_the_mail_server():
    try:
        address = ipaddress.ip_address(str(getattr(frappe.local, 'request_ip', '') or ''))
        return any(address in ipaddress.ip_network(network, strict=False) for network in config().get('networks') or ())
    except ValueError:
        return False


def log(text, error=None):
    """A fixed text and at most the error's type, at most once an hour of each."""
    if frappe.cache.set(frappe.cache.make_key('mail-files-logged:' + text), 1, ex=3600, nx=True):
        # never an empty message: Frappe then writes the traceback, with the values of every variable
        frappe.log_error(title='Files in mail: ' + text, message=type(error).__name__ if error else text)


def body():
    """The signed JSON of this call, or None (then the answer is a 403). Frappe has read the call too and would keep it in the
    error log with whatever goes wrong later in this call: that copy goes first."""
    frappe.local.form_dict.clear()
    if not config().get('signature_key_file') or not _from_the_mail_server():
        return None
    raw = frappe.request.get_data(cache=False) or b''
    if len(raw) > BODY_MAX or not mail_rules.signed(_keys(), raw, frappe.get_request_header('X-Signature')):
        return None
    try:
        found = json.loads(raw)
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def refused():
    frappe.local.response['http_status_code'] = 403
    return {'ok': False, 'code': 'not_signed', 'retry': True}


def answer(work):
    """Runs `work(question)` for a signed question of this very moment. What goes wrong is `busy`: ask again."""
    question = body()
    at = question.get('at') if question else None
    if not question or question.get('v') != 1 or type(at) is not int or abs(time.time() - at) > CLOCK_SECONDS:
        return refused()
    try:
        found = work(question)
        frappe.db.commit()
        return found
    except Exception as error:  # noqa: BLE001 - see above
        frappe.db.rollback()
        log('a call could not be answered', error)
        return dict(BUSY)

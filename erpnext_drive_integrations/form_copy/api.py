"""The calls of a person's own pages for their unsaved forms (docs/guides/desk-portal.md). Written with AI assistance (Claude).

What is sent leaves the request before anything else runs, so no log of a failing call has a word of it."""
import functools
import inspect
import json
import os
import traceback

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.form_copy import rules, service


def _forget():
    form = getattr(frappe.local, 'form_dict', None)
    if isinstance(form, dict):
        for name in [name for name in form if name != 'cmd']:
            form.pop(name)


def quietly(function):
    """A refusal is {code}. An error nobody expected is written with its kind and its places in the code only."""
    @functools.wraps(function)
    def call(*args, **values):
        _forget()
        try:
            if not service.enabled():
                raise rules.Refused('off')
            return function(*args, **values)
        except rules.Refused as error:
            frappe.db.rollback()
            frappe.clear_messages()
            return {'code': error.code}
        except frappe.RateLimitExceededError:
            frappe.clear_messages()
            return {'code': 'too_many'}
        except Exception as error:  # noqa: BLE001
            frappe.db.rollback()
            frappe.clear_messages()
            places = [f'{os.path.basename(step.filename)}:{step.lineno} {step.name}' for step in traceback.extract_tb(error.__traceback__)]
            frappe.log_error(title=f'Unsaved forms: {function.__name__} failed', message='\n'.join([type(error).__name__, *places[-8:]]))
            frappe.db.commit()
            return {'code': 'not_available'}
    call.__signature__ = inspect.signature(function)
    return call


@frappe.whitelist(methods=['POST'])
@quietly
@rate_limit(limit=60, seconds=60, ip_based=False, user_based=True)
def keep(person=None, window=None, kind=None, form=None, new=None, base=None, content=None):
    request = getattr(frappe.local, 'request', None)
    if (getattr(request, 'content_length', 0) or 0) > rules.BODY_MOST:
        raise rules.Refused('too_big')
    if len(json.dumps(content, separators=(',', ':'), ensure_ascii=False)) > rules.MOST_SIZE:
        raise rules.Refused('too_big')
    service.keep(person, window, kind, form, new, base, content)
    return {'kept': True}


@frappe.whitelist(methods=['POST'])
@quietly
def newest(live=None):
    return {'lost': service.newest(live)}


@frappe.whitelist(methods=['POST'])
@quietly
def show(key=None, live=None):
    return service.show(key, live)


@frappe.whitelist(methods=['POST'])
@quietly
def drop(person=None, keys=None, window=None, forms=None):
    service.drop(person, keys, window, forms)
    return {'dropped': True}

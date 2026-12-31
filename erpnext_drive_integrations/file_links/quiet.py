"""What a failing call leaves in the Error Log (P182): that it failed, where in the code, and nothing of what it was about.

Frappe writes the values of a request into every row of the Error Log, and the local variables of every function into the row of an error
nobody caught. In these calls those are one-time codes, recipients, file names, places and the secrets of links. So:

* every call of this module has `@quiet.call` under Frappe's `whitelist` (tests/test_file_links_quiet.py looks for one without it). The
  call's values leave the request before anything else runs. An error nobody caught is written here, and Frappe's own row is left out;
* `quiet.log(title, error)` is the only way this module writes into the Error Log;
* `hide` empties the values also when the call never began (`custom_hr/ownership.py`, for every request).
"""
import functools
import inspect
import os
import re
import traceback

import frappe

PATHS = re.compile(r'\.file_links\.|\.form_copy\.|/received-file|/file-link|/file-request')     # and a person's unsaved form (form_copy)


def forget():
    """The values of this request, out of what Frappe keeps of it. The name of the call stays."""
    form = getattr(getattr(frappe, 'local', None), 'form_dict', None)
    if isinstance(form, dict):
        for name in [name for name in form if name != 'cmd']:
            form.pop(name)
    before_request()


def before_request():
    """The page a request came from, where its address holds an id (`/received-file?id=`): Frappe keeps it beside every error."""
    environ = getattr(getattr(getattr(frappe, 'local', None), 'request', None), 'environ', None)
    if isinstance(environ, dict) and PATHS.search(str(environ.get('HTTP_REFERER') or '')):
        environ.pop('HTTP_REFERER')


def hide(shown, asked):
    """In place, in the copy Frappe's logs take of a request: all values of a call of ours. `asked`: the path and `cmd`."""
    if PATHS.search(asked):
        for name in shown:
            if name != 'cmd':
                shown[name] = '********'


def kind(error):
    """The error's type, the number Drive or a server answered, and the places in the code; never its text, which may name a file."""
    if error is None:
        return 'No error was raised.'
    number = re.search(r'\banswered ([1-5]\d\d)\b', str(error))
    places = [f'{os.path.basename(step.filename)}:{step.lineno} {step.name}' for step in traceback.extract_tb(error.__traceback__)]
    return '\n'.join([type(error).__name__ + (f' {number.group(1)}' if number else ''), *places[-8:]])


def log(title, error=None, virus=None, **more):
    """One row: a fixed title and the kind of error. `virus`: the name the scanner gave what it found; anything that is no such name is left out."""
    forget()
    said = kind(error) if virus is None else 'The scanner calls it: ' + (virus if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,99}', str(virus)) else '(no name)')
    frappe.log_error(title=title, message=said, **more)


def _twice(error):
    """A record that was there already and that nobody expected: a fault of ours, although Frappe gives it the status of a refusal (409).
    `in_progress` is of the same class, and is a refusal."""
    if not isinstance(error, frappe.DuplicateEntryError):
        return False
    from erpnext_drive_integrations.custom_hr import request_log
    return str(error) != request_log.IN_PROGRESS


def call(function=None, *, keep=False):
    """`keep`: the call hands over to Frappe's own, which reads the request; its values go when it fails."""
    if function is None:
        return functools.partial(call, keep=keep)

    @functools.wraps(function)
    def quietly(*args, **values):
        if not keep:
            forget()
        try:
            return function(*args, **values)
        except Exception as error:
            forget()
            twice = not keep and _twice(error)
            if (twice or int(getattr(error, 'http_status_code', 500) or 500) >= 500) and not getattr(error, 'skip_error_log', False):
                error.skip_error_log = True         # Frappe's own row would have every local variable
                log(f'File links: {function.__module__.rpartition(".")[2]}.{function.__name__} failed', error, defer_insert=True)
            if twice:
                from erpnext_drive_integrations.custom_hr import request_log
                request_log.in_progress()           # Frappe undoes what was not stored yet; its own answer would name the record
            raise
    # Frappe reads the names of a call's values from its signature, not through a wrapper.
    quietly.__signature__ = inspect.signature(function)
    return quietly

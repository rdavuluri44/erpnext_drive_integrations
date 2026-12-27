"""A web call is known by the function it runs, not by the path it was asked with (P403, review of 28 December 2026).

`override_whitelisted_methods` puts our function in the place of one path. Every other module that imports the same function gives it
another path (`frappe.email.inbox.set_value` is `frappe.client.set_value`), and that one ran Frappe's own function, past our checks. All
of Frappe's ways to call by a path (`/api/method`, v1, v2, `cmd`, the mapper, link search, trees, the tool door) ask
`frappe.override_whitelisted_method`, so it answers here for the function. Three more doors:

* `is_whitelisted` is asked with the function itself, also where no override was looked up (`upload_file` with `method`, a financial
  report's own method): a function we replace is refused there.
* `upload_file` with `method`: the name in the form becomes ours before the call.
* The apps' own tests are modules like any other on the server. No path into them is called.

`real_name` is for guards that compare the name of a call. An allow-list does not need it: another name is simply not on the list.
"""
import functools
import inspect
import sys

import frappe

APP = 'erpnext_drive_integrations.'
# Our own modules that have "test" in their name and are no tests: the phone app and the test site call them.
OURS = frozenset(APP + name for name in ('phone_app.test_reports', 'phone_app.test_report_reads', 'portal.test_refresh'))
HANDLER = 'frappe.handler'
_known = {}     # one process: the hooks it was made from, and which function stands for which of our paths


def function_of(path):
    """The function behind a path, as Frappe finds it, or None. Only in an installed app: nothing else is imported by asking."""
    module, _, name = str(path or '').rpartition('.')
    if module and module.split('.')[0] not in frappe.get_installed_apps():
        return None
    try:
        found = getattr(frappe.get_module(module or HANDLER), name, None)
    except ImportError:
        return None
    return found if callable(found) else None


def _name(function):
    """(module, name) of the function itself, under any wrapper; None for one made inside another."""
    inner = inspect.unwrap(function)
    module, name = getattr(inner, '__module__', None), getattr(inner, '__qualname__', None)
    return (module, name) if module and name and '<locals>' not in name else None


def _map():
    """{function or its name: our path}, and our own functions. A failure other than a missing module or name is an error of the call:
    a list with a hole would let something through."""
    hooks = frappe.get_hooks('override_whitelisted_methods') or {}
    mark = repr(sorted((path, list(targets)) for path, targets in hooks.items()))
    if _known.get('mark') != mark:
        replaced, ours = {}, set()
        for path, targets in hooks.items():
            if not targets[-1].startswith(APP):
                continue
            ours.add(function_of(targets[-1]))
            for each in (path, *targets[:-1]):
                function = function_of(each)
                if function is not None:
                    replaced[function] = targets[-1]
                    if _name(function):
                        replaced[_name(function)] = targets[-1]
        _known.update(mark=mark, replaced=replaced, ours=ours)
    return _known['replaced'], _known['ours']


def ours_for(function):
    """The path of ours that stands for this function, or None."""
    replaced, ours = _map()
    if function is None or function in ours:
        return None
    return replaced.get(function) or replaced.get(_name(function))


def of_the_tests(path):
    module = str(path or '').rpartition('.')[0]
    return module not in OURS and any(part == 'tests' or part.startswith('test_') for part in module.split('.'))


def refuse():
    from erpnext_drive_integrations.custom_hr import administrators
    administrators.refuse('server_only')


def install():
    """Once in a process, before any call (personal_templates.install)."""
    plain, asked = frappe.override_whitelisted_method, frappe.is_whitelisted
    if not getattr(plain, 'real', False):
        @functools.wraps(plain)
        def override_whitelisted_method(original_method):
            if of_the_tests(original_method):
                refuse()
            path = plain(original_method)
            return ours_for(function_of(path)) or path
        override_whitelisted_method.real = True
        frappe.override_whitelisted_method = override_whitelisted_method
    if not getattr(asked, 'real', False):
        @functools.wraps(asked)
        def is_whitelisted(method):
            if ours_for(method):
                refuse()
            return asked(method)
        is_whitelisted.real = True
        for module in list(sys.modules.values()):       # most take it by name; a module loaded later takes this one
            if getattr(module, '__dict__', {}).get('is_whitelisted') is asked:
                module.is_whitelisted = is_whitelisted
        frappe.is_whitelisted = is_whitelisted


def check_request():
    """Every request: `upload_file` runs the function its form names, and looks for no override."""
    form = getattr(frappe.local, 'form_dict', None) or {}
    request = getattr(frappe.local, 'request', None)
    if not form.get('method') or request is None:
        return
    # A call missed here still ends in the refusal of is_whitelisted.
    called = form.get('cmd') or str(request.path or '').partition('/method/')[2].split('/')[0]
    if real_name(called) in (HANDLER + '.upload_file', APP + 'file_links.erp_files.upload_file'):
        form['method'] = frappe.override_whitelisted_method(form['method'])


def real_name(path):
    """The path under which the function was written, for a comparison. The path itself where there is none."""
    try:
        name = _name(function_of(path))
        if name and _name(function_of('.'.join(name))) == name:
            return '.'.join(name)
    except Exception:  # noqa: BLE001 - what cannot be loaded cannot be called either
        pass
    return path

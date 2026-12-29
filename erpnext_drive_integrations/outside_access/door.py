"""Between Frappe and guards.py (P409): a fault in our own code must not stop the company.

Everything Frappe asks about an outside reader comes through here. A refusal goes on as it is. Any other error, also one while guards.py is loaded,
is written in the error log and told in the alert inbox, once an hour; then only accounts are refused that are known as outside readers or
that cannot be told apart. Nothing is loaded here but Frappe, so that this file still works when the others do not.
"""
import frappe

ROLE, CASE, PERSON = 'Outside Reader', 'Outside Access', 'Outside Access Person'      # as in rules.py (tests/test_outside_access.py compares them)


def _ask(name, broken, /, *args, **kwargs):
    try:
        no_shares()
        from erpnext_drive_integrations.outside_access import guards
        return getattr(guards, name)(*args, **kwargs)
    except (frappe.PermissionError, frappe.AuthenticationError):
        raise
    except Exception as error:  # noqa: BLE001 - see above
        if callable(getattr(error, 'get_response', None)):
            raise                   # no fault: led on to their own page (werkzeug's HTTPException)
        _tell(name, error)
        return broken()


def no_shares():
    """Nothing is shared with an outside reader, whatever kind of record and whatever app. Frappe asks for shares beside has_permission and
    permission_query_conditions, and a share outweighs both: no hook can answer for it. So the two functions in frappe/share.py that Frappe and
    the apps ask answer "none" for such an account. In each process, before it does anything for anybody (`request`, `job`)."""
    from frappe import share
    for name, place in (('get_shared', 1), ('get_shared_doctypes', 0)):      # where the account stands among the arguments
        theirs = getattr(share, name)
        if not getattr(theirs, 'no_outside_reader', False):
            setattr(share, name, _without_outside_readers(theirs, place))


def _without_outside_readers(theirs, place):
    def shared(*args, **kwargs):
        user = kwargs.get('user') or (args[place] if len(args) > place else None) or frappe.session.user
        return [] if _ask('outside', lambda: may_be_outside(user), user) else theirs(*args, **kwargs)
    shared.__name__, shared.__doc__, shared.__wrapped__, shared.no_outside_reader = theirs.__name__, theirs.__doc__, theirs, True
    return shared


def may_be_outside(user):
    """Without our other files. False only for an account that is surely none: an account with a Desk and without the role (guards.account lets
    no outside reader have one), or any other account whose address stands in no access. Else True, also when it cannot be read."""
    if user in ('Guest', 'Administrator'):
        return False
    kept = getattr(frappe.local, 'outside_maybe', None)
    if kept is None:
        kept = frappe.local.outside_maybe = {}
    if user not in kept:
        try:
            kept[user] = (ROLE in frappe.get_roles(user) or frappe.db.get_value('User', user, 'user_type') != 'System User'
                          and bool(frappe.db.table_exists(PERSON) and frappe.get_all(PERSON, filters={'user': str(user).lower(), 'parenttype': CASE, 'released': 0}, fields=['name'])))
        except Exception:  # noqa: BLE001
            kept[user] = True
    return kept[user]


def _tell(name, error):
    if getattr(frappe.local, 'outside_told', False):
        return
    frappe.local.outside_told = True
    try:
        if not frappe.cache.set(frappe.cache.make_key('p409:door-broken'), 1, ex=3600, nx=True):
            return
        what = f'{name}: {type(error).__name__}'
        frappe.log_error(title='P409: the door for outside readers has a fault; the staff goes on working, outside readers are refused', message=frappe.get_traceback())
        frappe.enqueue('erpnext_drive_integrations.custom_hr.app_settings.alert', queue='short', key='outside-door-broken',
                       title='P409: the door for outside readers has a fault', detail=what, severity='critical', enqueue_after_commit=False)
    except Exception:  # noqa: BLE001 - the staff goes on all the same
        pass


def _refuse():
    frappe.local.response['code'] = 'outside_not_known'
    frappe.throw('outside_not_known', frappe.PermissionError)


def _refuse_if(user):
    if may_be_outside(user):
        _refuse()


def request():
    return _ask('request', lambda: _refuse_if(frappe.session.user))


def may(doc, ptype=None, user=None, debug=False):
    return _ask('may', lambda: not may_be_outside(user or frappe.session.user), doc, ptype, user, debug)


def rows(user=None, doctype=None):
    return _ask('rows', lambda: '1=0' if may_be_outside(user or frappe.session.user) else '', user, doctype)


def document(doc, method=None, *args, **kwargs):
    return _ask('document', lambda: _refuse_if(frappe.session.user), doc, method, *args, **kwargs)


def job(method=None, kwargs=None, transaction_type=None):
    return _ask('job', lambda: _refuse_if(frappe.session.user), method, kwargs, transaction_type)


def account(doc, method=None, *args, **kwargs):
    """User. While there is a fault, nobody becomes an outside reader and the account of one is not changed."""
    def broken():
        if any(row.get('role') == ROLE for row in doc.get('roles') or []):
            doc.set('roles', [row for row in doc.get('roles') if row.get('role') != ROLE])
        if frappe.db.exists('User', doc.name):
            _refuse_if(doc.name)
    return _ask('account', broken, doc, method, *args, **kwargs)


def employee(doc, method=None):
    user = str(doc.get('user_id') or '').lower()
    return _ask('employee', lambda: user and frappe.db.exists('User', user) and _refuse_if(user), doc, method)

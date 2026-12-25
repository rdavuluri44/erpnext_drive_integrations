"""The admin's jobs from the key phone (needs 8, 9 and 10 on #225; MD, 8 December 2026: every admin action can be done
from the admin's phone too): people and their roles, the admin settings, and the site setup.

Every change here follows the admin's other changes from the phone (`person_block`, `number_check_receiver_add`):
an approval under the key-phone rule (`presence.guard('approve')`: the key phone, the day's check-in, the phone key's
signature over the request, `X-Signed-Decision`), the admin, a reason (5 to 1,000 characters), once per request ID
(`request_log.once`, in `api.py`) and one Activity Log row (subject `admin-phone: ...`). The lists change nothing.

* People: `users` (read), `set_role` (give or take one role from the allowed list, the owner's setting
  `phone_admin_roles`), `set_enabled` (switch an account off or on; off also ends their sessions here). Never one's own
  account, never Administrator or Guest. An administrator's account and role only by the owner (P398): the owner
  becomes the administrator when the last one goes (administrators.py).
* Settings: `settings` (read: every documented key of each settings page, its value, default and range) and
  `change_setting` (one key). The page's own checks decide (the doctype's `validate`: ranges, owner-only keys, the
  rules between settings); an owner-only key is refused `owner_only` here first for anyone but the owner.
* Site setup: `site_change` wraps `save_site` and `create_shifts` when they come from the key phone. Both paths write
  through `write_site`, so the computer's path changed too (P242): it checks `modified` when sent, keeps the site's
  `enabled` unless sent, honours each member's `enabled` and reads a yes/no strictly.

Refusals: `phone_only`, `not_allowed`, `own_request`, `reason_needed`, `not_found`, `last_admin`, `role_not_allowed`,
`role_profile`, `not_desk_user`, `owner_phone_needed`, `signin_service_error` (the
last-administrator check could not read the sign-in service),
`page_unknown`, `setting_unknown`, `owner_only`, `setting_invalid`, `stale_decision`, and those of every approval
(`no_check_in`, `away_today`, `key_suspended`, `signature_*`).
"""
import contextlib

import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import presence
from erpnext_drive_integrations.custom_hr import presence_rules as rules

RECORD = 'admin-phone'
LIST_CAP = 500
# Who may do these jobs from the phone: the admin only. P242 (owner, 14 December 2026): the HR Head (HR Manager) does
# not manage people from the phone.
ADMIN_ROLE = 'System Manager'
MAY = (ADMIN_ROLE,)
PROTECTED_USERS = ('Administrator', 'Guest')
# Roles Frappe gives by itself: never given or taken here, whatever the allowed list says.
AUTOMATIC_ROLES = ('Administrator', 'Guest', 'All', 'Desk User')


def on_phone():
    return presence.request_device() == rules.PHONE


def _refuse(message, code, exc=frappe.ValidationError):
    presence.refuse(message, code, exc)


def require_admin():
    """The admin on the key phone (reads and changes alike)."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    admin_tools.require_phone()
    user = frappe.session.user
    if not set(MAY) & set(frappe.get_roles(user)):
        _refuse(_('Only the admin can do this.'), 'not_allowed', frappe.PermissionError)
    return user


def _reason(reason):
    reason = str(reason or '').strip()
    if rules.reason_problem(reason):
        _refuse(_('Give the reason in 5 to 1,000 characters.'), 'reason_needed')
    return reason


def record(actor, text, reason, note=''):
    """The Activity Log row; a row that cannot be written never stops the change. A database lock error does
    (`in_progress`, the app sends the call again): a deadlock has undone the change itself, so "done" would be untrue.
    `note` (P364: from which computer, on which phone) comes first, so a long value never cuts it off."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{RECORD}: {text}'[:140],
                        'content': f'{note}{text}. {reason}'[:2000], 'operation': '', 'status': 'Success',
                        'user': actor}).insert(ignore_permissions=True)
    except request_log._busy():
        request_log.in_progress()
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD} not recorded')


# ---------- people and roles (need 8) ----------

def allowed_roles():
    """The roles the admin may give or take on the phone: the owner's setting, without Frappe's own roles."""
    from erpnext_drive_integrations.custom_hr import app_settings
    return [r for r in app_settings.value('phone_admin_roles') if r not in AUTOMATIC_ROLES]


def users(search=None):
    """Every desk user (not Administrator or Guest), with their roles, capped; and the roles that may be changed."""
    return read_users(require_admin(), search)


def read_users(actor, search=None):
    """`users` without its check of who asks (P364: `computer_changes` reads it too, after its own check)."""
    filters = {'user_type': 'System User', 'name': ['not in', list(PROTECTED_USERS)]}
    or_filters = None
    text = str(search or '').strip()[:100].replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    if text:  # the person's text is matched literally: % and _ are no wildcards
        or_filters = {'name': ['like', f'%{text}%'], 'full_name': ['like', f'%{text}%']}
    rows = frappe.get_all('User', filters=filters, or_filters=or_filters, fields=['name', 'full_name', 'enabled'],
                          order_by='full_name asc', limit=LIST_CAP)
    roles = {}
    if rows:
        for row in frappe.get_all('Has Role', filters={'parenttype': 'User', 'parent': ['in', [r['name'] for r in rows]]},
                                  fields=['parent', 'role']):
            if row['role'] not in AUTOMATIC_ROLES:
                roles.setdefault(row['parent'], set()).add(row['role'])
    existing = set(frappe.get_all('Role', filters={'disabled': 0}, pluck='name'))
    items = [{'user': r['name'], 'full_name': r.get('full_name'), 'enabled': bool(r.get('enabled')),
              'roles': sorted(roles.get(r['name'], ())), 'admin': 'System Manager' in roles.get(r['name'], ()),
              'own': r['name'] == actor} for r in rows]
    return {'items': items, 'count': len(items), 'limit': LIST_CAP,
            'assignable': [r for r in _assignable() if r in existing]}


def _assignable():
    """The roles this person may give: the owner's list, and for the owner the administrator's role too (P398)."""
    from erpnext_drive_integrations.custom_hr import access
    mine = [r for r in allowed_roles() if r != ADMIN_ROLE]
    return mine + ([ADMIN_ROLE] if access.is_owner() else [])


def _same(a, b):
    return str(a or '').casefold() == str(b or '').casefold()


def _target(user, actor):
    """The account as stored (the database matches names in any case, so `HR@X` is `hr@x`); every check below runs
    on the stored name, compared in any case."""
    from erpnext_drive_integrations.custom_hr import access
    sent = str(user or '').strip()
    if any(_same(sent, p) for p in PROTECTED_USERS):
        _refuse(_('This account is never changed from the phone.'), 'not_allowed', frappe.PermissionError)
    user = sent and frappe.db.get_value('User', {'name': sent}, 'name')
    if not user:
        _refuse(_('There is no such person.'), 'not_found', frappe.DoesNotExistError)
    if any(_same(user, p) for p in PROTECTED_USERS):
        _refuse(_('This account is never changed from the phone.'), 'not_allowed', frappe.PermissionError)
    if _same(user, actor):
        _refuse(_('Another admin changes your own account.'), 'own_request')
    # P398: the owner's account and every administrator's are changed only by the owner (administrators are equal).
    from erpnext_drive_integrations.custom_hr import administrators, ownership
    if ownership.is_owner_account(user) and not access.is_owner(actor):
        _refuse(_('This is the owner\'s account: only the owner changes it.'), 'owner_only', frappe.PermissionError)
    if administrators._protected(user) and not access.is_owner(actor):
        _refuse(_('This account holds roles that only the owner gives ({0}). Only the owner can do this. It touches the '
                  'owner\'s account or rights only the owner gives.').format(ADMIN_ROLE), 'owner_only',
                frappe.PermissionError)
    return user


def _owner_changes(user, goes, admin):
    """An administrator's account is saved under the owner's authority and the one lock; any other as it always was."""
    from erpnext_drive_integrations.custom_hr import administrators
    return administrators.owner_changes(user, goes) if admin else contextlib.nullcontext()


def set_role(user, role, action, reason):
    """Give (`add`) or take (`remove`) one role from the allowed list. Answers `code` (`done` or `nothing_to_do`),
    `user`, `role`, `action` and `roles` (the person's roles now)."""
    presence.guard('approve')
    actor = require_admin()
    user = _target(user, actor)
    reason = _reason(reason)
    role = str(role or '').strip()
    if action not in ('add', 'remove'):
        _refuse(_('Say add or remove.'), 'action_invalid')
    from erpnext_drive_integrations.custom_hr import access
    owner = access.is_owner(actor)
    # P398: the administrator's role is given and taken by the owner alone, whatever the list says.
    may_give = [r for r in allowed_roles() if r != ADMIN_ROLE] + ([ADMIN_ROLE] if owner else [])
    if role not in may_give or not frappe.db.exists('Role', role) or frappe.db.get_value('Role', role, 'disabled'):
        _refuse(_('This role cannot be given or taken on the phone.'), 'role_not_allowed', frappe.PermissionError)
    doc = frappe.get_doc('User', user)
    if doc.get('user_type') != 'System User':
        # OWNER-AGENT: allow website (portal) users here if their roles should be changed on the phone too.
        _refuse(_('Roles are changed on the phone for desk users only.'), 'not_desk_user')
    held = {r.role for r in doc.get('roles') or []}
    beyond_before = _beyond(doc)
    if (role in held) == (action == 'add'):
        return {'code': 'nothing_to_do', 'user': user, 'role': role, 'action': action, 'roles': sorted(held)}
    with _owner_changes(user, action == 'remove' and role == ADMIN_ROLE, ADMIN_ROLE in held | {role}):
        if action == 'add':
            doc.append('roles', {'role': role})
        else:
            doc.set('roles', [r for r in doc.get('roles') or [] if r.role != role])
        _save_account(doc)
    now = {r.role for r in doc.get('roles') or []}
    if (role in now) != (action == 'add'):
        # A role profile on the account sets its roles: the change did not hold (rolled back with the refusal).
        _refuse(_('This account takes its roles from a role profile. Change the profile on a computer.'),
                'role_profile')
    _no_new_rights(doc, actor, beyond_before)
    record(actor, f'{user}: {action} role {role}', reason)
    return {'code': 'done', 'user': user, 'role': role, 'action': action, 'roles': sorted(now - set(AUTOMATIC_ROLES))}


def _beyond(doc):
    """The account's roles outside the owner's list (`phone_admin_roles`), Frappe's own roles left out."""
    return set({r.role for r in doc.get('roles') or []} - set(allowed_roles()) - set(AUTOMATIC_ROLES))


def _no_new_rights(doc, actor, before=frozenset()):
    """After a save (P242 review): a role profile may have filled in roles the admin may not give, System Manager for
    one. The account now holding any such role it did not hold before (or any at all when switched on) is refused,
    which rolls the save back, unless the caller is the owner."""
    from erpnext_drive_integrations.custom_hr import access
    gained = sorted(_beyond(doc) - set(before))
    if gained and not access.is_owner(actor):
        _refuse(_('This would give the account roles that only the owner gives ({0}). Only the owner can do this. It '
                  'touches the owner\'s account or rights only the owner gives.').format(', '.join(gained)), 'owner_only',
                frappe.PermissionError)


def _plain_sentence(text):
    """The system's sentence without HTML (Frappe's messages may carry tags), for the phone."""
    import html
    import re
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', str(text or '')))).strip()


def _save_account(doc):
    """Save a User from the phone with a code for each way it can be refused (owner's review of P242, suggestion 1):
    another save or lock at the same moment is `stale_decision`; a rule of the system (`guards.validate_user`: reassign
    the supervisor's workers, the site's last approver; Frappe: at least one System Manager) is `account_rule` with
    its own sentence."""
    try:
        doc.save(ignore_permissions=True)
    except _changed_meanwhile():
        _refuse(_('This account was changed by someone else at the same moment. Read the list again.'), 'stale_decision')
    except frappe.ValidationError as error:
        _refuse(_plain_sentence(error) or _('A rule of the system refused this change.'), 'account_rule')


def set_enabled(user, enabled, reason):
    """Switch an account off (`enabled` 0) or on (1). Off also ends every session of the person here, with their app
    tokens; the server then answers their phone `account_disabled`, and the phone wipes its faces and unsent work
    (DA-1), while `person_block` wipes nothing. On: an account holding a role outside `phone_admin_roles` (System
    Manager, for one) by the owner only (`owner_only`). Answers `code` (`done` or `nothing_to_do`), `user`, `enabled`.
    The sign-in service's account is not switched off: mail and files still work there; `person_block` cuts the
    person off completely. OWNER-AGENT: switch it off at the sign-in service here too, if wanted."""
    from erpnext_drive_integrations.custom_hr import access
    presence.guard('approve')
    actor = require_admin()
    user = _target(user, actor)
    reason = _reason(reason)
    if str(enabled) not in ('0', '1', 'True', 'False', 'true', 'false'):
        _refuse(_('Say on or off.'), 'action_invalid')
    enabled = str(enabled) in ('1', 'True', 'true')
    doc = frappe.get_doc('User', user)
    if bool(doc.enabled) == enabled:
        return {'code': 'nothing_to_do', 'user': user, 'enabled': enabled}
    # P242 (owner's review, 1): switching an account back on gives back every role it holds, so an account holding a
    # role the admin may not give on the phone (System Manager, at least) is switched on by the owner only.
    beyond = sorted(_beyond(doc))
    if enabled and beyond and not access.is_owner(actor):
        _refuse(_('This account holds roles that only the owner gives ({0}). Only the owner can do this. It touches the '
                  'owner\'s account or rights only the owner gives.').format(', '.join(beyond)), 'owner_only',
                frappe.PermissionError)
    with _owner_changes(user, not enabled, ADMIN_ROLE in {r.role for r in doc.get('roles') or []}):
        doc.enabled = int(enabled)
        _save_account(doc)
    if enabled:
        _no_new_rights(doc, actor)
    if not enabled:
        presence.end_all_sessions(user)
    record(actor, f'{user}: account {"on" if enabled else "off"}', reason)
    return {'code': 'done', 'user': user, 'enabled': enabled}


# ---------- admin settings (need 9) ----------

def _numbers(spec):
    return f"{spec['low']} to {spec['high']}"


def pages():
    """Each settings page the phone reads and changes: (doctype, [(key, label, default, range)], owner-only keys).
    Only plain keys; the tables (modules by role, Cockpit figures) stay on the Desk.
    OWNER-AGENT: add or drop a page here (the integration pages hold service addresses and stay on the Desk)."""
    from erpnext_drive_integrations.custom_hr import app_settings, approval_rules, exception_rules, face_settings
    from erpnext_drive_integrations.notifications import mail_rules, rules as notice_rules
    from erpnext_drive_integrations.phone_app import crash_rules, signup_rules
    timing = notice_rules.DEFAULT
    day = 'a time of day such as 07:00; the day is 5 to 24 hours long'
    notices = [('day_start', 'Start of the day for reminders', str(timing.day_start), day),
               ('day_end', 'End of the day for reminders', str(timing.day_end), day),
               ('notice_mail', 'Mail an unread notice once', int(timing.notice_mail), '1 or 0')]
    notices += [(k, k.replace('_', ' ').capitalize(), getattr(timing, k), f'{low} to {high}')
                for k, (low, high) in notice_rules.LIMITS.items()]
    notices += [(k, k.replace('_', ' ').capitalize(), d, f'{low} to {high}') for k, (d, low, high) in mail_rules.LIMITS.items()]
    found = {
        'app': (app_settings.DOCTYPE, [(s.key, s.label, s.default, s.range_text()) for s in app_settings.SETTINGS],
                app_settings.OWNER_ONLY),
        'face': (face_settings.DOCTYPE, [(s.key, s.label, s.default, f'{s.low} to {s.high}')
                                         for s in face_settings.SETTINGS], face_settings.OWNER_ONLY),
        'signup': (signup_rules.SETTINGS_DOCTYPE, [(s['key'], s['label'], s['default'], _numbers(s))
                                                   for s in signup_rules.SETTINGS], signup_rules.OWNER_ONLY),
        'approvals': (approval_rules.SETTINGS_DOCTYPE, [(approval_rules.field(k), label, d,
                                                         ', '.join(approval_rules.APPROVERS))
                                                        for k, label, d in approval_rules.ITEMS], ()),
        'exceptions': (exception_rules.SETTINGS_DOCTYPE, [(s['key'], s['label'], s['default'], s['range'])
                                                          for s in exception_rules.SETTINGS], ()),
        'crash': (crash_rules.SETTINGS_DOCTYPE, [(s['key'], s['label'], s['default'], _numbers(s))
                                                 for s in crash_rules.SETTINGS], ()),
        'notifications': ('Notification Service Settings', notices, ()),
    }
    # Who reviews and when, changed from the phone by the owner only until the owner decides otherwise (on the Desk
    # the admin still changes them). OWNER-AGENT: drop a key here to let the admin change it on the phone.
    for name, keys in PHONE_OWNER_ONLY.items():
        doctype, items, owner_only = found[name]
        found[name] = (doctype, items, tuple(owner_only) + keys)
    return found


PHONE_OWNER_ONLY = {'exceptions': ('no_location_review_count', 'reminder_days'),
                    'approvals': ('away_check_in_approver',)}


def _plain(value):
    if value is None or isinstance(value, (str, int, float)):
        return value
    return list(value) if isinstance(value, (list, tuple)) else str(value)


def settings(page=None):
    """Every documented key of each page (or one `page`): `key`, `label`, `value` (as stored; null or empty: the
    default applies), `default`, `range`, `owner_only`, `may_change`. Also `owner` (the caller is the owner)."""
    require_admin()
    return read_settings(page)


def read_settings(page=None):
    """`settings` without its check of who asks (P364, as `read_users`)."""
    from erpnext_drive_integrations.custom_hr import access
    found = pages()
    if page is not None and page not in found:
        _refuse(_('There is no such settings page.'), 'page_unknown')
    owner = bool(access.is_owner())
    out = []
    for name, (doctype, items, owner_only) in found.items():
        if page is not None and name != page:
            continue
        try:
            stored = frappe.db.get_singles_dict(doctype, cast=False) or {}
        except Exception:  # noqa: BLE001 - a page whose module is not installed here
            continue
        out.append({'page': name, 'items': [
            {'key': key, 'label': label, 'value': _plain(stored.get(key)), 'default': _plain(default), 'range': span,
             'owner_only': key in owner_only, 'may_change': owner or key not in owner_only}
            for key, label, default, span in items]})
    return {'pages': out, 'owner': owner}


def as_text(value):
    """A stored value as the phone shows it and sends it back as `before`: nothing empty, a list one item per line, a
    yes/no 1 or 0, a whole number without decimals."""
    value = _plain(value)
    if value is None:
        return ''
    if isinstance(value, list):
        return '\n'.join('' if v is None else str(v) for v in value)
    if isinstance(value, bool):
        return '1' if value else '0'
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return str(value).strip()


def known_setting(page, key):
    """(doctype, label, default, range, owner only) of one documented key; an unknown page or key is refused."""
    found = pages()
    if page not in found:
        _refuse(_('There is no such settings page.'), 'page_unknown')
    doctype, items, owner_only = found[page]
    for name, label, default, span in items:
        if name == key:
            return doctype, label, default, span, key in owner_only
    _refuse(_('This setting cannot be changed on the phone.'), 'setting_unknown')


def sent_value(value):
    """A value as sent, ready for the page: a list one item per line; anything but plain text or a number refused."""
    if isinstance(value, (list, tuple)):
        return '\n'.join(str(v) for v in value)
    if value is not None and not isinstance(value, (str, int, float)):
        _refuse(_('This value cannot be read.'), 'setting_invalid')
    return value


def refuse_changed():
    """One sentence wherever a setting changed since it was read, the one the app shows too (owner, 22 December 2026)."""
    _refuse(_('It was changed by someone else since you opened it, so nothing was saved. Open it again and decide again.'),
            'stale_decision')


def nothing_held(page, key, doc):
    """Refuse the change of `key` while another security setting of the same page (`doc`, as stored) differs from the
    newest settings version, that is, was written around the page. A save records the whole page as the new version, so
    the owner's confirmation of one shown setting would make the other official unseen. The Desk page, which shows
    every setting, is where the owner confirms or restores it. Only `app` and `face` have a version."""
    from erpnext_drive_integrations.custom_hr import app_settings, face_settings
    if page not in ('app', 'face'):
        return
    others = [other for other in app_settings.written_around(page, doc.get) if other != key]
    if others:
        label = (app_settings if page == 'app' else face_settings).BY_KEY[others[0]].label
        _refuse(_('{0}: this security setting was changed outside its page, so nothing was saved. The owner must confirm '
                  'or restore it on the settings page of the ERP first.').format(label), 'setting_invalid')


def change_setting(page, key, value, reason, before=None, note=''):
    """Change one key of one page, through the page's own checks. `before`: the value the phone read (as text); when
    sent and the stored value differs, `stale_decision` (Opus review of #362, 3: a kept change resent later never
    overwrites a newer one). `note`: for the Activity Log (P364). Answers `code` `done`, `page`, `key`, `value` (as now
    stored)."""
    from erpnext_drive_integrations.custom_hr import access
    presence.guard('approve')
    actor = require_admin()
    reason = _reason(reason)
    doctype, _label, _default, _span, owner_only = known_setting(page, key)
    if owner_only and not access.is_owner():
        _refuse(_('This is a security setting: only the owner can change it.'), 'owner_only', frappe.PermissionError)
    value = sent_value(value)
    doc = frappe.get_single(doctype)
    if before is not None:
        # Recheck of #362, 2: read under a row lock, so the compare and the save below are one step against another
        # admin changing the same key at the same moment.
        # A lock wait that ran out or a deadlock on this read is another admin's change at the same moment too.
        try:
            rows = frappe.db.sql('select value from tabSingles where doctype=%s and field=%s for update', (doctype, key))
        except _changed_meanwhile():
            refuse_changed()
        stored = rows[0][0] if rows else None
        if as_text(stored) != str(before).strip():
            refuse_changed()
    nothing_held(page, key, doc)
    before = _plain(doc.get(key))
    doc.set(key, value)
    try:
        doc.save()
    except _changed_meanwhile():
        # Follow-up on #362: another save of this page, or a lock held by one, at the same moment; never `setting_invalid`.
        refuse_changed()
    except frappe.PermissionError as error:  # owner-only keys were refused above, by name
        _refuse(str(error) or _('Not allowed.'), 'not_allowed', frappe.PermissionError)
    except frappe.ValidationError as error:
        _refuse(str(error), 'setting_invalid')
    after = _plain(doc.get(key))
    record(actor, f'setting {page}.{key}: {before} -> {after}', reason, note)
    return {'code': 'done', 'page': page, 'key': key, 'value': after}


# ---------- site setup (need 10) ----------

ON = ('1', '1.0', 'true', 'yes')
OFF = ('0', '0.0', 'false', 'no')


def _flag(value, default=None):
    """A yes/no as sent: true, 1, "1", "true", "yes" are on; false, 0, "0", "false", "no" off; None is [default]
    (None: unchanged). Anything else is refused `action_invalid` (owner's review of P242, 4: "yes" was read as off)."""
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    text = str(value).strip().lower()
    if text in ON:
        return 1
    if text in OFF:
        return 0
    _refuse(_('A yes or no could not be read: send true or false.'), 'action_invalid')


def _switch(doc, key, value):
    """A site's yes/no, only when a value was sent (None leaves it as it is)."""
    flag = _flag(value)
    if flag is not None:
        doc.set(key, flag)


def _changed_meanwhile():
    """Frappe's "another save landed first" (`TimestampMismatchError`) and the database's lock errors (a deadlock, a
    lock wait that ran out): someone changed the same record at the same moment. Looked up when needed, so a test's
    small fake Frappe without them still works (as request_log._busy)."""
    return tuple(error for error in (getattr(frappe, 'TimestampMismatchError', None), getattr(frappe, 'QueryDeadlockError', None),
                                     getattr(frappe, 'QueryTimeoutError', None)) if error)


def write_site(p, phone=False):
    """Make or change a site from `save_site`'s payload `p` (the phone's and the computer's path). A change carries the
    site's `modified` as it was read (always from the key phone; from a computer when sent): the members and assets
    are replaced whole, so a change made since is never overwritten (`stale_decision`; Opus review of #362, 1). A
    member row keeps its `enabled` (default on), and the site its own `enabled` unless sent (review 2). Settings a
    client does not send are left alone (P172: `self_photo_optional` is gone and ignored; `poor_gps_site`, owner,
    2 December 2026)."""
    doc = frappe.get_doc('Field Site', p['name']) if p.get('name') else frappe.new_doc('Field Site')
    if p.get('name') and (phone or 'modified' in p) and not presence.same_value(p.get('modified'), doc.get('modified'), moment=True):
        _refuse(_('This site was changed since you opened it. Open it again and save again.'), 'stale_decision')
    for f in ('site_name', 'company', 'project', 'day_shift', 'night_shift', 'latitude', 'longitude', 'radius_m',
              'maximum_accuracy_m'):
        doc.set(f, p.get(f))
    if 'engineer_verification' in p:
        _switch(doc, 'engineer_verification', p.get('engineer_verification'))
    if 'team_photo_required' in p:
        _switch(doc, 'team_photo_required', p.get('team_photo_required'))
    if 'poor_gps_site' in p:  # owner, 2 December 2026
        _switch(doc, 'poor_gps_site', p.get('poor_gps_site'))
    if 'enabled' in p:
        _switch(doc, 'enabled', p.get('enabled'))
    if doc.is_new() and doc.get('enabled') is None:
        doc.set('enabled', 1)
    doc.set('members', [])
    doc.set('assets', [])
    for row in p.get('members', []):
        doc.append('members', dict(user=row['user'], team_role=row['team_role'], enabled=_flag(row.get('enabled'), 1),
                                   verifier=row.get('verifier'), department=row.get('department')))
    for asset in p.get('assets', []):
        doc.append('assets', dict(asset=asset))
    try:
        doc.save(ignore_permissions=True)
    except _changed_meanwhile():
        # Recheck of #362, 3: another save landed between the check above and this one.
        _refuse(_('This site was changed since you opened it. Open it again and save again.'), 'stale_decision')
    return {'name': doc.name}


def site_change(what, reason, work):
    """`save_site` or `create_shifts` from the key phone: the approval rules, then the call's own work, recorded."""
    presence.guard('approve')
    actor = require_admin()
    reason = _reason(reason)
    result = work()
    record(actor, f'{what} {(result or {}).get("name") or ""}'.strip(), reason)
    return result

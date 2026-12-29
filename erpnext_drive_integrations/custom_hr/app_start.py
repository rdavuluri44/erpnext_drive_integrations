"""What `bootstrap` adds for the phone app's start (P141, P142, P143; owner, 1 December 2026).

* `settings` and `settings_version` (P141): the app's operational settings and the face numbers, one flat object, and
  the number of the settings version in force (app_settings).
* `employee_name`, `roles` (as frappe.get_roles) and the role word for showing a person's name with what they are,
  "Name (Supervisor)": `role_word` (the first that applies) and `role_words` (all that apply), in this order: Admin
  (System Manager), HR Head (HR Manager), HR Exec (HR User), Project Manager (a site's approver), Engineer (a site's
  verifier), Supervisor (a site's supervisor). The words are the organisation's own (owner, 1 December 2026); none
  applies: both are empty and the app shows the name alone.
* `latest_app_version` (P142): the release the download page really offers (app_release.current_release: marked
  current, its file there and matching its SHA-256); left out when it offers none. `app_download_url` (P143): the
  download page's address (the page opens without signing in, for a person who has no key yet).
* `has_mailbox`, `mailboxes` and `office_mailbox` (M3): mailboxes are shared in the present setup (owner, 26 November
  2026: no personal mailbox), so `mailboxes` lists every mailbox the person reaches on the mail server: the account
  they sign in as (which may be a shared one) and every group account it belongs to (mail_reach). `has_mailbox` is
  true when there is at least one; `office_mailbox` is the first, kept for the shape M3 asked for ("the mailbox
  address"). The app offers Mail only to people who reach one, and lists every mailbox its own JMAP session gives.
* `chat_name` (CH-T2, 10 December 2026): the person's chat name (the User field chat_rooms adds), or null when they have
  none: the app opens Chat only with one, and takes chat off the phone when it is null (P392). Left out when the site has
  no such field (no chat): the app then knows nothing about the name and removes nothing.
* `access_number` (P396): one number for what the person may do now (access_number.py); the app compares it later.
* `decides_mailboxes` (P398): whether the screen for mailboxes is for this person (mailbox_access.for_start).
* `chooses_heads` (P398): whether the person has the page "Heads and administrators" (installed.py).
"""
from erpnext_drive_integrations.custom_hr import app_settings, mail_reach

WORDS = (('admin', 'Admin'), ('hr_head', 'HR Head'), ('hr_exec', 'HR Exec'), ('project_manager', 'Project Manager'),
         ('engineer', 'Engineer'), ('supervisor', 'Supervisor'))
DOWNLOAD_PATH = '/app-download'
CHAT_NAME_FIELD = 'custom_chat_name'  # chat_rooms.sync's User field (not imported: a site without chat still starts)


def chat_name(user):
    """The answer's `chat_name`, or nothing at all on a site without the field: null means "has none", never "not known"."""
    import frappe
    if not frappe.db.has_column('User', CHAT_NAME_FIELD):
        return {}
    return {'chat_name': frappe.db.get_value('User', user, CHAT_NAME_FIELD) or None}


def role_words(roles, admin=False, approver=False, engineer=False, supervisor=False):
    """The organisation's words for what a person is, most senior first."""
    roles = set(roles or ())
    holds = {'admin': admin or 'System Manager' in roles, 'hr_head': 'HR Manager' in roles,
             'hr_exec': 'HR User' in roles and 'HR Manager' not in roles, 'project_manager': approver,
             'engineer': engineer, 'supervisor': supervisor}
    return [word for key, word in WORDS if holds[key]]


def extras(user, employee=None, approver=False, engineer=False, supervisor=False):
    import frappe
    from frappe.utils import get_url
    from erpnext_drive_integrations.custom_hr import access_number, app_grants, app_release, installed, mailbox_access, personal_window
    from erpnext_drive_integrations.custom_hr.access import is_manager
    from erpnext_drive_integrations.file_links import mail_sending
    roles = sorted(set(frappe.get_roles(user)))
    words = role_words(roles, is_manager(user), approver, engineer, supervisor)
    name = (frappe.db.get_value('Employee', employee, 'employee_name') if employee else None) or \
        frappe.db.get_value('User', user, 'full_name') or user
    boxes = mail_reach.mailboxes_for(user)
    out = {**app_settings.for_phone(user), 'employee_name': name, 'roles': roles,
           'role_word': words[0] if words else None, 'role_words': words,
           'app_download_url': get_url(DOWNLOAD_PATH), 'has_mailbox': bool(boxes), 'mailboxes': boxes,
           'office_mailbox': boxes[0] if boxes else None,
           # Owner, 5 December 2026: what the admin gave this person's app beyond their roles' modules.
           'granted': app_grants.granted(user), **chat_name(user),
           # Owner, 27 December 2026: whether the app shows the questions about one personal record.
           'answers_personal_records': personal_window.may_answer(user),
           'access_number': access_number.for_start(user),
           'decides_mailboxes': mailbox_access.for_start(user),
           'chooses_heads': installed.chooses_heads(user),
           # P182 (29 December 2026): the limits of files in a mail; None while they are not on.
           'mail_files': mail_sending.for_start()}
    release = app_release.current_release()
    if release:
        out['latest_app_version'] = release['version']
        # REL-7 (owner, 6 December 2026): the app checks the file it downloads for its self-update against this.
        out['latest_app_sha256'] = release['sha256']
    return out

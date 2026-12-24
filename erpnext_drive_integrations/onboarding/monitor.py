"""Email health alert (MD, 2026-11-08; P261, 15 December 2026). Runs hourly on production.

Why: If ERPNext mail stops working, every System Manager gets a bell notification (which also reaches their phone
through the existing push), and the admin alert inbox (`/admin-alerts`, the Admin board) gets one open alert that
resolves itself when mail works again. The bell repeats at most once per `bell_repeat_hours`. Silent on the test
copy, where mail is off on purpose.

P261 (15 December 2026): production sent no mail for about a month and nobody acted on it; mail can stop in
ways the first checks did not see. Besides the sender's own health check, the error log and failed mails, the check
now also reports:
- sending switched off: Frappe's "suspend sending" (the default `suspend_email_queue`, set from the Email Queue list)
  or `mute_emails` in the site config;
- mail still "Not Sent" longer than `stuck_after_minutes` (mail waiting for a later send time does not count).

The two numbers are operational choices: the Single doctype **Mail Check Settings** (System Manager), each with a
default and a range here, checked when saved; a stored value out of range falls back to its default.

`sender_problem()` is also the release check (`operations/release_checks.outgoing_mail`, `tools/check_erp_mail.py`):
after a release every ERP role must reach the outgoing mail server.
"""
import frappe
from frappe.utils import add_to_date, now_datetime

DOCTYPE = "Mail Check Settings"
WINDOW_MINUTES = 70
DEDUPE_KEY = "onboarding:mail-alert"
MAIL_ERROR_PATTERNS = ["%[Mail]%", "%send_email%", "Unable to send%"]
INBOX_SOURCE, INBOX_KEY = "erp-mail", "outgoing"
TITLE = "Email problem on erp.example.com: emails may not be going out"

# key: (default, lowest, highest, what it is)
SETTINGS = {
    "stuck_after_minutes": (60, 15, 1440, "Mail still waiting to be sent (Not Sent) for longer than this many minutes "
                                          "is reported, in minutes."),
    "bell_repeat_hours": (6, 1, 24, "While mail keeps failing, the bell notification is repeated at most once per "
                                    "this many hours. The alert inbox keeps one open alert meanwhile."),
}


class SettingError(ValueError):
    """A value the settings screen refuses; `code` is the refusal code listed in the guide."""

    def __init__(self, message, code="mail_check_setting_out_of_range"):
        super().__init__(message)
        self.code = code


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def check(values):
    """Refuse a value that is not a whole number within its range (the save of the settings screen)."""
    for key, (_default, low, high, _what) in SETTINGS.items():
        if key not in values or values[key] in (None, ""):
            continue
        number = _number(values[key])
        if number is None:
            raise SettingError(f"{key} must be a whole number from {low} to {high}.", "mail_check_setting_not_a_number")
        if not low <= number <= high:
            raise SettingError(f"{key} must be from {low} to {high}; {number} is outside.")


def clean(values):
    """The settings in force: each stored value when it is a whole number in range, otherwise its default."""
    out = {}
    for key, (default, low, high, _what) in SETTINGS.items():
        number = _number((values or {}).get(key))
        out[key] = number if number is not None and low <= number <= high else default
    return out


def settings():
    """The settings in force on this site (defaults when the screen was never saved or before migrate)."""
    try:
        stored = frappe.db.get_singles_dict(DOCTYPE) or {}
    except Exception:  # the doctype is not installed yet
        stored = {}
    return clean(stored)


def sender_problem():
    """Check noreply's saved TLS SMTP session without sending message DATA."""
    session = None
    try:
        name = frappe.db.get_value('Email Account', {'email_id': 'noreply@example.com', 'enable_outgoing': 1}, 'name')
        if not name:
            return 'The noreply SMTP sender is not enabled.'
        session = frappe.get_doc('Email Account', name).get_smtp_server().session
        if session.noop()[0] != 250:
            return 'The noreply SMTP service did not accept its health check.'
        return None
    except Exception as exc:
        return 'The noreply SMTP service does not answer: ' + type(exc).__name__
    finally:
        if session is not None:
            try:
                session.quit()
            except Exception:
                pass


def sending_switched_off():
    """Why Frappe sends no mail at all on this site, or None: sending suspended, or mail muted in the site config."""
    try:
        suspended = str(frappe.db.get_default("suspend_email_queue") or "0").strip() not in ("", "0")
    except Exception:
        suspended = False
    if suspended:
        return "Sending is suspended (Email Queue: Resume Sending); mail is queued but not sent."
    if frappe.conf.get("mute_emails"):
        return "Mail is muted in the site config (mute_emails); nothing is sent."
    return None


def stuck_count(minutes):
    """Mail still "Not Sent" created more than `minutes` ago, not waiting for a later send time."""
    cutoff = add_to_date(now_datetime(), minutes=-minutes)
    rows = frappe.db.sql(
        "select count(*) from `tabEmail Queue` where status = 'Not Sent' and creation < %(cutoff)s "
        "and (send_after is null or send_after < %(cutoff)s)", {"cutoff": cutoff})
    return int(rows[0][0]) if rows else 0


def find_problems(values=None):
    values = values or settings()
    since = add_to_date(now_datetime(), minutes=-WINDOW_MINUTES)
    problems = []
    cloud = sender_problem()
    if cloud:
        problems.append(cloud)
    off = sending_switched_off()
    if off:
        problems.append(off)
    errors = frappe.get_all("Error Log", filters={"creation": [">", since]},
                            or_filters=[["method", "like", p] for p in MAIL_ERROR_PATTERNS], pluck="method")
    if errors:
        problems.append(f"{len(errors)} email error(s) in the last hour, e.g. {errors[0][:90]}")
    failed = frappe.db.count("Email Queue", {"status": "Error", "modified": [">", since]})
    if failed:
        problems.append(f"{failed} email(s) failed to send in the last hour")
    minutes = values["stuck_after_minutes"]
    stuck = stuck_count(minutes)
    if stuck:
        problems.append(f"{stuck} email(s) still not sent after {minutes} minutes")
    return problems


def tell_inbox(problems):
    """One alert in the admin inbox, open while there are problems and resolved when there are none. The inbox mails
    the admin when a critical alert opens (through this same mail, so the bell and the inbox page are the sure way)."""
    try:
        from erpnext_drive_integrations.admin_alerts import api as inbox
        if not inbox.enabled():
            return
        detail = "\n".join(problems) + "\n\nChecked by erpnext_drive_integrations.onboarding.monitor (hourly)." \
            if problems else ""
        inbox.upsert(INBOX_SOURCE, {"key": INBOX_KEY, "severity": "critical", "state": "open" if problems else "resolved",
                                    "title": TITLE, "detail": detail[:2000], "host": "", "link": "/app/email-queue"})
    except Exception as error:  # noqa: BLE001 - the bell must still go out
        frappe.log_error(title="Mail check: the admin inbox could not be told", message=type(error).__name__)


def check_mail():
    if frappe.conf.get("onboarding_test_copy") or frappe.conf.get("cloud_test_copy"):
        return
    values = settings()
    problems = find_problems(values)
    tell_inbox(problems)
    if not problems or frappe.cache.get_value(DEDUPE_KEY):
        frappe.db.commit()
        return
    frappe.cache.set_value(DEDUPE_KEY, 1, expires_in_sec=values["bell_repeat_hours"] * 3600)
    admins = frappe.get_all("Has Role", filters={"role": "System Manager", "parenttype": "User"}, pluck="parent", distinct=True)
    admins = [u for u in admins if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")]
    body = "<br>".join(frappe.utils.escape_html(p) for p in problems)
    for user in admins:
        frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert",
                        "subject": TITLE,
                        "email_content": body + "<br><br>Checked by erpnext_drive_integrations.onboarding.monitor (hourly)."}).insert(ignore_permissions=True)
    frappe.db.commit()

"""One installed Frappe app, independent feature hook fragments."""
from importlib import import_module
import frappe

app_name = "erpnext_drive_integrations"
app_title = "ERPNext_drive_integrations"
app_publisher = "Integration Maintainers"
app_description = "Modular portal, SSO, field, onboarding and Drive integrations"
app_email = "maintainers@example.com"
app_license = "AGPL-3.0-or-later; see LICENSES.md"
required_apps = ["erpnext", "hrms"]

_list_hooks = ["before_request", "after_request", "on_login", "on_session_creation",
               "on_logout", "before_job", "after_job", "app_include_js", "web_include_js", "auth_hooks",
               "before_install", "after_install", "before_migrate", "after_migrate", "admin_record_window",
               "admin_record_told", "person_locked", "form_copy_left_out", "file_link_outsiders", "page_renderer", "ignore_links_on_delete"]
_dict_hooks = ["override_whitelisted_methods", "permission_query_conditions", "has_permission", "doctype_js",
               "extend_doctype_class"]
for _key in _list_hooks:
    globals()[_key] = []
for _key in _dict_hooks:
    globals()[_key] = {}
doc_events, scheduler_events, website_route_rules, fixtures = {}, {}, [], []
_configured = frappe.conf.get("cloud_features") or {}

def _values(value):
    return list(value) if isinstance(value, (tuple, list)) else [value]

# Features that are off unless cloud_features switches them on (true): our own link page (P182) and the company
# Telegram bot for outsiders (P178).
_OFF_UNLESS_ON = ("file_links", "outside_chat")

def _feature_enabled(name, configured):
    """cloud_features switch for one feature; `custom_hr` was called `field` before, and that key still counts.
    A feature in `_OFF_UNLESS_ON` loads only when its switch is true. What closes the ERP to people from outside (P414) has no switch."""
    if name == "outside_access":
        return True
    if name in _OFF_UNLESS_ON:
        return configured.get(name) is True
    return configured.get(name, configured.get("field", True) if name == "custom_hr" else True) is not False

# The pay privacy hooks (owner, decisions 13 and 26) and the device and presence rules (P172) load always, whatever
# features are switched off.
# Personal records (owner, 27 December 2026) before pay: its migrate step makes the levels and the owner's role first.
_ALWAYS = {"personal": "erpnext_drive_integrations.custom_hr.personal_hooks",
           "pay": "erpnext_drive_integrations.custom_hr.pay_hooks",
           "presence": "erpnext_drive_integrations.custom_hr.presence_hooks",
           "api_keys": "erpnext_drive_integrations.custom_hr.api_key_hooks",      # P198
           # P398: what administrators do is written down, and the logs stay as they are.
           "admin_record": "erpnext_drive_integrations.admin_record.hooks",
           # P398: the owner and the administrators. Last of these: its check of the caller runs after every hook that signs
           # one in (the phone app's token, the send-only token of presence_hooks).
           "owner": "erpnext_drive_integrations.custom_hr.owner_hooks"}
for _feature in ("portal", "custom_hr", "onboarding", "purchase_dates", "drive_store", "chat_rooms", "mobile_push", "notifications", "team_tasks", "admin_alerts", "form_copy", "day_closing", "thinclient_sessions", "phone_app", "file_links", "file_archive", "outside_chat", "support_help", "fault_logs", "error_reports", "personal", "pay", "presence", "api_keys", "admin_record", "owner", "outside_access"):
    if _feature not in _ALWAYS and not _feature_enabled(_feature, _configured):
        continue
    _fragment = import_module(_ALWAYS.get(_feature) or f"erpnext_drive_integrations.{_feature}.hooks")
    for _key in _list_hooks:
        if hasattr(_fragment, _key):
            globals()[_key].extend(_values(getattr(_fragment, _key)))
    for _key in _dict_hooks:
        globals()[_key].update(getattr(_fragment, _key, {}))
    for _doctype, _events in getattr(_fragment, "doc_events", {}).items():
        for _event, _handlers in _events.items():
            doc_events.setdefault(_doctype, {}).setdefault(_event, []).extend(_values(_handlers))
    for _frequency, _handlers in getattr(_fragment, "scheduler_events", {}).items():
        if _frequency == "cron":
            for _expression, _methods in _handlers.items():
                scheduler_events.setdefault("cron", {}).setdefault(_expression, []).extend(_methods)
        else:
            scheduler_events.setdefault(_frequency, []).extend(_values(_handlers))
    website_route_rules.extend(getattr(_fragment, "website_route_rules", []))
    fixtures.extend(getattr(_fragment, "fixtures", []))

# Nobody types a name into an account; a new one gets HR's name or the mail address (P198). The stored name of an account that exists stays.
_names = "erpnext_drive_integrations.custom_hr.account_names."
doc_events["User"]["validate"].append(_names + "guard")
doc_events.setdefault("Employee", {}).setdefault("on_update", []).append(_names + "follow")

# Who made a record is put back before any other check of a save looks at it (custom_hr/record_maker.py).
_maker = "erpnext_drive_integrations.custom_hr.record_maker.keep"
for _handlers in doc_events["*"].values():
    _handlers.sort(key=lambda each: each != _maker)

# P398: the record of what administrators do comes first after an answer, so a failure in another hook does not take the line
# away; and last of the hooks that sign somebody in or refuse them, so it knows who begins what.
_record = "erpnext_drive_integrations.admin_record.service."
after_request.remove(_record + "after_request")
after_request.insert(0, _record + "after_request")
auth_hooks.append(_record + "before_request")
# P398: before anything of ours can fail, Frappe's logs learn which fields of a request they may not keep. It refuses nothing and changes no answer.
before_request.insert(0, "erpnext_drive_integrations.custom_hr.ownership.quiet_logs")

# P150: old crash reports are deleted on time even while the phone_app feature is switched off.
scheduler_events.setdefault("daily", []).append("erpnext_drive_integrations.phone_app.crash.clean_up")
# P198: the fault reports of our PCs, also while the feature is switched off.
scheduler_events["daily"].append("erpnext_drive_integrations.fault_logs.service.clean_up")
scheduler_events["daily"].append("erpnext_drive_integrations.error_reports.service.clean_up")
# The private copies of unsaved forms: nobody through Frappe's own ways, and what deletes them runs also while the switch is off.
_copies = "erpnext_drive_integrations.form_copy.service."
scheduler_events["daily"].append(_copies + "clean_up")
person_locked.append(_copies + "forget")
for _doctype, _events in (("User", ("on_update", "after_delete", "after_rename")), ("Employee", ("on_update",))):
    for _event in _events:
        doc_events.setdefault(_doctype, {}).setdefault(_event, []).append(_copies + "account_changed")
has_permission["Unsaved Form"] = [_copies + "nobody"]
permission_query_conditions["Unsaved Form"] = [_copies + "no_row"]
# P331: reports from phones are deleted after 14 days (and their screens while the owner has them off), even while the
# phone_app feature is switched off. Uploads and reader calls do the same themselves.
scheduler_events["daily"].append("erpnext_drive_integrations.phone_app.test_reports.clean_up")
# P198: which Windows PCs get no updates, whatever features are switched off.
scheduler_events["daily"].append("erpnext_drive_integrations.desktop_updates.pcs.daily")
# P331: only an owner gives or takes the report reader role or changes its keys, whatever features are switched off.
doc_events.setdefault("User", {}).setdefault("validate", []).append(
    "erpnext_drive_integrations.phone_app.test_reports.guard_reader_account")
for _event in ("before_insert", "on_trash"):
    doc_events.setdefault("Has Role", {}).setdefault(_event, []).append(
        "erpnext_drive_integrations.phone_app.test_reports.guard_reader_role_row")
# P331: the report reader account never gets an interactive session (API key or bench only): refused at sign-in,
# before the session is made, and again when one is made.
on_login.append("erpnext_drive_integrations.phone_app.test_reports.refuse_reader_session")
on_session_creation.append("erpnext_drive_integrations.phone_app.test_reports.refuse_reader_session")
# P82: sign-up requests that waited too long expire every 5 minutes and their face photo is deleted, even while the
# phone_app feature is switched off; enrolments of approved phones are found by the same job.
scheduler_events.setdefault("cron", {}).setdefault("*/5 * * * *", []).append(
    "erpnext_drive_integrations.phone_app.signup.sweep")
# P82: a sign-up request's face photo is opened only through the sign-up's own call, never as a file.
# P217 (S10, B2): a queued face capture's photo likewise, only through `face_queue_photo`. Both rules, beside any a
# feature's hooks named for File (a list: Frappe 16 asks each, and any falsy answer, None included, refuses; these
# answer False for their own photos and True, "not refused here", for every other file).
has_permission["File"] = _values(has_permission.get("File", [])) + [
    "erpnext_drive_integrations.phone_app.signup.file_permission",
    "erpnext_drive_integrations.custom_hr.face_queue.file_permission"]
# Personal records (27 December 2026): these rules stand beside any other of the same record type, never in its place.
from erpnext_drive_integrations.custom_hr import personal_hooks as _personal  # noqa: E402
for _joined, _rules in ((permission_query_conditions, _personal.joined_query_conditions), (has_permission, _personal.joined_has_permission)):
    for _doctype, _rule in _rules.items():
        _joined[_doctype] = _values(_joined.get(_doctype, [])) + [_rule]

# P118: the approval routes of leave, expense claims and shift requests, whatever features are switched off; each does nothing
# while its route is off.
from erpnext_drive_integrations.custom_hr import approval_route_hooks as _routes  # noqa: E402
for _doctype, _events in _routes.doc_events.items():
    for _event, _handler in _events.items():
        doc_events.setdefault(_doctype, {}).setdefault(_event, []).append(_handler)
scheduler_events.setdefault("hourly", []).append(_routes.hourly)
after_migrate.append(_routes.after_migrate)
for _doctype, _mixin in _routes.extend_doctype_class.items():
    extend_doctype_class[_doctype] = _values(extend_doctype_class.get(_doctype, [])) + [_mixin]

boot_session = "erpnext_drive_integrations.bootstrap.boot_session"
app_include_js.append("/assets/erpnext_drive_integrations/ai-door.js?v=20270101")   # P187, whatever features are switched off
# Optional one-time compatibility aliases are supplied privately by the operator.
# They preserve old callers without keeping extra apps or old identifiers in source.
override_whitelisted_methods.update(frappe.conf.get("cloud_legacy_rpc_aliases") or {})
if _configured.get("onboarding", True):
    add_to_apps_screen = [{"name": "onboarding", "title": "Onboarding", "sequence_id": 3,
                          "logo": "/assets/erpnext_drive_integrations/app-logos/onboarding.svg",
                          "route": "/desk/onboarding/vendor-onboarding"}]

after_install.append("erpnext_drive_integrations.bootstrap.configure")
after_migrate.append("erpnext_drive_integrations.bootstrap.configure")
# The site's locale (owner, 22 December 2026): once at install; the patch portal.patches.locale_defaults does it
# once at the update that brings it. Never at every migrate, so a format an admin chose is not written again.
after_install.append("erpnext_drive_integrations.portal.site_locale.install_defaults")
# Last: a setting that came with this update is stored empty, and the Desk would send its box as 0. Each gets the value
# that applies now, whatever features are switched off.
after_install.append("erpnext_drive_integrations.settings_fill.fill")
after_migrate.append("erpnext_drive_integrations.settings_fill.fill")

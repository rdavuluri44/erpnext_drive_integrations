"""Run: python test_monitor.py  (no Frappe needed; tiny fake `frappe`)."""
import datetime
import pathlib
import sys
import types
import unittest

STATE = {}


def reset(errors=(), failed=0, cloud_ok=True, test_copy=False, suspended=None, muted=False, stuck=0, singles=None,
          inbox_on=True, inbox_breaks=False):
    STATE.update(errors=list(errors), failed=failed, cloud_ok=cloud_ok, cache={}, logs=[], suspended=suspended,
                 stuck=stuck, singles=dict(singles or {}), sql=[], inbox=[], inbox_on=inbox_on,
                 inbox_breaks=inbox_breaks, expires=[], logged=[])
    frappe.conf = {"onboarding_test_copy": 1} if test_copy else {}
    if muted:
        frappe.conf["mute_emails"] = 1


def _sql(query, values=None):
    STATE["sql"].append((query, values))
    return [(STATE["stuck"],)]


frappe = types.ModuleType("frappe")
frappe.get_all = lambda doctype, **kw: STATE["errors"] if doctype == "Error Log" else ["admin@x", "off@x", "Administrator"]
frappe.db = types.SimpleNamespace(count=lambda *a, **k: STATE["failed"], commit=lambda: None,
                                  get_value=lambda dt, name, field: name != "off@x",
                                  get_default=lambda key: STATE["suspended"] if key == "suspend_email_queue" else None,
                                  get_singles_dict=lambda doctype: STATE["singles"], sql=_sql)


def _set(k, v, expires_in_sec=None):
    STATE["cache"][k] = v
    STATE["expires"].append(expires_in_sec)


frappe.cache = types.SimpleNamespace(get_value=lambda k: STATE["cache"].get(k), set_value=_set)
frappe.log_error = lambda title=None, message=None: STATE["logged"].append(title)


class Doc(dict):
    def insert(self, ignore_permissions=False):
        STATE["logs"].append(dict(self))


frappe.get_doc = lambda d: Doc(d)
utils = types.ModuleType("frappe.utils")
utils.add_to_date = lambda d, minutes=0: d + datetime.timedelta(minutes=minutes)
utils.now_datetime = datetime.datetime.now
utils.escape_html = lambda s: s.replace("<", "&lt;")
frappe.utils = utils
sys.modules.update({"frappe": frappe, "frappe.utils": utils})


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
# The admin alert inbox, as the monitor calls it (its own rules are tested in tests/admin_alerts).
inbox = types.ModuleType("erpnext_drive_integrations.admin_alerts.api")
inbox.enabled = lambda: STATE["inbox_on"]


def _upsert(source, alert):
    if STATE["inbox_breaks"]:
        raise RuntimeError("inbox down")
    STATE["inbox"].append((source, alert))


inbox.upsert = _upsert
sys.modules["erpnext_drive_integrations.admin_alerts.api"] = inbox
from erpnext_drive_integrations.onboarding import monitor  # noqa: E402
monitor.sender_problem = lambda: None if STATE["cloud_ok"] else "noreply SMTP unavailable"


class MonitorTests(unittest.TestCase):
    def test_all_healthy_no_alert(self):
        reset()
        monitor.check_mail()
        self.assertEqual(STATE["logs"], [])

    def test_smtp_down_alerts_enabled_admins_once(self):
        reset(cloud_ok=False)
        monitor.check_mail()
        self.assertEqual([l["for_user"] for l in STATE["logs"]], ["admin@x"])  # disabled + Administrator skipped
        self.assertIn("SMTP", STATE["logs"][0]["email_content"])
        monitor.check_mail()  # within 6 h: no second alert
        self.assertEqual(len(STATE["logs"]), 1)

    def test_error_log_and_failed_queue(self):
        reset(errors=["[Mail] SMTP unreachable (email.send_email)"], failed=2)
        problems = monitor.find_problems()
        self.assertEqual(len(problems), 2)
        self.assertIn("2 email(s) failed", problems[1])

    def test_sending_suspended_or_muted_is_a_problem(self):
        reset(suspended="1")
        self.assertIn("Sending is suspended", " ".join(monitor.find_problems()))
        reset(suspended="0")
        self.assertEqual(monitor.find_problems(), [])
        reset(muted=True)
        self.assertIn("mute_emails", " ".join(monitor.find_problems()))

    def test_mail_not_sent_after_the_setting_is_a_problem(self):
        reset(stuck=3)
        problems = monitor.find_problems()
        self.assertEqual(problems, ["3 email(s) still not sent after 60 minutes"])
        query, values = STATE["sql"][0]
        self.assertIn("status = 'Not Sent'", query)
        self.assertIn("send_after is null or send_after < %(cutoff)s", query)   # mail sent later on purpose: not stuck
        self.assertLess(values["cutoff"], datetime.datetime.now() - datetime.timedelta(minutes=59))
        reset(stuck=1, singles={"stuck_after_minutes": 120})
        self.assertEqual(monitor.find_problems(), ["1 email(s) still not sent after 120 minutes"])

    def test_the_inbox_gets_one_alert_opened_and_resolved(self):
        reset(cloud_ok=False)
        monitor.check_mail()
        source, alert = STATE["inbox"][0]
        self.assertEqual((source, alert["key"], alert["severity"], alert["state"]), ("erp-mail", "outgoing", "critical", "open"))
        self.assertIn("SMTP", alert["detail"])
        monitor.check_mail()                       # bell deduplicated, the inbox counts the repeat
        self.assertEqual(len(STATE["logs"]), 1)
        self.assertEqual(len(STATE["inbox"]), 2)
        STATE["cloud_ok"] = True
        monitor.check_mail()
        self.assertEqual(STATE["inbox"][-1][1]["state"], "resolved")

    def test_a_broken_inbox_does_not_stop_the_bell(self):
        reset(cloud_ok=False, inbox_breaks=True)
        monitor.check_mail()
        self.assertEqual(len(STATE["logs"]), 1)
        self.assertEqual(len(STATE["logged"]), 1)
        reset(cloud_ok=False, inbox_on=False)
        monitor.check_mail()
        self.assertEqual(STATE["inbox"], [])

    def test_the_bell_repeat_is_the_setting(self):
        reset(cloud_ok=False)
        monitor.check_mail()
        self.assertEqual(STATE["expires"], [6 * 3600])
        reset(cloud_ok=False, singles={"bell_repeat_hours": 2})
        monitor.check_mail()
        self.assertEqual(STATE["expires"], [2 * 3600])

    def test_settings_have_defaults_ranges_and_refusal_codes(self):
        self.assertEqual({k: v[:3] for k, v in monitor.SETTINGS.items()},
                         {"stuck_after_minutes": (60, 15, 1440), "bell_repeat_hours": (6, 1, 24)})
        monitor.check({"stuck_after_minutes": "90", "bell_repeat_hours": None})
        for value, code in ((14, "mail_check_setting_out_of_range"), (1441, "mail_check_setting_out_of_range"),
                            ("soon", "mail_check_setting_not_a_number"), (True, "mail_check_setting_not_a_number")):
            with self.assertRaises(monitor.SettingError) as caught:
                monitor.check({"stuck_after_minutes": value})
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(monitor.clean({"stuck_after_minutes": 5, "bell_repeat_hours": 3}),
                         {"stuck_after_minutes": 60, "bell_repeat_hours": 3})

    def test_the_settings_screen_matches_the_code(self):
        import json
        folder = pathlib.Path(__file__).resolve().parents[2] / "erpnext_drive_integrations/onboarding/doctype/mail_check_settings"
        doc = json.loads((folder / "mail_check_settings.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["issingle"], 1)
        self.assertEqual(doc["track_changes"], 1)
        self.assertEqual(doc["permissions"], [{"role": "System Manager", "read": 1, "write": 1, "create": 1}])
        fields = {f["fieldname"]: f for f in doc["fields"]}
        for key, (default, low, high, _what) in monitor.SETTINGS.items():
            self.assertEqual(fields[key]["default"], str(default))
            self.assertTrue(fields[key]["description"].startswith(f"{low} to {high}."), key)

    def test_silent_on_test_copy(self):
        reset(cloud_ok=False, test_copy=True)
        monitor.check_mail()
        self.assertEqual(STATE["logs"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

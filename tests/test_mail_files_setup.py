"""integrations/mail/mail_files.py (P17) against the fake Stalwart of `test_mail_retention`, and the filter's place in the
mail stack. What the script does with a mail was tried on the real server (docs/guides/files-in-mail.md)."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))
import test_file_mail as base  # noqa: E402

import file_mail  # noqa: E402
import mail_files  # noqa: E402
import retention  # noqa: E402

FILTER = ROOT / "integrations/mail/filter"
STACK = json.loads((ROOT / "deployment/stacks/mail.compose.json").read_text(encoding="utf-8"))


class Stalwart(base.Stalwart):
    def __init__(self):
        super().__init__()
        self.milters, self.hooks, self.made = [{"id": "m0", "port": mail_files.SCANNER_PORT}], [], 0

    def call(self, method, args, using=None):
        table = {"x:MtaMilter": self.milters, "x:WebHook": self.hooks}.get(method.split("/")[0])
        if table is None:
            return super().call(method, args, using)
        if method.endswith("/get"):
            return {"list": [{k: v for k, v in row.items() if k != "signatureKey"} for row in table]}
        table[:] = [row for row in table if row["id"] not in args.get("destroy", [])]
        for value in args.get("create", {}).values():
            self.made += 1
            table.append(dict(value, id=f"n{self.made}"))
        for ident, value in args.get("update", {}).items():
            next(row for row in table if row["id"] == ident).update(value)
        return {}


class SetUp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.hosts = self.dir / "web_never.json"
        self.hosts.write_text(json.dumps({"hosts": {"transfer": ["we.tl"], "storage": []}}))
        self.profile = {
            "tier": "test", "admin_url": "http://127.0.0.1:1", "recovery_credential": "x:y", "container": "c",
            "archive_address": "archive@example.com",
            "file_requests": {"mailbox": base.MAILBOX, "credential_file": str(self.dir / "mailbox.json"),
                              "slip_key_file": str(self.dir / "slip.key"), "reader_networks": ["198.51.100.7"]},
            "mail_files": {"erp_url": "https://erp.example.com", "site": "erp.example.com", "key_file": str(self.dir / "files.key"),
                           "line_file": str(self.dir / "files.line"), "filter_config_file": str(self.dir / "filter.json"),
                           "filter_state_file": str(self.dir / "state.json"),
                           "filter_container": "filter", "filter_address": "172.30.252.20"}}
        self.server, self.restarts = Stalwart(), []
        for module, name, value in ((retention, "client_for", lambda profile: self.server),
                                    (retention, "restart", lambda *a, **k: self.restarts.append("server")),
                                    (mail_files, "wait_taken", lambda ours: mail_files.taken(ours)),
                                    (mail_files, "restart_filter", self.filter_starts)):
            patch = mock.patch.object(module, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        retention.apply(self.profile, self.dir / "receipt.json")
        self.restarts.clear()
        self.switches, self.erp_answers = {"take_files": True, "put_links": False}, True

    def filter_starts(self, ours=None):
        """The filter reports at its start; the ERP takes it or not."""
        if ours:
            self.restarts.append("filter")
        if self.erp_answers:
            config = json.loads((self.dir / "filter.json").read_text())
            (self.dir / "state.json").write_text(json.dumps({"switches": self.switches, "at": time.time(), "counts": {"passed": 1},
                                                             "key": mail_files.key_id(config["key"])}))

    def asked(self):
        return [m["enable"]["else"] for m in self.server.milters if m["port"] == mail_files.PORT]

    def journal(self):
        return next(row for row in self.server.scripts if row["name"] == retention.SCRIPT)["contents"]

    def test_apply_once_and_nothing_the_second_time(self):
        self.assertEqual(mail_files.check(self.profile), ["the filter was never set up (run apply)"])
        self.assertTrue(mail_files.apply(self.profile))
        self.assertEqual(self.restarts, ["filter", "server"])
        self.assertFalse(mail_files.apply(self.profile))
        self.assertEqual((self.restarts, mail_files.check(self.profile)), (["filter", "server"], []))
        config = json.loads((self.dir / "filter.json").read_text())
        self.assertEqual(set(config), {"erp", "site", "key", "line"})
        self.assertIn(config["line"], self.journal())
        self.assertEqual(self.server.hooks[0]["signatureKey"]["secret"], config["key"])
        self.assertNotIn(config["key"], json.dumps(self.server.scripts))

    def test_the_archives_copy_comes_before_a_file_is_replaced_and_after_our_lines_are_gone(self):
        mail_files.apply(self.profile)
        text = self.journal()
        copy, put = text.index('redirect :copy "archive@example.com"'), text.index("replace :mime")
        self.assertLess(copy, put)
        self.assertLess(text.rindex("deleteheader"), copy)
        self.assertEqual(text.count("deleteheader"), retention.PARTS + 4)
        self.assertLess(text.index('reject "links-missing"'), copy, "an unfinished mail of ours is neither sent nor kept")
        sys.path.insert(0, str(FILTER))
        import mime_parts
        self.assertEqual(mime_parts.PARTS_MAX, retention.PARTS)

    def test_a_mail_written_to_the_archive_itself_stays_whole(self):
        """It gets no extra copy there, so the copy that arrives must still have the files; also when it goes to others as well: the
        server puts all recipients into one value, a line each."""
        mail_files.apply(self.profile)
        text = self.journal()
        line = next(row for row in text.replace('\r\n', '<>').split('\n') if row.startswith('if string :matches "${t}" ['))
        for form in ('"archive@example.com"', '"archive@example.com<>*"', '"*<>archive@example.com"', '"*<>archive@example.com<>*"',
                     '"archive+*@example.com"'):
            self.assertIn(form, line)
        self.assertTrue(line.endswith('{ set "d" "1"; set "n" ""; }'))
        self.assertLess(text.index('set "d" "1"'), text.index('redirect :copy'))
        self.assertLess(text.index('redirect :copy'), text.index('foreverypart {'))
        self.assertNotIn(line, retention.journal_script("archive@example.com", True))

    def test_the_two_tools_keep_each_others_part_in_any_order(self):
        mail_files.apply(self.profile)
        file_mail.apply(self.profile, self.hosts)
        for tool in (lambda: mail_files.check(self.profile), lambda: file_mail.check(self.profile, self.server, self.hosts),
                     lambda: retention.check(self.profile, self.server)):
            self.assertEqual(tool(), [])
        self.assertFalse(mail_files.apply(self.profile))
        text = self.journal()
        self.assertLess(text.index("include :global :optional"), text.index("replace :mime"), "the ERP's copy is whole too")
        file_mail.rollback(self.profile)
        self.assertEqual(mail_files.check(self.profile), [])
        file_mail.apply(self.profile, self.hosts)
        mail_files.rollback(self.profile)
        self.assertEqual(self.journal().strip(), retention.journal_script("archive@example.com", True).strip())
        self.assertEqual(file_mail.check(self.profile, self.server, self.hosts), [])
        self.assertEqual((len(self.server.milters), self.server.hooks), (1, []))

    def test_the_virus_scanner_is_always_asked_first(self):
        mail_files.apply(self.profile)
        self.server.milters.append(self.server.milters.pop(0))      # the scanner's hand-over was made anew
        self.assertTrue(mail_files.check(self.profile))
        mail_files.apply(self.profile)
        self.assertEqual([m["port"] for m in self.server.milters], [mail_files.SCANNER_PORT, mail_files.PORT])
        ours = self.server.milters[1]
        self.assertTrue(ours["tempFailOnError"], "without an answer nothing passes")

    def test_pass_whole_and_back(self):
        mail_files.apply(self.profile)
        mail_files.apply(self.profile, enable=False)
        self.assertEqual(self.server.milters[1]["enable"], {"match": {}, "else": "false"})
        self.assertEqual(mail_files.check(self.profile), [mail_files.WHOLE])
        mail_files.apply(self.profile, True)
        self.assertEqual((mail_files.check(self.profile), self.asked()), ([], ["true"]))

    def test_with_every_switch_off_nothing_is_asked_until_back(self):
        self.switches = {"take_files": False}
        mail_files.apply(self.profile)
        self.assertEqual((self.asked(), mail_files.check(self.profile)), (["false"], []))
        mail_files.apply(self.profile, True)
        self.assertEqual((self.asked(), mail_files.check(self.profile)), (["true"], []))
        mail_files.apply(self.profile)
        self.assertEqual(self.asked(), ["true"], "it stays as it is")

    def test_the_hand_over_begins_only_after_the_erp_took_a_report_with_this_key(self):
        self.erp_answers = False
        mail_files.apply(self.profile)      # the ERP has no key yet: prepared, and no mail waits
        self.assertEqual((self.asked(), self.restarts), (["false"], ["filter", "server"]))
        with self.assertRaisesRegex(RuntimeError, "Give the ERP the key"):
            mail_files.apply(self.profile, True)
        self.assertEqual((self.asked(), mail_files.check(self.profile)), (["false"], [mail_files.NOT_TAKEN]))
        self.erp_answers = True
        self.filter_starts()
        mail_files.apply(self.profile, True)
        self.assertEqual(self.asked(), ["true"])
        self.erp_answers = False
        (self.dir / "files.key").unlink()
        with self.assertRaises(RuntimeError):
            mail_files.apply(self.profile)
        self.assertEqual(self.asked(), ["false"], "the ERP does not know the new key")
        state = json.loads((self.dir / "state.json").read_text())
        self.assertFalse(mail_files.taken(self.profile["mail_files"]))
        (self.dir / "state.json").write_text(json.dumps(dict(state, at=time.time() - 500)))
        self.assertFalse(mail_files.taken(self.profile["mail_files"]))

    def test_no_rollback_while_mails_need_their_links(self):
        self.switches = {"put_links": True}
        mail_files.apply(self.profile)
        with self.assertRaisesRegex(ValueError, "mail_put_links is on"):
            mail_files.rollback(self.profile)
        self.assertEqual(self.asked(), ["true"])
        self.switches = {"put_links": False}
        self.filter_starts()
        mail_files.rollback(self.profile)
        self.assertEqual(self.asked(), [])

    def test_a_new_key_reaches_the_filter_and_the_report(self):
        mail_files.apply(self.profile)
        (self.dir / "files.key").unlink()
        self.assertTrue(mail_files.apply(self.profile))
        config = json.loads((self.dir / "filter.json").read_text())
        self.assertEqual([h["signatureKey"]["secret"] for h in self.server.hooks], [config["key"]])

    def test_refusals(self):
        for change in ({"erp_url": "https://erp.example.com/x"}, {"key_file": str(ROOT / "k")}, {"filter_address": "x"},
                       {"filter_container": ""}, {"filter_state_file": "x"}):
            with self.assertRaises(ValueError, msg=change):
                mail_files.apply(dict(self.profile, mail_files=dict(self.profile["mail_files"], **change)))
        self.assertEqual(self.server.hooks, [])


class Stack(unittest.TestCase):
    def test_the_filter_has_a_fixed_address_no_port_and_no_rights(self):
        service = STACK["services"]["mail-filter"]
        self.assertEqual((service["user"], service["read_only"], service["cap_drop"], service["ports"]),
                         ("10001:10001", True, ["ALL"], []))
        self.assertEqual(service["networks"]["scanner"]["ipv4_address"], "${CI_MAIL_FILTER_ADDRESS:?Set CI_MAIL_FILTER_ADDRESS}")
        self.assertEqual(int(service["user"].split(":")[0]), mail_files.FILTER_USER)
        worker = json.loads((ROOT / "deployment/stacks/processing.compose.json").read_text(encoding="utf-8"))
        self.assertEqual(service["image"], worker["services"]["document-worker"]["image"], "no second Python image")
        import runtime_mounts
        rows = json.loads((ROOT / "deployment/stacks/mounts.json").read_text(encoding="utf-8"))
        rows = [row for row in rows if row["service"] == "mail-filter"]
        self.assertEqual([runtime_mounts.source_of(row) for row in rows], ["integrations/mail/filter", None, None])
        self.assertTrue(all(row["target"] in " ".join(service["volumes"]) for row in rows))

    def test_the_address_is_checked(self):
        import prepare_runtime
        inputs = json.loads((ROOT / "deployment/stacks/inputs.json").read_text(encoding="utf-8"))
        values = {name: row.get("default") for name, row in inputs.items()}
        prepare_runtime.check_scanner_settings(values)
        for wrong in ("172.30.252.10", "10.0.0.1", "172.30.252.1", "", None):
            with self.assertRaises(ValueError, msg=wrong):
                prepare_runtime.check_scanner_settings(dict(values, CI_MAIL_FILTER_ADDRESS=wrong))

    def test_the_three_sides_use_the_same_names(self):
        import test_phone_signup  # noqa: F401  (the small Frappe that the package needs)
        from erpnext_drive_integrations.file_links import mail_queued
        import yaml
        sys.path.insert(0, str(FILTER))
        import mail_filter
        self.assertEqual(mail_files.EVENTS, (mail_queued.QUEUED, *mail_queued.TROUBLE))
        self.assertEqual(mail_files.PORT, mail_filter.PORT)
        http = yaml.safe_load((ROOT / "deployment/config/proxy/cloud-alert-report.yaml").read_text(encoding="utf-8"))["http"]
        route = http["routers"]["mail-files"]
        self.assertEqual((route["entryPoints"], route["middlewares"][0]), (["mailprivate"], "mail-alert-source"))
        for path in (mail_filter.API + "mail_arrivals.", mail_filter.API + "mail_server.lines", mail_files.QUEUED):
            self.assertIn(f"`{path}`", route["rule"])


if __name__ == "__main__":
    unittest.main()

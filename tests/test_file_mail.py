"""integrations/mail/file_mail.py (P397) against the fake Stalwart of `test_mail_retention`: the second script beside the
mail journal. The script's own run is not tested here: that needs the mail server (docs/guides/file-requests.md, "Not
tested yet")."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_mail_retention as base  # noqa: E402

import file_mail  # noqa: E402
import retention  # noqa: E402

MAILBOX = "file-requests@example.com"


class Stalwart(base.FakeStalwart):
    def __init__(self):
        super().__init__()
        self.passwords = []

    def call(self, method, args, using=None):
        if method == "x:AppPassword/get":
            return {"list": [dict(p) for p in self.passwords]}
        if method == "x:AppPassword/set":
            self.passwords = [p for p in self.passwords if p["id"] not in args.get("destroy", [])]
            if "create" in args:
                self.passwords.append(dict(args["create"]["reader"], id=f"p{len(self.calls)}"))
                self.calls.append(method)
                return {"created": {"reader": {"id": self.passwords[-1]["id"], "secret": "made-by-the-fake"}}}
            return {}
        if method == "Email/query" and "filter" not in args:
            return {"ids": [r["id"] for r in self.emails[args["accountId"]]][args["position"]:][:args["limit"]]}
        return super().call(method, args, using)


class FileMail(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.hosts = self.dir / "web_never.json"
        self.hosts.write_text(json.dumps({"version": 1, "hosts": {
            "mail": ["mail.example"], "transfer": ["we.tl"], "storage": ["drive.google.com"], "social": []}}))
        self.profile = {"tier": "test", "admin_url": "http://127.0.0.1:1", "recovery_credential": "x:y", "container": "c",
                        "archive_address": "archive@example.com",
                        "file_requests": {"mailbox": MAILBOX, "credential_file": str(self.dir / "mailbox.json"),
                                          "slip_key_file": str(self.dir / "slip.key"),
                                          "reader_networks": ["198.51.100.7"]}}
        self.server, self.restarts = Stalwart(), []
        for name, value in (("client_for", lambda profile: self.server),
                            ("restart", lambda *a, **k: self.restarts.append(1))):
            patch = mock.patch.object(retention, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        retention.apply(self.profile, self.dir / "receipt.json")
        self.restarts.clear()

    def apply(self):
        return file_mail.apply(self.profile, self.hosts)

    def script(self, name):
        return next(row for row in self.server.scripts if row["name"] == name)

    def test_the_archive_s_copy_comes_first_and_both_tools_agree(self):
        self.assertTrue(self.apply())
        journal = self.script(retention.SCRIPT)["contents"]
        self.assertLess(journal.index('redirect :copy "archive@example.com"'), journal.index("include :global :optional"))
        self.assertEqual(retention.check(self.profile, self.server), [])
        retention.apply(self.profile, self.dir / "receipt.json")
        self.assertIn(retention.FILE_MAIL_SCRIPT, self.script(retention.SCRIPT)["contents"], "a rerun of retention keeps it")
        self.assertEqual(file_mail.check(self.profile, self.server, self.hosts), [])

    def test_a_second_run_changes_and_restarts_nothing(self):
        self.apply()
        secret = (self.dir / "mailbox.json").read_text()
        self.assertEqual(self.restarts, [1])
        self.assertFalse(self.apply())
        self.assertEqual((self.restarts, (self.dir / "mailbox.json").read_text()), ([1], secret))
        self.hosts.write_text(self.hosts.read_text().replace("we.tl", "we.tl\", \"mega.nz"))
        self.assertTrue(file_mail.check(self.profile, self.server, self.hosts))
        self.assertTrue(self.apply(), "a changed list of hosts")

    def test_what_the_script_does(self):
        self.apply()
        text = self.script(retention.FILE_MAIL_SCRIPT)["contents"]
        key = (self.dir / "slip.key").read_text().strip()
        self.assertIn(f'if envelope :matches "to" ["{MAILBOX}", "file-requests+*@example.com"] {{ reject ', text)
        self.assertIn(f'redirect :copy :notify "NEVER" "{MAILBOX}"', text, 'a full mailbox must not write to the sender')
        self.assertIn('"redirect-dsn"', text)
        self.assertNotIn("references", text, "a later mail of the thread is no answer to our request")
        listed = json.loads('[' + text.split('body :content "text" :contains [')[1].split(']')[0] + ']')
        self.assertEqual(listed, sorted({"drive.google.com", "we.tl", *json.loads(file_mail.SHARED.read_text(encoding='utf-8'))["hosts"]}))
        self.assertIn('"<file-request."', text)
        self.assertNotIn("mail.example", text)
        self.assertLess(text.index("authenticated_as"), text.index("redirect :copy"), "a mail of ours is never copied")
        self.assertEqual(text.count(MAILBOX), 3)
        self.assertEqual(text.count(key), len(file_mail.SLIP_PARTS) + 1)
        for word in ("fileinto", "discard", "addheader", "deleteheader"):
            self.assertNotIn(word, text)

    def test_the_slip_is_the_one_the_erp_reads(self):
        import test_phone_signup  # noqa: F401  (the small Frappe that the package needs)
        from erpnext_drive_integrations.file_links import request_rules
        self.assertEqual((file_mail.SLIP_PARTS, file_mail.SLIP_SUBJECT, file_mail.REPLY_MARK),
                         (request_rules.SLIP_PARTS, request_rules.SLIP_SUBJECT, request_rules.REPLY_MARK))
        self.assertIn(request_rules.slip_text("K" * 43), file_mail.script(MAILBOX, "K" * 43, ["we.tl"]))

    def test_the_mailbox_can_do_only_what_the_erp_needs(self):
        self.apply()
        row = next(r for r in self.server.accounts if r["emailAddress"] == MAILBOX)
        self.assertEqual((row["permissions"]["@type"], row["roles"]), ("Replace", retention.ARCHIVE_ROLES))
        self.assertEqual(self.server.passwords[0]["allowedIps"], {"198.51.100.7/32": True})
        granted = set(row["permissions"]["enabledPermissions"])
        self.assertFalse({n for n in granted if n.startswith(("sys", "imap", "pop3", "sieve")) or "Submission" in n})
        self.assertNotIn("emailSend", granted)
        written = json.loads((self.dir / "mailbox.json").read_text())
        self.assertEqual((written["login"], written["tier"]), (MAILBOX, "test"), "the ERP refuses the other site's")
        self.assertEqual(row["quotas"], {"maxDiskQuota": file_mail.MAILBOX_BYTES})
        row.pop("quotas")
        self.assertIn("the mailbox has no size limit (run apply)", file_mail.check(self.profile, self.server, self.hosts))
        if os.name == "posix":
            for name in ("mailbox.json", "slip.key"):
                self.assertEqual((self.dir / name).stat().st_mode & 0o777, 0o600)

    def test_rollback_leaves_the_journal(self):
        self.apply()
        file_mail.rollback(self.profile)
        self.assertEqual(self.script(retention.SCRIPT)["contents"], retention.journal_script("archive@example.com"))
        self.assertFalse(self.script(retention.FILE_MAIL_SCRIPT)["isActive"])
        self.assertEqual(retention.check(self.profile, self.server), [])

    def test_refusals_before_anything_changes(self):
        before = json.dumps([self.server.scripts, self.server.accounts])
        for change in ({"mailbox": "archive@example.com"}, {"mailbox": "Bad Address"}, {"mailbox": "x@other.example"},
                       {"credential_file": "relative.json"}, {"slip_key_file": str(ROOT / "slip.key")},
                       {"reader_networks": []}, {"mailbox": "alice@example.com"}):
            wrong = {**self.profile, "file_requests": {**self.profile["file_requests"], **change}}
            with self.assertRaises(ValueError, msg=change):
                file_mail.apply(wrong, self.hosts)
        self.hosts.write_text('{"hosts": {"transfer": ["a\\" b"], "storage": []}}')
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(json.dumps([self.server.scripts, self.server.accounts]), before)
        self.server.singletons["MtaStageData"]["script"] = dict(retention.UNRESTRICTED_DATA_STAGE)
        with self.assertRaises(ValueError):
            self.apply()

    def test_the_pairs_of_earlier_mails(self):
        archive = next(r["id"] for r in self.server.accounts if r["emailAddress"] == "archive@example.com")
        def mail(ident, sender, to, **more):
            return {"id": ident, "receivedAt": "2026-01-01T00:00:00Z", "from": [{"email": sender}],
                    "to": [{"email": a} for a in to], **more}
        self.server.emails[archive] = [
            mail("1", "Alice@example.com", ["Vendor@supplier.example", "bob@example.com", "odd\n@x"]),
            mail("2", "vendor@supplier.example", ["alice@example.com"]),
            mail("3", "alice@example.com", ["forged@evil.example"],
                 **{"header:Authentication-Results:asText": "mx.example.com; dmarc=fail"}),
            mail("4", "alice@example.com", ["machine@x.example"], **{"header:Auto-Submitted:asText": "auto-replied"})]
        self.assertEqual(file_mail.history(self.profile, self.dir / "pairs"), 1)
        self.assertEqual((self.dir / "pairs").read_text(), "alice@example.com\tvendor@supplier.example\n")
        with self.assertRaises(ValueError):
            file_mail.history(self.profile, ROOT / "pairs")


if __name__ == "__main__":
    unittest.main()

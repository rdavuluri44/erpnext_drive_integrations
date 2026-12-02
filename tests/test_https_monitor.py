from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integrations/monitoring"))
import https_probe
from https_probe import check, NoRedirect
from job_probe import evaluate


class ProbeTests(unittest.TestCase):
    target = {"name": "Document manager", "url": "https://docs.example.com/", "statuses": [302]}

    @patch("https_probe.certificate_days", return_value=60)
    @patch("https_probe.build_opener")
    def test_only_configured_status_is_healthy(self, opener, certificate):
        for status, expected in ((302, True), (500, False)):
            opener.return_value.open.side_effect = HTTPError(self.target["url"], status, "", {}, BytesIO())
            self.assertEqual(check(self.target), ("Document manager", expected, f"HTTP {status}"))
        self.assertIsInstance(opener.call_args.args[0], NoRedirect)

    @patch("https_probe.build_opener")
    def test_connection_failure_suppresses_remote_error_details(self, opener):
        opener.return_value.open.side_effect = URLError("detail from remote connection")
        self.assertEqual(check(self.target), ("Document manager", False, "connection failed"))


    @patch("https_probe.certificate_days", return_value=2)
    @patch("https_probe.build_opener")
    def test_certificate_near_expiry_reports_down_for_healthy_http(self, opener, certificate):
        opener.return_value.open.side_effect = HTTPError(self.target["url"], 302, "", {}, BytesIO())
        target = dict(self.target, minimum_certificate_days=14)
        self.assertEqual(check(target), ("Document manager", False, "certificate expires in 2.0 days"))
        certificate.assert_called_once_with(self.target["url"])

    @patch("https_probe.certificate_days")
    @patch("https_probe.build_opener")
    def test_certificate_is_checked_21_days_ahead_by_default(self, opener, certificate):
        # Owner, 1 December 2026: 21 days for the public names; a target without the setting is checked too.
        self.assertEqual(https_probe.CERTIFICATE_DAYS, 21)
        opener.return_value.open.side_effect = HTTPError(self.target["url"], 302, "", {}, BytesIO())
        certificate.return_value = 20
        self.assertEqual(check(self.target), ("Document manager", False, "certificate expires in 20.0 days"))
        certificate.return_value = 22
        self.assertEqual(check(self.target), ("Document manager", True, "HTTP 302"))

    def test_certificate_days_outside_the_range_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "targets.json"
            for days in (0, 91, "21"):
                path.write_text(json.dumps([dict(self.target, minimum_certificate_days=days)]))
                with self.assertRaises(ValueError):
                    https_probe.targets(path)
            path.write_text(json.dumps([self.target]))
            self.assertEqual(https_probe.targets(path), [self.target])

    @patch("https_probe.socket.create_connection")
    def test_unreachable_tcp_target(self, connection):
        connection.side_effect = TimeoutError
        target = {"name": "Storage host", "kind": "tcp", "host": "host.example.com", "port": 443}
        self.assertEqual(check(target), ("Storage host", False, "TCP unreachable"))


class JobTests(unittest.TestCase):
    def test_failure_and_missed_success_are_reported_separately(self):
        now = datetime(2026, 11, 24, tzinfo=timezone.utc)
        outcome = {"result": "succeeded", "finished_at": (now - timedelta(hours=27)).isoformat()}
        self.assertEqual(evaluate({"result": "failed"}, outcome, "succeeded", 26, now),
                         ["latest run failed", "last success older than 26 hours"])
        self.assertEqual(evaluate(outcome, outcome, "succeeded", 192, now), [])


if __name__ == "__main__":
    unittest.main()

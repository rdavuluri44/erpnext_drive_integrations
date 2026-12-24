"""P306: build once, release what was tested. The release step refuses an ERP image other than the recorded one."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import erp_image_record as tool  # noqa: E402

SHA = "a" * 40
OTHER = "b" * 40
NOW = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)


def host(images):
    return lambda name: images.get(name)


def image(digest, commit=SHA):
    return {"id": "sha256:" + digest * 64, "labels": {tool.LABEL: commit}}


class Record(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "tested-image.json"
        self.dockerfile = self.tmp / "Dockerfile.addon"
        self.dockerfile.write_text("FROM x\n")
        self.images = host({"erp:t": image("1"), "core:t": image("c", commit=None)})

    def test_writes_digest_commit_site_time_and_base(self):
        entry = tool.record("erp:t", SHA, "test", self.out, base="core:t", dockerfile=self.dockerfile,
                            inspect=self.images, now=NOW)
        saved = json.loads(self.out.read_text())
        self.assertEqual(saved, entry)
        self.assertEqual(saved["image_id"], "sha256:" + "1" * 64)
        self.assertEqual((saved["commit"], saved["site"], saved["recorded_at"]), (SHA, "test", "2026-12-20T09:00:00Z"))
        self.assertEqual(saved["base_id"], "sha256:" + "c" * 64)
        self.assertEqual(len(saved["dockerfile_sha256"]), 64)

    def test_refuses_an_image_built_from_another_commit(self):
        with self.assertRaisesRegex(tool.Refused, "revision label"):
            tool.record("erp:t", OTHER, "test", self.out, inspect=self.images)
        self.assertFalse(self.out.exists())

    def test_refuses_a_missing_image_or_base_and_a_short_commit(self):
        with self.assertRaisesRegex(tool.Refused, "not on this host"):
            tool.record("erp:none", SHA, "test", self.out, inspect=self.images)
        with self.assertRaisesRegex(tool.Refused, "base image"):
            tool.record("erp:t", SHA, "test", self.out, base="core:none", inspect=self.images)
        with self.assertRaisesRegex(tool.Refused, "40-character"):
            tool.record("erp:t", SHA[:7], "test", self.out, inspect=self.images)
        with self.assertRaisesRegex(tool.Refused, "site"):
            tool.record("erp:t", SHA, "staging", self.out, inspect=self.images)

    def test_a_record_is_never_overwritten_by_another_image(self):
        tool.record("erp:t", SHA, "test", self.out, inspect=self.images, now=NOW)
        again = tool.record("erp:t", SHA, "test", self.out, inspect=self.images)
        self.assertEqual(again["recorded_at"], "2026-12-20T09:00:00Z")
        rebuilt = host({"erp:t": image("2")})
        with self.assertRaisesRegex(tool.Refused, "already records another image"):
            tool.record("erp:t", SHA, "test", self.out, inspect=rebuilt)


class Verify(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.dockerfile = self.tmp / "Dockerfile.addon"
        self.dockerfile.write_text("FROM x\n")
        self.prod = self.tmp / "release-image.json"
        self.tested = self.tmp / "tested-image.json"
        tool.record("erp:p", SHA, "production", self.prod, dockerfile=self.dockerfile,
                    inspect=host({"erp:p": image("1")}))
        tool.record("erp:t", SHA, "test", self.tested, dockerfile=self.dockerfile,
                    inspect=host({"erp:t": image("9")}))

    def test_the_recorded_image_passes(self):
        entry = tool.verify("erp:p", self.prod, self.tested, inspect=host({"erp:p": image("1")}))
        self.assertEqual(entry["commit"], SHA)

    def test_a_rebuilt_image_with_the_same_tag_is_refused(self):
        with self.assertRaisesRegex(tool.Refused, "the recorded one is"):
            tool.verify("erp:p", self.prod, inspect=host({"erp:p": image("2")}))

    def test_a_missing_image_or_record_is_a_refusal_not_a_skip(self):
        with self.assertRaisesRegex(tool.Refused, "not on this host"):
            tool.verify("erp:p", self.prod, inspect=host({}))
        with self.assertRaisesRegex(tool.Refused, "missing or unreadable"):
            tool.verify("erp:p", self.tmp / "none.json", inspect=host({"erp:p": image("1")}))
        broken = self.tmp / "broken.json"
        broken.write_text(json.dumps({"image_id": "sha256:x"}))
        with self.assertRaisesRegex(tool.Refused, "has no commit"):
            tool.verify("erp:p", broken, inspect=host({"erp:p": image("1")}))

    def test_a_label_changed_after_recording_is_refused(self):
        with self.assertRaisesRegex(tool.Refused, "revision label"):
            tool.verify("erp:p", self.prod, inspect=host({"erp:p": {"id": "sha256:" + "1" * 64, "labels": {}}}))

    def test_the_tested_record_must_be_the_test_sites_with_the_same_commit_and_dockerfile(self):
        prod_image = host({"erp:p": image("1")})
        with self.assertRaisesRegex(tool.Refused, "not from the test site"):
            tool.verify("erp:p", self.prod, self.prod, inspect=prod_image)
        other = self.tmp / "other-commit.json"
        tool.record("erp:o", OTHER, "test", other, dockerfile=self.dockerfile,
                    inspect=host({"erp:o": image("3", commit=OTHER)}))
        with self.assertRaisesRegex(tool.Refused, "tested commit"):
            tool.verify("erp:p", self.prod, other, inspect=prod_image)
        changed = self.tmp / "Dockerfile.changed"
        changed.write_text("FROM y\n")
        older = self.tmp / "older-dockerfile.json"
        tool.record("erp:t", SHA, "test", older, dockerfile=changed, inspect=host({"erp:t": image("9")}))
        with self.assertRaisesRegex(tool.Refused, "another Dockerfile"):
            tool.verify("erp:p", self.prod, older, inspect=prod_image)

    def test_tested_on_the_branch_released_from_main_needs_the_same_files(self):
        tested = self.tmp / "branch.json"
        tool.record("erp:t", OTHER, "test", tested, dockerfile=self.dockerfile, source=self.tmp,
                    tree=lambda source, commit: "t" * 40, inspect=host({"erp:t": image("9", commit=OTHER)}))
        same = self.tmp / "main-same.json"
        tool.record("erp:p", SHA, "production", same, dockerfile=self.dockerfile, source=self.tmp,
                    tree=lambda source, commit: "t" * 40, inspect=host({"erp:p": image("1")}))
        self.assertEqual(tool.verify("erp:p", same, tested, inspect=host({"erp:p": image("1")}))["commit"], SHA)
        changed = self.tmp / "main-changed.json"
        tool.record("erp:p", SHA, "production", changed, dockerfile=self.dockerfile, source=self.tmp,
                    tree=lambda source, commit: "u" * 40, inspect=host({"erp:p": image("1")}))
        with self.assertRaisesRegex(tool.Refused, "tested commit"):
            tool.verify("erp:p", changed, tested, inspect=host({"erp:p": image("1")}))

    def test_command_line_exit_codes(self):
        real = tool.docker_inspect
        try:
            tool.docker_inspect = host({"erp:p": image("2")})
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code = tool.main(["verify", "--image", "erp:p", "--record", str(self.prod)])
            self.assertEqual(code, 1)
            self.assertTrue(err.getvalue().startswith("REFUSED: "))
            tool.docker_inspect = host({"erp:p": image("1")})
            with redirect_stdout(io.StringIO()):
                self.assertEqual(tool.main(["verify", "--image", "erp:p", "--record", str(self.prod),
                                            "--tested", str(self.tested)]), 0)
        finally:
            tool.docker_inspect = real


if __name__ == "__main__":
    unittest.main()

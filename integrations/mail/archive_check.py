#!/usr/bin/env python3
"""Once a day: is every mail whose files were taken out in the archive, with its files (P17)?

The ERP says which mails it took files from: their Message-ID and the size and SHA-256 of each file. This program looks for each in
the archive with the mail server's administration login, reads it the way the mail filter read it (`filter/reader.py`), and tells the
ERP only "there", "not there" or that it can't be read. No subject, name, address or text of a mail leaves this host, and the ERP gets no login that reads mail.

A mail counts as there when one mail in the archive has all of its files. The same Message-ID is not enough: the archive drops a second
mail with the id of one it has already, whatever is in it. After three days on which it can't be read the ERP asks about a mail once a week. A search or a download that fails says nothing about
the mail: the ERP isn't told, and warns when it hears nothing for more than a day.

    python3 archive_check.py --profile <the profile of mail_files.py>

Run by deployment/mail-archive-check.timer.example on the mail host. It changes nothing in any mailbox. Output: three counts.
Written with AI assistance (Claude).
"""
import argparse
import base64
import gzip
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zlib

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "filter")]
import mail_files  # noqa: E402
import mail_filter  # noqa: E402
import retention  # noqa: E402

BEFORE, AFTER = 3600, 86400     # the archive's copy came at the mail's own time; its queue may have held it for a while
READ_SECONDS = 120
FAILED_MAX = 10         # so many mails in a row that could not be looked for: the mail server is away, not the mail odd


def stamp(moment):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(moment))


class Archive:
    def __init__(self, profile, client):
        self.profile, self.client = profile, client
        account = retention.archive_account(client, profile["archive_address"])
        if account is None:
            raise ValueError("the archive account is missing")
        self.id = account["id"]

    def rows(self, filter_, wanted):
        at = 0
        while True:
            ids, _ = retention.query_ids(self.client, self.id, filter_, at)
            if not ids:
                return
            at += len(ids)
            for row in self.client.call("Email/get", {"accountId": self.id, "ids": ids, "properties": ["blobId", "messageId", "from"]},
                                        retention.MAIL)["list"]:
                if wanted(row):
                    yield row

    def candidates(self, mail):
        """First by the Message-ID; then among the mails of that time, so a search that finds nothing is not believed at once."""
        name, sender = mail["message_id"], mail["sender"].lower()

        def same(row):
            if name:        # the ERP keeps 140 characters of it
                return any(str(one)[:140] == name for one in row.get("messageId") or [])
            return any(str(one.get("email") or "").lower() == sender for one in row.get("from") or [])
        seen, came = [], time.time() - mail["age"]
        near = {"after": stamp(came - BEFORE), "before": stamp(came + AFTER)}
        for filter_ in ([{"header": ["Message-ID", name]}] if name else []) + [near]:
            for row in self.rows(filter_, same):
                if row["blobId"] not in seen:
                    seen.append(row["blobId"])
                    yield row["blobId"]

    def files(self, blob):
        """The (SHA-256, size) of each file in this mail, or None when it is here and cannot be read: also a signed, sealed or odd mail, whose
        files nobody ever took out. It may be a second mail with the same Message-ID, so it says nothing about the one looked for. A mail that
        cannot be fetched is an error, not None."""
        path = f"/jmap/download/{self.id}/{urllib.parse.quote(blob, safe='')}/mail.eml?accept=message/rfc822"
        login = base64.b64encode(self.profile["recovery_credential"].encode()).decode()
        request = urllib.request.Request(self.profile["admin_url"].rstrip("/") + path, headers={"Authorization": "Basic " + login})
        with urllib.request.urlopen(request, timeout=300) as answer:
            data = answer.read()
        try:
            data = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
        except (gzip.BadGzipFile, EOFError, zlib.error):
            return None
        with tempfile.TemporaryFile() as file:
            file.write(data)
            file.flush()
            size = file.tell()
            limit = min(mail_filter.READ_BASE + mail_filter.READ_TIMES * size, mail_filter.WORK_MAX)
            try:
                found = mail_filter.ask_reader(file.fileno(), {"work": "arrived", "files": True}, limit, READ_SECONDS, lambda: False)
            except mail_filter.Left:
                return None
        return [(row["sha256"], row["size"]) for row in found["files"]] if isinstance(found.get("files"), list) else None


def there(archive, mail):
    """True, False, or None: what was found cannot be read. An error when something could not be looked at and the mail was not found elsewhere."""
    unsure, failed = False, None
    for blob in archive.candidates(mail):
        try:
            have = archive.files(blob)
        except Exception as error:  # noqa: BLE001 - one that could not be looked at does not hide the right one after it
            failed = error
            continue
        if have is None:
            unsure = True
        elif all((sha256, size) in have for sha256, size in mail["files"]):
            return True
    if failed:
        raise failed
    return None if unsure else False


def run(profile, client=None, erp=None):
    ours = mail_files.check_profile(profile)
    archive = Archive(profile, client or retention.client_for(profile))
    erp = erp or mail_filter.Erp(mail_files.filter_config(ours))
    counts, after, failed = {"there": 0, "missing": 0, "unread": 0}, "", 0
    while mails := erp.good("mail_archive.ask", {"after": after}, 60)["mails"]:
        for mail in mails:
            try:
                answer, failed = there(archive, mail), 0
            except Exception:  # noqa: BLE001 - the mails after it are still looked for
                failed += 1
                if failed >= FAILED_MAX:
                    raise
                counts["unread"] += 1
                continue        # not looked at: the ERP is not told
            counts[{True: "there", False: "missing", None: "unread"}[answer]] += 1
            erp.good("mail_archive.tell", {"mails": [{"name": mail["name"], "there": answer}]}, 60)
        after = mails[-1]["name"]
    erp.good("mail_archive.tell", {"mails": [], "done": True}, 60)
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--profile", type=Path, required=True)
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        print(json.dumps(run(json.loads(args.profile.read_text(encoding="utf-8")))))
    except Exception as error:  # noqa: BLE001 - only its kind: a text could hold an address
        sys.exit(f"the check could not run: {type(error).__name__}")


if __name__ == "__main__":
    main()

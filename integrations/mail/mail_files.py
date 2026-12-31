#!/usr/bin/env python3
"""Puts the mail server's own filter for files in mails (P17, `filter/`) to work, on Stalwart Community 1.3.

`apply` makes four things, and `status` says which is missing:

- the filter's configuration file, with the key its calls are signed with and the secret name of its lines;
- the archive's script (`retention.py`) in the form that puts links in the place of files after the archive's copy;
- the mail server's hand-over to the filter, after the virus scanner's, so an infected mail never gets there;
- the mail server's report to the ERP of each mail it has queued, signed with the same key.

What the filter does is decided by the switches in the ERP (File Link Settings), all off at first but the refusal of programs.
`apply` prepares everything; while the ERP has not answered the filter yet, or every switch is off, the mail server asks it nothing. `back` begins the hand-over, and only when the ERP has just
taken a report of the filter; run it before the first switch goes on. `pass-whole` ends the hand-over: when the last switch
is off, or when the filter cannot be repaired soon. Mails then arrive whole, with their files in them; a mail one of us sends
with files as links is refused meanwhile, because its links would be missing. Every change restarts the mail server.

Run on the mail host with the private profile of `retention.py` plus::

    "mail_files": {"erp_url": "https://erp.example.com", "site": "erp.example.com",
                   "key_file": "/root/…/mail-files.key", "line_file": "/root/…/mail-files.line",
                   "filter_config_file": "<runtime>/mounts/mail_mail_filter_1",
                   "filter_state_file": "<runtime>/mounts/mail_mail_filter_2/mail-filter.json",
                   "filter_container": "…mail-filter…", "filter_address": "172.30.252.20"}

The ERP needs a copy of the key file: site config `cloud_mail_files`. Output never holds a key or the line's name.
"""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import retention  # noqa: E402
from file_mail import put_script, rows_named, write_private  # noqa: E402
from stalwart_bootstrap import key_id  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PORT = 7360                     # filter/mail_filter.PORT
SCANNER_PORT = 7357             # stalwart_bootstrap.FILTER_PORT
QUEUED = "/api/method/erpnext_drive_integrations.file_links.mail_queued.queued"
MARK = "mail-files"
# mail_queued.QUEUED and mail_queued.TROUBLE; tests/test_mail_files_setup.py keeps them alike.
EVENTS = ("queue.authenticated-message-queued", "milter.action-connection-failure", "milter.io-error", "milter.timeout")
FILTER_USER = 10001             # mail.compose.json, mail-filter
TAKEN_SECONDS = 120             # the ERP takes a report of the filter every half minute
NOT_TAKEN = "the ERP has not taken a report of the filter in the last two minutes"
WHOLE = "a switch is on, but the mail server passes mails whole, without the filter (run back)"


def check_profile(profile):
    retention.check_profile(profile)
    ours = profile.get("mail_files") or {}
    if not re.fullmatch(r"https?://[a-z0-9.-]+(:[0-9]{1,5})?", ours.get("erp_url", "")):
        raise ValueError("mail_files.erp_url must be the ERP's address without a path")
    for name in ("key_file", "line_file", "filter_config_file", "filter_state_file"):
        path = Path(ours.get(name) or "")
        if not path.is_absolute() or ROOT in path.resolve().parents:
            raise ValueError(f"mail_files.{name} must be an absolute path outside the repository")
    ipaddress.IPv4Address(str(ours.get("filter_address")))
    if not ours.get("filter_container"):
        raise ValueError("mail_files.filter_container must name the filter's container")
    return ours


def _kept(path, make, form):
    """A secret made once; delete the file and run `apply` to change it."""
    path = Path(path)
    if not path.exists():
        write_private(path, make() + "\n")
    value = path.read_text(encoding="utf-8").strip()
    if not re.fullmatch(form, value):
        raise ValueError(f"{path.name} does not hold a value of this tool")
    return value


def key(ours):
    return _kept(ours["key_file"], lambda: secrets.token_urlsafe(48), r"[A-Za-z0-9_-]{32,}")


def line(ours):
    return _kept(ours["line_file"], lambda: "x-" + secrets.token_hex(16), r"x-[0-9a-f]{32}")


def filter_config(ours):
    return {"erp": ours["erp_url"], "site": ours.get("site") or None, "key": key(ours), "line": line(ours)}


def write_filter_config(ours):
    """Answers whether it changed. Only the filter's own user may read it."""
    path, text = Path(ours["filter_config_file"]), json.dumps(filter_config(ours)) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    write_private(path, text)
    if os.name == "posix" and os.geteuid() == 0:
        os.chown(path, FILTER_USER, FILTER_USER)
    return True


def hand_over(ours, enable=True):
    return {"enable": {"match": {}, "else": "true" if enable else "false"}, "host": str(ours["filter_address"]), "port": PORT,
            "stages": {"data": True}, "tempFailOnError": True, "protocolVersion": "v6", "useTls": False,
            "allowInvalidCerts": False, "connectTimeout": 10000, "commandTimeout": 30000, "dataTimeout": 120000}


def milters(client):
    """(ours, whether ours comes after the scanner's). The server asks its filters in the order they were made."""
    rows = client.call("x:MtaMilter/get", {})["list"]
    ports = [row.get("port") for row in rows]
    after = PORT in ports and (SCANNER_PORT not in ports or ports.index(PORT) > ports.index(SCANNER_PORT))
    return [row for row in rows if row.get("port") == PORT], after


def _same(row, wanted):
    return all(row.get(name) == value for name, value in wanted.items())


def put_milter(client, wanted):
    rows, after = milters(client)
    if len(rows) == 1 and after:
        if _same(rows[0], wanted):
            return False
        client.call("x:MtaMilter/set", {"update": {rows[0]["id"]: wanted}})
        return True
    if rows:
        client.call("x:MtaMilter/set", {"destroy": [row["id"] for row in rows]})
    client.call("x:MtaMilter/set", {"create": {"files": wanted}})
    return True


def web_call(ours):
    headers = {"X-Cloud-Webhook": MARK, "X-Cloud-Key-Id": key_id(key(ours))}
    if ours.get("site"):
        headers["X-Frappe-Site-Name"] = ours["site"]
    return {"enable": True, "url": ours["erp_url"] + QUEUED, "level": "trace", "events": dict.fromkeys(EVENTS, True),
            "eventsPolicy": "include", "lossy": False, "throttle": 1000, "timeout": 10000, "httpHeaders": headers}


def web_calls(client):
    return [row for row in client.call("x:WebHook/get", {})["list"]
            if (row.get("httpHeaders") or {}).get("X-Cloud-Webhook") == MARK or str(row.get("url", "")).endswith(QUEUED)]


def put_web_call(client, ours):
    wanted, rows = web_call(ours), web_calls(client)
    if len(rows) == 1 and _same(rows[0], wanted):
        return False        # a changed key shows in its fingerprint
    if rows:
        client.call("x:WebHook/set", {"destroy": [row["id"] for row in rows]})
    client.call("x:WebHook/set", {"create": {"files": dict(wanted, signatureKey={"@type": "Value", "secret": key(ours)})}})
    return True


def has_file_mail(client):
    rows = rows_named(client, retention.SCRIPT)
    return len(rows) == 1 and retention.FILE_MAIL_SCRIPT in rows[0]["contents"]


def filter_state(ours):
    """What the filter last wrote down: the switches, when the ERP last took its report and with which key; {} if never."""
    try:
        found = json.loads(Path(ours["filter_state_file"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def taken(ours):
    """Whether the ERP has just taken a report that was signed with the present key."""
    state = filter_state(ours)
    return state.get("key") == key_id(key(ours)) and abs(time.time() - state.get("at", 0)) < TAKEN_SECONDS


def wait_taken(ours, seconds=45):
    """The filter reports at its start and every 30 seconds."""
    ends = time.monotonic() + seconds
    while not taken(ours):
        if time.monotonic() >= ends:
            return False
        time.sleep(2)
    return True


def switched_on(ours):
    return any(filter_state(ours).get("switches", {}).values())


def handed_over(client, ours):
    rows, _ = milters(client)
    return any(_same(row, {"enable": hand_over(ours)["enable"]}) for row in rows)


def restart_filter(ours):
    subprocess.run(["docker", "restart", ours["filter_container"]], check=True, stdout=subprocess.DEVNULL)


def apply(profile, enable=None, restart_server=True):
    """`enable`: begin (True) or end (False) the hand-over; None leaves it as it is, and begins it when a switch is on. It
    never begins, and never goes on under a new key, before the ERP has taken a report of the filter."""
    ours = check_profile(profile)
    client = retention.client_for(profile)
    problems = retention.check(profile, client)
    if problems:
        raise ValueError("Mail retention must be in place first: " + "; ".join(problems))
    if write_filter_config(ours) and restart_server:
        restart_filter(ours)
    wanted = enable is not False and bool(enable or handed_over(client, ours) or switched_on(ours))
    ready = wanted and wait_taken(ours)
    contents = retention.journal_script(profile["archive_address"], has_file_mail(client), line(ours))
    # The script before the filter: the filter's lines are never left standing in a mail.
    changed = put_script(client, retention.SCRIPT, contents)
    changed = put_milter(client, hand_over(ours, ready)) or changed
    changed = put_web_call(client, ours) or changed
    if changed and restart_server:
        retention.restart(profile, client)
    if wanted and not ready:
        raise RuntimeError(f"Prepared, but the mail server does not ask the filter: {NOT_TAKEN}. Give the ERP the key, then run back")
    problems = check(profile, client)
    if not wanted:      # nothing is handed over: the filter and the ERP may still be unknown to each other
        problems = [problem for problem in problems if problem not in (WHOLE, NOT_TAKEN)]
    if problems:
        raise RuntimeError("The mail filter did not verify: " + "; ".join(problems))
    return changed


def check(profile, client=None):
    ours = check_profile(profile)
    client = client or retention.client_for(profile)
    if not all(Path(ours[name]).exists() for name in ("key_file", "line_file", "filter_config_file")):
        return ["the filter was never set up (run apply)"]
    problems = [f"mail retention: {p}" for p in retention.check(profile, client)]
    if json.loads(Path(ours["filter_config_file"]).read_text(encoding="utf-8")) != filter_config(ours):
        problems.append("the filter's configuration is different (run apply)")
    if retention.installed_line(client) != line(ours):
        problems.append("the archive's script does not put links in the place of files (run apply)")
    if not taken(ours):
        problems.append(NOT_TAKEN)
    rows, after = milters(client)
    if len(rows) != 1 or not after:
        problems.append("the mail server does not hand its mails to the filter after the virus scanner (run apply)")
    elif _same(rows[0], hand_over(ours, False)):
        if switched_on(ours):
            problems.append(WHOLE)
    elif not _same(rows[0], hand_over(ours)):
        problems.append("the hand-over to the filter is different (run apply)")
    calls = web_calls(client)
    if len(calls) != 1 or not _same(calls[0], web_call(ours)):
        problems.append("the mail server does not report queued mails to the ERP (run apply)")
    return problems


def rollback(profile, restart_server=True):
    """Mails pass as before all this; only the archive's script (and P397's) runs. The key stays, and the links in
    delivered mails go on working: they are the ERP's. Not while the ERP gives out links for mails that leave: without the
    script such a mail would leave without them."""
    ours = check_profile(profile)
    if filter_state(ours).get("switches", {}).get("put_links"):
        raise ValueError("mail_put_links is on: switch it off in the ERP first and wait a minute. "
                         "To let arriving mails pass, run pass-whole")
    client = retention.client_for(profile)
    rows, _ = milters(client)
    if rows:
        client.call("x:MtaMilter/set", {"destroy": [row["id"] for row in rows]})
    calls = web_calls(client)
    if calls:
        client.call("x:WebHook/set", {"destroy": [row["id"] for row in calls]})
    put_script(client, retention.SCRIPT, retention.journal_script(profile["archive_address"], has_file_mail(client)))
    if restart_server:
        retention.restart(profile, client)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=["apply", "status", "pass-whole", "back", "rollback"])
    parser.add_argument("--profile", type=Path, required=True)
    args = parser.parse_args(argv)
    os.umask(0o077)
    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    if args.command in ("apply", "back"):
        print("Applied and verified" if apply(profile, True if args.command == "back" else None) else "Already in place")
        if not handed_over(retention.client_for(profile), check_profile(profile)):
            print("Every switch is off: the mail server does not ask the filter. Run back before the first one goes on")
    elif args.command == "pass-whole":
        apply(profile, enable=False)
        print("Mails now pass whole, with their files. Run back to end this")
    elif args.command == "status":
        problems = check(profile)
        print(json.dumps({"problems": problems, "mails": filter_state(check_profile(profile)).get("counts", {})}))
        return 1 if problems else 0
    else:
        rollback(profile)
        print("The mail server no longer asks the filter; the archive goes on")
    return 0


if __name__ == "__main__":
    sys.exit(main())

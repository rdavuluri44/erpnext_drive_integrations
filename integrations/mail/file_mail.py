#!/usr/bin/env python3
"""Mails with file links reach the ERP (P397), on Stalwart Community 1.3.

The system Sieve script of mail retention (`retention.py`, P69) runs for every message at the SMTP DATA stage. This
tool adds a second script that the first one includes at its end:

- a mail from outside whose text has a link to a file-sharing service, or that answers one of our file requests, is
  copied unchanged to one mailbox that only the ERP reads;
- beside it goes a *slip*: a small mail with what the server itself found out (the signed-in account, the envelope's
  sender and all recipients, the DMARC and DKIM results, the spam decision). A secret known only to this script and the
  ERP proves that the server wrote it. Nothing in the mail itself is believed about any of this;
- for a mail one of us sends, only a slip goes there, so the ERP learns who has been written to;
- a message somebody addresses to that mailbox, or to a sub-address of it (`name+anything`), is refused.

The archive's copy is taken first, so this script cannot cost the archive a mail. No message is changed or delayed.
The copies ask for no delivery report, so a full mailbox (`MAILBOX_BYTES`) never writes to an outside sender.

Run on the mail host with the private profile of `retention.py` plus::

    "file_requests": {"mailbox": "file-requests@example.com",
                      "credential_file": "/root/…/file-requests-mailbox.json",
                      "slip_key_file": "/root/…/file-requests-slip.key",
                      "reader_networks": ["198.51.100.7/32"]}

Subcommands: ``apply`` (also after the list of hosts changed), ``status``, ``rollback`` (the scripts stop; the mailbox
stays) and ``history`` (once: the pairs "one of us, who they wrote to" from the archive, for the ERP). ``apply`` and
``rollback`` restart the mail server. The ERP's switch does not stop the scripts, only ``rollback`` does. The ERP's side: docs/guides/file-requests.md.
"""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import retention  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
HOSTS = ROOT / "erpnext_drive_integrations/thinclient_sessions/web_never.json"
SHARED = ROOT / "erpnext_drive_integrations/file_links/link_hosts.json"
SCRIPT = retention.FILE_MAIL_SCRIPT
REPLY_MARK = "file-request."     # request_rules.REPLY_MARK
SLIP_SUBJECT = "file-mail slip"  # request_rules.SLIP_SUBJECT
# request_rules.SLIP_PARTS; tests/test_file_mail.py keeps the two alike.
SLIP_PARTS = (("user", "${env.authenticated_as}"), ("dmarc", "${env.dmarc.result}"), ("spam", "${env.spam.is_spam}"),
              ("envelope", "${envelope.from}"), ("to", "${envelope.to}"), ("dkim", "${env.dkim.domains}"),
              ("from", "${header.from[*].addr[*]}"), ("id", "${header.message-id}"))
PERMISSIONS = dict.fromkeys(("authenticate", "emailReceive", "jmapEmailGet", "jmapEmailQuery", "jmapEmailDestroy",
                             "jmapMailboxGet", "jmapBlobGet"), True)
SIGN_IN = {name: True for name in PERMISSIONS if name != "emailReceive"}
MAILBOX_BYTES = 2 * 1024 ** 3   # the ERP empties it every minute; full, the mail server holds the copies back and tries again
KEY = re.compile(r"[A-Za-z0-9_-]{43}")


def file_hosts(path=HOSTS):
    """The hosts the script looks for. At those of `link_hosts.json` only share links count; the script cannot tell
    them, so the ERP gets a copy of any mail that names such a host and drops the others unread by anybody."""
    groups = json.loads(Path(path).read_text(encoding="utf-8"))["hosts"]
    hosts = sorted({h.lower() for group in ("transfer", "storage") for h in groups[group]})
    if not hosts or not all(re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", h) for h in hosts):
        raise ValueError("web_never.json holds no usable list of hosts")
    shared = json.loads(SHARED.read_text(encoding="utf-8"))["hosts"]
    return sorted({*hosts, *shared})


def script(mailbox, key, hosts):
    slip = "".join(f"{name} {key}\n{value}\n" for name, value in SLIP_PARTS) + f"end {key}"
    listed = ", ".join(f'"{host}"' for host in hosts)
    local, _, domain = mailbox.partition("@")
    uri = f"mailto:{mailbox}?subject={SLIP_SUBJECT.replace(' ', '%20')}"
    return f'''require ["body", "copy", "enotify", "envelope", "redirect-dsn", "reject", "variables"];
if envelope :matches "to" ["{mailbox}", "{local}+*@{domain}"] {{ reject "This address takes no mail."; stop; }}
set "slip" "";
if not string :is "${{env.authenticated_as}}" "" {{
  set "slip" "1";
}} elsif anyof (body :content "text" :contains [{listed}],
                header :contains "in-reply-to" "<{REPLY_MARK}") {{
  redirect :copy :notify "NEVER" "{mailbox}";
  set "slip" "1";
}}
if string :is "${{slip}}" "1" {{ notify :message "{slip}" "{uri}"; }}
'''


def check_profile(profile):
    retention.check_profile(profile)
    ours = profile.get("file_requests") or {}
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*@[a-z0-9.-]+\.[a-z]+", ours.get("mailbox", "")):
        raise ValueError("file_requests.mailbox must be a plain lowercase mail address")
    if ours["mailbox"] == profile["archive_address"]:
        raise ValueError("file_requests.mailbox must not be the archive")
    for name in ("credential_file", "slip_key_file"):
        path = Path(ours.get(name) or "")
        if not path.is_absolute() or ROOT in path.resolve().parents:
            raise ValueError(f"file_requests.{name} must be an absolute path outside the repository")
    if not ours.get("reader_networks"):
        raise ValueError("file_requests.reader_networks needs the ERP's source addresses")
    for network in ours["reader_networks"]:
        ipaddress.ip_network(network, strict=False)
    return ours


def write_private(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    pending = path.with_suffix(".pending")
    pending.unlink(missing_ok=True)
    with open(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
        out.write(text)
    os.replace(pending, path)


def slip_key(path):
    """The secret in the slips; made once. Delete the file and run `apply` to change it."""
    path = Path(path)
    if not path.exists():
        write_private(path, secrets.token_urlsafe(32) + "\n")
    key = path.read_text(encoding="utf-8").strip()
    if not KEY.fullmatch(key):
        raise ValueError("The slip key file does not hold a key of this tool")
    return key


def mailbox_account(client, address, domain_id):
    """The mailbox: it takes copies, and its one app password reads and empties it. No role, no sending."""
    value = {"@type": "User", "name": address.split("@", 1)[0], "domainId": domain_id,
             "description": "Mails with file links for the ERP (P397): read and emptied by the ERP only",
             "roles": retention.ARCHIVE_ROLES, "quotas": {"maxDiskQuota": MAILBOX_BYTES},
             "permissions": {"@type": "Replace", "enabledPermissions": PERMISSIONS, "disabledPermissions": {}}}
    rows = [row for row in retention.accounts(client) if row.get("emailAddress") == address]
    if not rows:
        return client.call("x:Account/set", {"create": {"mailbox": value}})["created"]["mailbox"]["id"]
    row = rows[0]
    if len(rows) != 1 or row.get("@type") != "User" or row.get("description") != value["description"]:
        raise ValueError("The mailbox address already belongs to another account")
    client.call("x:Account/set", {"update": {row["id"]: value}})
    return row["id"]


def credential(client, account_id, ours, tier):
    """The ERP's app password: only this mailbox, only from the ERP's addresses. Kept while it still works. The file says
    for which site it is (`tier`); the ERP refuses the file of the other one (`intake.Mailbox`)."""
    path = Path(ours["credential_file"])
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if state.get("login") == ours["mailbox"] and state.get("account_id") == account_id \
            and state.get("tier") == tier:
        # From the mail host itself the password may be refused because of `allowedIps`; then the server's own list says
        # whether it is still there.
        there = client.call("x:AppPassword/get", {"accountId": account_id}).get("list", [])
        if any(row["id"] == state.get("credential_id") for row in there):
            return False
    existing = client.call("x:AppPassword/get", {"accountId": account_id}).get("list", [])
    if existing:
        client.call("x:AppPassword/set", {"accountId": account_id, "destroy": [row["id"] for row in existing]})
    made = client.call("x:AppPassword/set", {"accountId": account_id, "create": {"reader": {
        "description": "ERP: mails with file links",
        "permissions": {"@type": "Replace", "permissions": SIGN_IN},
        "allowedIps": {str(ipaddress.ip_network(n, strict=False)): True for n in ours["reader_networks"]},
    }}})["created"]["reader"]
    write_private(path, json.dumps({"login": ours["mailbox"], "secret": made["secret"], "account_id": account_id,
                                    "tier": tier,
                                    "credential_id": made["id"]}) + "\n")
    return True


def rows_named(client, name):
    return [row for row in client.call("x:SieveSystemScript/get", {})["list"] if row["name"] == name]


def put_script(client, name, contents):
    """Answers whether the server's script had to change."""
    rows = rows_named(client, name)
    if not rows:
        client.call("x:SieveSystemScript/set", {"create": {"script": {
            "name": name, "isActive": True, "contents": contents}}})
        return True
    if len(rows) != 1:
        raise ValueError(f"The server has several scripts named {name}")
    if rows[0]["isActive"] and rows[0]["contents"].strip() == contents.strip():
        return False
    client.call("x:SieveSystemScript/set", {"update": {rows[0]["id"]: {"isActive": True, "contents": contents}}})
    return True


def apply(profile, hosts_file=HOSTS, restart_server=True):
    ours = check_profile(profile)
    client = retention.client_for(profile)
    problems = retention.check(profile, client)
    if problems:
        raise ValueError("Mail retention must be in place first: " + "; ".join(problems))
    hosts = file_hosts(hosts_file)
    name = ours["mailbox"].split("@", 1)[1]
    domains = {row["name"]: row["id"] for row in client.call("x:Domain/get", {})["list"]}
    if name not in domains:
        raise ValueError("The mailbox's domain is not served by this mail server")
    account_id = mailbox_account(client, ours["mailbox"], domains[name])
    credential(client, account_id, ours, profile["tier"])
    # The included script first: the journal never points at one that is not there (it would skip it).
    changed = put_script(client, SCRIPT, script(ours["mailbox"], slip_key(ours["slip_key_file"]), hosts))
    changed = put_script(client, retention.SCRIPT,
                         retention.journal_script(profile["archive_address"], file_mail=True,
                                                  line=retention.installed_line(client))) or changed
    if changed and restart_server:
        retention.restart(profile, client)
    problems = check(profile, client, hosts_file)
    if problems:
        raise RuntimeError("The file mail script did not verify: " + "; ".join(problems))
    return changed


def check(profile, client=None, hosts_file=HOSTS):
    ours = check_profile(profile)
    client = client or retention.client_for(profile)
    problems = [f"mail retention: {p}" for p in retention.check(profile, client)]
    key_file = Path(ours["slip_key_file"])
    if not key_file.exists():
        return problems + ["the slip key is missing"]
    wanted = {SCRIPT: script(ours["mailbox"], slip_key(key_file), file_hosts(hosts_file)),
              retention.SCRIPT: retention.journal_script(profile["archive_address"], file_mail=True,
                                                          line=retention.installed_line(client))}
    for name, contents in wanted.items():
        rows = rows_named(client, name)
        if len(rows) != 1 or not rows[0]["isActive"] or rows[0]["contents"].strip() != contents.strip():
            problems.append(f"the script {name} is missing, inactive or different (run apply)")
    rows = [row for row in retention.accounts(client) if row.get("emailAddress") == ours["mailbox"]]
    if len(rows) != 1 or (rows[0].get("permissions") or {}).get("enabledPermissions") != PERMISSIONS:
        problems.append("the mailbox is missing or may do more than it should")
    elif (rows[0].get("quotas") or {}).get("maxDiskQuota") != MAILBOX_BYTES:
        problems.append("the mailbox has no size limit (run apply)")
    if not Path(ours["credential_file"]).exists():
        problems.append("the mailbox's credential file is missing")
    return problems


def rollback(profile, restart_server=True):
    """Only the journal runs again, as before. The mailbox, its mails and the files stay."""
    check_profile(profile)
    client = retention.client_for(profile)
    put_script(client, retention.SCRIPT, retention.journal_script(profile["archive_address"],
                                                              line=retention.installed_line(client)))
    for row in rows_named(client, SCRIPT):
        client.call("x:SieveSystemScript/set", {"update": {row["id"]: {"isActive": False}}})
    if restart_server:
        retention.restart(profile, client)


def history(profile, output):
    """The pairs "one of us TAB who they wrote to" of the mails in the archive, without their contents, to a private
    file. Copied to the ERP, imported there once and deleted on both sides. Answers how many pairs."""
    ours = check_profile(profile)
    output = Path(output)
    if not output.is_absolute() or ROOT in output.resolve().parents:
        raise ValueError("The output must be an absolute path outside the repository")
    client = retention.client_for(profile)
    domains = {row["name"].lower() for row in client.call("x:Domain/get", {})["list"]}
    archive = retention.archive_account(client, profile["archive_address"])
    skip = {ours["mailbox"], profile["archive_address"]}
    pairs, position = set(), 0
    while archive:
        ids = client.call("Email/query", {"accountId": archive["id"], "position": position, "limit": retention.PAGE,
                                          "sort": [{"property": "receivedAt"}]}, retention.MAIL)["ids"]
        if not ids:
            break
        position += len(ids)
        for mail in client.call("Email/get", {"accountId": archive["id"], "ids": ids, "properties": [
                "from", "to", "cc", "bcc", "header:Auto-Submitted:asText",
                "header:Authentication-Results:asText"]}, retention.MAIL)["list"]:
            # A mail from outside carries the server's own authentication line; a mail one of us sent does not. A machine's
            # mail makes nobody known.
            if mail.get("header:Authentication-Results:asText") or \
                    (mail.get("header:Auto-Submitted:asText") or "no").strip().lower() != "no":
                continue
            senders = [str(a.get("email") or "").lower() for a in mail.get("from") or []]
            if len(senders) != 1 or senders[0].rpartition("@")[2] not in domains:
                continue
            for field in ("to", "cc", "bcc"):
                for person in mail.get(field) or []:
                    address = str(person.get("email") or "").lower()
                    if re.fullmatch(r"[^\s@]+@[^\s@]+", address) and address not in skip \
                            and address.rpartition("@")[2] not in domains:
                        pairs.add((senders[0], address))
    write_private(output, "".join(f"{a}\t{b}\n" for a, b in sorted(pairs)))
    return len(pairs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=["apply", "status", "rollback", "history"])
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="history: the private file for the pairs")
    args = parser.parse_args(argv)
    os.umask(0o077)
    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    if args.command == "apply":
        print("Applied and verified" if apply(profile) else "Already in place")
    elif args.command == "status":
        problems = check(profile)
        print(json.dumps({"problems": problems}))
        return 1 if problems else 0
    elif args.command == "rollback":
        rollback(profile)
        print("The file mail script no longer runs; retention goes on")
    else:
        if not args.output:
            parser.error("--output is required")
        print(f"{history(profile, args.output)} pairs written")
    return 0


if __name__ == "__main__":
    sys.exit(main())

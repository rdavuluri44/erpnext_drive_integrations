#!/usr/bin/env python3
"""Keep every approved-passkey list equal to integrations/authentik/passkey-providers.json (P79, P82).

The JSON file is the one setting. Authentik runs some checks as standalone policy
text and the blueprint stores literal lists, so this tool rewrites those copies:

  * invite-recovery/native_recovery.py  ALLOWED_AAGUIDS            the accepted providers
  * invite-recovery/provider_policy.py  ALLOWED_PROVIDERS          the accepted providers, with names
  * invite-recovery/install_native.py   allowed                    authentik device types (see below)
  * configuration.json                  webauthn_allowed_device_types (device types), and the
                                        embedded copies of native_recovery.py
  * outside-reader/outside_reader.py    ALLOWED_AAGUIDS, from the list `outside_readers` (P414): Windows Hello
                                        stands only there, never in the list for everybody; and
                                        PHONE_AAGUIDS, from `outside_readers_phones` (P415)

Device types: authentik restricts its passkey steps by its own read-only list of
providers. Our app (kind "app") is not in it. The copies here list only the providers
authentik knows (Apple Passwords); the app-keys rule (integrations/authentik/app-keys)
adds "Unknown devices" to the steps it gates, at the same time as its gates, so no
copy here can open the steps to unknown keys on an instance without the gates. The
refused list is kept for the record and never copied.

    python3 tools/sync_passkey_providers.py          # rewrite the copies
    python3 tools/sync_passkey_providers.py --check  # exit 1 if any copy differs
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTH = ROOT / "integrations/authentik"
SETTING = AUTH / "passkey-providers.json"
NATIVE = AUTH / "invite-recovery/native_recovery.py"
POLICY = AUTH / "invite-recovery/provider_policy.py"
INSTALL = AUTH / "invite-recovery/install_native.py"
BLUEPRINT = AUTH / "configuration.json"
OUTSIDE = AUTH / "outside-reader/outside_reader.py"
EMBED_SPLIT = "\ntry:\n"


UNKNOWN_DEVICES = "00000000-0000-0000-0000-000000000000"
KINDS = {"app", "apple-group", "synced"}


def listed(key):
    """The outside readers' lists: their own two flows only, so a provider the staff may not use can stand here."""
    items = [(p["aaguid"].lower(), p["name"]) for p in json.loads(SETTING.read_text())[key]]
    if len(items) != len({a for a, _ in items}) or not items or UNKNOWN_DEVICES in {a for a, _ in items}:
        raise SystemExit(f"passkey-providers.json: {key} must list each provider once, and never the unknown type")
    return items


def providers():
    data = json.loads(SETTING.read_text())
    items, refused = data["providers"], data.get("refused", [])
    seen = [p["aaguid"].lower() for p in items]
    if len(seen) != len(set(seen)) or not seen:
        raise SystemExit("passkey-providers.json must list each provider once")
    if set(seen) & {p["aaguid"].lower() for p in refused} or UNKNOWN_DEVICES in seen:
        raise SystemExit("passkey-providers.json lists a provider as both accepted and refused, or the unknown type")
    if any(p.get("kind") not in KINDS for p in items):
        raise SystemExit("every accepted provider needs a kind: " + ", ".join(sorted(KINDS)))
    return [(p["aaguid"].lower(), p["name"], p["kind"]) for p in items]


def device_types(items):
    return [a for a, _, kind in items if kind != "app"]


def replace_block(text, pattern, block, label):
    new, count = re.subn(pattern, lambda _: block, text, flags=re.S)
    if count != 1:
        raise SystemExit(f"could not find the provider list in {label}")
    return new


def rendered():
    items = providers()
    aaguids = [a for a, _, _ in items]
    types = device_types(items)
    native = replace_block(NATIVE.read_text(), r"ALLOWED_AAGUIDS = \{\n.*?\n\}",
                           "ALLOWED_AAGUIDS = {\n" + "".join(f'    "{a}",\n' for a in aaguids) + "}",
                           NATIVE.name)
    policy = replace_block(POLICY.read_text(), r"ALLOWED_PROVIDERS = \{\n.*?\n\}",
                           "ALLOWED_PROVIDERS = {\n" + "".join(f'    "{a}": {json.dumps(n)},\n' for a, n, _ in items) + "}",
                           POLICY.name)
    install = replace_block(INSTALL.read_text(), r"allowed = \[[^\]]*\]",
                            "allowed = " + json.dumps(types), INSTALL.name)
    graph = json.loads(BLUEPRINT.read_text())
    old_native = NATIVE.read_text().strip()
    for entry in graph["entries"]:
        attrs = entry.get("attrs", {})
        if "webauthn_allowed_device_types" in attrs:
            attrs["webauthn_allowed_device_types"] = list(types)
        expression = attrs.get("expression")
        if isinstance(expression, str) and EMBED_SPLIT in expression:
            head, tail = expression.split(EMBED_SPLIT, 1)
            if head.strip() in (old_native, native.strip()) or "ALLOWED_AAGUIDS" in head:
                attrs["expression"] = native.rstrip("\n") + "\n" + EMBED_SPLIT.lstrip("\n") + tail
    blueprint = json.dumps(graph, indent=2, ensure_ascii=False) + "\n"
    outside = OUTSIDE.read_text(encoding="utf-8")
    for name, key in (("ALLOWED_AAGUIDS", "outside_readers"), ("PHONE_AAGUIDS", "outside_readers_phones")):
        outside = replace_block(outside, name + r" = \{\n.*?\}",
                                name + " = {\n" + "".join(f"    '{a}',     # {n}\n" for a, n in listed(key)) + "}", OUTSIDE.name)
    return {OUTSIDE: outside, NATIVE: native, POLICY: policy, INSTALL: install, BLUEPRINT: blueprint}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    # native_recovery.py first, so embedded copies use its rewritten text.
    first = rendered()
    if not args.check:
        NATIVE.write_text(first[NATIVE])
    files = rendered() if not args.check else first
    drift = [path for path, text in files.items() if path.read_text() != text]
    if args.check:
        for path in drift:
            print("differs from passkey-providers.json:", path.relative_to(ROOT))
        return 1 if drift else 0
    for path in drift:
        path.write_text(files[path])
        print("updated", path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())

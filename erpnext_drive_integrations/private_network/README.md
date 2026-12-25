# Devices on the Desk (P196)

A **Devices** page for administrators (since P369 step 1 a tab of Admin in the Desk; before, an application of its
own in the Desk menu): the private network's devices (the Headscale
control server's nodes), and the four things an administrator does with them, without a terminal on the server.
Development is assisted by AI agents (Claude Code).

## Purpose

- **See the devices:** name, tag, owner, addresses, online, last seen, expiry. A thin client whose PC has fewer than
  two strong hardware IDs is flagged "weak PC IDs" (the stick names itself `…-weak`, P194).
- **Approve a waiting stick** (owner, 7 December 2026): a stick moved to another PC, or one whose 30 days on the
  network ran out, shows "This stick needs an administrator's approval" and a code. The administrator types the
  code here, and again to confirm; the device joins as `tag:thinclient` with a fresh expiry. This is the page form
  of `integrations/headscale/approve-thinclient.sh` (P194).
- **Remove a device** (a lost stick, a retired PC) and **expire a device now** (it must be approved again).
- **Make a one-time key** for one new device: one tag from the allowed list, single-use, 1 to 24 hours. Shown once
  on the page, never stored or logged.
- **Every action** needs a typed confirmation (the code, the device name or the tag) and is written to the admin
  alert inbox with who did it and when, so every administrator sees it.

## Contents

- `rules.py`: settings with defaults and ranges, who may act, codes and confirmations, the device rows (no Frappe;
  unit-tested).
- `headscale.py`: the calls to Headscale's REST API (`/api/v1/node`, `auth/register`, `node/{id}/tags`,
  `node/{id}/expire`, `DELETE node/{id}`, `user`, `preauthkey`), with the API key as a bearer token; errors carry
  the status only (no Frappe; unit-tested with a fake server). Register entry HEADSCALE-1.
- `api.py`: the page's calls (`devices`, `approve`, `remove`, `expire`, `one_time_key`), checked on every call; the four
  that change something also call the presence guard of an HR approval (the key phone, a check-in today), and refuse the built-in `Administrator`
  account in a web request (`_settings_for_a_change`), which the guard would skip as system work.
- `desk.py`: no Desk menu entry any more (P369 step 1: Devices and "Thin clients waiting" are tabs of Admin,
  `admin_board/desk.py`).
- `phone.py` (P241, built ahead and merged off; the owner decides the switch-on date): the key phone's single-use join key, made
  only by the narrow key service (`thinclient_approval.Service.phone_key`, never with the API key below), the call `custom_hr.api.pn_join`
  (signed by the phone key, as a decision); `people`, which names the person each phone node in the list was made for
  (`person` in `devices`); and the removal of a person's phone nodes at a suspension, a deactivation or a new phone key
  (from `send_token.end`). Off unless the Phone App Settings switch `private_network` is yes, `phones` is set below
  and the key service (`cloud_thinclient_approval`) is set (checked only there, so a wrong value never hides this page). Guide:
  `docs/guides/private-network.md`, section 8.
- `thinclient_approval.py` (no Frappe; unit-tested) and `waiting.py`: thin clients waiting for the admin's approval
  (P234; owner, 13 December 2026: "lets just keep this to admin only ... user spells out over phone to confirm").
  `announce` (open to anyone, POST `code`, `machine_key`, `name`; 300 per address per hour, at most 50 entries, kept
  in the cache) is the waiting thin client's message, once a minute; it approves nothing. `waiting_list` (GET, the
  admin) gives the entries still waiting: name, code, when it asked, the address it asked from. `approve` (POST
  `entry`, `last6`) approves only when `last6` is the end of the entry's code (letters without case), and `refuse`
  (POST `entry`) turns it down; both refuse the built-in `Administrator`, then call the presence guard, then ask the
  approval service next to Headscale (`integrations/headscale/thinclient_approval.py`). The ERP holds no Headscale
  key: only the service's address and its secret. Every approval, refusal and refused attempt goes to the Activity
  Log. Guide `docs/guides/thin-clients.md`, section 4; SOP `docs/sop/thin-client-approval.md`.
- `tpm_proof.py` (no Frappe; unit-tested) and `tpm.py`: a thin client proves itself with its PC's TPM (P366 steps 1-4;
  owner, 23 December 2026: "steps 3 and 4 on from day 1 / we do this way"). `challenge` and `prove` (open to anyone,
  POST, 120 per address per hour; a challenge lasts two minutes and is used once) check the TPM's keys, its quote and
  start log against the released starts (doctype Thin Client Released Start); a TPM the admin approved once (doctype
  Thin Client TPM, pinned by `waiting.approve` when the waiting entry carries the TPM's six characters) then approves
  itself through the approval service, or renews its key (`Service.renew`). Off switches
  `thinclient_tpm_self_approve` and `thinclient_tpm_renew` (the owner). A failed proof refuses with a code and the PC
  shows today's approval page. Removing or expiring a thin client on this page drops its pin (`tpm.forget`) and its
  signing keys (P394, `thinclient_keys.py`: `challenge` takes `session_key`, which the quote then covers; without a good proof the
  `renew_key` of the approved waiting request; see `thinclient_sessions/README.md`). A failed proof ends an approval only when `prove`
  also carries `key_signature`, made by that very key: a guest who only knows the public half ends nothing. `once.py` keeps the challenges. Every
  proof is an Activity Log row; a weekly line goes to the admins' alert inbox. `register_released_start` (the admin)
  takes a version's `starts.json` (`integrations/thinclient/release_starts.py`). `tpm_makers.py` checks the TPM's
  endorsement-key certificate against the makers' roots in `tpm_roots/` (source and checksums in its `SOURCES.md`) at
  the admin's first approval: the record says "Maker certificate" or "Pinned by key". Guide `docs/guides/thin-clients.md`,
  section 28; SOP `docs/sop/thin-client-tpm.md`.
- **Windows clients (P198)** wait and are approved in the same list. `announce` also takes a node named `wc-<8 hex>`, with
  `device`, the PC's own name (at most 64 characters, control characters removed; a hint for the list, never checked against
  anything), under the same limits and size checks. Its row carries `kind` "Windows client" and `device`; an approved
  one's kind is its tag on the control server (`tag:desktopclient`). `Service.approve` sends it to
  `/approve-desktopclient`; the service checks the device's real name and machine key at the control server and refuses
  the other kind (`not_a_desktop_client`, `not_a_thin_client`), undoing it. The typed code of the Devices page and
  `approve-thinclient.sh` make thin clients only: a Windows client's code there is refused and undone too. When its
  days run out it waits again and is approved again, as a thin client without a TPM proof; `/renew` stays the thin
  clients'. The PC's name is in the approval's Activity Log row; the control server does not know it, so an approved
  row shows the node's name only.
- `client_renewal.py` (P198; contract, section 8): **a Windows client's approval goes on while its person signs in there with
  a passkey.** `announce` also takes `renew_key`, the public half of the client's signing key (Ed25519, 64 hex digits; or ECDSA P-256 in the PC's security chip, `p256:04` and 128); it is kept
  only when every message of that request carried the same one. The administrator's approval stores it in the DocType
  `Windows Client` (machine key, name, device, until, person). The first person who then proves the device in a passkey
  sign-in is its person; only that person renews it, at most once in 24 hours.
  - `client_renewal.challenge` POST: `{ok, challenge}` (random, for this sign-in, once, 2 minutes; at most 20 an hour).
    `client_renewal.renew` POST `challenge`, `machine_key`, `name`, `signature` (over `wc-renew-v1`, this site's
    `host_name` as an origin, the challenge, the machine key and the name, joined by newlines): `{ok}`. Otherwise
    `{ok: false, code}`: `not_signed_in` (also an account switched off), `not_by_passkey`, `sign_in_too_old`, `not_available`, `too_many`,
    `bad_challenge`, `busy`, `not_known`, `bad_proof`, `other_person`, or the approval service's code. The Desk shows none.
  - **Which key:** the DocType's `key_kind`, the administrator's list (waiting and approved rows, `key`) and the approval's log row say
    "Key in the security chip" or "Key in Windows". That is the client's own word: a key's form does not prove a chip. The key itself is
    never shown. A key is never swapped: a proof by another one is `bad_proof`, the service refuses another one too
    (`key_changed`), and only a new approval takes it; its log row `approved again` names the kind before and now.
  - The service's `/renew-desktopclient` moves the expiry on. After `unknown_node`, `not_a_desktop_client`, `node_expired` and `key_changed` the
    record goes: the next approval is the administrator's. Remove and Expire on the Devices page delete the record first,
    under the approval's lock.
  - An Activity Log row "Windows client renewal: ..." for each change: `its person`, `renewed`, `approved again`, `ended by
    the administrator`, the service's end codes, and `bad proof` (failed).
  - "With a passkey" is what the sign-in service says in the verified ID token: the claim `unformat_login`, `passkey`
    (`integrations/authentik/login-claim/`), kept with the sign-in (`portal.sso.signed_in_by_passkey`). authentik's own `amr`
    is not used: it says `mfa` for a passkey and for a code alike. **Which passkeys count (phone keys only, or others too)
    is the sign-in service's rule, not this module's.** Where the claim is not installed, and for sign-ins made before it:
    `not_by_passkey`; everything else works as before.
  - **The sign-in itself is at most 30 days old** (`SIGN_IN_DAYS`), and never older than the period of the client's approval
    (`period_days`): by the token's own `auth_time` (registry column `login_at`), not by the ERP session. A sign-in without a
    new passkey (single sign-on) keeps the old time. Missing, more than 2 minutes in the future, or older: `sign_in_too_old`. The
    person sees nothing; the next real sign-in renews.
  - Approval, renewal, Remove and Expire read anew once they have the lock and commit before they give it back.
  - **Two people on one Windows account:** the second gets `other_person`; nothing is renewed and the first stays its person,
    also when the first has left. Remove, or a new approval, clears it.
  - `tests/test_windows_client_renewal.py`. No setting.
- `../www/thinclient-approvals.html`, `../www/thinclient_approvals.py`, `../public/private_network/waiting.js`: the
  page "Thin clients waiting" (`/thinclient-approvals`), still reachable; in the Desk it is the section Thin clients of
  Admin's tab "Thin clients" (P369 step 1: `waiting.thin_clients`, `waiting.waiting_count`,
  `thinclient_approval.thin_client_rows`).
- `../www/private-network.html`, `../www/private_network.py`: the page (`/private-network`).
  `../public/private_network/`: its script and style.

## Requirements

- Headscale v0.29 or newer with its REST API on the address in `base_url` (register HEADSCALE-1), and an API key.
- The ERP server must reach that address; the browser never talks to the control server.
- The admin alert inbox (`admin_alerts`) for the action records; without it they go to the error log.

## Configuration

Site settings (`site_config.json`, written by the deployment profile), never in Git:

```json
"cloud_private_network": {
  "base_url": "https://vpn.example.com",
  "api_key": "<headscale apikeys create, from the password manager>",
  "role": "System Manager",
  "service_user": "admin",
  "tags": ["tag:thinclient", "tag:phone", "tag:server", "tag:admin"],
  "key_hours": 1,
  "thinclient_expiry_days": 30
}
```

| Setting | Default | Range | Who changes it |
|---|---|---|---|
| (whole block) | absent: no Devices page | `enabled: false` or `cloud_features.private_network: false` turns it off | operator |
| `base_url` | none (required) | https on any name; http only on a private or tailnet address | operator |
| `api_key` | none (required) | a Headscale API key (secret; never shown, logged or returned) | operator |
| `role` | `System Manager` | a role name | owner |
| `service_user` | `admin` | the Headscale user that owns tagged devices | operator |
| `tags` | the four policy tags | 1 to 12 tags like `tag:thinclient` | owner |
| `key_hours` | 1 | 1 to 24 (the page may ask for any value in the range) | admin, per key |
| `thinclient_expiry_days` | 30 | 1 to 365 | owner |
| `phones` | absent: phones do not join | `control_url` (a plain https address, the control server for the phone's node) and `server_address` (`100.x.y.z:443` inside 100.64.0.0/10, this server on the private network; port 443 only) | operator |

**Thin clients waiting (P234)** has its own block, independent of `cloud_private_network`:

```json
"cloud_thinclient_approval": {
  "url": "http://100.64.0.5:8087",
  "token": "<the ERP's secret for the approval service, from the password manager>"
}
```

| Setting | Default | Range | Who changes it |
|---|---|---|---|
| (whole block) | absent: no page; the calls answer `not_available` | `enabled: false` turns it off | operator |
| `url` | none (required) | https on any name; http only on a private or tailnet address | operator |
| `token` | none (required) | 32 to 200 characters of `A-Z a-z 0-9 . _ ~ -` (secret; never shown, logged or returned) | operator |
| `thinclient_waiting_minutes` (Phone App Settings) | 30 | 5 to 120 | admin |
| `thinclient_tpm_self_approve` (Phone App Settings) | yes | yes or no | owner |
| `thinclient_tpm_renew` (Phone App Settings) | yes | yes or no | owner |
| `support_viewers` (Phone App Settings) | empty: nobody | user accounts of administrators | owner |

**Who may view a screen for support (P198, `support_viewers.py`).** A Windows client's own program, or a thin client's gate, asks
`support_viewers.may_view` (POST: `machine_key`, `name`, `viewer`, `signature`) about one person, before it asks the
person at the PC and every 20 seconds while a view runs; it never gets the list. The signature is the client's
renewal key's, over `wc-support-v1`, this site's origin, `machine_key`, `name` and `viewer`, joined by line feeds. Answers:
`{"ok": true, "allowed": true|false}` or `{"ok": false, "code": ...}` with `bad_request`, `not_known`, `bad_proof`,
`too_many` (600 an hour from one PC) or `not_available`. Anything but `allowed: true` is a no.
A thin client signs the same five lines with its key of P394 (`Thin Client Key`), its first line `tc-support-v1`; without a
kept key, or after its last day, it gets `not_known`.

The API key: `headscale apikeys create --expiration 90d` on the control server, kept in the password manager and the
deployment profile; rotate it before it expires (`docs/sop/private-network-devices.md`).

## Tests

`tests/test_private_network.py`: the settings and their ranges, who may act, codes and confirmations, the REST calls
against a fake control server, and the page's calls on a fake site with the real module (the API key and the
one-time key never reach a record).
`tests/test_thinclient_tpm_proof.py` and `tests/test_thinclient_tpm_erp.py` (P366): the proof's checks against a TPM
made in software (and on CI with tpm2-tools on swtpm), each refusal code, the PC's side, `/renew`, and the ERP's calls
on a fake site.
`tests/test_thinclient_approval.py`: the approval service, the rules, and `announce`, `waiting_list`, `approve`
and `refuse` on a fake site (the admin, the typed match, the expiry, the listing, the log).
`tests/test_windows_client_waiting.py`: the same for a Windows client, and that no way approves one kind as the other.

## Reuse

Independent of the rest of the add-on apart from the Desk menu entry and the admin alert inbox (without the inbox,
actions go to the error log). `rules.py` and `headscale.py` can be used by another Frappe app as they are.

## Licenses

Our code: AGPL-3.0-or-later, as the repository. It calls Headscale (BSD-3-Clause) over its API; no Headscale code is
copied. The Devices logo is our own.

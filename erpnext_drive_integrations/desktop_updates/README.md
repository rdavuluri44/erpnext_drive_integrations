# Updates of the Windows client and the thin client, approved on a phone (P198)

## Purpose

An administrator approves each update on their phone, once for all computers of that product. No signing key of ours lies on a
server, on GitHub or on a computer. This module keeps the finished builds and the lists, asks for the approval in P364's way
and offers the approved list to the PCs. The PCs check everything again by themselves
([`integrations/desktop-client/update`](../../integrations/desktop-client/update/README.md)). Written with AI assistance (Claude).

## Two products, nothing shared

`products.py` is the one table of what differs. Every call names its `product`: `windows` or `thinclient`. Each has its own builds, its own list of
phones that count, its own chain and its own published list. The owner's phone is added to each separately, and an approval for one is never one
for the other: the product's name is in the first line on the phone and in the signed hash.

| | `windows` | `thinclient` |
|:--|:--|:--|
| Switched on | yes | **no**, until the owner decides that its image checks the approval; every call answers `product_off` |
| Name in the lists | the deployment's, from `config.json`; never `thinclient` | always `thinclient` |
| Package | `*.zip`, at most 1 GiB | exactly `latest.json`, at most 65,536 bytes; versions like `1.15` |
| Last day, pause, lowest good version | all | none: its reader refuses such a list, so asking for one is refused here (`field_not_possible`) |
| Published list | `updates.list` in the folder of `update_url` | `latest.list` in the folder of its update address, beside `latest.json` and `latest.json.sig` |

## The administrators' page

`/admin-updates`, for `windows` only: the first phone, the file for the setup file, a build's release file, approve, approve again, pause and its end, phones on and off, a new beginning. It calls
`overview`, `first_phones`, `add_release`, `start_release`, `start_phones` and `restart_phones` here, and P364's status and cancel. Its texts, and what it leaves out, are in the [guide](../../docs/guides/updates-approved-on-a-phone.md), section 3.

## The way of an update

1. A build on GitHub makes the package, the setup file and `release-<version>.json`, and prints a **code**.
2. An administrator, on their own signed-in computer: `add_release`, then `start_release` with a reason. They get P364's QR code.
3. On the key phone, today's app shows the text below, asks "Change this setting?" and takes the fingerprint. **Before that the
   person compares the version and the code with the build's page on GitHub, opened there and not through the ERP.**
4. The server checks the approval as a PC does, and the list is out. The server's timer puts it where the update server
   finds it (`write_published`, below).

| The phone shows | |
|:--|:--|
| `WindowsClient 1.2.3` | product and version |
| `Code 7F3K-92QM-4T6P-XW2H` | the package's; the same on GitHub, and the same when it is approved again |
| `Channel stable` | |
| `Pause: none` | or `every version`, `every version older than 1.2.0`, or both |
| `Older versions stop after 2027-01-31` | only when a last day is given |
| `List ...` | the SHA-256 of the whole list, 64 digits; it binds the rest and need not be compared |

An approval counts for 60 days. Approve the same version again before; the code stays.

## Which phones count

- **The owner's phone counts from the start:** the owner chooses "Use my phone" on the page (`first_phones`). The answer goes into
  `config.json` as `trusted_phones`, so it reaches the PCs with the setup file. It can be made again until an update is approved.
- **Another administrator's phone** counts after `start_phones(add=...)` was approved on a phone that counts. Nobody lets
  themselves in. A new key phone of the same person is a new phone too.
- **A lost phone** goes with `start_phones(remove=<its code>)`. The PCs read that with their next check. If the update that is out was
  approved on that phone, `overview` says `phone_removed`: approve it again on another.
- The last phone cannot be removed.
- **The person counts too, not only the phone.** Someone who is no longer an administrator, is disabled or is paused can neither start nor approve,
  also while their phone is still in the list. `overview` says for each phone whose it is and whether that person can act now (`administrator`:
  true, false, or null while the sign-in service does not answer). The daily job tells the administrators of each phone with false
  ("... is no longer an administrator. Take the phone off the list."), so that somebody takes it off with `start_phones(remove=...)`.
- An owner who is not an administrator approves no updates; they may make themselves one first.

### When every phone that counts is lost

1. The owner, an administrator too, has a new key phone, and calls `restart_phones` on their own computer. It is refused with `phones_exist` while one phone in
   the list belongs to an administrator who can act: that one adds the owner's phone instead. A paused administrator cannot act; if the pause is
   to end anyway, lift it first and spare the visits.
2. The owner approves it on the new phone. The list begins again with that phone only; its serial is higher than any before. The old lists stay in the
   records. From then on `published` and `overview` have no update that is out; the file on the update server stays as it is until the next approval.
3. The new `trusted_phones` (the answer of step 1, later `config` of `overview`) goes into `config.json`. Build a **higher version** and approve it. A build
   made for the old phones is refused (`release_phones`). A pause and the lowest good version live on.
4. **The visit:** start the new setup file on each PC, as its own Windows user. It installs over the old version, and what the app has kept stays. From
   then on that PC trusts the new list and gets its updates by itself again.

**No PC takes the new list by itself**, and none can be made to: it refuses with `approval_unknown` or `chain_broken` and goes on with the version it has. It never
stops because of that, except for a last day it had read already. If the new version does not come up on a PC, the old one comes back with the old phones: that PC needs another visit.

## Calls (`api.py`)

| Call | Who | What |
|:--|:--|:--|
| `overview(product)` | an administrator's computer | builds, what is out, the phones' codes, the PCs' last checks |
| `first_phones(product, name)` | the owner's computer | the first list. `name` is `product` in `config.json`; without it `desktop_updates_product`, or the shown name without spaces |
| `restart_phones(product, reason)` | the owner's computer | a new beginning, only when no phone belongs to an administrator who can act |
| `add_release(product, release)` | an administrator's computer | the text of a release file |
| `start_release(product, version, reason, paused, false_alarm, too_old_after, paused_below)` | the same, whose phone counts | asks for an approval |
| `start_phones(product, reason, add, remove)` | the same | asks for another list of phones |
| `published(product)` | an administrator's computer | the list, exactly as the PCs read it; 404 while there is none. No guest call: it names the approver |
| `pc_told(machine_key, version, last_good, reason)` | the Desk on a Windows PC | how its updater is doing |

Status and "Cancel" on the computer, the screen and "Not me" on the phone are P364's own calls.

**Refusal codes:** `release_invalid`, `release_trial`, `release_exists`, `release_unknown`, `release_older`, `release_phones` (the
build trusts phones that are not known here), `pause_invalid`, `day_invalid`, `product_invalid`, `product_unknown`,
`product_off`, `field_not_possible`, `phones_invalid`, `phones_exist`,
`phones_missing`, `phone_not_trusted`, `person_invalid`, `approval_other`, `nothing_to_change`, `owner_only`, `admin_paused`, and those of P364.

**The end of a pause without a newer version** (`false_alarm`) frees the paused version only: `paused_below` stays as it was, and asking for another one in the same call is refused.

## From the ERP to the update server

No call gives the list to a guest. The server writes it itself, by a timer (every 5 minutes is enough):

    bench --site <site> execute erpnext_drive_integrations.desktop_updates.service.write_published

It puts `windows/updates.list` (and `thinclient/latest.list`, once that product is on) into the folder that `desktop_updates_folder` in the site config
names: a whole path, already there, and writable for the ERP only. The update server serves that folder, or a copy of it. Each file is written beside the
old one, flushed and exchanged in one step, and only when it changed; nothing is ever taken away. **Off while the setting is missing.** It answers `off`, or for each product
`written`, `the same` or `nothing approved`. Put the package there before the approval: this step does not carry packages.

## What the public can read in a list

The PCs check what the phone signed, so exactly that lies on the update server, for every update and every change of phones:

- **The reason is always "Approval of updates".** What the administrator typed stays in `Desktop Update List` and the Activity Log.
- **Open: the approver's sign-in name.** Today's phone app puts it into the signed document (`user`), so nothing here can leave it out. The smallest change that
  solves it: for `page` = `desktop_updates` the app signs `"user": "key:<first 32 hex digits of the SHA-256 of its public key>"`, and the ERP
  (`presence.require_signed_decision`) accepts that form for this page only, when it is the signed-in person's own key. The PCs need no change: they ask only that
  `user` is not empty. Lists approved before keep the name, and the chain of phones keeps them for good, so make this change before the
  first real approval if the name matters.
- Also there: times, the computer change's one-time ID, and the phones' public keys. None gives a right.

## When the ERP is in wrong hands

Whoever has taken over this server can show the administrator anything on the computer, and choose what the phone is given.

**Still protected:** they cannot sign, so no PC takes a list that no trusted phone signed. The text on the phone is what is signed, and
the PC takes nothing but the list with exactly this text: a foreign package has another code. Old approvals do not work for another list, an older
version is refused, and an approval ends after 60 days.

**Protected only by the person:** the label, the reason and "now" on the phone come from the server and may lie. The version line is
what a foreign list calls itself. Only the **code** cannot lie, and only when it is compared with GitHub's own page.

**Not protected:**
- **A new phone.** The app does not show a phone's code anywhere else, so the person has nothing to compare it with. A server in wrong hands can
  put its own key into a change that looks as expected; once approved, that key signs every later update. Approve a phone only when you asked for
  it yourself; ask the other administrator in person.
- **An approval given without comparing the code.**
- The server can hold back updates, pauses and removals, and say that all PCs are well. An approval's 60 days are the limit of that for updates;
  a PC keeps running the version it has.
- What the Desk itself shows in the window is the ERP's anyway.
- A build that is already bad on GitHub: the code matches it.

## Which PCs get no updates

The Desk on a PC tells once an hour when its updater last looked (`Windows Client`, fields `update_...`). The daily job alerts the administrators
of a PC in use without a good check for `windows_update_alert_days` (Phone App Settings, 7; 3 to 30; the administrators'). A day counts
as "in use" when the Desk was open and there was no newer check, and there must be two, so a PC back from a holiday raises nothing.
A PC that never had a good check counts from its approval. Not told: a PC whose Desk no longer opens, and one that lies.

## Contents

`products.py` (what differs between the two), `rules.py` (lists, texts, the check; no Frappe), `service.py` (builds, approvals), `pcs.py` (the PCs), `api.py`;
the DocTypes `Desktop Release` and `Desktop Update List` lie in `cloud_integrations`.

## Requirements

The ERP add-on with `custom_hr`: key phones, P364's changes started on a computer, the settings and the alerts. No other package.

## Reuse

For another product add one line to `products.py`, the same word to the `product` field of both DocTypes, and a reader that passes every case of
`integrations/desktop-client/update/internal/wcu/testdata/list-v2.json`.

## Configuration

`windows_update_alert_days` (7; 3 to 30), `update_approval_remind_days` (15; 7 to 30) and `windows_client_name` (ERP Desktop; up to 60 characters), all the administrators'. `desktop_updates_folder` (none: off) and `desktop_updates_product` (none: made of `windows_client_name`) in the site config, the operator's. `trusted_phones`, made by `first_phones`, goes into each product's own settings.

## Tests

`tests/test_desktop_updates.py`, `tests/test_desktop_updates_service.py`, `tests/test_desktop_updates_page.py` (needs Node), and Go's `approval_test.go` and `vectors_test.go`, which read the same example files.
`tests/desktop_update_vectors.py` writes the examples for every reader.

## Licenses

AGPL-3.0-or-later, as the repository. Nothing was copied from another project.

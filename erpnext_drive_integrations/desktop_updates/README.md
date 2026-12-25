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
| Published list | `published?product=windows`, copied to `update_url` | `published?product=thinclient`, copied to `latest.list` beside `latest.json` and `latest.json.sig` |

## The way of an update

1. A build on GitHub makes the package, the setup file and `release-<version>.json`, and prints a **code**.
2. An administrator, on their own signed-in computer: `add_release`, then `start_release` with a reason. They get P364's QR code.
3. On the key phone, today's app shows the text below, asks "Change this setting?" and takes the fingerprint. **Before that the
   person compares the version and the code with the build's page on GitHub, opened there and not through the ERP.**
4. The server checks the approval as a PC does, and offers the list (`published`). The update server copies it.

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

- **The owner's phone counts from the start:** the owner calls `first_phones` on their own computer. The answer goes into
  `config.json` as `trusted_phones`, so it reaches the PCs with the setup file. It can be made again until an update is approved.
- **Another administrator's phone** counts after `start_phones(add=...)` was approved on a phone that counts. Nobody lets
  themselves in. A new key phone of the same person is a new phone too.
- **A lost phone** goes with `start_phones(remove=<its code>)`. The PCs read that with their next check. If the update that is out was
  approved on that phone, `overview` says `phone_removed`: approve it again on another.
- The last phone cannot be removed. When every phone that counts is lost, each PC needs a new setup file.

## Calls (`api.py`)

| Call | Who | What |
|:--|:--|:--|
| `overview(product)` | an administrator's computer | builds, what is out, the phones' codes, the PCs' last checks |
| `first_phones(product, name)` | the owner's computer | the first list |
| `add_release(product, release)` | an administrator's computer | the text of a release file |
| `start_release(product, version, reason, paused, false_alarm, too_old_after, paused_below)` | the same, whose phone counts | asks for an approval |
| `start_phones(product, reason, add, remove)` | the same | asks for another list of phones |
| `published(product)` | everyone | the list, exactly as the PCs read it; 404 while there is none |
| `pc_told(machine_key, version, last_good, reason)` | the Desk on a Windows PC | how its updater is doing |

Status and "Cancel" on the computer, the screen and "Not me" on the phone are P364's own calls.

**Refusal codes:** `release_invalid`, `release_trial`, `release_exists`, `release_unknown`, `release_older`, `release_phones` (the
build trusts phones that are not known here), `pause_invalid`, `day_invalid`, `product_invalid`, `product_unknown`,
`product_off`, `field_not_possible`, `phones_invalid`, `phones_exist`,
`phones_missing`, `phone_not_trusted`, `person_invalid`, `approval_other`, `nothing_to_change`, `owner_only`, and those of P364.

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
Not told: a PC that has never had a good check (`overview` shows it with an empty date), one whose Desk no longer opens, and one that lies.

## Contents

`products.py` (what differs between the two), `rules.py` (lists, texts, the check; no Frappe), `service.py` (builds, approvals), `pcs.py` (the PCs), `api.py`;
the DocTypes `Desktop Release` and `Desktop Update List` lie in `cloud_integrations`.

## Requirements

The ERP add-on with `custom_hr`: key phones, P364's changes started on a computer, the settings and the alerts. No other package.

## Reuse

For another product add one line to `products.py`, the same word to the `product` field of both DocTypes, and a reader that passes every case of
`integrations/desktop-client/update/internal/wcu/testdata/list-v2.json`.

## Configuration

`windows_update_alert_days` (7; 3 to 30; the administrators'). `trusted_phones`, made by `first_phones`, goes into each product's own settings.

## Tests

`tests/test_desktop_updates.py`, `tests/test_desktop_updates_service.py`, and Go's `approval_test.go` and `vectors_test.go`, which read the same example files.
`tests/desktop_update_vectors.py` writes the examples for every reader.

## Licenses

AGPL-3.0-or-later, as the repository. Nothing was copied from another project.

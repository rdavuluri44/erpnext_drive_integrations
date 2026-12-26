# The Windows client: making, approving and publishing a version

**Status:** draft, applies when built (P198; the parts are tried with made-up keys and a stand-in app; never as a whole) · **Owner of this SOP:**
operator · **Last reviewed:** 26 December 2026

## Purpose

Every PC takes an update only when an administrator approved it on a phone. The build and the phone show the same code, and **only a person can compare
them.** Whoever approves without comparing gives all PCs whatever a server in wrong hands put there. A list that is not approved again in time stops updates
quietly.

~~The operator keeps a signing key and a spare, and signs each list with them (24 December 2026).~~ *Replaced* by the owner on 25 December 2026: "i dont want any
other keys apart from the one stored on the user phone". There is no key to keep, to lose or to change any more. Rules: guide
[updates approved on a phone](../guides/updates-approved-on-a-phone.md). The thin clients' own key stays as it is until the owner decides about them
([thin-client image](thin-client-image.md)).

## Who

- **Operator:** builds, puts files on the update server.
- **Administrator** whose phone counts: compares and approves. Any one is enough. It may be the same person as the operator.
- **Owner:** says "go" to each release; their phone is the spare.

## When

- **A:** each release: a new browser engine, a fix, a changed setting.
- **B:** a pause, or its end: [late browser fix](windows-client-late-browser-fix.md).
- **C:** without a release, every 45 days at the latest (an approval counts for 60).

## Before the first release

1. The phones that count are set up: on a test site the owner's, in production two, either one approves alone ([SOP](update-approval-phones.md)), and `trusted_phones` is in the private `config.json`.
2. **`update_url` is an address on the ordinary internet, at a name of its own:** not one of `hosts`, not a private address. A paused PC has lost the private
   way to the ERP and must still get the fix. Packing refuses the wrong kind; it cannot see what a name resolves to, so open it from a computer that is not
   on the private network.
3. Only the operator and the business system's timer can write to that place: `desktop_updates_folder` and `write_published`, every 5 minutes (guide, section 5).
4. **The approving person's sign-in name is in the public list** until the phone app is changed; the owner decides about that before the first real approval.

## Steps

**Everything the administrator does is on the page `/admin-updates`** (guide, section 3).

### A. A release

1. **Checks before:** the advisories of Electron, Chromium, Go, the Tailscale library and `golang.org/x/sys` ([advisories](security-advisories-and-adoption.md)).
   The first staff release needs Electron with Chromium 156.0.8078.159 or later (Electron 45.8.2 has it); the daily watch reports "no release to people" until the version we pin has it
   (`chromium_minimum`, `deployment/upstream-watch.json`). To change Electron: `integrations/desktop-client/app/electron.lock.json`, with the publisher's checksum (`SHASUMS256.txt` of its release), by
   pull request. **Raise `chromium_min` in the same file whenever Chrome fixes a critical flaw or one that is used in attacks**, and `chromium_minimum` of the
   watch with it. A release with an older engine is then refused when it is put together, and so is one whose `wc.exe` has Electron's switches set wrongly or belongs to another `app.asar`.
2. The checks on GitHub are green for the commit: "Windows client", "Windows client, install and update", "Windows client node".
3. Choose the version: always higher than the last (`1.2.3`; two to four numbers).
4. **Run the private repository's release workflow** with the commit and the version. It calls `.github/workflows/desktop-client-release.yml`. The
   result is `wc-1.2.3.zip`, `setup-1.2.3.exe` and `release-1.2.3.json`. It refuses settings without `sign_in_site` or `trusted_phones`, a missing licence
   notice and an old engine.
5. **Test first:** a trial build of the same commit on a test PC (below), as far as that goes: sign in, print, download, LocalSend, the keys, Close, Quit,
   restart. The owner says "go".
6. **The operator puts `wc-1.2.3.zip` on the update server first** and checks from outside that it downloads and its size fits. After the approval the list goes out by itself; the other way
   round PCs are told of a package that is not there (`package_missing`).
7. **The administrator opens the run on GitHub itself,** by typing the address or from their own bookmark, never by a link the business system or a message
   gave, and writes down **version and code**. Then, on their own signed-in computer, opens `/admin-updates`, adds `release-1.2.3.json` with "Choose file", compares the code there too, and starts the approval with a reason. The
   reason stays in the business system; the published list always says "Approval of updates".
8. **On the phone:** compare the version, the code (all 16 characters) and the line "Pause" with the note. The same: fingerprint. **Anything different: "Not me", and
   nothing else.** Then treat the business system's server as broken into.
9. Within about 5 minutes the new `updates.list` is on the update server. Look at it from outside, and at a test PC: it takes the update.
10. Put `setup-1.2.3.exe` and its SHA-256 where installers get them ([installing](windows-client-install.md)).
11. Keep the last two packages in the published place and every package in the release archive (GitHub deletes the run's files after 30 days). Put the next
    approval in the calendar: 45 days from now.

**A last day for old versions** (`too_old_after`) only when they must stop, for example before a change of the server: people then cannot work until they update.
It stands on the phone as a line of its own.

**A trial build is not a release.** For our own test PCs, the workflow's `trial_phones` or `update\build.ps1 ... -Trial -TrialPhones <file>` takes any engine and says so loudly. It is
approved with a throw-away key (`testphone new`, outside every checkout; `testphone approve`), which counts for the channel `trial` only: delete it after the
test. **The two never mix:** a PC refuses the other kind's list, package and setup file. To change a PC from one to the other, remove the program first. Never
give a trial build to staff.

PCs look every 4 hours. The person is told and restarts when it suits them; otherwise the update is finished at the next start.

### C. Approving the same version again

1. In the last days `/admin-updates` asks for it ("Approve version 1.4 again before ..."), and the administrators get the same as an alert. Start it there. Earlier than that: `start_release` with the same version. The code is the same as in the release record: compare it with that.
2. The new `updates.list` goes out by itself; look at it from outside.
3. **During a pause** ask for the pause again ([late fix](windows-client-late-browser-fix.md)); without it the server refuses the same version (`pause_invalid`). If the list had a last day, give it again. The lowest good
   version is carried on by itself.

The page and the alert remind from 15 days before the end (`update_approval_remind_days`, 7 to 30). Keep the calendar entry too: the alert needs the business system's daily job.

## Checks

- A test PC's `update.log` shows no `list_` or `approval_` code; its installed version is the new one; `update-status.json` in the program's folder says `"reason": "ok"`
  and the right `channel`.
- The page: the version that is out and the phones. `overview`: the PCs' last checks. A PC with an **empty** date never had a good check; it raises an alert after 7 days from its approval.
- From outside, `updates.list` and the package answer with `https` and without a redirect to another host.
- Who can read the published list there: it holds the approving person's sign-in name.

## Record

The release record: version, commit, code, Electron and Chromium version (in the build's summary), SHA-256 of package and setup file, who compared and approved, the end of the 60 days, whether it
pauses, the advisories checked, the test PC's result, the previous version.

## When it goes wrong

- **The code on the phone differs from GitHub's:** "Not me". Do not try again. Take the business system off the network, look for what was changed, and approve nothing
  until that is clear. PCs run on with the version they have.
- **The new list does not appear on the update server:** run `write_published` by hand and read its answer. `off`: the setting is missing. An error: the folder is not there or not writable.
- **`list_expired`** on the PCs: section C. The program goes on working; it only gets no updates.
- **`phone_removed` in the overview:** the update that is out was approved on a phone that no longer counts. Section C, on another phone.
- **`phone_not_trusted`:** your phone does not count: [adding a phone](update-approval-phones.md).
- **`release_phones`:** the build's `trusted_phones` are not known to the business system. Build again with the right settings.
- **`chain_broken` or `approval_unknown` on a PC:** its settings hold phones the present list does not come from. It needs the present setup file.
- **A new version does not start:** the PC goes back to the previous one by itself after two starts. Release a higher version; the failed one is not offered again.
- **A bad version starts but works badly:** the list never offers a lower version. Build the previous code with a higher version number and release that.
- **`list_not_yet`, `approval_clock`:** the PC's clock is wrong.
- **"REFUSED: the browser engine is Chromium ...":** older than `chromium_min`. Take a newer Electron. Never lower the number to get a release out; the owner decides what
  happens until Electron has the fix ([late fix](windows-client-late-browser-fix.md)).
- **`package_channel`, `other_channel`:** a trial build and a release were mixed.
- **A list nobody approved is published:** no PC takes it. Find out who can write to the update server.
- **A PC did take a program that is not ours:** a phone approved it. Take the PC off the network and set Windows up again; remove that phone; tell the owner.

## Private companion

The release workflow and its settings, the publishing place and who can write to it, the archive, the calendar entry, whose phones count.

# Installing, updating and removing the Windows client (P198)

One small Go program does four jobs: the setup file, the starter, the updater and the remover. For one Windows user,
without administrator rights, and it asks nothing. Written with AI assistance (Claude).

**Why not Velopack** (looked at on 24 December 2026, version 1.2.161, `src/bins/src/commands/apply_windows_impl.rs`): its
helper shows a progress window, asks Windows for administrator rights when it cannot write, and switches with two
renames; between them there is no program folder, and its own message for a failure there is "the app was left in a
broken state". It then deletes the old version, so nothing can go back by itself, and it checks no signature. The one
library used here is `golang.org/x/sys` (BSD-3-Clause), at the node's version.

## What it does

- **Setup file:** checks its package, unpacks it, adds autostart, the Start menu entry and the entry in Windows' list of
  installed apps, and starts the app. Run again, it repairs; a newer one updates, and while the app is open it only gets
  the update ready; an older one changes nothing.
- **Update:** the phone's approval, date, product, channel, serial; then the package's size and SHA-256; then every name in the
  archive; then it is unpacked beside the running version, each file flushed to the disk. Before the
  switch the approved list is read again, the version's folder must come from the package with the SHA-256 in it, and every
  file is read again; then one small file (`current.json`) is replaced in one step. So the power may go at any moment.
- **A new version is on trial** until its window has shown and stayed for 5 seconds (90 seconds at most). After two starts
  without that, the previous version is back by itself. The failed one is offered again only when a newer one is
  published, or when the running one is too old to go on.
- **A pause.** Two fields of the approved list make `paused.json`, and the app shows its page "paused" instead of the Desk:
  `"paused": true` pauses every version, and `"paused_below": "1.2.3"` every version older than that one, the lowest good
  version. The second stays in every later list, so a PC that was off during the pause, or was set up from an old file, is
  paused by its first check. It goes by the version that runs: a PC goes on once a good version runs there, and is paused
  again if the old one comes back. Updates still install.
  Only a newer good list changes this. One that nobody approved, one that is older, past its date or not reachable changes nothing, neither
  way, so a pause does not end after 60 days either. A list that ends `paused` without `paused_below` ends it for every
  version: that is a false alarm. With a fix the ERP always names the lowest good version. A setup file decides nothing. What the list said, and its serial, are kept in
  both `state.json` and `paused.json`, so a PC that loses one of them stays paused and still refuses older lists.
  Limits: a PC first has to read the list, about 2 minutes after its start. **An update server, or whoever stands in front of
  it, can hold back a pause, but cannot make one.** The rule in the network is the control that does not depend on it.
- **A waiting update** is also finished when the program starts next time, for example after a restart of the PC.
- **Removal** takes away the programs, the app's data in `data\`, the autostart and the entries. Files in the person's
  Downloads stay.

## Every way into an update, and every answer

The rule behind all lines: until the updater has said yes nothing is closed, and the running version and the person's work are as they were.
"Waits" means: `update-ready.json` and the new version's folder stay, and the next start or press installs it. "Fetched again": `update-ready.json` is
gone, and the next check brings the version anew. Trials: **T** `internal/wcu/*_test.go`, **I** `tests/e2e.ps1`, **R**, **O**, **F** the parts `restart`, `paused`
and `fix` of `../app/tests/e2e/check.py`, **P** `../app/tests/e2e/package.ps1` (the real app with the real updater), **N** `../app/tests/unit/node.test.js`.

**1. "Restart now" in the Desk** (`apply`)

| Answer | The person sees | On the disk | Trial |
|:--|:--|:--|:--|
| unsaved work at the press | the page "You have unsaved work"; the updater is not started yet | waits | R |
| yes | the window goes, the new version comes | switched | R, I |
| "Close anyway", and then a no, no answer or an updater that was ended | the box as below; the work is still there, and the next "Restart now" or "Quit" asks about it again | as for that no | R |
| yes, but there is unsaved work again since the press | the same page again; the updater is ended first. "Keep working": as before. "Close anyway": asked anew | waits | R |
| no, 10 the disk is full (the real updater writes nothing before its yes, so this comes only in the trial) | box "The disk is full. Nothing was changed.", the Desk stays | waits | R |
| no, 12 damaged | box "The file is damaged. Nothing was changed." | fetched again | R, T |
| no, 13 a file is held for more than 2 seconds in all | box "The program is still open. Restart the PC." | waits; held at every look for a day: fetched again, once a day at most | R, I, T |
| no, 14 another updater works for more than 30 seconds | box "An update is running. Try again in a minute." | waits | R, T |
| no, any other cause (11 cannot come here: nothing is fetched) | box "It did not work. Nothing was changed." | waits; `nothing_ready`, `older` or `version_unsigned`: fetched again if it is still wanted | R, T |
| nothing for 60 seconds in which the PC is awake | the same box; the updater is ended | waits | R, N |
| the updater is gone or does not start | the same box | waits | N |
| the program is closed, or Windows ends the session, before the yes | it closes and stays closed; the updater is ended | waits | R |
| the program crashed before the yes | nothing; the yes reaches nobody, so the updater stops (`app_gone`) | waits | T |
| the PC slept | sleep does not count for the 60 seconds, and a yes that lies there is read before the time is over | as for that yes or no | N |
| a second press | nothing more; one updater, one answer | as for that answer | R |
| the page is left meanwhile and wants to stay | the engine's question about unsaved work; the updater is ended first. "Close anyway": asked anew. "Keep working": as before | waits | R |
| after the yes something fails | the program closes and the earlier version starts; the updater's box says the cause if it is known | the earlier version stays; waits, or is fetched again if damaged | T |
| after the yes the new version does not come up twice | the earlier version, and "The update did not work. The earlier version is back." | the earlier version | I, T |

**2. "Update now" and "Try again" on the page "too-old"** (`check`, then `apply`)

| Answer | The person sees | On the disk | Trial |
|:--|:--|:--|:--|
| the check fails and nothing waits: 10, 11, 12, 13, 14 or another cause | the sentence on the page, and "Try again" | as before | O |
| the check fails and an update waits already | no sentence about the check: it goes on with that update, as in 1 | as in 1 | |
| the check finds nothing newer | "It did not work. Nothing was changed.", and "Try again" | as before | |
| the check has something, then a yes or a no | as in 1, with the sentence on the page instead of a box | as in 1 | O, P |
| a second press while it works | nothing more; one updater, one answer | as for that answer | |
| the check brings a list by which this version may go on | the Desk comes back; from then on as in 1, with a box | as in 1 | |
| closed, crashed, slept, no answer | as in 1; during the check no time runs, a download may take long | as in 1; a cut-off download begins anew | T |

**3. The start** (`wc.exe`; no app is there that could answer)

| What happens | The person sees | On the disk | Trial |
|:--|:--|:--|:--|
| a version waits and is good | the new version | switched | I, T |
| a file is held | the earlier version starts, nothing is said | waits | T |
| damaged | the earlier version starts, nothing is said | fetched again | T |
| an old program does not end | the earlier version, and "The program is still open. Restart the PC." | waits | T |
| the disk is full, and an update waits | the earlier version starts, and "The disk is full. Nothing was changed." | waits | T |
| the disk is full, and a new version is on trial | nothing starts, "The disk is full. Free some space." | as before | T |
| an updater works for more than 30 seconds | "An update is running. Try again in a minute." | as before | T |
| a second start while the program runs | its window comes to the front; no update | waits | F |

**4. A pause** (the app asks by itself: `apply --quiet`, once for each good check)

| Answer | The person sees | On the disk | Trial |
|:--|:--|:--|:--|
| yes | the page "paused" goes, the new version comes, put away if it was | switched | F, P |
| no, whatever the cause; no answer; the updater is gone | the page "paused" stays, no box | as in 1 | F |
| the pause ends while the updater looks | the Desk comes back; the updater is ended, and nobody is asked, because nobody pressed anything | waits, and the Desk offers it | R |
| "Update now" is pressed meanwhile (also too old) | the same updater goes on, and a no is said on the page | as in 1 | |
| closed, crashed, slept | as in 1 | as in 1 | |

**5. The check in the background** (every 4 hours, `check`): nothing is seen, whatever the answer; it closes nothing. A good one makes the
Desk offer the update. A no leaves its code in `update-status.json`. The program may end or the PC may sleep meanwhile: a cut-off
download begins anew. (T, F)

**6. The setup file**

| What happens | The person sees | On the disk | Trial |
|:--|:--|:--|:--|
| the program is closed | the new version starts | switched | I, T |
| the program is open | it stays open, and the Desk offers the update; then as in 1 | waits | I, T |
| a no before anything was closed | the box with its cause; the program stays open | as before | I, T |
| a check runs at that time | room and channel are looked at first; then the program is closed, and a no after that never says that nothing was changed | the earlier version, or the new one | T |
| an updater works for more than 30 seconds | "An update is running. Try again in a minute." | as before | T |
| started with `--quiet` | nothing | as above | I |

Not tried, but only read: the lines without a trial. The PC's sleep is tried as a program that stands still past the limit.

## The program's folder, and what the app reads

`%LOCALAPPDATA%\Programs\<product>\`:

| Name | What |
|:--|:--|
| `wc.exe` | the starter. Autostart (`wc.exe --autostart`) and the Start menu point here; it hands its words on to the app |
| `versions\<version>\` | the app: `wc.exe` (Electron), `resources\app.asar`, `pages\`, `wc-node.exe`, `update.exe`, `config.json`. Never write here |
| `data\` | **for the app and the node** (browser profile, node state). Anything put elsewhere is not removed |
| `update-ready.json` | `{"version":"1.2.3"}`: a checked update waits for a restart |
| `too-old.json` | `{"version":"1.2.3","after":"2027-01-31"}`: from the day after `after`, versions older than `version` stop |
| `paused.json` | the version that runs is paused. Only that it is there counts, the rest is the updater's; read it at the start and after each check |
| `update-status.json` | what runs and whether updates still arrive, see below; for the app and the Desk |
| `current.json`, `state.json`, `waiting.list`, `phones.json`, `update.log` | the updater's own; the log holds times, versions and codes only |

From `versions\<version>\` the app finds the others at `..\..\`. The app:
- calls its neighbour `update.exe check` now and then. It answers with one line, `{"result":"none"}`,
  `{"result":"ready","version":"1.2.3"}` or `{"result":"failed","code":"..."}`, and ends with 0, or for failed with the cause:
  10 the disk is full, 11 no connection, 12 damaged, 13 still open, 14 another one runs; 1 and every other number: none that is known. The app shows the text by that number;
- calls `update.exe apply` after its own question about unsaved work. `update.exe apply --quiet` is the same without
  a person who asked for it: when the update does not come, no box says so. After 10 seconds what is left
  is ended. With `WC_UPDATE_ANSWER=1` in its environment it
  first writes the line `{"result":"yes"}` when it is about to switch, and only then the app ends itself. Without that line nothing was changed, and
  the app stays open. A yes that nobody reads changes nothing either (`app_gone`). For 10 seconds after the yes nothing is changed, so the app can still end the updater, as
  it does when there is unsaved work again. A failure after the app has ended starts it again by itself. App and updater always come from the same folder, so neither meets an older one;
- starts both outside any job object that ends them together with the app;
- sets its Windows id (`SetCurrentProcessExplicitAppUserModelID`) to `product`: notifications and a taskbar pin need it.

## A PC that gets no updates (`update-status.json`)

Whoever controls the update server cannot give a PC anything that no administrator approved on a phone, but can keep it on an old version. So
every check, good or failed, and every start writes this file. No screen shows it. The Desk reads it
through the node (`GET /updates/status`) and tells the ERP, which alerts the administrators (`desktop_updates/pcs.py`):

`{"version":"1.2.3","channel":"stable","paused":false,"offered":"1.2.4","list_issued":"2027-01-10T11:00:00Z","last_good":"2027-01-10T12:00:00Z","last_try":"2027-01-10T16:00:00Z","reason":"network"}`

| Field | What |
|:--|:--|
| `version`, `channel` | what was started last; `trial` is a build that no ordinary PC should have |
| `paused` | whether the PC knows of a pause |
| `offered`, `list_issued` | the version in the last list that was good, and when that list was made |
| `last_good` | the last check in which everything went well, the download of a new version included; empty for never |
| `last_try`, `reason` | the last check: `ok`, `version_failed` (the offered version did not come up here), `not_checked`, or a code below |

Times are the PC's own clock, in UTC. An old list that is still in date looks good to the PC. Only the server that
collects these files can see that: it compares `version` and `list_issued` with what was really published.

## Settings (`config.json`, from the deployment's private profile)

| Setting | Default | Allowed |
|:--|:--|:--|
| `product` | none | 2 to 40 letters, digits, `.`, `_`, `-`; the folder, the registry entries and the Windows id. Never change it later |
| `name` | none | up to 60 characters; the name in the Start menu and in the list of installed apps |
| `publisher` | none | up to 60 characters |
| `update_url` | none | the `https` address of `updates.list`; the package lies beside it. On the ordinary internet, at a name of its own: a name of `hosts` or a private network's address is refused, because the updater does not go through the node and a paused PC has lost the private way to the ERP |
| `update_channel` | `stable` | small letters, digits, `-`, up to 20; `trial...` belongs to trial builds and is refused. A test site's builds need `test`: the ERP there signs for that channel only |
| `trusted_phones` | none | the phones whose approval counts, as the ERP gives them (`first_phones`, later `config` of `overview`): `owner`, and at most one `admin` and one `helper`, all different P-256 keys. Without `admin` only for the channels `test` and `trial` (`config_phones`) |

## Who approves an update: a phone, and no key of ours

**What the approval protects against:** the download server and the network. Whoever controls either cannot give a PC a
program that no administrator approved. **It does not protect against a program that runs as the same Windows user:** the
client is installed in that person's own folder, without administrator rights, so such a program can change its files, the
manifests, `config.json` with the trusted phones, and the updater itself. Reading each file again before the switch
finds damage, not such a program.

There is no signing key on a server, on GitHub or on a computer. The phone app signs every settings change with the key in
the phone's secure chip, after the fingerprint. An update is approved in the same way, and the PC checks that signature by
itself (`internal/wcu/approval.go`):

1. The published file is `wc-update-v2`, then one line with the approval and the chain of phones, then the exact list.
2. The phone signed a text. The PC makes the same text out of the list and compares: product, version, the package's short
   code, the channel, any pause, any last day, and the SHA-256 of the whole list. So nothing in the list can differ from what
   the phone was given to show. It also compares the call, the page, that it was started on a computer, and the request.
3. The signature must come from a phone the PC trusts: those in `config.json`, or of a later list of phones. Updates count from `owner` and `admin`,
   never from `helper`. Each later list is signed by the `owner` of the list before it and names that one; the PC goes along this chain, keeps the newest list
   (`phones.json`) and never goes back. One other step counts: `owner` replaced and nothing else, signed by `admin` and `helper`, 24 hours after the later signature and after this PC first read it, unless one of the three
   phones of the list before stopped it. `phones.json` keeps that moment and how long it is ago, by the time since Windows started, so a changed clock shortens nothing. It also keeps from when the new phone counts by the two signatures: a list of phones that it signed before that is refused, however late a PC reads it, and so is a second replacement signed before that. After those hours, the first file without a stop makes the change final: no stop counts on that PC any more. After a list with `admin` none without counts.
   A removed phone counts no more, also for an update that waits already.
4. An approval counts for 60 days. A date more than a day ahead, a clock difference above a day and a serial from the future
   are refused. DER signatures and the 64-byte form are both read; a name twice, bytes behind the end or another spelling
   of the list are refused.

The **short code** (`7F3K-92QM-4T6P-XW2H`) is the first 80 bits of the package's SHA-256. The build prints it, the phone shows it:
**the person compares the two, with the build's page opened on GitHub itself.** That comparison is what protects the PCs when the ERP
is in wrong hands, see [the ERP module](../../../erpnext_drive_integrations/desktop_updates/README.md).

A setup file has no approval in it: the person who starts it decides for that PC, and Windows shows it as any other
program. Every later update of that PC needs the phone.

**The owner's phone lost, and the other two cannot help:** the owner begins a new list in the ERP, and each PC needs the new setup file, started over the old version. **Only a setup file does this:** its list goes into `phones.json` when
its serial is higher. An update's `config.json` never changes the phones, and one whose list this PC's own does not come from is refused (`package_phones`). Steps: [the ERP module](../../../erpnext_drive_integrations/desktop_updates/README.md).

## Making a release

1. Once: the owner makes the first list of phones in the ERP; it goes into the private `config.json` as `trusted_phones`.
2. `build.ps1 -App <the app's package> -Config <config.json> -Version 1.2.3 -Out <folder>` (`-Logo` and `-Icons` for a
   client's own), best on GitHub: `.github/workflows/desktop-client-release.yml`, called from the private repository.
   It builds the node with the command in [the node's README](../node/README.md), and refuses a `wc-node.exe` with other
   build tags or with a console window. It also refuses an `approval_url` that is not a full `https` address (with its
   path) on the Desk's own origin, and `hosts` without the Desk's name and port, and a
   `sign_in_site` that is missing, not `https://name`, or not in `hosts`. `chat_site` (one of `sites`) and `call_server`
   (`100.x.y.z:port`, from 100.64.0.0/10) come together, or not at all for a release without calls.
   It refuses the keys of `../app/config.example.json` in `trusted_phones` (`example_keys`), but for the channel `test` and a trial build.
   It writes `name`, `publisher` and the version into the file properties of our own three programs, and reads them again.
   **It refuses a browser engine older than `chromium_min` in `../app/electron.lock.json`**. What counts is
   the version inside `wc.exe`. Raise `chromium_min` whenever Chrome fixes a critical or an exploited flaw.
   It also refuses, for a release and for a trial build: a `wc.exe` whose Electron switches (fuses) are not as section 21 of the
   [contract](../CONTRACT.md) wants them, or which does not name the fingerprint of the `resources\app.asar` beside it; files of
   CEF, Electron's own start program and debugging files in the app's folder.
   It writes `wc-1.2.3.zip`, `setup-1.2.3.exe` (for new PCs) and `release-1.2.3.json`, and prints the code.
3. Put the package beside `updates.list`, in the folder of `update_url`.
4. Give `release-1.2.3.json` to the ERP and approve it on the phone. The ERP then offers the new `updates.list`
   (`desktop_updates.service.write_published`), so the package has to be on the update server before.
5. Before 60 days are over, approve the same version again. The code stays the same.

**A pause**, for example when the browser engine that is out turns out to have a critical flaw, is one more approval of the
version that is out, with `paused`. It needs no package and no build. PCs read it at their next check, within 4 hours. A PC that
has read it stays paused, also after 60 days; for PCs that come later it must be approved again before. A newer version ends it,
and the ERP then carries that version in `paused_below` through every later list; `false_alarm` ends it for the same version.

`too_old_after` is not needed for a pause. It is for versions that are not dangerous but must go by a certain day, for example
before the server changes: the PC knows the day beforehand, and it also counts when the PC cannot reach the update server then.

**A trial build**, for our own test PCs only: `build.ps1 ... -Trial -TrialPhones <phones-trial.json>` takes any
engine and says so loudly. Its channel is `trial`, whatever the settings say, and its files are `wc-trial-1.2.3.zip`,
`setup-trial-1.2.3.exe`, `release-trial-1.2.3.json` and `updates-trial.list`, which may lie beside the release's. The ERP refuses it. It is
approved with a throw-away key instead: `testphone new` makes one outside every checkout, `testphone approve` writes the list.
That key counts for the trial channel only; delete it after the test. A PC refuses the other channel's list,
a package of the other channel in its own list, and the other channel's setup file. To change a PC from one to the other,
remove the program first. (This is not the trial of a new version above.)

**Size** (measured on 26 December 2026 with Electron 45.8.2 and a small stand-in for the node): 174 MB package and 386 MB on the
disk with all of Electron's languages, 159 MB and 336 MB with `locales\en-US.pak` only; the real node comes on top. Twice
that on the disk with the kept previous version. Unpacking took 6 seconds on a laptop with an SSD, and reading every file
again before the switch 1 to 2 seconds, virus scanner included.
**Every update is a full download.** Between Electron 45.8.1 and 45.8.2 the changed files are 137 of the 159 MB, because nearly all
is in one program, so sending only changed files saves 14 percent. Sending the changed parts inside a file was measured
for CEF, where it saved less than a third (79 instead of 111 MB). Neither is worth a second way that can fail.

## Electron: one program, many processes

- `versions\<version>\wc.exe` is Electron under our name. Its helpers (graphics, pages, network, crash reports) are the same file,
  started with `--type=...`. Only a `wc.exe` without that word counts as "the app runs": helpers that a crash left behind do not
  keep an update from being finished or a new version from being watched.
- Before a switch **everything** that runs from `versions\` has ended: the app gets its 10 seconds, then what is left is ended, helpers
  and node too. A version's folder is never written to again, so a program that still ran could not be half old and half new.
- The first Electron version replaces the last one with CEF like any other update: that one stays as the way back and is
  removed after the next version runs.

## Where the name and the publisher show

| Place in Windows | Comes from |
|:--|:--|
| Start menu, search, pinned icon, the name above a notification | the Start menu entry's file name, `name`. Windows finds it by the app's id, `product` |
| list of installed apps | `name`, `publisher` |
| file properties, Task Manager, autostart list, the firewall's question | `name` and `publisher` in each program |
| the icon beside the clock | `name`, read by the app |

A new `name` reaches the Start menu with the next update. The `product` stays as it is. The warning Windows may show for a
downloaded setup file says "unknown publisher" whatever is set here: only a Windows signing certificate changes that.

## Codes (log only, never on a screen)

- **List:** `list_missing`, `list_too_large`, `list_damaged`, `list_invalid`, `list_product`,
  `list_channel`, `list_serial` (older than one already seen), `list_expired`, `list_not_yet` (or the PC's clock is wrong)
- **Approval:** `approval_unknown` (no phone that counts signed it), `approval_other` (signed for another list, call or
  request), `approval_damaged`, `approval_clock` (the phone's clock is more than a day wrong), `chain_broken` (the lists of
  phones do not follow from the one this PC knows)
- **Download:** `not_https`, `redirect` (to another host), `network` (no connection, or it broke off),
  `server_wrong` (reached, but its certificate or its answer is not right), `package_missing`, `package_size`,
  `package_checksum`, `disk`, `disk_full`, `file_in_use` (another program holds one of our files)
- **Package:** `package_damaged`, `package_unsafe`, `package_incomplete`, `package_product`,
  `package_phones` (an update that brings other phones), `package_channel`, `other_channel` (a trial's setup file over a release, or the reverse)
- **Settings:** `config_missing`, `config_damaged`, `config_invalid`, `config_phones`
- **Switching:** `nothing_ready`, `app_gone` (the app ended before the yes), `version_incomplete`, `version_damaged`, `version_unsigned` (the folder is
  not from the package in the approved list, or that list is gone), `older`, `still_running`, `start`, `register`,
  `busy`, `not_installed`, `windows_too_old` (Windows 11 23H2 is needed), `unexpected`

**The texts** for a person are in `internal/wcu/texts.go` and nowhere else in this module, with the codes that name a cause. `update.log` keeps the code.

## Tests

- `go test ./...`: everything above with small stand-ins, in a temporary folder. For each job the program is ended at every
  single step and the work goes on afterwards. It changes nothing on the PC and shows nothing. Not covered: a disk that
  loses what it said it had written.
- `tests/release.ps1`: `build.ps1` with the real node and a stand-in app; it installs nothing. `cmd/testapp` makes the stand-in's folder as the
  app's build leaves the real one, and takes a real `electron.exe` too.
- `tests/e2e.ps1`: a real installation with a stand-in app, with a small disk that is full, a damaged setup file, a file in use, no network and a version that does not start, on GitHub's Windows only (`desktop-client-update.yml`).

**What it does not protect against:** a program that runs as the same person can change this folder, as it can change
anything of that person. And the setup file itself is not signed for Windows, which may warn about it.

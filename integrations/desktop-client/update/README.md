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
- **Update:** list, signature, date, product, channel, serial; then the package's size and SHA-256; then every name in the
  archive; then it is unpacked beside the running version, each file flushed to the disk. Before the
  switch the signed list is read again, the version's folder must come from the package with the SHA-256 in it, and every
  file is read again; then one small file (`current.json`) is replaced in one step. So the power may go at any moment.
- **A new version is on trial** until its window has shown and stayed for 5 seconds (90 seconds at most). After two starts
  without that, the previous version is back by itself. The failed one is offered again only when a newer one is
  published, or when the running one is too old to go on.
- **A pause.** Two fields of the signed list make `paused.json`, and the app shows its page "paused" instead of the Desk:
  `"paused": true` pauses every version, and `"paused_below": "1.2.3"` every version older than that one, the lowest good
  version. The second stays in every later list, so a PC that was off during the pause, or was set up from an old file, is
  paused by its first check. It goes by the version that runs: a PC goes on once a good version runs there, and is paused
  again if the old one comes back. Updates still install.
  Only a newer good list changes this. One that is unsigned, older, past its date or not reachable changes nothing, neither
  way, so a pause does not end after 60 days either. A list that ends `paused` without `paused_below`, and offers a newer
  version, counts as if it named that version. A setup file decides nothing. What the list said, and its serial, are kept in
  both `state.json` and `paused.json`, so a PC that loses one of them stays paused and still refuses older lists.
  Limits: a PC first has to read the list, about 2 minutes after its start. **An update server, or whoever stands in front of
  it, can hold back a pause, but cannot make one** (unless it has the key, see "A change of keys"). The rule in the network is the control that does not depend on it.
- **A waiting update** is also finished when the program starts next time, for example after a restart of the PC.
- **Removal** takes away the programs, the app's data in `data\`, the autostart and the entries. Files in the person's
  Downloads stay.

## The program's folder, and what the app reads

`%LOCALAPPDATA%\Programs\<product>\`:

| Name | What |
|:--|:--|
| `wc.exe` | the starter. Autostart (`wc.exe --autostart`) and the Start menu point here; it hands its words on to the app |
| `versions\<version>\` | the app: `wc.exe`, `wc.dll`, `pages\`, `wc-node.exe`, `update.exe`, `config.json`. Never write here |
| `data\` | **for the app and the node** (browser profile, node state). Anything put elsewhere is not removed |
| `update-ready.json` | `{"version":"1.2.3"}`: a checked update waits for a restart |
| `too-old.json` | `{"version":"1.2.3","after":"2027-01-31"}`: from the day after `after`, versions older than `version` stop |
| `paused.json` | the version that runs is paused. Only that it is there counts, the rest is the updater's; read it at the start and after each check |
| `update-status.json` | what runs and whether updates still arrive, see below; for the app and the Desk |
| `current.json`, `state.json`, `waiting.list`, `update.log` | the updater's own; the log holds times, versions and codes only |

From `versions\<version>\` the app finds the others at `..\..\`. The app:
- calls its neighbour `update.exe check` now and then. It answers with one line, `{"result":"none"}`,
  `{"result":"ready","version":"1.2.3"}` or `{"result":"failed","code":"..."}`, and ends with 0, or 1 for failed;
- calls `update.exe apply` after its own question about unsaved work, and then ends itself. After 10 seconds what is left
  is ended. A `failed` within 2 seconds means that nothing was changed; a later one starts the app again by itself;
- starts both outside any job object that ends them together with the app;
- sets its Windows id (`SetCurrentProcessExplicitAppUserModelID`) to `product`: notifications and a taskbar pin need it.

## A PC that gets no updates (`update-status.json`)

Whoever controls the update server cannot give a PC anything that we did not sign, but can keep it on an old version. So
every check, good or failed, and every start writes this file. No screen shows it; the app or the Desk passes it on:

`{"version":"1.2.3","channel":"stable","paused":false,"offered":"1.2.4","list_issued":"2027-01-10T11:00:00Z","last_good":"2027-01-10T12:00:00Z","last_try":"2027-01-10T16:00:00Z","reason":"network"}`

| Field | What |
|:--|:--|
| `version`, `channel` | what was started last; `trial` is a build that no ordinary PC should have |
| `paused` | whether the PC knows of a pause |
| `offered`, `list_issued` | the version in the last list that was good, and when that list was signed |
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
| `update_channel` | `stable` | small letters, digits, `-`, up to 20; `trial...` belongs to trial builds and is refused |
| `update_key` | none | the public half of the signing key, base64 |
| `update_key_spare` | none | a second one, whose private half is kept apart for the day the first is lost |

When signing: `--expires-days` 60 (1 to 365), after which PCs refuse the list until it is signed again;
`--too-old-after` none (a day); `--serial` the clock's seconds (never lower than the last).
`--last` the list that is published now (without it, the one in `--out`), or `--first` when there is none yet: signing does not
go on without one of them. `--paused-below` stays as in that list. `--last-key` (`build.ps1 -LastKey`) names the old public
key when the package's settings no longer name the key that the last list is signed with. It counts for reading that list only.

## Making a release

1. Once: `pack keygen --out <folder outside every checkout>`. The private key stays with the operator, as the thin
   clients' signing key does; the line it prints goes into the settings. Make the spare one the same way, and keep it apart.
2. `build.ps1 -App <the app's package> -Config <config.json> -Version 1.2.3 -Out <folder> -Key <key file>`
   and `-Last <our own copy of the published updates.list>`, or `-First` for the very first release
   (`-Logo` and `-Icons` for a client's own). It refuses a key that does not fit the settings.
   It builds the node with the command in [the node's README](../node/README.md), and refuses a `wc-node.exe` with other
   build tags or with a console window. It also refuses an `approval_url` that is not a full `https` address (with its
   path) on the Desk's own origin, and `hosts` without the Desk's name and port, and a
   `sign_in_site` that is missing, not `https://name`, or not in `hosts`. `chat_site` (one of `sites`) and `call_server`
   (`100.x.y.z:port`, from 100.64.0.0/10) come together, or not at all for a release without calls.
   It writes `name`, `publisher` and the version into the file properties of our own four programs, and reads them again.
   **It refuses a browser engine older than `chromium_min` in `../app/cef.lock.json`**, and so does signing. What counts is
   the version inside `libcef.dll`. Raise `chromium_min` whenever Chrome fixes a critical or an exploited flaw.
3. Publish `wc-1.2.3.zip` first and `updates.list` last. `setup-1.2.3.exe` is for new PCs.
4. Before 60 days are over, sign again: `pack sign --package wc-1.2.3.zip --key <key file> --engine
   ../app/cef.lock.json --last <the published updates.list> --out <folder>`. If the engine has become too old
   since, this is refused: make a new release.

**A pause**, for example when the browser engine that is out turns out to have a critical flaw:
`pack pause --list <the published updates.list> --config <config.json> --key <key file> --out <folder>`, then publish only the
new `updates.list`. It is the same list, version and package, signed again as paused, so it needs no package and works with an
engine older than `chromium_min`. Use our own copy of the list: the tool prints its version and date. PCs read it at their
next check, within 4 hours. It counts for 60 days (`--expires-days`); a PC that has read it stays paused after that, but for PCs
that come later it must be made again before. `--trial` with `updates-trial.list` pauses the trial builds.

**To end a pause**, sign a newer version with the paused list as `--last`. The tool writes that version into `paused_below`, and
carries it into every later list by itself; it prints it at each signing. Give it the list that is really out: with an older
copy the tool cannot know of the pause. Only these change it:

| Option of `pack sign` | What it does |
|:--|:--|
| `--false-alarm` | signs the paused version again as good. PCs with it go on at their next check |
| `--paused` | a version that stays paused itself |
| `--paused-below 1.2.3` | another lowest good version, for example when a flaw is found late. Never above the version that is signed |
| `--paused-below none` | no lowest good version any more. Lowering is said loudly |

`-TooOldAfter` is not needed for a pause. It is for versions that are not dangerous but must go by a certain day, for example
before the server changes: the PC knows the day beforehand, and it also counts when the PC cannot reach the update server then.

**A change of keys**, planned or because one is lost: PCs take only the keys in the settings they have, so the release that
brings the new settings is signed with a key that is in both, the old settings and the new ones. The tool cannot check this:
it knows the new settings only. To replace both keys, make two releases. When the published list is signed with the key that
goes, give that key's public half as `--last-key`. Never use `--first` for this: it forgets a pause and the lowest good version.

With `--last-key` the tool prints the last list beside the new one: version, date, serial, `paused`, `paused_below`. When our own
copy lies in `--out` and `--last` is not the same file, byte for byte, it says so and stops; `--last-differs` goes on: stop and ask before using it. Without
a copy there it cannot compare, and says that.

**When a key may be stolen**, `--last` is our own copy only, never a file from the server: the thief can sign a list without the
pause or the lowest good version, and the tool would carry that on. Until a PC runs the version with the new settings, it
takes everything the stolen key signs. Alone that reaches no PC. Together with the place of `update_url` (its server, or its name and
certificate) the thief can:
- install any program and run it with the rights of the person at the PC. Such a PC is not repaired by our next release;
- end a pause, or make one;
- sign so high a serial that the PC refuses all our later lists.

So lock that place first. A new release helps only the PCs that get it before the thief's list. One that took a foreign list
is treated as broken into: take it off the network and set Windows up again. Nothing collects this from the PCs, and on such a PC
the version and the log may be false too.

**A trial build**, for our own test PCs only: `build.ps1 ... -Trial` (`pack build --trial`, `pack sign --trial`) takes any
engine and says so loudly. Its channel is `trial`, whatever the settings say, and its files are `wc-trial-1.2.3.zip`,
`setup-trial-1.2.3.exe` and `updates-trial.list`, which may lie beside the release's. A PC refuses the other channel's list,
a package of the other channel in its own list, and the other channel's setup file. To change a PC from one to the other,
remove the program first. (This is not the trial of a new version above.)

**Size** (measured with CEF 156.0.35): 198 MB package, 205 MB setup file, 408 MB on the disk, twice that with the kept
previous version. Every update is a full download. Sending only the changed parts was measured between two neighbouring
CEF builds: 79 MB instead of 111 MB for the browser library (zstd 1.6.0, level 9), so it is not worth a second way that
can fail.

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

- **List:** `list_missing`, `list_too_large`, `list_damaged`, `list_signature`, `list_invalid`, `list_product`,
  `list_channel`, `list_serial` (older than one already seen), `list_expired`, `list_not_yet` (or the PC's clock is wrong)
- **Download:** `not_https`, `redirect` (to another host), `network`, `package_missing`, `package_size`,
  `package_checksum`, `disk`, `disk_full`
- **Package:** `package_damaged`, `package_unsafe`, `package_incomplete`, `package_product`,
  `package_channel`, `other_channel` (a trial's setup file over a release, or the reverse)
- **Settings:** `config_missing`, `config_damaged`, `config_invalid`, `config_key`
- **Switching:** `nothing_ready`, `version_incomplete`, `version_damaged`, `version_unsigned` (the folder is
  not from the package in the signed list, or that list is gone), `older`, `still_running`, `start`, `register`,
  `busy`, `not_installed`, `windows_too_old` (Windows 11 23H2 is needed), `unexpected`

## Tests

- `go test ./...`: everything above with small stand-ins, in a temporary folder. For each job the program is ended at every
  single step and the work goes on afterwards. It changes nothing on the PC and shows nothing. Not covered: a disk that
  loses what it said it had written.
- `tests/release.ps1`: `build.ps1` with the real node and a stand-in app; it installs nothing.
- `tests/e2e.ps1`: a real installation with a stand-in app, on GitHub's Windows only (`desktop-client-update.yml`).

**What it does not protect against:** a program that runs as the same person can change this folder, as it can change
anything of that person. And the setup file itself is not signed for Windows, which may warn about it.

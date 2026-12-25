# The Windows client: the signing key, and making, signing and publishing a version

**Status:** draft, applies when built (P198; tried with a stand-in app and test keys only) · **Owner of this SOP:**
operator · **Last reviewed:** 25 December 2026

## Purpose

Every PC takes an update only when its list is signed with our key. Whoever holds the key can give all PCs a program; when
the key is lost and there is no spare, no PC takes an update any more and each needs the setup file again. A list that is
not signed again in time stops updates quietly.

The thin clients' signing key has its own steps ([thin-client image](thin-client-image.md)). These are two different keys:
never use one for the other.

## Who

The operator makes, keeps and uses the key. The owner says "go" to each release and to every change of the key.

## When

- **A:** once, before the first package; when a key is lost or may have been seen by someone; when the operator leaves.
- **B:** each release: a new browser engine, a fix, a changed setting.
- **C:** every 45 days at the latest without a release (the list counts for 60).

## Steps

The commands are explained in the [updater's README](../../integrations/desktop-client/update/README.md). `pack` is built
from `integrations/desktop-client/update/cmd/pack`.

### A. The key and its spare

1. On the operator's computer, outside every Git checkout: `pack keygen --out <folder 1>` and `pack keygen --out <folder 2>`.
   Each writes `wc-update.pem` and prints one line with the public half. The tool refuses a folder inside a checkout.
2. Put the first private key in the operator's protected place for signing keys, and the **spare in another place** that is not
   opened for a release (the owner's password manager or the offline copy). Delete both working folders. Never by mail or chat.
3. Put the public halves in the deployment profile: the first as `update_key`, the second as `update_key_spare`. They are not
   secret.
4. **Try the spare once a year:** sign a list with it (`--last <the published updates.list>`) into an empty folder, and do not publish it.

**The first key is lost.** Every PC also takes the spare's signature. Make a new spare (A1). Set `update_key` to the old spare's
public half and `update_key_spare` to the new one's. Release a version with these settings, signed with the old spare (B).

**In both cases (lost, or seen), for that release:** sign with the key that stays: it must be in the settings the PCs have now **and** in
the new ones. The tool cannot check the first half; another key makes a list that every PC refuses. Give our own copy of the published
`updates.list` as `-Last`. If it is signed with the key that goes, add `-LastKey <that key's public half>` (`--last-key` of `pack sign`),
from the settings before. It counts for reading that list only. **Never use `-First` here:** it forgets a pause and the lowest good
version. Check that the tool prints the right last version, and the lowest good version if there is one.

**The first key is lost during a pause without a fix yet:** `pack pause` with the settings that are out and the spare renews the pause.

**A key may have been seen by someone.**
1. Tell the owner at once. Check who can write to the place where the updates are published, and lock it first.
   **What a stolen key means:** until a PC runs the version with the new settings, it takes everything the seen key signs. The key alone
   reaches no PC. Together with the place of the updates (its server, or its name and certificate) a thief can
   - install any program and run it with the person's rights;
   - end a pause, or make one;
   - sign so high a serial that the PC refuses all our later lists.

   A new release helps only the PCs that get it before the thief's list.
2. Make one new key; two if you cannot be sure which was seen. **Both keys cannot be replaced in one release,** because the PCs know
   neither new key. Make two releases: first one that keeps one old key and brings one new, signed with that old key; then one that
   brings the second new key and drops the old one, signed with the first new key. A PC that missed the first release cannot take
   the second, and an old setup file cannot either: both need the new setup file.
3. Release a version whose settings no longer name the seen key, signed with the key that is still safe, and with
   `--too-old-after` in a few days. A PC stops trusting the seen key only when it runs that version.
   Use only our own copy of the published `updates.list` as `-Last`, **never one downloaded from the server**: the thief can sign one
   without the pause or the lowest good version. Put our copy into the `-Out` folder too. With `-LastKey` the tool prints the last list,
   the new one and our copy (version, date, serial, `paused`, `paused_below`), and stops when `-Last` is not the same file as our copy.
   Find out why. `-LastDiffers` (`--last-differs`) goes on in spite of it: **stop and ask before using it.** Without our copy in that
   folder the tool cannot compare, and only says so.
4. If a foreign list was published: **a PC that took it is treated as broken into.** Take it off the network and set Windows up again; a
   new release does not repair it, and its log may be false. Nothing collects from the PCs which list they took. For the other PCs sign
   with a higher `--serial` and a higher version than the foreign list.
5. Follow [secret exposure](secret-exposure-and-rotation.md).

### B. A release

1. **Checks before:** the advisories of CEF, Chromium, Go, the Tailscale library and `golang.org/x/sys`
   ([advisories](security-advisories-and-adoption.md)). The first staff release needs CEF with Chromium 156.0.8078.159 or later;
   the daily watch reports "no release to people" until the version we pin has it (`chromium_minimum`,
   `deployment/upstream-watch.json`).
   To change CEF: `integrations/desktop-client/app/cef.lock.json`, with the publisher's checksum, by pull request.
   **Raise `chromium_min` in the same file whenever Chrome fixes a critical flaw or one that is used in attacks**, to the
   version with the fix, and `chromium_minimum` of the watch with it. A release with an older engine is then refused, when it
   is put together and when it is signed; what counts is the version inside `libcef.dll`.
2. The checks on GitHub are green for the commit: "Windows client", "Windows client, install and update", "Windows client
   node".
3. Choose the version: always higher than the last (`1.2.3`; two to four numbers).
4. **Build the app with this name and version,** on a Windows PC with Visual Studio's C++ tools, CMake, Ninja and Python:
   `app\tools\build.ps1 -Work <empty folder> -Version 1.2.3 -Name "<the name in config.json>" -Icons <files>`. The package of
   GitHub's run carries the name "WC" and version 0.1.0 and is refused for a release. Then put the release together:
   `update\build.ps1 -App <empty folder>\package -Config <private profile>\config.json -Version 1.2.3 -Out <empty folder> -Key <key file>
   -Last <our own copy of the published updates.list>`. **`-Last` must be the list that is really out:** it carries a pause and the lowest
   good version on. The tool prints that list's version and date: compare. `-First` instead only for the very first release.
   Without `-Key` nothing is signed; sign later with `pack sign`. A key that does not fit the settings, and a missing licence
   notice, are refused. So are settings without `sign_in_site`, or with one that is not in `hosts`, and an `update_url` with a name of `hosts` or a private address: updates must arrive without the
   private network ([why](windows-client-late-browser-fix.md)).
   Use `-TooOldAfter <date>` only when old versions must stop: people then cannot work until they update.
5. `pack check --setup setup-1.2.3.exe`: reads the setup file as a PC would.
6. **Test first:** publish to the test place, and update a test PC from the version staff have now. Sign in, print, download,
   LocalSend, Close, Quit, restart. The owner says "go".
7. **Publish in this order:** `wc-1.2.3.zip` first; check from outside that it downloads and its size fits; **`updates.list`
   last.** The other way round, PCs are told of a package that is not there (`package_missing`).
8. Put `setup-1.2.3.exe` and its SHA-256 where installers get them ([installing](windows-client-install.md)).
9. Keep the last two packages in the published place and every package in the release archive. **Keep the published `updates.list` as our
   own copy**: the next signing needs it (`-Last`).

**A trial build is not a release.** For our own test PCs, `update\build.ps1 ... -Trial` takes any engine and says so loudly. Its
channel is `trial`, whatever the settings say, and its files have their own names (`wc-trial-1.2.3.zip`,
`setup-trial-1.2.3.exe`, `updates-trial.list`). **The two never mix:** a PC refuses the other kind's list, package and setup file.
To change a PC from one to the other, remove the program first. Never give a trial build to staff.

PCs look every 4 hours. The person is told and restarts when it suits them; otherwise the update is finished at the next start.

### C. Signing the list again

`pack sign --package wc-<the published version>.zip --key <key file> --engine <checkout>\integrations\desktop-client\app\cef.lock.json
--last <our own copy of the published updates.list> --out <folder>`, then publish `updates.list` only and keep it as our copy. It is refused when the published version's browser engine has become older
than `chromium_min`: then make a new release (B). **During a pause** use `pack pause` instead ([late fix](windows-client-late-browser-fix.md)).
The lowest good version is carried on by itself. If
the published list had a `--too-old-after` date, give it again: a new list without it lets old versions go on. Put the next
date in the operator's calendar: 45 days from now.

## Checks

- A test PC's `update.log` shows no `list_` code; its installed version is the new one.
- The test PC's `update-status.json`, in the program's folder, says `"reason": "ok"` and the right `channel`. **Every PC writes
  this file and nothing collects it yet**, so a PC that quietly gets no updates is found only by looking at it.
- From outside, `updates.list` and the package answer with `https` and without a redirect to another host.
- No key is in a checkout, in Downloads or in the release folder.

## Record

The release record: version, commit, CEF and Chromium version, SHA-256 of package and setup file, which key signed (first or
spare, never the key), the list's serial and end date (and whether it pauses), the advisories checked, the test PC's result, the previous version.

## When it goes wrong

- **`list_expired`** in the PCs' logs: section C. The program goes on working; it only gets no updates.
- **A new version does not start:** the PC goes back to the previous one by itself after two starts. Release a higher version;
  the failed one is not offered again.
- **A bad version starts but works badly:** there is no way back by the list, which never offers a lower version. Build the
  previous code with a higher version number and release that.
- **`list_serial`:** the list is older than one the PC has seen. Sign again; check the signing computer's clock.
- **`list_not_yet`:** the PC's clock is wrong.
- **"REFUSED: the browser engine is Chromium ...":** older than `chromium_min`. Take a newer CEF. Never lower the number to get a
  release out; the owner decides what happens until CEF has the fix ([late fix](windows-client-late-browser-fix.md)).
- **`package_channel`, `other_channel`:** a trial build and a release were mixed.

## Private companion

Where the keys and the spare lie, the publishing place and who can write to it, the archive, the calendar entry.

# Thin clients: build, try and roll out an image, and when a PC will not start

**Status:** in use for the trial (P166: the stick and the desktop option are built and tried in a virtual PC; no real
office PC runs them yet; network boot was retired on 7 December 2026) · **Owner of this SOP:** operator ·
**Last reviewed:** 13 December 2026 (P239: the stick image is downloaded compressed and written with Rufus, balenaEtcher or
`stick_xz.py`)

## Purpose

The office's thin clients start from a USB stick that stays in the PC, or from a small partition of the PC's own disk
(the desktop option), and load their whole system into memory at every start
(`integrations/thinclient/README.md`). Nothing on a PC needs care, but three things rely on a person:

1. **A new image** is needed when Debian publishes a security fix for Chromium or the system, and when the profile
   changes (a printer's address, the Desk address). If nobody builds one, the PCs keep running an old browser.
2. **Every image is tried before the PCs get it.** A broken image breaks every PC that installs it.
3. **Rolling out and rolling back** is done by hand: publishing the signed update for the sticks and desktops,
   writing sticks, and publishing the previous version again to go back. The stick image is the one download (P218):
   it carries the install bundle for office desktops on its TC_INSTALL drive.

## Who

- **Operator:** builds, tries, publishes the update, writes sticks; approves a waiting stick; rolls back.
- **IT or the owner at a PC:** sets a PC up from a stick (its TC_INSTALL drive inside Windows or Linux, or the stick's
  "Install on this PC"), or removes it.
- **Owner:** gives the go for an update (it is a production change for the office's PCs); decides on any change of
  printers, browser rules or packages.
- **Office staff:** report a PC that does not start or a printer that refuses jobs.

## When

- Within a week of a Debian security advisory (DSA) for `chromium` or another package in the image's
  `packages.txt`; sooner for a fix marked as exploited. The upstream-watch digest and Debian's security list say so.
- When the private thin-client profile changes.
- At least once a month otherwise, so the snapshot never falls far behind.

## Steps

### 1. Build

1. Move `debian.snapshot` in the private profile to the newest snapshot time that includes the fix
   (`YYYYMMDDTHHMMSSZ`; snapshot.debian.org shows the times). Commit the profile change in the operations
   repository.
2. On the test VM, in a new scratch folder (mode 700) under the build area, with the module from the branch or
   `main` commit being released:
   `sudo integrations/thinclient/build_in_container.sh --profile <private profile> --out <folder>/out`.
   Check `df` first; the build needs about 4 GB while it runs.
3. Note the version it prints (`<date>-<commit>`), the sizes from `build-info.json`, and compare `packages.txt` with
   the previous version's (the `chromium` line must show the fixed version).
4. **The compositor (P219):** look up `sway`, `swayidle`, `swaybg` and `wlroots` at
   security-tracker.debian.org (source packages) and OSV (`Debian:13`) for the versions in `packages.txt`, and write
   "advisories checked" with the date and versions in the release record. A high or critical issue open in what the
   image ships waits for the owner's written decision. `packages.txt` must not list `xwayland` or `cage` (the build
   stops if Xwayland is installed).

### 2. Try it

1. Make the stick image of the version (`stick_in_container.sh --out <folder>/out --version <version>`; for a try, no
   `--authkey-file`; optional `--menu-seconds N` for installed desktops' menu, `--install-mb N` for TC_INSTALL). It
   prints the **install bundle's fingerprint** (the SHA-256 of `SHA256SUMS`): write it in the release record, and test **these same files** (P303, build once; owner, 19 December 2026): never build the commit a second
   time with a test profile. Record the six files' SHA-256 as the tested set (`release_scan.py sums`) and run the
   cleanliness scan (`release_scan.py scan`). The round's stick is a test stick: a copy of the six files, a list signed
   with the throwaway test key, `--no-xz`, and the test add-on laid on it (`test_addon.py build` and `apply`: the test
   key's public part, the test shell, the software renderer, in memory only; guide section 17). For a quick look, run
   `sudo integrations/thinclient/qemu_stick_test.sh --out <folder>/out --version <version>`. It starts a virtual PC
   with UEFI Secure Boot on (Microsoft keys enrolled, as a real PC ships); `--no-secure-boot` repeats it without.
2. Pass when `summary.txt` shows the stick starting as a USB disk, the system loaded into memory, the kiosk started and
   both printer queues listed, and `screen.png` shows the browser full-screen with no other window (and no bar).
   `boot.software_render` is never set in a profile for real thin clients: the check refuses it without
   `boot.serial_log`.
   On the first PC with a new Chromium, also press Ctrl+H and Ctrl+J: the browser's own pages are blocked
   (P194, "This page is blocked"); since the keys of 25 December 2026 (P198) that window closes by itself and the
   Desk says "That page is not allowed on this thin client." Ctrl+P must show the print preview with the page in it.
   Ctrl+N and Alt+F4 must do nothing (no window, not even a flash; nothing closes), and the Desk's print view must
   still open. Ctrl+\` (the key above Tab) must switch the apps and Ctrl+Tab / Ctrl+Shift+Tab the tabs of the app in
   front; in the Web window F5 must still reload the site (the keys: `docs/guides/thin-clients.md`, section 18.12.6).
   Our own extension must load: a page outside the allowed hosts goes back to the Desk instead of "This page is
   blocked", and with `boot.serial_log` the start-up shows no "Loading of unpacked extensions is disabled" line.
   On a real thin client with the sign-in gate (the virtual PC is not on the private network), sign in and open the
   Drive and the DMS from the Desk: both show their own pages, not "trouble connecting to the login service" or "The
   connection is blocked … local network" (P193, 11 December 2026).
3. Record the boot time, the sizes and the memory line (`thinclient report`) in the release record.
4. Delete the test output and the build's large files once the version is published (the test VM's disk cleanup
   starts at 80 percent).

### 3. Roll out (owner's go)

1. **Before signing (P303):** compare the six files with the tested set (`release_scan.py compare <folder> <tested
   set>`) and run the cleanliness scan (`release_scan.py scan <folder> --profile <production profile>`); either one
   refusing stops the release: bring it to the owner, never re-sign or rebuild to make it pass. **After signing**, run
   the release check (guide section 17, step 6): the signed list with the production public keys only, the files
   served locally, and the release stick started in a virtual PC without the test add-on ("verified <version>", no
   test shell). The sticks: write `latest.json` and its signature for the version with
   `integrations/thinclient/stick_manifest.py --out <folder>/out --version <version> --gpg-key <key id>` (the private
   key stays with the operator; the public keyring is the profile's `update_keyring_b64`), and publish `latest.json`,
   `latest.json.sig` and the `<version>/` folder at the profile's `update_url`. The folder holds the three system files,
   `install.tar` (written by `stick_in_container.sh`; P218) and `boot.tar` (the boot files; P222): the list names them
   under "install" and "boot". A stick that has started the new version well refreshes its TC_INSTALL drive, then tries
   the new menu and takes the new shim and grub if its PC would start them (images before P218 and P222 ignore the
   entries they do not know). A stick fetches the list, checks the
   signature and the checksums, writes the idle slot, sets a trial of two tries and falls back to the good slot if the
   new system does not start.
   **Production** (owner, 9 December 2026: updates are on in every production image):
   - **The update key** lives on the production host in `/root/thinclient-update-gnupg` (root-only, ed25519, uid "Thin
     client updates (production)", no passphrase), separate from the settings key. Its public part, base64, is the
     private profile's `update_keyring_b64`. The owner's copy is exported by the owner as for the settings key below;
     an agent never runs that export.
   - **The address** is `https://<vpn host>/thinclient/updates` (the profile's `update_url`). The settings server
     (`integrations/headscale/settings.compose.yml`) serves it from the host folder `thinclient-updates/` next to
     `thinclient-settings/`: `latest.json`, its signature, and per version only `vmlinuz`, `initrd.img`,
     `filesystem.squashfs`, `install.tar` (P218) and `boot.tar` (P222); anything else is 404.
   - **Publish:** copy the version folder (`<folder>/out/<version>/` with those five files) to the host's
     `thinclient-updates/<version>/`, then on the host, as root,
     `GNUPGHOME=/root/thinclient-update-gnupg python3 integrations/thinclient/stick_manifest.py --out <Headscale
     folder>/thinclient-updates --version <version> --gpg-key "Thin client updates (production)"`. Check that
     `https://<vpn host>/thinclient/updates/latest.json` answers with the new version.
   - **Tell the PCs at once (P374):** then, on the host, as root, `python3 integrations/thinclient/settings_publisher.py
     nudge update` (with the publisher's environment: `SIGNING_KEY`, `GNUPGHOME`). Each PC on the private network
     downloads the update straight away and switches at its next start; a PC that was off the private network takes it
     at its daily run. The command prints how many PCs were told; it prints no key.
   - **Delta updates (P240):** the same command first writes the system image's piece index,
     `thinclient-updates/<version>/filesystem.squashfs.chunks`, and the list names it under `chunks`; it needs no other
     step. Check that the list has a `chunks` entry, that `https://<vpn host>/thinclient/updates/<version>/filesystem.squashfs.chunks`
     answers 200, and that a range of the image answers 206 (`curl -r 0-99 -o /dev/null -w '%{http_code}'`). Record in
     the release record what the update fetches from the version the thin clients run now: on the host,
     `python3 integrations/thinclient/rootfs/usr/local/lib/thinclient/tcchunks.py measure
     thinclient-updates/<old version>/filesystem.squashfs thinclient-updates/<version>/filesystem.squashfs`. Keep the
     old version's folder until the thin clients have moved: nothing reads it, but it is the measurement's base and the
     way back. If something is wrong with delta updates, publish again with `--no-chunks`: every thin client then
     fetches the full files, as before P240. After the rollout, the support reports' `this slot's update:` line shows
     what each thin client fetched.
   - **The stick image of the release** (P225; owner, 12 December 2026: keep each release's stick image downloadable,
     "project sites has flaky internet. make the download resumable"). With every thin-client release the stick image
     is built again from the released version, with the signed list just published (`stick_in_container.sh
     --signed-list`, so a new stick's first slot starts "verified"; since P250 the build stops with "SIGNED LIST
     MISMATCH: ..." when install.tar, boot.tar or a system file is not the file the list names: then build the stick
     from the released version's own folder, never sign a new list to make it pass), and kept in two places:
     - **compressed** (P239; owner, 13 December 2026: "stop the download and do it now / should've done it long ago"):
       the release stick is 6.7 GB raw but about 1.5 GB of data, so the build (a stick made with `--signed-list`, or
       with `--xz`) also writes `stick.img.xz` (`stick_xz.py compress`: multi-threaded xz in 64 MiB blocks, at most a
       quarter of the host's memory) and keeps it only when it unpacks to the image's own checksum. The raw
       `stick.img` stays in the build folder; it is not published.
     - on the host, in the folder `thinclient-sticks/<version>/` next to `thinclient-updates/`: `stick.img.xz`,
       `stick.img.xz.sha256` (one line, `<sha256>  stick.img.xz`: checks the download), `stick.img.sha256` (one line,
       `<sha256>  stick.img`: checks the image it unpacks to and a written stick) and `version.txt` (one line, the
       version, as before). Versions published before P239 keep their raw `stick.img`. Then the link `thinclient-sticks/latest`
       is moved to that folder (`ln -sfn <version> latest.new && mv -T latest.new latest`, inside the folder, so it
       switches at once). Older versions stay; remove one from the host only when its disk passes 80 percent, never
       from the backup bucket.
     - in the protected backup bucket on the TrueNAS (`upstream-copies`, versioned; the test VM's writer key cannot
       delete versions), under `own-builds/thinclient-sticks/<version>/`, with the same four files.
     The settings server serves the host folder at `http://<host's private-network address>:<settings port>/thinclient/sticks/`
     only on the private network: the public route sends only `/thinclient/settings/` and `/thinclient/updates/` there.
     Check that `.../thinclient/sticks/latest/version.txt` names the new version and that a range request for
     `.../latest/stick.img.xz` (`curl -r 0-99 -o /dev/null -w '%{http_code}'`) answers 206. On the host, before the
     `latest` link moves: `sha256sum -c stick.img.xz.sha256` and `python3 integrations/thinclient/stick_xz.py verify
     stick.img.xz` (it also unpacks it against `stick.img.sha256`).
2. **The desktops** (owner, 10 December 2026: "capability for admin to push live upgrades for windows efi image
   too"): a desktop set up with a bundle from 10 December 2026 on takes **the same published update as the sticks**,
   at the same times; it writes the idle slot's folder on its TC_DATA partition (`\live` or `\live-b`) and nothing
   else, and falls back the same way. Publishing the update (step 1) is the administrator's push for both. A desktop set
   up before that runs `install.cmd` from a current stick's TC_INSTALL drive once ("Upgrade a desktop set up before",
   below); from then on it takes the updates by itself.
3. Restart one PC and check: the Desk opens, sign-in with a passkey on a phone (QR code) works, a test page prints on
   each printer. **Boot files (P222):** when the version changes the boot files, restart that PC twice more after
   about 10 minutes: the first restart tries the new menu, the second starts from it as the current one. Its journal
   (`journalctl -u thinclient-stick-boot -u thinclient-stick-good`) says "boot files <version> are now the current
   set", or why shim and grub were kept ("this PC's firmware would not start the new shim", "revoked on this PC"). A
   PC whose new menu did not start shows "did not start on this PC" and keeps its boot files: record it and tell the
   developers; nothing needs doing on the PC.
   **The move to systemd-boot (P223):** the first version whose boot files carry systemd-boot moves a PC that starts
   GRUB the UEFI way. After the restart that makes the boot files current, restart once more and check the journal
   (`journalctl -u thinclient-stick-good`): "systemd-boot started this PC: GRUB's copy removed" is done;
   "systemd-boot did not start this PC: GRUB is shim's second stage again" means the PC keeps GRUB (it starts
   normally): record its model in the release record and tell the developers. `thinclient-stick status` shows the
   loader ("started by sdboot" or "grub-efi"). An old BIOS PC keeps GRUB and shows "grub-pc".
4. The other sticks fetch it about 10 minutes after a start and every 6 hours after that, and run it from their next
   restart (ask the office to restart them at the end of the day).
5. Keep the previous version's folder; delete versions older than the previous two.
6. **The built-in logo** (owner, 10 December 2026): the production profile's `start_screen.logo_file` (the client's
   logo, in the private repository) is built into the image as well as published with the settings, so a new or
   rewritten stick shows it from the first second. Check on the virtual PC's first screen that the logo is the
   deployment's, not ours.

### Download a stick image (P225) and write a stick (P239)

An administrator on the private network downloads the current release's stick image from the settings server; the
address is in the private companion. Since P239 (owner, 13 December 2026: "stop the download and do it now / should've
done it long ago") the download is the compressed `stick.img.xz`, about 1.5 GB instead of 6.7 GB. It continues after a
break: run the same command again and it fetches only the rest. There is no need to unpack it: Rufus and balenaEtcher
write the `.xz` directly.

- **Windows** (curl is built into Windows 10 and 11), in a folder with about 2 GB free:

      curl.exe -C - -o stick.img.xz http://<address>/thinclient/sticks/latest/stick.img.xz
      curl.exe -o stick.img.xz.sha256 http://<address>/thinclient/sticks/latest/stick.img.xz.sha256
      curl.exe -o stick.img.sha256 http://<address>/thinclient/sticks/latest/stick.img.sha256
      curl.exe http://<address>/thinclient/sticks/latest/version.txt
      certutil -hashfile stick.img.xz SHA256

  If the line breaks, run the first command again. `Start-BitsTransfer -Source <url> -Destination stick.img.xz` also
  continues by itself. The number `certutil` prints must equal the one in `stick.img.xz.sha256`; if it does not,
  delete `stick.img.xz` and download it again.
- **Linux:**

      curl -C - -o stick.img.xz http://<address>/thinclient/sticks/latest/stick.img.xz
      curl -o stick.img.xz.sha256 http://<address>/thinclient/sticks/latest/stick.img.xz.sha256
      curl -o stick.img.sha256 http://<address>/thinclient/sticks/latest/stick.img.sha256
      sha256sum -c stick.img.xz.sha256

- An older version: replace `latest` with the version (`version.txt` names it; the folder names are the versions).
  Versions published before P239 have only the raw `stick.img` (download it as `stick.img` with the same commands,
  check it against `stick.img.sha256`, and write it the same way).
- Name the file after its version (for example `thinclient-stick-<version>.img.xz`) before writing sticks with it.
  Never copy a stick that has been used to make another: it carries that PC's identity and saved state.

**Write a stick** (8 GB or larger; everything on it is replaced):

- **Windows, balenaEtcher** (recommended: it checks the stick after writing): "Flash from file", choose the `.img.xz`,
  "Select target", the USB stick, "Flash!". Wait for "Flash Complete!" after its validation. A validation failure
  means a faulty stick or port: use another.
- **Windows, Rufus:** "Device", the USB stick; "SELECT", the `.img.xz` (Rufus unpacks it as it writes, as a disk
  image); "START". Rufus is not relied on to check the stick after writing: start the stick once in a PC (below)
  before handing it out.
- **Linux:** `sudo python3 integrations/thinclient/stick_xz.py write stick.img.xz /dev/sdX` (the stick's whole disk,
  from `lsblk`; the two `.sha256` files beside the `.xz`). It checks the download, refuses a disk that is not
  removable (USB), mounted, read-only or too small, asks you to type the disk's path, unpacks onto the stick as it
  streams, and reads the stick back against `stick.img.sha256`. Without the repository: `xz -dc stick.img.xz | sudo dd
  of=/dev/sdX bs=4M conv=fsync status=progress`, then `sudo head -c <size of stick.img> /dev/sdX | sha256sum` must
  equal `stick.img.sha256` (the size: `xz --robot --list stick.img.xz`, the "totals" line's fifth field).
- **Every way:** a release stick checks its own system against the signed list at its first start; the boot screen or
  the support report says "verified". A stick that says otherwise is written again.
- **Without a download:** a running thin client makes a new stick from its own good version ("Make a new stick",
  P226; below). It writes from its own files, not from the image, so P239 does not change it.

### A USB stick that joins the private network (P194)

1. The profile sets `tailnet.login_server` (the private network's control server). Build as above.
2. On the control server, make **one single-use key per stick**, tagged `tag:thinclient`, valid for a short time
   (an hour is enough): `headscale preauthkeys create --user <service user> --tags tag:thinclient --expiration 1h`.
   Write it to a root-only file on the build host; never paste it into a chat, a ticket or a log.
3. Make the stick image with it: `sudo integrations/thinclient/stick_in_container.sh --out OUT --version VERSION
   --authkey-file KEYFILE`, then delete the key file. The image now holds the key until its first start: write it to
   the stick, then delete the image file too (each key works once).
4. Start the PC from the stick. Within a minute the node appears on the control server as
   `<hostname_prefix>-<6 hex digits>` with the `tag:thinclient` tag, and the key is gone from the stick.
5. Check from an administrator's computer signed in to the private network: a VNC viewer on `<node address>:5900`
   shows the kiosk after the person accepts. From the office network, the same port does not answer.
6. **A stick is lost or retired:** remove its node on the control server (`headscale nodes delete -i <id>`). Record
   it with the device record. A lost stick is useless elsewhere anyway: its node state is in a vault sealed to the PC
   it was first started in (step 7), and its node expires after 30 days (step 9).
7. **What the stick keeps:** at its first start the PC makes the stick's vault (partition `TC_VAULT`, LUKS2) and seals
   it to its own TPM 2.0 (PCR 7, the Secure Boot state); the node's state is kept only there. Another PC, a copy of the
   stick, or the same PC after its Secure Boot state changed cannot open it.
8. **A stick moved to another PC** (owner, 7 December 2026): the new PC cannot open the vault, so the stick makes a new
   vault sealed to that PC (the old state is lost) and waits. The kiosk shows "This stick needs an administrator's
   approval" and a code. The administrator checks that the move is expected, then on the control server's host runs
   `integrations/headscale/approve-thinclient.sh 'CODE'` (copied to the host; spaces in the code do not matter). It
   registers the request and tags it `tag:thinclient`; the stick joins within a few seconds and opens the Desk. Then
   delete the stick's old node (`headscale nodes list`, the same name with the older "last seen";
   `headscale nodes delete -i <old id>`) and record the move with the device record. No new key is written to the
   stick. A code nobody expected (a stick nobody moved) is not approved: treat it as a lost stick.
9. **Once the 30 days pass** (owner, 7 December 2026): the stick goes to the administrator's approval: the code on
   screen, one command, **no new key on the stick**. It is the same path as a moved stick (step 8). The days are
   `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (default 30, 1 to 365), set by the hourly job `expire_thinclients.py` (see the
   Headscale README). The node keeps its name; there is no old node to delete.
10. **A PC without a TPM 2.0** (owner, 7 December 2026): the vault is bound to the PC's hardware fingerprint instead:
    its DMI product UUID, board serial, CPU identifier, the serial of its first internal disk and the permanent address
    of its first wired card (never its memory, so adding RAM changes nothing). Placeholder values a maker left
    ("To be filled by O.E.M.", "Default string", all zeros) are left out. It joins and restarts like a PC with a TPM.
11. **A weak PC** (P227; owner, 12 December 2026: "go, narrow P227 to a and b"): when fewer than two of the IDs that
    tell one PC from another of its model are real (product UUID, board serial, internal disk serial, wired card
    address; the CPU's identifier does not count, every PC of a model shares it), the PC **keeps no vault**. Its node
    name ends in `-weak`, the support report says `vault lock: none kept: a weak PC`, and **every start shows the
    approval code**: approve it as in step 8 only when you know the PC is the one at its place and someone is at it.
    A Wi-Fi network is not saved either (it lives in the vault): give such a PC a cable where you can.
    Each start makes a new node: delete the PC's older `-weak` nodes that are offline (`headscale nodes list`, then
    `headscale nodes delete -i <id>`). A vault such a PC had before is wiped once the new version is marked good (not
    while it is on trial, so a fallback to the old version needs no approval; P227 follow-up, 14 December 2026). The
    support report's `hardware IDs found:` line names which IDs the PC has, by label: the missing ones are what makes
    it weak.
    - **Started from a stick** (P227 follow-up, owner, 14 December 2026): when the PC has fewer than two of those IDs,
      the stick's own USB serial number counts as one (`stick_serial` in that line). Such a PC is not weak: it keeps
      its vault and is approved once, like any PC, but only with that stick: a copy on another stick asks for
      approval. A stick whose serial is empty or generic does not help; use another stick model. A PC that moves to
      this rule from an older version asks for one approval, at the start after the new version is marked good.
    - **At set-up:** check whether the maker left the IDs empty (a `-weak` name at the first approval); record it
      with the device record. If the PC is to stay a thin client, prefer one with a TPM 2.0 or with real IDs: a
      weak PC needs an administrator at every start.
    - **Before (7 to 12 December 2026):** a weak PC still bound its vault to its one or two IDs, flagged `-weak`. A
      copy of its stick opened wherever those IDs were faked; that is why it now keeps none.
12. **A repair that changes the board, the disk or the wired card** (or a firmware update that changes the Secure Boot
    state on a PC with a TPM): the vault no longer opens, so the PC shows the approval page and code as in step 8.
    Approve it once the repair is confirmed; the stick binds to the repaired PC. The vault is tried three times, five
    seconds apart, before it is given up, so a busy TPM does not cause this on its own.
13. **A Secure Boot database update** changes PCR 7 too. Microsoft is replacing its 2011 Secure Boot certificates in
    2026, and Windows Update installs the new ones into the firmware: after that, every stick and desktop sealed to that
    PC's TPM shows the approval code once. Expect a wave of codes on the desktops in the weeks Windows rolls the update
    out; check that the PC really had that update (Windows Update history), approve, and record it with the device
    record. PCs bound by fingerprint (no TPM) are not affected.
14. **A PC asks for approval after a change to what starts it** (P224, from 12 December 2026). On a PC with a TPM 2.0
    that systemd-boot starts, the vault is sealed to what started too: the boot programs and kernel (PCR 4), the
    Secure Boot state (PCR 7), and the start-up files and command line (PCR 9). Updates and new boot files re-seal it
    before the PC restarts, so they never cost an approval. A code after anything else means something changed that no
    update made:
    - **Read the support report first** (`thinclient-support-report`, sent with the node's name): its `vault lock:`
      line says "THE SAVED STATE DID NOT OPEN" and names what changed since it was sealed: the boot programs or kernel,
      the Secure Boot state, or the start-up files or command line.
    - **The Secure Boot state alone** (a firmware or Secure Boot database update, as in step 13): approve, record it.
    - **The boot programs, the kernel, the start-up files or the command line,** with no update in progress: treat it
      as a stick that may have been changed. Do not approve. Take the stick back, write a fresh one, approve that, and
      record the old one as a lost stick (step 8).
    - **After a manual upgrade** (owner, 12 December 2026: "yes, accept one approval after manual upgrade"): a stick or
      desktop upgraded with an installer (`install.cmd`, the Linux installer, or Upgrade from the stick's own menu)
      shows one code at its first start after the upgrade, because an installer changes the boot files without
      re-sealing. Check with the person who ran the upgrade that it was this PC and just now, approve the code
      (`approve-thinclient.sh 'CODE'`), and note the upgrade in the device record. A second code on the same PC without
      another upgrade is handled as above.
    - **Saved Wi-Fi networks are gone** after such a code: they were in the vault, which is new. The person at the PC
      chooses the network again on the Wi-Fi page.

### A node connected from two machines (P227)

The control server's job `headscale-duplicate-nodes` (every minute) raises a **critical alert** in the admin's inbox,
"One private-network node is connected from two machines (a copied stick?)", naming the node's id and name, when one
node has held two or more connections for `HEADSCALE_DUPLICATE_MINUTES` (default 5). One identity is then in use on
two machines: usually a copied stick or a copied desktop TC_DATA, on a PC whose vault the copier could open.

1. **Who:** the administrator (System Manager by default), the same day; at once when the alert was mailed.
2. **Check:** `headscale nodes list` for the node; ask the site who uses that thin client and whether a second one was
   set up from its stick, or the stick was copied or lent. A PC that lost its network and came back can hold two
   connections for a minute or two; the job waits 5 minutes for that reason, so a lasting alert is not that.
3. **Act:** remove the node (`headscale nodes delete -i <id>`). Both machines lose the private network and show the
   approval code at their next start. Approve only the PC you can confirm (step 8 above): the code on its screen,
   read to you by the person at that PC. Treat the other as a lost stick: find it, wipe it, record it.
4. **Record:** the alert, what was found and the node removed, with the device record and in the private records.
   The alert resolves by itself at the job's next run once the node has one connection or none.
5. **Goes wrong:** the job cannot read Headscale's connection page (it exits 1, a failed check in the inbox): check
   the container runs and its `metrics_listen_addr` is `127.0.0.1:9090` (Headscale README). The job never removes or
   expires a node itself.

### Set a PC up from a stick (P218)

The owner, 10 December 2026: "take out any working usb.key and use it to install efi image on any new pc ... even when
a pc has an installed windows or a Linux os"; "we'll not have a separate efi folder for download now. i'll get just a
usb stick image and thats it". **Any current stick is the installer.** Who: IT or the owner at the PC.

1. **A PC with Windows:** start Windows, plug in the stick, open its **TC_INSTALL** drive and follow "On each desktop"
   below from step 3 (`install.cmd`). Use this way on every PC with BitLocker and every PC without unallocated space:
   it takes the room from C: and suspends BitLocker for one restart.
2. **A PC with Linux:** start Linux, plug in the stick, open a terminal in its TC_INSTALL drive and follow "A Linux
   PC" below.
3. **A PC with no system, or with unallocated space** (a new PC, a spare disk): start the PC from the stick and **hold
   Space** (or press it repeatedly) as it starts; the stick's menu shows (P223: systemd-boot's menu; on an old BIOS PC
   GRUB's, which also opens on Space since P249, and on Shift or Esc). Choose **"Install on this PC"** (never the default: the
   thin client is). A text screen lists the PC's disks and what it would do on each:
   - a **blank disk**: a new GPT, an EFI partition (512 MB) and `TC_DATA` (4 GB; 2 GB when that is all the room, with
     a note); the rest stays unallocated;
   - a disk with an **EFI partition and 4 GB unallocated** (2 GB at least): `TC_DATA` in that space; the EFI partition
     is used as it is;
   - a disk where **the thin client already is** (whoever set it up): listed with its version and this stick's;
     choosing it shows the choice in step 5;
   - anything else (no room, BitLocker on any disk, an old BIOS layout): listed with the reason, never touched.
     Nothing is ever shrunk or moved.
   Type the disk's number, read what it will do, and type **INSTALL**. It checks the files against `SHA256SUMS`, shows
   the bundle's fingerprint (compare it with the release record), writes `TC_DATA`, the boot files and the firmware
   boot entry first, and keeps its record on the PC's EFI partition (`\EFI\thinclient-record\install.json`). Take the
   stick out when it says so and press Enter: the PC restarts into the thin client.
4. Then as for any new PC: the approval code on the screen, `approve-thinclient.sh 'CODE'`, the device record. Nothing
   of the stick's identity was copied: not its vault, node, Wi-Fi network or settings.
5. **A PC that already has the thin client** (owner, 11 December 2026), set up from a stick, inside Windows or inside
   Linux: start from the stick, hold **Space** while the PC starts and press Enter on the one line that shows ("Started from: USB stick"; on an old BIOS PC Space opens the start menu at once). Since P296 (owner, 18 December 2026) the start menu sees the installed thin
   client and offers **"Update the installed thin client from this stick"** (only when the stick is newer: "Updating
   the installed thin client from this stick… Don't remove the stick.", then "Done. The new version starts at the next
   restart. Press Enter to restart."; the PC restarts twice, the second time by itself; no new approval) and
   **"Remove the installed thin client"** (the Remove screens below). Before P296: choose **"Remove from this PC"** (or
   "Install on this PC": it lists it too), pick the disk. The screen shows **"Installed: X · This stick: Y"** and
   **1 Upgrade, 2 Remove, 3 Cancel**:
   - **Upgrade** (type 1): the new system goes into the slot not in use and is checked, the boot files and the menu are
     replaced, the boot entry is put first, and the trial is written last. Restart: the new version starts; **no new
     approval**; if it does not start twice, the version before starts again. A `TC_DATA` smaller than 4 GB grows when
     the space right after it is unallocated (only one made by the stick or by Linux); otherwise it keeps its size and
     says so.
   - **Remove** (type 2, then **REMOVE**): the boot entry (and the old boot order, when the record has it), the boot
     files and menu, and `TC_DATA`, wiped first (zeros over all of it up to 8 GB; the time depends on the disk); its
     space stays unallocated. **A Windows setup** removed this way leaves C: as it is and Fast startup as it is: start
     Windows, open the stick's TC_INSTALL drive and run `.\uninstall-thinclient.ps1` as administrator, which gives the
     space back to C: and sets Fast startup back (or Disk Management: right-click C:, "Extend Volume").
   - **Refused from the stick:** a PC with BitLocker (use `install.cmd` in Windows: the same choice), a setup whose
     `TC_DATA` is not found (remove it inside its own system), the same version (nothing to upgrade). A setup that
     stopped part-way shows only "The thin client's setup on this PC stopped part-way. It has to be removed before it
     can be set up again.", 1 Remove or 2 Cancel (P296): type 1, then set it up again.
   Delete the PC's node on the private network's server after a Remove.
6. **The menu on the installed PC** lists every system the PC has, found at each start (Windows, a Linux, others).
   It is hidden (P249): **hold Space** while the PC starts and press Enter on "Started from: this PC (installed thin
   client)" to open the start menu (P296: Thin client · Windows or Linux · Reset this thin client · Make a new stick).
   Its wait and default line are the signed settings `boot_menu.seconds` (0 to 30, default 0: hidden) and
   `boot_menu.default` (`thinclient` or `other`); change them in the private profile and sign the settings again
   (below). Set them only once every thin client runs a P218 image (an older image refuses a file that carries them);
   a 0 is never written into the file (it is the default), so images from before P249 keep their 5 seconds.

**A stick without TC_INSTALL** (written before P218): after its first update to a P218 version it adds TC_INSTALL as
partition 6 by itself when the stick has room after its last partition (a stick larger than the image). Without room,
its journal says "install drive skipped" and it keeps working as before: write it once from a new image when it is
needed as an installer. **A drive that says it is incomplete** (the installers refuse it, or the stick says
"incomplete"): the stick is refreshing it after an update; start the stick normally and wait ten minutes.

**Tried in the virtual PC** (11 December 2026, Secure Boot on): installing on a blank disk and next to a stand-in
Windows, the refusals, removing, and the installed PC's menu with Windows and another Linux. **Not yet tried:** a real
Windows Boot Manager, Windows reading TC_INSTALL read-only, a stick in use getting partition 6, and real PCs. To open
the stick's menu in a virtual PC, press F4 (or Esc) repeatedly as it starts; Shift works on a real keyboard. Since P223
a UEFI PC shows systemd-boot's menu: press Space repeatedly as the stick starts.

### An old BIOS PC (P221)

For a PC that starts the old way (BIOS, an MBR disk; for example Windows 7 on a PC from around 2010). Who: IT or the
administrator. It needs at least 4 GB of memory.

1. In the PC's BIOS setup (often F10, F2 or Del at power-on), put USB first in the boot order, save.
2. Plug in a current stick and start the PC. The thin client starts from the stick, as on any PC; the stick stays in.
   The PC's own system is untouched: hold Space while the stick starts (the start menu opens at once, P296) and choose
   its line ("Windows" or "Linux": it starts once, at the next start), or take the stick out.
3. The first start shows a code: approve it as for any new stick (step 8 of "A USB stick that joins the private
   network"). Record the PC with the device record, with "BIOS" in its notes.
4. Check the support report after the first start: `start: BIOS`, `vault lock:` (a TPM 2.0 seal or the hardware IDs),
   and the image check in `system:` ("verified" or "unverified" at the first start, "verified" after it).

When it goes wrong:
- **The PC does not start from the stick** (it goes to its own system, or "no bootable device"): check the boot
  order; some old BIOSes list a USB stick as a hard disk ("USB HDD"). Some want an active partition entry: make that
  PC's stick with `--pmbr-active` (stick_in_container.sh) and try again. Do not use such a stick on UEFI PCs.
- **"Image check … was not started"** on the screen and the PC turns off: the stick was changed or damaged. Write
  it again from the current download, and tell the administrator (a stick changed by someone is an incident).
- **A black screen after the start** on old graphics: set `boot.software_render` in the deployment profile for that
  stick's image (the screen is then drawn without the graphics chip).

### Make a new stick (P226)

When a stick is needed and the downloaded image is not at hand (lost, or no internet at a project site). Who: the
operator (IT or the administrator). It needs a running thin client (a stick or an office desktop) and an empty USB
stick of 8 GB or more; everything on that stick is erased. The screen texts are the agreed table (P264) in
`integrations/thinclient/README.md`.

1. A stick or an office desktop: start the PC, hold **Space** while the PC starts and press Enter on the one line that shows ("Started from: ..."; on an old BIOS PC Space opens the start menu at once),
   then choose **"Make a new stick"**, the last line of the start menu (P296).
2. The screen says "Make a new thin-client stick. Plug in the USB stick you want to make (at least 8 GB). Everything
   on it will be erased." Plug in the empty stick and press Enter. Leave the stick the PC started from where it is:
   the screen never offers it and never asks for it.
3. With one stick in, the screen says "Found: <maker model>, N GB. Make the new stick on it?". Check the maker and
   size against the stick in your hand, then type **YES** and Enter (Enter alone goes back to the start). With several
   sticks in, type the number of the one to make, then YES.
4. "Making the new stick… about 5 minutes. Don't remove any stick." Wait.
5. "Done. Remove the new stick and press Enter to restart the PC." Take out the new stick and press Enter (with the
   new stick still in, Enter only shows the same screen again: the PC does not restart until it is out). Start a
   PC from the new stick: it shows an approval code. Approve it as for any new stick (step 8 of "A USB stick that
   joins the private network"), and record the stick with the device record.

What to record: the new stick in the device record; the support report of the thin client it was made from lists the
run under "Sticks made from this thin client" (with the stick's serial and, after a failure, the step and the error).

When it goes wrong:
- **"No new USB stick found"**: the stick is not seen. Plug it into another port and press Enter. A thin-client stick
  that was already in when the PC started is not offered on a PC started from a stick: take it out, press Enter, plug
  it in again, press Enter. A read-only or broken stick is not offered either: try another one.
- **"This stick is too small"**: use a stick of 8 GB or more.
- **"The new stick could not be made"**: Enter goes back to the start; try another stick. If it fails again with a
  good stick, tell the administrator: the support report of this thin client says why (for example a version from
  before 11 December 2026, which has no set of boot files: let it update first, or write a stick from the image, or a
  slot the image check refused, which is an incident).

### Office desktop without a stick (P195)

The owner, 7 December 2026: set the thin client up on the office's Windows desktops themselves, so no stick is
needed. The desktop keeps Windows; a menu at start offers "Thin client" (starts after a few seconds), "Windows" and
any other system the PC has (P218: found at each start).

**Why this way:** the system file (about 470 MB) does not fit the EFI partition (100 to 260 MB). A folder on C: was
the other choice, but C: is usually BitLocker-encrypted and nothing outside Windows can read it. So the installer
takes 4 GB (2 GB before 11 December 2026, P222) from the end of C: for **one FAT32 partition, label `TC_DATA`**. It holds the kernel, start-up image,
system image and the node's vault file, and has no drive letter. Only the small signed boot files go on the EFI
partition. One partition is also the simplest to remove.

**The bundle is on every stick** (P218, 10 December 2026; **replaces** the separate download, P195): the stick image
from `stick_in_container.sh` carries it on its TC_INSTALL drive, which Windows shows as a drive (read-only). The
menu's wait is `--menu-seconds N` there (default 0, hidden until Space is held; 0 to 30; P249) until the signed
`boot_menu.seconds` says otherwise. It
holds **no key**: each desktop's first join is approved by an administrator.

**On each desktop** (owner or IT, signed in to Windows as an administrator):
1. Back up anything important. Have the PC's **BitLocker recovery key** at hand (the Microsoft account, or IT's
   record). Note whether **Secure Boot** is on.
2. Plug in a current stick and open its TC_INSTALL drive (or a copy of that folder). Take the stick out before the
   restart in step 4.
3. Start **PowerShell as administrator**, go to the folder, and run
   `Set-ExecutionPolicy -Scope Process Bypass`, then `.\install-thinclient.ps1`. It checks first (UEFI, the bundle's
   checksums, room on C:, no other Linux on the PC) and changes nothing if a check fails.
   **The checksum list:** `SHA256SUMS` sits beside the files it checks, so on its own it catches a damaged copy, not a
   changed one. The release record gives the SHA-256 of `SHA256SUMS` itself; read it there (not from the bundle's
   folder) and run `.\install-thinclient.ps1 -SumsSha256 <that value>`: a bundle whose list differs is refused.
   Without the parameter the script shows the value for you to compare. Then it:
   - suspends BitLocker for the next restart only;
   - shrinks C: and makes `TC_DATA`;
   - copies the boot files;
   - adds the "Thin client" boot entry first;
   - registers a task that puts the entry first again after a Windows update.
   It writes its record (`C:\ProgramData\ThinClient\install.json`) before C: changes and updates it at every step.
   **If a step fails**, it undoes what it made at once (it runs `uninstall-thinclient.ps1`) and stops with the error:
   the PC is as before. If the undo itself fails, or the PC lost power during the setup, run
   `.\uninstall-thinclient.ps1` once Windows starts: it reads the record and undoes only what the setup reached.
   `TC_DATA` is hidden from Windows (a GPT attribute) and has no drive letter.
4. Restart. The menu shows; the thin client starts after a few seconds. The first time, the screen shows **"This stick
   needs an administrator's approval" and a code**.
5. The administrator approves it on the private network's server: `approve-thinclient.sh 'CODE'`, with
   `HEADSCALE_CONTAINER` set to the server's Headscale container. The Desk opens. Later restarts need nothing.
6. Record the PC, its node name and the date with the device record.

**Risks, and what to do:**
- **BitLocker** may ask for the recovery key after the boot change. The script suspends it for one restart
  (the same as `manage-bde -protectors -disable C: -RebootCount 1`), but some PCs still ask: type the key.
  Starting Windows from the menu's "Windows" entry can also ask on PCs whose BitLocker is not bound to Secure Boot
  (PCR 7). If it asks every time, start Windows from the PC's own boot menu (F12, F11 or Esc at power-on) instead.
- **Secure Boot:** the boot files are Debian's shim, signed by Microsoft's third-party UEFI CA. Some PCs ship with
  that CA turned off, and the PC then goes straight to Windows. In the firmware setup, allow "Microsoft 3rd-party UEFI
  CA" (or "Allow Microsoft UEFI CA"). Never turn Secure Boot off for this.
- **A Windows update can rewrite the boot order** so the PC starts Windows. The task `ThinClientBootOrder` puts the
  thin client first again at the next Windows start; the restart after that is the thin client.
- **No room to shrink C:** the script stops before any change. Free space or run Disk Cleanup, then try again.
- **The vault file (`vault.img` on `TC_DATA`) is not moved or deleted by hand** (P203 follow-up, 22 December 2026).
  Without it the desktop keeps no Wi-Fi network and its node state lies on `TC_DATA` in the clear. If it was moved
  anyway (as on a laptop on 20 December 2026), the next start that is not a trial makes it again by itself (an empty
  vault: saved Wi-Fi networks are chosen once more) and moves the node state and the enrolment into it, so no new
  approval is needed. The journal of that start says `the vault file was missing on TC_DATA: made it again`, or
  `none is made at this start:` and why (a weak PC without a TPM 2.0, a trial start, too little room on `TC_DATA`).
  A file moved aside is never put back or opened by the system; delete it only with the owner's word.

**Undo:** start Windows (the menu's "Windows" entry), then as administrator `.\uninstall-thinclient.ps1`. It removes
the entry, the task and the boot files, wipes `TC_DATA` inside its own volume (each file overwritten with zeros and
deleted, then Windows' `cipher /w` over its free space, a few minutes; P218, 11 December 2026), deletes it and gives the
space back to C:. It says how much it wiped. A `TC_DATA` on which BitLocker has started (also one BitLocker locked after
a restart, which keeps a drive letter such as T:), or one that cannot be read, is deleted without a wipe; **a wipe that
fails** is noted in `C:\ProgramData\ThinClient\install-errors.log` and `TC_DATA` is deleted all the same (P296, 19
December 2026). Only a partition that is not `TC_DATA` stops it before the delete. "The removal did not finish. Run it
again to complete it.": run it again, or tell IT and send that log. Then delete the PC's node on the private network's
server.

**Upgrade a desktop set up before** (owner, 10 December 2026: "allow upgrading to the new image if it already has
earlier efi image"). Who: the owner or IT, signed in to Windows as an administrator.
1. Plug in a current stick and run `install.cmd` from its TC_INSTALL drive as administrator, as for a new desktop. On a PC already set
   up it shows **"Installed: X · This bundle: Y"** and **1 Upgrade, 2 Remove, 3 Cancel** (owner, 11 December 2026;
   before, it upgraded without asking). Remove asks for **REMOVE** typed and runs `uninstall-thinclient.ps1`. For
   Upgrade it checks the bundle and the record (`C:\ProgramData\ThinClient\install.json`), then
   - makes `TC_DATA` 4 GB first when it is smaller, sits right after C: and C: can give the room (P222): its files go
     to C: and are checked, `TC_DATA` is made again larger, the files go back and are checked, and the menu names the
     new partition at once. If it stops part-way, run `install.cmd` again and choose Upgrade: it picks up where it
     stopped (the files wait in `C:\ProgramData\ThinClient\regrow`). When it cannot, it says why and keeps the size;
   - gives `TC_DATA` a drive letter for a moment and checks its label;
   - copies the new system into the slot not in use (`\live-b` on a PC set up before the slots, whose system is in
     `\live`), checks each file against the bundle, and leaves the vault, the settings and the Wi-Fi note alone;
   - replaces the boot files and the menu on the EFI partition (the new menu finds `TC_DATA` by its own ID);
   - last, writes the trial into `TC_DATA\grubenv`. Until that step, the PC still starts the version it had.
2. Restart. The new version starts; **no new approval** (the vault is kept). If it does not start twice, the PC goes
   back to the version before by itself.
3. **A setup that stopped part-way** (P296, owner, 18 December 2026; also when its note is empty or damaged, P271):
   `install.cmd` shows only "The thin client's setup on this PC stopped part-way. It has to be removed before it can be
   set up again.", "1. Remove (the PC starts Windows as before)", "2. Cancel". Type 1; when it says Done, run
   `install.cmd` again to set it up (a new approval is needed afterwards). Upgrade is never offered then.
   - "The removal did not finish. Run it again to complete it.": run `install.cmd` again and type 1 again. A PC whose
     Windows had started its device encryption (BitLocker) on the thin client's partition is removed too: that
     partition is deleted without a wipe, and C: grows back; C:'s own BitLocker is not changed.
   - "It did not work. Nothing was changed." with "Run install.cmd again, or tell IT.": run it once more; if it says so
     again, tell the administrator.
   - "The update did not finish. The thin client still starts its previous version.": the PC still starts the
     version it had; run `install.cmd` again and choose Upgrade, or tell IT.
   - Telling the administrator: send `C:\ProgramData\ThinClient\install-errors.log` (what failed, in detail),
     `install-log.txt`, `install-checks.txt` and, if there is one, `install.json.damaged`.
   **The installed version shown is the one the PC really starts** (the slot it starts from), not the note's: a
   version whose trial fell back is offered as an upgrade again.
4. If the script says TC_DATA has no room for a second version, free space on C: and run `install.cmd` again (an
   upgrade makes it 4 GB when C: can give the room), or remove it and set it up again (4 GB by default). A new setup
   needs a new approval.
5. **A setup removed with the stick** (no Windows running, so C: and Fast startup were left as they were): run
   `.\uninstall-thinclient.ps1` from the stick's TC_INSTALL drive as administrator, or `install.cmd`, which does it
   first. It gives the space back to C:, sets Fast startup back, and removes the scheduled task.
6. Record the PC, the versions before and after, and the date with the device record.

**A stick plugged into a desktop:** harmless since 10 December 2026. The menu and the system find the desktop's own
`TC_DATA` by its ID and never use the stick's partitions. On a desktop set up before, a plugged-in stick could make the
menu stop with "error: file `/live/vmlinuz` not found": take the stick out and restart, then upgrade the desktop.

#### A Linux PC

The owner, 7 December 2026: "in the uefi boot, pl add instructions for linux systems too". The same bundle carries
`linux/install-thinclient.sh`, `linux/uninstall-thinclient.sh` and `linux/README.txt`. The steps mirror Windows, with
one difference: **the script never shrinks or moves a partition.** It makes `TC_DATA` (FAT32 with systemd-boot's
XBOOTLDR type since P223, ext4 before; 4 GB by default
since P222; 2 GB when that is all the room) only in space that is already unallocated (and an upgrade grows it only
into unallocated space right after it), because shrinking a mounted Linux file system (ext4, LVM, LUKS,
btrfs) from a running system is not safe. A PC that runs **Debian** itself is refused (its own `EFI/debian/grub.cfg`
is where the thin client's menu goes): use a stick there. Ubuntu, Fedora, Mint and others are fine.

**On each Linux PC** (IT, with `sudo`):
1. Back up anything important. Check the PC starts in UEFI mode (`/sys/firmware/efi` exists) and has `sgdisk`,
   `efibootmgr` and `mkfs.vfat` (Debian or Ubuntu: `apt install gdisk efibootmgr dosfstools e2fsprogs`).
2. Plug in a current stick and open a terminal in its TC_INSTALL drive (or a copy of it). Run
   `sudo bash linux/install-thinclient.sh --dry-run --sums-sha256 <the value from the release record>`. It runs every
   check and prints every step it would take, and changes nothing.
3. **No free space:** the dry run says so and stops. Start the PC from a live USB stick with GParted (GParted Live,
   or an Ubuntu or Debian live stick), shrink a partition by at least 2048 MB, leave the space **unallocated**, start
   the PC normally and repeat step 2. An encrypted (LUKS) or LVM disk needs IT's care, or a stick instead. A second
   disk with free space can be given with `--disk /dev/DISK`.
4. Run it for real: `sudo bash linux/install-thinclient.sh --sums-sha256 <value>`. It:
   - makes `TC_DATA` in the free space (GPT attributes 62 and 63 set, as on Windows: hidden, no automount) and copies
     the system and an empty vault file to it;
   - copies the boot files to `EFI/thinclient` (shim and, since P223, systemd-boot), systemd-boot's settings to
     `loader/loader.conf` on the EFI partition and its lines to `TC_DATA`; the menu lists Windows and every other
     system's loader on that EFI partition (P218; before, the setup wrote one line for the PC's Linux). A PC whose EFI
     partition already has another systemd-boot's settings is refused (use a stick). A desktop set up inside Linux
     before P223 (ext4 `TC_DATA`) keeps GRUB when it is upgraded;
   - adds the "Thin client" boot entry first, the old boot order after it (`efibootmgr`);
   - enables `thinclient-bootorder.service`, which puts the entry first again when Linux starts, if a system update
     (`grub-install`) moved it.
   It writes its record (`/var/lib/thinclient/install.json`, root only) before the disk changes and updates it at
   every step (started, partition, efi, entry, done). **If a step fails**, it runs the uninstall at once and stops with
   the error. It keeps a copy of the uninstall script in `/var/lib/thinclient/`.
5. Restart, then as for Windows: the menu, the approval code, `approve-thinclient.sh 'CODE'`, the device record.

**Upgrade or remove later** (owner, 11 December 2026): run `sudo bash linux/install-thinclient.sh` again from a
current stick's TC_INSTALL drive. It shows "Installed: X · This bundle: Y" and 1 Upgrade, 2 Remove (REMOVE typed),
3 Cancel (`--upgrade` or `--remove` choose without asking). Upgrade writes the new version into the slot not in use,
replaces the boot files and the menu, puts the boot entry first and writes the trial last; a `TC_DATA` smaller than
4096 MB grows when the space right after it is unallocated. No new approval. A new setup gets 4096 MB (2048 MB when
that is all the room, with a note).

**Undo:** start Linux from the menu, then `sudo bash /var/lib/thinclient/uninstall-thinclient.sh`
(`--dry-run` first to see what it does). It reads the record and undoes only what the setup reached: the boot entry
(only the recorded one, and only if it points at `EFI\thinclient\shimx64.efi`) and the old boot order, the service,
the boot files, and `TC_DATA` (only the recorded partition number at the recorded start sector, and only if its label
is `TC_DATA` or empty), which is wiped before it is deleted (P218: zeros over all of it up to 8 GB; above that each
file overwritten and deleted, then its first and last 64 MB zeroed; it says how much). The space stays unallocated;
grow a partition back with GParted from a live stick if wanted.
Then delete the PC's node on the private network's server.

**Tried:** the dry run on the test VM (Ubuntu, UEFI): with no free space it stops with the message above; with free
space simulated it prints every step and the menu, and nothing on the disk, the EFI partition or the boot entries
changed. The uninstall's refusals (a partition at another start, a partition labelled otherwise, a boot entry that is
not ours) were tried there in dry-run mode too. **Not yet tried for real** on a Linux PC or a virtual one.

### The signed settings file (P194)

The image carries only the settings file's address (`settings.url`) and the public key that signs it. Everything else
the thin clients use (the Desk, hosts, printers, control server, consent rules, update address) is in the file.

1. **Who:** the administrator who holds the signing key (on their own computer or the build host, never on a thin
   client or in a repository).
2. **Once:** make a signing key (`gpg --quick-gen-key "thin client settings" ed25519 sign never`), export its public
   key (`gpg --export "thin client settings" | base64 -w0`) into the private profile's `settings.keyring_b64`, and set
   `settings.url` (for the office: the private network's server's public name, under `/thinclient/settings/`, for example `https://<server name>/thinclient/settings/settings.json`; see the Headscale README).
   Build the image (step 1).
3. **Every change** (a new Desk address, a printer, the consent timeout): edit the private profile, then
   `python3 integrations/thinclient/sign_settings.py --profile PROFILE.json --key "thin client settings" --out OUT`.
   It checks every value against its range and writes `settings.json` and `settings.json.sig` with a new serial.
4. Copy both files to the address (on the private network's server: the host folder's `thinclient-settings/`, which its small read-only web server serves). Running thin clients take it within
   `settings_interval_minutes` (5); only the parts that changed restart (a new Desk address restarts the browser).
5. **Check:** the journal line `thinclient-settings: applied serial N` on a thin client, or the new Desk on screen.
**Production** (owner, 7 December 2026):
- **The key** lives on the production host, in `/root/thinclient-settings-gnupg` (root-only, ed25519, uid "Thin client
  settings (production)", **no passphrase**, so it can sign without a person typing one). It never leaves the host
  except as the owner's copy.
- **The owner's copy:** the owner runs, themselves, over their own ssh session,
  `sudo GNUPGHOME=/root/thinclient-settings-gnupg gpg --export-secret-keys --armor "Thin client settings (production)"`
  and pastes the output straight into their password manager. An agent never runs this command or sees its output.
- **Signing:** on the production host, as root,
  `GNUPGHOME=/root/thinclient-settings-gnupg python3 integrations/thinclient/sign_settings.py --profile <private
  profile> --key "Thin client settings (production)" --out <Headscale folder>/thinclient-settings`.
  Running thin clients take the new file within `settings_interval_minutes`.
- **Where it is served:** `https://<vpn host>/thinclient/settings/settings.json` (guide `private-network.md`, step 8):
  the image's `settings.url`. Only that file and its signature are served there.
- **A lost or exposed key:** make a new key, put its public part in the profile, build and hand out a new image
  (old images keep refusing files signed by the new key, and keep their last good copy), then sign with the new key.
6. **When it goes wrong:** a file with a bad signature, a value out of range or an older serial is refused and the
   thin client keeps its last good copy (journal: "the last good copy stays"). A thin client with no copy and no file
   shows "This computer is waiting for its settings". Never put a network key, a password or a token in the profile.
7. **The start screen's logo** (owner, 7 December 2026: "build it with an option to add logo later as we supply other
   parameters"). Every start shows the logo coming together from 60 thin vertical lines flipping in from left to right (owner,
   8 December 2026), then the Desk. The logo is not in
   the image, so changing it needs no new image:
   - put the logo file (`.svg` or `.png`, at most 2 MB) beside the private profile and set
     `start_screen.logo_file` to its name; `start_screen.style` (`flip` or `tiles`), `start_screen.grid` (lines,
     4 to 120, default 60; or tiles per side, 4 to 24) and
     `start_screen.seconds` (1 to 10, default 4) set the look;
   - sign as in step 3: `sign_settings.py` writes `logo.svg` or `logo.png` next to `settings.json` (the logo first) and
     signs its SHA-256 into the file; copy all three files to the address, the logo first;
   - **check:** restart one thin client: the new logo comes together, then the Desk. The journal says `new logo kept`;
     `the fetched logo does not match the signed settings; refused` means the logo file and the signed file do not
     belong together (copy both again);
   - without a logo set, a thin client shows our built-in Unformat logo; a client's logo stays in the private profile
     and on the settings server, never in a repository;
   - **images built before 7 December 2026** refuse a settings file that names a logo (they do not know the setting)
     and keep their last good copy. Set a logo only once every thin client runs an image from this change; a file
     without a logo, grid or time still reaches the older ones.
8. **Sign-out** ends on the company website (the ERP's landing page). A thin client does not open it: a page it may
   not open sends the browser back to the Desk, which shows the sign-in page. The website does not need to be in
   `allowed_hosts`.
9. **A PC without a cable:** every image has Wi-Fi (on by default since 7 December 2026). With no network after
   20 seconds it shows "Choose a Wi-Fi network": pick the network and type its password once. The PC keeps it in the
   stick's vault and connects by itself from then on (8 December 2026). If the page names a problem with the card:
   "no driver" means a card this image does not support (tell the administrator the PC's model); "switched off" means
   a Wi-Fi switch or key, or Windows' Fast startup on a PC that also runs Windows (the desktop installer turns it
   off; on an older setup start Windows, choose Restart, then start the thin client). A stick moved to another PC
   asks once more there. Without settings or network the start page says what it waits for; it is never blank.
   At later starts a saved network connects by itself (the start page says "Connecting to <network>"; up to
   45 seconds). **If it asks again at every start:** read `wifi-start.log` on the stick's data partition (TC_DATA,
   on any computer) and give its last lines to the administrator: it says whether the vault was open, how many
   networks were put back, and whether the network came up. It never holds a password.
10. **Office desktop, from the stick's TC_INSTALL drive:** right-click `install.cmd`, "Run as administrator". It passes
   the build's fingerprint (printed by `stick_in_container.sh`, written in the release record); compare the printed
   fingerprint with the record.

### Support with the person's consent: Get help (P194, P198, P347; owner, 26 December 2026)

**Purpose:** a helper sees the person's screen to help them, view only, only with the person's click, and never a page
the helper may not open (it is grey). Guide `thin-clients.md`, section 34; the shared contract
`integrations/desktop-client/CONTRACT.md`, section 17.

**Who:** the person at the thin client asks. A **helper** takes it: for a work question, a manager above the person (by
"reports to" in the ERP, up the line), or an administrator when there is none; for a computer question, an
administrator. A paused administrator does not count, and nobody helps themselves. The ERP checks this at every step.
**View-only is the baseline** (owner, 21 December 2026): the helper never types, clicks or runs anything on the thin
client; the thin client itself drops keys, clicks and pasted text, whatever the helper's side does.

**Replaced on 26 December 2026** (CONTRACT.md section 17): an administrator connecting UltraVNC Viewer from their own
computer over the private network (P348, 21 December 2026), and the owner's list "Who may view screens for support"
(P198, 25 December 2026; guide section 32). Administrators' computers no longer reach the thin client's support port;
only our relay on the server does. What happens to the viewer already installed on administrators' computers is for
the owner to decide (not decided here).

**Each time:**

1. **The person** asks for help in their Desk, choosing a work or a computer question.
2. **A helper** sees the request in their own Desk and takes it. Another helper taking it a moment before wins; the
   request then leaves the list.
3. **The thin client** asks the ERP itself whether this view may start and who the helper is, then shows the person a
   question with the helper's name (drawn by the thin client, never by the page). Nothing is shown unless the person
   allows it; no click within `support.consent_timeout_seconds` (30) counts as no answer.
4. **After Allow**, the helper's Desk shows the person's screen. A page the helper could not open themselves is grey; so
   is the whole screen while another window is in front, the screen is locked or the Desk is put away. The person sees
   a strip while the view runs, with **End now**.
5. **The view ends** when the person presses **End now**, the helper ends it, the ERP no longer allows it (checked every
   20 seconds; with no answer from the ERP it ends 50 seconds after the last yes), the thin client cannot cover a page
   in time, or after 60 minutes (`support.max_session_minutes`, never more than 60).

**What is checked by the system, not by a person:** the helper's right (the ERP), the thin client's own key (no key, no
view), the relay's tag (`tag:support-relay`) and the attempt it names (one connection per attempt), view only, the grey boxes. Nothing to tick.

**Record:** the ERP keeps who asked, who took it, the answers, start, end and reason (the request's record). The thin
client keeps one line per event in its journal and `support-log.jsonl` (on a stick's or desktop's `TC_DATA` partition):
the request's id, the helper's name, the time and the answer. No picture and no page name is kept anywhere. When a view
matters (a complaint, an incident), the administrator copies the request's record and the PC's lines into the incident
record.

**When it goes wrong:**
- The person never sees the question: the thin client's `support-log.jsonl` says why: `refused: not allowed` (the ERP
  did not allow it), `refused: no answer from the ERP`, or `refused: busy` (another view runs). A thin client whose key
  the ERP did not keep (no TPM proof and no approval since its start, guide section 31) cannot be viewed until its next
  proof or approval.
- The question was allowed but no picture comes: the log shows whether the relay connected (`relay connected`) or was
  refused (`refused: not the relay`, `refused: another attempt`, `refused: the attempt was used`, `refused: no view
  open`). Check that the relay runs, is
  tagged `tag:support-relay`, and that the private network's policy opens TCP 5900 of the thin clients to that tag.
- The view ends at once with every page grey: the thin client could not confirm a cover in time (`cover_failed` in the
  ERP's record); try again, and if it repeats, open a work item with the PC's log lines.
- **Nobody at the screen** (overnight, a stuck screen): nobody can be helped without the person's click. Restart the PC
  (it reloads the image).

### The support report (owner, 10 December 2026)

Each thin client sends a short text report four minutes after it starts and every `support.report_minutes` (60) after
that: its node name, the system's slot and version, the uptime, the Wi-Fi start note, the Bluetooth state (P205) and
this start's log lines of the thin client's own services. It goes through the sign-in gate to the settings server and
replaces that node's last one. It holds no password, no Wi-Fi network name, no serial number and no Bluetooth address
(masked). If the node has not joined yet at the four-minute mark, the report waits for it up to 10 minutes.

**Phone sign-in finds no Bluetooth** (the browser asks "Turn on Bluetooth?" and cannot): read the report's Bluetooth
section, starting with its `state:` line.
- "no adapter", with a wireless USB device listed and a failed firmware line: the image lacks that chip's firmware (a
  work item).
- "blocked in hardware" ("hard on"): a key (often Fn plus the airplane key), a switch, or Bluetooth turned off in the
  PC's firmware setup. Lift it there; software cannot.
- "blocked by software" ("soft on"): since P205 the start step lifts this by itself, and since 1 January 2027 also
  when Bluetooth is switched off during use (a flight-mode key). When it stays, read the
  `thinclient-bluetooth-on@rfkillN` lines in the services section: "blocked again ... left blocked" means something
  switched it off again at once (a key held down, or the PC's firmware); press the key once more or restart the thin
  client. If the switch changed more than five times within 10 seconds (every change starts the step, our own lift
  too), systemd stops starting the step for a moment (its start limit), so a block can stay with no line of the step
  for it; press the key again after 10 seconds. Otherwise open a work item with the report.
- "not powered": no block, but BlueZ did not switch the adapter on. Restart the thin client once; if it stays, open a
  work item with the report.
Meanwhile a USB Bluetooth adapter works.

**Set up on the server** (operator, once, at the release that brings it):
1. Make the folder next to `thinclient-settings/`: `thinclient-reports/` with a `.incoming/` folder inside, both owned
   by nginx's user in the container (uid and gid 101), mode 700. Nobody else on the host needs to read it.
2. Recreate the settings server with `REPORTS_FOLDER` pointing there (`settings.compose.yml`; save its logs first).
3. Render the proxy route with the Headscale profile's `reports_from` set to the sign-in gate's internal address
   (`GATE_ADDRESS` of `signin-gate.compose.yml`) and install it. Check: a `PUT` to `/thinclient/reports/x/report.txt`
   from the internet is refused (403), and a `GET` of any report is refused.

**Read a report** (administrator, on the host, as root): `thinclient-reports/<node name>/report.txt`. The node name is
the one `headscale nodes list` shows. A thin client that has not joined, or has no gate in its settings, sends none.

**Turn it off:** set `support.report_minutes` to 0 in the profile and sign the settings again.

### A Windows job given up (owner, 21 December 2026)

**Replaced (owner, 23 December 2026):** the Windows jobs were removed from the image in the update after v1.14 (guide
`docs/guides/thin-clients.md`, section 27). No PC restarts into Windows for a job any more and the support report has no
"Windows jobs" section, so this procedure has nothing left to do. A PC that ran an earlier version may still hold a job
note on TC_DATA (`windows-job.json`): it is not read and can stay. The procedure as it was is kept at the tag
`archive/tc-next-to-windows-20261223`.

### Sound and camera devices in the support report (24 December 2026)

**Who:** the administrator who reads the support reports. **When:** a person says the speaker, the microphone or the
camera does not work on a thin client. Nothing about it is shown on the PC's screen.
1. Open the PC's latest support report, section "Sound and camera devices (whether a driver took each)", or run
   `ssh root@<its address> tc-diag media` (SOP [Looking inside a thin client](thin-client-look-inside.md)).
2. Read the `summary:` line first:
   - "N WITHOUT A DRIVER": a device was found but the image has no driver for it (`driver (none)` on its line). Note
     the device's line (bus, address, vendor:product ID) in a work item for the image; nothing can be fixed at the PC.
   - all with a driver but "sound cards made: 0" or "cameras made: 0": the driver took the device and failed to start
     it. Read the kernel lines below the list (the sound and camera driver messages) and add them to the work item.
   - "no sound or camera device found on the PCI or USB bus": the PC has none, it is switched off in the PC's firmware
     setup, or it is on a bus the report does not read (such as some laptops' built-in cameras); check the firmware
     setup before a work item.
   - On a PC with desks (27 December 2026): a USB camera or headset that a desk holds shows `driver usbfs` on its line
     in the PC's own report, and no camera or sound card is made for it there. That is expected, not a failure: QEMU
     holds it for the desk. Find which desk in the same report's "Desks (P281)" section (`camera|<port>|` or
     `sound|<port>|` under `desk N`), then read that desk's own support report, where the device has its own driver.
     A person in desk 2 without a camera: check that the camera is on desk 2's seat (the hub of desk 2's keyboard) or
     pinned to desk 2 (`host.seats`); a loose camera goes to the first desk with a keyboard and no camera (guide
     [Thin clients](../guides/thin-clients.md), section 14.3).
3. Record the PC, what the report said and the work item with the device record.

### The Web app's sites (P219)

**Who:** the operator, after the owner's written approval of each site or domain. **When:** a site is added, changed
or removed.

1. **Only approved domains.** The owner approves every domain by name (the first list: the income tax, GST and e-way
   bill portals with their subdomains). Other addresses the three sites need (their login, captcha and payment pages)
   are added with the owner's approval, by an over-the-air settings update (steps 3 and 4). Record the approval in the
   private records with the date.
2. **Every thin client has an image with P219 first.** An image built before P219 refuses a settings file with a `web`
   group and keeps its last good copy; check the fleet's image versions before signing a file with sites.
3. **Edit `web.sites` in the private profile** (`id`, `name`, `url`, `hosts`, optional `icon` as a `data:image/...`
   address), run `thinclient.py check`, then sign and publish the settings file as in "The signed settings file". The
   check refuses addresses, private names and the Desk's own domains.
4. **Check on one thin client:** the Desk shows "Web"; the tile opens the site; a page outside the list shows "blocked
   by administrator" and goes back. A changed list applies at the next start of the Web app, never to an open Web
   window.
5. **Removing a site:** take it out of `web.sites` and sign again; to switch the Web app off, empty the list.
6. **Tell the users what stays on a normal PC** (owner, 11 December 2026): filing with a digital signature (DSC). A USB
   token and its signer program cannot work on a thin client; thin clients file with Aadhaar OTP or EVC. Files reach
   a thin client through Drive (the department's space), never from an SMB share or the office network.

If it goes wrong: a thin client that keeps an old list has an older image or did not accept the file (the support
report shows the refusal); a site that breaks inside the Web app (a payment page in a frame, a third-party captcha)
needs another domain, which goes back to step 1.

### The web sites list from the ERP (P374)

**Who:** the operator installs it once, after the owner's go for the release; then the admin (System Manager) keeps the
list on the ERP page "Web sites on thin clients" (guide [Thin clients](../guides/thin-clients.md), section 23a). **When:**
once per settings server; again when the token is changed.

1. **The update with P374 on the PCs first.** Older images ignore `web.media_sites` and `settings_safety_minutes` and
   do not hear the nudge (they fetch every `settings_interval_minutes` as before).
2. **On the settings server, as root:** create the system user `thinclient-publisher` (no shell, no home) and give it
   read access to the profile, write access to the settings folder and use of the settings signing key's `GNUPGHOME`
   only. The key stays on this host; never copy it to the ERP or a laptop.
3. **The token:** make a random token of 48 characters on the host, write its SHA-256 (hex) to
   `/etc/thinclient-settings-publisher/erp-token-sha256` (root-only, mode 0600; the unit reads it as a credential) and hand the token itself to the ERP's
   site config `cloud_thinclient_settings_publisher` (`{"url": "http://<this host's private address>:8088", "token":
   "..."}`) on the server, never through a chat, a ticket or Git.
4. **The unit:** copy `integrations/headscale/systemd/thinclient-settings-publisher.service`, set `PUBLISH_BIND` (this
   host's private-network address), `PUBLISH_ALLOW_FROM` (the ERP's private-network address), `THINCLIENT_PROFILE`,
   `SETTINGS_FOLDER`, `SIGNING_KEY` and `GNUPGHOME` in a drop-in, `systemctl daemon-reload`, `systemctl enable --now
   thinclient-settings-publisher`. Check `curl http://<private address>:8088/healthz` answers `{"ok": true}`.
5. **The private network's policy:** the rule `tag:server` to `tag:thinclient:53317` (in
   `integrations/headscale/policy.hujson`) is applied with the policy, as every policy change (Headscale README). The
   settings server must carry `tag:server`.
6. **Check:** open the page; it shows the list in force (read once from the publisher). Save without a change: "Saved.
   Thin clients use it within a minute." On a thin client the support report or the journal shows "fetching at once:
   the server said new settings are published" within seconds.
7. **Without the ERP** (the page down, or a fix by hand): `python3 integrations/thinclient/settings_publisher.py sign`
   signs and publishes the list the publisher last kept; then `settings_publisher.py nudge settings` tells the PCs.

If it goes wrong: "Not saved. Nothing was changed. Try again." means the publisher did not take the list: its journal
(`journalctl -u thinclient-settings-publisher`) names the refusal code (`unauthorised`, `not_allowed_from`,
`bad_request`, `refused` with the settings check's own message, `sign_failed`, `busy`); the thin clients keep what they
have. A blocked
address the admin adds counts only after Save.

### Roll back

Publish the previous version's `latest.json` again (step 3.1 with the old version, signed again) and restart the PCs; a
stick whose new slot did not start has already fallen back to its good slot by itself. A desktop goes back by
itself the same way; by hand, run `install.cmd` from a stick of the previous version. Record it.

## Checks

- The published folder holds `latest.json`, its signature and the version folders only, and `latest.json` lists the
  checksums of the files in the version folder.
- The previous version is still published.
- The stick was made with `--signed-list` (the release's signed list), so its first start says "Image check, slot A:
  verified" on the console and in the support report (P221), and the support report's check line shows `release=1`
  (a release stick: a slot without its list is refused, not started unverified). A stick made without
  `--signed-list` is a test stick only; never hand one out.
- **When a PC says "was not started" after a release stick was handed out:** the stick was changed or damaged
  ("a system layer the signed list does not name", "no signed list in this slot, and this stick needs one", or a
  file that does not match). Take the stick back, do not write it again in the field; IT writes a new stick from the
  current download and keeps the old one for a look at what changed.
- A stick in a BIOS virtual PC (`qemu_stick_test.sh --bios --cpu Penryn`) starts the kiosk (P221).

## Record

The release record in the operations repository: version, commit, Debian snapshot, `chromium` version, sizes, boot
time, memory, the test results, who gave the go, the previous version (the way back), and the install bundle's
fingerprint (P218: the SHA-256 of `SHA256SUMS` on the stick's TC_INSTALL drive).

## When it goes wrong: a PC will not start

Look at the PC's screen. If the screen stops after the system image is "saved", restart the PC and, in the boot menu
(a few seconds after the start), choose **"Thin client (show messages)"** with the arrow keys and Enter: the start-up then shows
every message, including the kiosk's own errors. Photograph the screen where it stops. The lines about
`resolvconf` and `network/interfaces` that older images (before the first office PC) printed are harmless.

| What the screen shows | Likely cause | What to do |
|---|---|---|
| The PC's own "no boot device" message, or Windows starts instead | The stick is not first in the firmware's boot order (or is damaged); on a desktop, the "Thin client" boot entry is missing | Put the USB device first in the firmware; on a desktop, restart once (the startup task `ThinClientBootOrder` puts the entry first again); write the stick again if it is damaged. |
| Kernel messages, then "Unable to find a live file system" or a busybox prompt `(initramfs)` | The start-up image did not find the system slot (a USB or disk driver missing, the stick damaged or the slot empty) | Try another USB port (a USB 2.0 port is often better); grub falls back to the good slot after two failed tries on its own; write the stick again. A PC model whose stick or disk is not seen needs a driver in `STICK_MODULES`: tell the owner. |
| A black screen with a mouse pointer, or the browser restarting | The browser or sway cannot start (graphics) | Try `display_scale` or another PC; a test boot with `boot.serial_log` true shows the reason on a serial cable (sway's "Could not initialize renderer" means the graphics driver: tell the owner, with the PC model). |
| The browser's "This site can't be reached" | Network, DNS or time | Check the office network; wait a minute (the clock); the address is in the private profile. |
| The browser's "blocked by administrator" page | The page is not in `allowed_hosts` | Add the host to the private profile and build a new image. |
| "This page is blocked" after Ctrl+H, Ctrl+J or another browser shortcut | Intended: the browser's own pages are blocked (P194, 11 December 2026) | Nothing to do. The blocked page's window closes by itself and the Desk says "That page is not allowed on this thin client."; a Web-window tab that already showed a page goes back (since the keys of 25 December 2026, P198). **Replaces** "Alt+F4 closes the blocked page's window" (P194, 11 December 2026): Alt+F4 now does nothing on the thin client. If a blocked window stays open, tell the owner. If printing shows "Loading preview" for ever, tell the owner: the print pages may have been renamed in a new Chromium. |
| "error: file `/live/vmlinuz` not found" on a desktop | A desktop set up before 10 December 2026 found a plugged-in stick's TC_DATA | Take the stick out and restart; then upgrade the desktop ("Upgrade a desktop set up before"). |
| A page's own "trouble connecting to the login service" (the Drive) | An image before 10 December 2026 with the sign-in gate on: the browser blocked the page's call to the gate's private address. On an image of 10 or 11 December: the same, for the Drive shown in the Desk's frame | Update the thin client (the update or a new stick). |
| "The connection is blocked because it was initiated by a public page to connect to devices or servers on your local network" (the DMS in the Desk) | An image before the P193 fix of 11 December 2026: the Desk's frame was not allowed to reach the gate's private address | Update the thin client (the update or a new stick). |
| A printer "has not answered yet" | The printer was asleep or off at start-up | Switch it on; the PC tries again every `printer_retry_seconds`. If it never works, check the printer's address (DHCP reservation) and that IPP is on in its settings. |

If several PCs fail after an update, **roll back first**, then look for the cause.

## Private companion

The thin-client profile (the Desk address, the printers' addresses and models), the settings and update addresses, the
test profile, and the release records are in the operations repository.

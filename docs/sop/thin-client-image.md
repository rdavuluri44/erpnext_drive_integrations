# Thin clients: build, try and roll out an image, and when a PC will not start

**Status:** in use for the trial (P166: the stick and the desktop option are built and tried in a virtual PC; no real
office PC runs them yet; network boot was retired on 7 December 2026) · **Owner of this SOP:** operator ·
**Last reviewed:** 7 December 2026

## Purpose

The office's thin clients start from a USB stick that stays in the PC, or from a small partition of the PC's own disk
(the desktop option), and load their whole system into memory at every start
(`integrations/thinclient/README.md`). Nothing on a PC needs care, but three things rely on a person:

1. **A new image** is needed when Debian publishes a security fix for Chromium or the system, and when the profile
   changes (a printer's address, the Desk address). If nobody builds one, the PCs keep running an old browser.
2. **Every image is tried before the PCs get it.** A broken image breaks every PC that installs it.
3. **Rolling out and rolling back** is done by hand: publishing the signed update for the sticks, handing out a new
   bundle for the desktops, and publishing the previous version again to go back.

## Who

- **Operator:** builds, tries, publishes the update, writes sticks and bundles; approves a waiting stick; rolls back.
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

### 2. Try it

1. Make the stick image of the version (`stick_in_container.sh --out <folder>/out --version <version>`; for a try, no
   `--authkey-file`), build the same commit once more with the **test profile** (reserved addresses, `boot.serial_log`
   true; see the private companion) if the profile differs, and run
   `sudo integrations/thinclient/qemu_stick_test.sh --out <folder>/out --version <version>`. It starts a virtual PC
   with UEFI Secure Boot on (Microsoft keys enrolled, as a real PC ships); `--no-secure-boot` repeats it without.
2. Pass when `summary.txt` shows the stick starting as a USB disk, the system loaded into memory, the kiosk started and
   both printer queues listed, and `screen.png` shows the browser full-screen with no other window.
3. Record the boot time, the sizes and the memory line (`thinclient report`) in the release record.
4. Delete the test output and the build's large files once the version is published (the test VM's disk cleanup
   starts at 80 percent).

### 3. Roll out (owner's go)

1. **The sticks:** write `latest.json` and its signature for the version with
   `integrations/thinclient/stick_manifest.py --out <folder>/out --version <version> --gpg-key <key id>` (the private
   key stays with the operator; the public keyring is the profile's `update_keyring_b64`), and publish `latest.json`,
   `latest.json.sig` and the `<version>/` folder at the profile's `update_url`. A stick fetches the list, checks the
   signature and the checksums, writes the idle slot, sets a trial of two tries and falls back to the good slot if the
   new system does not start.
   **Production** (owner, 9 December 2026: updates are on in every production image):
   - **The update key** lives on the production host in `/root/thinclient-update-gnupg` (root-only, ed25519, uid "Thin
     client updates (production)", no passphrase), separate from the settings key. Its public part, base64, is the
     private profile's `update_keyring_b64`. The owner's copy is exported by the owner as for the settings key below;
     an agent never runs that export.
   - **The address** is `https://<vpn host>/thinclient/updates` (the profile's `update_url`). The settings server
     (`integrations/headscale/settings.compose.yml`) serves it from the host folder `thinclient-updates/` next to
     `thinclient-settings/`: `latest.json`, its signature, and per version only `vmlinuz`, `initrd.img` and
     `filesystem.squashfs`; anything else is 404.
   - **Publish:** copy the version folder (`<folder>/out/<version>/` with those three files) to the host's
     `thinclient-updates/<version>/`, then on the host, as root,
     `GNUPGHOME=/root/thinclient-update-gnupg python3 integrations/thinclient/stick_manifest.py --out <Headscale
     folder>/thinclient-updates --version <version> --gpg-key "Thin client updates (production)"`. Check that
     `https://<vpn host>/thinclient/updates/latest.json` answers with the new version.
2. **The desktops:** a desktop on the desktop option is updated by a new bundle (`desktop_in_container.sh`), as in
   "Office desktop without a stick".
3. Restart one PC and check: the Desk opens, sign-in with a passkey on a phone (QR code) works, a test page prints on
   each printer.
4. The other sticks fetch it about 10 minutes after a start and every 6 hours after that, and run it from their next
   restart (ask the office to restart them at the end of the day).
5. Keep the previous version's folder; delete versions older than the previous two.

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
5. Check from an administrator's device on the private network: a VNC viewer on `<node address>:5900` shows the
   kiosk. From the office network, the same port does not answer.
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
11. **A weak PC:** when fewer than two of those IDs are real, the PC still binds but its node name ends in `-weak`
    (`headscale nodes list`). Check at set-up whether the maker left the IDs empty; record it with the device record.
    Such a PC is easier to imitate: give it the same care as a lost stick when anything about it looks wrong.
12. **A repair that changes the board, the disk or the wired card** (or a firmware update that changes the Secure Boot
    state on a PC with a TPM): the vault no longer opens, so the PC shows the approval page and code as in step 8.
    Approve it once the repair is confirmed; the stick binds to the repaired PC. The vault is tried three times, five
    seconds apart, before it is given up, so a busy TPM does not cause this on its own.
13. **A Secure Boot database update** changes PCR 7 too. Microsoft is replacing its 2011 Secure Boot certificates in
    2026, and Windows Update installs the new ones into the firmware: after that, every stick and desktop sealed to that
    PC's TPM shows the approval code once. Expect a wave of codes on the desktops in the weeks Windows rolls the update
    out; check that the PC really had that update (Windows Update history), approve, and record it with the device
    record. PCs bound by fingerprint (no TPM) are not affected.

### Office desktop without a stick (P195)

The owner, 7 December 2026: set the thin client up on the office's Windows desktops themselves, so no stick is
needed. The desktop keeps Windows; a menu at start offers "Thin client" (starts after a few seconds) and "Windows".

**Why this way:** the system file (about 470 MB) does not fit the EFI partition (100 to 260 MB). A folder on C: was
the other choice, but C: is usually BitLocker-encrypted and nothing outside Windows can read it. So the installer
takes 2 GB from the end of C: for **one FAT32 partition, label `TC_DATA`**. It holds the kernel, start-up image,
system image and the node's vault file, and has no drive letter. Only the small signed boot files go on the EFI
partition. One partition is also the simplest to remove.

**Build the bundle** (operator, on the build host): build the image as in step 1 with the office profile, then
`sudo integrations/thinclient/desktop_in_container.sh --out OUT --version VERSION` (optional `--menu-seconds N`,
default 5, 1 to 30). The folder `OUT/VERSION/desktop/` is the bundle: copy it to a USB stick or a share. It holds
**no key**: each desktop's first join is approved by an administrator.

**On each desktop** (owner or IT, signed in to Windows as an administrator):
1. Back up anything important. Have the PC's **BitLocker recovery key** at hand (the Microsoft account, or IT's
   record). Note whether **Secure Boot** is on.
2. Copy the bundle folder to the PC (or open it from the USB stick).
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

**Undo:** start Windows (the menu's "Windows" entry), then as administrator `.\uninstall-thinclient.ps1`. It removes
the entry, the task, the boot files and `TC_DATA`, and gives the space back to C:. Then delete the PC's node on the
private network's server.

#### A Linux PC

The owner, 7 December 2026: "in the uefi boot, pl add instructions for linux systems too". The same bundle carries
`linux/install-thinclient.sh`, `linux/uninstall-thinclient.sh` and `linux/README.txt`. The steps mirror Windows, with
one difference: **the script never shrinks, resizes or moves a partition.** It makes `TC_DATA` (ext4, 2 GB by
default) only in space that is already unallocated, because shrinking a mounted Linux file system (ext4, LVM, LUKS,
btrfs) from a running system is not safe. A PC that runs **Debian** itself is refused (its own `EFI/debian/grub.cfg`
is where the thin client's menu goes): use a stick there. Ubuntu, Fedora, Mint and others are fine.

**On each Linux PC** (IT, with `sudo`):
1. Back up anything important. Check the PC starts in UEFI mode (`/sys/firmware/efi` exists) and has `sgdisk`,
   `efibootmgr` and `mkfs.ext4` (Debian or Ubuntu: `apt install gdisk efibootmgr e2fsprogs`).
2. Copy the bundle folder to the PC and open a terminal in it. Run
   `sudo bash linux/install-thinclient.sh --dry-run --sums-sha256 <the value from the release record>`. It runs every
   check and prints every step it would take, and changes nothing.
3. **No free space:** the dry run says so and stops. Start the PC from a live USB stick with GParted (GParted Live,
   or an Ubuntu or Debian live stick), shrink a partition by at least 2048 MB, leave the space **unallocated**, start
   the PC normally and repeat step 2. An encrypted (LUKS) or LVM disk needs IT's care, or a stick instead. A second
   disk with free space can be given with `--disk /dev/DISK`.
4. Run it for real: `sudo bash linux/install-thinclient.sh --sums-sha256 <value>`. It:
   - makes `TC_DATA` in the free space (GPT attributes 62 and 63 set, as on Windows: hidden, no automount) and copies
     the system and an empty vault file to it;
   - copies the boot files to `EFI/thinclient` and the menu to `EFI/debian/grub.cfg`; the menu's second entry starts
     the PC's own Linux (the loader of the first boot entry before the setup), and Windows too when the PC has it;
   - adds the "Thin client" boot entry first, the old boot order after it (`efibootmgr`);
   - enables `thinclient-bootorder.service`, which puts the entry first again when Linux starts, if a system update
     (`grub-install`) moved it.
   It writes its record (`/var/lib/thinclient/install.json`, root only) before the disk changes and updates it at
   every step (started, partition, efi, entry, done). **If a step fails**, it runs the uninstall at once and stops with
   the error. It keeps a copy of the uninstall script in `/var/lib/thinclient/`.
5. Restart, then as for Windows: the menu, the approval code, `approve-thinclient.sh 'CODE'`, the device record.

**Undo:** start Linux from the menu ("This PC's system"), then `sudo bash /var/lib/thinclient/uninstall-thinclient.sh`
(`--dry-run` first to see what it does). It reads the record and undoes only what the setup reached: the boot entry
(only the recorded one, and only if it points at `EFI\thinclient\shimx64.efi`) and the old boot order, the service,
the boot files, and `TC_DATA` (only the recorded partition number at the recorded start sector, and only if its label
is `TC_DATA` or empty). The space stays unallocated; grow a partition back with GParted from a live stick if wanted.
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
10. **Office desktop bundle:** right-click `install.cmd`, "Run as administrator". It passes the build's fingerprint
   (printed by `build_desktop.sh`, written in the release record); compare the printed fingerprint with the record.

### Support with the person's consent (P194)

1. The administrator connects with a VNC viewer to the thin client's private-network address (from a `tag:admin`
   device only).
2. The person at the thin client sees "Support wants to see your screen: Accept / Decline" with the administrator's
   device and name. Nothing is shown unless they accept; no answer within `support.consent_timeout_seconds` (30) is a
   refusal.
3. While it runs, a red banner shows with **End now**; the session also ends when the administrator disconnects or
   after `support.max_session_minutes` (60).
4. **Record:** every request and answer is logged on the thin client (journal, and `support-log.jsonl` on a stick's or
   desktop's `TC_DATA` partition). The log is not sent anywhere yet: when a support
   session matters (a complaint, an incident), the administrator copies the PC's log line into the incident record.
5. **Nobody at the screen** (overnight, a stuck screen): support cannot look. Restart the PC (it reloads the image).

### Roll back

Publish the previous version's `latest.json` again (step 3.1 with the old version, signed again) and restart the PCs; a
stick whose new slot did not start has already fallen back to its good slot by itself. A desktop goes back by
installing the previous bundle. Record it.

## Checks

- The published folder holds `latest.json`, its signature and the version folders only, and `latest.json` lists the
  checksums of the files in the version folder.
- The previous version is still published.

## Record

The release record in the operations repository: version, commit, Debian snapshot, `chromium` version, sizes, boot
time, memory, the test results, who gave the go, and the previous version (the way back).

## When it goes wrong: a PC will not start

Look at the PC's screen. If the screen stops after the system image is "saved", restart the PC and, in the boot menu
(a few seconds after the start), choose **"Thin client (show messages)"** with the arrow keys and Enter: the start-up then shows
every message, including the kiosk's own errors. Photograph the screen where it stops. The lines about
`resolvconf` and `network/interfaces` that older images (before the first office PC) printed are harmless.

| What the screen shows | Likely cause | What to do |
|---|---|---|
| The PC's own "no boot device" message, or Windows starts instead | The stick is not first in the firmware's boot order (or is damaged); on a desktop, the "Thin client" boot entry is missing | Put the USB device first in the firmware; on a desktop, restart once (the startup task `ThinClientBootOrder` puts the entry first again); write the stick again if it is damaged. |
| Kernel messages, then "Unable to find a live file system" or a busybox prompt `(initramfs)` | The start-up image did not find the system slot (a USB or disk driver missing, the stick damaged or the slot empty) | Try another USB port (a USB 2.0 port is often better); grub falls back to the good slot after two failed tries on its own; write the stick again. A PC model whose stick or disk is not seen needs a driver in `STICK_MODULES`: tell the owner. |
| A black screen with a mouse pointer, or the browser restarting | The browser cannot start (graphics) | Try `display_scale` or another PC; a test boot with `boot.serial_log` true shows the reason on a serial cable. |
| The browser's "This site can't be reached" | Network, DNS or time | Check the office network; wait a minute (the clock); the address is in the private profile. |
| The browser's "blocked by administrator" page | The page is not in `allowed_hosts` | Add the host to the private profile and build a new image. |
| A printer "has not answered yet" | The printer was asleep or off at start-up | Switch it on; the PC tries again every `printer_retry_seconds`. If it never works, check the printer's address (DHCP reservation) and that IPP is on in its settings. |

If several PCs fail after an update, **roll back first**, then look for the cause.

## Private companion

The thin-client profile (the Desk address, the printers' addresses and models), the settings and update addresses, the
test profile, and the release records are in the operations repository.

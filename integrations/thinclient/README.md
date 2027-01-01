# Thin clients (P166)

## Purpose

A PC starts from a USB stick (or from a small partition of its own disk, the Windows desktop option) and shows one
full-screen browser on the Desk. The whole system runs in memory, so every start is a clean machine and nothing is
kept when it is switched off.

*Status: the stick and the desktop option are built and tried in a virtual PC on the test VM (see the SOP and "What
is not done yet"). **Network boot was built and tried out, then retired on 7 December 2026** (see "History: network
boot").*

Development of this module is assisted by AI agents (see the repository README).

## How it works

```
power on ──> the PC's firmware (Secure Boot on) ──> Debian's signed shim and systemd-boot (P223; an old BIOS PC: grub),
                                                    from the stick's boot partition (or the desktop option's EFI folder)
        ▼
systemd-boot: the good system slot ──> Linux + live-boot reads filesystem.squashfs from the stick as it runs (the desktop: into memory)
        ▼
systemd -> thinclient-kiosk.service: user "kiosk" -> sway -> Chromium --kiosk on the Desk address
           thinclient-printers: CUPS queues by fixed address (driverless IPP Everywhere)
           thinclient-settings: the signed settings file;  thinclient-tailnet: the private-network node and the support screen
```

- **System:** Debian 13 (trixie), built by `build.sh` with `mmdebstrap` from a pinned snapshot of the Debian
  archive (`snapshot.debian.org`), so one profile and one commit give the same package versions. Packages are
  installed without "recommends"; manuals, documentation (except the copyright files) and translations are left out.
  One exception, built by us: tpm2-tss 4.1.7 (`packages/tpm2-tss/`, Debian's own packaging on the signed upstream
  tag) replaces Debian 13's 4.1.3-1.2, which has open upstream advisories; its .debs are pinned by SHA-256 in
  `thinclient.py` (`OWN_DEBS`), and the build stops if any other tpm2-tss version is in the image (24 December 2026,
  register THINCLIENT-24).
- **Boot: Debian's `live-boot`.** The stick reads its system as it runs (no `toram` since 7 December 2026: copying
  the whole system into memory first made the start slow; the stick stays in anyway, it holds TC_DATA). The desktop
  option keeps `toram`, because its system sits on TC_DATA, which must be free for the vault file. Chosen over mkosi: live-boot's initramfs keeps the
  squashfs **compressed** in memory, with a memory overlay for changes. mkosi's simplest
  in-memory form is one large initrd that the kernel unpacks **uncompressed** into memory (about three times the
  size), which matters on a 4 GB machine; its other forms need a disk or a second boot stage of our own.
  live-boot is part of Debian, maintained with it and covered by the same snapshot.
- **Kiosk:** `sway` (a Wayland compositor; since P219, 11 December 2026, in place of `cage`) runs Chromium full-screen
  for the unprivileged user `kiosk` (no password, no shell), with our configuration only
  (`/usr/share/thinclient/sway/config`): no key binding that does something (Alt+F4 and Ctrl+N are bound to `nop`
  since the keys of 25 December 2026, P198; see "Keys" below), Ctrl+Alt+F1 to F12 are plain keys (`srvrkeys:none`,
  no switching to a text console), no Xwayland (the build stops if the package is there), no sway messages. logind has
  no consoles (`NAutoVTs=0`) and ends what the kiosk's session started when that session ends (`KillUserProcesses=yes`
for the kiosk user only), every getty, the debug shell and Ctrl+Alt+Del are masked, root is locked, magic SysRq is
  off. When the browser is closed, sway ends and systemd starts both again. Without Web sites the screen is exactly as
  before: the Desk alone, no bar.
- **Touchpads** (P247, owner, 14 December 2026): as on Windows. A tap clicks (`touchpad.tap`), two fingers scroll the
  "natural" way (`touchpad.scroll`), a two-finger tap is a right click and the touchpad is ignored while typing.
  libinput's own defaults (no tap, reversed scrolling) had never been changed, so on a laptop a tap did not click and
  scrolling felt reversed. `lib/thinclient/tctouchpad` sends `swaymsg input type:touchpad ...` at every sway start (an
  `exec` in sway's configuration) and again when a new signed file changes `/etc/thinclient/touchpad.json`
  (`thinclient-settings`, group `touchpad`), so a change takes effect at once, without restarting the kiosk.
  **Pointer speed** (owner, 21 December 2026: "increase the mouse speed by lets say 25%", mice and touchpads): sway's
  configuration sets `pointer_accel 0.25` for `type:pointer` and `type:touchpad`, fixed in the image, not a setting.
  libinput's speed runs from -1 to 1 (0 is its default) and is not a percentage: 0.25 is a quarter step up, with its
  adaptive acceleration kept. `tctouchpad` never sends `pointer_accel`.
- **Browser:** started with `--kiosk`, its profile in `~/.browser` (memory) and **wiped at every start**.
  Managed policy (`/etc/chromium/policies/managed/thinclient.json`): only the allowed hosts open
  (`URLBlocklist *`, `URLAllowlist`), no developer tools, password manager, sign-in to Chromium, guest or extra
  profiles. Extensions: only ours, loaded from the image with `--load-extension`; no other extension can arrive
  (`BlockExternalExtensions`, the store and the extensions page blocked, extension files from websites refused by
  Chromium, the profile empty at every start). Until 11 December 2026 the policy also had
  `ExtensionInstallBlocklist ["*"]`, which made Chromium 156 refuse our own extension too (P194). Print preview and the PDF viewer stay allowed (printing needs them).
  The browser's own pages are blocked as well (P194, 11 December 2026): since Chromium 147 `*` no longer covers them,
  so each internal scheme is listed (`chrome://*`, `chrome-untrusted://*`, `devtools://*`, `view-source:*`), and the
  pages the shortcuts and the menu open by name (`chrome://history`, `downloads`, `settings`, `bookmarks`, `policy`,
  `flags`, `extensions`, `inspect`, `task-manager` and the rest in `tcsettings.INTERNAL_PAGES`). Only the pages the
  kiosk needs stay open, by their exact names: `chrome://print`, `chrome-untrusted://print` (the preview pane) and
  the PDF viewer (`tcsettings.KIOSK_BROWSER_PAGES`). Before, `*` refused the preview pane and print preview stayed on
  "Loading preview".
  `LocalNetworkAccessAllowedForUrls` lists the same hosts (`https://[*.]<host>`; owner's HP, 10 December 2026): the
  sign-in host is reached through the sign-in gate's private-network address (P193), and Chromium blocks a page on a
  public address (the Drive's own sign-in page) from calling a private address unless the policy allows that page.
  Without it the Drive showed "We're having trouble connecting to the login service". No other site is allowed.
  `LocalNetworkAccessPermissionsPolicyDefaultEnabled` (P193, 11 December 2026) lets the same sites do this from a frame
  of the Desk (the Drive and the DMS), which Chromium 156 otherwise blocks.
- **Sign-in: by the person's phone only** (owner, 2 December 2026: a USB security key "is not an option. it can
  be exchanged more easily than a personal phone"). The passkey stays on the phone; Chromium's own "use a phone"
  sign-in shows a QR code and checks that the phone is near over Bluetooth: `bluez` is installed and the
  `bluetooth` service enabled (setting `bluetooth`), and the kiosk user is in the `bluetooth` group. USB Bluetooth
  adapters need firmware: by default the image carries Debian's Bluetooth firmware for Realtek, Intel, MediaTek,
  Qualcomm/Atheros and the Broadcom chips Debian ships (`firmware_packages`, below). Allowing only phones is a rule
  of the sign-in service, not of the thin client (see the guide). Each Bluetooth radio switch is switched on as it
  appears (P205: `thinclient-bluetooth-on`, from `/etc/udev/rules.d/71-thinclient-bluetooth-on.rules` through
  `thinclient-bluetooth-on@rfkillN.service`), because a laptop keeps the switch state its other system left; a block
  by a key or the firmware setup stays and is reported. The same step runs again at every change of the switch during
  use (1 January 2027: the same rules file, `ACTION=="change"`), so a flight-mode key does not leave Bluetooth off; a
  switch blocked again within 10 seconds of a lift is left blocked and logged once (no fight). Wi-Fi is switched on at
  start only. The pairing window closes by itself (1 January 2027): customize.sh adds `PairableTimeout = 1` under
  `[General]` of BlueZ's own `/etc/bluetooth/main.conf`, so pairing normally closes again after about a second, and
  `thinclient-bluetooth-pairable.service` turns pairing off once after every start of BlueZ; phone sign-in does not
  pair.
- **Printing:** CUPS, no discovery (no Avahi, no cups-browsed). `thinclient-printers` creates each queue from the
  profile with `lpadmin -m everywhere` (driverless IPP Everywhere at `ipp://<address>/ipp/print`). A printer that
  does not answer yet (asleep, off) gets a placeholder queue that is listed but **refuses jobs with a clear reason**;
  a timer retries until it answers. No HP drivers: if driverless printing fails on a printer, that is a question for
  the owner, not something to add here.
- **Network and time:** systemd-networkd (DHCP on every wired port), systemd-resolved, systemd-timesyncd. The kiosk
  does not wait for either (7 December 2026): it starts at once with the start page, which waits until the Desk
  answers. The start waits at most `time_wait_seconds` (5) for the clock. **The PC's hardware clock** (22 December
  2026): where Windows is present on the PC's own disks (a Microsoft reserved or Windows recovery partition, NTFS or
  BitLocker), Windows keeps that clock in local time, so `thinclient-clock rtc` (early, before timesyncd) writes
  `/etc/adjtime` LOCAL and sets the clock from the hardware clock read in the image's time zone; timesyncd then never
  lets the kernel write the hardware clock, so Windows' clock is left alone. A PC with the thin client only stays UTC,
  as before. `thinclient-clock net` then waits `clock.server_wait_seconds` (30) for the internet time and, without it,
  sets the clock from our own server's HTTPS answer (its Date). Nothing is shown; the steps are in the support report. On a PC without a cable, the Wi-Fi page's
  own program asks for its page after 20 seconds without network (45 seconds when the stick has a saved network; it
  listens first): it writes `wifi-needed.js` next to the start page, and the start page, which looks for it every 2
  seconds, opens the Wi-Fi page itself (P207, 10 December 2026: the browser was restarted for it, which blanked the
  screen and played the start again). The browser is restarted only for the approval page of a new PC, and when the
  settings change what it shows; the approval page opens the Desk itself once it is approved. Saved networks go back to iwd before iwd starts (`thinclient-wifi-restore.service`), the start
  page says "Connecting to <network>" meanwhile, and the Wi-Fi page moves on by itself once any network is up
  (owner's HP, 9 December 2026). Each start leaves a short note, `wifi-start.log` on the stick's data partition
  (vault open or not, networks put back, network up or page shown; never a password).
- **Downloads (P190):** the browser downloads into `~/Downloads` in memory (`DownloadDirectory`, no prompt). The helper
  `thinclient-downloads` (service `thinclient-downloads`, user `kiosk`, `127.0.0.1:8765` only) lists finished files and
  serves or removes them for the Desk page, and only for the Desk's own address (`/etc/thinclient/desk-origin`,
  rendered from `desk_url`) with the header `X-Thinclient: 1`. The Desk hands each file to Drive (see the Desk guide).
  Files over 512 MB and partial files are never listed. `AuthSchemes` is `negotiate`, so the browser never shows its own
  username and password box (our sign-in uses tokens).
- **Logs:** the journal is in memory (32 MB at most). `thinclient-report` writes one line about memory and the
  browser two minutes after start and every ten minutes (for the trial's memory measurements).
- **Support report** (owner, 10 December 2026: the HP's Wi-Fi start note was on its stick, out of reach):
  `thinclient-support-report send` (timer: four minutes after the start, then every `support.report_minutes`; the
  settings' drop-in states both, as an empty `OnUnitActiveSec=` clears every trigger of the timer) sends
  one text file to the settings server, `PUT /thinclient/reports/<node name>/report.txt`, **through the sign-in gate
  only** (it connects to `tailnet.signin_address` and checks the certificate for the settings host's name). It holds
  the node's name, the system's slot and version, the uptime, `wifi-start.log`, a Bluetooth section (P205: the PC's
  model, the adapters and their drivers, the radio switches, whether BlueZ has the adapter powered, the wireless USB
  devices, the kernel's and BlueZ's lines, every Bluetooth address masked; never a serial number), a Wi-Fi adapters
  section (P248: each Wi-Fi interface and its driver, a USB Wi-Fi adapter without a working driver by its USB ID, for
  example one still in its "driver CD" mode, the kernel's lines about the Wi-Fi drivers and usb_modeswitch's) and this
  start's log lines of the thin client's own services; never iwd's log (it names the networks a PC sees) and never a password. The server takes
  a report only from the gate's address (the proxy route's `reports_from`), at most 256 KB, and never serves it back:
  the administrator reads it on the server (the SOP). Nothing is sent without the gate or with
  `support.report_minutes` 0. A node that has not joined yet, settings that have not named the gate yet (P287: a
  Universal Client before its enrolment), or a send that fails, is tried again every 30 seconds for up to 10 minutes in
  the same run (P205), then the timer takes over. Besides the timer, `thinclient-tailnet.service` starts a report after
  every join (P287, 17 December 2026: a newly enrolled PC's first run came before its settings, gave up at once, and
  the next was an hour later, so it sent nothing for that hour).

**Delta updates (P240, owner, 13 December 2026).** An update fetches only the parts of the new system it does not
already have. `stick_manifest.py` writes the system image's piece index (`<version>/filesystem.squashfs.chunks`,
`lib/thinclient/tcchunks.py`) and names it in the signed list under `chunks`; nginx serves it beside the image. Pieces
start where the compressor's frame marker starts (squashfs compresses every block on its own, so an unchanged file
gives the same pieces wherever it moves), at least 64 KiB and at most 4 MiB long. `thinclient-stick update` cuts the
running slot's image the same way, copies the pieces both images share, fetches the rest as byte ranges of the
published full image (throttled and continued after a break as before), copies unchanged files (the kernel, the
bundles; the start-up image too, which `customize.sh` makes with the kernel package's file time so it is the same for
the same packages) from the running slot, and checks the whole image against its signed SHA-256. Anything that stops the delta
way falls back to the full download from the checked start already written. The slot keeps `update-fetched.json`
(bytes fetched, bytes kept, how each file came); `thinclient-stick status` prints it. Measured: the 12 to 13 December
2026 update fetches 134 MB of the 646 MB image (`python3 tcchunks.py measure OLD NEW`); with the start-up image and
the bundles about 180 MB instead of 704 MB. Images from before P240 ignore the index.

The support report's `system:` line (`thinclient-stick status`) starts with where this start really came from, by the
same check the start menu's "Started from:" line uses (owner, 19 December 2026; before, it said "running stick slot B"
on a PC whose thin client is installed on its own disk): `running: USB stick, slot A`, or `running: installed on this
PC's disk (SATA), slot B` (the disk's connection as `lsblk` reports it: SATA, NVMe, ...; the same on a PC with the
thin client next to Windows or Linux). The boot state that follows keeps each slot's version
(`version_a`, `version_b`). Report text only, never shown on a screen.

## Contents
## Contents

| File | What it is |
|---|---|
| `thinclient.py` | Checks a profile (defaults and ranges below) and renders the image's files. `check` / `render` / `settings` (the operational part, for signing). Never prints the profile's values. |
| `sign_settings.py` | Makes the signed settings file from a profile (P194): `settings.json` and `settings.json.sig`, with a serial. Since P235 also the company's enrolment bundle (`enrol.json`, `enrol.json.sig`), the enrolment code, `enrolment.txt` and, with zxing-cpp's `ZXingWriter`, `enrol-qr.svg`; `--show-enrolment` prints the code without signing. |
| `rootfs/usr/local/lib/thinclient/tcnet.py` | P248: whether the PC has a network, its Wi-Fi interfaces, and a Wi-Fi adapter without a working driver (a PCI card, or a USB adapter by its USB ID: one still in its "driver CD" mode, or one a Wi-Fi driver of this kernel is made for but did not take); used by the Wi-Fi page, the enrolment page and the support report. Reads `/sys` and the kernel's module lists only. |
| `rootfs/usr/local/sbin/thinclient-enrol`, `rootfs/usr/local/lib/thinclient/tcenrol.py` | The Universal Client's enrolment (P235): at every start the company's enrolment from the vault (or, once, from the company-built system an update replaced), else the first-start page on 127.0.0.1:8769 (since the one code, 15 December 2026: the company server's address only; the approval keeps the company, `complete`). See "The Universal Client". |
| `rootfs/usr/local/lib/thinclient/tcfwentry.py` | The PC's firmware boot entry named "Thin Client" (15 December 2026): our entries (by loader) made again under that name in the same BootOrder place, the old one deleted; Windows-managed entries left. Called once by `thinclient-stick good`. |
| `rootfs/usr/local/sbin/thinclient-remove-system` | "Remove Windows from this PC" (P266, 15 December 2026; `tc_mode=remove tc_os=<ID>`, handed over by `thinclient-install`): the agreed screens with ERASE typed twice; removes only that system's partitions, boot folder and firmware entries (`tcothers.plan`); notes go to `make-stick.log` on TC_DATA. |
| `rootfs/usr/local/lib/thinclient/tcown.py`, `rootfs/usr/lib/live/boot/0032-thinclient-own-device` | P274 (16 December 2026): each start uses only the partitions of the device it started from. The start-up image takes the slot of the disk whose EFI partition the loader names (systemd-boot's `LoaderDevicePartUUID`, GRUB's `tc_esp=`); the running system finds `TC_EFI`, `TC_DATA`, `TC_VAULT`, the other slot and `TC_INSTALL` on the disk of the slot it runs from, never a namesake on another stick or an erase-installed disk; a stick written from the image gets GPT partition IDs of its own at its first good start (`tc_ids=own`). Guide §12. |
| `rootfs/usr/local/lib/thinclient/tcothers.py` | The other systems on a PC next to the thin client (P266): found read-only, named (Windows, Linux, versions), and what removing one deletes. Used by `thinclient-stick` (the start menu, P265) and `thinclient-remove-system`. |
| `rootfs/etc/modules-load.d/thinclient-disks.conf` | P270: loads `vmd` so disks behind Intel VMD are seen (also in the start-up image, `STICK_MODULES`). |
| `rootfs/usr/local/sbin/thinclient-reset` | "Reset this thin client" (P235 follow-up, 15 December 2026; `tc_mode=reset`, handed over by `thinclient-install`): asks for RESET typed and leaves a mark on TC_DATA; at the next start `thinclient-enrol start` removes the company and shows the first-start page. |
| `build.sh` | The build (root, Debian or Ubuntu host with `mmdebstrap`, `squashfs-tools`, `python3`, `debian-archive-keyring`). |
| `customize.sh` | Called by `build.sh` inside the new system: kiosk user, services, masks, kernel-module trim, initramfs, package list. |
| `build_in_container.sh` | Runs `build.sh` in a pinned `debian:trixie-slim` container; the host needs only Docker. |
| `profile.example.json` | Example profile, reserved names and addresses only. |
| `templates/` | The browser launcher and the grub menus of the stick and the desktop option. |
| `windows/`, `linux/` | The office desktop option's install and uninstall scripts and README for a Windows PC and a Linux PC (P195), copied into the bundle by `build_desktop.sh`. |
| `build_stick.sh`, `stick_in_container.sh` | The stick image, the one download (P218): the system, its slots and data partitions, and the install bundle on its TC_INSTALL drive. Also writes `install.tar` (the bundle without its system files) for the update address. |
| `test_addon.py` | P303 (build once): the test add-on, a small second start-up image that only test sticks load (the test key's public part, the test shell on the second serial port, the software renderer; written into the running system's memory only); `apply`, `remove` and `status` lay it on a stick's EFI partition and its boot lines. Never used by a release script. |
| `release_scan.py` | P303: the tested set (`sums`), the comparison of the six release files with it (`compare`), and the cleanliness scan before signing (`scan`: no test shell, no add-on part, `kiosk-test.env` empty, every update keyring exactly the production keys). |
| `build_desktop.sh` | The install bundle, run by `build_stick.sh` (P218; before, a separate download). |
| `stick_manifest.py` | The signed update list (`latest.json`): the three system files and, from P218, `install.tar`; from P222, `boot.tar`; from P240, the system image's piece index (`chunks`), which it writes first (`--no-chunks` to leave it out). The short number (`short`, v1.N) from `versions.txt`. A production list is signed with `--release`, which refuses a version that is not in the list of published updates (`--versions FILE`; the release step adds it first with `tcshort.py add`), and `--check-short LISTDIR` refuses a signed list without a published short number for the version (owner, 21 December 2026: 20261220-02b4f65 showed "v1.13 test" everywhere). |
| `rootfs/usr/local/lib/thinclient/tcchunks.py` | P240: the system image cut into pieces for delta updates (the index's format, the cut, the running image's pieces); `measure OLD NEW` says what an update between two images fetches. |
| `rootfs/usr/local/sbin/thinclient-install` | The stick's install mode (P218): "Install on this PC" and "Remove from this PC" on a text screen; on a PC that already has the thin client, Installed vs this stick and Upgrade, Remove or Cancel. Hands `tc_mode=makestick` to `thinclient-make-stick` and `tc_mode=erase` to `thinclient-erase-install`. |
| `rootfs/usr/local/sbin/thinclient-erase-install` | "Erase this PC and install the thin client only" (P233): from a stick, lists the PC's internal disks (never the stick, never a removable or USB disk) with what is on them, looked at read-only; quick or full erase; ERASE typed; writes a fresh, unapproved thin client with `thinclient-make-stick`'s writer (the stick's layout, so it starts the UEFI and the BIOS way and updates as a stick); a firmware boot entry first on UEFI PCs; the stick taken out before the restart; each run noted in the stick's `make-stick.log`. |
| `rootfs/usr/local/sbin/thinclient-check-pc` | "Check PC compatibility to install Thin Client alongside your OS" (P293): from the stick's menu only; the disk controller and mode, the disks as the stick's install sees them, BitLocker, the start mode, Secure Boot, TPM, virtualization and the desks P281 would give, Wi-Fi, a wired link, Bluetooth, the graphics outputs; only the agreed texts (below); the full result to `check-pc.txt` on TC_DATA (sent by the support report); on "All fine", "Install next to Windows" goes on to the install screens in the same start. |
| `rootfs/usr/local/sbin/thinclient-make-stick` | "Make a new stick" (P226): from a stick or an office desktop, a fresh stick of the running good version onto a second, removable disk, laid out as `build_stick.sh` makes one, with the slot's signed list and nothing of the thin client's identity; shows only the agreed texts (P264, below) and only the sticks it can write; never the stick the PC started from (known again by its serial if re-plugged), the PC's own disks or the floppy; YES typed; read back; any failure ends on "Failed"; each run noted in `make-stick.log` on TC_DATA (sent by the support report). |
| `blocklist.py`, `blocklist-lock.json` | P236: the personal profile's block list (adult, gambling, malware) from one pinned release of StevenBlack/hosts, only its sources whose licence allows commercial use; each file checked against its SHA-256 at the build (`build`); `pin --tag` moves the lock to a newer release in a pull request. |
| `rootfs/usr/local/sbin/thinclient-clock`, `rootfs/usr/local/lib/thinclient/tcclock.py`, `thinclient-clock-rtc.service`, `thinclient-clock-net.service` | The hardware clock read as local time where Windows is present (never written), UTC on a PC with the thin client only; then the internet time, else our server's HTTPS Date (see "Network and time"). |
| `rootfs/usr/local/sbin/thinclient-lock`, `rootfs/usr/local/lib/thinclient/tclock.py`, `rootfs/usr/share/thinclient/pages/lock.html`, `thinclient-lock.service` | The session lock: Lock in the person's menu (Win+L until 25 December 2026) and the lock after `lock.idle_minutes` without input, unlocked only by the signed-in person's passkey; the session's end after `web.idle_minutes` (see "The session lock"). |
| `windows/boot-guard.ps1` | Windows' task `ThinClientBootOrder` (P305): puts the thin client's entry first again when Windows changed the start order. Its Windows jobs (owner, 21 December 2026; `thinclient-winjob`, its timer, `tcwinjob.py`) were removed from the image on 23 December 2026 (owner: a thin client alone or a Windows client; guide, sections 26 and 27; the code is at the tag `archive/tc-next-to-windows-20261223`). |
| `rootfs/usr/local/sbin/thinclient-power`, `rootfs/usr/local/lib/thinclient/tcpower.py`, `tcpower-bar` | P251: the monitor off after `power.screen_off_minutes` without input, and the PC off after `power.poweroff_minutes` at the sign-in page only, with a notice in the last minute (see "The monitor and the power-off when idle"). |
| `rootfs/usr/local/sbin/thinclient-buildvm`, `rootfs/usr/local/lib/thinclient/tcbuildvm.py`, `thinclient-buildvm{-check.service,-proxy.socket,-proxy@.service,.service,-idle.timer}` | P279: the build VM, on demand and for the admin only: the check at start, the build port on the private-network interface only, one proxy per connection (source logged), QEMU with the capped share at the lowest priority, the idle stop (see "The build VM"). |
| `rootfs/usr/local/lib/thinclient/tcupdate.py`, `rootfs/usr/share/thinclient/consent-extension/update-notice.js` | P258: "An update is ready. Restart to finish it." once an update is in the spare slot, with Restart now (after the Desk's own sign-out) and Later (see "The restart notice after an update"). |
| `rootfs/usr/share/thinclient/consent-extension/no-reload.js` | P198 (the keys of 25 December 2026): F5 (with any modifier), Ctrl+R, Ctrl+F5 and Ctrl+Shift+R do nothing in every frame of the Desk window's browser (all frames, frames without an address of their own too, document start, capture phase). The Web window's browser does not load it: there reload keeps working. |
| `rootfs/usr/share/thinclient/consent-extension/desk-link.js` | P198 (owner, 25 December 2026): in the Desk's own page only, hello both ways with the Desk (`{source: "desk", type: "hello", can}`, `{source: "thinclient", type: "hello"}`), only from the page's own window and the Desk's origin; on the background's ask, `{source: "thinclient", type: "open-link", path}` when `can` has `"open-link"` (the Desk's `{source: "desk", type: "open-link", ok}` within 2 seconds decides; otherwise the old reload) and `{source: "thinclient", type: "blocked"}` (no address) when `can` has `"blocked"`. See "Nothing beside the Desk" below. |
| `rootfs/usr/share/thinclient/consent-extension/ctrl-words.js` | P198 (the keys of 28 December 2026): in every frame of every page, tells the background a press of Ctrl+\` or Ctrl+Tab and the Ctrl release after it (the Desk's page gets `{source: "thinclient", type: "key", key: "ctrl-up"}` once, through `desk-link.js`); while armed and while the Desk's hello says `keys-1228`, the arrows, Enter and Esc with Ctrl held become the words `left`, `right`, `up`, `down`, `enter`, `cancel`. See `docs/guides/thin-clients.md`, "The keys of 28 December 2026". |
| `rootfs/usr/share/thinclient/web-extension/tabswitch.js` | P198 (the keys of 28 December 2026): the Web window's tabs popup, loaded by `background.js`: most recently used first, a quick Ctrl+Tab opens the tab used before, arrows, Enter, Esc and a click; `keys.js` draws it in the top frame of the window that has the keyboard. |
| `rootfs/usr/share/thinclient/web-extension/keys.js`, `rootfs/usr/local/lib/thinclient/tclook.py` (`desk.json`) | P198 (the keys of 28 December 2026): Alt+Space, Alt+\` and Alt+Home in the Web window go to the Desk as `commands` and `home` (the strip's ninth title word, `thinclient-web-ctl`, `thinclient-consent-host`, `desk-link.js`), only while the Desk's hello says `keys-1228` (`desk.json` in the Web browser's runtime folder, given with the look by `thinclient-web-bt-host`); otherwise they stay the website's. For `commands` the Web window is hidden first unless the Desk says `over-1228`. |
| `rootfs/usr/share/thinclient/consent-extension/desk-support.js`, `content.js` | Get help, the extension's part (owner, 26 December 2026; `integrations/desktop-client/CONTRACT.md` section 17): `content.js` draws the question ("{helper} wants to help you and asks to see this window. Nothing is shown unless you allow it. You can end it at any time.", Allow / Decline) and the strip ("{helper} is seeing this window." or "{helper} can't see this page.", End now), never the Desk's page; only a real click counts and a page's script cannot hide them. `desk-support.js` (top frame) carries `{source: "desk", type: "support-open" | "cover" | "support-close"}` from the Desk's own page to the gate and `{source: "thinclient", type: "cover-ok" | "support-state" | "support-ended"}` back, in their shapes only (at most 32 boxes of four numbers). `tc-info`'s `can` has `"support"`, so the Desk shows "Get help" only on an image that has it. See the guide `docs/guides/thin-clients.md`, section 33. |
| `rootfs/usr/local/sbin/thinclient-faults`, `thinclient-faults.service`, `rootfs/usr/local/lib/thinclient/tcfaults.py`, `tctech.py`, `rootfs/usr/share/thinclient/consent-extension/alive.js` | P198 (fault reports, owner, 28 December 2026): the thin client reports its faults to the ERP by itself, as codes and numbers, signed with the start's session key; `tctech.py` is the ERP's `fault_logs/tech.py`, unchanged. See "Fault reports to the ERP" below. |
| `rootfs/usr/local/lib/thinclient/tcreport.py`, `tccapture.py`, `rootfs/usr/local/lib/thinclient/grey/grey.json`, `grey.py` | P107 ("Report error", first step; owner, "build" 1 January 2027): the Desk hands a person's report to the thin client (`report` in `tc-info`'s `can`; `desk-support.js`, the background, `thinclient-consent-host`, then `thinclient-faults` on `faults.sock`); it keeps it with its log (this start's lines of our own services and the fault reports that wait, with time and place, secrets removed, at most 256 KB) and sends it to the ERP with the Work session's ticket by itself. `grey.json` and `grey.py` are the ERP's `error_reports` grey rule, carried unchanged and swapped whole when the server side makes a new one. The picture: for now no picture of the screen is taken, for every call whatever `page`, `all` and `boxes` say (contract section 24, 1 January 2027, as the Windows client): a plain grey one of the focused monitor's size as sway says it (`tcreport.grey_frame`, `tccapture.focused_size`; 1280 x 720 when sway can't say), with the agreed buttons and the sentence drawn on it, before it is kept. The screen capture (`tccapture.capture`, sway's wlr-screencopy, our own Wayland client) and its looks and deadline (`tcreport.looked_frame`, `press_arrived`) stay in the tree, unused by the report. At most 5 unsent reports of one person (one more is `failed`, nothing that waits is dropped for it); each end (`sent` with its case, `failed`) is kept until a Desk page of that person took it (told only while the same person's session is signed in before and after it is read, so a late answer waits for its own person; no answer of `thinclient-faults` is never told as `failed`), and after the Desk has loaded the person hears each report that waits or whose end no Desk heard yet (`report-back`, `report-heard`). A page inside the Desk that did not open is told with the name the Desk gave its frame (`frame-status.js`, `desk-support.js`). See the guide `docs/guides/thin-clients.md`, "Report error". |
| `rootfs/usr/share/thinclient/consent-extension/signin-reload.js` | The sign-in page (the sign-in service's flow pages, `/if/flow/...`, top frame) reloads itself once when a part of it fails to load (a script, style or lazily loaded module of its own; owner, 21 December 2026). Once per sign-in: a mark in the tab's session storage, cleared when the page is opened afresh and kept across the reload it makes, so it never loops. A part that fails again shows the agreed "The sign-in page did not load. Check the network, then press Try again." with a "Try again" button (owner, 22 December 2026, Table 8), which loads the page again. |
| `rootfs/usr/share/thinclient/consent-extension/phone-signin-main.js`, `phone-signin.js` | P422 (owner, 1 January 2027): signing in with the two characters the company phone app shows. On our own sign-in host's flow pages (top frame), while the thin client's helper says the way is on (the server's `sign_in`) and the PC's Bluetooth listens, the passkey step waits behind our card: "Initiate login on your phone" and "Show QR" (today's step, Chromium's own dialog). While a start is heard, a field for the two characters and a bar. Then the sign-in service's `computer-signin` flow in this browser: F from its GET, the note and N from the helper, both in the POST's body only. Off, no radio, unknown after 3 s or an error: exactly today's page. See "Signing in with a code from the phone" below. |
| `rootfs/` | Fixed files copied into the system (kiosk, printer and status services, PAM, logind, journald, sysctl, network, initramfs). |

Build output (`--out DIR`, mode 700, because the image holds the profile's private values):

```
DIR/<version>/vmlinuz, initrd.img, filesystem.squashfs, stick-cmdline.txt, packages.txt, build-info.json, SHA256SUMS
```

The version is `<UTC date>-<commit>` unless `--version` is given.

## Requirements

- **Build host:** Linux with Docker (`build_in_container.sh`), or a Debian or Ubuntu host with `mmdebstrap`,
  `squashfs-tools`, `python3` and `debian-archive-keyring` (`build.sh` as root); about 4 GB of free disk while
  building; internet access to the Debian snapshot.
- **Thin client:** x86-64, 4 GB memory (8 GB recommended), UEFI with Secure Boot (on) that can start from a USB
  stick, a wired network card or Wi-Fi; a Bluetooth adapter (built in or USB) for phone sign-in.
- **Virtual-machine test:** Docker and `/dev/kvm` on the build host.

## Reuse

The module stands alone: it needs nothing else from this repository. Copy `integrations/thinclient/`, write a
profile from `profile.example.json` (any https address as `desk_url`, your own printers), build, and make a stick or a desktop bundle as below. The browser policy, the package list and the kiosk are generic; nothing in the
module is specific to our Desk except the address in the profile.

## Configuration

The profile is a JSON file. The real one, with the Desk address and the printers' addresses, is
**private** (the operations repository's deployment profiles) and never enters this repository. Every setting has a
default (in `thinclient.py`, `DEFAULTS`) and a range checked before anything is built; an unknown setting is an error.

| Setting | Default | Range and meaning |
|---|---|---|
| `universal` | `false` | P235 (owner, 13 December 2026): `true` builds the **Universal Client**, one image for every company. The image then carries no company: the profile may not set `desk_url`, `allowed_hosts`, `printers`, `default_printer`, `update_url`, `settings.*`, `tailnet.login_server`, `tailnet.signin_*` or `start_screen.logo_file`; the browser starts locked down with the settings' own defaults; `brand_name` becomes `Universal Client` unless set; each device enrols at its first start (see "The Universal Client"). Our own update keys (`update_keyring_b64`, `update_spare_keyring_b64`) stay. `false`: an image for one company, as before; it never enrols. |
| `desk_url` | `https://desk.example.com/` | The page the browser opens: **the Desk's own page, `/place_holder`**, not the front of the site. `https://` only, no user name or password. With only the front, the signing tool and the publisher warn (`desk_url_front_page`): a static page there loses the thin client's mark, and the lock finds no sign-in page. |
| `brand_name` | `Unformat` | The deployment's name (P206): a letter or digit, then letters, digits, space, `.` `_` `(` `)` `+` `-`, up to 32. A client's name goes in its private profile only. Since 15 December 2026 it no longer names the boot menu or the PC's boot entry: those are always **"Thin Client"** (`thinclient.BOOT_NAME`, `tcsdboot.BOOT_NAME`; owner: "its not <company> until its enrolled"). An update renames an existing firmware entry that starts our loader once, after its first good start (`tcfwentry`, `thinclient-stick good`); an entry Windows manages is renamed when `install.cmd` runs again. |
| `allowed_hosts` | `[]` = the Desk's domain and its subdomains | 0 to 50 host names (`*.` allowed) the browser may open; everything else is blocked. Add the sign-in, mail, Drive and chat hosts if they are on another domain. |
| `locale` | `india` | `india` (English (India) `en-IN`, time zone `Asia/Kolkata`) or `uk` (`en-GB`, `Europe/London`) (owner, 22 December 2026: "build 'locale' as configurable item with default set to india"). Also in the signed settings, where a change applies at once (the time zone) or at the kiosk's next start (the language). |
| `language` | `""` (the locale's) | Browser language, such as `en-IN`; when set it wins over the locale. Before 22 December 2026 the default was `en-US`. |
| `timezone` | `""` (the locale's) | `UTC` or `Area/City`; when set it wins over the locale. Before 22 December 2026 the default was `UTC`. |
| `keyboard_layout` | `us` | XKB layout, optionally with a variant: `de(nodeadkeys)`. |
| `ntp_servers` | `[]` = Debian's pool | 0 to 4 host names or IPv4 addresses. |
| `display_scale` | `1.0` | 0.5 to 3.0, for small or very large screens. |
| `silent_printing` | `false` | `true` prints straight to the default printer without the print dialog (`--kiosk-printing`). |
| `bluetooth` | `true` | Installs and enables BlueZ for phone sign-in (QR code). |
| `stick` | `false` | `true` when the image is made into a USB stick (`build_stick.sh`): the start-up image then also holds the drivers for USB disks, SATA, NVMe and the stick's file systems. Without it the start-up image has network drivers only and a stick is seen as a USB device but never as a disk. |
| `wifi` | `true` | Keeps the Wi-Fi drivers and firmware, installs `iwd`, `wireless-regdb`, `usb-modeswitch` and `usb-modeswitch-data` (P248: switches a USB Wi-Fi adapter out of its "driver CD" mode, such as Realtek's 0bda:1a2b, which the kernel leaves to usb_modeswitch), and starts the local page `thinclient-wifi` (127.0.0.1:8766) when a PC has no network after 20 seconds. The page first switches the Wi-Fi card on (a soft block lifted, iwd's adapter and device powered) and names a card that cannot be used (no driver, a hardware switch, Windows' Fast startup; P248: a USB Wi-Fi adapter without a working driver, by its USB ID); then it lists the networks in range, strongest first. The person picks one and types the password once: once iwd accepts it, the network is kept in the stick's vault (sealed to the PC's TPM 2.0, or bound to its hardware fingerprint without one) and the PC connects by itself at every later start (owner, 8 December 2026; before: typed at every start). A refused password is not kept; without a vault it stays in memory only. Every network name works (iwd's own file names). A PC with a cable never sees the page. On by default since 7 December 2026. |
| `update_url` | `""` = no updates | The stick's update address: a plain `https://` folder holding `latest.json`, `latest.json.sig` and one folder per version (`stick_manifest.py` writes the list). Needs `update_keyring_b64`. A stick looks every six hours, fetches into the idle slot and starts the new system as a trial at the next restart. |
| `update_max_kbps` | `512` | 0 to 1000000: how fast a stick fetches an update, in kilobytes a second (`0`: no limit), so a branch's internet line is not taken. |
| `update_keyring_b64` | `""` | Base64 of the public gpg keyring that signs `latest.json` (a public key, not a secret). A stick installs an update only when the list of files carries a signature this keyring accepts and every file matches its listed SHA-256. |
| `update_spare_keyring_b64` | `""` | P222: base64 of a spare public key for the updates, its private half kept offline by the owner. Built into the same keyring as `update_keyring_b64`, so an update signed with the spare is accepted too: if the key in use is lost or leaks, the spare signs the update that replaces the keys, and no stick is rewritten. Needs `update_keyring_b64`. |
| `printers` | `[]` | 0 to 8 printers: `name` (letter, then letters, digits, `-`, `_`; up to 32), `address` (host name or IPv4), `path` (default `/ipp/print`), `description` and `location` (up to 80 characters). |
| `default_printer` | `""` = the first printer | The name of one of the printers. |
| `printer_retry_seconds` | `60` | 15 to 3600: how often a printer that has not answered yet is tried again. |
| `time_wait_seconds` | `5` | 0 to 120: how long the start waits for the network clock (sign-in and HTTPS need a right clock; an old PC's own clock may be wrong). `0` does not wait. |
| `debian.suite` | `trixie` | Only `trixie` for now. |
| `debian.snapshot` | `20261201T000000Z` | The snapshot.debian.org time the packages are taken from (`YYYYMMDDTHHMMSSZ`); `""` uses the live mirror (not reproducible). Move it forward for security updates. |
| `debian.mirror_base` | `https://snapshot.debian.org/archive` | Where the snapshot is read from (for our own copy later). |
| `firmware_packages` | `["firmware-realtek", "firmware-iwlwifi", "firmware-mediatek", "firmware-atheros", "firmware-misc-nonfree", "bluez-firmware", "firmware-brcm80211", "firmware-intel-graphics", "firmware-amd-graphics", "firmware-sof-signed"]` | 0 to 16 of Debian's firmware packages: those ten, `firmware-intel-misc`, `firmware-bnx2`, `firmware-netxen`, and the processor microcode updates `intel-microcode` and `amd64-microcode` (not in the default: they are loaded early from the start-up image and fix processor flaws; the owner decides). `firmware-sof-signed` (22 December 2026, owner: "go as recommended") is the audio DSP firmware through which most newer laptops record from their built-in microphones. The default covers the screen (Intel `i915`/`xe` display and power firmware; AMD `amdgpu` and `radeon`, which show nothing without it) and Bluetooth for Realtek (`rtl_bt`), Intel (`ibt-*`), MediaTek (`BT_RAM_CODE_*`), Qualcomm/Atheros (`qca/`, `ar3k/`) and the Broadcom chips Debian ships (old BCM203x, BCM43430/4345 and one USB chip, 0a5c:6410). Debian has no firmware for most USB Broadcom dongles (BCM20702, BCM20703): they work on their built-in firmware or not at all. When `kernel/drivers/net/wireless` is dropped (default), the Wi-Fi firmware in these packages is removed again. |
| `extra_packages` | `[]` | 0 to 20 more Debian packages (for example `fonts-noto-core` for more scripts). Remote-access tools and terminals are refused. |
| `compression` | `zstd` | `zstd` (faster to unpack; the default since 7 December 2026, about 15 percent larger), `xz` (smallest) or `gzip`. |
| `drop_module_dirs` | TV and radio drivers (`media/usb/dvb-usb`, `dvb-usb-v2`, `em28xx`, `cx231xx`, `pvrusb2`, `au0828`, `media/pci`, `media/dvb-frontends`, `media/tuners`, `media/radio`, `media/test-drivers`); InfiniBand, wireless, ISDN, staging. Since 22 December 2026 the PCs' own sound (HDA), USB headsets and USB webcams (`media/usb/uvc`, `gspca`) stay in (owner: "make sure cam, mic, speaker work"); before, all of `sound` and `media/usb` were left out. Since the same day the system-on-chip sound drivers (`sound/soc`: the laptops' built-in microphones) stay too, with their firmware | 0 to 20 kernel-module folders left out of the image. Network, graphics, input, USB, Bluetooth, ACPI, platform, I2C and video drivers cannot be dropped, nor `media/cec`, `media/rc` and `media/mc` (every real graphics driver needs `cec`). Before dropping, the build reads Debian's module dependency list and stops when a needed driver depends on a dropped module. |
| `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (on the control server, `/etc/headscale-thinclient.env`) | `30` | 1 to 365: a thin-client node must be approved again after this many days; the hourly job `integrations/headscale/expire_thinclients.py` sets it (owner, 7 December 2026). |
| `tailnet.login_server` | `""` = the node never joins | The private network's control server (Headscale), a plain `https://` address. The node joins only when this is set **and** it has saved state or a single-use key (see "The private network and the support screen"). |
| `tailnet.hostname_prefix` | `thinclient` | A lower-case letter, then letters, digits or `-` (up to 31): the node's name is this plus six hex digits, so each PC keeps its own name: the end of the wired card's address; without one (most laptops; P287) the end of the built-in Wi-Fi card's permanent address; without either, the end of a hash of the PC's first strong ID (product UUID, board serial, internal disk serial, or a stick PC's USB serial; never the ID itself); else a random end kept on `TC_DATA` (`node-name-suffix`). Never the bare prefix. Where the name came from is in the log and the support report (`name from:`). |
| `tailnet.vnc_port` | `5900` | **Fixed at 5900 from the "Get help" image on** (CONTRACT.md section 17, owner, 26 December 2026: the relay dials 5900 on every client). Still accepted (1024 to 65535, not 41641) so an earlier signed file passes, but its value is no longer used. The support port listens on the private-network address only. |
| `tailnet.signin_address` | `""` = off | P193 (owner, 9 December 2026): the sign-in gate's private-network IPv4 address (100.64/10). Once the node has joined, `tailnet.signin_hosts` are sent there through a marked block in the hosts file, so the sign-in service sees the request come through the gate, which only thin clients reach; members of the "thin client only" group are refused anywhere else. Not joined: the block is removed and sign-in uses the public address. Set together with `tailnet.signin_hosts` (in the file; older images refuse it, so the signing tool leaves both out while empty). |
| `tailnet.signin_hosts` | `[]` | Up to 10 host names (no addresses), normally the single sign-on host only. |
| `settings.url` | `""` | **The image's only operational address** (P194, owner, 7 December 2026): where the thin client fetches its signed settings file (`http://` or `https://`; the signature is the check, so plain HTTP would do too). With it, the Desk address, hosts, printers, control server, consent rules and update address are **not** in the image but in the file (see "The signed settings file"). `""` (development only) writes the profile's values into the image. |
| `settings.keyring_b64` | `""` | Base64 of the public gpg keyring that signs the settings file (a public key, not a secret). Required with `settings.url`. |
| `settings.spare_keyring_b64` | `""` | P222: the same for the settings file: a spare public key, private half offline, in the same keyring as `settings.keyring_b64`. Needs `settings.keyring_b64`. |
| `settings_interval_minutes` | `5` | 1 to 60: how often a running thin client fetches the settings file again (in the file). Also on images with P374 until the PC has heard a nudge since it started. |
| `settings_safety_minutes` | `60` | 5 to 240 (P374, 24 December 2026): once a PC has heard the server's signed nudge (LS_broadcast) since it started, it fetches at once on each nudge and every this many minutes as a safety net instead (in the file; older images ignore it). |
| `offline_hours` | `12` | 0 to 12; 0 = none (P198, 29 December 2026, the same as the Windows client's): how long the last copy of the person's own Inbox decisions and tasks, without pay or amounts, can be read without a connection, counted from its reading with sleep included. In the consent extension's memory only (`offline.js`), never on the stick; gone at the sign-out, when another person or nobody is signed in, when Get help begins, and at every kiosk or PC start. Left out of the signed file at its default. |
| `desk_answer_seconds` | `6` | 3 to 30 (owner, 1 January 2027: "yes, show the frozen-Desk box after 6 seconds"; `tcfrozen.py`): how long the Desk's page has to answer Ctrl+` (its `key-taken`, CONTRACT section 9) before the thin client shows its own box "The Desk isn't answering." with "Wait" and "Load again". Counted by `thinclient-web-ctl` on a clock that stands still while the PC sleeps and while a message box holds the page. Only with a Desk that names `key-taken`. Left out of the signed file at its default. |
| `support.consent_timeout_seconds` | `30` | 10 to 120: how long the "Get help" question waits for the person's click when the ERP's `view` answer gives no `answer_seconds` within 10 to 120 (the ERP's value, its setting `support_help_answer_seconds`, counts first); unanswered, the gate sends the ERP `no_answer` (in the file). |
| `support.max_session_minutes` | `60` | 5 to 480: a view ends by itself after this, counted from the ERP's taking of the allow; never more than the contract's 60 minutes, so a value above 60 counts as 60 (in the file). |
| `support.report_minutes` | `60` | 0 to 1440: how often the support report is sent (see "Support report"); 0 = never. Left out of the signed file while it is the default, so images built before 10 December 2026 still take the file. |
| `start_screen.logo_file` | `""` = the built-in logo | The first screen at every start shows a logo coming together from thin vertical lines that flip in from left to right, then the Desk (owner, 7 and 8 December 2026). The logo is **not in the image**: this is a path on the signing computer (relative to the profile) to an `.svg` or `.png` of at most 2 MB. `sign_settings.py` publishes it next to `settings.json` as `logo.svg` or `logo.png` and signs its SHA-256 into the file, so a new logo needs no new image. A logo that does not match is refused and the last good one (or the built-in logo) shows. **The same file is built into the image** (owner, 10 December 2026: "replace the initial unformat splash image"): `thinclient.py render` copies it into the start page's folder as `builtin-logo.svg` or `builtin-logo.png`, so a new or rewritten stick shows the deployment's logo from the first second, before its first settings arrive. Without it, ours (`default-logo.svg`, Unformat) is the built-in one. Keep a client's logo in the private profile, never here. |
| `start_screen.style` | `flip` | `flip`: vertical lines flip in from left to right (owner, 8 December 2026: "60 lines, flip left to right"); `tiles`: square tiles in random order (in the file). |
| `start_screen.grid` | `60` | `flip`: how many lines, 4 to 120; `tiles`: tiles per side, 4 to 24 (in the file). |
| `start_screen.seconds` | `4` | 1 to 10: how long the logo takes to come together (in the file). The start does not wait for it (owner, 21 December 2026): the next page (the Desk, the Wi-Fi page or the approval page) is looked for at once and opens as soon as it is ready, even before the logo is complete; the messages under the logo ("Starting", "Waiting for the network") still show only once it has come together. |
| `start_screen.repeat` | `alternate` | `alternate`: the start screen stays until the next page, and the lines go over the logo again, the other way each time (left to right, right to left, ...); `once`: the logo comes together once and stays (P207; in the file, left out at the default so older images still take it). |
| `boot_menu.seconds` | `5` | 0 to 30 (P313, 20 December 2026: the wait of the whole start list on every PC's own disk started through systemd-boot, with or without another system ("Thin client", Windows or Linux, "Reset this thin client", "Make a new stick"); 0 hides it until Space. Earlier: P218, in the signed file; P249, 14 December 2026: 0 allowed and the default, replacing 5 and 1 to 30; 20 December 2026: default 5 again, and the wait applies only where another system is found, where the screen lists "Thin client" and "Windows" or "Linux"; a PC with the thin client only shows no screen; an admin's 0 is now written into the signed file, which images from 20261214 on take): how long an office desktop's boot menu waits before it starts the default line. 0: the menu stays hidden and holding Space (Shift or Esc too where GRUB is the menu) while the PC starts shows it. The thin client writes it into its TC_DATA's `grubenv` (`menu_wait`; `menu_seconds`, at least 1, for a GRUB menu from before P249) and into systemd-boot's `loader.conf` at the next start or as soon as the settings change; the menu reads it at the following start. Without it, the build's `--menu-seconds` (0). Each key is left out of the signed file at its default, so older images still take the file: images before P249 allow 1 to 30 and would refuse a file with 0, so they never get it and keep their own 5; images built before P218 refuse a file that carries the group, so set a non-default value only once every thin client runs a P218 image. |
| `boot_menu.default` | `thinclient` | `thinclient` or `other` (P218, in the signed file): which line of an office desktop's menu starts when nobody chooses. `other` is the first other system the menu found (Windows when the PC has it). While an update's trial is pending the thin client stays the default, so the new version is tried. A stick has no visible menu and ignores both. |
| `boot_menu.stick_seconds` | `3` | 0 to 10 (P313, owner 20 December 2026, in the signed file, left out at its default): how long a stick shows "Starting the thin client… Press Space for the start menu" while it starts; Space opens the start menu. 0: no such screen. It reaches the start on the stick's line (`tc_keywait=`; GRUB: the stick's `grubenv` `stick_wait`) from the next good start on. An image from before P313 refuses a file that carries it. Since 22 December 2026 (Table 5) the line shows from the start-up image's first step, through the image check, and for this many seconds after it; then "Starting the thin client…" until the next page (`init-top/thinclient-start-key`). |
| `web.sites` | `[]` = the Web app is off | P219 (owner, 10 December 2026): 0 to 100 outside sites (20 until P374, owner, 26 December 2026) the "Web" app opens, each `{id, name, url, hosts, icon}`: `id` a lower-case letter, then letters, digits or `-` (up to 32); `name` the tile's text (up to 40 letters, digits, spaces and `.,()&/-`); `url` a plain `https://` address with a host name; `hosts` 1 to 20 host names the site may open, each **with its subdomains** (default: the address's host; no addresses, no private names such as `.local`, never the Desk's own domain, its allowed hosts or the sign-in hosts); `icon` `""` (the Desk, the tiles and the tab strip show the first letter) or an inline `data:image/png`, `svg+xml`, `jpeg` or `webp` base64 address of at most 16 KB. At most 400 host names together (100 until P374). A host under an entry of `web_never.json` (below) is taken out of every site, and a site whose own address is under one is not opened. In the file only: **older images refuse a file with a `web` group**, so roll out an image with P219 before adding sites (the signing tool leaves the group out while it holds only defaults). The first list (owner, 10 December 2026): the income tax, GST and e-way bill portals with their subdomains. Other addresses the three sites need (their login, captcha and payment pages) are added with the owner's approval, by an over-the-air settings update. |
| `web.idle_minutes` | `60` | 5 to 240 (15 until the session lock; owner, 21 December 2026: "15min is too short"): no key or mouse input in the Web window for this long ends the Web session, and no input anywhere for this long (plus `web.save_seconds`) ends the whole session (`thinclient-lock`): the Web browser stops, the Desk comes to the front and has `web.save_seconds` to save the downloads, then everything is wiped (in the file). |
| `web.save_seconds` | `60` | 10 to 300: how long the Desk has to save unsaved downloads after the idle time, before they are deleted with the session (in the file). |
| `web.handover_mb` | `256` | 32 to 1024: the size of the handover folder in memory (files from Drive and the downloads together). One file from Drive is at most 100 MB (fixed, the contract with the Desk) (in the file). |
| `web.memory_max_mb` | `1200` | 400 to 3000: the Web browser's memory ceiling (its unit's `MemoryMax`, and the size of the session's memory folder), so it can never push the Desk out of memory. To be measured on a 4 GB PC on the test VM's virtual PC and on a real thin client (in the file). |
| `web.media_sites` | `[]` | P374 (owner, 23 and 24 December 2026): 0 to 100 ids (20 until 26 December 2026) of `web.sites` with the "Camera and microphone" tick. Those sites and their `hosts` (with subdomains) get the camera and microphone in the Web window with no question (Chromium's `AudioCaptureAllowedUrls`, `VideoCaptureAllowedUrls`), and the Web browser's unit gets the sound and camera devices only while the list is not empty (at once in an open Web window: `systemctl set-property --runtime`; `media.conf` at the next start); every other site is refused with no question. Each id must be in `web.sites`, once. A key of the group, not of each site, so older images ignore it rather than refuse the file. Set from the ERP page "Web sites on thin clients". |
| `web.upload_sites` | absent | P374 (owner, 26 December 2026; CONTRACT section 16): the ids of `web.sites` with the "Upload files" tick, 0 to 100, each once. **Absent** (a file from an ERP that does not know the key): every listed site keeps uploads on, as before ("sites already on the list keep upload and download on"). **A list, `[]` included**: only the sites in it (`[]` = none). Where a site may not upload: its file chooser does not open, a file dropped or pasted does nothing (the Web extension's `files.js`), its File System Access pickers and the async clipboard are refused (`FileSystemReadBlockedForUrls`, `ClipboardBlockedForUrls`), and the Desk is told `upload-off`. An upload where it may is told as `uploaded` (name and size only). A key of the group, so older images leave it out and keep their former behaviour. Set from the ERP page "Web sites on thin clients", through the settings publisher (`settings_publisher.py`), which signs a list it is sent as sent (`[]` included) and leaves out one it is not sent. |
| `web.download_sites` | absent | P374, the same for the "Download files" tick: absent, every listed site keeps downloads on; a list, `[]` included, only the sites in it. Where a site may not download: the Web extension cancels its downloads before they get their name (and "save page" when Chromium makes it a download), Ctrl+S does nothing, the File System Access save picker is refused (`FileSystemWriteBlockedForUrls`), and the Desk is told `download-off`. A download where it may is told as `download` once it has finished (the site, the file's name and size, never a path; only to a Desk whose `hello` lists `download`). While no site may download, the policy refuses every download (`DownloadRestrictions` 3) and `thinclient-web-ctl` deletes a file that lands anyway. Printing (so print to PDF) is off on every site (`PrintingEnabled` false). |
| `web.ports` | `[80, 443]` | 1 to 10 different ports from 1 to 65535: the outside ports the Web browser may reach, over TCP and UDP (UDP 443 is HTTP/3). Everything else, and every address on this machine, the office networks and the private network, is refused by its firewall rule (in the file). |
| `web.pdf_download` | `true` | `true`: a PDF is downloaded (and saved to the person's Drive), never opened in the Web browser (owner, 10 December 2026); `false`: Chromium's PDF viewer opens it (in the file). |
| `personal.memory_max_mb` | `1500` | 400 to 4000: P236, the personal browser's memory ceiling (its unit's `MemoryMax`), so it can never push the kiosk out (in the file). Whether Personal is offered, to whom and when are the company's ERP settings (Thin Client Profile Settings), not here. |
| `personal.session_mb` | `1024` | 256 to 4096: the personal session's folder in memory (profile, extensions, cache and downloads together); full means no more downloads until the session ends (in the file). |
| `personal.ports` | `[80, 443]` | 1 to 10 different ports from 1 to 65535: the outside ports the personal browser may reach, over TCP and UDP. Everything else, this machine, the office networks, the private network and the company's own hosts are refused by its firewall rule (in the file). |
| `personal.extension_sources` | `[]` | 0 to 10 `https://` address patterns (Chromium's `ExtensionInstallSources`) an extension may also be installed from; `[]`: the Chrome Web Store only (in the file). |
| `personal.offer_wait_seconds` | `20` | 0 to 60: how long the start page waits for the ERP's answer on Personal ("Getting your options") before it goes on to Work; a later offer still brings the choice while nobody has signed in (single update, 13 December 2026). |
| `touchpad.tap` | `true` | P247 (owner, 14 December 2026): `true`: a tap on a laptop's touchpad clicks, as on Windows (a two-finger tap is a right click); `false`: only pressing the pad clicks. Touchpads only: mice keep libinput's own behaviour. The touchpad is always ignored while typing (not a setting). In the signed file; a running thin client sets it at once in sway (`tctouchpad`), without a restart. Left out of the file at its default, so older images still take it. |
| `touchpad.scroll` | `natural` | `natural`: two fingers move the page the way they move, as on Windows; `traditional`: the other way (libinput's own default, which felt reversed on a laptop). Touchpads only. In the signed file, applied at once like `touchpad.tap`. |
| `power.screen_off_minutes` | `10` | 0 to 120; 0 = never (P251, in the signed file): minutes with no key, mouse or touchpad input before the monitor goes off (DPMS), on the sign-in page and in a session alike. Any input brings it back at once and the session carries on. Applied within seconds of a new signed file, without restarting the kiosk. |
| `power.poweroff_minutes` | `60` | 0 to 1440; 0 = never (P251, in the signed file): minutes with no input before the PC powers off (`systemctl poweroff`), **only at the sign-in page** with nobody signed in and no update or install being written; in the last minute the monitor comes on with "This PC turns off in 60 s — move the mouse to keep it on". Applied without restarting the kiosk. Both power settings stay out of the signed file at their defaults, so images built before P251 (and before P222) still take the file. |
| `lock.idle_minutes` | `15` | 1 to 120 (the session lock, in the signed file): minutes with no key, mouse or touchpad input before the screen locks, while someone is signed in. Lock in the person's menu locks at once (Win+L until 25 December 2026). Read every round: nothing restarts. |
| `lock.unlock_seconds` | `120` | 30 to 600: an unlock (the sign-in service's passkey page in the lock window) not finished within this goes back to the lock screen with "Unlock did not work. The screen is still locked." |
| `lock.phone_unlock` | retired | Decision 2's switch (22 December 2026, two digits nothing answered). Retired by P422 (1 January 2027): a file or profile that still carries it passes (`tcsettings.RETIRED`), and its value is not used. "Unlocking by it" is `phone_signin.unlock`. |
| `lock.stuck_restart_seconds` | `300` | 60 to 3600 (owner, 1 January 2027: "yes, restart it by itself and report why"): at a session's end, a kiosk that did not end even when killed is waited for this many seconds more, the screens covered; one that ends meanwhile ends the session as usual. Then a fault report (`screen_frozen`, code `kiosk_not_ended`, written and synced on TC_DATA) and the PC restarts. Left out of the signed file at its default. |
| `phone_signin.sign_in` | `false` | P422 (owner, 1 January 2027): signing in on a computer with a two-character code from the company phone app. `true`: the sign-in page may show the field for the code, but only while the ERP's `offered` says `sign_in` too (asked by `thinclient-profile-ctl`, never the page; kept 15 minutes at most; no answer: today's page, no listening). `false`: nothing is asked and nothing listens. Read at every use: nothing restarts. Left out of the signed file at its default. |
| `phone_signin.unlock` | `false` | P422: "unlocking by it", the same on the session lock; needs `phone_signin.sign_in` and the ERP's `unlock`. Keep it off until the phone app's code way and the server part are live. |
| `phone_signin.minimum_signal` | `-75` | -90 to -50 dBm (P422; a guess until measured): a phone's number heard weaker than this is not taken at all. The ERP's `minimum_signal` wins where it gives one. |
| `update.remind_hours` | `4` | 1 to 24 (P258, in the signed file): after **Later** on the notice "An update is ready. Restart to finish it.", the hours before it shows again. Read at every "Later": nothing restarts. Left out of the signed file at its default, so images built before P258 (and before P222) still take the file. |
| `update.windows_job_idle_minutes` | `0` | 0 to 240. **Not read since 23 December 2026** (Windows jobs removed, guide, section 27); still accepted so signed settings that name it are not refused. |
| `update.phone_approval` | `null` = off | Updates approved on an administrator's phone (owner's choice B, 25 December 2026; guide, section 30). `{"mode": "key-and-phone", "trusted_phones": <list>}`, where the list is the ERP's `desktop_updates` first list of phones for `thinclient`, exactly as it gives it (`v`, `product` `thinclient`, `channel` `stable` or `trial`, `serial`, 1 to 20 `phones`; no `prev`), or `{"mode": "off"}`. Any other value refuses the whole file. **One way:** the first applied file that switches it on is kept on TC_DATA (`update-approval.json`, beside the kept links); later files that leave it out, switch it off or carry another first list change nothing (a journal line says so), and later phones come only through the phone-approved chain. Left out of the signed file while off, so older images still take the file. |
| `media.hosts` | `[]` | 0 to 10 host names, each exactly (no `*.`), each one of ours (the Desk's host or under `allowed_hosts`), in the signed file: besides the Desk's own host, the hosts whose pages use the camera and the microphone without Chromium's question (for example the chat's, for calls in the Desk), and the only pages that may share the screen (P140: `ScreenCaptureAllowedByOrigins`; every other page is refused). The same pages may start sound by themselves (`AutoplayAllowlist`, owner, 1 January 2027), so a call rings before the first click; every other page stays silent until a click. `[]`: the Desk's host only. A change rewrites the kiosk's policy (the kiosk starts again). Left out of the signed file while empty. See the guide, section 23. |
| `clock.server_wait_seconds` | `30` | 5 to 600 (in the signed file): at every start, how long the thin client waits for the usual internet time before it takes the time from our own server's HTTPS answer (the settings file's, the Desk's or the updates' address; the certificate is checked as for any request). Read once per start: nothing restarts. Left out of the signed file at its default, so older images still take the file. See "Network and time". |
| `admin.ssh_keys` | `[]` | 0 to 10 lines (P287, in the signed file): the admins' SSH public keys (type, key, optional comment; no options, never a private key, each once). With at least one, the thin client runs SSH on its private-network address only, root by key only (see "The admins' SSH and tc-diag"); empty: nothing listens. A change restarts `thinclient-ssh` at once. Left out of the signed file while empty, so images built before P287 still take the file. |
| `host.enabled` | `true` | P281 (in the signed file): on a PC installed on its own disk with virtualization, at least `host.min_memory_gb` (desk 2 from `host.second_desk_memory_gb`) and graphics that drive two or more monitors, each desk is its own thin client in a VM (see "Several desks on one PC"). `false`: one desk directly on the PC, as before P281. The PC is a thin client of its own on a host too (its own enrolment, approval and settings): the value comes from its own settings and applies at the next start. |
| `host.min_memory_gb` | `8` | 8 to 64: the PC's memory as sold (MemTotal at least 90 % of it). Below it, one desk as before. |
| `host.second_desk_memory_gb` | `16` | 8 to 64, never under `host.min_memory_gb` (owner, 21 December 2026: "if 8gb, one desk and one buildvm ... if 16gb, second desk is available"): desk 2 and more only with this much memory as sold. Under it the PC is still a host with desk 1 alone (a desk VM), so the build VM has its place and memory added later brings desk 2 at the next start with no setting changed. A monitor plugged in there shows "A second desk needs 16 GB of memory in this PC. Ask IT." (the number is this setting; owner, 22 December 2026, Table 3); on a host at its most desks "This PC already runs all the desks it can."; on a PC that runs one desk directly "This PC can run one desk only." Applies at the next start. |
| `host.zram_percent` | `50` | 0 to 100; 0 = none (owner, 21 December 2026): on a PC that runs desks, compressed memory (zram, zstd) of this share of the PC's memory, used before the swap file. Applies at the next start. |
| `host.swap_gb` | `32` | 0 to 64; 0 = none (owner, 21 December 2026: "keep swap at 32gb"): on a PC that runs desks, a swap file of this size on `TC_DESKS`, encrypted with a new random key at every start (plain dm-crypt, key only in memory: nothing in it is readable after power-off). `TC_DESKS` is made 1 GB plus this size when the free space holds it; an older 1 GB `TC_DESKS` has no room and runs with compressed memory only. Less room: a smaller file, none under 1 GB. The build VM never swaps. Applies at the next start. Compressed memory uses `zramctl` from `util-linux` (essential in Debian 13): no package added. |
| `host.min_cpu_cores` | `4` | 2 to 64 (owner, 19 December 2026): desks, and the build VM, run only on a PC with at least this many processor cores (cores, not threads). Below it, the thin client runs directly on the PC. Applies at the next start. |
| `host.min_monitors` | `1` | 1 to 4 (owner, 19 December 2026; default 2 -> 1 on 21 December 2026, "it needs to be connected at startup? if yes, its not acceptable"): desks, and the build VM, run only with at least this many monitors connected at the start. With 1, a host starts with one monitor and desk 2 starts when a monitor is plugged in later, on whichever free port. Below it, the thin client runs directly on the PC; a host that no longer qualifies keeps its enrolment and its desks' disks. Applies at the next start. |
| `host.desks_max` | `2` | 1 to 4 (owner, 16 December 2026: default 2, up to 4): desks on one PC, capped by the monitors its graphics can drive at once. Applies at the next start. |
| `host.desk_memory_mb` | `0` | 0, or 1024 to 16384: each desk VM's memory. 0: the PC's memory less what it already holds (its shared memory at the start) and less 1 GB, shared out between the desks, 1536 to 4096 MB each (21 December 2026: the split counts what the PC really uses). A desk gives memory it does not use back to the PC. |
| `host.seats` | `[]` | 0 to 32 pins: `{"desk": 1-4, "usb": "1-2.3"}` (a USB port path, as the support report's "Desks" section lists it; every device on that port or behind a hub there) or `{"desk": 1-4, "output": "HDMI-A-2"}` (a monitor port). Empty: monitors in port order; keyboards bound by a key press on the screen that asks ("Desk N: press any key on the keyboard for this screen."; desk 1 binds by itself when only one keyboard group is plugged in), the mouse and the rest following their keyboard's hub or receiver. A pin wins over a key press. Applies within seconds for devices, at the next start for monitors. |
| `host.localsend_port` | `53318` | 1025 to 65532 (P326 with P281; owner, 21 December 2026: "i dont see v15 on my windows localsend"): on a host, the PC's port forwarded to desk 1's LocalSend; desk N uses this + N − 1. The four ports must not include 53317 (LocalSend), 22220 (the build VM's SSH forward) or 8765 to 8770 (the local APIs). The PC opens a desk's port to the office network only while that desk is announced (see "LocalSend"). Applies at the next start. |
| `host.bluetooth_hold_seconds` | `120` | 30 to 600 (owner, 18 December 2026: "after 2 minutes"): on a host, the longest one desk holds the PC's Bluetooth for a phone sign-in before the host takes it back; sooner when the sign-in finishes. Another desk asking meanwhile shows "Phone sign-in is in use on another desk. It will be free in a moment." Applies within seconds. |
| `host.desk_room_margin_mb` | `512` | 256 to 2048. **Not read since 23 December 2026** (the stick no longer makes desk room next to Windows, guide, section 27); still accepted so signed settings that name it are not refused. |
| `usb.block_storage` | `true` | true or false (P309, in the signed file; owner only): USB ports work only for keyboards, mice, printers, sound, network and Bluetooth adapters and signature tokens; sticks, disks, phones as storage and cameras are blocked, in the session and on every desk (the system's own stick and "Make a new stick" before sign-in excepted). `false`: every USB device works, as before P309. Applies at once. See the guide, section 19. |
| `usb.allow_classes` | `["01", "02", "03", "07", "09", "0a", "0b", "0e", "e0"]` | 2 to 16 USB interface classes, two lower-case hex digits (P309): audio, communications, HID, printer, hub, CDC data, smart card, video (USB cameras, in the default since 22 December 2026: on the PC itself, and since 27 December 2026 also passed to the desk of their seat on a PC with desks, like a headset; taking 0e out keeps cameras off the PC and every desk), wireless controller. Must keep 03 and 09; never 00, 06, 08 or ff (vendor-specific is allowed only with a network or Bluetooth driver, or by `usb.allow_ids`). Applies at once. |
| `usb.allow_ids` | `[]` | 0 to 32 USB IDs `vvvv:pppp` (P309): devices whose vendor-specific interfaces are allowed (a signature token with no class of its own); their storage part stays blocked. Applies at once. |
| `host.desk_keys` | removed | Removed (owner, 19 December 2026: "remove it completely"), with the desks' keys service it switched on. Each desk of a multi-desk PC enrols by itself, with its own one-time approval code on its own monitor (it takes the company from its PC, so no first-start page), and is named after its PC, `<PC's node name>-d<N>`. A signed file or a PC's kept host settings that still carry the name pass; the value is left out (`tcsettings.RETIRED`). |
| `builds.enabled` | `true` | P279 (in the signed file; owner, 16 December 2026: "set switchon as default"): the build VM may be offered on this thin client. `false` = never, on any thin client. Even when true, nothing listens and nothing runs unless every condition holds (installed on its own disk, `/dev/kvm`, `TC_BUILD`, an admin key in `admin.ssh_keys`, the VM's system), and the VM itself runs only while the admin uses it. |
| `builds.machines` | `[]` | 0 to 500 thin clients (P279): the thin clients it is on for, by private-network name (`thinclient-1a2b3c`) or the last six hex digits of the wired card's address (`1a2b3c`); `[]` = every thin client that qualifies. |
| `builds.skip_machines` | `[]` | 0 to 500 thin clients (P279): the thin clients it is off for (the same names), whatever `builds.machines` says. |
| `builds.memory_percent` | `50` | 25 to 75 (P279): the VM's memory ceiling (`MemoryMax` of its service, no swap), as a share of the PC's memory; the VM gets this less 256 MB for QEMU itself, and is not started under 1024 MB. |
| `builds.cpu_percent` | `50` | 10 to 90 (P279): the VM's processor ceiling (`CPUQuota`) as a share of all the PC's processor threads, and its processors (at least one); always at the lowest priority (`CPUWeight=idle`, nice 19, idle I/O). |
| `builds.disk_gb` | `60` | 30 to 200 (P279): the size of the VM's disk (`TC_BUILD`, a partition of our own on the PC's own disk). The check makes it at exactly this size in the disk's largest free space when every earlier condition holds (no other partition is touched); with too little free space, the report says how much there is. A bigger value later does not grow an existing `TC_BUILD`. |
| `builds.idle_stop_minutes` | `10` | 5 to 120 (P279; owner: "if not under use, the vm will not hold the resources"): no connection open and no work (the VM under 30 % of one thread) for this long, and the VM shuts down cleanly; its memory and processor time go back to the thin client. |
| `builds.host_reserve_mb` | `1792` | 1024 to 16384 (P279; owner, 21 December 2026: "At night, with nobody working, it isn't competing with anyone"): while nobody is signed in (and no desks run), the VM's ceiling is the PC's memory less this, never below `builds.memory_percent`'s (about 6 GB on an 8 GB PC). **Provisional:** measured on a real 8 GB desktop (what the PC and its sign-in page use) before the number is fixed. |
| `builds.give_back_minutes` | `3` | 1 to 15 (P279; owner, 21 December 2026): when someone signs in, the VM gives memory back (balloon) down to `builds.memory_percent` within this time, or it is stopped (the person comes first; the admin runs the build again). A VM that is working when someone signs in is stopped at once. |
| (keys) | | P279 uses P287's `admin.ssh_keys` (above): the same keys open the build VM's user `build` (no passwords, no root inside the VM). None: the VM is never offered. `builds.admin_keys` (draft of 16 December 2026) was never released and is gone. All `builds.*` stay out of the signed file at their defaults, so images built before P279 still take the file. |
| `localsend.receive` | `true` | true or false (P308, in the signed file; owner, 20 December 2026): others' LocalSend apps may send to this thin client while a person is signed in; the Desk asks Accept or Decline and saves accepted files in the person's Drive, Personal, Downloads (see "LocalSend"). |
| `localsend.send` | `true` | true or false (P308): the person may send any file they can open in Drive to a LocalSend device (owner: not only from Downloads). |
| `localsend.max_mb` | `10` | 1 to 100 (P308): the largest file, and all files of one transfer together, in either direction; larger ones are refused before the person is asked. |
| `localsend.allowed_types` | `["documents", "images"]` | 1 to 5 of `documents`, `images`, `audio`, `video`, `archives`, each once, or `["any"]` alone (P308): the file types taken and sent, by extension and MIME type (`tclocalsend.TYPES`; the table in the guide). |
| `localsend.peers` | `all` | `all` or `organization` (P308; owner: "lets accept files from all users on lan for now ... when full onboarding is finished, we'll restrict sharing within organization"): `organization` = the private network only (the thin client's private-network list), whatever a LAN device calls itself. All `localsend.*` are read by `thinclient-localsend` every few seconds (nothing restarts) and stay out of the signed file at their defaults, so images built before P308 still take the file. |
| `boot.serial_log` | `false` | `true` sends the kernel and journal messages to the serial port (for the virtual-machine test). It never opens a login. The other `boot.*` settings of the network-boot days are ignored when an old profile still carries them. |
| `boot.software_render` | `false` | P219: `true` makes sway draw with the processor (`WLR_RENDERER=pixman` in `/etc/thinclient/kiosk-test.env`), for the virtual PC, which has no GPU. **Test images only:** the check refuses it unless `boot.serial_log` is `true` too. Real thin clients choose their renderer themselves (a PC without a working graphics driver falls back to the processor by itself). In the image, not in the signed file. |

## The USB stick (P166, decided 6 December 2026)

The system starts from a USB stick that stays in the PC, so a branch needs no boot server, no router
setting and no cable. `build_stick.sh` (in a container: `stick_in_container.sh`) turns a built version into
`stick.img`: a GPT disk with a boot partition (Debian's Microsoft-signed shim and signed systemd-boot, so Secure Boot
stays on; grub for old BIOS PCs, P221), slot A (the system), slot B (empty until the first update) and a small data partition (the Wi-Fi name, which is
not a secret). The PC reads the system from the stick as it runs, so the stick stays in while the thin client runs;
pulling it stops the thin client. The state file (grubenv) says which slot is good; an update writes the idle slot,
sets a trial with two tries, and the loader falls back to the good slot when the trial slot did not report success
(systemd-boot by its own boot counting, grub on BIOS PCs by the state file's tries).

**Shipped compressed (P239, owner, 13 December 2026: "stop the download and do it now / should've done it long ago").**
`stick.img` is 6.7 GB but about 1.5 GB of data. A release stick (`--signed-list`), or any stick with `--xz`, is also
written as `stick.img.xz` by `stick_xz.py compress` (xz preset 6, multi-threaded, 64 MiB blocks, at most a quarter of
the memory), kept only when it unpacks to `stick.img.sha256`, with `stick.img.xz.sha256` for the download. Write it
with balenaEtcher or Rufus (both take the `.xz`), or on Linux `sudo python3 stick_xz.py write stick.img.xz /dev/sdX`
(refuses a disk that is not removable, mounted, read-only or too small; asks for the path; reads the stick back).
`stick_xz.py verify stick.img.xz` checks a download; `qemu_stick_test.sh --image .../stick.img.xz` starts a virtual stick
written from it.

**systemd-boot on UEFI PCs (P223, owner, 12 December 2026).** Debian's signed systemd-boot is shim's second stage on
UEFI PCs instead of grub (four high grub advisories were open in December 2026; systemd-boot reads only FAT and its own
files). `thinclient-stick` writes its menu (`loader/entries/`, `loader/loader.conf`) from the state file whenever the
state changes (`tcsdboot.py`); a stick keeps each slot's kernel on TC_EFI (`EFI/thinclient/slots/`), a desktop keeps
them on TC_DATA, which is FAT32 with the XBOOTLDR type. A stick or desktop on grub moves by an update, with grub kept as
a menu line until systemd-boot has started the PC once; where systemd-boot does not start, grub goes back by itself
(`sdboot` in the state file: `on`, `trial`, `failed`, `unsupported`). Every kernel line says which loader started it
(`tc_loader=sdboot`, `grub-efi`, `grub-pc`). The hidden menu opens with Space on every PC (P249; Shift or Esc too
where GRUB is the menu: GRUB's first line is a submenu on Space that holds the whole menu). systemd-boot's own lines
are off (P249: no "EFI Default Loader", no "Reboot Into Firmware Interface"); Windows is our own line. Register
THINCLIENT-13. `qemu_stick_test.sh` starts the stick
in a virtual PC with Secure Boot on. Every image has Wi-Fi (`wifi`, on by default).

Limits: Secure Boot checks Debian's loader and kernel, not our system image or the start-up image. Since P221 the
start-up image checks the slot's system against its signed list at every start (below), which stops damage and casual
changes; the checker is on the stick too, so a determined attacker with the stick in hand can still change both. The
protection beyond that is the passkey on the person's phone and the stick's custody.

**Old BIOS PCs and the image check (P221, owner, 11 December 2026).** Every stick also carries GRUB's BIOS loader
(partition 7 `TC_BIOS`, in the gap before partition 1), so a BIOS (MBR) PC with USB first in its boot order starts
it too, with the same menu, slots and updates; its hidden menu (Space, Shift or Esc) adds "This PC's own system". Such a PC runs from the
stick (no install onto MBR disks), without Secure Boot, and without a TPM 2.0 its vault is bound to its hardware IDs
(the support report's `start:` and `vault lock:` lines). Every start checks the slot it starts: each slot keeps the
signed list its update was checked against (`latest.json` and `latest.json.sig`); `build_stick.sh --signed-list DIR`
puts the release's list into a new stick's slot A (sign the list first, then make the stick). Results: `verified`,
`unverified` (no list or no update key: it starts, and its first good start fetches the published list when it is for
that version and the files match) and `refused` (not started: a trial gives way to the good slot, a good slot to the
other one if it checks out, else the PC turns off). Only the checked system image starts: any other file live-boot
would take as a system layer (`*.squashfs`, `*.ext2/3/4`, `*.xfs`, `*.jffs2`, `*.dir`, a per-PC subfolder, a
`*.module` file) is refused (exit 6), and start options that take a system from elsewhere stop the start (owner, 12
December 2026). A stick made with `--signed-list` is a release stick (a `release-stick` file in TC_EFI's
`EFI/thinclient/`, slot A and slot B; carried by updates, the install drive and both installers): there a slot without
its list is refused (exit 5), not started `unverified`. `--pmbr-active` makes a stick for a BIOS that wants an active
partition entry (not for UEFI PCs). `qemu_stick_test.sh --bios --cpu Penryn` tries a stick in an old BIOS PC.
Nothing secret is readable on the stick: the saved Wi-Fi networks are in the vault, which only the PC it was made in
opens (owner, 8 December 2026; until then the password was typed at each start).

**The vault's seal to what started (P224, owner, 12 December 2026).** On a PC with a TPM 2.0 that systemd-boot starts,
the vault is sealed to PCRs 4, 7 and 9 (the boot programs and kernel, the Secure Boot state, the start-up files and
command line), not PCR 7 alone, so a stick changed outside an update does not open its saved state and asks for an
approval instead. `lib/thinclient/tcseal.py` predicts each coming start from the PC's TPM event log;
`thinclient-stick update` and `boot` seal the next start before it can come (and hold when they cannot),
`thinclient-stick good` re-seals and removes unused seals, `thinclient-stick seal` does it by hand; when the vault
does not open on a trial start, `thinclient-stick giveup` hands back to the good start instead of a new vault. Code that changes
the boot programs, the systemd-boot entries or a slot's kernel or initrd on the EFI partition calls `seal_refresh()`
before the restart. The support report's `vault lock:` line names what changed when the vault did not open
(`/run/thinclient/seal-failed`). GRUB starts keep the PCR 7 seal; PCs without a TPM 2.0 keep the fingerprint.

**Two devices with the same partition names (P274, 16 December 2026).** Sticks and the disks "Erase this PC and install
the thin client only" writes carry the same names (`TC_EFI`, `TC_A`, ...). Each start uses only the partitions of the
device it started from: the loader says which EFI partition it started from, the start-up image takes the slot on that
disk, and the running system finds the rest there (`tcown.py`). A stick left in a PC that starts from its own disk,
a stick on an erase-installed PC, and two sticks in at once each run their own kernel, system, data and vault. Sticks
written from the image give themselves partition IDs of their own once, at their first good start.

## One download: the stick, its install drive and its install mode (P218, owner, 10 December 2026)

"take out any working usb.key and use it to install efi image on any new pc ... even when a pc has an installed
windows or a Linux os"; "make this stick accessible from inside the windows and linux and install efi boot image by
using script"; "we'll not have a separate efi folder for download now. i'll get just a usb stick image and thats it".

- **TC_INSTALL, partition 6** of every stick (after TC_VAULT): FAT32, GPT type basic data, GPT attribute 60
  (read-only, which Windows honours), sized from the bundle (its size plus a quarter and 64 MB, about 0.9 GB;
  `--install-mb`). It holds the install bundle: `install.cmd`, the Windows and Linux scripts, `efi/`, `live/`,
  `SHA256SUMS`, `README.txt`. Plugged into a running Windows or Linux PC it shows as a drive, and the installers run
  from it (they read only the folder they are in). The thin client never starts from it or reads it at a normal start;
  nothing of the stick's identity (vault, node state, Wi-Fi name) is on it.
- **Kept current by the update:** the signed list names `install.tar` (the new version's bundle without its system
  files) beside the three system files; a stick keeps it in the slot it writes, and once that version has started well
  (`thinclient-stick-install.timer`, five minutes after a start) `thinclient-stick install` writes the bundle and the
  slot's system files onto TC_INSTALL: `install.cmd` and `SHA256SUMS` are taken away first and put back last, after
  every file was checked. It is written with attribute 60 set (Linux ignores it), so a start never writes the
  stick's partition table (P221 fix, 12 December 2026: lifting the attribute with `sgdisk` at every start gave a stick
  larger than its image a new protective MBR, and an old BIOS PC refused the stick from then on: "1962: No operating
  system found"). A stick made before P218 gets partition 6 added in the room after its last partition (the GPT's
  backup header first moved to the disk's end, then the stick's first sector put back as it was written; no other
  partition is touched); a stick with no room says so in its log and keeps working without it (write it once from a
  new image). Images before P218 ignore `install.tar`. A trial that fails never reaches TC_INSTALL; a desktop has no
  TC_INSTALL and does not fetch it.
- **Boot files by update (P222, owner, 11 December 2026):** the signed list also names `boot.tar`: Debian's signed
  shim, grub and MokManager, the stick's and the desktop's menus and the small first menu file (the loader). A stick or
  a desktop keeps it in the slot it writes; once that version has started well (`thinclient-stick-boot.timer`, seven
  minutes after a start, only from the good slot with no trial) `thinclient-stick boot` writes the new menu into
  `EFI/thinclient/boot/next/` and the loader tries it for two starts; a start that worked (`tc_boot=next`) makes it
  `current/` and keeps the set before in `prev/`, two failed starts fall back by themselves. A new shim, grub or
  MokManager goes in only if this PC would start it (with Secure Boot on: signed by a key in the PC's `db`, not in its
  `dbx`, grub signed by the new shim's Debian key; never older than the PC's SBAT level, checked with `sbverify`),
  each written beside the old file and renamed over it, shim last, the old ones kept in `prev/`; else only the menu
  moves on. A stick or desktop from before P222 has its first run move its menu into `current/` and put the loader in
  its place. New sticks have 2.5 GiB slots (`--slot-mb`, 1024 to 3072; the image must stay within 7300 MiB).
- **Install mode:** the stick's menu is hidden; holding Space (P223; on a BIOS PC too since P249, where Shift or Esc also work) while the stick starts shows it, with
  "Erase this PC and install the thin client only" (P233, `tc_mode=erase`, see `thinclient-erase-install`), "Install on
  this PC", "Remove from this PC" and (P226) "Make a new stick" after the thin client (never the default;
  "Make a new stick" is also a line in an office desktop's menu, with `tc_mode=makestick`, see `thinclient-make-stick`). Both start the good slot's
  signed system with `tc_mode=install` or `tc_mode=remove` and `systemd.unit=thinclient-install.target`: only the basic
  system and `thinclient-install` run, on the text screen; the vault, the private network, the support screen and
  report, the kiosk and the network stay off. It lists the PC's disks (never the stick, never another thin-client
  stick) and what it would do, asks for the disk and the word INSTALL (or REMOVE), and then:
  - a **blank disk** (no table, no partitions, no signature): a GPT, an EFI partition (512 MB) and then the bundle's
    `linux/install-thinclient.sh --from-stick`;
  - a **GPT disk with an EFI partition and 4 GB unallocated** (2 GB at least, then a 2 GB TC_DATA with a note): the
    same script, which adds TC_DATA there and uses the EFI partition;
  - a **disk where the thin client already is** (set up from a stick, inside Linux or inside Windows; found by the copy
    of the record every installer keeps on the EFI partition since 11 December 2026, else by our boot files and the
    TC_DATA ID in our menu, with Windows' own record read read-only for one made in Windows): "Installed: X · This
    stick: Y" and 1 Upgrade (`linux/install-thinclient.sh --from-stick --upgrade --record`), 2 Remove (REMOVE typed,
    `linux/uninstall-thinclient.sh --record`), 3 Cancel; nothing from the stick on a PC with BitLocker;
  - **no room, or BitLocker on any disk**: nothing; it says to run the installer from the TC_INSTALL drive inside the
    PC's own system (Windows: `install.cmd`, which takes the room from C: and suspends BitLocker for one restart).
  It never shrinks, resizes or moves a partition. The script keeps its record in memory and on the PC's EFI partition
  (`\EFI\thinclient-record\install.json`). The Windows and Linux installers show the same choice when the thin client
  is already on the PC. A Windows setup removed from the stick leaves its space unallocated and Fast startup as it is;
  `uninstall-thinclient.ps1` in Windows finishes (C: grown back, Fast startup, the task). New desktop setups get a
  4096 MB TC_DATA (P222); an upgrade grows a smaller one where it can (Windows: through C:, in recorded stages; Linux
  and the stick: an ext4 one into unallocated space right after it). Every remove
  (the stick's, the Linux and the Windows uninstaller) wipes TC_DATA before deleting it, so nothing of the thin client
  (its vault file, Wi-Fi name, logs) stays in the freed space, and says how much it wiped. Linux: zeros over the whole
  partition up to 8 GB (2 GB by default), else each file overwritten and deleted and its first and last 64 MB zeroed.
  Windows: inside the volume only, each file overwritten and deleted, then `cipher /w` over its free space; a failure
  stops before the partition is deleted. Like any new PC,
  an installed PC is approved by an administrator at its first start.
- **The installed PC's menu lists every system** (`templates/desktop-grub.cfg`): at each start it searches every
  partition with an `\EFI` folder for Windows Boot Manager and for other systems' loaders (`shimx64.efi`, else
  `grubx64.efi`, else `systemd-bootx64.efi` in `\EFI\<name>\`) and adds a line for each, leaving out our own boot
  files, the firmware's fallback copy (`\EFI\BOOT`) and a stick's partitions. The wait and the default line are the
  signed settings `boot_menu.seconds` and `boot_menu.default` (above; since P249 the menu is hidden by default and
  Space shows it). Debian's Microsoft-signed shim and grub stay the loader (Secure Boot on); Limine and rEFInd were set
  aside because they are not Microsoft-signed.

### "Make a new stick": what the screen says (P264, owner, 15 December 2026: "ok, agreed. add it to next update")

| Situation | Text | Choices |
|---|---|---|
| Start | **Make a new thin-client stick.** Plug in the USB stick you want to make (at least 8 GB). Everything on it will be erased. | Enter: look for it · Q: back |
| No stick found | No new USB stick found. Plug one in and press Enter. | Enter: look again · Q: back |
| Stick too small | This stick is too small (N GB). Plug in one with at least 8 GB and press Enter. | Enter: look again · Q: back |
| One stick found | Found: **<maker model>, N GB.** Make the new stick on it? Everything on it will be erased. | YES: go ahead · Enter: stop |
| Several found | Which stick should become the new one? **1. <maker model>, N GB** · **2. …** | number · Q: back |
| Writing | Making the new stick… about 5 minutes. Don't remove any stick. | wait |
| Done | **Done.** Remove the new stick and press Enter to restart the PC. | Enter: restart |
| Failed | The new stick could not be made. Nothing on this PC was changed. Try another stick. | Enter: back to the start |

How the choices work: Q on the Start screen leaves and restarts the PC (nothing changed); Q or Enter on any other
screen goes back to Start. A number under "Several found" leads to "One stick found" for that stick, so YES is always
typed before a stick is erased. The stick the PC started from is never listed, counted, written or asked to be
removed (it is known again by its serial, or its table's ID and size, if it is taken out and plugged back in); the
PC's own disks, the floppy and CD drives are never shown; a stick that is read-only, mounted or has sectors other
than 512 bytes is not shown either (the reason goes to the support report). Sizes are shown rounded down to one
decimal (a stick just short of 8 GB is never shown as "8 GB"). Every failure, even one never expected, ends on
"Failed"; device paths, labels, serials, the step reached and the error go to `make-stick.log` only. Enter on Done
restarts only once the new stick is out (with it still in, Done shows again: two sticks with the same partition names
at a start can mix their systems and boot files), and a stick whose write failed is wiped again if it is still in.
After Done (or Q) the PC restarts: with the stick it started from still in, through systemd; with it gone, through the kernel
(`kernel_restart` writes bytes with `os.write`, so it needs nothing more from the missing stick: the HP of
15 December 2026 stopped there with "LookupError: unknown encoding: ascii").

A stick plugged in before this screen asked for one (P293; owner, 17 December 2026, the old PC: "Enter: look again"
only repeated) is offered like any other once the start knows which stick it came from (P274's
`/run/thinclient-own-device` says `result=own` for the stick this runs from). Only a start without that note (a menu
from before P274) still leaves out a thin-client stick that was in at the start. The texts above are unchanged.

### "Check PC compatibility to install Thin Client alongside your OS": what the screen says (P293, owner, 17 December 2026)

A line of the stick's start menu only (`tc_mode=check`; never on a PC's own disk or an office desktop), above "Install
on this PC (keep Windows)". `thinclient-check-pc` checks the PC and shows one result:

| Situation | Text | Choices |
|---|---|---|
| Shift menu on the stick | Check PC compatibility to install Thin Client alongside your OS (owner, 18 December 2026; replaces "Check this PC") | |
| Checking | Checking this PC… about one minute. | none |
| All fine | **This PC is ready.** The thin client can be installed next to Windows. (The line "It can run N desks." was removed, owner, 18 December 2026: "not necessary. how many desks to run is dependent on the resources. its not a decision nor a commitment"; the count stays in the full result.) | I: Install next to Windows (the install screens of "Install on this PC (keep Windows)", in the same start) · Enter: restart |
| Stick only | This PC can run the thin client from the stick, but it can't be installed next to Windows yet: <reason>. | Enter: restart |
| No disk (owner, 18 December 2026; replaces Stick only with "no disk was found inside it") | No disk was found inside it. This PC can run the thin client from the stick however, installing on a hard disk will give you advantage of running multiple desks. Contact your Administrator. | Enter: restart |
| Can't run | This PC can't run the thin client: <reason>. | Enter: restart |
| Virtualization off (owner, 18 December 2026), on every result above the last line | Virtualization is switched off in this PC's BIOS. Switch it on to run more than one desk. | |
| Last line of every result | The full result goes to your administrator once this PC is approved. | |

Reasons: "the disk uses Intel RST: switch the storage mode to AHCI in the BIOS"; "only N GB free next to Windows; it
needs at least M GB"; "BitLocker is on: turn it off first, or have the recovery key ready"; "no Wi-Fi driver for this
PC's Wi-Fi: use a network cable or a USB Wi-Fi adapter"; "no network found". Several reasons are joined with "; ".
Agreed by the owner on 18 December 2026 (situations the first table had none for): "it starts the old way (BIOS):
switch it to UEFI in the BIOS"; "Windows' disk is not set up the UEFI way" (an MBR disk, or no EFI partition); and the
virtualization line above, which replaces the informational reason
"virtualization is switched off in the BIOS: it runs one desk only" (owner, 18 December 2026: "somewhere in the
dialogues, the user should be guided to switch on virtualization in bios if its set to off"). The line is shown only
when the processor has virtualization and the firmware switched it off; nothing extra when it has none.

How it decides (one rule with the install it leads to: `thinclient-install`'s `classify`):
- **Can't run:** no Wi-Fi interface and no cable in a wired card (a wired card that is off is switched on for up to
  6 seconds to see its carrier, then off again). With a Wi-Fi card or USB adapter that has no working driver, the Wi-Fi
  reason; else "no network found".
- **Stick only:** the PC started the BIOS way; Intel RST (an Intel controller in RAID mode with NVMe disks remapped
  behind it, VMD without its driver, or RAID mode with no disk that can take the thin client); BitLocker on a disk; no
  disk that "Install on this PC (keep Windows)" can use: less than 2056 MB (shown as 2.2 GB) unallocated next to
  Windows' EFI partition, an MBR disk or one without an EFI partition. A blank second disk, or a disk that has the
  thin client already (upgrade or remove), counts as usable.
- **No disk:** none of the PC's own disks seen (and no Intel RST to explain it): the No disk screen; any other reason
  (a BIOS start) goes to the full result only.
- **All fine:** otherwise. Desks, for the full result only (P281's rules): virtualization on (`/dev/kvm`), at least 8 GB as sold (90 % of it as
  MemTotal), at least 4 processor cores, capped by the monitors the graphics drive at once, `host.desks_max`'s default (2) and 4; else 1.
- Secure Boot, TPM, Bluetooth and the graphics outputs are in the full result only.
- Every fact, the result and what was shown, then tc-diag's `hardware`, `storage`, `disks`, `boot` and `windows`
  sections, go to `check-pc.txt` on the stick's `TC_DATA` (the last check, up to 256 KB) and one line per check to
  `check-pc.log`; the support report carries both (the first 48 KB of the result) at the stick's next normal start, so
  the administrator sees it once the PC is approved. A check that breaks gives its cautious value (no network, no disk)
  and is named in the result.

## The private network and the support screen (P194, owner, 7 December 2026)

Every image carries the private-network client (Tailscale's static build, pinned by version and SHA-256 in
`thinclient.py`, `TAILSCALE`) and a VNC server (`wayvnc`, Debian's package), **built in for every route, with no
switch** (owner: "i decided against switchable"). They are off until the profile sets `tailnet.login_server`.

- **Joining:** `thinclient-tailscaled` runs the node; `thinclient-tailnet up` joins it to the control server. A
  stick joins **once** with a single-use key tagged `tag:thinclient` that `build_stick.sh --authkey-file` puts on
  the stick's data partition (root-only); the key is removed as soon as it has been used, and the node's state is kept
  in the stick's **vault** (partition `TC_VAULT`), so later starts re-join without a key.
- **The vault** (owner, 7 December 2026): at its first start the PC makes the vault, a LUKS2 volume whose key is
  sealed to that PC's TPM 2.0 (PCR 7, the Secure Boot state; `systemd-cryptenroll`), and drops the random key it
  made it with. Only that PC opens it: a stolen stick, or a copy of it, gives no node. In another PC the stick makes a
  new vault for that PC and asks to join without a key: the kiosk shows "This stick needs an administrator's
  approval" and a code (a local page, `127.0.0.1:8767`), and an administrator approves it with
  `integrations/headscale/approve-thinclient.sh CODE`, or on the ERP's page "Thin clients waiting" (P234: while it
  waits the PC sends the ERP its code, name and machine key's public half once a minute, `lib/thinclient/tcwaiting.py`;
  the admin approves after typing the last six characters the person reads out over the phone). **P366** (owner, 23
  December 2026): on a PC with a TPM 2.0 the code ends in six characters from its TPM, and the admin's approval records
  that TPM; at later starts the PC proves itself (`lib/thinclient/tctpm.py`, tpm2-tools: a credential only its TPM
  opens, a quote of PCRs 4, 7 and 9 and the start log), so an update, a reinstall, an expired or moved stick or a
  Secure Boot update needs no approval, and its key renews itself before sign-in. A failed proof is the approval page
  as before. `sbin/thinclient-tpm report` reads the TPM (step 1); `release_starts.py` lists a version's starts for the
  ERP (guide `docs/guides/thin-clients.md`, section 28). Once the 30 days pass (set on the control server), the stick goes to the
  same approval: the code on screen, one command, no new key on the stick. **A PC without a TPM 2.0** binds the vault to
  its hardware fingerprint instead: SHA-256 over its labelled, stable IDs in a fixed order (DMI product UUID, board
  serial, CPU identifier, the first internal disk's serial, the first wired card's permanent address; never RAM),
  placeholder values left out, and a key derived with HKDF-SHA256 from it and a random salt kept on the data partition
  (`vault-salt`, not secret). **A weak PC keeps no vault** (P227, 12 December 2026): one with fewer than two IDs that
  tell it from another PC of its model (product UUID, board serial, disk serial, wired card address; the CPU's
  identifier does not count) keeps its node in memory (a root-only file under `/run` since P234), is flagged `-weak` in its node name and asks for an
  administrator's approval at every start; a vault it had before is wiped once the new version is marked good, never
  during a trial, so a fallback needs no approval (P227 follow-up, 14 December 2026). Every start logs, and the support
  report shows, which IDs were found, by label only (`hardware IDs found: cpu, nic_mac (weak: ...)`). On a PC started
  from a stick that has fewer than two such IDs, the stick's own USB serial (`stick_serial`) counts as one (P227
  follow-up, 14 December 2026), so such a PC keeps a vault that only that stick opens. Before, it still
  bound to its one or two IDs, so a copy of its stick opened wherever those were faked.
  The fingerprint vault uses LUKS2's default key stretching (argon2id), so each guess at the IDs is slow. It **binds the
  stick to a PC; it is not a secret**: anyone holding the PC can read its IDs, so a stick stolen together with its PC
  opens. A vault that does not open is tried three times, five seconds apart, before it is wiped, so a busy TPM or a
  passing error does not cost an approval.
- **An office desktop without a stick** (P195): `desktop_in_container.sh` makes a bundle (signed shim and grub, the
  system, `windows/install-thinclient.ps1` and `uninstall-thinclient.ps1`); the installer takes 2 GB of C: for one
  FAT32 partition `TC_DATA`, where the vault is a file (`vault.img`) rather than a partition (a start that finds it
  missing makes it again on the desktop's own TC_DATA, P203 follow-up, 22 December 2026; guide, thin-clients).
  **The menu finds TC_DATA by the partition's own ID** (`search --fs-uuid`, `live-media=/dev/disk/by-uuid/...`, `tc_data=` for the system's
  helpers), never by its label: a thin-client stick plugged into the PC has a partition labelled TC_DATA too, and the
  menu once took the stick's and stopped with "file /live/vmlinuz not found" (owner, 10 December 2026). On a desktop
  (`tc_route=desktop`) the system never uses a plugged-in stick's TC_VAULT or TC_DATA. **Two slots, as on the stick**
  (owner, 10 December 2026): slot A is `\live`, slot B `\live-b`, the state is `TC_DATA\grubenv` (the same
  `slot`, `trial`, `tries`, `version_a`, `version_b` as the stick's), so **a desktop takes the same signed updates as
  the sticks** (`thinclient-stick update` writes the idle slot's folder and nothing else on the partition), with the
  same fall-back after two failed starts. **Upgrading a PC set up before** (owner, 10 December 2026: "allow upgrading
  to the new image if it already has earlier efi image"): run the new bundle's `install.cmd`; on a PC already set up it
  writes the new system into the idle slot, replaces the boot files and the menu (now with the partition's ID), and
  makes the new version the trial; the vault, so the approval, the saved Wi-Fi and the settings are kept. A PC set up
  before the slots counts as slot A. Updates need room for two versions (about 1.5 GB of the default 2 GB). Setting:
  `--menu-seconds` (default 0, hidden until Space is held; 0 to 30; P249), how long the menu waits before the thin client starts. **A Linux PC**
  (owner, 7 December 2026): the bundle also carries `linux/install-thinclient.sh` and `linux/uninstall-thinclient.sh`
  (run as root from the bundle folder; `--dry-run` shows every step and changes nothing). They mirror the Windows
  scripts (the SHA256SUMS check and `--sums-sha256`, the staged record `/var/lib/thinclient/install.json`, the undo on
  failure, the entry first with `efibootmgr`, a boot-time service that keeps it first) with one difference: `TC_DATA`
  (ext4) is made **only in unallocated space**; no partition is ever shrunk or moved, so the person frees space first
  (GParted from a live stick). The menu's second entry starts the PC's own Linux. A PC running Debian itself is
  refused (its `EFI/debian/grub.cfg` is where our menu goes). Steps: the SOP, "A Linux PC". A stick made before the vault keeps its state on the data partition, as before. So a stick's node is **not ephemeral**: it keeps its
  name and address across restarts, and the administrator removes it from the control server when the stick is
  retired or lost (the admin desk, P196, or by hand).
- **The tag comes from the key**, never from the PC: the control server's policy decides what a `tag:thinclient`
  node may reach (only the servers' web ports) and who may reach it (only `tag:admin`).
- **The support screen needs the person's consent** (owner, 7 December 2026, replacing "the tag as the only gate";
  who connects and how was replaced on 26 December 2026 by "Get help" below: only our relay connects, for a view the
  ERP allowed; the consent, the view-only share, the banner, the log and the extension stay).
  `thinclient-vnc-gate` holds the support port on the node's private-network address only (a firewall rule, `nft`,
  table `thinclient_vnc`, also drops it on every interface but `tailscale0`). For each connection it names who asks
  (the connecting node and user, from the private network) and shows the person a prompt over the page: "Support
  wants to see your screen: Allow / Decline" (the button said "Accept" until the owner's word of 24 December 2026,
  P198). Declined, unanswered within `support.consent_timeout_seconds`, nobody
  at the screen, or a session already running: refused and closed. Accepted: wayvnc starts as the kiosk user on a
  private socket, **view-only** (`--disable-input`, owner, 21 December 2026: "only the screen is shared. remote admin
  can't operate or execute any commands in the remote session. thats the baseline": wayvnc binds no seat, keyboard,
  pointer or clipboard, so the viewer's keys, clicks and pasted text never reach the thin client, whatever viewer is
  used; the option is in wayvnc 0.9.1, Debian 13's), the connection is joined to it, and a red banner with **End now** shows until the person ends it,
  the administrator disconnects or `support.max_session_minutes` pass. **No VNC password:** the person is the lock;
  ~~the tag and the private network stay the outer gates~~ (replaced by the owner's list below, P198, 25 December
  2026). Every request and answer is logged (who, device, time,
  answer): the journal and `support-log.jsonl` on the stick's or desktop's `TC_DATA` partition (in memory on a
  network-booted PC). The prompt is our own browser extension (`/usr/share/thinclient/consent-extension`, a fixed
  identity, loaded from the image; `BlockExternalExtensions` refuses extensions placed by other programs); it reaches the gate only through Chromium's native messaging
  (`thinclient-consent-host`, allowed for that extension only) and a socket only the kiosk user's group opens, and its
  buttons count only for a real click (`isTrusted`), so a web page can neither see nor press them. The same extension
  closes a second ordinary window opened from the keyboard (Ctrl+N: a "normal" window no page opened; P194,
  11 December 2026); the Desk's own pop-up windows and links stay. It needs no further permission.
- ~~**Who may view: the owner's list in the ERP**~~ (P198, 25 December 2026; the gate asked the ERP's
  `support_viewers.may_view` about each direct viewer). Replaced on 26 December 2026 by "Get help", below: the thin
  client no longer asks `may_view`, and no viewer's own device connects. History: the guide, section 32.
- **Get help: a helper sees the person's screen inside their own Desk** (P198, P347; owner, 26 December 2026;
  `integrations/desktop-client/CONTRACT.md` section 17; replaces the owner's list, `may_view` and every direct viewer:
  administrators' devices no longer reach the support port). View only, private network only. The person asks in the
  Desk, a helper (a manager above them, or an administrator) takes it in the ERP, and the person's Desk hands the view's
  id to the gate over the consent channel (`support-open`). The gate believes no page: it asks the ERP itself
  (`erpnext_drive_integrations.support_help.device_api.view`, signed with this start's session key over
  `tc-support-view-v1`, the site, the machine key, the node name and the view; no key, no view), then the consent
  extension asks the person with the ERP's helper name, and the gate sends `answer` (`allow`, `decline`, `no_answer` or
  `ended:<reason>`, seven signed lines under `tc-support-answer-v1` with the ERP's one-time challenge). Only after the
  ERP took `allow` does it accept a connection on port 5900, and only from the node the private network names as the
  ERP's `relay` (`tailscale whois`, `Node.Name`) that is also tagged `tag:support-relay`, with the
  first line `support-v1 <view> <attempt>`, the attempt the same as the ERP's `attempt` (1 to 9999) when the person
  was asked; exactly one connection per attempt, counted once its first line is right (owner, 27 December 2026: the
  counter replaces the one-time secret and its `secret_sha256`).
  The picture goes through an RFB proxy (`tcrfb.py`): keys, pointer and clipboard dropped, Raw pictures only, an
  unknown message ends the view, and the Desk's grey boxes (`cover`, answered `cover-ok` once no picture without them
  can leave) painted in. A view starts covered; another window, the locked screen or a window put away covers it all
  (sway's IPC socket, `tccover.py`). `view` is asked every 20 seconds: `allowed: false` ends the view at once, no usable
  answer ends it 50 seconds after the last yes; it ends at the earlier of the ERP's `seconds` (time left) and 60
  minutes. Exact forms: the view's id is 32 lower-case hex, the challenge 64, the attempt 1 to 9999; RFB 3.8, security None.
  What is covered goes to the relay as an RFB `ServerCutText` (`support-covered-v1 all|part|none`) before the first
  picture it is about. After `no_answer` the helper may ask again with the same id, and the person is asked anew. No picture and no page name is logged. The gate's
  consent-channel messages are listed in its docstring and in the guide, section 34.
- **The signed settings file** (owner, 7 December 2026): the image holds only `settings.url` and the key that signs
  it. `thinclient-settings once` (before the kiosk and the private network) applies the last good copy and fetches;
  `thinclient-settings-watch` fetches again every `settings_interval_minutes` (5), and at once when the server's
  signed nudge (LS_broadcast, on LocalSend's UDP port of the private network; P374) touches
  `/run/thinclient/settings-nudge`; once a nudge has been heard since the start, every `settings_safety_minutes` (60). A nudge carries no settings: the file it makes the PC fetch is checked as always. A file is applied only when gpgv accepts
  its signature, every setting passes the same checks as here (`rootfs/usr/local/lib/thinclient/tcsettings.py`), and
  its `serial` is not lower than the one in force; only the services whose files changed are restarted (a new Desk
  address restarts the kiosk). The last good copy (file and signature, checked again when read) is kept on `TC_DATA`,
  so a missing or bad file never locks a branch out. Made and signed from the profile by `sign_settings.py`. The
  per-device network key is never in the file or the image. The file and its signature are each at most 2 MB (P374,
  26 December 2026; 256 KB before), at every fetch and at the enrolment.
- **Never-allowed hosts** (P374, owner, 26 December 2026; CONTRACT section 16): the image carries
  `/usr/share/thinclient/web-never.json`, copied at the build from `erpnext_drive_integrations/thinclient_sessions/web_never.json`
  (the ERP writes it), `{"version": 1, "hosts": {"mail": [], "transfer": [], "storage": [], "social": []}}`. An entry
  covers the host and everything below it and wins over every listed site: it is added to the Web browser's
  `URLBlocklist`, taken out of every site's hosts, a site whose own address is under one is not offered, and the Web
  extension refuses it too (`sites.json` `never`). A missing file, a file whose four lists are all empty, or a file in
  another form stops the build (`thinclient.py render`, `build_in_container.sh`, which mounts the file as
  `TC_WEB_NEVER`), so no image goes out without the list. Only a test build may go on with empty lists, with
  `TC_WEB_NEVER_ALLOW_EMPTY=1`: a loud warning, and `"web_never_empty": true` in the image's `/etc/thinclient/build.json`.
- The DNS of the private network is not taken (`--accept-dns=false`), nor its routes: the browser keeps using the
  office network for the Desk.

## The Web app (P219, owner, 10 and 11 December 2026)

A second, separate browser for a short list of outside sites (the government portals and, once approved, their
payment pages), opened from the Desk bar's "Web" button. The Desk side (the button, the sign-out notice, Drive's
"Use in the web browser") is in the Desk app; this is the thin-client side. It is **off** while `web.sites` is empty
(and on an image built before P219, with cage): the Desk then shows no "Web" button and the screen is the Desk alone.
Digital signature (DSC) filing stays on a normal PC: a USB token and its signer program cannot work on a thin client,
which files with Aadhaar OTP or EVC (owner, 11 December 2026). Files reach a thin client through Drive, never from an
SMB share or the office network.

```
 Desk page (kiosk browser, user kiosk) --fetch + token--> 127.0.0.1:8768 thinclient-web-helper (user kiosk)
                                                                |  unix socket /run/thinclient/web-ctl.sock
                                                                v  (kiosk and root only: peer credentials)
                                       thinclient-web-ctl (root): the session in memory, the files, the firewall rule,
                                       the Web browser's unit, the idle time, the wipe; windows through tcwindow
                                                                |  systemctl start / stop
                                                                v
                                       thinclient-web.service (user tcweb, sandboxed): Chromium --app, its own
                                       policy folder, the handover folder as ~/Files, the internet only, its own
                                       Wayland socket with a security context

 sway (user kiosk): one workspace "desk": the kiosk browser fills it (an app window when there are sites); the Web
 browser floats above it under the Desk bar, or waits in sway's scratchpad (P231); thinclient-web-ctl shows and hides
 it over sway's IPC socket (/run/thinclient-sway/ipc.sock); swayidle -> thinclient-web-ctl seat idle / active
```

- **The Desk's calls** (`thinclient-web-helper`, 127.0.0.1:8768, JSON): `GET /web/status` (with `shown`),
  `POST /web/show` (`{"site": id, "top": px}`, both optional; `top` is the Desk bar's height in screen pixels, a whole
  number from 24 to 400), `POST /web/top` (`{"top": px}` only: the same height without a show, clamped to 24-400,
  29 December 2026), `POST /web/hide` (the window hidden, its pages kept), `POST /web/handover?name=` (the bytes, at most 100 MB), `GET /web/downloads`,
  `GET /web/downloads/<id>`, `POST /web/downloads/<id>/saved`, `POST /web/delete-unsaved`, `POST /web/end`. Errors
  are `{"error", "message"}` with the codes `not-allowed` (403), `not-available` (409), `unknown-site`, `no-such-file`,
  `unknown` (404), `bad-name`, `bad-request` (400), `too-large` (413), `no-room` (507), `not-running` (503) and
  `failed` (500). A request is answered only when it came to `127.0.0.1:8768` (the Host header too), from the
  Desk's own origin, from a socket of the kiosk user (looked up in `/proc/net/tcp`) and with the header
  `X-Thinclient-Web-Token`.
- **The token** is made at every kiosk start (`thinclient-web-ctl kiosk-start`, `/run/thinclient/web-token`, readable by
  the kiosk user only). The kiosk's own extension (the consent extension) asks its native helper for it and gives it
  to the Desk's page only (the origin of the page, as the browser reports it, must be the Desk's); a small script in
  the page's own world sets `window.thinclientWebToken` and fires the event `thinclient-web-token`.
- **The Desk's start address** carries `thinclient=1` (the kiosk launcher and the extension's way back to the Desk),
  so the Desk shows its "Web" button on thin clients only. The Wi-Fi and approval pages do not.
- **The session** is a folder in memory (`/run/thinclient-web/session`, its own tmpfs of `web.memory_max_mb`) with the
  profile and a second tmpfs of `web.handover_mb` for the files. The kiosk user never touches it; every read and write
  goes through `thinclient-web-ctl`, which opens names inside the folder only and never through a link, never
  overwrites ("name (2).pdf"), and lists a download only when it is finished (not `.crdownload`, unchanged for two
  seconds). Saved downloads stay until the wipe.
- **The end:** there is no Close (P231; owner, 12 December 2026). When the Web browser ends by itself (its last window
  closed), the session is wiped as soon as every download is saved (the Desk saves them) or the person chooses at
  sign-out. The Desk's sign-out
  (`/web/end`), idle (`web.idle_minutes` without input in the Web window, then `web.save_seconds` for the Desk to
  save) and every kiosk start (a browser restart without the sign-out button: unsaved downloads are deleted) wipe
  everything: the browser's whole control group, any process of `tcweb`, both memory folders.
- **The Web browser** (`thinclient-web.service`, user `tcweb`, started by the root service only) sees its own policy
  folder (`/etc/thinclient-web/policy` in place of the kiosk's): the sites' hosts only, `chrome://` and `file://`
  blocked except our tiles page and our extension's tab strip (P257), no developer tools, no printing, PDFs downloaded, downloads into `~/Files`, nothing
  kept. Its sandbox hides the home folders, other users' runtime folders, the printers, the settings, the support
  socket and the stick's data, and gives it a hosts file without the office's names. Its firewall rule (nftables,
  `table inet thinclient_web`, for the user `tcweb` only) allows name lookups through the local resolver and the
  outside world on `web.ports`, and refuses this machine, the office networks and the private network; the unit's
  `IPAddressDeny` is a second layer.
- **Tabs** (P257; owner, 15 December 2026, replacing "one window, the Desk's menu switches sites"): the Web browser's
  first window is our **tab strip** (`tabs.html` in the extension; started with
  `--app=chrome-extension://<extension id>/tabs.html`): a row like the Desk bar with the tiles' grid icon (no word since
  15 December 2026; its name "Sites" stays as the tooltip and for screen readers) and one tab per open
  site (its icon or first letter, its name, and an × that closes it; a middle click closes it too), and below the row
  the sites' tiles. Each open site is an app window of its own (`chromium --app=<site address>`, opened by
  `thinclient-web-ctl`), so switching tabs never reloads a page: the site in front is shown under the row, the others
  wait in sway's scratchpad with their pages, as the whole Web app does while another Desk app is in front. A tile, or
  the Desk's menu, on a site that is open brings its tab to the front; on one that is not, adds its tab. The strip
  tells `tcwindow` what to show through its window title, `tcweb-tabs ACTIVE HEIGHT OPEN` (the site in front or `-`,
  the row's height in screen pixels, and `SITE:SEQ`, the last request to open a site); `tcwindow` believes that title
  only from the strip's own window, known by its app id (made by Chromium from the extension's address, which a site
  cannot have). Nothing changes on the Desk: its menu still lists the sites, and `POST /web/show` `{"site"}` brings a
  site's tab to the front.
- **Our Web extension** (`/usr/share/thinclient/web-extension`, the only one its policy allows) keeps the windows: the
  strip, one app window per open site, and one second window a site may open (a payment or sign-in page) only to an
  allowed address, which belongs to that site's tab; Ctrl+N, Ctrl+T, a third window or one to another site is closed;
  a plain tab from outside with a site's address is closed and becomes a request to open that site's tab; a blocked
  page goes back (or to the site's own address). Closing the strip (Ctrl+W in it) closes every window, so the Web
  browser ends as when its last window closes. Which window is which site, the site in front and the last request are
  kept in the extension's session storage (in memory), which the strip draws itself from.
- **A + tab and "Ask admin to allow"** (owner, 27 December 2026: "yes, build the + tab and ask admin button"; changes
  "no address bar"): a + at the end of the strip's row opens a tab `+N` with a box for an address ("Type or paste a
  website address"); an allowed address opens as that tab's own app window (the strip's title's seventh word
  `SEQ:+N:URL`, `thinclient-web-ctl` `open_address`). A refused address, typed there or reached by a link inside an
  allowed site (the top frame), shows our page (`blocked.html`, `blocked.js`) in that tab in place of Chromium's error
  page (since then a tab that showed a page no longer goes back): the full address, a reason, "Ask admin to allow". The
  ask goes from the extension to `thinclient-web-bt-host` (`asks.json`), `thinclient-web-ctl` sends it to the ERP with
  the Work session's ticket (`web_sites_api.ask_from_pc`) and writes the answer to `answers.json` (`tcask.py`). Our log
  holds the host only. Words that are not an address open DuckDuckGo's light results page in that tab while it is on
  the list (owner, 27 December 2026: "lets go with 'a'"); our own names, IP and mail addresses and other schemes are
  never sent to it (sites.json `own`). The texts and the whole flow: guide [Thin clients](../../docs/guides/thin-clients.md), section
  23d.
- **The window side** is behind one small interface, `tcwindow.py` (`show_desk`, `show_web(top)`, `web_running`,
  `web_shown`, `web_focused`, `users`, `sandbox_socket`, `watch`); the image names its compositor in
  `/etc/thinclient/build.json`. With **sway** (owner, 11 December 2026; labwc was the alternative; P231, owner,
  12 December 2026: the Web window below the Desk bar, no bar of its own): "Web" brings the Web windows out of the
  scratchpad, floating, at x 0, y the Desk bar's height (the Desk's report in screen pixels, divided by sway's output
  scale; 44 until it reports, clamped to 24 to 400), the screen's width and the rest of its height, with the keyboard;
  another app sends them to the scratchpad, over sway's IPC socket, as root. sway never draws a window over a
  full-screen one, and a kiosk window out of full screen shows Chromium's tabs and address bar, so with sites the
  kiosk launcher starts the Desk as an app window (`--app`, from `/etc/thinclient/desk-window`; the kiosk flags are
  unchanged), which the watch keeps out of full screen; any other kiosk window beside it is made full screen (no
  browser bars). Every new window is placed by the user its program runs as (sway reads the process from the
  socket, so a program cannot pretend): the Web user's float under the Desk bar and are never full screen (the
  policy's `FullscreenAllowed: false` too), the kiosk's stay on the Desk, anything else is closed. A support request brings
  the Desk to the front first (`thinclient-vnc-gate`), so the consent prompt is seen. With cage (older images) the Web
  app is unavailable. With the tab strip (P257) the same interface also follows the strip (`activate`, `expect`,
  `is_open`, `reset_tabs`, `on_open`): the strip floats at the Desk bar's height, its row high while a site is in front
  (all of the area on **Sites**), the site in front at the bar's height plus the row, every other site's windows in the
  scratchpad; a new Web window belongs to the site `thinclient-web-ctl` just opened, or to the site whose window has
  the same app id (a site's second window), or else to the site in front; a click on the strip while a site is in
  front leaves the keyboard with the site. Without a strip window every Web window is placed as before P257. sway's
  `floating_minimum_size 75 x 20` lets the strip be its row high.
- **Nothing beside the Desk; links to the Desk go to the Desk; tab keys; the window log** (P276; owner, 16 December
  2026, after photos of the Desk bar on the left half of the screen and an ordinary browser window with the Desk's
  Drive on the right). The cause: Chromium opens a page's link to a new window from the Desk's app window as an
  ordinary browser window; the watch made it full screen, sway ended that full screen when the Web window got the
  keyboard, and the window fell back to sway's default: tiled beside the Desk. Now:
  - a kiosk window other than the Desk floats under the Desk bar (the screen's width) before it is made full screen,
    and goes back there when its full screen ends; after every window event (`new`, `fullscreen_mode`, `floating`,
    `move`) and when the watch connects, any window tiled beside the Desk is placed again
    (`tcwindow.Sway.keep_desk_alone`: a Web window as the Web app is, a kiosk window under the bar, anything else
    closed), so the Desk is the only tiled window and the Desk bar keeps its full width;
  - the kiosk's extension loads an address of the Desk that opened in an ordinary new window (the Desk page itself, or
    a page of the business system under `/desk/` or `/insights`) in the Desk's own window, through the Desk's deep
    links with `?thinclient=1` (so the Desk loads again and opens that place), and closes the window; pop-ups (print
    view, sign-in) and other addresses keep their windows; **since P198** (owner, 25 December 2026, "one window, no
    reload") a page of the business system, and a link to the Desk's own address (with its query and fragment),
    goes to a Desk that announced `"open-link"` as a message
    (`desk-link.js`) and opens there without a reload; the reload through the deep link stays as the fallback (the
    Desk answers `ok: false`, does not answer within 2 seconds, or does not announce it); a link in an ordinary new window to
    another of our own sites (`desk.json` `own_hosts`: the Desk's host and `allowed_hosts`, each with subdomains, and
    `media.hosts`; CONTRACT section 10) goes as `open-link` with `site` (its exact origin); an answered `ok: false`
    closes the window without a reload, no answer leaves it as before;
  - **a page the thin client may not open** (P198; replaces sending every refused tab to the Desk's address): a
    refusal (`net::ERR_BLOCKED_BY_ADMINISTRATOR`) of the top frame of a window or tab the Desk opened closes it when
    it never showed an allowed page (`webNavigation.onCommitted` in the top frame), and otherwise goes back (three
    times a minute, then it closes); the Desk's own window (the kiosk's first ordinary or app window, and its first
    tab) never closes and goes back to the Desk's address as before; a refused frame inside a page closes nothing. The
    Web extension does the same for a site's tab (closed with its site) and its second window (back when it showed a
    page, else closed without a text). The Desk is told `{source: "thinclient", type: "blocked"}` when it announced
    `"blocked"` and shows "That page is not allowed on this thin client." (owner, 25 December 2026). The Web window
    hands the fixed path `/.thinclient/blocked` over like any Desk address (`SEQ:PATH` in the strip's title); the
    kiosk extension never loads it, closes its window and tells the Desk. Chromium's print preview is unchanged;
  - the Web browser's policy refuses the Desk's host (`URLBlocklist`, more specific than a site's domain); the Web
    extension hands such an address over through a fifth word of the strip's title, `SEQ:PATH` (base64url, at most 2000
    characters, once per SEQ); `thinclient-web-ctl` accepts only a path on the Desk's origin, hides the Web window and
    hands `origin + path` to the running kiosk browser (a second `chromium` as the kiosk user, without `--kiosk`), whose
    extension loads it in the Desk;
  - a site's second window that Chromium opened as an ordinary window (tabs, address bar) is moved into a window
    without them;
  - Ctrl+Tab / Ctrl+Shift+Tab (since 25 December 2026, P198; Ctrl+PageDown / Ctrl+PageUp from 20 December 2026,
    Alt+PageDown / Alt+PageUp, the extension's `commands`, before) are read by the Web extension's `keys.js`: the next /
    previous tab of the strip (the tiles, then the open sites, round); sway keeps no binding for them;
  - `thinclient-web-ctl` logs every new and closed window (`window: new desk browser window`, `window: new web app
    window of site tax (www.tax.example.org)`, ...), every window placed again and every address handed to the Desk
    (`link: ...`); the consent host logs the kiosk extension's moves as `thinclient-links`. Only who opened a window
    and a host: never a title, a path or a page's contents. The support report has them in "The Web app's windows and
    links (P276)".
- **The Web browser's Wayland socket** (`tcwayland.py`): `thinclient-web-ctl` makes `wayland-web` in the session folder
  (root, group `tcweb`) and registers it with sway's `wp_security_context_manager_v1`. sway then hides from the Web
  browser screen capture, fake keyboard and pointer input, the background clipboard (data-control), the list of other
  windows, layer-shell and shortcut inhibiting. Copy and paste with the keys works both ways. The socket accepts only
  while the session lives (the wipe closes it). Written against the Wayland wire protocol with Python's standard
  library, so no package is added for it.
- **Idle:** swayidle tells `thinclient-web-ctl` after 30 seconds without a key or the mouse anywhere (`seat idle 30`)
  and when someone is back; the idle time counts from the last input in the Web window.
- **The hidden Desk keeps its speed:** with sites, the kiosk browser runs with
  `--disable-backgrounding-occluded-windows --disable-renderer-backgrounding --disable-background-timer-throttling`,
  so the Desk saves the Web app's downloads within seconds while the Web window is in front.

## Keys (P198, the keys of 25 December 2026)

The same keys as the Windows client; the guide is `docs/guides/thin-clients.md`, section 18.12.6.

| Keys | On the thin client | Where |
|:--|:--|:--|
| Ctrl+\` (the key above Tab, by its place: `KeyboardEvent.code` "Backquote") | Switches the apps in rotation; in the Web window it hands over to the Desk (`to-desk`) | the Desk page; the Web extension's `keys.js` |
| Ctrl+Tab / Ctrl+Shift+Tab | The next / previous tab of the app in front; in the Web window, its tab strip (`step`) | the Desk page; `keys.js` |
| Ctrl+PageUp / Ctrl+PageDown, Alt+PageUp / Alt+PageDown | Not taken by us: left to the pages (the editor's sheets) | — |
| Alt+F4, Ctrl+N | Nothing | `sway/config`: `bindsym --to-code Mod1+F4 nop`, `bindsym --to-code Ctrl+n nop` |
| Alt+Tab, Win+L | Nothing: not set by us (no binding). The lock: Lock in the person's menu and the idle lock | — |
| F5, Ctrl+R | Reload the page in the Web window; nothing in the Desk window | the consent extension (Desk window) |

**Replaces** Ctrl+Tab between the apps (24 December 2026), Ctrl+PageUp / Ctrl+PageDown between the Web window's tabs
(20 December 2026), Win+L's lock binding (21 December 2026) and "Alt+F4 closes a blocked page's window" (P194,
11 December 2026): a blocked window now closes by itself.

## The Universal Client (P235, owner, 13 December 2026)

One image for every company: built with `"universal": true`, it holds our system and our update keys and nothing of
any company. Each device learns its company once, at its first start:

1. **The company's side.** Where the company signs its settings, `sign_settings.py` also writes `enrol.json` (the
   settings address, the public keyring that signs the settings with its spare, the private network's server, the
   update address, the name and the logo's SHA-256), signs it with the same key (`enrol.json.sig`, checked with the
   keyring before it is published) and prints the **enrolment code**. Both are published next to `settings.json`; the
   settings server serves them (`/thinclient/settings/enrol.json`). `enrolment.txt` and `enrol-qr.svg` are the sheet
   for the person setting up a PC; they are not served.
2. **The code** is 24 characters, shown as six groups of four: 23 from the SHA-256 of the company's settings keyring
   (Crockford base32, 115 bits) and a check character. It is not a secret. It proves which key the device is to
   trust; the key's signature proves the rest of the bundle. A typing mistake is caught by the check character before
   anything is fetched; a code of another company, a tampered bundle and a bundle signed by another key are refused.
3. **The device.** `thinclient-enrol start` runs at every start before the settings. It opens the vault
   (thinclient-tailnet's own step), reads the enrolment kept there and checks it again (code and signature), then
   writes the settings address and the company's key into the running system and the company's logo as the start
   screen's built-in one. Without an enrolment the start page opens the enrolment page (`thinclient-enrol serve`,
   127.0.0.1:8769): the server address and the code, typed, or read from a QR code by a USB camera (Chromium shows the
   camera; `ZXingReader` reads each frame). Once enrolled the settings follow at once, then the private network asks
   for an administrator's approval, as before. Before it asks the server, the page checks that the PC has a network
   (P248, `tcnet`): without one it says "No network. Connect a network cable, or choose a Wi-Fi network" with a button
   to the Wi-Fi page when the PC has a Wi-Fi card it can use, names a USB Wi-Fi adapter without a working driver by its
   USB ID, or says the PC has no Wi-Fi card. `unreachable` is kept for a server that does not answer while the PC has
   a network.
4. **One company per device:** a device that holds an enrolment refuses another (`enrolled`); moving it to another
   company means erasing it (P233) and enrolling again. A new vault (a stick moved to another PC, a changed Secure Boot
   state) is empty, so that device enrols again too. Enrolling removes the earlier company's last settings copy from
   TC_DATA.
5. **Migration:** a device built for one company that updates to the Universal Client takes its company from the
   system it updated from (the other slot), once, at the first start of the new version: the settings address, the
   key and the built-in logo, when that system passes the check this device's own start makes before it starts a
   slot (`tc-verify-slot`): `verified` on a release stick (or a desktop installed from one), `verified` or
   `unverified` (no signed list) on any other stick or desktop; `refused` never (fix, 14 December 2026: the owner's
   PCs on the 12 December single-shot image had no signed list and were asked to enrol). It is never asked to enrol.
   When a company is found but not taken, the new version is not marked good while it shows the enrolment page, so
   it goes back to the version before unless it is enrolled there (`thinclient-stick good`).
6. **Where the enrolment is kept:** where the node's state is kept: in the vault (sealed to the PC); on a stick made
   before the vault, on TC_DATA; on a weak PC (P227), which keeps no vault, in memory only, so it enrols again at
   every start (it is approved at every start too).
7. **The trust split:** the system and its updates are checked against our keys built into the image, the same for
   every company; the settings against the company's key from the enrolment. The enrolment's private-network server
   and update address stand in only while the signed settings leave them empty.

8. **One code** (P235 follow-up; owner, 15 December 2026: "ONE code"). *Replaces the enrolment code and its QR code in
   step 3 for images from this update on.* The first-start page asks for the company server's address only (no code,
   no QR code, no list of companies). `thinclient-enrol` fetches `enrol.json` there (https), checks that it is signed
   by the key in it and that its private-network server is the address typed (`other-login-server` otherwise), keeps
   it in memory only (`/run/thinclient/enrol-pending.json`), writes that server as the one to join
   (`/etc/thinclient/tailnet.json`) and starts the node: the PC shows its **one approval code**
   (`thinclient-tailnet`, "This PC needs your company administrator's approval", with the address typed), and tells
   the ERP that it waits when the company's signed settings name a Desk (P234). Once the company's administrator
   approves it and the PC has joined that server's private network, `thinclient-enrol complete`
   (`thinclient-tailnet.service`, `ExecStartPost`) fetches the bundle again from the same server, checks that the key
   is the one seen before the approval (`key-changed` otherwise) and keeps it as the enrolment (source `approved`;
   its code is the keyring's fingerprint, as before): the company's key is pinned from then on and the settings
   follow. **Trust comes from the approval**: nothing is kept and no settings are used before it. A PC enrolled
   before (code, or migrated) keeps its company and key unchanged. No server change: the settings server serves
   `enrol.json` as before, and `sign_settings.py` still prints the code for sticks written from images that ask for
   it (20261214 and earlier, until they take this update).
9. **Reset this thin client** (P235 follow-up, 15 December 2026): a line of the start menu (since P296 our own menu,
   `thinclient-menu`: Space while the PC starts, then Enter on the one line; "Reset the installed thin client" from a
   stick), never the default. It runs `thinclient-install` with `tc_mode=reset` in that start (before P296 a
   systemd-boot line `tc-l0-reset` started the good slot so): `thinclient-reset` asks for RESET typed and leaves
   `reset-requested` on TC_DATA, and the PC restarts. At that start `thinclient-enrol start` (after the vault opens,
   before the node, the settings and the Wi-Fi) removes the enrolment and pinned key, the node state and its record,
   the kept settings and logo, the address hint and a single-use key, notes `company-reset` (the earlier system's
   company is never migrated again) and shows the first-start page. Kept: the slots, updates, our update keys, saved
   Wi-Fi networks, the vault and the support log.

The enrolment page's refusals (`tcenrol.REFUSALS`): `code-format`, `code-typo`, `server`, `unreachable`, `not-found`,
`not-settings-server` (the address redirects, for example to an ERP's sign-in page, or answers with a page), `too-large`, `bad-bundle`, `code-mismatch`, `bad-signature`, `bad-logo`, `enrolled`, `no-place`, `no-network` (P248), and since the one code `other-login-server` and `key-changed`
(`code-format`, `code-typo` and `code-mismatch` only on images that still ask for a code). The guide lists each
with what the person sees, and the SOP "Enrolling a company's thin clients" the steps.

## Work and Personal (P236, owner, 13 December 2026)

The start screen offers **Work** (the Desk, as before) and, when the company offers it on this thin client now,
**Personal**: a full Chromium for the person's own use (tabs, the address bar, windows, Chrome Web Store extensions,
their own Google sign-in), sealed from the company and kept in memory only. Both profiles are logged: one row per
session in the company's ERP with who, which thin client, which profile, the start, the end and how it ended. Never the
sites visited, page titles or anything typed. The guide is `docs/guides/thin-client-personal.md`; the ERP side is
`erpnext_drive_integrations/thinclient_sessions/`.

```
 start page --(Work | Personal)--> helper /choose --> the Desk's sign-in
                                                          |
     the Desk (signed in) --ticket from the ERP--> helper /session/begin --> thinclient-profile-ctl (root)
                                                                               |  start, beats, end --> the ERP
                       Work: the Desk as before                                |  (queued, sent again)
                       Personal: the Desk signs out at once; the personal browser starts
                                  (user tcpersonal, workspace "personal", one row: its tabs and the red "End")
```

- **The offer:** every minute and at every kiosk start, `thinclient-profile-ctl` asks the ERP (`offer`, no sign-in:
  only "offered or not" and "until when") and keeps `personal-offered.js` next to the start page while Personal is
  offered. Without it the start page goes straight to the Desk, as before; while the choice is on screen the page looks
  again every five seconds and goes on to the Desk when the sign is gone.
- **The choice:** the buttons open `http://127.0.0.1:8768/choose?profile=...` (the helper checks the Host and that the
  kiosk user asks), which notes the choice and sends the browser to the Desk. The Desk's sign-in follows either way.
- **The ticket:** the Desk, signed in as the person, asks the ERP for a ticket for the session id the thin client made
  (`/session/status`'s `next_id`) and hands it over (`/session/begin`). The ticket is the ERP's own signature over
  the session id, the person, the profile and the thin client; the thin client cannot read or change the person's
  sign-in through it.
- **The log:** `tcsession.py`. Events (start, a beat every 5 minutes, end with `sign-out`, `idle`, `restart`,
  `short-session`, `restricted-hours` or `unknown`) wait in a queue on TC_DATA (memory when there is none) until the ERP answers; a cut
  connection loses nothing, and sending one twice changes nothing (the session id). At the service's start, a session
  still open (the power went) is closed as `unknown` at its last beat. Kiosk restarts and shutdowns end open sessions
  as `restart`.
- **Personal:** the start event goes to the ERP before anything starts; its answer says the idle time, a planned end
  (`ends_at` with `end_reason` and `warn_seconds`: the start of restricted hours, or the end of a short session during
  them) and the extension lists; every beat's answer may move or remove it. Then: a tmpfs at `/run/thinclient-personal/session` (`personal.session_mb`)
  with the home folder (profile, extensions, downloads) and the policy folder; the firewall table `thinclient_personal`
  (`tcpersonal.firewall_rules`: lookups sent to the DNS filter; then only `personal.ports` to the internet; never
  this machine, the office networks, the private network or the company's own addresses, resolved at the start); the
  DNS filter (`thinclient-personal-dns`, the block list and the company's names answered "no such name", by suffix);
  the policy (`tcpersonal.policy`: the company's names blocked, `DnsOverHttpsMode` off, the person's own Google sign-in
  allowed, extensions from the Web Store, filtered by the ERP's lists); its own Wayland socket with a security context;
  the browser (`thinclient-personal.service`). sway shows it on the workspace `personal`, one row only: the browser's tab row with the red "End" over its right end
  (`tcpersonal-end`; items 177-177c, owner, 28 December 2026, replacing the "Personal" bar of 13 December 2026); the
  person sees "Guest". Our extension (`personal-extension`) keeps every new window a tab of the first.
- **The end:** "End" (on its press) or the last window closed (`sign-out`), no key or mouse for the ERP's
  `idle_minutes` (`idle`), restricted hours beginning, after End counts down from "End (5 min)"
  (`restricted-hours`), a short session during restricted hours ending, after a one-minute warning (`short-session`),
  the admin switching the site off or taking the person's role away (`sign-out`, at the next beat), every kiosk start and shutdown
  (`restart`). The wipe stops the browser and the DNS filter, kills every process of `tcpersonal`, unmounts and
  removes the folder; then the kiosk starts again on the start screen.
- **Work:** unchanged. With Personal offered, a Work sign-out brings the start screen back after a few seconds so the
  next person can choose; without it, the Desk's sign-in page stays as before.

| File | What it does |
|:--|:--|
| `rootfs/usr/local/sbin/thinclient-profile-ctl` (+ `thinclient-profile-ctl.service`, root) | The offer, the choice, the session log, the personal session and its wipe; `/run/thinclient/profile-ctl.sock` for the kiosk user and root |
| `rootfs/usr/local/lib/thinclient/tcsession.py` | The thin client's name, its time zone, the queue and the open sessions, the ERP's calls |
| `rootfs/usr/local/lib/thinclient/tcpersonal.py` | The firewall rule, the policy and flags, the block list's matching, the DNS packets |
| `rootfs/usr/local/sbin/thinclient-personal-dns` (+ `thinclient-personal-dns.service`) | The DNS filter (127.0.0.1:5353, its own user) |
| `rootfs/etc/systemd/system/thinclient-personal.service`, `rootfs/usr/local/bin/thinclient-personal-browser` | The sandbox (user `tcpersonal`, its home and policy from the session, no kiosk, Web, settings or printer files) |
| `rootfs/usr/local/lib/thinclient/tcpersonal-end`, `sway/config` (`exec`) | The red "End" over the browser's tab row, its own program (a layer surface on sway's top layer); "End (N min)" before a planned end |
| `rootfs/usr/share/thinclient/personal-extension/` | The personal browser's one window: a page's new window opens as a tab, linked to its opener; stray windows' tabs are moved into the first |
| `rootfs/usr/share/thinclient/pages/start.html` | Work or Guest |
| `rootfs/usr/share/thinclient/personal/start.html` | The personal browser's first page: the notice |
| `rootfs/usr/local/sbin/thinclient-web-helper` | `/choose`, `/session/status`, `/session/begin`, `/session/end` (P172: with the one note `other-computer`, the Work session was ended by the person's sign-in on another computer; `thinclient-profile-ctl` keeps it in `/run/thinclient/signin-note` until the next sign-in here, and `thinclient-browser` then opens the Desk with `signed_out=other-computer`, so the sign-in page shows the agreed line; guide `docs/guides/thin-clients.md`, section 25) |
| `rootfs/usr/local/lib/thinclient/tcwindow.py` | Personal windows on their workspace (no title row, never full screen; a window that is not a tab floats over the first) |

Refusals of `/session/begin` for Personal: `not-offered` (409), `busy` (409), `not-available` (409, an image without
sway), `no-answer` (503: the ERP did not take the start; Personal never opens without it), `not-allowed` (403),
`failed` (500), `bad-request` (400).

Extra policy files for the personal browser (a deployment's own CA, for example) go in
`/etc/thinclient-personal/policy.d/*.json`; they are copied into each session's policy folder.

## The monitor and the power-off when idle (P251, owner, 14 December 2026)

The owner: "let the thinclient switchoff the monitor and also power down if the wait is longer". Two signed settings,
`power.screen_off_minutes` (default 10) and `power.poweroff_minutes` (default 60), in minutes with no key, mouse or
touchpad input; 0 turns either off. The guide is `docs/guides/thin-clients.md` ("The monitor and the power-off").

- **Idle time:** sway's `swayidle` (already in the image for the Web app and Personal) tells `thinclient-profile-ctl`
  when the seat has had no input for 30 seconds and when it is used again; `thinclient-profile-ctl presence` answers
  whether someone is signed in and for how long the seat has been idle.
- **Monitor off:** `thinclient-power` (root, `thinclient-power.service`) turns every output off over sway's IPC socket
  (`output * power off`) once the idle time passes `screen_off_minutes`. The first input runs swayidle's resume hook,
  which turns the outputs on before anything else (`swaymsg "output * power on"`), so the screen is back at once and the
  page or the session is exactly as it was.
- **Power-off:** only when nobody is signed in: no Work or Personal session open in the session log (P236), and the
  Desk has not reported in since its last sign-out or the last kiosk start (the Desk asks for the session status at
  every load, and only a signed-in person gets the Desk page, so a Desk whose session ticket failed still counts as
  signed in). Never while `thinclient-stick` (update, boot files, install drive, good mark), `thinclient-install`,
  `thinclient-erase-install` or `thinclient-make-stick` runs. In the last 60 seconds the monitor comes on and sway's
  `power` bar shows over the page ("This PC turns off in N s — move the mouse to keep it on", `tcpower-bar`); input
  hides it. Just before `systemctl poweroff` the service asks again. When `thinclient-profile-ctl` does not answer,
  nothing happens: any doubt keeps the PC on.
- **Live:** `thinclient-settings` writes `/etc/thinclient/power.json` (group `power`, nothing restarted);
  `thinclient-power` reads it every two seconds.
- **Waking up again:** a powered-off thin client starts again with its power button (or the PC's own wake settings
  in its firmware); nothing on the thin client switches it on.

## The session lock (owner, 21 December 2026; screens agreed 22 December 2026)

The owner: "we didn't build a session lock. we need it and unlocking by the passkey again"; "setup win+L for locking /
also, make 15min as autolock interval / this is not changing our already setup screen off time and switch off timers";
"15min is too short. when we're planning a locked session, make it something bigger, say 1hr? if someone want it
desparately, they just can restart pc". The guide is `docs/guides/thin-clients.md` ("The session lock").

- **When:** Lock in the person's menu (`now`; Win+L, sway's binding to `thinclient-lock now`, from 21 to 25 December
  2026: since the keys of 25 December 2026, P198, Win+L does nothing), or `lock.idle_minutes` (15) without input, only
  while a Work or Personal session with a known user is open (`thinclient-profile-ctl status`). Nobody signed in:
  nothing locks. `web.idle_minutes` (60) without input, plus `web.save_seconds`, ends the session (log
  reason `idle`) and the kiosk starts again on the sign-in page. Screen off and power off are unchanged.
- **What it shows:** sway switches at once to the empty workspace `thinclient-lock` and the binding mode
  `thinclient-lock` (no binding acts), then `thinclient-lock` (root) starts the lock window: Chromium as the kiosk user
  with a new empty profile in `/run/thinclient-lock/session`, the kiosk's flags and policy, `--remote-debugging-pipe`,
  on `pages/lock.html` with the organization's logo, "Locked. <first name> is signed in." and **Unlock**; full screen
  on the Desk's monitor with the keyboard, put back in front at once if anything else gets it. The lock covers every
  monitor: one sway command (`lock_sway`, from sway's monitors, also at the session's idle end; `LOCK_SWAY` when
  they cannot be read) gives every monitor but the Desk's an empty workspace of the lock's own
  (`thinclient-lock-<monitor>`) and the Desk's monitor the lock's workspace; Personal's red End (`tcpersonal-end`)
  is ended and checked gone at the lock and again each round while locked
  (`System.end_away`), and sway's loop does not start it again while `/run/thinclient/locked` exists. The cover has a
  thread and a lock of its own (`cover_round`), so the lock's network calls never hold it up: at each of sway's
  output and workspace events and every `COVER_SECONDS` (0.25), every monitor that shows anything else is covered
  again (`cover_sway`, in the log once, after sway's answer; its command ends on the lock's workspace, so the lock
  window keeps the keyboard, also after a click on another covered monitor); one it could not cover is tried again
  every `COVER_SECONDS` only, and not while it is dark; one still uncovered after `UNCOVERED_SECONDS` (5) is switched off in sway
  (`output NAME power off`, again whenever sway reports it lit, as after input) until the unlock. The lock window is full
  screen on its own monitor (never `global`, which would block the lock's workspace commands). `thinclient-profile-ctl`
  refuses `personal-end` while locked (`locked`, 409), and other services cannot show a bar then. The unlock
  (`unlock_sway`) first stops the cover; the lock is let go only once sway takes the command, which is sent again each
  round, and after `UNLOCK_RETRY_SECONDS` (10) of refusals the session ends. It switches those monitors on, gives the Desk's monitor the Desk again
  and, for Personal, Personal's monitor Personal (sway's loop starts its End again within seconds).
  While `/run/thinclient/locked` exists, `tcwindow` leaves the lock window alone and drops focus, full-screen
  and workspace commands from every other service. The first name comes from the full name on the Desk's user button
  (the consent extension, Desk origin only, `tc-name` through `thinclient-consent-host`), else from the e-mail address.
- **Unlock:** the lock window opens the sign-in service's passkey page (found by following the Desk's own redirects
  without cookies: the flow the Desk's sign-in uses, `next=/api/v3/core/users/me/`); when it reaches "who am I",
  `thinclient-lock` takes the lock browser's cookies (`Storage.getCookies`, browser level) and asks the sign-in service
  itself who it is. Same person: the sign-in service's e-mail equals the session's user (the business system's user,
  made from that e-mail at sign-in), without regard to case, from the same sign-in account (its `pk`, noted at the
  session's first unlock), and never while an administrator acts as someone else (`original`). Then the lock window
  closes, its profile is deleted, and
  sway goes back to the default mode and the Desk's (or Personal's) workspace. Another person: "Only <first name> can
  unlock this screen. To use this PC now, restart it."; cancelled, failed or over `lock.unlock_seconds`: "Unlock did
  not work. The screen is still locked." The lock browser's cookies are cleared after every answer and every time the
  lock page shows again. It starts without extensions (`--load-extension` dropped, `--disable-extensions`). The lock
  browser never loads the Desk (a second business-system session of the person would end the first, `portal/sso.py`);
  any other page in it is closed. In the lock's sway mode Ctrl+W, Ctrl+Shift+W, Ctrl+F4, Ctrl+Q, Ctrl+Shift+Q and
  Alt+F4 are bound to `nop`, so the lock window cannot be closed from the keyboard.
- **Never unlocked by a failure:** the lock browser ending, its window missing for 3 s (or not there `WINDOW_WAIT`,
  90 s, after the start; 30 s until 30 December 2026; its browser is started once more after `RESTART_SECONDS`, 45 s,
  without its page), sway refusing the unlock for 10 s, the cover not finishing a round for `COVER_STALE_SECONDS`
  (30 s), or `thinclient-lock` starting and finding `/run/thinclient/locked` all end the session; meanwhile the empty
  workspace stays with no binding and the cover stays on (also at the idle end, at that start and after a refused
  unlock) until the kiosk has stopped (`systemctl stop`, then its unit read every `KIOSK_POLL_SECONDS` until it is inactive or
  failed or runs a new main process, because a kiosk restart planned by `thinclient-profile-ctl` can replace the stop
  job; at most `KIOSK_STOP_SECONDS` in all); then the kiosk starts again. Stopped means no process of the old kiosk is
  left (`System.kiosk_left`): its old main process is gone, or a zombie with at most one thread left (the same
  process, told by its start time in `/proc/<pid>/stat`, wherever it runs: `pam_systemd` may put it in a session
  scope; `stat` gives the first thread's state, and another can still hang in the kernel); when that process was not
  known, no sway of the kiosk user is left in `/proc` (same rule); and, for inactive or failed, the unit's cgroup
  (`systemctl show -p ControlGroup`, its `cgroup.procs`) is empty or gone. Then, before the cover goes off, what the
  ended session left in its logind scope (`/user.slice/user-<kiosk uid>.slice/session-<id>.scope`, read from the old
  main process before the stop; any other cgroup is left alone) is killed (`cgroup.kill`) and waited for, at most
  `SCOPE_KILL_SECONDS` (5): a hung browser of the ended session never lives on beside the next person. What is still
  there then is logged by name and the end goes on (no restart for it). When the old main process was not known, a
  running kiosk has ended only when every sway of the kiosk user started after this end began (`only_new_sways`:
  their start times against `/proc/uptime`). Each end forgets the last end's process, start time and scope first, and
  a profile service that does not answer (`CtlError`, or `OSError` such as its 60 s time limit) never keeps the kiosk
  from being stopped. Presence and status are asked with `PROFILE_ASK_SECONDS` (10) as their limit, as the lock's
  rounds (and so an unlock or the menu's Lock) wait on them; the session's end keeps tcweb's 60 s. `tcweb.Client.call`
  turns a timeout or a broken connection once connected into `tcweb.Unanswered`, a `CtlError` that is also an
  `OSError`, so every caller that catches either keeps its behaviour. A kiosk start that systemd refuses is logged and
  asked once more after `KIOSK_START_AGAIN_SECONDS` (2); refused twice, `end_session` says no (`end_failure`
  `not_started`): the report (`stuck` with `why` `not_started`, code `kiosk_not_started`), the last look (which starts
  it once more) and the restart. While the PC goes down (`System.going_down`: `systemctl is-system-running` says
  stopping) nothing is started or restarted: a refused kiosk start is not asked again, and `restart_pc` asks no restart
  but, after `RESTART_FORCE_SECONDS`, forces the power off (`poweroff --force`, then `--force --force`), as a restart
  only when systemd runs one (a `reboot.target` job): a Switch off never becomes a restart. When `list-jobs` fails or
  names neither (`unknown`): after the lock's own accepted restart it is a restart; otherwise it is asked once more
  after the wait, then the power goes off. Before each forced step, a write with no second copy is waited for, at most
  `WRITE_WAIT_SECONDS` (600) for the whole restart, looked at every `WRITE_LOOK_SECONDS` (5), the cover on. It counts
  when `tcpower.busy_reason` says `busy` or `kept-on` and `tcpower.no_second_copy` says yes: the ActiveState of
  `thinclient-stick-install.service` or `thinclient-install.service` is active, activating, deactivating or reloading
  (`systemctl show -p ActiveState`; a oneshot unit is "activating" while it works, when `is-active` says no), or a
  process runs `thinclient-install` or `thinclient-erase-install`, or `thinclient-stick` with `install` as its next
  argument (in the first six of its command line). `thinclient-stick` with any other word (an update into the idle
  slot, the boot files) is not waited for. Not known counts as a write.
  No answer in time
  (`tcweb.Unanswered`) is "not known", never "nobody": the Desk's
  `/session/status` answers 503 (asked again), LocalSend's round fails and keeps what it had, the update notice's
  restart says "No answer yet. The PC may still restart." (`not-answered`). Each step of the end (the picture, the
  lock browser, the
  settings, its thread) and of the restart (the report, the restart itself) is caught on its own and logged: a failure
  in one never leaves the PC covered without its end or its restart; with no thread for the end, the PC is reported
  and restarted at once. The kiosk unit keeps systemd's
  default stop timeouts, so systemd can mark it `failed` with processes still around after its final SIGKILL (about
  360 s in all; second reading, 1 January 2027): that is not an end. Not known counts as not ended. A kiosk still
  there after
  `KIOSK_STOP_SECONDS` is killed (`systemctl kill --signal=SIGKILL`; when that fails, its old main process) and waited
  for again, at most `KIOSK_KILL_SECONDS`; one that does not end even then, or a systemd that does not answer, keeps
  the cover on, and its end is still read every `KIOSK_POLL_SECONDS` for `lock.stuck_restart_seconds` (300): one that
  ends meanwhile ends the session as usual. After that the lock does nothing more but report it and restart the PC
  (owner, 1 January 2027: "yes, restart it by itself and report why"; before, the screens stayed covered until somebody
  switched the PC off): `System.report_stuck` says `stuck` to `thinclient-faults` (root only), which queues one
  `screen_frozen`, part `screen`, with the code `kiosk_not_ended`, writes and syncs the queue on TC_DATA and answers
  `1` (`0` when it is not kept; at most `STUCK_REPORT_SECONDS`, 10, are waited for); then one more look at the kiosk
  (`System.late_end`: ended by then, the session ends as usual, with no restart); then `System.restart_pc`
  (`systemctl --no-block reboot`; `systemctl reboot --force` when this service still runs `RESTART_FORCE_SECONDS`,
  180, later, or at once when the restart is refused; `systemctl reboot --force --force`, without systemd, when this
  service still runs `FORCE_AGAIN_SECONDS`, 60, after that, or at once when systemd does not take it). A failure in the
  session's end itself (a program that cannot start, say) goes the same way: report, the look, the restart. The cover
  stays on until the restart.
  `thinclient-profile-ctl` saying the session is no longer open ends the session too; when it does not answer, the
  screen stays locked. The unit has `OOMScoreAdjust=-900`; the lock browser is started through `choom -n 0`. The cover
  is this service's: when it ends while the screen is locked, systemd starts it again after about a second, and from
  that start every monitor is covered again and the session ends (a monitor switched on in that second is covered
  then).
- **While the lock page starts** (owner, 1 January 2027: "a"): right after the lock command `thinclient-lock` starts
  `lib/thinclient/tclock-wait` as the kiosk user (`System.start_picture`, through `choom -n 0`), a still picture on
  every monitor on sway's background layer (under every window; no keyboard, no input): the logo of `logo.js` (ours
  without it) and "Locked. One moment." (`tclock.TEXTS['waiting']`), laid out and coloured as the lock page. It is
  ended (`stop_picture`) once the lock window is there, when the session ends, at the unlock, and it ends by itself once
  `/run/thinclient/locked` is gone. Not at the session's idle end. Drawn with the standard library only (`tcmark`'s
  TrueType reader and fill; a small SVG and PNG reader); a logo it cannot draw is left out and the line shows alone:
  one with a style sheet or classes, numbers out of range, more than `POINTS_MOST` (200 000) points or groups deeper
  than `DEPTH_MOST` (32), or one whose drawing fails. It runs with the kiosk user's own groups only.
- **Desks:** each desk VM has its own kiosk, sway and `thinclient-lock`: each desk locks on its own.
- **Unlocking with the phone's code (P422, 1 January 2027):** with `phone_signin.unlock` on and the helper's
  `phone-offered` saying `unlock` and `listening`, the lock page shows "Initiate login on your phone" and "Show QR"
  (today's Unlock, for everybody), and a field with a bar while `phone-window` says a start is heard for place
  `locked`. The page puts the typed characters after its fragment (`k=`, with `location.replace`); `thinclient-lock`
  reads them over the browser-level pipe, gets the note from the helper (`phone-typed`, then `phone-result`), runs
  the sign-in service's `computer-unlock` flow itself in a cookie jar in memory made for this one run
  (`tclock.code_unlock`; the lock browser has no extension and its pipe cannot run a page's script), asks "who am I"
  with the login it got, and ends that login at once at the sign-in service (`default-invalidation-flow` in the same
  jar, also after an error or a time-out, tried twice when "who am I" still answers; the jar is emptied). It unlocks
  only for the same person (`tclock.same_person`), through `_unlock`; every doubt about who it is keeps it locked.
  When only the end of that login failed, the same person goes on all the same, with one log line. Then
  `phone-end unlocked`, and the desk opens only once the ERP accepted it (the helper's `phone-result` `told`
  `accepted`, asked at once and then once a second, the bar shown; contract draft 6, changes 15 and 16);
  `not_accepted`, or none within 35 s (`PHONE_ACCEPT_SECONDS`): still locked, "Not signed in. Start again on your
  phone.". Its requests
  take the lock browser's way: no proxy (`tclock.flow_opener`), the sign-in host by name through the hosts file, so
  through the sign-in gate (P193); its headers are in one place (`tclock.FLOW_HEADERS`, `FLOW_POST_HEADERS`,
  `FLOW_CSRF_HEADER`). F, N, the note and the jar are in no file, command line or log. It asks the helper on
  `thinclient-profile-ctl`'s socket (`phone-offered`, `phone-window`, `phone-typed`, `phone-result`, `phone-end`,
  `phone-qr`), so one `tcphone.Phone` holds every start of this desk. Replaces Decision 2's two digits.
- **Lock and Switch off in the person's menu (P198, 25 December 2026):** the Desk's page asks through the consent
  extension (the Desk's own origin only) and `thinclient-consent-host`. `{"type":"lock"}` is `thinclient-lock now`
  (answer `ok`, or `error` `not-signed-in`, `failed`). `{"type":"switch-off"}` goes to `thinclient-profile-ctl`
  (verb `switch-off`): refused with `not-signed-in`, `busy` (an update or install is being written), `kept-on` (the
  build VM is offered or runs), and in a desk VM with the host's `other-desk-signed-in`, `busy`, `kept-on` or `failed`;
  otherwise ok, the Desk runs its own sign-out, and the PC powers off once nobody has been signed in for 8 seconds
  (`tcpower.SwitchOff`). An answer not ready within 15 s is `failed` and arms nothing (the Desk gives up at 20 s; a
  yes that reaches the helper later is dropped again with `switch-off-cancel`). A desk asks its host over its own channel (`thinclient-desk`, socket
  `/run/thinclient/desk-power.sock`, root only; messages `signed_in`, `switch-off` `ask`/`go`); the host powers the PC
  off after that desk has stopped, only while no other desk has someone signed in. `tc-info` also gives
  `"can":["lock","switch-off","keys-1225","support"]` ("support": Get help, 26 December 2026). The guide: "Lock and Switch off in the person's menu on the Desk".

## Signing in with a code from the phone (P422, owner, 1 January 2027)

The person taps "Sign in on a computer" in the company phone app and gives the finger; the phone sends a random
8-byte number by Bluetooth LE (service data of the service number `7e070982-9b7f-415a-a6c6-ebe66a2a5956`); logged-out
PCs and desks that hear it, and the person's own locked desk, open a small field; the person types the two characters
the phone shows at the PC they mean, and that PC's browser is signed in. The passkey stays on the phone, so "Sign-in:
by the person's phone only" (2 December 2026) holds. The thin client's part has three pieces on one interface: the desk's
helper (`tcphone.Phone` in `thinclient-profile-ctl`: hearing the number, the dark-screen rule, the signed calls at the
ERP), the sign-in page's part (the consent extension) and the lock (`thinclient-lock`). Off by default:
`phone_signin.sign_in` and the ERP's `offered` must both say on.

- **Listening, several desks:** the host holds the PC's controller (P281) and, while no desk has borrowed it and a
  running desk asked for numbers within 30 s (`{"phone": "listen"}` every 10 s from `thinclient-desk`), scans itself
  (passive LE scan; the extended commands where the controller takes them, else the older ones) and reads the
  advertising reports of both forms (`tcphone.HostScan`, `tcbt.Share.listen`). Each number goes to those desks as
  `{"phone": {"n", "rssi"}}` (at most twice a second for one number). A listening host resets the controller before a
  desk borrows it; while a desk has it, the host hears nothing. The support report's Bluetooth line says "listening for
  phones", never a number.
- **Listening, one desk or a desk with its own stick:** beside the PC's `bluetoothd`, through the kernel's Bluetooth
  management socket (`tcphone.LocalListener`): an advertisement monitor keeps the adapter's passive scan on, and the
  "device found" reports come to every management socket, Chromium's searches included. Chosen because the image has
  no Python D-Bus library (a new package would go through "Choosing a tool"), and `bluetoothctl`'s text is not meant
  for a program. Whether it and Chromium's own QR search work at the same moment is still to be tried on a PC.
- **No working Bluetooth, no line:** `phone-offered` answers `listening` true only while listening really runs for
  that desk: our own listener with its socket open, its monitor in and the adapter powered; or the host's word that it
  scans (`{"phone": {"listening"}}` on every change and after each ask, `thinclient-desk` -> `phone-host`, kept 30 s).
  No adapter, the adapter gone or switched off, or a host that cannot scan: false, and the page shows today's sign-in
  with no line; when the radio comes back, so does the line. While one desk has borrowed the radio for a QR, the others
  are false for that time. With `wait` (the page's first ask, the lock's) and the way on, the answer also waits for
  listening to start, within the same 3 s (until 0.3 s before they end, `tcphone.ANSWER_MARGIN`).
- **Each number once, in memory only:** R = SHA-256(N) is remembered 15 minutes; N is kept only while its start is
  live. N is never logged, written to disk or sent to a server (only R goes to the ERP). Below the minimum signal a
  number is not taken at all.
- **Many numbers at once** (anyone in range can send made-up ones): a desk takes a new number only while fewer than 4
  `heard` questions run, fewer than 32 starts are kept and there is room for a new number: 20 at once, then room for
  one more every 3 s (`tcphone.ASKING_MOST`, `STARTS_MOST`, `NEW_BURST`, `NEW_EVERY`: room comes back steadily, so a
  real phone heard again is taken within seconds, during a flood too); the rest are dropped and not remembered. R is
  kept for 400 numbers at most. The host passes new numbers to its desks the same way, 20 at once and then one every
  second (`FORWARD_NEW_BURST`, `FORWARD_NEW_EVERY`: it also passes numbers its desks drop), and all numbers together,
  new and known, 20 at once and then 20 a second (`FORWARD_ALL_BURST`, `FORWARD_ALL_EVERY`: known numbers, each passed
  every 0.5 s, cannot fill the desks' channels). Fixed, no setting. An error while passing a number on closes the
  listener's socket (no line meanwhile) and it opens again after 5 seconds.
- **A dark screen has not heard the phone** (every monitor off, sway's outputs): it keeps the number and asks nothing.
  A touch of its mouse or keys (swayidle's resume, `thinclient-profile-ctl seat active`) while the number was heard at
  most 3 s ago asks the ERP then; so does hearing the number again once the screen is lit (the screen looked at once
  a second at most).
- **The calls** (`thinclient-profile-ctl`, root; `tcphone.Asker`): `offered` (GET, unsigned), `heard` (signed
  `tc-heard-v1`: the site, machine key, node name, R, `out` or `locked`), `typed` (signed `tc-typed-v1`: the site,
  machine key, node name, the newest start's secret, the characters, the browser's F; what openssl signs stays in
  memory, a memfd or else `/run/thinclient`, never beside the key) and `state` (the secret; `end` at the end), each over the private network, no cookie, the normal TLS check, 5 s at most (`offered` 3 s). A lost
  answer to `heard` or `typed` is asked once more with the same fields. A busy ERP (`not_available`, `limited`;
  contract draft 6, change 10; an HTTP 429 counts as `limited` and a 502 or 503 as `not_available`, `tcphone.HTTP_BUSY`:
  the ERP's own limit, or its proxy while it restarts) ends nothing: `heard` again every 2 s while the number is still heard, 15 s at most;
  `typed` again once a second within the code's seconds, 10 s at most; `state` again at the next round, the field
  staying open and not counted for the quiet. `state` once a second only while a field is
  open or a sign-in runs; a desk that waits calls nothing but `offered` (when the sign-in page or the lock opens, and
  every 10 minutes while it stands). How it ended is sent again once a second while the ERP gives no answer or is
  busy, until 30 s after it was first sent (`tcphone.END_SECONDS`); accepted only with the answer's
  `accepted: true`; `accepted: false`, an ok answer without it (an older server) or another refusal stops it at
  once, not accepted. `phone-result` then says `told` (telling, accepted, not_accepted) and `told_end`. Addresses, fields, signed lines and refusal codes checked against
  the ERP's `phone_signin.py` (1 January 2027).
- **Quiet in a busy office:** after 3 windows within 5 minutes that closed with nothing typed (the time over, or the
  phone stopped), the desk opens no window by itself for 5 minutes (`tcphone.QUIET_*`, fixed). A code typed at
  another PC does not count. Only meanwhile the line "Initiate login on your phone" is a button (same words, Tab and
  Enter reach it); a press ends the quiet (`phone-wake`). At all other times it is plain text, not focusable. The
  same on the lock (`q=1` in its page's address; a press puts `z=1` after the fragment, `tclock.woken_in`).
- **While the QR step runs** (`phone-qr` {on}, from the page's Show QR or the lock's today's unlock page), no field
  opens on that desk, numbers are not taken and our own listener closes, so Chromium's QR search has the radio. It is
  over with `phone-qr` {on: false}, after 5 minutes, or when the kiosk starts again.
- **The requests** (`thinclient-profile-ctl`; the consent helper passes them for our extension with each message's
  own fields only; the lock asks on the socket itself): `phone-offered` {wait} -> {sign_in, unlock, listening} or
  {unknown: true, listening: false}; `phone-window` -> {show, seconds_left, place, quiet}, asked once a second while a
  field may open; `phone-typed` {characters, browser} -> {result: note, note, number} | {result: wait} | {result: a refusal,
  busy or failed}; `phone-result` -> {state: none, waiting, note, ended or failed; note, number}; `phone-end` {end};
  `phone-qr` {on}; `phone-wake`. Root only, for `thinclient-desk`: `phone-listen`, `phone-number`, `phone-host`.
- The 15 seconds are not a setting (`tcphone.CODE_SECONDS`). `lock.phone_unlock` is retired; `phone_signin.unlock`
  is the switch for the lock.
- **The sign-in page** stays today's page. `phone-signin-main.js` (the page's world, loaded after `bluetooth-main.js`)
  holds the sign-in service's passkey call (authentik's `ak-stage-authenticator-validate` calls
  `navigator.credentials.get` as soon as it is drawn) until "Show QR" is pressed; `phone-signin.js` decides, only on
  our own sign-in host (`desk.json`'s `signin_hosts`), and waits at most 3 s for the helper's answer. It asks again
  every 5 s, so a radio that comes back brings the line back at the next passkey call; a QR question that runs is
  never taken away, and one held while the radio goes is let go at once. A question held longer than 5 minutes is
  not let go: the page loads anew and that load's step starts at once.
- **The flow:** only after both characters are typed, GET `/api/v3/flows/executor/computer-signin/` (F is the
  `initial_value` of the field `browser`), the characters and F to the helper (`phone-typed`, and after `wait`
  `phone-result` once a second), which answers the note and N, then POST `{component: "ak-stage-prompt", browser,
  note, number}`. `xak-flow-redirect`: on to the flow page's own `next` (the Desk's ordinary sign-in). A refusal: the
  page loads anew and says "Wrong code. Start again on your phone." or "Not signed in. Start again on your phone.".
  The page asks who is signed in in that browser (`/api/v3/core/users/me/`, 5 s at most; no answer by then counts
  as not known) just before the POST, and again after a time-out (20 s), an error or an unreadable answer: nobody
  before and somebody after: on to the Desk (`end` `signed_in`); anything else: the page itself ends that half login
  in the same browser (GET `/api/v3/flows/executor/default-invalidation-flow/`, as the lock ends its own; no
  `cookies` permission), then "Not signed in" and today's sign-in page anew. N and the note are in no address,
  history, log or console.
- **The background** (`background.js`) passes the requests above between those pages and `thinclient-consent-host`,
  for the top frame of our sign-in host's flow pages only, and gives the page only what it uses: {sign_in,
  listening}, {show, seconds_left, quiet} (the field for place `out` only), {note, number} | {wait} | {code}.
- **The lock:** see "Unlocking with the phone's code" in the session lock's section.
- **Texts:** "Initiate login on your phone" (the owner's), "Show QR", "Wrong code. Start again on your phone.",
  "Not signed in. Start again on your phone.", and a bar. Ours, on the owner's review list (owner, 1 January 2027:
  "skip checking texts with me. keep them short and relevant").
- Tests: `tests/test_thinclient_phone_signin.py` (the helper), `tests/test_thinclient_phone_signin_page.py` (the
  page's scripts, in Node with a fake page) and `tests/test_thinclient_phone_signin_lock.py` (the lock, with fakes).
  The guide: section "Signing in with a code from the phone" of `docs/guides/thin-clients.md`.

## The restart notice after an update (P258, owner, 15 December 2026)

The owner: "when a delta is installed, can we give a small popup asking them to reboot to get new updates?". The guide
is `docs/guides/thin-clients.md` ("The restart notice after an update").

- **The sign:** `thinclient-stick update` (a stick and an office desktop alike) writes
  `/run/thinclient/update-ready.json` (the version and the slot) once the new version is in the spare slot and marked
  for the next start. It is in memory: the restart clears it.
- **The notice:** the kiosk's extension asks `thinclient-profile-ctl` every 30 seconds, through its helper
  (`thinclient-consent-host`, verbs `update`, `update-later`, `update-restart`), and `update-notice.js` draws the notice
  in the bottom-left corner of the kiosk's top page, in a closed shadow root: no focus taken, a press on it keeps the
  focus where it was, only real clicks count.
- **Restart now:** on the Desk (the page has `#ph-signout`), the thin client is told to restart after a sign-out, then
  the notice presses the Desk's own sign-out, with its notices (Web downloads not saved yet, unsaved work). When the
  Desk tells the thin client the sign-out went ahead (`/session/end`) and nobody has been signed in for 8 seconds,
  `thinclient-profile-ctl` runs `systemctl reboot`. Without a Desk session it restarts at once. Refused (409) with
  `no-update`, `busy` (an update or install is being written) or `signed-in` (someone is signed in and the page has no
  sign-out). A restart asked for lapses after 5 minutes ("Stay signed in").
- **Later:** hidden for `update.remind_hours` (`/etc/thinclient/update-notice.json`, group `update`, nothing
  restarted). `THINCLIENT_UPDATE_REMIND_SECONDS` in `thinclient-profile-ctl`'s environment sets seconds instead, for a
  virtual PC's test only.

## The admins' SSH and tc-diag (P287, owner, 17 December 2026)

"You should be able to probe and see inside without waiting forever"; then "dont limit yourself. those are company
owned computers and we can do whatever is needed. internal policy is what should be the limit."

- **SSH, key only, private network only:** every image carries OpenSSH's server, started only by
  `thinclient-ssh.service` (Debian's own `ssh.service` and `ssh.socket` are masked) and only while the signed
  settings name an admin key (`admin.ssh_keys`, written to `/etc/thinclient/admin_authorized_keys`). It listens on the
  node's private-network address only, port 22, and an nftables rule (`inet thinclient_ssh`) drops port 22 on every
  other interface: the office network never reaches it. `sshd_config.d/thinclient.conf`: public keys only, no
  passwords or keyboard-interactive, `PermitRootLogin prohibit-password`, `AllowUsers root`, `LogLevel VERBOSE`. The
  host keys are each PC's own: made at its first start and kept in its vault, else made at each start (the image
  ships none). The private network's policy has `tag:admin -> tag:thinclient:22`.
- **Logged:** every session is in `thinclient-ssh`'s journal (the key's fingerprint, the source address and port, the
  time); the support report carries those lines.
- **tc-diag:** one command for the whole bundle, as root: `tc-diag` (all sections) or `tc-diag storage,windows`;
  `TC_DIAG_LINES=2000 tc-diag journal`. Sections: `hardware` (dmidecode's BIOS, system and board, without serials or
  UUIDs; processor, memory, start mode, Secure Boot, TPM), `report` (a fresh support report), `storage` (each disk
  controller with its PCI ID, class, driver and mode: AHCI, Intel RST in RAID mode (NVMe disks remapped behind it are
  hidden from Linux), Intel VMD with or without the `vmd` driver, NVMe, IDE; `lspci -nnk` of the storage controllers;
  the kernel's lines about disks), `disks` (`lsblk`, `blkid`), `boot` (`efibootmgr -v`), `journal` (our services and
  the SSH sessions; never iwd's), `windows` (on the PC's own disks, never a USB disk: each NTFS partition mounted
  read-only with `ntfs3` for `C:\ProgramData\ThinClient\install.json`, `install.json.damaged`,
  `install.json.removed-from-stick`, `install-log.txt`, `install-checks.txt`, `install-errors.log`; the EFI partition
  read-only for `EFI\thinclient-record\install.json`, `loader\loader.conf`, the loader entries and the EFI folders; a
  BitLocker partition is named, not read). It runs in a mount space of its own, so nothing it mounts is seen elsewhere.
- **From the admin's machine:** `ssh root@<the thin client's 100.x address> tc-diag > pc.txt`.
- **The Windows installer's own notes (P287):** `install-thinclient.ps1` keeps a transcript of what it showed
  (`install-log.txt`) and a note of what it found (`install-checks.txt`: the PC's model and firmware, each disk
  controller with its PCI ID, class and driver, the disks and their bus, Secure Boot, BitLocker, and how the setup
  ended), in `C:\ProgramData\ThinClient`. Nothing new on the screen. Every field of a note it reads is set through
  `Set-Field`, so a note without `version` no longer stops it.
- Guide: `docs/guides/thin-clients.md` (section 13); SOP: `docs/sop/thin-client-look-inside.md`.

## The build VM (P279, owner, 16 December 2026)

The owner: "i want the vm to run even in thinclient session ... this way the admin can make use of total fleet of
thinclients for build purposes when needed"; "anytime with low priority"; "lets drop WOL"; "you add this vm into image
we're pushing to night"; then "set switchon as default. admin is the only person using this anyway. setup strict
mechanism only admin can access it. also setup that if not under use, the vm will not hold the resources. all of it goes
to thinclient". The guide is `docs/guides/thin-clients.md` ("The build VM"). No screen text: everything goes to the
journal and the support report.

- **In every image:** QEMU for x86 (`qemu-system-x86`, without Recommends; P279 adds no screen, sound, USB redirection
  or SPICE module, and the build VM never opens a screen (`-display none`) even where P281's desks add
  `qemu-system-gui`), the users `tcbuild` (QEMU after its start) and `tcbuildproxy` (the connection proxy), and the units. Only
  `thinclient-buildvm-check.service` and `thinclient-buildvm-fetch.timer` are enabled.
- **The check** (at every start, before anyone signs in, and again whenever the signed `builds` or `admin` group
  changes): on for this thin client (`builds.enabled`, `builds.machines`, `builds.skip_machines`); never on a laptop
  (owner, 21 December 2026: the firmware's chassis type, `/sys/class/dmi/id/chassis_type`: 8, 9, 10, 11, 14, 30, 31
  or 32; a Lenovo V15 reports 10); never next to Windows (owner, 23 December 2026; from 21 to 23 December 2026 by the Windows installer's question, removed, guide, section 27); started from this PC's own disk, never a stick
  or a USB disk (P274's `tcown.own_disk`; then the disk's `removable` flag and its bus); `/dev/kvm`; QEMU; `TC_BUILD` on
  the same disk, at least `builds.disk_gb`; at least one admin key (`admin.ssh_keys`, P287); at least 1024 MB for the VM
  within the memory share; the VM's system on `TC_BUILD`. The first that fails is the reason
  (`/run/thinclient/buildvm/status.json`, root only; the journal; the report), and nothing listens.
- **`TC_BUILD` is made by the check** when everything else but the VM's system holds (an admin key and enough memory
  included: a PC nobody could use gives up no disk space) and the disk's largest free space (a GPT disk;
  P266's "Remove Windows" frees Windows' space; never next to Windows since 23 December 2026) holds
  `builds.disk_gb`: `sgdisk` adds one entry of exactly that size
  there (type 8300, name `TC_BUILD`), `partx --add` tells the running kernel of that one partition (the running
  system's own partitions are never re-read), then `mkfs.ext4 -L TC_BUILD`. No other partition is moved, resized or
  written; a partition that has any filesystem is never formatted. When the kernel cannot be told, it is found after the
  next restart.
- **The VM's own system is fetched once** (`thinclient-buildvm-fetch.service`, started by the check when only the
  system is missing, and daily by its timer for a newer one): `<update_url>/builder/latest.json` and `.sig`, checked by
  `gpgv` with the update keyring built into the image (the same key as the thin client's own updates), then
  `builder/<version>/vmlinuz`, `initrd.img` and `system.qcow2`, each by size and SHA-256, into `TC_BUILD/<version>/`,
  at the lowest priority and within `update_max_kbps`; a broken download continues where it stopped. Only then does
  `image.json` name the version. Older versions are deleted (the one a running VM uses stays until its next start).
  How the image is built and signed: `buildvm/` (`build_builder.sh`, `builder_manifest.py`, `builder-lock.json`).
- **Its own private-network machine** (optional): the admin makes a single-use `tag:builder` key on Headscale and hands
  it over P287's admin SSH, `ssh root@<thin client> thinclient-buildvm join < keyfile` (standard input only; refused as
  an argument). It is kept root-only on `TC_BUILD` (`join.json`) until the VM's next start, passed once through fw_cfg
  (`opt/in.unformat.builder/join`), and deleted from the thin client once QEMU runs. The VM joins as
  `builder-<6 hex>`, keeps its node state on its data disk and comes back by itself at every start;
  `tag:admin-builder` reaches `tag:builder:22`, a build VM reaches nothing. The key is never in the signed settings
  (every thin client fetches that file, over plain HTTP where allowed, and keys are never admin settings), never on a
  command line, never in the journal or the report. SOP: `docs/sop/private-network-devices.md`.
- **When every condition holds**, only a socket listens: port 2222, bound to the private-network interface
  (`BindToDevice=tailscale0`, and an input rule that drops the port on every other interface), enabled for this start
  only (`systemctl enable --runtime`), following `tailscale0`. The private network's rules
  (`integrations/headscale/policy.hujson`) let only `tag:admin-builder` reach `tag:thinclient:2222` (and the
  administrators, who reach every node).
- **A connection** starts `thinclient-buildvm-proxy@.service` (user `tcbuildproxy`), which needs
  `thinclient-buildvm.service`: the VM starts, the proxy logs the source address (never what passes), waits up to
  240 s for the VM's SSH banner and passes the connection through. `thinclient-buildvm run` decides once more, sets
  `CPUQuota` and `MemoryMax` on its own unit (`set-property --runtime`), loads the firewall rule, writes the admin's
  keys, its name and a pending join (root only), makes the VM's data disk the first time (`TC_BUILD/data.img`, sparse,
  `TC_BUILD` less 20 GB for two system versions, at least 10 GB) and becomes QEMU: KVM, `-cpu host`, the capped
  processors and memory, a balloon with free page reporting, direct kernel boot (`vmlinuz`, `initrd.img`,
  `root=/dev/vda rw console=ttyS0 panic=10`), two virtio disks (the system, replaced at each update; the data disk:
  `/home/build`, the SSH host key, the node state, the Android SDK), `TC_BUILD` mounted in the service's own mount
  namespace, QEMU's user network (outbound only) with the VM's SSH forwarded to `127.0.0.1:22220`, fw_cfg
  (`opt/in.unformat.builder/authorized_keys`, `hostname`, `join` while one is pending), its console to
  `/run/thinclient/buildvm/console.log` (root only), no screen, monitor, USB or shared folder, QMP on a root-only
  socket, the seccomp sandbox, `-run-with user=tcbuild`.
- **The firewall rule while it runs** (`inet thinclient_buildvm`): new connections to `22220` only from
  `tcbuildproxy` (the kiosk, the Web and personal browsers and every other user get a reset); the VM's own traffic
  (as `tcbuild`) to systemd-resolved's stub for names and then the outside world only: never this machine, the office
  networks or the private network.
- **Nothing held while idle:** `thinclient-buildvm-idle.timer` (started with the VM, stopped with it) checks every
  minute; no proxy connection and under 30 % of one thread since the last round for `builds.idle_stop_minutes`, and
  the VM is stopped: `system_powerdown` through QMP, up to 120 s, then ended. Its service, cgroup, memory and firewall
  rule are gone.
- **Memory follows sign-in** (owner, 21 December 2026): QEMU is given the night memory (the PC's memory less
  `builds.host_reserve_mb`, less 256 MB for QEMU); while someone is signed in the balloon holds it at
  `builds.memory_percent` and `MemoryMax` is that share. Every idle round (`tcbuildvm.memory_step`): nobody signed in
  (thinclient-profile-ctl's `presence`, as P251 asks it) and no desks running: `MemoryMax` up first, then the balloon
  lets the VM have the night memory. Someone signs in: a VM that is working (over 30 % of a thread) is stopped at once;
  otherwise the balloon takes it down, `MemoryMax` follows once it got there, and a VM that has not given it back within
  `builds.give_back_minutes` is stopped. With desks running, or when the sign-in state cannot be read, it keeps the day
  share. Never swap or zram (`MemorySwapMax=0` on the unit and at every change).
- **The person at the PC first:** `CPUWeight=idle`, nice 19, idle I/O class, `IOWeight=1`, no swap,
  `OOMScoreAdjust=1000`, and the service (and its download) in `tcbuildvm.slice` (shipped here): a top-level slice
  with the idle weight, so the VM is last against `system.slice` (the kiosk and the PC's services), `user.slice` and
  P281's `thinclient-host.slice` (the desks) alike. Its name has no dash: systemd nests `a-b.slice` under `a.slice`,
  where an idle weight would only count against its siblings. The idle power-off (P251) never happens on a PC that
  offers the build VM (owner, 21 December 2026: "suspend is set to off on systems with buildvm enabled. only screen
  off."): the check writes `/run/thinclient/buildvm-on` when every condition but the VM's system holds
  (`tcpower.BUILDVM_ON_FILE`), and the power-off also waits while the VM runs (`tcpower.BUSY_UNITS`); the monitor still
  goes off.
- **Inside the VM** (built by `buildvm/`): Debian 13, user `build` (no password, no sudo; root locked), SSH by key
  only for `build`, git, rootless Podman (with `docker` commands), Temurin JDK 17 (default) and 21, Gradle 9.9.4, and
  `builder-android-sdk`, which the admin runs once inside the VM to fetch Google's Android SDK (platform 37) after
  accepting Google's licences there: that SDK may not be passed on, so it is never in our image.
- **Direct connections to `builder-<6 hex>`** keep the VM up only while it works (over 30 % of one thread): the thin
  client counts only the connections through its port 2222. An admin who wants an idle session to hold the VM connects
  through port 2222.

## Calls in Chat over the private network only (P140, owner, 25 December 2026)

- **The private network:** thin clients reach the call server's UDP port 7882 on the ERP's node, by UDP and that port
  only (`integrations/headscale/policy.hujson`, the same line as the Windows client's); the internet relay is off.
- **Screen sharing in the Desk window only, from our own sites only:** `ScreenCaptureAllowed` false and
  `ScreenCaptureAllowedByOrigins` = the Desk's host and `media.hosts` (`tcsettings.chromium_policy`); the Web window
  keeps `ScreenCaptureAllowed` false.
- **A call rings before the first click** (owner, 1 January 2027: "yes, allow it for our own pages only, build"):
  `AutoplayAllowlist` = the same list; no `AutoplayAllowed`, so every other page waits for a click; the Web window has
  no such list.
- **Not in the image yet:** sharing the screen or a window on sway needs PipeWire, WirePlumber, `xdg-desktop-portal` and
  `xdg-desktop-portal-wlr`. Their Debian 13 packages have open advisories rated high or critical (checked 25 December
  2026), so they wait for the owner's decision; about 11 MB compressed when added (measured from Debian's packages).
  Details, and how sound is kept on ALSA when they come: [the guide](../../docs/guides/thin-clients.md), section 23b.

## Fault reports to the ERP (P198, owner, 28 December 2026)

- **What:** when something unusual happens (a frozen screen, a page that does not answer or is gone, a crashed program,
  graphics or helper, memory run out, a start or an update that did not come up, a sign-in that keeps failing, the
  network that keeps dropping, a message box left waiting), `thinclient-faults` (root) keeps a report and sends it to
  the ERP's one call without a sign-in, in the form both clients share
  ([fault reports](../../docs/guides/fault-logs.md), section 3). Nothing is shown on the PC.
- **What goes:** codes and numbers only, and the technical lines the ERP's own `tech.py` (here `tctech.py`) gives back;
  never a text, an address, a file name, a title or a person's name. From Personal only that it hung.
- **Signed** with the start's session key (`pc-fault-v1`, the site, the report's SHA-256), else with the Work
  session's ticket; kept on TC_DATA (`faults/reports.json`: 20 reports, 7 days) until the ERP has it.
- **Where it looks:** the journal of this start (the kernel, systemd, the kiosk's and the Web app's units), sway's IPC,
  the Desk's browser through the consent extension (`alive.js`, `background.js`: the net's one heartbeat, every 2 seconds), the Browser's
  website in front through its own extension (`alive.js` as the Desk's; its own `box.js`, the browser's events only,
  nothing in the website's world; its word through `thinclient-web-bt-host` into the Web browser's runtime folder, part
  `browser`), Personal's start and end from `thinclient-profile-ctl`, the default route,
  the start before (`faults/start.json`), the buttons of the pointer while a box has waited 5 minutes.
- **No setting:** the numbers are the shared contract's; the ERP's `cloud_features.fault_logs` turns reports off.
- Details, what is not covered and what is not tried yet: [the guide](../../docs/guides/thin-clients.md), "Fault
  reports to the ERP, the thin client's part". Written with AI assistance (Claude).

## LocalSend (P308, owner, 20 December 2026)

Files to and from ordinary [LocalSend](https://github.com/localsend/localsend) apps (Windows, macOS, Linux, Android,
iOS) on the office network and, through the private network, from anywhere (owner: "i think this is useful for sharing
files on lan with other non-TS users / they're on vpn so remote sharing also possible?"). Our own implementation of its
open protocol, version 2 (no LocalSend code is copied): `thinclient-localsend` (service) and `tclocalsend.py`.

- **While a person is signed in** (a Work session, from `thinclient-profile-ctl`), the thin client is `LS_<sign-in name
  up to "@">`: it announces itself by multicast (224.0.0.167:53317), answers LocalSend's HTTPS API on TCP 53317, and
  asks the private network's other thin clients (peers tagged `tag:thinclient`, and Windows clients, `tag:desktopclient`, P198, which are listed but never verified, in `tailscale status --json`) every 2 minutes,
  since multicast does not cross the private network. Nobody signed in, a Personal session, or both switches off:
  silent, refusing, port closed.
- **Receiving:** the Desk asks the person Accept or Decline (60 s); only then are the bytes taken, into memory only,
  and the Desk saves them in Drive, Personal, Downloads ("Saved to Drive → Downloads: <file>"). Too large, a
  type not allowed, declined, no answer or another transfer under way: the protocol's refusal.
- **Sending:** the Desk hands a file from Drive to `POST /localsend/send` on 127.0.0.1:8770 with a device from the
  list (or an address); the thin client checks the receiver's certificate against the fingerprint it announced.
- **Certificate:** this PC's own (RSA 2048, self-signed), made by openssl at its first start and kept in the vault
  (`/run/thinclient-vault/localsend`); without a vault, one for this start only.
- **Firewall:** the table `inet thinclient_localsend` accepts 53317 (TCP while receiving, UDP for discovery) on `en*`,
  `eth*`, `wl*` and `tailscale0` (`peers: organization`: `tailscale0` only) and drops it elsewhere; closed whenever
  nobody is signed in or the service is stopped (`ExecStopPost`).
- **Desks** (P326 with P281; owner, 21 December 2026: "i dont see v15 on my windows localsend. why?"): a desk is behind
  the PC on QEMU's user network, which carries no multicast and no incoming connections. So each desk's QEMU forwards
  one port of the PC (`host.localsend_port` + desk − 1; default 53318 and 53319) to the desk's own 53317 (`hostfwd`,
  `tchost.qemu_command`; `thinclient-host` writes the ports into `mode.json` as `localsend_ports`). The PC's own
  `thinclient-localsend` asks each desk through its port every 10 s (`GET /info`, which a desk answers only while
  someone is signed in there and its settings take files from the office network) and announces each desk that
  answers under the desk's own name and fingerprint, with that port; its firewall opens the port to `en*`, `eth*`,
  `wl*` only then (always to the PC itself, never from `tailscale0`), and opens UDP 53317 on the office network so it
  can answer other devices' announcements for the desks (a multicast reply, `announce: false`). The transfer is
  between the other device and the desk itself (TLS end to end; the desk sees the device's own address). A desk does
  not announce itself (`tc_desk=` on its kernel line). Between thin clients over the private network nothing changes:
  each desk is its own node there. Not covered by the tests: a real office network, Wi-Fi and real LocalSend apps.
- **Limits:** one incoming transfer at a time, 20 requests a minute per address, 16 office-network requests at once,
  at most 2 x `max_mb` waiting for the Desk, held files dropped after 10 minutes and at sign-out; root with only
  `CAP_NET_ADMIN` and `CAP_DAC_READ_SEARCH`, a read-only system, `MemoryMax=400M`.
- **The transfer record (P311; owner, 20 December 2026: "LS: server need to keep a track of who sent whom and
  what"):** every finished send and receive (time, the other device, the file's name, size and SHA-256, the result,
  the receiver's copy in Drive; never the file) is reported to the ERP with the Work session's ticket
  (`thinclient-profile-ctl`'s root-only `work-ticket`). Reports wait on TC_DATA (`localsend/reports.json`) while the
  ERP cannot be reached, at most 2000, for 30 days. Details in the guide's section 5.
- **The Desk's calls, the refusal codes and the types:** [the guide](../../docs/guides/thin-client-localsend.md).
- **Tests:** `tests/test_thinclient_localsend.py` (a thin client against a fake peer over HTTPS on one machine). Not
  covered by them: multicast on a real office network and real LocalSend apps; those are checked on the test site.

## Build, try and roll out

The steps, roles and what to do when a PC does not start are in the SOP,
[`docs/sop/thin-client-image.md`](../../docs/sop/thin-client-image.md). In short:

```
sudo integrations/thinclient/build_in_container.sh --profile PROFILE.json --out OUT [--cache CACHE [--rebuild-base]]
sudo integrations/thinclient/stick_in_container.sh --out OUT --version VERSION       # the stick image: the one download
sudo integrations/thinclient/qemu_stick_test.sh ...                                   # the stick in a virtual PC, Secure Boot on
```

With `--cache` (P303) the installed Debian system is made once per key (snapshot, packages, the package-only script
`customize-base.sh` and the pins it uses) and reused: each build copies it, runs `customize.sh` (our files, users,
services, keyrings, the start-up image) and packs it. The base is checked against its file manifest before every use
(`tcbase.py`), made again after 7 days or with `--rebuild-base`, and the build stops when `customize.sh` changes a
package. `stick_in_container.sh --bundle-only` writes only `install.tar` and `boot.tar`. The test tool, the tier
table and the quick check are in [`testing/`](testing/README.md); the guide's section 16 has the rules and the
measurements.

**Build once (P303, 19 December 2026).** A release is built once, with the production profile; the round tests those six files on a test stick that also loads the test add-on (`test_addon.py`), and the same six files, compared with the tested set and scanned (`release_scan.py`), are signed and released. There is no second, test-keyed build. The workflow is in the guide, `docs/guides/thin-clients.md` section 17.

The stick image carries the install bundle for office desktops on its TC_INSTALL drive (P218); there is no separate
desktop download any more. A new version reaches the sticks and the office desktops through their update address
(`update_url`, a signed `latest.json`, with `install.tar` for the sticks' install drives); a desktop set up before 10
December 2026 runs `install.cmd` from a current stick's TC_INSTALL drive once (it upgrades in place). Both keep the
previous version as the way back (the SOP).

## History: network boot

The first design (decided 2 December 2026) was a diskless PC that started from the office network: the router stayed
as it was, and a small boot server answered with proxy-DHCP and TFTP (dnsmasq), iPXE and an nginx that served the
system image. It was **built and tried out**: an image was built, booted in a virtual office network on the test VM
(legacy BIOS and UEFI, with printers and the browser), measured (see "Measurements") and a boot service ran for a
few days on the phone system's server. **It was retired on 7 December 2026.** The USB stick (decided 6 December) and
the desktop option (P195) are better ways in: they boot a PC with Secure Boot on, need no boot server, no router
setting and no office network, and keep working when the office network or the boot server is down. The decision log
keeps the reasons and the measurements ("Thin clients: network boot retired"). Nothing of the boot server stays in
this module; an old profile that still has `boot.server` and the other network-boot keys is accepted, and they are
ignored.

## Tests

- `tests/test_thinclient.py` (offline, in `python tools/run_unit_tests.py`): the profile's defaults and ranges, the
  rendered kiosk, browser policy, printers and build settings, that no network-boot file is rendered any more and an
  old profile with its keys still passes, and that no address or host other than reserved ones appears in the module
  or in what the defaults and the example render. The other `tests/test_thinclient_*.py` cover the stick, the Windows
  desktop option, Wi-Fi, downloads and the private-network node; `tests/test_thinclient_install.py` the stick's
  TC_INSTALL drive, its refresh after an update, the install mode and the desktop menu's settings (P218).
- `tests/test_thinclient_enrol.py` (P235): the code and its check character, the server address and the QR code,
  the bundle's checks, a typing mistake refused without a fetch, another company's code, a tampered bundle and a
  forged signature refused, a bundle changed where it is kept not used, settings signed by another company's key
  refused once enrolled, migration from a company-built system (and not from one that fails the slot check), the
  Universal image rendering no company, and the signing tool's bundle and code. One code (15 December 2026: `OneCode`, `FirstStart`,
  `OneCodeSigned`): the page asks for the address only; the PC joins only the server typed; nothing is kept or used
  before it has joined; the key is pinned after the approval and a key changed meanwhile is refused; a PC enrolled
  with a code keeps its company. The reset (`Reset`): the company goes and nothing else, the earlier system is never
  taken again, the menu lines and the RESET word.
- P248: `tests/test_thinclient_wifi.py` (`UsbWifi`: `usb-modeswitch` in every image with Wi-Fi; a USB adapter in its
  driver CD mode, and one whose Wi-Fi driver did not take it, named by its USB ID on the Wi-Fi page and in the support
  lines; a working adapter, a mouse, a Bluetooth dongle and an unknown device not named), `tests/test_thinclient_enrol.py`
  (`NoNetwork`: the enrolment page's "No network" texts, the Wi-Fi button only with a usable card, the server not asked
  without a network, `unreachable` kept with one) and `tests/test_thinclient_report.py` (the Wi-Fi adapters section).
- `tests/test_thinclient_personal.py` (P236): the settings and their ranges, the start page's choice shown only when
  offered, the helper's routes, the session log (queue, resend without duplicates, the end reasons, sessions left
  open), the personal session's start, idle, time window and wipe with a fake system, the firewall rule, the policy,
  the block list and the DNS filter.
- `tests/test_thinclient_delta.py` (P240): the piece index (round trip, shifted blocks found again, sizes, refused
  shapes), the signed list's `chunks` entry and the start-up check reading it, and the update: only missing pieces
  fetched and the unchanged kernel copied, a changed piece, a missing or tampered index and a server without ranges
  falling back to the full download, a cut continued the delta way, a tampered start cut back, the rate limit, the
  office desktop's slot folders, and the note `status` prints; the start-up image made with the kernel package's time.
- `tests/test_thinclient_touchpad.py` (P247): the touchpad settings' defaults and ranges, the signed file leaving them
  out at their defaults, sway's configuration line, the `swaymsg` commands (touchpads only, never mice) and the live
  apply when a new signed file changes them.
- `tests/test_thinclient_buildvm.py` (P279): the `builds` settings (defaults, ranges, keys, left out of the signed
  file at their defaults), the decision and its order, the shares and ceilings, the free space of a GPT, QEMU's command,
  the firewall rules, the idle stop, the power-off waiting, the report section, the private network's rule and the units.
- `qemu_stick_test.sh`: the built stick in a virtual PC with Secure Boot on (see the SOP).

## Measurements

First tried build, 2 December 2026, from the network-boot trial (QEMU with KVM on the test VM, 4 GB, 2 processors;
details in `docs/decisions.md`, "Thin clients: the first image"; the sizes and the memory line still hold for the stick):

| | Value |
|---|---|
| System image (`filesystem.squashfs`, xz) | 332 MB (1.07 GB unpacked) |
| Start-up image / kernel | 32 MB / 12 MB |
| Power-on to kiosk, legacy BIOS / UEFI | 38 s / 47 s (each with a 15 s clock wait that ran out in the test network) |
| Memory available two minutes after start | 2.9 to 3.0 GB of 3.9 GB (the image takes 317 MB) |
| With Bluetooth firmware for every common chip (`a7ac083`) | 355 MB system image (1.13 GB unpacked), 34 MB start-up image; kiosk 49 s (BIOS) / 46 s (UEFI) after power-on, 2.9 GB available |
| With graphics firmware and the media modules kept (`4dd57c2`) | 390 MB system image (1.26 GB unpacked), 38 MB start-up image; kiosk 46 s (BIOS) / 47 s (UEFI, virtio) after power-on |
| No graphics driver (firmware frame buffer only) | no kiosk: Debian's kernel has no `simpledrm`; the "show messages" entry shows "Found 0 GPUs" |
| Build time | about 7 to 11 minutes |

Later builds record theirs in the release record.

## Limits and risks

- **Someone at the keyboard** can start the PC from their own USB stick, change the stick's system or its start
  command, as on any PC. Secure Boot checks Debian's loader and kernel, not our system image (see "The USB stick");
  the thin client holds no data and no saved sign-in, and the protection is the passkey on the person's phone.
- **Fonts:** DejaVu and Liberation cover Latin, Greek, Cyrillic, Arabic and Hebrew; Chinese, Japanese, Korean and
  Indian scripts show as boxes unless a font is added through `extra_packages` (for example `fonts-noto-core`).
- **Bluetooth phone sign-in on Linux** works in Chromium with BlueZ but has mixed reports; to be measured on the
  trial PC with a USB Bluetooth adapter.

## What is not done yet

- P218 on real hardware: the install mode, the TC_INSTALL drive seen by Windows (read-only by attribute 60) and
  Linux, partition 6 added to a stick in use, and the menu's search with a real Windows. Tried in the virtual PC on 11
  December 2026 (install on a blank disk and next to a stand-in Windows, the refusals, remove, the menu with Secure
  Boot on).
- The Web app (P219): testing on the test VM's virtual PC (sway, the workspaces and the bar, the security-context
  socket, the sandbox, the firewall, Chromium's behaviour; the list is in the thin-client guide), then on a real thin
  client (its graphics with sway, two screens, memory on a 4 GB PC).

- The real stick and desktop option on the office's PCs (real TPMs, real firmware, a real Secure Boot update), and the
  admin screen that lists the nodes (P196).
- P422 on a real thin client: the sign-in service's `computer-signin` and `computer-unlock` flows (built on the server
  side, not installed on ours; whether the executor takes the lock's POST without a browser's headers is being tried
  there), that the page's own invalidation GET ends a half login after an unclear end,
  that `default-invalidation-flow` ends only the lock's own login,
  the held passkey call with authentik's own step, the card's place on the page, and that Chromium reports the lock
  page's fragment change over the browser-level pipe (`Target.targetInfoChanged`).
- Bluetooth phone sign-in on real hardware and real adapters; the two real printers (driverless printing is
  expected to work but not checked against these models).
- Our own copy of the Debian snapshot (rule "Our own copy of every upstream").
- Screen and window sharing in calls (P140): PipeWire and the desktop portal wait for the owner's decision on their
  open advisories (section "Calls in Chat over the private network only"); a real call without the internet relay.

## Licenses

Debian (live-boot, mmdebstrap, CUPS, BlueZ, systemd), Chromium, sway (with swaybar, swayidle and swaybg; MIT),
squashfs-tools and QEMU (testing only). cage (MIT) was the kiosk's compositor until 11 December 2026. iPXE and
dnsmasq belonged to the retired network boot. Licences and tracking: `docs/open-source.json`. The image contains Debian packages under their
own licences; their copyright files are kept in the image (`/usr/share/doc/*/copyright`) and `packages.txt` lists
the exact versions. This module's own files are under the repository's licence (AGPL-3.0-or-later).

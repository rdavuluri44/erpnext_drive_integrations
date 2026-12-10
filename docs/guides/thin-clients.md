# Thin clients

## 1. What it is for, and who uses it

Office desks that need only the Desk get a PC that **starts from a USB stick** that stays in it (or from a small
partition of its own disk, the Windows desktop option). At every start it loads a small Debian system into memory and
shows one full-screen browser on the Desk. Nothing is kept on the PC; a restart gives a clean machine. People sign in
with the passkey on their own phone (QR code, Bluetooth nearness) and print to the office printers.

| Role | Uses it for |
|:--|:--|
| Office staff | the Desk, mail, Drive and chat in the browser; printing |
| Operator | building, trying and rolling out images; writing sticks (the one download, with the install bundle on it); approving a waiting stick |
| IT or the owner at a PC | setting a PC up from a stick (its TC_INSTALL drive inside Windows or Linux, or the stick's "Install on this PC") and removing it |
| Owner | the go for a new image on the office's PCs; printers, browser rules and packages |

*Status: the stick and the desktop option are built and tried in a virtual PC on the test VM; no real office PC runs
them yet. **Network boot was built and tried out, then retired on 7 December 2026** (section 4).*

## 2. Setting it up from scratch

1. **Private profile:** copy `integrations/thinclient/profile.example.json` into the operations repository's
   deployment profiles and fill in:
   - `desk_url` (the Desk's https address) and, if sign-in, mail, Drive or chat are on another domain, `allowed_hosts`;
   - `printers` (name, address, model, place for each; give each printer a DHCP reservation first) and
     `default_printer`;
   - `settings.url` and `settings.keyring_b64` (the signed settings file and the public key that signs it), the
     private network's `tailnet.login_server`, and `update_url` (the stick's update address); the guide for the
     private network and the SOP say where each comes from.
2. **Build** on a Linux host with Docker: `sudo integrations/thinclient/build_in_container.sh --profile <profile>
   --out <folder>` (about 7 minutes, 4 GB of disk).
3. **Try** the same commit with the test profile in a virtual PC with Secure Boot on (`qemu_stick_test.sh`), as in
   the SOP.
4. **Make the stick:** `stick_in_container.sh` writes the stick image (with a single-use private-network key per
   stick). It is the one download (P218): it carries the install bundle for office Windows and Linux desktops on its
   TC_INSTALL drive, and its own menu can install the thin client on a PC; the steps are in the SOP.
5. **The PC:** Secure Boot on, a way to start from the USB stick first (the desktop option adds its own boot entry); a
   wired cable or Wi-Fi; a Bluetooth adapter (built in or USB) for the phone sign-in.
6. **Check:** the PC shows the Desk full-screen, a passkey sign-in from a phone works, a test page prints on each
   printer, and after a restart the browser is empty again.

## 3. The workflow

- **Every morning:** a person switches the PC on. In under a minute the Desk is on the screen. They sign in with the
  passkey on their phone: the PC shows a QR code, the phone scans it and must be near (Bluetooth).
- **During the day:** only the browser exists. Closing it (Alt+F4) opens a fresh, empty one. Pages outside the
  allowed hosts show "blocked by administrator".
- **Printing:** the browser's print dialog lists the office printers. A printer that was asleep when the PC
  started is listed but refuses jobs with "The printer has not answered yet"; the PC tries again every
  `printer_retry_seconds` (60) and the printer works as soon as it answers.
- **Leaving:** switching off or restarting the PC ends every session on it and forgets everything.
- **A new image** (security fix, changed printer): the operator builds, tries, and with the owner's go publishes the
  update; a stick installs it into its idle slot and falls back to the good slot if the new one does not start. The
  way back is publishing the previous version again (the SOP).
- **A PC that does not start:** the table in the SOP, by what the screen shows.
- **Setting a PC up** (P218): plug any current stick into the running PC and run the installer from its TC_INSTALL
  drive (Windows: `install.cmd`; Linux: `linux/install-thinclient.sh`), or start the PC from the stick, hold Shift,
  and choose "Install on this PC" (a blank disk, or unallocated space next to an EFI partition). Removing: the
  uninstaller inside the PC's system, or the stick's "Remove from this PC" for a setup made from the stick. The new
  PC shows a code; an administrator approves it. The installed PC's menu lists every system it has.

## 4. The rules (logic)

- Thin clients run **Debian 13**, cut down and built by us (owner, 2 December 2026, "debian as recommended";
  decision log). Alpine is the alternative on record.
- **Kiosk only**, "browser in kiosk mode, nothing else" (owner, 2 December 2026): no shell, no console, no login
  prompt, an unprivileged user without a password, the browser's profile wiped at every start.
- ~~At the office the PCs start from the **phone system's server**; a **proxy-DHCP** answers only the boot request and
  the **ISP's router stays untouched** (owner, 2 December 2026). Branches use their router's boot server (P48).~~
  (2 December 2026), **replaced on 7 December 2026: network boot was built, tried out and retired.** An image was built
  and booted in a virtual office network (BIOS and UEFI, with printers and the browser), measured, and a boot service
  ran for a few days. The owner then decided, with the USB stick (6 December) and the UEFI desktop option (P195) at
  hand: "usb key and uefi are better ways of booting into thinclient and also not dependent on a boot server". They
  boot with Secure Boot on and keep working when the office network is down; the boot server's host was cleaned the
  same day. The reasons and the measurements are in the decision log ("Thin clients: network boot retired").
- ~~Passkeys by the phone's QR code or a USB security key~~ (2 December 2026), replaced the same day:
- **Sign-in by the person's phone only** (owner, 2 December 2026): a USB security key "is not an option. it can be
  exchanged more easily than a personal phone". Chromium's phone sign-in (QR code, then Bluetooth nearness).
  Enforcing "phone only" belongs to the **sign-in service**, not the thin client: the thin client cannot tell a key
  from a phone. A separate item for the owner: restrict the passkeys the sign-in service accepts (for example
  authentik's WebAuthn settings for allowed authenticator types). Not changed here.
- **Bluetooth firmware for all common chips** (owner, 2 December 2026: "add firmware for all common chips, intel
  mediatek broadcom"): Realtek, Intel, MediaTek, Qualcomm/Atheros and the Broadcom chips Debian ships; nothing from
  outside Debian.
- **Every office PC** that starts from the network gets the thin client, not only one trial PC (owner, 2 December
  2026: "dont limit to 1 trial pc"). A PC opts out by starting from its disk first.
- **The test site for now** (owner, 2 December 2026): the thin clients open the test Desk; production follows when
  the owner says so.
- **Printers by fixed address, driverless** (IPP Everywhere), not by discovery; HP's own drivers only if driverless
  provably fails, and then the owner decides (owner, 2 December 2026).
- The office's addresses, the Desk address and the printers are **private**: they are only in the private profile
  (working agreements, client identity).
- **No extra font pack** (owner, 2 December 2026): Indian, Chinese and Japanese scripts show as boxes. If they are
  needed later, `extra_packages` adds a font (for example `fonts-noto-core`, about 20 MB) without a code change.
- **The private network and a support screen in every image** (owner, 6 and 7 December 2026, P194; "i decided
  against switchable"): the image joins the private network as `tag:thinclient` with a single-use key, and an
  administrator's device reaches its screen over VNC. ~~No VNC password; the tag is the only gate~~ (6 December 2026),
  replaced on 7 December 2026 (owner: "go for both"):
- **A support session needs the person's consent** (owner, 7 December 2026). No VNC password: a connection starts only
  after the person at the thin client accepts "Support wants to see your screen: Accept / Decline"; a banner with **End
  now** shows while it runs; declined or unanswered is refused; every request and answer is logged (who, device, when,
  the answer). The tag (`tag:admin` only) and the private network stay the outer gates. Why: the person is the lock and
  it protects their privacy; a password in a disk image would be copied everywhere. Accepted trade-off: nobody can look
  at a thin client nobody is sitting at; for those the answer is a reload of the image.
- **The image holds no operational values; they come from a signed settings file** (owner, 7 December 2026): the image
  carries only the file's address and the public key that signs it. The Desk, hosts, printers, control server, consent
  rules and update address are in the file, fetched at every start and every few minutes, applied only with a good
  signature, the last good copy kept; a rebuild is needed only for software, the settings address or the signing key.
  The per-device network key is never in the file or the image. A stick keeps its node's state, so the key is used once and removed; a lost or retired
  stick's node is removed by an administrator.
- **Wi-Fi is chosen from a list and typed once** (owner, 8 December 2026; replaces "typed at every start, kept in
  memory only", 6 December 2026). The page lists the networks in range after switching the card on, and names a card
  that cannot be used instead of an empty list. An accepted network is kept in the stick's vault: sealed to the PC's
  TPM 2.0, or on a PC without one bound to a key made from its hardware IDs. A stick found alone reveals nothing; on a
  PC without a TPM, someone with both the stick and that PC could open it (accepted). The vault now opens early in the
  start (`thinclient-vault.service`), waiting for a TPM the firmware lists. The desktop installer turns off Windows'
  Fast startup, which leaves the Wi-Fi card unusable, and the uninstaller puts it back. Broadcom Wi-Fi firmware is in
  every image.
- **A saved network is used at the next start without asking** (owner's HP, 9 December 2026: the password was
  saved, but the page asked again at every start). Saved networks go back to iwd before iwd starts
  (`thinclient-wifi-restore.service`, after the vault). A stick with a saved network waits up to 45 seconds instead
  of 20 before it shows the page, and the start page says "Connecting to <network>". The page moves on by itself
  as soon as any network is up. A saved network is written to the stick at once (synced), and each start leaves a
  short note (`wifi-start.log` on the stick's data partition) to find the cause next time.
- **The vault opens after the settings, before the Wi-Fi** (P203, 10 December 2026, from the owner's laptop's first
  support report). With a settings address, the private-network settings (`tailnet.json`) are written at start by
  `thinclient-settings.service`, not built into the image. The vault's start checked for that file before it was
  written, so it was skipped at every start; the vault opened only later with the node, after the Wi-Fi had looked
  for saved networks, and the page showed although the network was saved. `thinclient-vault.service` now starts after
  `thinclient-settings.service` (which reads only the last good copy on the disk, no network), so saved networks are
  back before iwd starts.
- **Production sticks update themselves** (owner, 9 December 2026: "i need this built into the image now
  regardless"; before: production images had no update address, so every fix meant writing each stick again). Every
  production image carries `update_url` (`https://<vpn host>/thinclient/updates`) and the public key of a key used only
  for updates. A stick fetches the signed list about 10 minutes after a start and every 6 hours, writes a new version
  into its idle slot only when the signature and every checksum match, and falls back to the good slot by itself if
  the new one does not start twice. The settings server serves the updates; nothing else is added. The first image
  with the address still has to be written onto each stick once.
- **Office desktops update themselves too** (owner, 10 December 2026: "capability for admin to push live upgrades for
  windows efi image too"; before: a desktop was updated only by running a new bundle). A desktop's partition holds two
  slots, `\live` and `\live-b`, with the stick's boot state and fall-back rule, and takes the same published update.
  Publishing the update is the administrator's push for sticks and desktops alike. Why: one way to roll out a fix to
  every thin client, with the version before kept as the way back.
- **The Windows installer upgrades a PC already set up** (owner, 10 December 2026: "allow upgrading to the new image
  if it already has earlier efi image"; before: it refused and asked for an uninstall first, which also cost the PC
  its approval). It writes the new system into the idle slot, replaces the boot files and the menu, and makes the new
  version a trial; the vault (approval, saved Wi-Fi) stays. A setup that stopped part-way is still undone first.
  **Version names are kept as plain text** (P204, 10 December 2026, from a laptop's first support report): the
  installer before P195 kept PowerShell's whole answer as the version, with the path of the share it was read from,
  and an upgrade copied that into the boot settings as the old slot's version. The installer now keeps only a version
  name (letters, digits, `.`, `_`, `-`), from the bundle and from an old record alike; anything else becomes empty.
  On a PC that already has such a name, the next update writes over it.
- **One download: the stick** (owner, 10 December 2026: "we'll not have a separate efi folder for download now. i'll
  get just a usb stick image and thats it"; "take out any working usb.key and use it to install efi image on any new
  pc ... even when a pc has an installed windows or a Linux os"). **Replaces** the separate desktop bundle (P195,
  7 December 2026). Every stick has a sixth partition, TC_INSTALL (FAT32, GPT attribute 60 so Windows keeps it
  read-only), holding the install bundle; Windows and Linux see it as a drive and their installers run from it. Why:
  one thing to build, publish and carry, and any stick at hand can set up a PC. The thin client never starts from
  TC_INSTALL, and nothing of a stick's identity is on it.
  - **Kept current by the update:** the signed list names the new version's `install.tar`; once that version has started
    well, the stick writes it and the slot's system onto TC_INSTALL, its `install.cmd` and `SHA256SUMS` last, after
    every file was checked. A stick made before P218 adds TC_INSTALL as partition 6 when there is room after its last
    partition (moving only the GPT's backup header), else logs it and goes on (such a stick is written again once).
  - **The stick's install mode:** "Install on this PC" and "Remove from this PC" in the stick's hidden menu (Shift), never
    the default. They start the same signed system with only the install program running: no vault, no network, no
    private network. It works only on a blank disk (a new GPT, an EFI partition, TC_DATA) or on unallocated space next
    to an EFI partition, and never shrinks, resizes or moves a partition; a PC with no room or with BitLocker is sent to
    the installer inside its own system (Windows shrinks C: and suspends BitLocker for one restart). It reuses the Linux
    installer (`--from-stick`), which keeps the record on the PC's EFI partition for the stick's "Remove".
  - **Remove wipes TC_DATA** (owner's coordinator, 11 December 2026, after the virtual PC showed the old TC_DATA's
    contents still on the disk after a remove; before: the partition was only deleted). Every remove path (the stick's
    "Remove from this PC", the Linux and the Windows uninstaller) wipes TC_DATA before deleting it and says how much it
    wiped. Linux overwrites the partition's own sectors with zeros: all of them up to 8 GB (2 GB by default); a larger
    one has each file overwritten and deleted, then its first and last 64 MB zeroed. Windows works inside the TC_DATA
    volume only, never by raw writes to the disk that holds C:: a drive letter for a moment, each file overwritten and
    deleted, then Windows' own `cipher /w` over the volume's free space, the letter removed, and only then the partition
    deleted and C: grown back. A step that fails stops the remove before the partition is deleted, so it can be run
    again. The REMOVE confirmation is unchanged.
  - **The installed PC's menu lists every system** at each start: Windows Boot Manager and other systems' loaders
    (`shimx64.efi`, `grubx64.efi`, `systemd-bootx64.efi` in `\EFI\<name>\`), replacing the one fixed "Windows" line
    (and the Linux installer's own line for the PC's Linux). Debian's Microsoft-signed shim and grub stay the loader, so
    Secure Boot stays on; Limine and rEFInd were set aside because they are not Microsoft-signed. The wait and the
    default line are signed settings (`boot_menu.seconds`, 5, 1 to 30; `boot_menu.default`, `thinclient` or `other`),
    written into the desktop's boot state; while an update's trial is pending the thin client stays the default.
- **A desktop finds its own partition by its ID, never by its label** (owner, 10 December 2026, a Windows PC stopped with
  "file /live/vmlinuz not found"). A thin-client stick plugged into the PC has partitions labelled TC_DATA and TC_VAULT
  too; the menu and the system use only the desktop's own, named by its ID on the kernel command line (`tc_data=`).
- **Our own sites may call the sign-in gate's private address** (owner's HP, 10 December 2026: the Drive showed
  "We're having trouble connecting to the login service"). With the sign-in gate (P193) the sign-in host has a
  private-network address on a thin client, and Chromium blocks a public page's call to a private address unless a
  policy allows that page. The browser policy allows exactly the allowed hosts; no other site.
- **A support report reaches the server, through the gate only** (owner, 10 December 2026: "the Wi-Fi start log sent to
  the settings server", because the HP's note was on its stick, out of reach). It holds the thin client's own state
  and log lines, never a password or a Wi-Fi network name; the server takes it only from the gate's address and never
  serves it back. Interval: `support.report_minutes` (60, 0 to 1440, 0 = never).
- **The report carries the Bluetooth state and does not miss its first chance** (P205, 10 December 2026: a laptop's
  phone sign-in found no Bluetooth, and its first report was due seconds before its node joined, so the next try was
  an hour later). A Bluetooth section gives the PC's model (never its serial number), each adapter and its driver, the
  radio switches (switched off by software or blocked by a key or the firmware), the drivers loaded, whether BlueZ
  has the adapter powered, the wireless USB devices, and the kernel's and BlueZ's own lines; every Bluetooth address
  is masked. A run waits up to 10 minutes, trying every 30 seconds, for the node to join or for a failed send to go
  through, then leaves it to the timer. The section starts with one line, `state:`: ready, not powered, blocked by
  software, blocked in hardware, or no adapter.
- **Bluetooth is switched on at start** (P205, owner, 10 December 2026, after the report above found the cause on a
  laptop: the adapter, driver and firmware were fine, but both Bluetooth radio switches were switched off by software,
  as its Windows had left them, so phone sign-in could not turn Bluetooth on). In images with `bluetooth` on, each
  Bluetooth radio switch is switched on as it appears (`thinclient-bluetooth-on`, started by udev per switch), then
  BlueZ is asked to power the adapter. A block by a key, a switch or the firmware setup cannot be lifted by software
  and is said so. On a laptop this also leaves Bluetooth on for its other system (the firmware keeps the state).
- **One browser through the start; the start screen stays and sweeps the other way each time** (P207, owner, 10
  December 2026: "after the wifi key is entered, the screen flickers"; "now the splash screen comes and goes 2-3 times.
  pl make it stay always but reverse the animation 2nd time, that is 1st time its left to right, 2nd time its right to
  left, 3rd time its again left to right"). Before, the browser was restarted to show the Wi-Fi page and again after
  an approval: each restart blanked the screen and played the start from the beginning. Now the start page stays until
  the next page opens; after the logo has come together (left to right), its lines turn over it again, right to left,
  then left to right, with a short rest between (`start_screen.repeat`, `alternate` or `once`). The Wi-Fi program
  writes a small sign next to the start page (`wifi-needed.js`) instead of restarting the browser, and the start page
  opens the Wi-Fi page itself; the approval page opens the Desk itself once its program has stopped. The browser is
  still restarted once to show a new PC's approval page (the browser may be on any page then) and when new settings
  change what it shows.
- **The deployment's own logo is built into the image** (owner, 10 December 2026: "replace the initial unformat splash
  image"). The logo published with the signed settings is also built in, so a new or rewritten stick shows it from the
  first second instead of ours until its settings arrive. The logo stays with the private profile; ours is the default
  for an image built without one.
- **In-memory boot with Debian's live-boot**, not mkosi: the system stays compressed in memory (decision log,
  "Thin clients: the first image").

## 5. In the code

`integrations/thinclient/` (README: every setting with its default and range):

| File | What it does |
|:--|:--|
| `thinclient.py` | Checks the profile (defaults in `DEFAULTS`, ranges in `check_profile`) and renders the files below |
| `build.sh`, `customize.sh`, `build_in_container.sh` | The build: mmdebstrap from a pinned Debian snapshot, our files, kiosk user, masks, initramfs, squashfs |
| `rootfs/etc/systemd/system/thinclient-kiosk.service` | cage and the browser for the user `kiosk`, restarted when it ends |
| `templates/thinclient-browser.template` | The browser's flags; the profile wiped at every start |
| `rootfs/usr/local/sbin/thinclient-printers` (+ timer) | The printer queues from the profile; placeholders that refuse jobs until a printer answers |
| `rootfs/usr/local/sbin/thinclient-wifi` (+ `thinclient-wifi.service`, `thinclient-wifi-restore.service`) | The Wi-Fi page: the card switched on, the list of networks from iwd over D-Bus, one password, the network kept in the vault and put back at the next start; reasons for a card that cannot be used |
| `rootfs/etc/systemd/system/thinclient-vault.service` | Opens the stick's vault at the start, before Wi-Fi and the node |
| `windows/install.cmd` | One click: the Windows installer as administrator with the build's fingerprint |
| `rootfs/usr/local/sbin/thinclient-tailnet` (+ `thinclient-tailscaled`, `thinclient-tailnet` services) | The private-network node: state in the stick's vault sealed to the PC's TPM 2.0, join with the single-use key once, the approval page for a moved or expired stick, the VNC firewall rule (P194) |
| `build_desktop.sh`, `templates/desktop-grub.cfg`, `windows/`, `linux/` | An office desktop without a stick: the bundle (built by `build_stick.sh` onto the stick's TC_INSTALL since P218), the menu that finds every system, and the Windows and Linux install and uninstall scripts (P195; SOP "Office desktop without a stick", and its part "A Linux PC": TC_DATA only in unallocated space, never a shrink; `--from-stick` and `--record` for the stick's install mode) |
| `build_stick.sh`, `stick_in_container.sh`, `stick_manifest.py`, `templates/stick-grub.cfg` | The stick image, the one download (P218): partition 6 TC_INSTALL with the bundle, `install.tar` for the update list, the hidden menu with "Install on this PC" and "Remove from this PC" |
| `rootfs/usr/local/sbin/thinclient-install` (+ `thinclient-install.target`, `.service`) | The stick's install mode on a text screen (P218): lists the disks and what it would do, asks for the disk and the word INSTALL or REMOVE, runs the bundle's Linux scripts; the vault and private-network services carry `ConditionKernelCommandLine=!tc_mode=...` |
| `integrations/headscale/approve-thinclient.sh`, `expire_thinclients.py` | On the control server: approve a waiting stick by its code; thin-client nodes expire after `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (30, 1 to 365) (P194) |
| `rootfs/usr/local/sbin/thinclient-vnc-gate` (+ `thinclient-vnc.service`) | The consent gate on the private-network address only: asks the person, logs, then joins the connection to wayvnc (P194) |
| `rootfs/usr/local/sbin/thinclient-vnc` | wayvnc as the kiosk user on a private socket, started by the gate only after consent |
| `rootfs/usr/share/thinclient/consent-extension/`, `thinclient-consent-host` | The prompt and banner over the page (our extension, the only one allowed), and its native-messaging link to the gate |
| `rootfs/usr/local/lib/thinclient/tcsettings.py`, `rootfs/usr/local/sbin/thinclient-settings` (+ two services) | The signed settings file: checks, signature (gpgv), last good copy, serial, what each setting becomes on the PC |
| `sign_settings.py` | Makes and signs the settings file from the profile |
| `rootfs/usr/local/sbin/thinclient-stick` (+ `thinclient-stick-update`, `thinclient-stick-good`, `thinclient-stick-install` timers) | The update for sticks and, since 10 December 2026, desktops: fetch the signed list, write the idle slot (a stick's partition, a desktop's `\live` or `\live-b` folder), trial, mark good; `install`: TC_INSTALL from the good slot, partition 6 added to an older stick (P218); `menu`: the desktop menu's wait and default line into its `grubenv` (P218) |
| `rootfs/usr/local/sbin/thinclient-support-report` (+ timer) | The support report, sent through the sign-in gate to the settings server (`/thinclient/reports/<node>/report.txt`) |
| `integrations/headscale/settings-nginx.conf`, `render.py` (`reports_from`) | The server takes reports by PUT only, from the gate's address only (the proxy's `ipAllowList`), at most 256 KB, never served back |

Settings (all in the private profile; defaults and ranges in the module README): `desk_url`, `allowed_hosts`,
`language`, `timezone`, `keyboard_layout`, `ntp_servers`, `display_scale`, `silent_printing`, `bluetooth`,
`printers`, `default_printer`, `printer_retry_seconds` (60, 15 to 3600), `time_wait_seconds` (15, 0 to 120),
`debian.*`, `firmware_packages`, `extra_packages`, `compression`, `drop_module_dirs`, `boot.*`, `tailnet.login_server`
("" = never joins), `tailnet.hostname_prefix` (`thinclient`), `tailnet.vnc_port` (5900, 1024 to 65535). The operator
changes them through the private profile and a new image; the owner decides on printers, hosts and packages.
**With `settings.url` (P194)** the operational ones (`desk_url`, `allowed_hosts`, `language`, `keyboard_layout`,
`display_scale`, `silent_printing`, `printers`, `default_printer`, `printer_retry_seconds`, `update_url`,
`update_max_kbps`, `tailnet.*`, and the new `support.consent_timeout_seconds` (30, 10 to 120),
`support.max_session_minutes` (60, 5 to 480), `support.report_minutes` (60, 0 to 1440; 0 = no report),
`settings_interval_minutes` (5, 1 to 60), and P218's `boot_menu.seconds` (5, 1 to 30) and `boot_menu.default`
(`thinclient` or `other`)) go into the signed file
instead (`sign_settings.py`); a change needs a new signed file, not a new image (SOP, "The signed settings file").
Refusals logged by the thin client: a bad signature, a value out of range, an older serial; the last good copy stays.

A stick moved to another PC, or whose node expired, shows "This stick needs an administrator's approval" and a code;
the administrator approves it with one command (SOP `thin-client-image.md`, steps 8 and 9; owner, 7 December 2026;
an admin screen for it comes with P196).

Tests: `tests/test_thinclient.py`, `tests/test_thinclient_tailnet.py`, `tests/test_headscale_expiry.py`,
`tests/test_thinclient_consent.py`, `tests/test_thinclient_settings.py` (P194), `tests/test_thinclient_stick.py` (updates,
sticks and desktops), `tests/test_thinclient_desktop.py` (the desktop menu and installers), `tests/test_thinclient_report.py`
(the support report), `tests/test_thinclient_start_screen.py` (the built-in logo), `tests/test_thinclient_install.py`
(P218: TC_INSTALL, its refresh, the install mode, the menu settings).

**Refusals of the stick's install mode** (each changes nothing): "This stick has no TC_INSTALL partition" (write it
again from a new image); "The stick's TC_INSTALL drive is incomplete" (it is being refreshed: start the stick, wait);
a disk listed with "this PC uses BitLocker", "only N MB unallocated", "not GPT-partitioned", "no EFI partition on this
disk" or "the thin client is already on this disk"; "is no longer blank: not touched"; "No setup made from a stick was
found on this PC" (remove it inside its own system). The Linux script's own refusals follow ("--from-stick needs
--disk", "is the stick this runs from", "already has a partition labelled TC_DATA", "the thin client was set up here
from a stick").

**Refusals the Windows installer gives** (each changes nothing): "A setup on this PC stopped part-way" (run the
uninstall, then the install); "The record does not say where TC_DATA is" (a record from before partition offsets: same);
"The TC_DATA partition is not at the place the record names" and "The partition at the recorded place is '...', not
TC_DATA" (not ours: nothing is touched); "TC_DATA has no room for a second version"; "The bundle's menu has no place for
the partition's ID: an old bundle?".

**Downloads and the way home (P190, 5 December 2026):** a person's downloads are saved into their Drive folder
`Downloads` (see the Desk guide); the browser shows no login box; **Alt+Home** returns to the Desk from any page (the
browser's home page is the Desk). If a page ever fills the screen with no way back, tell the person to press Alt+Home.

## 6. SOPs and related guides

- SOP: [thin-client image](../sop/thin-client-image.md) (build, try, roll out, roll back, a PC that will not start).
- Guides: [Sign-in](sign-in.md) (passkeys), [The Desk](desk-portal.md).
- Work items: P166 (thin clients), P167 (the phone system's server), P48 (branch routers), P195 (office desktops),
  P218 (the stick as the one download and installer).

## 7. The Web app (P219, thin-client side)

The "Web" app is a second, separate browser on the thin client for a short list of outside sites (government portals
and, once approved, their payment pages), opened from the Desk bar. The Desk side (the button, the sign-out notice,
Drive's "Use in the web browser") has its own guide; this part is what the thin client does. The module README
("The Web app") has the picture and every call.

**Workflow**

- **Setting it up:** the owner approves the sites by name; the operator puts them in the private profile's
  `web.sites` and signs the settings file (SOP [thin-client image](../sop/thin-client-image.md), "The Web app's
  sites"). Every thin client needs an image with P219 first: an older image refuses a file with sites and keeps its
  last good one.
- **Daily use:** anyone signed in on a thin client presses "Web" on the Desk bar. The Web window opens on the tiles
  page (or the site the Desk asked for); the bar on top has "← Desk" and "Close". A file from Drive ("Use in the web
  browser") lands in the Web app's folder, where the site's upload dialog finds it; a download from a site is saved to
  the person's Drive (Personal, Downloads) by the Desk.
- **Ending:** "Close" stops the Web browser; the session is wiped once every download is saved. Signing out of the Desk
  asks about unsaved downloads, then wipes. No input in the Web window for `web.idle_minutes`: the Desk gets
  `web.save_seconds` to save, then everything is wiped. A browser restart without the sign-out button deletes unsaved
  downloads at the next start.

**Logic** (owner, 10 December 2026, unless noted)

- Who: every user of a thin client (a role setting may come later; not in P219).
- Off by default: no sites in the signed settings, or a compositor that cannot show a second window (cage), means no
  "Web" button. The compositor that replaces cage waits for the owner's written choice (recommended: sway; alternative:
  labwc).
- The Web browser never carries the Desk's session: its sites can never be the Desk's own domains, its allowed hosts
  or the sign-in hosts (refused by the settings check), and it runs as its own user with its own policy and profile.
- It reaches the internet only: name lookups through the local resolver and `web.ports`; never this machine, the
  office networks or the private network (its firewall rule; the sandbox's address filter is a second layer).
- One window, never a tab; a site may open one second window, only to an allowed address (payment pages); it shows in
  the Web workspace and closing it goes back to the first.
- PDFs are downloaded (and saved to Drive), not opened (`web.pdf_download`).
- Saved downloads stay in the folder until Close or the wipe, so a site can take a file back.
- No extra keyboard shortcut: the bar's "← Desk" and the Desk bar's "Web" switch. Copy and paste works both ways.
- The Wayland security-context launcher (the Web browser cannot take screenshots, type into the Desk or read the
  clipboard in the background) is part of the first version; it comes with the compositor.
- Extra domains (banks, TRACES, the compliance portal) only after the trial and the owner's approval.

**Code**

| Where | What it enforces |
|:--|:--|
| `rootfs/usr/local/lib/thinclient/tcsettings.py` (`web`, `web_errors`, `web_policy`, `web_flags`, `desk_start_url`) | The settings and their ranges; the Web browser's policy and flags; the `thinclient=1` mark on the Desk's start address |
| `rootfs/usr/local/sbin/thinclient-web-ctl` (+ `thinclient-web-ctl.service`, root) | The session in memory, the handover folder (no links followed, never overwritten, 100 MB per file), the firewall rule, starting and stopping the Web browser, Close, idle, the wipe at every kiosk start, the token |
| `rootfs/usr/local/sbin/thinclient-web-helper` (+ `thinclient-web-helper.service`, user kiosk) | The Desk's calls on 127.0.0.1:8768: Host, Origin, the caller's user, the token |
| `rootfs/usr/local/lib/thinclient/tcweb.py` | File names, the nftables rule, the caller lookup in `/proc/net/tcp`, the control socket |
| `rootfs/usr/local/lib/thinclient/tcwindow.py` | The window interface (`show_desk`, `show_web`, `web_running`, `web_focused`); cage: not available |
| `rootfs/etc/systemd/system/thinclient-web.service`, `rootfs/usr/local/bin/thinclient-web-browser` | The sandbox (user `tcweb`, its own policy folder, only the session's folders, no home, no printers, no settings) |
| `rootfs/usr/share/thinclient/web-extension/` | One window, one second window to an allowed address, blocked pages go back |
| `rootfs/usr/share/thinclient/consent-extension/` (`web-token.js`), `thinclient-consent-host` | The token to the Desk's page only |
| `templates/thinclient-browser.template`, `thinclient-kiosk.service` (`kiosk-start`) | The Desk's start address with `thinclient=1`; the wipe at every kiosk start |

Refusal codes of the helper: `not-allowed` (403: wrong host, origin, user or token), `not-available` (409),
`unknown-site`, `no-such-file`, `unknown` (404), `bad-name`, `bad-request` (400), `too-large` (413, over 100 MB),
`no-room` (507, the folder is full), `not-running` (503), `failed` (500).

Settings (in the signed file; who changes them: the operator, with the owner's approval for sites):
`web.sites` (`[]`, 0 to 20 sites, 1 to 20 hosts each, 100 in all), `web.idle_minutes` (15, 5 to 240),
`web.save_seconds` (60, 10 to 300), `web.handover_mb` (256, 32 to 1024), `web.memory_max_mb` (1200, 400 to 3000),
`web.ports` (`[80, 443]`, 1 to 10 ports), `web.pdf_download` (`true`).

**Setup checklist**

1. An image with P219 on every thin client (check the versions).
2. The owner's written approval of each domain.
3. `web.sites` in the private profile, `thinclient.py check`, sign and publish (SOP).
4. On one thin client: the "Web" button, each tile, a blocked page, a download saved to Drive, a file from Drive in an
   upload dialog, Close, sign-out with an unsaved download.

**Needs the virtual PC (the trial; not covered by the unit tests):** the compositor and window switching, the bar,
the security-context launcher; that systemd builds the sandbox as written (bind mounts into `/home/tcweb`, the hidden
paths, `DeviceAllow`, `IPAddressDeny` with the nftables rule); the firewall in practice (`sudo -u tcweb curl` to this
machine, the office network, the private network, and public HTTPS); Chromium 156's behaviour (its own policy folder
only, `--app` without a title bar, `--class` as the window name, `LoopbackNetworkBlockedForUrls` with `*`, blob and
data downloads under the block list, the file dialog showing only `Files`, the extension's window rules,
`nsenter` handing a site to the running browser); downloads saved while the Desk window is hidden (timer throttling);
memory on a 4 GB PC for `web.memory_max_mb`; the sites themselves with real logins (owner's go).

Tests: `tests/test_thinclient_web.py`.


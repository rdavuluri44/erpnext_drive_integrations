# Thin clients

## 1. What it is for, and who uses it

Office desks that need only the Desk get a PC that **starts from a USB stick** that stays in it (or from a small
partition of its own disk, the Windows desktop option). At every start it loads a small Debian system into memory and
shows one full-screen browser on the Desk. Nothing is kept on the PC; a restart gives a clean machine. People sign in
with the passkey on their own phone (QR code, Bluetooth nearness) and print to the office printers.

| Role | Uses it for |
|:--|:--|
| Office staff | the Desk, mail, Drive and chat in the browser; printing |
| Operator | building, trying and rolling out images; writing sticks and desktop bundles; approving a waiting stick |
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
4. **Make the stick or the desktop bundle:** `stick_in_container.sh` writes the stick image (with a single-use
   private-network key per stick), `desktop_in_container.sh` the bundle for an office Windows or Linux desktop; the steps are in
   the SOP.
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
- **Production sticks update themselves** (owner, 9 December 2026: "i need this built into the image now
  regardless"; before: production images had no update address, so every fix meant writing each stick again). Every
  production image carries `update_url` (`https://<vpn host>/thinclient/updates`) and the public key of a key used only
  for updates. A stick fetches the signed list about 10 minutes after a start and every 6 hours, writes a new version
  into its idle slot only when the signature and every checksum match, and falls back to the good slot by itself if
  the new one does not start twice. The settings server serves the updates; nothing else is added. The first image
  with the address still has to be written onto each stick once.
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
| `build_desktop.sh`, `desktop_in_container.sh`, `templates/desktop-grub.cfg`, `windows/`, `linux/` | An office desktop without a stick: the bundle and the Windows and Linux install and uninstall scripts (P195; SOP "Office desktop without a stick", and its part "A Linux PC": TC_DATA only in unallocated space, never a shrink) |
| `integrations/headscale/approve-thinclient.sh`, `expire_thinclients.py` | On the control server: approve a waiting stick by its code; thin-client nodes expire after `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (30, 1 to 365) (P194) |
| `rootfs/usr/local/sbin/thinclient-vnc-gate` (+ `thinclient-vnc.service`) | The consent gate on the private-network address only: asks the person, logs, then joins the connection to wayvnc (P194) |
| `rootfs/usr/local/sbin/thinclient-vnc` | wayvnc as the kiosk user on a private socket, started by the gate only after consent |
| `rootfs/usr/share/thinclient/consent-extension/`, `thinclient-consent-host` | The prompt and banner over the page (our extension, the only one allowed), and its native-messaging link to the gate |
| `rootfs/usr/local/lib/thinclient/tcsettings.py`, `rootfs/usr/local/sbin/thinclient-settings` (+ two services) | The signed settings file: checks, signature (gpgv), last good copy, serial, what each setting becomes on the PC |
| `sign_settings.py` | Makes and signs the settings file from the profile |

Settings (all in the private profile; defaults and ranges in the module README): `desk_url`, `allowed_hosts`,
`language`, `timezone`, `keyboard_layout`, `ntp_servers`, `display_scale`, `silent_printing`, `bluetooth`,
`printers`, `default_printer`, `printer_retry_seconds` (60, 15 to 3600), `time_wait_seconds` (15, 0 to 120),
`debian.*`, `firmware_packages`, `extra_packages`, `compression`, `drop_module_dirs`, `boot.*`, `tailnet.login_server`
("" = never joins), `tailnet.hostname_prefix` (`thinclient`), `tailnet.vnc_port` (5900, 1024 to 65535). The operator
changes them through the private profile and a new image; the owner decides on printers, hosts and packages.
**With `settings.url` (P194)** the operational ones (`desk_url`, `allowed_hosts`, `language`, `keyboard_layout`,
`display_scale`, `silent_printing`, `printers`, `default_printer`, `printer_retry_seconds`, `update_url`,
`update_max_kbps`, `tailnet.*`, and the new `support.consent_timeout_seconds` (30, 10 to 120),
`support.max_session_minutes` (60, 5 to 480) and `settings_interval_minutes` (5, 1 to 60)) go into the signed file
instead (`sign_settings.py`); a change needs a new signed file, not a new image (SOP, "The signed settings file").
Refusals logged by the thin client: a bad signature, a value out of range, an older serial; the last good copy stays.

A stick moved to another PC, or whose node expired, shows "This stick needs an administrator's approval" and a code;
the administrator approves it with one command (SOP `thin-client-image.md`, steps 8 and 9; owner, 7 December 2026;
an admin screen for it comes with P196).

Tests: `tests/test_thinclient.py`, `tests/test_thinclient_tailnet.py`, `tests/test_headscale_expiry.py`,
`tests/test_thinclient_consent.py`, `tests/test_thinclient_settings.py` (P194).

**Downloads and the way home (P190, 5 December 2026):** a person's downloads are saved into their Drive folder
`Downloads` (see the Desk guide); the browser shows no login box; **Alt+Home** returns to the Desk from any page (the
browser's home page is the Desk). If a page ever fills the screen with no way back, tell the person to press Alt+Home.

## 6. SOPs and related guides

- SOP: [thin-client image](../sop/thin-client-image.md) (build, try, roll out, roll back, a PC that will not start).
- Guides: [Sign-in](sign-in.md) (passkeys), [The Desk](desk-portal.md).
- Work items: P166 (thin clients), P167 (the phone system's server), P48 (branch routers).

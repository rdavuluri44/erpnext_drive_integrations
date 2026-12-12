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
- **Boot: Debian's `live-boot`.** The stick reads its system as it runs (no `toram` since 7 December 2026: copying
  the whole system into memory first made the start slow; the stick stays in anyway, it holds TC_DATA). The desktop
  option keeps `toram`, because its system sits on TC_DATA, which must be free for the vault file. Chosen over mkosi: live-boot's initramfs keeps the
  squashfs **compressed** in memory, with a memory overlay for changes. mkosi's simplest
  in-memory form is one large initrd that the kernel unpacks **uncompressed** into memory (about three times the
  size), which matters on a 4 GB machine; its other forms need a disk or a second boot stage of our own.
  live-boot is part of Debian, maintained with it and covered by the same snapshot.
- **Kiosk:** `sway` (a Wayland compositor; since P219, 11 December 2026, in place of `cage`) runs Chromium full-screen
  for the unprivileged user `kiosk` (no password, no shell), with our configuration only
  (`/usr/share/thinclient/sway/config`): no key bindings at all, Ctrl+Alt+F1 to F12 are plain keys (`srvrkeys:none`,
  no switching to a text console), no Xwayland (the build stops if the package is there), no sway messages. logind has
  no consoles (`NAutoVTs=0`), every getty, the debug shell and Ctrl+Alt+Del are masked, root is locked, magic SysRq is
  off. When the browser is closed, sway ends and systemd starts both again. Without Web sites the screen is exactly as
  before: the Desk alone, no bar.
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
  by a key or the firmware setup stays and is reported.
- **Printing:** CUPS, no discovery (no Avahi, no cups-browsed). `thinclient-printers` creates each queue from the
  profile with `lpadmin -m everywhere` (driverless IPP Everywhere at `ipp://<address>/ipp/print`). A printer that
  does not answer yet (asleep, off) gets a placeholder queue that is listed but **refuses jobs with a clear reason**;
  a timer retries until it answers. No HP drivers: if driverless printing fails on a printer, that is a question for
  the owner, not something to add here.
- **Network and time:** systemd-networkd (DHCP on every wired port), systemd-resolved, systemd-timesyncd. The kiosk
  does not wait for either (7 December 2026): it starts at once with the start page, which waits until the Desk
  answers. The start waits at most `time_wait_seconds` (5) for the clock. On a PC without a cable, the Wi-Fi page's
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
  `thinclient-support-report send` (timer: four minutes after the start, then every `support.report_minutes`) sends
  one text file to the settings server, `PUT /thinclient/reports/<node name>/report.txt`, **through the sign-in gate
  only** (it connects to `tailnet.signin_address` and checks the certificate for the settings host's name). It holds
  the node's name, the system's slot and version, the uptime, `wifi-start.log`, a Bluetooth section (P205: the PC's
  model, the adapters and their drivers, the radio switches, whether BlueZ has the adapter powered, the wireless USB
  devices, the kernel's and BlueZ's lines, every Bluetooth address masked; never a serial number) and this start's log
  lines of the thin client's own services; never iwd's log (it names the networks a PC sees) and never a password. The server takes
  a report only from the gate's address (the proxy route's `reports_from`), at most 256 KB, and never serves it back:
  the administrator reads it on the server (the SOP). Nothing is sent without the gate or with
  `support.report_minutes` 0. A node that has not joined yet, or a send that fails, is tried again every 30 seconds for
  up to 10 minutes in the same run (P205), then the timer takes over.

## Contents

| File | What it is |
|---|---|
| `thinclient.py` | Checks a profile (defaults and ranges below) and renders the image's files. `check` / `render` / `settings` (the operational part, for signing). Never prints the profile's values. |
| `sign_settings.py` | Makes the signed settings file from a profile (P194): `settings.json` and `settings.json.sig`, with a serial. |
| `build.sh` | The build (root, Debian or Ubuntu host with `mmdebstrap`, `squashfs-tools`, `python3`, `debian-archive-keyring`). |
| `customize.sh` | Called by `build.sh` inside the new system: kiosk user, services, masks, kernel-module trim, initramfs, package list. |
| `build_in_container.sh` | Runs `build.sh` in a pinned `debian:trixie-slim` container; the host needs only Docker. |
| `profile.example.json` | Example profile, reserved names and addresses only. |
| `templates/` | The browser launcher and the grub menus of the stick and the desktop option. |
| `windows/`, `linux/` | The office desktop option's install and uninstall scripts and README for a Windows PC and a Linux PC (P195), copied into the bundle by `build_desktop.sh`. |
| `build_stick.sh`, `stick_in_container.sh` | The stick image, the one download (P218): the system, its slots and data partitions, and the install bundle on its TC_INSTALL drive. Also writes `install.tar` (the bundle without its system files) for the update address. |
| `build_desktop.sh` | The install bundle, run by `build_stick.sh` (P218; before, a separate download). |
| `stick_manifest.py` | The signed update list (`latest.json`): the three system files and, from P218, `install.tar`; from P222, `boot.tar`. |
| `rootfs/usr/local/sbin/thinclient-install` | The stick's install mode (P218): "Install on this PC" and "Remove from this PC" on a text screen; on a PC that already has the thin client, Installed vs this stick and Upgrade, Remove or Cancel. |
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
| `desk_url` | `https://desk.example.com/` | The page the browser opens. `https://` only, no user name or password. |
| `brand_name` | `Unformat` | The name on the boot menu and the PC's boot list (P206): a letter or digit, then letters, digits, space, `.` `_` `(` `)` `+` `-`, up to 32. A client's name goes in its private profile only. Built in: a change needs a new image, and a Windows or Linux PC's boot entry is renamed when its installer is run again. |
| `allowed_hosts` | `[]` = the Desk's domain and its subdomains | 0 to 50 host names (`*.` allowed) the browser may open; everything else is blocked. Add the sign-in, mail, Drive and chat hosts if they are on another domain. |
| `language` | `en-US` | Browser language, such as `en-US`. |
| `timezone` | `UTC` | `UTC` or `Area/City`. |
| `keyboard_layout` | `us` | XKB layout, optionally with a variant: `de(nodeadkeys)`. |
| `ntp_servers` | `[]` = Debian's pool | 0 to 4 host names or IPv4 addresses. |
| `display_scale` | `1.0` | 0.5 to 3.0, for small or very large screens. |
| `silent_printing` | `false` | `true` prints straight to the default printer without the print dialog (`--kiosk-printing`). |
| `bluetooth` | `true` | Installs and enables BlueZ for phone sign-in (QR code). |
| `stick` | `false` | `true` when the image is made into a USB stick (`build_stick.sh`): the start-up image then also holds the drivers for USB disks, SATA, NVMe and the stick's file systems. Without it the start-up image has network drivers only and a stick is seen as a USB device but never as a disk. |
| `wifi` | `true` | Keeps the Wi-Fi drivers and firmware, installs `iwd` and `wireless-regdb`, and starts the local page `thinclient-wifi` (127.0.0.1:8766) when a PC has no network after 20 seconds. The page first switches the Wi-Fi card on (a soft block lifted, iwd's adapter and device powered) and names a card that cannot be used (no driver, a hardware switch, Windows' Fast startup); then it lists the networks in range, strongest first. The person picks one and types the password once: once iwd accepts it, the network is kept in the stick's vault (sealed to the PC's TPM 2.0, or bound to its hardware fingerprint without one) and the PC connects by itself at every later start (owner, 8 December 2026; before: typed at every start). A refused password is not kept; without a vault it stays in memory only. Every network name works (iwd's own file names). A PC with a cable never sees the page. On by default since 7 December 2026. |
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
| `firmware_packages` | `["firmware-realtek", "firmware-iwlwifi", "firmware-mediatek", "firmware-atheros", "firmware-misc-nonfree", "bluez-firmware", "firmware-intel-graphics", "firmware-amd-graphics"]` | 0 to 16 of Debian's firmware packages: those eight, `firmware-intel-misc`, `firmware-brcm80211`, `firmware-bnx2`, `firmware-netxen`, and the processor microcode updates `intel-microcode` and `amd64-microcode` (not in the default: they are loaded early from the start-up image and fix processor flaws; the owner decides). The default covers the screen (Intel `i915`/`xe` display and power firmware; AMD `amdgpu` and `radeon`, which show nothing without it) and Bluetooth for Realtek (`rtl_bt`), Intel (`ibt-*`), MediaTek (`BT_RAM_CODE_*`), Qualcomm/Atheros (`qca/`, `ar3k/`) and the Broadcom chips Debian ships (old BCM203x, BCM43430/4345 and one USB chip, 0a5c:6410). Debian has no firmware for most USB Broadcom dongles (BCM20702, BCM20703): they work on their built-in firmware or not at all. When `kernel/drivers/net/wireless` is dropped (default), the Wi-Fi firmware in these packages is removed again. |
| `extra_packages` | `[]` | 0 to 20 more Debian packages (for example `fonts-noto-core` for more scripts). Remote-access tools and terminals are refused. |
| `compression` | `zstd` | `zstd` (faster to unpack; the default since 7 December 2026, about 15 percent larger), `xz` (smallest) or `gzip`. |
| `drop_module_dirs` | sound; TV, radio and camera drivers (`media/usb`, `media/pci`, `media/dvb-frontends`, `media/tuners`, `media/radio`, `media/test-drivers`); InfiniBand, wireless, ISDN, staging | 0 to 20 kernel-module folders left out of the image. Network, graphics, input, USB, Bluetooth, ACPI, platform, I2C and video drivers cannot be dropped, nor `media/cec`, `media/rc` and `media/mc` (every real graphics driver needs `cec`). Before dropping, the build reads Debian's module dependency list and stops when a needed driver depends on a dropped module. |
| `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (on the control server, `/etc/headscale-thinclient.env`) | `30` | 1 to 365: a thin-client node must be approved again after this many days; the hourly job `integrations/headscale/expire_thinclients.py` sets it (owner, 7 December 2026). |
| `tailnet.login_server` | `""` = the node never joins | The private network's control server (Headscale), a plain `https://` address. The node joins only when this is set **and** it has saved state or a single-use key (see "The private network and the support screen"). |
| `tailnet.hostname_prefix` | `thinclient` | A lower-case letter, then letters, digits or `-` (up to 31): the node's name is this plus the last six hex digits of the wired card's address, so each PC keeps its own name. |
| `tailnet.vnc_port` | `5900` | 1024 to 65535, not 41641 (the node's own port): the support screen's port, on the private-network address only. |
| `tailnet.signin_address` | `""` = off | P193 (owner, 9 December 2026): the sign-in gate's private-network IPv4 address (100.64/10). Once the node has joined, `tailnet.signin_hosts` are sent there through a marked block in the hosts file, so the sign-in service sees the request come through the gate, which only thin clients reach; members of the "thin client only" group are refused anywhere else. Not joined: the block is removed and sign-in uses the public address. Set together with `tailnet.signin_hosts` (in the file; older images refuse it, so the signing tool leaves both out while empty). |
| `tailnet.signin_hosts` | `[]` | Up to 10 host names (no addresses), normally the single sign-on host only. |
| `settings.url` | `""` | **The image's only operational address** (P194, owner, 7 December 2026): where the thin client fetches its signed settings file (`http://` or `https://`; the signature is the check, so plain HTTP would do too). With it, the Desk address, hosts, printers, control server, consent rules and update address are **not** in the image but in the file (see "The signed settings file"). `""` (development only) writes the profile's values into the image. |
| `settings.keyring_b64` | `""` | Base64 of the public gpg keyring that signs the settings file (a public key, not a secret). Required with `settings.url`. |
| `settings.spare_keyring_b64` | `""` | P222: the same for the settings file: a spare public key, private half offline, in the same keyring as `settings.keyring_b64`. Needs `settings.keyring_b64`. |
| `settings_interval_minutes` | `5` | 1 to 60: how often a running thin client fetches the settings file again (in the file). |
| `support.consent_timeout_seconds` | `30` | 10 to 120: a support request the person has not answered by then is refused (in the file). |
| `support.max_session_minutes` | `60` | 5 to 480: a support session ends by itself after this (in the file). |
| `support.report_minutes` | `60` | 0 to 1440: how often the support report is sent (see "Support report"); 0 = never. Left out of the signed file while it is the default, so images built before 10 December 2026 still take the file. |
| `start_screen.logo_file` | `""` = the built-in logo | The first screen at every start shows a logo coming together from thin vertical lines that flip in from left to right, then the Desk (owner, 7 and 8 December 2026). The logo is **not in the image**: this is a path on the signing computer (relative to the profile) to an `.svg` or `.png` of at most 2 MB. `sign_settings.py` publishes it next to `settings.json` as `logo.svg` or `logo.png` and signs its SHA-256 into the file, so a new logo needs no new image. A logo that does not match is refused and the last good one (or the built-in logo) shows. **The same file is built into the image** (owner, 10 December 2026: "replace the initial unformat splash image"): `thinclient.py render` copies it into the start page's folder as `builtin-logo.svg` or `builtin-logo.png`, so a new or rewritten stick shows the deployment's logo from the first second, before its first settings arrive. Without it, ours (`default-logo.svg`, Unformat) is the built-in one. Keep a client's logo in the private profile, never here. |
| `start_screen.style` | `flip` | `flip`: vertical lines flip in from left to right (owner, 8 December 2026: "60 lines, flip left to right"); `tiles`: square tiles in random order (in the file). |
| `start_screen.grid` | `60` | `flip`: how many lines, 4 to 120; `tiles`: tiles per side, 4 to 24 (in the file). |
| `start_screen.seconds` | `4` | 1 to 10: how long the logo takes to come together (in the file). |
| `start_screen.repeat` | `alternate` | `alternate`: the start screen stays until the next page, and the lines go over the logo again, the other way each time (left to right, right to left, ...); `once`: the logo comes together once and stays (P207; in the file, left out at the default so older images still take it). |
| `boot_menu.seconds` | `5` | 1 to 30 (P218, in the signed file): how long an office desktop's boot menu waits before it starts the default line. The thin client writes it into its TC_DATA's `grubenv` (`menu_seconds`) at the next start or as soon as the settings change; the menu reads it at the following start. Without it, the build's `--menu-seconds` (5). Left out of the signed file at its default, so older images still take the file; images built before P218 refuse a file that carries it, so set it only once every thin client runs a P218 image. |
| `boot_menu.default` | `thinclient` | `thinclient` or `other` (P218, in the signed file): which line of an office desktop's menu starts when nobody chooses. `other` is the first other system the menu found (Windows when the PC has it). While an update's trial is pending the thin client stays the default, so the new version is tried. A stick has no visible menu and ignores both. |
| `web.sites` | `[]` = the Web app is off | P219 (owner, 10 December 2026): 0 to 20 outside sites the "Web" app opens, each `{id, name, url, hosts, icon}`: `id` a lower-case letter, then letters, digits or `-` (up to 32); `name` the tile's text (up to 40 letters, digits, spaces and `.,()&/-`); `url` a plain `https://` address with a host name; `hosts` 1 to 20 host names the site may open, each **with its subdomains** (default: the address's host; no addresses, no private names such as `.local`, never the Desk's own domain, its allowed hosts or the sign-in hosts); `icon` `""` (the Desk and the tiles show the first letter) or an inline `data:image/png`, `svg+xml`, `jpeg` or `webp` base64 address of at most 16 KB. At most 100 host names together. In the file only: **older images refuse a file with a `web` group**, so roll out an image with P219 before adding sites (the signing tool leaves the group out while it holds only defaults). The first list (owner, 10 December 2026): the income tax, GST and e-way bill portals with their subdomains. Other addresses the three sites need (their login, captcha and payment pages) are added with the owner's approval, by an over-the-air settings update. |
| `web.idle_minutes` | `15` | 5 to 240: no key or mouse input in the Web window for this long ends the Web session: the Web browser stops, the Desk comes to the front and has `web.save_seconds` to save the downloads, then everything is wiped (in the file). |
| `web.save_seconds` | `60` | 10 to 300: how long the Desk has to save unsaved downloads after the idle time, before they are deleted with the session (in the file). |
| `web.handover_mb` | `256` | 32 to 1024: the size of the handover folder in memory (files from Drive and the downloads together). One file from Drive is at most 100 MB (fixed, the contract with the Desk) (in the file). |
| `web.memory_max_mb` | `1200` | 400 to 3000: the Web browser's memory ceiling (its unit's `MemoryMax`, and the size of the session's memory folder), so it can never push the Desk out of memory. To be measured on a 4 GB PC on the test VM's virtual PC and on a real thin client (in the file). |
| `web.ports` | `[80, 443]` | 1 to 10 different ports from 1 to 65535: the outside ports the Web browser may reach, over TCP and UDP (UDP 443 is HTTP/3). Everything else, and every address on this machine, the office networks and the private network, is refused by its firewall rule (in the file). |
| `web.pdf_download` | `true` | `true`: a PDF is downloaded (and saved to the person's Drive), never opened in the Web browser (owner, 10 December 2026); `false`: Chromium's PDF viewer opens it (in the file). |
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

**systemd-boot on UEFI PCs (P223, owner, 12 December 2026).** Debian's signed systemd-boot is shim's second stage on
UEFI PCs instead of grub (four high grub advisories were open in December 2026; systemd-boot reads only FAT and its own
files). `thinclient-stick` writes its menu (`loader/entries/`, `loader/loader.conf`) from the state file whenever the
state changes (`tcsdboot.py`); a stick keeps each slot's kernel on TC_EFI (`EFI/thinclient/slots/`), a desktop keeps
them on TC_DATA, which is FAT32 with the XBOOTLDR type. A stick or desktop on grub moves by an update, with grub kept as
a menu line until systemd-boot has started the PC once; where systemd-boot does not start, grub goes back by itself
(`sdboot` in the state file: `on`, `trial`, `failed`, `unsupported`). Every kernel line says which loader started it
(`tc_loader=sdboot`, `grub-efi`, `grub-pc`). The hidden menu opens with Space (Shift on BIOS PCs). Register
THINCLIENT-13. `qemu_stick_test.sh` starts the stick
in a virtual PC with Secure Boot on. Every image has Wi-Fi (`wifi`, on by default).

Limits: Secure Boot checks Debian's loader and kernel, not our system image or the start-up image. Since P221 the
start-up image checks the slot's system against its signed list at every start (below), which stops damage and casual
changes; the checker is on the stick too, so a determined attacker with the stick in hand can still change both. The
protection beyond that is the passkey on the person's phone and the stick's custody.

**Old BIOS PCs and the image check (P221, owner, 11 December 2026).** Every stick also carries GRUB's BIOS loader
(partition 7 `TC_BIOS`, in the gap before partition 1), so a BIOS (MBR) PC with USB first in its boot order starts
it too, with the same menu, slots and updates; its Shift menu adds "This PC's own system". Such a PC runs from the
stick (no install onto MBR disks), without Secure Boot, and without a TPM 2.0 its vault is bound to its hardware IDs
(the support report's `start:` and `vault lock:` lines). Every start checks the slot it starts: each slot keeps the
signed list its update was checked against (`latest.json` and `latest.json.sig`); `build_stick.sh --signed-list DIR`
puts the release's list into a new stick's slot A (sign the list first, then make the stick). Results: `verified`,
`unverified` (no list or no update key: it starts, and its first good start fetches the published list when it is for
that version and the files match) and `refused` (not started: a trial gives way to the good slot, a good slot to the
other one if it checks out, else the PC turns off). `--pmbr-active` makes a stick for a BIOS that wants an active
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
  every file was checked, and attribute 60 is lifted only while it writes. A stick made before P218 gets partition 6
  added in the room after its last partition (the GPT's backup header first moved to the disk's end; no other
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
- **Install mode:** the stick's menu is hidden; holding Space (P223; Shift or Esc on a BIOS PC) while the stick starts shows it, with
  "Install on this PC" and "Remove from this PC" after the thin client (never the default). Both start the good slot's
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
  signed settings `boot_menu.seconds` and `boot_menu.default` (above). Debian's Microsoft-signed shim and grub stay the
  loader (Secure Boot on); Limine and rEFInd were set aside because they are not Microsoft-signed.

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
  `integrations/headscale/approve-thinclient.sh CODE`. Once the 30 days pass (set on the control server), the stick goes to the
  same approval: the code on screen, one command, no new key on the stick. **A PC without a TPM 2.0** binds the vault to
  its hardware fingerprint instead: SHA-256 over its labelled, stable IDs in a fixed order (DMI product UUID, board
  serial, CPU identifier, the first internal disk's serial, the first wired card's permanent address; never RAM),
  placeholder values left out, and a key derived with HKDF-SHA256 from it and a random salt kept on the data partition
  (`vault-salt`, not secret). A PC with fewer than two strong IDs still binds and is flagged `-weak` in its node name.
  The fingerprint vault uses LUKS2's default key stretching (argon2id), so each guess at the IDs is slow. It **binds the
  stick to a PC; it is not a secret**: anyone holding the PC can read its IDs, so a stick stolen together with its PC
  opens. A vault that does not open is tried three times, five seconds apart, before it is wiped, so a busy TPM or a
  passing error does not cost an approval.
- **An office desktop without a stick** (P195): `desktop_in_container.sh` makes a bundle (signed shim and grub, the
  system, `windows/install-thinclient.ps1` and `uninstall-thinclient.ps1`); the installer takes 2 GB of C: for one
  FAT32 partition `TC_DATA`, where the vault is a file (`vault.img`) rather than a partition. **The menu finds TC_DATA
  by the partition's own ID** (`search --fs-uuid`, `live-media=/dev/disk/by-uuid/...`, `tc_data=` for the system's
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
  `--menu-seconds` (default 5, 1 to 30), how long the menu waits before the thin client starts. **A Linux PC**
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
- **The support screen needs the person's consent** (owner, 7 December 2026, replacing "the tag as the only gate").
  `thinclient-vnc-gate` holds the support port on the node's private-network address only (a firewall rule, `nft`,
  table `thinclient_vnc`, also drops it on every interface but `tailscale0`). For each connection it names who asks
  (the connecting node and user, from the private network) and shows the person a prompt over the page: "Support
  wants to see your screen: Accept / Decline". Declined, unanswered within `support.consent_timeout_seconds`, nobody
  at the screen, or a session already running: refused and closed. Accepted: wayvnc starts as the kiosk user on a
  private socket, the connection is joined to it, and a red banner with **End now** shows until the person ends it,
  the administrator disconnects or `support.max_session_minutes` pass. **No VNC password:** the person is the lock;
  the tag and the private network stay the outer gates. Every request and answer is logged (who, device, time,
  answer): the journal and `support-log.jsonl` on the stick's or desktop's `TC_DATA` partition (in memory on a
  network-booted PC). The prompt is our own browser extension (`/usr/share/thinclient/consent-extension`, a fixed
  identity, loaded from the image; `BlockExternalExtensions` refuses extensions placed by other programs); it reaches the gate only through Chromium's native messaging
  (`thinclient-consent-host`, allowed for that extension only) and a socket only the kiosk user's group opens, and its
  buttons count only for a real click (`isTrusted`), so a web page can neither see nor press them. The same extension
  closes a second ordinary window opened from the keyboard (Ctrl+N: a "normal" window no page opened; P194,
  11 December 2026); the Desk's own pop-up windows and links stay. It needs no further permission.
- **The signed settings file** (owner, 7 December 2026): the image holds only `settings.url` and the key that signs
  it. `thinclient-settings once` (before the kiosk and the private network) applies the last good copy and fetches;
  `thinclient-settings-watch` fetches again every `settings_interval_minutes`. A file is applied only when gpgv accepts
  its signature, every setting passes the same checks as here (`rootfs/usr/local/lib/thinclient/tcsettings.py`), and
  its `serial` is not lower than the one in force; only the services whose files changed are restarted (a new Desk
  address restarts the kiosk). The last good copy (file and signature, checked again when read) is kept on `TC_DATA`,
  so a missing or bad file never locks a branch out. Made and signed from the profile by `sign_settings.py`. The
  per-device network key is never in the file or the image.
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

 sway (user kiosk): workspace "desk" (the kiosk browser) and "web" (the Web browser + the bar "web":
 "← Desk", "Close" from thinclient-web-bar); thinclient-web-ctl switches over sway's IPC socket
 (/run/thinclient-sway/ipc.sock); swayidle -> thinclient-web-ctl seat idle / active
```

- **The Desk's calls** (`thinclient-web-helper`, 127.0.0.1:8768, JSON): `GET /web/status`, `POST /web/show`
  (`{"site": id}` or nothing), `POST /web/handover?name=` (the bytes, at most 100 MB), `GET /web/downloads`,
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
  seconds). Saved downloads stay until Close or the wipe.
- **The end:** "Close" in the Web bar stops the browser and brings the Desk to the front; the session is wiped as soon
  as every download is saved (the Desk saves them) or the person chooses at sign-out. The Desk's sign-out
  (`/web/end`), idle (`web.idle_minutes` without input in the Web window, then `web.save_seconds` for the Desk to
  save) and every kiosk start (a browser restart without the sign-out button: unsaved downloads are deleted) wipe
  everything: the browser's whole control group, any process of `tcweb`, both memory folders.
- **The Web browser** (`thinclient-web.service`, user `tcweb`, started by the root service only) sees its own policy
  folder (`/etc/thinclient-web/policy` in place of the kiosk's): the sites' hosts only, `chrome://` and `file://`
  blocked except our tiles page, no developer tools, no printing, PDFs downloaded, downloads into `~/Files`, nothing
  kept. Its sandbox hides the home folders, other users' runtime folders, the printers, the settings, the support
  socket and the stick's data, and gives it a hosts file without the office's names. Its firewall rule (nftables,
  `table inet thinclient_web`, for the user `tcweb` only) allows name lookups through the local resolver and the
  outside world on `web.ports`, and refuses this machine, the office networks and the private network; the unit's
  `IPAddressDeny` is a second layer.
- **Our Web extension** (`/usr/share/thinclient/web-extension`, the only one its policy allows) keeps one window: a
  site may open one second window (a payment or sign-in page) only to an allowed address; Ctrl+N, Ctrl+T, a third
  window or one to another site is closed; a site the Desk asks for while the Web browser runs loads in the first
  window; a blocked page goes back (or to the tiles page).
- **The window side** is behind one small interface, `tcwindow.py` (`show_desk`, `show_web`, `web_running`,
  `web_focused`, `sandbox_socket`, `watch`); the image names its compositor in `/etc/thinclient/build.json`. With
  **sway** (owner, 11 December 2026; labwc was the alternative): "Web" runs `workspace web; bar web mode dock`, "← Desk"
  and Close run `bar web mode invisible; workspace desk`, over sway's IPC socket, as root. The bar is invisible on the
  Desk and without sites. Every new window is placed by the user its program runs as (sway reads the process from the
  socket, so a program cannot pretend): the Web user's go to the Web workspace and are never full screen (the policy's
  `FullscreenAllowed: false` too), the kiosk's stay on the Desk, anything else is closed. A support request brings
  the Desk to the front first (`thinclient-vnc-gate`), so the consent prompt is seen. With cage (older images) the Web
  app is unavailable.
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
  so the Desk saves the Web app's downloads within seconds while the Web workspace is in front.

## Build, try and roll out

The steps, roles and what to do when a PC does not start are in the SOP,
[`docs/sop/thin-client-image.md`](../../docs/sop/thin-client-image.md). In short:

```
sudo integrations/thinclient/build_in_container.sh --profile PROFILE.json --out OUT
sudo integrations/thinclient/stick_in_container.sh --out OUT --version VERSION       # the stick image: the one download
sudo integrations/thinclient/qemu_stick_test.sh ...                                   # the stick in a virtual PC, Secure Boot on
```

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
- Bluetooth phone sign-in on real hardware and real adapters; the two real printers (driverless printing is
  expected to work but not checked against these models).
- Our own copy of the Debian snapshot (rule "Our own copy of every upstream").

## Licenses

Debian (live-boot, mmdebstrap, CUPS, BlueZ, systemd), Chromium, sway (with swaybar, swayidle and swaybg; MIT),
squashfs-tools and QEMU (testing only). cage (MIT) was the kiosk's compositor until 11 December 2026. iPXE and
dnsmasq belonged to the retired network boot. Licences and tracking: `docs/open-source.json`. The image contains Debian packages under their
own licences; their copyright files are kept in the image (`/usr/share/doc/*/copyright`) and `packages.txt` lists
the exact versions. This module's own files are under the repository's licence (AGPL-3.0-or-later).

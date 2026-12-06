# Diskless thin clients (P166)

## Purpose

A PC with no disk starts from the office network and shows one full-screen browser on the Desk. The whole system
runs in memory, so every start is a clean machine and nothing is kept when it is switched off.

*Status: first trial (owner's go, 2 December 2026). Built and booted (legacy BIOS and UEFI) in a virtual machine on
the test VM; not yet on the office's boot server or the trial PC. See "What is not done yet".*

Development of this module is assisted by AI agents (see the repository README).

## How it works

```
PC network boot ──DHCP──> office router (addresses only, untouched)
        │      ──PXE───> boot server, dnsmasq proxy-DHCP: "load undionly.kpxe (BIOS) / ipxe.efi (UEFI) over TFTP"
        ▼
iPXE ──PXE again (user class iPXE)──> dnsmasq: "http://<boot server>/thinclient/boot.ipxe"
        │
        ▼  HTTP: boot.ipxe -> <version>/vmlinuz + initrd.img
Linux + live-boot ──HTTP fetch=──> <version>/filesystem.squashfs (kept compressed in memory, changes in memory)
        │
        ▼
systemd -> thinclient-kiosk.service: user "kiosk" -> cage -> Chromium --kiosk on the Desk address
           thinclient-printers: CUPS queues by fixed address (driverless IPP Everywhere)
```

- **System:** Debian 13 (trixie), built by `build.sh` with `mmdebstrap` from a pinned snapshot of the Debian
  archive (`snapshot.debian.org`), so one profile and one commit give the same package versions. Packages are
  installed without "recommends"; manuals, documentation (except the copyright files) and translations are left out.
- **In-memory boot: Debian's `live-boot`** with `fetch=`. Chosen over mkosi: live-boot's initramfs downloads the
  squashfs over plain HTTP and keeps it **compressed** in memory, with a memory overlay for changes. mkosi's simplest
  in-memory form is one large initrd that the kernel unpacks **uncompressed** into memory (about three times the
  size), which matters on a 4 GB machine; its other forms need a disk or a second boot stage of our own.
  live-boot is part of Debian, maintained with it and covered by the same snapshot.
- **Kiosk:** `cage` (a Wayland compositor that shows exactly one program full-screen) runs Chromium for the
  unprivileged user `kiosk` (no password, no shell). cage is started without `-s`, so there is no switching to a
  text console; logind has no consoles (`NAutoVTs=0`), every getty, the debug shell and Ctrl+Alt+Del are masked,
  root is locked, magic SysRq is off. When the browser is closed, cage ends and systemd starts a fresh one.
- **Browser:** started with `--kiosk`, its profile in `~/.browser` (memory) and **wiped at every start**.
  Managed policy (`/etc/chromium/policies/managed/thinclient.json`): only the allowed hosts open
  (`URLBlocklist *`, `URLAllowlist`), no developer tools, extensions, password manager, sign-in to Chromium, guest
  or extra profiles. Print preview and the PDF viewer stay allowed (printing needs them).
- **Sign-in: by the person's phone only** (owner, 2 December 2026: a USB security key "is not an option. it can
  be exchanged more easily than a personal phone"). The passkey stays on the phone; Chromium's own "use a phone"
  sign-in shows a QR code and checks that the phone is near over Bluetooth: `bluez` is installed and the
  `bluetooth` service enabled (setting `bluetooth`), and the kiosk user is in the `bluetooth` group. USB Bluetooth
  adapters need firmware: by default the image carries Debian's Bluetooth firmware for Realtek, Intel, MediaTek,
  Qualcomm/Atheros and the Broadcom chips Debian ships (`firmware_packages`, below). Allowing only phones is a rule
  of the sign-in service, not of the thin client (see the guide).
- **Printing:** CUPS, no discovery (no Avahi, no cups-browsed). `thinclient-printers` creates each queue from the
  profile with `lpadmin -m everywhere` (driverless IPP Everywhere at `ipp://<address>/ipp/print`). A printer that
  does not answer yet (asleep, off) gets a placeholder queue that is listed but **refuses jobs with a clear reason**;
  a timer retries until it answers. No HP drivers: if driverless printing fails on a printer, that is a question for
  the owner, not something to add here.
- **Network and time:** systemd-networkd (DHCP on every wired port), systemd-resolved, systemd-timesyncd. The kiosk
  waits up to `time_wait_seconds` (15) for the clock and up to 30 seconds for the network, never longer.
- **Downloads (P190):** the browser downloads into `~/Downloads` in memory (`DownloadDirectory`, no prompt). The helper
  `thinclient-downloads` (service `thinclient-downloads`, user `kiosk`, `127.0.0.1:8765` only) lists finished files and
  serves or removes them for the Desk page, and only for the Desk's own address (`/etc/thinclient/desk-origin`,
  rendered from `desk_url`) with the header `X-Thinclient: 1`. The Desk hands each file to Drive (see the Desk guide).
  Files over 512 MB and partial files are never listed. `AuthSchemes` is `negotiate`, so the browser never shows its own
  username and password box (our sign-in uses tokens).
- **Logs:** the journal is in memory (32 MB at most). `thinclient-report` writes one line about memory and the
  browser two minutes after start and every ten minutes (for the trial's memory measurements).

## Contents

| File | What it is |
|---|---|
| `thinclient.py` | Checks a profile (defaults and ranges below) and renders the image's and boot server's files. `check` / `render`. Never prints the profile's values. |
| `build.sh` | The build (root, Debian or Ubuntu host with `mmdebstrap`, `squashfs-tools`, `python3`, `debian-archive-keyring`). |
| `customize.sh` | Called by `build.sh` inside the new system: kiosk user, services, masks, boot loaders, kernel-module trim, initramfs, package list. |
| `build_in_container.sh` | Runs `build.sh` in a pinned `debian:trixie-slim` container; the host needs only Docker. |
| `install_boot_server.sh`, `remove_boot_server.sh` | Install or update the boot service on a boot server from a copied build folder (only `dnsmasq-base`, the two units and their files; records what it did), and the way back. |
| `qemu_netboot_test.sh` | Tries a built image in a virtual machine that boots from a virtual office network (router, proxy-DHCP, TFTP, nginx, QEMU 4 GB). |
| `profile.example.json` | Example profile, reserved names and addresses only. |
| `templates/` | iPXE script, dnsmasq configuration and unit, nginx snippet, browser launcher. |
| `rootfs/` | Fixed files copied into the system (kiosk, printer and status services, PAM, logind, journald, sysctl, network, initramfs). |

Build output (`--out DIR`, mode 700, because the image holds the profile's private values):

```
DIR/<version>/vmlinuz, initrd.img, filesystem.squashfs, boot.ipxe, packages.txt, build-info.json, SHA256SUMS
DIR/tftp/undionly.kpxe, ipxe.efi           (Debian's ipxe package, same snapshot)
DIR/server/dnsmasq-thinclient.conf, thinclient-dnsmasq.service, nginx-thinclient.conf
```

The version is `<UTC date>-<commit>` unless `--version` is given.

## Requirements

- **Build host:** Linux with Docker (`build_in_container.sh`), or a Debian or Ubuntu host with `mmdebstrap`,
  `squashfs-tools`, `python3` and `debian-archive-keyring` (`build.sh` as root); about 4 GB of free disk while
  building; internet access to the Debian snapshot.
- **Boot server:** a Linux server on the same network as the PCs with dnsmasq and nginx (or another TFTP server
  for the two boot loaders); the office router is not changed.
- **Thin client:** x86-64, 4 GB memory (8 GB recommended), network boot in the firmware (legacy PXE or UEFI with
  Secure Boot off), a wired network card; a Bluetooth adapter (built in or USB) for phone sign-in.
- **Virtual-machine test:** Docker and `/dev/kvm` on the build host.

## Reuse

The module stands alone: it needs nothing else from this repository. Copy `integrations/thinclient/`, write a
profile from `profile.example.json` (any https address as `desk_url`, your own printers and boot server), build,
and set up the boot server as below. The browser policy, the package list and the kiosk are generic; nothing in the
module is specific to our Desk except the address in the profile.

## Configuration

The profile is a JSON file. The real one, with the Desk address, the boot server and the printers' addresses, is
**private** (the operations repository's deployment profiles) and never enters this repository. Every setting has a
default (in `thinclient.py`, `DEFAULTS`) and a range checked before anything is built; an unknown setting is an error.

| Setting | Default | Range and meaning |
|---|---|---|
| `desk_url` | `https://desk.example.com/` | The page the browser opens. `https://` only, no user name or password. |
| `allowed_hosts` | `[]` = the Desk's domain and its subdomains | 0 to 50 host names (`*.` allowed) the browser may open; everything else is blocked. Add the sign-in, mail, Drive and chat hosts if they are on another domain. |
| `language` | `en-US` | Browser language, such as `en-US`. |
| `timezone` | `UTC` | `UTC` or `Area/City`. |
| `keyboard_layout` | `us` | XKB layout, optionally with a variant: `de(nodeadkeys)`. |
| `ntp_servers` | `[]` = Debian's pool | 0 to 4 host names or IPv4 addresses. |
| `display_scale` | `1.0` | 0.5 to 3.0, for small or very large screens. |
| `silent_printing` | `false` | `true` prints straight to the default printer without the print dialog (`--kiosk-printing`). |
| `bluetooth` | `true` | Installs and enables BlueZ for phone sign-in (QR code). |
| `printers` | `[]` | 0 to 8 printers: `name` (letter, then letters, digits, `-`, `_`; up to 32), `address` (host name or IPv4), `path` (default `/ipp/print`), `description` and `location` (up to 80 characters). |
| `default_printer` | `""` = the first printer | The name of one of the printers. |
| `printer_retry_seconds` | `60` | 15 to 3600: how often a printer that has not answered yet is tried again. |
| `time_wait_seconds` | `15` | 0 to 120: how long the kiosk waits for the network clock before it starts (sign-in and HTTPS need a right clock; an old PC's own clock may be wrong). `0` does not wait. |
| `debian.suite` | `trixie` | Only `trixie` for now. |
| `debian.snapshot` | `20261201T000000Z` | The snapshot.debian.org time the packages are taken from (`YYYYMMDDTHHMMSSZ`); `""` uses the live mirror (not reproducible). Move it forward for security updates. |
| `debian.mirror_base` | `https://snapshot.debian.org/archive` | Where the snapshot is read from (for our own copy later). |
| `firmware_packages` | `["firmware-realtek", "firmware-iwlwifi", "firmware-mediatek", "firmware-atheros", "firmware-misc-nonfree", "bluez-firmware", "firmware-intel-graphics", "firmware-amd-graphics"]` | 0 to 16 of Debian's firmware packages: those eight, `firmware-intel-misc`, `firmware-brcm80211`, `firmware-bnx2`, `firmware-netxen`, and the processor microcode updates `intel-microcode` and `amd64-microcode` (not in the default: they are loaded early from the start-up image and fix processor flaws; the owner decides). The default covers the screen (Intel `i915`/`xe` display and power firmware; AMD `amdgpu` and `radeon`, which show nothing without it) and Bluetooth for Realtek (`rtl_bt`), Intel (`ibt-*`), MediaTek (`BT_RAM_CODE_*`), Qualcomm/Atheros (`qca/`, `ar3k/`) and the Broadcom chips Debian ships (old BCM203x, BCM43430/4345 and one USB chip, 0a5c:6410). Debian has no firmware for most USB Broadcom dongles (BCM20702, BCM20703): they work on their built-in firmware or not at all. When `kernel/drivers/net/wireless` is dropped (default), the Wi-Fi firmware in these packages is removed again. |
| `extra_packages` | `[]` | 0 to 20 more Debian packages (for example `fonts-noto-core` for more scripts). Remote-access tools and terminals are refused. |
| `compression` | `xz` | `xz` (smallest), `zstd` (faster to unpack) or `gzip`. |
| `drop_module_dirs` | sound; TV, radio and camera drivers (`media/usb`, `media/pci`, `media/dvb-frontends`, `media/tuners`, `media/radio`, `media/test-drivers`); InfiniBand, wireless, ISDN, staging | 0 to 20 kernel-module folders left out of the image. Network, graphics, input, USB, Bluetooth, ACPI, platform, I2C and video drivers cannot be dropped, nor `media/cec`, `media/rc` and `media/mc` (every real graphics driver needs `cec`). Before dropping, the build reads Debian's module dependency list and stops when a needed driver depends on a dropped module. |
| `boot.server` | `192.0.2.10` | The boot server's address on the office network (IPv4 recommended: iPXE asks DNS otherwise). |
| `boot.subnet` | `192.0.2.0/24` | The office network, /8 to /30: dnsmasq's proxy range and nginx's allow list. |
| `boot.http_path` | `/thinclient` | Where nginx serves the images. |
| `boot.http_root` | `/srv/thinclient/http` | The folder behind it. |
| `boot.tftp_root` | `/srv/thinclient/tftp` | The TFTP folder with `undionly.kpxe` and `ipxe.efi`. |
| `boot.dnsmasq_tftp` | `true` | `false` when another TFTP server on the boot server (for example the phones') already serves that folder. |
| `boot.interface` | `""` = every interface | The boot server's office interface, such as `eth0`. |
| `boot.allowed_macs` | `[]` = any PC that asks for a network boot | 0 to 500 MAC addresses: only these machines get the boot answer. |
| `boot.retry_seconds` | `30` | 5 to 600: iPXE's wait before trying again when the image cannot be loaded. |
| `boot.menu_seconds` | `3` | 0 to 30: how long the boot menu waits before it starts the normal entry. The second entry, "Thin client (show messages)", starts without the quiet screen: systemd's status lines and every log line, the kiosk's own errors too, on the screen (still no login). `0`: no menu, always the normal entry. |
| `boot.http_port` | `80` | 1 to 65535, not 22, 53, 67, 68, 69, 443 or 4011: the port of the images' own nginx (`thinclient-http`). Pick one no other service on the boot server uses. |
| `boot.firewall` | `none` | `none`, or `iptables`: each boot service opens its own ports (DHCP 67, PXE 4011, TFTP 69 and `boot.tftp_ports`, the HTTP port) for the office network in a chain of its own while it runs, and removes it when it stops. For a host whose firewall drops by default. |
| `boot.tftp_ports` | `[50000, 50049]` | First and last port, 1024 to 65535, at most 1000: the ports TFTP transfers answer from after the request on port 69 (what a firewall opens). |
| `boot.serial_log` | `false` | `true` sends the kernel and journal messages to the serial port (for the virtual-machine test). It never opens a login. |

## Build, try and roll out

The steps, roles and what to do when a PC does not start are in the SOP,
[`docs/sop/thin-client-image.md`](../../docs/sop/thin-client-image.md). In short:

```
sudo integrations/thinclient/build_in_container.sh --profile PROFILE.json --out OUT
sudo integrations/thinclient/qemu_netboot_test.sh --out OUT --version VERSION     # test profile, see the script
```

On the boot server (Debian packages `dnsmasq-base` and `nginx`; neither one's own service is used): `OUT/tftp/*`
into `boot.tftp_root`; `OUT/VERSION/` into `boot.http_root/VERSION/`; the link `boot.http_root/boot.ipxe ->
VERSION/boot.ipxe` picks the version every PC gets at its next start (switching the link back is the rollback);
`OUT/server/dnsmasq-thinclient.conf`, `thinclient-http.conf` and (with `boot.firewall` `iptables`)
`thinclient-firewall` to `/etc/thinclient/`; `thinclient-dnsmasq.service` and `thinclient-http.service` to
`/etc/systemd/system/`. The images get an nginx instance of their own on `boot.server:boot.http_port`, so a web
server already on the host (for example a phone system's) is not touched. `nginx-thinclient.conf` is the same
location block, for including in an existing nginx instead.

The dnsmasq configuration is **proxy-DHCP only**: it never hands out addresses (the router does) and the renderer
never writes a normal DHCP range, `dhcp-authoritative` or DHCP options (tested). Run it as its own instance
(`thinclient-dnsmasq.service`), not inside another dnsmasq's configuration, because it switches DNS off (`port=0`).

## Tests

- `tests/test_thinclient.py` (offline, in `python tools/run_unit_tests.py`): the profile's defaults and ranges, the
  rendered kiosk, browser policy, printers, iPXE script and build settings, the dnsmasq configuration staying
  proxy-DHCP only, and that no address or host other than reserved ones appears in the module or in what the
  defaults and the example render.
- `qemu_netboot_test.sh`: the built image booted from a virtual office network in QEMU (see the SOP).

## Measurements

First tried build, 2 December 2026 (QEMU with KVM on the test VM, 4 GB, 2 processors; details in
`docs/decisions.md`, "Thin clients: the first image"):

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

- **Plain HTTP and TFTP on the office network.** The image is not signed yet: someone on the office network could
  answer in place of the boot server. TFTP and HTTP are reachable from the office network only (nginx allow list);
  signing (iPXE `imgverify`) is a later step.
- **Someone at the keyboard during start-up** can interrupt iPXE (Ctrl+B) and change the start command, as they
  could boot their own USB stick on any PC. The thin client holds no data and no saved sign-in; the protection is
  the passkey, which stays on the person's phone.
- **Debian's `ipxe.efi` is not signed for Secure Boot:** switch Secure Boot off on UEFI PCs (old PCs usually boot
  in legacy mode anyway).
- **Fonts:** DejaVu and Liberation cover Latin, Greek, Cyrillic, Arabic and Hebrew; Chinese, Japanese, Korean and
  Indian scripts show as boxes unless a font is added through `extra_packages` (for example `fonts-noto-core`).
- **Bluetooth phone sign-in on Linux** works in Chromium with BlueZ but has mixed reports; to be measured on the
  trial PC with a USB Bluetooth adapter.

## What is not done yet

- Setting up the boot server on the phone system's server (P167) and the office's first PC (P166 trial).
- Bluetooth phone sign-in on real hardware and real adapters; the two real printers (driverless printing is
  expected to work but not checked against these models).
- Image signing; our own copy of the Debian snapshot and the ipxe package (rule "Our own copy of every upstream").
- Branch routers as boot servers (P48).

## Licenses

Debian (live-boot, mmdebstrap, CUPS, BlueZ, systemd, ipxe), Chromium, cage, dnsmasq, nginx, squashfs-tools and
QEMU (testing only). Licences and tracking: `docs/open-source.json`. The image contains Debian packages under their
own licences; their copyright files are kept in the image (`/usr/share/doc/*/copyright`) and `packages.txt` lists
the exact versions. This module's own files are under the repository's licence (AGPL-3.0-or-later).

# Thin clients

## 1. What it is for, and who uses it

Office desks that need only the Desk get a PC **without a disk**. At every start it loads a small Debian system
from the office network into memory and shows one full-screen browser on the Desk. Nothing is kept on the PC; a
restart gives a clean machine. People sign in with the passkey on their own phone (QR code, Bluetooth nearness) and
print to the office printers.

| Role | Uses it for |
|:--|:--|
| Office staff | the Desk, mail, Drive and chat in the browser; printing |
| Operator | building, trying and rolling out images; the boot server |
| Owner | the go for a new image on the office's PCs; printers, browser rules and packages |

*Status: trial (P166). The office's boot server runs on the phone system's server since 2 December 2026 and answers
every office PC that starts from the network; the PCs open the **test** Desk for now. Checked with network-boot
probes from the office network; no real PC has started from it yet.*

## 2. Setting it up from scratch

1. **Private profile:** copy `integrations/thinclient/profile.example.json` into the operations repository's
   deployment profiles and fill in:
   - `desk_url` (the Desk's https address) and, if sign-in, mail, Drive or chat are on another domain, `allowed_hosts`;
   - `printers` (name, address, model, place for each; give each printer a DHCP reservation first) and
     `default_printer`;
   - `boot.server` (the boot server's office address), `boot.subnet` (the office network);
   - `boot.dnsmasq_tftp` `false` if the boot server already runs a TFTP server (the phones') for that folder;
   - `boot.allowed_macs` if only listed PCs may start this way (the office leaves it empty: every office PC);
   - on a server that already runs other services: `boot.interface`, `boot.http_port` (a free port) and
     `boot.firewall` `iptables` if its firewall drops by default.
2. **Build** on a Linux host with Docker: `sudo integrations/thinclient/build_in_container.sh --profile <profile>
   --out <folder>` (about 7 minutes, 4 GB of disk).
3. **Try** the same commit with the test profile in the virtual machine (`qemu_netboot_test.sh`, BIOS and UEFI),
   as in the SOP.
4. **Boot server** (a Linux server on the office network; the office router is not changed): install Debian's
   `dnsmasq-base` (the program only; never the `dnsmasq` package, whose own service would answer DNS) and `nginx`,
   then:
   1. `<folder>/tftp/undionly.kpxe` and `ipxe.efi` into `boot.tftp_root` (default `/srv/thinclient/tftp`);
   2. `<folder>/<version>/` into `boot.http_root/<version>/` (default `/srv/thinclient/http`), and the link
      `boot.http_root/boot.ipxe` to `<version>/boot.ipxe`;
   3. `server/dnsmasq-thinclient.conf`, `thinclient-http.conf` and (with `boot.firewall`) `thinclient-firewall` into
      `/etc/thinclient/`; `server/thinclient-dnsmasq.service` and `thinclient-http.service` into
      `/etc/systemd/system/`;
   4. `systemctl daemon-reload && systemctl enable --now thinclient-dnsmasq thinclient-http`.
   The images get an nginx of their own on their own port; a web server already on the host is not touched.
5. **The PC:** in the firmware, network boot first (legacy PXE, or UEFI with Secure Boot off); a wired cable; a
   Bluetooth adapter (built in or USB) for the phone sign-in. A PC that should keep starting its own system puts its
   disk before the network in the firmware's boot order.
6. **Check:** the PC shows the Desk full-screen, a passkey sign-in from a phone works, a test page prints on each printer, and
   after a restart the browser is empty again.

### Candidate PCs (owner, 6 December 2026; none tried yet)

The owner asked about the **HP t640** (go, 6 December) and the **Dell Wyse 5070**. Both are used or refurbished
business thin clients. Neither has been started from our image: a specification from memory is not a test. Until a
unit passes the check in step 6 (and the list below), it is a candidate, not a supported PC.

| PC | What is expected (to verify on the unit) | Watch for |
|:--|:--|:--|
| HP t640 | AMD Ryzen Embedded R1505G (2 cores, 4 threads), AMD graphics (open driver), network boot in the firmware | 2 cores are enough for one Chromium; 4 GB of memory is too little for a diskless image (8 GB); the firmware's password; Secure Boot off; the power adapter (HP's own) is included |
| Dell Wyse 5070 | Intel Celeron or Pentium (4 cores), Intel graphics (open driver), network boot in the firmware, a Bluetooth card only on some units | the Bluetooth card (the phone sign-in needs one; otherwise a USB adapter); the firmware's password on units that ran the vendor's thin-client system; memory at least 4 GB (8 GB better) |

Before ordering a batch, one unit of each model passes: it starts from the network (legacy PXE or UEFI), shows the
Desk full-screen, the QR sign-in works with the phone's Bluetooth, a test page prints, a restart leaves an empty
browser, and the firmware setup is not locked. A PC that fails is recorded here with the reason.

A single PC cannot serve several users with their own screens, keyboards and mice (one graphics chip, one set of
inputs; virtual machines do not split a graphics output). One PC per person is the design.

## 3. The workflow

- **Every morning:** a person switches the PC on. In under a minute (plus the download: about 4 s on a 1 Gbit/s
  network, 35 s on 100 Mbit/s) the Desk is on the screen. They sign in with the passkey on their phone: the PC shows a QR code, the phone scans it and must be near
  (Bluetooth).
- **During the day:** only the browser exists. Closing it (Alt+F4) opens a fresh, empty one. Pages outside the
  allowed hosts show "blocked by administrator".
- **Printing:** the browser's print dialog lists the office printers. A printer that was asleep when the PC
  started is listed but refuses jobs with "The printer has not answered yet"; the PC tries again every
  `printer_retry_seconds` (60) and the printer works as soon as it answers.
- **Leaving:** switching off or restarting the PC ends every session on it and forgets everything.
- **A new image** (security fix, changed printer): the operator builds, tries, and with the owner's go switches the
  link; every PC gets it at its next start. Rolling back is switching the link back.
- **A PC that does not start:** the table in the SOP, by what the screen shows.

## 4. The rules (logic)

- Thin clients run **Debian 13**, cut down and built by us (owner, 2 December 2026, "debian as recommended";
  decision log). Alpine is the alternative on record.
- **Kiosk only**, "browser in kiosk mode, nothing else" (owner, 2 December 2026): no shell, no console, no login
  prompt, an unprivileged user without a password, the browser's profile wiped at every start.
- At the office the PCs start from the **phone system's server**; a **proxy-DHCP** answers only the boot request and
  the **ISP's router stays untouched** (owner, 2 December 2026). Branches use their router's boot server (P48).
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
| `templates/dnsmasq-thinclient.conf.template` | Proxy-DHCP and TFTP; never hands out addresses (tested) |
| `templates/nginx-thinclient.conf.template` | The images over HTTP, for the office network only |
| `templates/boot.ipxe.template` | iPXE: kernel, start-up image, `fetch=` of the system image; retries |
| `qemu_netboot_test.sh` | The virtual office network and QEMU boot test |

Settings (all in the private profile; defaults and ranges in the module README): `desk_url`, `allowed_hosts`,
`language`, `timezone`, `keyboard_layout`, `ntp_servers`, `display_scale`, `silent_printing`, `bluetooth`,
`printers`, `default_printer`, `printer_retry_seconds` (60, 15 to 3600), `time_wait_seconds` (15, 0 to 120),
`debian.*`, `firmware_packages`, `extra_packages`, `compression`, `drop_module_dirs`, `boot.*`. The operator
changes them through the private profile and a new image; the owner decides on printers, hosts and packages.

Tests: `tests/test_thinclient.py`.

**Downloads and the way home (P190, 5 December 2026):** a person's downloads are saved into their Drive folder
`Downloads` (see the Desk guide); the browser shows no login box; **Alt+Home** returns to the Desk from any page (the
browser's home page is the Desk). If a page ever fills the screen with no way back, tell the person to press Alt+Home.

## 6. SOPs and related guides

- SOP: [thin-client image](../sop/thin-client-image.md) (build, try, roll out, roll back, a PC that will not start).
- Guides: [Sign-in](sign-in.md) (passkeys), [The Desk](desk-portal.md).
- Work items: P166 (thin clients), P167 (the phone system's server), P48 (branch routers).

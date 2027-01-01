#!/usr/bin/env python3
"""Thin clients (P166): check a deployment profile and render the image files from it (the USB stick, the Windows desktop option).

    python3 thinclient.py check  --profile PROFILE.json
    python3 thinclient.py render --profile PROFILE.json --out DIR [--version VERSION]

`render` writes these into DIR:
  rootfs/     files copied over the Debian system before it is packed (kiosk, browser policy, printers, network)
  build.env   the shell variables build.sh reads (suite, mirrors, packages, compression); values are shell-quoted
  stick-cmdline.txt   the kernel command line of the stick and the desktop option
  boot-name.txt       the name on the boot menu and the PC's boot list (always "Thin Client", 15 December 2026)

Every setting has a default (DEFAULTS) and a checked range (check_profile). Addresses and the Desk address come
from the private profile only; the defaults and the example use reserved names (example.com, .example, 192.0.2.x).
"""
import argparse
import base64
import binascii
import copy
import ipaddress
import json
import os
import re
import shlex
import sys
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / 'templates'
STATIC = HERE / 'rootfs'
SELF_UNINSTALL = 'usr/local/share/thinclient/linux/uninstall-thinclient.sh'   # P265: thinclient-install's SELF_BUNDLE
# The runtime settings rules live inside the image (P194: a signed settings file); the build uses the same module.
sys.path.insert(0, str(STATIC / 'usr/local/lib/thinclient'))
sys.dont_write_bytecode = True   # never a cache file inside the image's own folder
import tcsettings  # noqa: E402
sys.dont_write_bytecode = False

# One place for every default (owner's rule: every setting has a default and limits).
DEFAULTS = {
    # P235 (owner, 13 December 2026): the Universal Client, one image for every company. The image then carries no
    # company: no settings address or key, no Desk, printers, private network, update address or logo, and its name
    # is "Universal Client". Each device enrols at its first start (thinclient-enrol). Our own update key stays.
    'universal': False,
    'desk_url': 'https://desk.example.com/',
    # The name on the PC's boot list and boot menu (P206, owner, 10 December 2026: the boot showed the thin client's
    # name; it should show the deployment's own). Ours by default (branding/unformat/brand.json "name"); a client's
    # name comes from its private profile only.
    'brand_name': 'Unformat',
    'allowed_hosts': [],            # empty: the Desk's domain and its subdomains
    # The locale (owner, 22 December 2026: "build 'locale' as configurable item with default set to india"): india or
    # uk (tcsettings.LOCALES); it gives the browsers' language and the time zone. language and timezone, when set, win;
    # '' = the locale's. Before 22 December 2026 the defaults were en-US and UTC.
    'locale': 'india',
    'language': '',
    'timezone': '',
    'keyboard_layout': 'us',
    'ntp_servers': [],              # empty: Debian's pool
    'display_scale': 1.0,
    'silent_printing': False,
    'bluetooth': True,
    'update_url': '',               # the stick's update address (https folder with latest.json); '' = no updates
    'update_max_kbps': 512,         # how fast the stick fetches an update (0: no limit), so a branch line is not taken
    'update_keyring_b64': '',       # the public key(s), base64 of a gpg keyring, that sign latest.json
    # P222 (owner, 11 December 2026): a spare public key, its private half kept offline. Built into the same keyring, so
    # an update signed with it is accepted; if the key above is lost or leaks, the spare signs the update that changes
    # the keys, and no stick needs rewriting.
    'update_spare_keyring_b64': '',
    'stick': False,                 # the image starts from a USB stick (P166): disk drivers in the start-up image
    # Wi-Fi drivers, firmware and the start-up password page. On by default (owner, 7 December 2026): a PC without a
    # cable showed a blank screen on a stick built without it.
    'wifi': True,
    'printers': [],
    'default_printer': '',          # empty: the first printer
    'printer_retry_seconds': 60,
    # How long the start waits for the network clock (0: not at all). 5 (owner, 7 December 2026: "booting took very
    # long"): a PC without a cable waited the whole time before its Wi-Fi page.
    'time_wait_seconds': 5,
    'debian': {
        'suite': 'trixie',
        'snapshot': '20261201T000000Z',
        'mirror_base': 'https://snapshot.debian.org/archive',
    },
    # Bluetooth for phone sign-in on USB and built-in adapters (owner, 2 December 2026: "add firmware for all common
    # chips, intel mediatek broadcom"): Realtek, Intel, MediaTek, Qualcomm/Atheros and the Broadcom chips Debian has.
    'firmware_packages': ['firmware-realtek', 'firmware-iwlwifi', 'firmware-mediatek', 'firmware-atheros',
                          'firmware-misc-nonfree', 'bluez-firmware',
                          # Broadcom Wi-Fi (brcmfmac, brcmsmac; owner, 8 December 2026: a laptop's Wi-Fi did not work).
                          'firmware-brcm80211',
                          # The screen: Intel's display and power firmware, and AMD's, without which amdgpu and
                          # radeon cards show nothing (first office PC, 2 December 2026).
                          'firmware-intel-graphics', 'firmware-amd-graphics',
                          # Laptop built-in microphones (owner, 22 December 2026: "go as recommended"): most Intel
                          # laptops from about 2020 and some AMD ones record through the SOF audio DSP (sound/soc),
                          # which loads its firmware and topology from this package.
                          'firmware-sof-signed'],
    'extra_packages': [],
    # zstd (7 December 2026): the stick is read as the system runs, and zstd unpacks several times faster than xz on
    # an older PC, for an image about 15 percent larger.
    'compression': 'zstd',
    # Never all of kernel/drivers/media: every real graphics driver needs its cec module (through
    # drm_display_helper); dropping it left the first office PC without a screen (2 December 2026).
    # Sound and USB cameras stay (owner, 22 December 2026: "make sure cam, mic, speaker work. we might use matrix voice
    # calls and video conference in future"): before, all of kernel/sound and kernel/drivers/media/usb were left out,
    # so no PC and no desk had a speaker, a microphone or a webcam driver. Left out now: the USB TV-tuner drivers;
    # kept: the PCs' own sound (HDA), USB headsets (sound/usb) and USB webcams (media/usb/uvc, gspca). The
    # system-on-chip sound drivers (sound/soc: SOF, the laptops' digital microphones, with sound/hda/ext and the
    # SoundWire bus in drivers/soundwire) stay too since the same day (owner: "go as recommended"), with their firmware
    # (firmware-sof-signed, above): without them a newer laptop's built-in microphone had no driver.
    'drop_module_dirs': ['kernel/drivers/media/usb/dvb-usb', 'kernel/drivers/media/usb/dvb-usb-v2',
                         'kernel/drivers/media/usb/em28xx', 'kernel/drivers/media/usb/cx231xx',
                         'kernel/drivers/media/usb/pvrusb2', 'kernel/drivers/media/usb/au0828',
                         'kernel/drivers/media/pci',
                         'kernel/drivers/media/dvb-frontends', 'kernel/drivers/media/tuners',
                         'kernel/drivers/media/radio', 'kernel/drivers/media/test-drivers',
                         'kernel/drivers/infiniband', 'kernel/drivers/net/wireless', 'kernel/drivers/isdn',
                         'kernel/drivers/staging'],
    # P194 (owner, 7 December 2026): every image carries the private-network client and a screen-sharing (VNC) server,
    # built in for every route, no switch. The node joins only when a login server is set and a single-use key is
    # given (the stick's data partition); VNC listens only on the node's private-network address.
    'tailnet': {
        'login_server': '',          # the control server (Headscale), https://; '' = the node never joins
        'hostname_prefix': 'thinclient',   # the node's name: prefix and the end of the network card's address
        'vnc_port': 5900,            # the VNC port on the private-network address only
        # P193: sign-in through the sign-in gate once joined (see tcsettings); '' and [] = off
        'signin_address': '',
        'signin_hosts': [],
    },
    # P194 (owner, 7 December 2026): the image holds no operational values. With a settings address, the image carries
    # only that address and the public key that signs the file; the Desk, hosts, printers, control server, consent
    # rules and update address come from the signed file (made from this profile by `thinclient.py settings` and
    # signed by sign_settings.py). Without one (development only), the profile's values are written into the image.
    'settings': {
        'url': '',                   # the signed settings file's address (http or https; the signature is the check)
        'keyring_b64': '',           # base64 of the gpg keyring with the public key that signs it
        'spare_keyring_b64': '',     # P222: a spare public key, private half offline; built into the same keyring
    },
    'support': {
        'consent_timeout_seconds': 30,   # an unanswered support request is refused after this
        'max_session_minutes': 60,       # a support session ends by itself after this
        'report_minutes': 60,            # how often the support report is sent (0 = never; see tcsettings)
    },
    'settings_interval_minutes': 5,  # how often the thin client fetches its settings file again
    'settings_safety_minutes': 60,   # P374: the same with the LS_broadcast nudge (see tcsettings); 5 to 240
    # The first screen (owner, 7 December 2026). logo_file: the logo to publish with the signed settings (a path on the
    # signing computer, relative to the profile; an .svg or .png up to 2 MB); '' = the built-in logo. sign_settings.py
    # copies it next to settings.json and signs its SHA-256 into the file, so a new logo needs no new image.
    'start_screen': {
        'logo_file': '',
        'style': 'flip',             # 'flip' (lines flip in from left to right) or 'tiles'
        'grid': 60,                  # flip: lines, 4 to 120; tiles: tiles per side, 4 to 24
        'seconds': 4,                # how long the logo takes to come together, 1 to 10
        # P207 (owner, 10 December 2026): the start screen stays until the sign-in page, and the lines go over the logo
        # again and again, the other way each time. 'alternate' (left to right, right to left, ...) or 'once'.
        'repeat': 'alternate',
    },
    # P218: the office desktop's boot menu (in the signed file; see tcsettings): how long it waits (0 to 30 seconds;
    # P249: 0, the default, keeps it hidden until Space is held) and which line starts when nobody chooses
    # ('thinclient', or 'other': the first other system found).
    'boot_menu': {
        'seconds': 5,               # 20 December 2026: the 5-second start screen next to another system
        'default': 'thinclient',
        'stick_seconds': 3,         # P313: a stick's "Press Space for the start menu" screen (0 to 10)
    },
    'boot': {
        'serial_log': False,        # also show the kernel and journal on the serial port (a virtual PC's test)
        # P219: sway draws with the processor (wlroots' pixman renderer), for a virtual PC without a GPU. Test images
        # only: it needs serial_log on too; real thin clients pick their renderer themselves (a PC without a working
        # GPU driver falls back to pixman by itself).
        'software_render': False,
    },
    # P219: the "Web" app (sites, idle time, sizes, ports); defaults and ranges in tcsettings. No sites = off.
    'web': copy.deepcopy(tcsettings.DEFAULTS['web']),
    # P236: what this machine gives the personal profile (memory, its folder's size, ports, extension sources); who may
    # use it and when are the company's ERP settings.
    'personal': copy.deepcopy(tcsettings.DEFAULTS['personal']),
    # P247: touchpads as on Windows (tap to click, natural scrolling); defaults and ranges in tcsettings.
    'touchpad': copy.deepcopy(tcsettings.DEFAULTS['touchpad']),
    # P251: the monitor goes off after screen_off_minutes without input (0 to 120; 0 = never), and the PC powers off
    # after poweroff_minutes at the sign-in page with nobody signed in (0 to 1440; 0 = never). Defaults in tcsettings.
    'power': copy.deepcopy(tcsettings.DEFAULTS['power']),
    # P258: "Later" on the update notice hides it for update.remind_hours (1 to 24). Defaults in tcsettings.
    'update': copy.deepcopy(tcsettings.DEFAULTS['update']),
    # The clock: how long each start waits for the internet time before it asks our server (5 to 600 s). Defaults in
    # tcsettings.
    'clock': copy.deepcopy(tcsettings.DEFAULTS['clock']),
    # The session lock: Lock in the menu, the lock after lock.idle_minutes without input (1 to 120, default 15), the time an
    # unlock may take, and the phone-app unlock switch (off). Defaults and ranges in tcsettings.
    'lock': copy.deepcopy(tcsettings.DEFAULTS['lock']),
    # The camera and the microphone without a question: the Desk's host and these hosts (each exactly, each one of
    # ours, at most 10), for example the chat's. [] = the Desk's host only. Checks in tcsettings.
    'media': copy.deepcopy(tcsettings.DEFAULTS['media']),
    # P422: signing in on a computer with a code from the phone: both switches off, the minimum signal (-90 to -50
    # dBm, default -75). Defaults and checks in tcsettings.
    'phone_signin': copy.deepcopy(tcsettings.DEFAULTS['phone_signin']),
    # P279: the build VM, off by default (switch, thin clients, shares, disk size); defaults and ranges in tcsettings.
    'builds': copy.deepcopy(tcsettings.DEFAULTS['builds']),
    # P287: the admins' SSH public keys: SSH on the private-network address only, root by key only. None: nothing
    # listens. Defaults and checks in tcsettings.
    'admin': copy.deepcopy(tcsettings.DEFAULTS['admin']),
    # P281: the PC as a small host for up to 4 desk VMs (switch, memory floor, number of desks, each desk's memory,
    # pinned seats). Defaults and ranges in tcsettings.
    'host': copy.deepcopy(tcsettings.DEFAULTS['host']),
    # P308: files to and from ordinary LocalSend apps while a person is signed in (receive, send, the size limit,
    # the file types, who may send). Defaults and ranges in tcsettings.
    'localsend': copy.deepcopy(tcsettings.DEFAULTS['localsend']),
    # P309: USB ports for keyboards, mice, printers, sound, network and Bluetooth only; sticks blocked (switch, owner
    # only, and the classes allowed). Defaults and checks in tcsettings.
    'usb': copy.deepcopy(tcsettings.DEFAULTS['usb']),
}

# The packages every image has (fixed: what the thin client is). The profile can only add firmware and a short
# list of extras.
CORE_PACKAGES = [
    'linux-image-amd64', 'live-boot', 'initramfs-tools', 'busybox', 'wget', 'tzdata',
    'systemd-sysv', 'systemd-resolved', 'systemd-timesyncd', 'udev', 'dbus', 'libpam-systemd',
    'ca-certificates', 'sway', 'chromium', 'libegl-mesa0', 'libgl1-mesa-dri', 'xkb-data',
    'swayidle',   # P219 (owner, 11 December 2026): sway replaces cage; swayidle counts the Web app's idle time
    'fonts-dejavu-core', 'fonts-liberation',
    'cups', 'cups-client', 'cups-filters', 'zstd',
    'python3',   # the download helper (P190)
    'gpgv',      # checks the signed settings file and the stick's updates (P194, P166); not pulled in by itself
    'wayvnc', 'nftables',   # P194: screen sharing for support, on the private network only; its firewall rule
    # P194 (owner, 7 December 2026): the stick's node state is encrypted and sealed to the PC's TPM 2.0.
    'cryptsetup-bin', 'systemd-cryptsetup', 'e2fsprogs', 'ethtool',   # ethtool: the card's permanent address (no TPM)
    'libtss2-esys-3.0.2-0t64', 'libtss2-rc0t64', 'libtss2-mu-4.0.1-0t64', 'libtss2-tcti-device0t64', 'libtss2-tctildr0t64',
    # P366 (owner, 23 December 2026: "steps 3 and 4 on from day 1"): the thin client proves itself with the PC's TPM
    # (its endorsement key, an attestation key, a quote, the credential's activation): tpm2-tools, BSD-3-Clause
    'tpm2-tools',
    # P218: the stick's install mode (a GPT, an EFI partition, the firmware's boot entry) and its TC_INSTALL drive
    'gdisk', 'efibootmgr', 'dosfstools',
    # P287 (owner, 17 December 2026: "dont limit yourself. those are company owned computers"): the admins' SSH, on the
    # private-network address only and by key only (thinclient-ssh), and what tc-diag reads (lspci, dmidecode)
    'openssh-server', 'pciutils', 'dmidecode',
    # P308: LocalSend's certificate is made by openssl at the PC's first start (already pulled in by ca-certificates;
    # named so it stays when that changes)
    'openssl',
    # P222: before new boot files go in, sbverify checks that this PC's firmware keys would start them
    'sbsigntool',
    # P235: the Universal Client reads its enrolment QR code from a camera frame (ZXingReader); zxing-cpp, Debian 13
    'zxing-cpp-tools',
    # P281 (owner, 16-17 December 2026): one image that adapts to the PC: on a PC installed on its disk with
    # virtualization, each desk is a thin client in a VM. QEMU for x86 (also the build VM's, P279) and its screen
    # module (GTK and SDL displays, virgl); Recommends are never installed.
    'qemu-system-x86', 'qemu-system-gui',
    # P309 (owner, 20 December 2026: "let digital signature keys (usb) work", then "all go" for the smart-card software):
    # the smart-card service and its USB CCID driver, and OpenSC's PKCS#11 module, which the kiosk's Chromium loads from
    # its NSS database (the launcher writes it), so a token's certificate can sign in and sign where a site uses the
    # browser's own certificate store. pcscd brings polkitd (access for the active session only). Not the OpenSC tools.
    'pcscd', 'libccid', 'opensc-pkcs11',
]
# P194: the private-network client is not in Debian. The publisher's static build, pinned by version and checked
# against the SHA-256 the publisher lists beside it (https://pkgs.tailscale.com/stable/).
TAILSCALE = {'version': '1.104.4', 'sha256': '624ea093d47d62cf56f17b8332d74b8decda4a1faa610ebc60a1de334b2b3dc9',
             'base': 'https://pkgs.tailscale.com/stable'}
# Debian packages built by us (owner, 24 December 2026: "b", build the fixed tpm2-tss ourselves). Debian 13 has
# tpm2-tss 4.1.3-1.2, with upstream advisories (three high) fixed in 4.1.4 and later, and no fixed trixie build. Our
# 4.1.7 build (packages/tpm2-tss: Debian's own packaging on the signed upstream tag, by build-debs.sh) replaces every
# installed package of that source in the base (customize-base.sh), each .deb checked against its SHA-256 here, and
# the base refuses an image holding any other version of the source. Retire when Debian 13 ships 4.1.4 or later
# (docs/upstream-customizations.md THINCLIENT-24).
OWN_DEBS = {
    'tpm2-tss': {'version': '4.1.7-0unformat1~deb13', 'folder': 'packages/tpm2-tss', 'files': {
        'libtss2-esys-3.0.2-0t64_4.1.7-0unformat1~deb13_amd64.deb':
            '00038f83922be845e712bd38f41eb6dc7703d9bbd10b2a25589e2fda59c753dc',
        'libtss2-fapi1t64_4.1.7-0unformat1~deb13_amd64.deb':
            'db03934c7383bdbf18e679cc78c27ce9fcf9f3c0ed25b25084ef530d3f6e4721',
        'libtss2-mu-4.0.1-0t64_4.1.7-0unformat1~deb13_amd64.deb':
            'e039ed4b5b3bb7f6be0d255cb6ea7d31a965a2c02d49bd9c6cdc581afb671be3',
        'libtss2-rc0t64_4.1.7-0unformat1~deb13_amd64.deb':
            '035d2e67bd3c6217682ac735bcfa4b951d187118a54de1b4d7e870a7ec8782c8',
        'libtss2-sys1t64_4.1.7-0unformat1~deb13_amd64.deb':
            '0112afa24a1958ebc11204217830f55379857026b482938bccda47b2ba20432f',
        'libtss2-tcti-cmd0t64_4.1.7-0unformat1~deb13_amd64.deb':
            'f0d7cb833d29f1fce77b733857b4ca3079641c5f2cee1e7bcfaab27bd685f24f',
        'libtss2-tcti-device0t64_4.1.7-0unformat1~deb13_amd64.deb':
            '10d0aff8ea69383a2a59200a15b79736562635b562317aa6f60cb22615451ce5',
        'libtss2-tcti-libtpms0t64_4.1.7-0unformat1~deb13_amd64.deb':
            '0de7062a8857a3c6898b1d209d18731d23e483f0f7ed8b695a661b0a6a70ed50',
        'libtss2-tcti-mssim0t64_4.1.7-0unformat1~deb13_amd64.deb':
            '760d4b7208cc74b0adcfe8fe8de3c6849f5eceef0fe2b9570314b3810cc7b4f0',
        'libtss2-tcti-spi-helper0t64_4.1.7-0unformat1~deb13_amd64.deb':
            '4e28601f9a4e713ee9786afff0c337589c0d85899cb9b6c8430bdc5b9bf7318b',
        'libtss2-tcti-swtpm0t64_4.1.7-0unformat1~deb13_amd64.deb':
            '2928e6e95bef125df0f01723b1bb5a51ea043ac6cbedcfe3623675886a0b6ff3',
        'libtss2-tctildr0t64_4.1.7-0unformat1~deb13_amd64.deb':
            '1cd2e2309d4d4841b997cbe9659ccf92cd2e0df4c08ee937c02655257746dcb9',
    }},
}
TAILNET_RESERVED_PORTS = {41641}
COMPOSITOR = 'sway'   # the kiosk's compositor (thinclient-kiosk.service; owner, 11 December 2026: sway replaces cage)
HOSTNAME_PREFIX = re.compile(r'^[a-z][a-z0-9-]{0,30}$')
BLUETOOTH_PACKAGES = ['bluez']
# P248 (owner, 14 December 2026): usb_modeswitch switches a USB Wi-Fi adapter out of its "driver CD" mode (a small disk
# with its Windows driver; Realtek's is 0bda:1a2b, which the kernel's usb-storage ignores on purpose so usb_modeswitch
# can switch it). Debian 13's usb-modeswitch-data has the rule; without the two packages such an adapter never shows.
WIFI_PACKAGES = ['iwd', 'wireless-regdb', 'usb-modeswitch', 'usb-modeswitch-data']
# The start-up image is built with the small network driver set (MODULES=netboot in its initramfs settings). A stick needs the drivers that make a USB disk
# and its file systems visible (the first virtual-PC test found the stick as a USB device, never as a disk).
STICK_MODULES = ['scsi_mod', 'sd_mod', 'usb_storage', 'uas', 'xhci_hcd', 'xhci_pci', 'ehci_hcd', 'ehci_pci',
                 'ohci_hcd', 'ohci_pci', 'uhci_hcd', 'ahci', 'nvme', 'ext4', 'vfat', 'nls_cp437', 'nls_ascii',
                 'crc32c_generic'] + [
    # P233: a PC's own disk, erased and written with the stick's layout, starts the system from it. Old office PCs
    # run their disk on an IDE or a SATA controller in IDE (legacy) mode, which ahci does not drive (found on a
    # virtual PC, 13 December 2026: live-boot found no medium on the PC's own IDE disk); cheap PCs have eMMC; virtual
    # PCs have virtio. A module the kernel does not have is skipped by update-initramfs.
    'ata_piix', 'ata_generic', 'pata_acpi', 'pata_amd', 'pata_atiixp', 'pata_jmicron', 'pata_via', 'sata_nv',
    'sata_sil', 'sata_sis', 'sata_via', 'sata_promise', 'mmc_block', 'sdhci_pci', 'sdhci_acpi', 'virtio_blk',
    'virtio_scsi'] + [
    # P270 (owner, 15 December 2026: "add vmd driver to next update"): disks behind Intel VMD (shown in Windows as
    # "Intel(R) ... RST Premium Controller") are seen only once the vmd driver is loaded; without it the installers
    # listed no disk. Also loaded in the running system (rootfs/etc/modules-load.d/thinclient-disks.conf). Older RST
    # "remapping" (2017-2020 PCs) has no Linux driver: those PCs still need the BIOS set to AHCI.
    'vmd']
FIRMWARE_ALLOWED = {'firmware-realtek', 'bluez-firmware', 'intel-microcode', 'amd64-microcode', 'firmware-atheros', 'firmware-iwlwifi', 'firmware-misc-nonfree',
                    'firmware-intel-misc', 'firmware-mediatek', 'firmware-brcm80211', 'firmware-amd-graphics',
                    'firmware-intel-graphics', 'firmware-bnx2', 'firmware-netxen', 'firmware-sof-signed'}
SUITES = {'trixie': {'security': 'trixie-security', 'updates': 'trixie-updates'}}
COMPRESSION = {'xz': '-comp xz -Xbcj x86 -b 1M', 'zstd': '-comp zstd -Xcompression-level 19 -b 1M',
               'gzip': '-comp gzip -b 1M'}

LIMITS = {
    'allowed_hosts': (0, 50), 'ntp_servers': (0, 4), 'printers': (0, 8), 'printer_retry_seconds': (15, 3600),
    'time_wait_seconds': (0, 120), 'display_scale': (0.5, 3.0), 'firmware_packages': (0, 16), 'extra_packages': (0, 20),
    'drop_module_dirs': (0, 20),
}

HOST = re.compile(r'^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$')
HOST_PATTERN = re.compile(r'^(\*\.)?' + HOST.pattern[1:])
PRINTER_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_-]{0,31}$')
PACKAGE = re.compile(r'^[a-z0-9][a-z0-9+.-]{1,62}$')
SNAPSHOT = re.compile(r'^\d{8}T\d{6}Z$')
# The boot name goes into the boot menu (in double quotes), sed and bcdedit: no quote, $, \, & or |.
BRAND_NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$')
LANGUAGE = re.compile(r'^[a-z]{2,3}(-[A-Z]{2})?$')
TIMEZONE = re.compile(r'^(UTC|[A-Z][A-Za-z_]+(/[A-Z][A-Za-z0-9_+-]+){1,2})$')
LAYOUT = re.compile(r'^[a-z]{2,8}(\([a-z0-9_-]{1,20}\))?$')
PATH = re.compile(r'^/[A-Za-z0-9._/-]{1,120}$')
MODULE_DIR = re.compile(r'^kernel/(sound(/[a-z0-9_/-]+)?|drivers/[a-z0-9_/-]+|net/[a-z0-9_/-]+)$')
VERSION = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
# Network boot was retired on 7 December 2026 (see the decision log): a profile may still carry these old keys, and they are ignored.
RETIRED_BOOT_KEYS = {'server', 'subnet', 'http_path', 'http_root', 'tftp_root', 'dnsmasq_tftp', 'interface', 'allowed_macs',
                     'retry_seconds', 'menu_seconds', 'http_port', 'firewall', 'tftp_ports'}
KEEP_MODULE_DIRS = ('kernel/drivers/net/ethernet', 'kernel/drivers/gpu', 'kernel/drivers/hid', 'kernel/drivers/usb',
                    'kernel/drivers/bluetooth', 'kernel/net/bluetooth', 'kernel/drivers/media/cec',
                    'kernel/drivers/media/rc', 'kernel/drivers/media/mc', 'kernel/drivers/video',
                    'kernel/drivers/acpi', 'kernel/drivers/platform', 'kernel/drivers/i2c',
                    'kernel/drivers/pci/controller')   # P270: vmd (disks behind Intel VMD)


UNIVERSAL_NAME = 'Universal Client'   # P235: the product's name (brand_name) for the Universal profile
# The boot menus' and the PC's boot entry's name (owner, 15 December 2026: "its not <company> until its enrolled"):
# the same on every image, whatever brand_name says. Replaces P206's brand-named boot entries (10 December 2026).
BOOT_NAME = 'Thin Client'
# What a company profile sets and a Universal Client image must not carry (P235): each comes from the enrolment.
UNIVERSAL_REFUSED = ('update_url', 'printers', 'default_printer', 'allowed_hosts')


class ProfileError(ValueError):
    pass


def merged(profile):
    """The profile over the defaults (one level deep for the debian and boot groups)."""
    out = copy.deepcopy(DEFAULTS)
    unknown = set(profile) - set(DEFAULTS) - {'_comment'}
    if unknown:
        raise ProfileError('unknown settings: ' + ', '.join(sorted(unknown)))
    for key, value in profile.items():
        if key == '_comment':
            continue
        if key in ('debian', 'boot', 'tailnet', 'settings', 'support', 'start_screen', 'boot_menu', 'web', 'personal',
                   'touchpad', 'power', 'update', 'builds', 'admin', 'host', 'localsend', 'usb', 'clock', 'lock',
                   'media', 'phone_signin'):
            if not isinstance(value, dict):
                raise ProfileError(key + ' must be an object')
            if key == 'boot':   # network boot is retired: its old keys are ignored, not an error
                value = {k: v for k, v in value.items() if k not in RETIRED_BOOT_KEYS}
            # settings removed from the thin client (tcsettings.RETIRED, such as lock.phone_unlock): ignored, not an error
            value = {k: v for k, v in value.items() if k not in tcsettings.RETIRED.get(key, ())}
            extra = set(value) - set(DEFAULTS[key])
            if extra:
                raise ProfileError(f'unknown {key} settings: ' + ', '.join(sorted(extra)))
            out[key].update(value)
        else:
            out[key] = value
    if out['wifi'] is True:   # Wi-Fi drivers and their firmware stay in the image
        out['drop_module_dirs'] = [d for d in out['drop_module_dirs'] if d != 'kernel/drivers/net/wireless']
    return out


def _host_ok(text):
    """A host name or an IPv4 address."""
    if not isinstance(text, str):
        return False
    try:
        ipaddress.IPv4Address(text)
        return True
    except ValueError:
        return bool(HOST.match(text.lower())) and not text.replace('.', '').isdigit()


def _count(errors, name, value, kind=list):
    if not isinstance(value, kind):
        errors.append(f'{name} must be a {kind.__name__}')
        return False
    low, high = LIMITS[name]
    if not low <= len(value) <= high:
        errors.append(f'{name}: {low} to {high} entries')
        return False
    return True


def check_profile(profile):
    """Return the complete settings, or raise ProfileError listing every problem."""
    s = merged(profile)
    errors = []

    desk = urlsplit(s['desk_url']) if isinstance(s['desk_url'], str) else None
    if not desk or desk.scheme != 'https' or not desk.hostname or not _host_ok(desk.hostname) or desk.username \
            or desk.password or any(c in s['desk_url'] for c in ' "\'\\<>`$'):
        errors.append('desk_url must be a plain https:// address')
    if s['update_url']:
        upd = urlsplit(s['update_url']) if isinstance(s['update_url'], str) else None
        if not upd or upd.scheme != 'https' or not upd.hostname or not _host_ok(upd.hostname) or upd.username \
                or upd.password or upd.query or upd.fragment or any(c in s['update_url'] for c in ' "\'\\<>`$'):
            errors.append('update_url must be a plain https:// folder address')
        if not s['update_keyring_b64']:
            errors.append('update_url needs update_keyring_b64 (the public key that signs the updates)')
    if not isinstance(s['update_max_kbps'], int) or isinstance(s['update_max_kbps'], bool) \
            or not 0 <= s['update_max_kbps'] <= 1000000:
        errors.append('update_max_kbps must be a whole number from 0 to 1000000')
    for name in ('update_keyring_b64', 'update_spare_keyring_b64'):
        if s[name] and not _keyring_ok(s[name]):
            errors.append(name + ' must be base64 of a keyring up to 64 KB')
    if s['update_spare_keyring_b64'] and not s['update_keyring_b64']:
        errors.append('update_spare_keyring_b64 needs update_keyring_b64 (the spare is kept beside the key in use)')
    if _count(errors, 'allowed_hosts', s['allowed_hosts']):
        for h in s['allowed_hosts']:
            if not isinstance(h, str) or not HOST_PATTERN.match(h.lower()):
                errors.append(f'allowed_hosts: {h!r} is not a host name (a leading "*." is allowed)')
    if not isinstance(s['brand_name'], str) or not BRAND_NAME.match(s['brand_name']):
        errors.append('brand_name: a letter or digit, then letters, digits, space, . _ ( ) + - (up to 32)')
    if s['locale'] not in tcsettings.LOCALES:
        errors.append('locale must be one of ' + ', '.join(sorted(tcsettings.LOCALES)))
    if not isinstance(s['language'], str) or (s['language'] and not LANGUAGE.match(s['language'])):
        errors.append('language must look like en-IN, or be "" (the locale\'s)')
    if not isinstance(s['timezone'], str) or (s['timezone'] and not TIMEZONE.match(s['timezone'])):
        errors.append('timezone must be UTC or Area/City, or "" (the locale\'s)')
    if not isinstance(s['keyboard_layout'], str) or not LAYOUT.match(s['keyboard_layout']):
        errors.append('keyboard_layout must be an XKB layout such as us or de(nodeadkeys)')
    if _count(errors, 'ntp_servers', s['ntp_servers']):
        for h in s['ntp_servers']:
            if not _host_ok(h):
                errors.append(f'ntp_servers: {h!r} is not a host name or IPv4 address')
    scale = s['display_scale']
    if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not \
            LIMITS['display_scale'][0] <= scale <= LIMITS['display_scale'][1]:
        errors.append('display_scale: 0.5 to 3.0')
    for flag in ('silent_printing', 'bluetooth', 'wifi', 'stick'):
        if not isinstance(s[flag], bool):
            errors.append(flag + ' must be true or false')

    names = []
    if _count(errors, 'printers', s['printers']):
        for i, p in enumerate(s['printers']):
            if not isinstance(p, dict):
                errors.append(f'printers[{i}] must be an object')
                continue
            extra = set(p) - {'name', 'address', 'path', 'description', 'location'}
            if extra:
                errors.append(f'printers[{i}]: unknown keys ' + ', '.join(sorted(extra)))
            name = p.get('name')
            if not isinstance(name, str) or not PRINTER_NAME.match(name):
                errors.append(f'printers[{i}].name: a letter, then letters, digits, - or _ (up to 32)')
            elif name in names:
                errors.append(f'printers[{i}].name: {name} is used twice')
            else:
                names.append(name)
            if not _host_ok(p.get('address')):
                errors.append(f'printers[{i}].address must be a host name or IPv4 address')
            p.setdefault('path', '/ipp/print')
            if not isinstance(p['path'], str) or not PATH.match(p['path']):
                errors.append(f'printers[{i}].path must start with / (default /ipp/print)')
            for text in ('description', 'location'):
                p.setdefault(text, '')
                if not isinstance(p[text], str) or len(p[text]) > 80 or re.search(r'[^\w .,()/-]', p[text]):
                    errors.append(f'printers[{i}].{text}: up to 80 letters, digits, spaces and .,()/-')
    if s['default_printer'] and s['default_printer'] not in names:
        errors.append('default_printer must be the name of one of the printers')
    retry = s['printer_retry_seconds']
    if isinstance(retry, bool) or not isinstance(retry, int) or not \
            LIMITS['printer_retry_seconds'][0] <= retry <= LIMITS['printer_retry_seconds'][1]:
        errors.append('printer_retry_seconds: 15 to 3600')
    wait = s['time_wait_seconds']
    if isinstance(wait, bool) or not isinstance(wait, int) or not \
            LIMITS['time_wait_seconds'][0] <= wait <= LIMITS['time_wait_seconds'][1]:
        errors.append('time_wait_seconds: 0 to 120')

    deb = s['debian']
    if deb['suite'] not in SUITES:
        errors.append('debian.suite: one of ' + ', '.join(SUITES))
    if deb['snapshot'] != '' and (not isinstance(deb['snapshot'], str) or not SNAPSHOT.match(deb['snapshot'])):
        errors.append('debian.snapshot: a snapshot.debian.org time such as 20261201T000000Z, or "" for the live mirror')
    base = urlsplit(deb['mirror_base']) if isinstance(deb['mirror_base'], str) else None
    if not base or base.scheme not in ('http', 'https') or not base.hostname or base.query or base.username:
        errors.append('debian.mirror_base must be an http(s) address')
    if _count(errors, 'firmware_packages', s['firmware_packages']):
        for f in s['firmware_packages']:
            if f not in FIRMWARE_ALLOWED:
                errors.append(f'firmware_packages: {f!r} is not one of ' + ', '.join(sorted(FIRMWARE_ALLOWED)))
    if _count(errors, 'extra_packages', s['extra_packages']):
        for pkg in s['extra_packages']:
            if not isinstance(pkg, str) or not PACKAGE.match(pkg):
                errors.append(f'extra_packages: {pkg!r} is not a Debian package name')
            elif pkg in ('openssh-server', 'xterm', 'foot', 'getty', 'sudo', 'dropbear', 'xwayland'):
                errors.append(f'extra_packages: {pkg} would give a way into the machine; not allowed')
    if s['compression'] not in COMPRESSION:
        errors.append('compression: one of ' + ', '.join(COMPRESSION))
    if _count(errors, 'drop_module_dirs', s['drop_module_dirs']):
        for d in s['drop_module_dirs']:
            if not isinstance(d, str) or not MODULE_DIR.match(d) or '..' in d:
                errors.append(f'drop_module_dirs: {d!r} must be kernel/sound(/...), kernel/drivers/... or kernel/net/...')
            elif any(d == k or d.startswith(k + '/') or k.startswith(d + '/') for k in KEEP_MODULE_DIRS):
                errors.append(f'drop_module_dirs: {d} holds drivers the thin client needs (network, screen, '
                              'keyboard, USB, Bluetooth)')

    tn = s['tailnet']
    if tn['login_server']:
        ls = urlsplit(tn['login_server']) if isinstance(tn['login_server'], str) else None
        if not ls or ls.scheme != 'https' or not ls.hostname or not _host_ok(ls.hostname) or ls.username \
                or ls.password or ls.query or ls.fragment or ls.path not in ('', '/') \
                or any(c in tn['login_server'] for c in ' "\'\\<>`$'):
            errors.append('tailnet.login_server must be a plain https:// address (or "" for no join)')
    if not isinstance(tn['hostname_prefix'], str) or not HOSTNAME_PREFIX.match(tn['hostname_prefix']):
        errors.append('tailnet.hostname_prefix: a lower-case letter, then letters, digits or - (up to 31)')
    vp = tn['vnc_port']
    if isinstance(vp, bool) or not isinstance(vp, int) or not 1024 <= vp <= 65535 or vp in TAILNET_RESERVED_PORTS:
        errors.append('tailnet.vnc_port: 1024 to 65535, not 41641')
    errors.extend(tcsettings.signin_errors(tn))

    st = s['settings']
    if st['url']:
        if not tcsettings.plain_url(st['url'], schemes=('https', 'http')):
            errors.append('settings.url must be a plain http(s):// address of the signed settings file')
        if not st['keyring_b64']:
            errors.append('settings.url needs settings.keyring_b64 (the public key that signs the settings)')
    for name in ('keyring_b64', 'spare_keyring_b64'):
        if st[name] and not _keyring_ok(st[name]):
            errors.append(f'settings.{name} must be base64 of a keyring up to 64 KB')
    if st['spare_keyring_b64'] and not st['keyring_b64']:
        errors.append('settings.spare_keyring_b64 needs settings.keyring_b64 (the spare is kept beside the key in use)')
    try:   # the operational part goes through the same checks as on the thin client
        errors += tcsettings.signin_allowed_errors(tcsettings.check(operational(s)))   # P198: the render only
    except tcsettings.SettingsError as exc:
        errors += [line.strip() for line in str(exc).splitlines()[1:]]

    if not isinstance(s['boot']['serial_log'], bool):
        errors.append('boot.serial_log must be true or false')
    if not isinstance(s['boot']['software_render'], bool):
        errors.append('boot.software_render must be true or false')
    elif s['boot']['software_render'] and s['boot']['serial_log'] is not True:
        errors.append('boot.software_render is for a virtual PC\'s test image only: turn boot.serial_log on with it')

    errors.extend(universal_errors(profile, s))

    if errors:
        raise ProfileError('the thin-client profile has problems:\n  ' + '\n  '.join(errors))
    if s['universal'] is True and s['brand_name'] == DEFAULTS['brand_name']:
        s['brand_name'] = UNIVERSAL_NAME
    if not s['allowed_hosts']:
        host = desk.hostname.lower()
        parts = host.split('.')
        s['allowed_hosts'] = [host if len(parts) <= 2 or _is_ip(host) else '.'.join(parts[1:])]
    s['default_printer'] = s['default_printer'] or (names[0] if names else '')
    return s


def universal_errors(profile, s):
    """P235: a Universal Client image carries no company. Its profile names no settings address or key, no Desk, no
    private network, no update address, no printers and no logo: each device learns them at enrolment."""
    if not isinstance(s['universal'], bool):
        return ['universal must be true or false']
    if not s['universal']:
        return []
    errors = []
    for key in UNIVERSAL_REFUSED + ('desk_url',):
        if key in profile:
            errors.append(f'universal: {key} comes from the enrolment, not the image')
    st = s['settings']
    if st['url'] or st['keyring_b64'] or st['spare_keyring_b64']:
        errors.append('universal: the settings address and key come from the enrolment, not the image')
    if s['tailnet']['login_server'] or s['tailnet']['signin_address'] or s['tailnet']['signin_hosts']:
        errors.append('universal: the private network comes from the enrolment, not the image')
    if s['start_screen']['logo_file']:
        errors.append("universal: the company's logo comes from the enrolment; the image shows ours")
    return errors


def _is_ip(text):
    try:
        ipaddress.IPv4Address(text)
        return True
    except ValueError:
        return False


def fill(template_text, values):
    """Replace {{name}} markers; every marker must be known and none may remain."""
    def one(match):
        key = match.group(1)
        if key not in values:
            raise KeyError('template marker without a value: ' + key)
        return str(values[key])
    out = re.sub(r'\{\{([a-z_]+)\}\}', one, template_text)
    if '{{' in out or '}}' in out:
        raise ValueError('a template marker was left unfilled')
    return out


def kernel_args(s, version, messages=False, stick=True):
    """The kernel command line of the stick and the desktop option (grub adds live-media). The stick reads its system
    from its slot as it runs (no toram, 7 December 2026: copying the whole system into memory first made the start slow;
    the stick stays in anyway, it holds TC_DATA). The desktop menu adds toram itself: its system sits on TC_DATA, which
    must be free for the vault file. Version and stick stay in the signature for the callers. messages=True is the "show messages" entry: no quiet, systemd's status lines,
    and every log line (the kiosk's own errors too) on the screen; it never opens a login."""
    args = ['boot=live', 'components', 'live-media-path=/live', 'sysrq_always_enabled=0', 'nosplash']
    if messages:
        args += ['loglevel=6', 'systemd.show_status=1', 'systemd.journald.forward_to_console=1']
    else:
        args += ['quiet', 'loglevel=3', 'vt.global_cursor_default=0']
    if s['boot']['serial_log']:
        args += ['console=tty0', 'console=ttyS0,115200n8']
        if not messages:
            args.append('systemd.journald.forward_to_console=1')
    return ' '.join(args)


def _keyring_ok(value):
    try:
        return isinstance(value, str) and len(base64.b64decode(value, validate=True)) <= 65536
    except (ValueError, binascii.Error):
        return False


def keyring_with_spare(main, spare):
    """Base64 of one gpg keyring holding the key in use and the spare (P222): gpgv accepts a signature by either."""
    if not spare:
        return main
    return base64.b64encode(base64.b64decode(main) + base64.b64decode(spare)).decode('ascii')


def operational(s):
    """The operational part of a profile: what the signed settings file carries (P194)."""
    return {
        'desk_url': s['desk_url'], 'allowed_hosts': list(s['allowed_hosts']), 'locale': s['locale'],
        'language': s['language'], 'timezone': s['timezone'],
        'keyboard_layout': s['keyboard_layout'], 'display_scale': s['display_scale'],
        'silent_printing': s['silent_printing'], 'printers': copy.deepcopy(s['printers']),
        'default_printer': s['default_printer'], 'printer_retry_seconds': s['printer_retry_seconds'],
        'update_url': s['update_url'], 'update_max_kbps': s['update_max_kbps'], 'boot_server': '',
        'tailnet': dict(s['tailnet']), 'support': dict(s['support']),
        'settings_interval_minutes': s['settings_interval_minutes'],
        'settings_safety_minutes': s['settings_safety_minutes'],
        'start_screen': {'logo': '', 'logo_sha256': '', 'style': s['start_screen']['style'],
                         'grid': s['start_screen']['grid'], 'seconds': s['start_screen']['seconds'],
                         'repeat': s['start_screen']['repeat']},
        'boot_menu': dict(s['boot_menu']),
        'web': copy.deepcopy(s['web']),
        'personal': copy.deepcopy(s['personal']),
        'touchpad': dict(s['touchpad']),
        'power': dict(s['power']),
        'update': dict(s['update']),
        'clock': dict(s['clock']),
        'lock': dict(s['lock']),
        'media': copy.deepcopy(s['media']),
        'phone_signin': dict(s['phone_signin']),
        'builds': copy.deepcopy(s['builds']),
        'admin': copy.deepcopy(s['admin']),
        'host': copy.deepcopy(s['host']),
        'localsend': copy.deepcopy(s['localsend']),
        'usb': copy.deepcopy(s['usb']),
    }


def chromium_flags(s):
    return tcsettings.chromium_flags(tcsettings.check(operational(s)))


def chromium_policy(s):
    return tcsettings.chromium_policy(tcsettings.check(operational(s)), wifi=s['wifi'])


def printers_conf(s):
    return tcsettings.printers_conf(tcsettings.check(operational(s)))


def packages(s):
    out = list(CORE_PACKAGES)
    if s['bluetooth']:
        out += BLUETOOTH_PACKAGES
    if s['wifi']:
        out += WIFI_PACKAGES
    out += s['firmware_packages'] + s['extra_packages']
    seen, unique = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return unique


def sources(s):
    deb, suite = s['debian'], s['debian']['suite']
    base = deb['mirror_base'].rstrip('/')
    comps = 'main non-free-firmware'
    if deb['snapshot']:
        opt = '[check-valid-until=no] '
        main = f"{base}/debian/{deb['snapshot']}"
        sec = f"{base}/debian-security/{deb['snapshot']}"
    else:
        opt, main, sec = '', 'http://deb.debian.org/debian', 'http://deb.debian.org/debian-security'
    return [f'deb {opt}{main} {suite} {comps}',
            f"deb {opt}{main} {SUITES[suite]['updates']} {comps}",
            f"deb {opt}{sec} {SUITES[suite]['security']} {comps}"]


def build_env(s, version):
    values = {
        'TC_VERSION': version,
        'TC_SUITE': s['debian']['suite'],
        'TC_SOURCES': '\n'.join(sources(s)),
        'TC_PACKAGES': ','.join(packages(s)),
        'TC_SQUASHFS_OPTIONS': COMPRESSION[s['compression']],
        'TC_DROP_MODULE_DIRS': ' '.join(s['drop_module_dirs']),
        'TC_TIMEZONE': tcsettings.timezone(s),
        'TC_BLUETOOTH': 'yes' if s['bluetooth'] else 'no',
        'TC_WIFI': 'yes' if s['wifi'] else 'no',
        'TC_UPDATE_KEYRING_B64': keyring_with_spare(s['update_keyring_b64'], s['update_spare_keyring_b64']),
        'TC_SETTINGS_KEYRING_B64': keyring_with_spare(s['settings']['keyring_b64'], s['settings']['spare_keyring_b64']),
        'TC_LANGUAGE': tcsettings.language(s),
        'TC_TIME_WAIT': s['time_wait_seconds'],
        'TC_TAILSCALE_URL': f"{TAILSCALE['base']}/tailscale_{TAILSCALE['version']}_amd64.tgz",
        'TC_TAILSCALE_SHA256': TAILSCALE['sha256'],
        # Our own Debian packages (OWN_DEBS): "SHA-256  path" lines, and the version each source must have.
        'TC_OWN_DEBS': '\n'.join(f"{sha}  {own['folder']}/{name}" for own in OWN_DEBS.values()
                                 for name, sha in sorted(own['files'].items())),
        'TC_OWN_DEBS_VERSIONS': ' '.join(f"{src}={own['version']}" for src, own in sorted(OWN_DEBS.items())),
        # Wi-Fi drivers left out: their firmware is dead weight (the network comes over the cable).
        'TC_DROP_WIFI_FIRMWARE': 'yes' if 'kernel/drivers/net/wireless' in s['drop_module_dirs'] else 'no',
    }
    return ''.join(f'{k}={shlex.quote(str(v))}\n' for k, v in values.items())


def kiosk_launcher(s):
    check = ('if [ -e /run/thinclient/wifi-needed ]; then url=http://127.0.0.1:8766/; fi\n' if s['wifi'] else '')
    return fill((TEMPLATES / 'thinclient-browser.template').read_text(encoding='utf-8'), {'wifi_check': check})


def rootfs_files(s):
    """Rendered files of the system, by path inside it. With a settings address (P194) the operational files are
    not in the image: thinclient-settings writes them at start from the signed file."""
    files = {
        'usr/local/bin/thinclient-browser': kiosk_launcher(s),
        # compositor (P219): which window interface the Web app uses (tcwindow.py).
        'etc/thinclient/build.json': json.dumps({'wifi': s['wifi'], 'stick': s['stick'], 'compositor': COMPOSITOR,
                                                 'universal': s['universal']}, indent=2) + '\n',
        # P219: sway's renderer in a virtual PC's test image only (boot.software_render); empty on every other image.
        'etc/thinclient/kiosk-test.env': 'WLR_RENDERER=pixman\n' if s['boot']['software_render'] else '',
        # Sign-in and HTTPS need a right clock; an old PC's own clock may be wrong. Wait briefly, never for ever.
        'etc/systemd/system/systemd-time-wait-sync.service.d/thinclient.conf':
            f"[Service]\nTimeoutStartSec={max(s['time_wait_seconds'], 1)}s\n",
    }
    if s['universal']:
        # P235: the settings' own defaults (no Desk, no hosts, no private network), so the browser is locked down from
        # the first second, before the device is enrolled; the company's signed settings replace them.
        runtime = tcsettings.check({})
        files.update({rel: text for rel, (text, _group) in tcsettings.files(runtime, {'wifi': s['wifi']}).items()})
    elif s['settings']['url']:
        files['etc/thinclient/settings-source.json'] = json.dumps({'url': s['settings']['url']}, indent=2) + '\n'
    else:   # development only: the profile's operational values written into the image
        runtime = tcsettings.check(operational(s))
        files.update({rel: text for rel, (text, _group) in tcsettings.files(runtime, {'wifi': s['wifi']}).items()})
    if s['stick']:
        files['etc/initramfs-tools/modules'] = '# The stick (P166): disks and their file systems.\n' + '\n'.join(STICK_MODULES) + '\n'
    if s['ntp_servers']:
        files['etc/systemd/timesyncd.conf.d/thinclient.conf'] = '[Time]\nNTP=' + ' '.join(s['ntp_servers']) + '\n'
    return files


def settings_file(s, serial):
    """The operational settings as the signed file carries them (for sign_settings.py)."""
    out = tcsettings.check(operational(s))
    bad = tcsettings.signin_allowed_errors(out)     # P198: never signed with it (a PC only logs it)
    if bad:
        raise ProfileError('the thin-client settings have problems:\n  ' + '\n  '.join(bad))
    out['serial'] = serial
    return leave_out_defaults(tcsettings.check(out))


def leave_out_defaults(out):
    """An image refuses a signed file with keys it does not know, so keys added later stay out of the file while they
    hold their defaults: older images in use still take the file (sign_settings.py calls this again after adding a
    logo)."""
    out = dict(out)
    # The locale (22 December 2026): images built before it refuse a language of "" and do not know locale or
    # timezone. The file carries the language the locale gives (the same on a newer image), and leaves out the locale
    # at its default and an empty timezone.
    if out.get('language') == '':
        out['language'] = tcsettings.language(out)
    if out.get('timezone') == '':
        del out['timezone']
    if out.get('locale') == tcsettings.DEFAULTS['locale']:
        del out['locale']
    # Images built before the start screen: leave the group out while it holds only defaults, so a file without a
    # logo still reaches them (sign_settings.py adds it with a logo).
    if out.get('start_screen') == tcsettings.DEFAULTS['start_screen']:
        del out['start_screen']
    # The start screen's repeat (P207, 10 December 2026): only when it is not the default.
    if 'start_screen' in out and out['start_screen'].get('repeat') == tcsettings.DEFAULTS['start_screen']['repeat']:
        out['start_screen'] = {k: v for k, v in out['start_screen'].items() if k != 'repeat'}
    # The same for the support report's interval (10 December 2026): only when it is not the default.
    if out['support'].get('report_minutes') == tcsettings.DEFAULTS['support']['report_minutes']:
        out['support'] = {k: v for k, v in out['support'].items() if k != 'report_minutes'}
    # The desktop's boot menu (P218, 10 December 2026): only the keys that are not at their defaults, and no group at
    # all while both hold them. P249 (14 December 2026): the wait's default is 0, which images from before P249 refuse
    # (their range is 1 to 30, and a refused value refuses the whole file); left out, they keep their own default.
    if 'boot_menu' in out:
        menu = {k: v for k, v in out['boot_menu'].items() if v != tcsettings.DEFAULTS['boot_menu'][k]}
        if menu:
            out['boot_menu'] = menu
        else:
            del out['boot_menu']
    # P374 (24 December 2026): the safety fetch's interval only when it is not the default, so images built before it
    # (and before P222, which refuse names they do not know) still take the file.
    if out.get('settings_safety_minutes') == tcsettings.DEFAULTS['settings_safety_minutes']:
        del out['settings_safety_minutes']
    # P198 (29 December 2026): the last copy's hours only when not the default, so images built before it still take
    # the file.
    if out.get('offline_hours') == tcsettings.DEFAULTS['offline_hours']:
        del out['offline_hours']
    # 1 January 2027 (tcfrozen.py): the Desk's time to answer Ctrl+` only when not the default, for the same reason.
    if out.get('desk_answer_seconds') == tcsettings.DEFAULTS['desk_answer_seconds']:
        del out['desk_answer_seconds']
    # The Web app (P219, 10 December 2026): only the keys that are not at their defaults, and no group at all while
    # every key holds its default (no sites: the Web app is off), so images built before it still take the file.
    if 'web' in out:
        web = {k: v for k, v in out['web'].items() if v != tcsettings.DEFAULTS['web'][k]}
        if web:
            out['web'] = web
        else:
            del out['web']
    # The personal profile (P236, 13 December 2026): the same as the Web app's group.
    if 'personal' in out:
        personal = {k: v for k, v in out['personal'].items() if v != tcsettings.DEFAULTS['personal'][k]}
        if personal:
            out['personal'] = personal
        else:
            del out['personal']
    # The touchpad (P247, 14 December 2026): the same, so images built before it still take the file.
    if 'touchpad' in out:
        touchpad = {k: v for k, v in out['touchpad'].items() if v != tcsettings.DEFAULTS['touchpad'][k]}
        if touchpad:
            out['touchpad'] = touchpad
        else:
            del out['touchpad']
    # The monitor and power-off times (P251, 14 December 2026): the same, so images built before P251 still take the
    # file while both hold their defaults.
    if 'power' in out:
        power = {k: v for k, v in out['power'].items() if v != tcsettings.DEFAULTS['power'][k]}
        if power:
            out['power'] = power
        else:
            del out['power']
    # The update notice's reminder (P258, 15 December 2026): the same, so images built before P258 (and before P222,
    # which refuse names they do not know) still take the file while it holds its default.
    if 'update' in out:
        update = {k: v for k, v in out['update'].items() if v != tcsettings.DEFAULTS['update'][k]}
        if update:
            out['update'] = update
        else:
            del out['update']
    # The clock (22 December 2026): the same, so images built before it (and before P222, which refuse names they do
    # not know) still take the file while it holds its default.
    if 'clock' in out:
        clock = {k: v for k, v in out['clock'].items() if v != tcsettings.DEFAULTS['clock'][k]}
        if clock:
            out['clock'] = clock
        else:
            del out['clock']
    # The session lock (22 December 2026): the same, so images built before it (and before P222, which refuse names they
    # do not know) still take the file while it holds its defaults.
    if 'lock' in out:
        lock = {k: v for k, v in out['lock'].items() if v != tcsettings.DEFAULTS['lock'][k]}
        if lock:
            out['lock'] = lock
        else:
            del out['lock']
    # The camera and microphone hosts (22 December 2026): the same, so images built before it still take the file while
    # it is empty.
    if 'media' in out and out['media'] == tcsettings.DEFAULTS['media']:
        del out['media']
    # The phone's code (P422, 1 January 2027): only the keys that differ from their defaults, so images built before it
    # (and before P222, which refuse names they do not know) still take the file.
    if 'phone_signin' in out:
        phone = {k: v for k, v in out['phone_signin'].items() if v != tcsettings.DEFAULTS['phone_signin'][k]}
        if phone:
            out['phone_signin'] = phone
        else:
            del out['phone_signin']
    # The build VM (P279, 16 December 2026): the same, so images built before P279 still take the file while it is off
    # with its defaults.
    if 'builds' in out:
        builds = {k: v for k, v in out['builds'].items() if v != tcsettings.DEFAULTS['builds'][k]}
        if builds:
            out['builds'] = builds
        else:
            del out['builds']
    # The admins' SSH keys (P287, 17 December 2026): only when set, so images built before P287 (and before P222, which
    # refuse names they do not know) still take the file.
    if out.get('admin') == tcsettings.DEFAULTS['admin']:
        del out['admin']
    # The host and its desks (P281, 17 December 2026): only the keys that differ from their defaults, so images built
    # before P281 (and before P222, which refuse names they do not know) still take the file.
    if 'host' in out:
        host = {k: v for k, v in out['host'].items() if v != tcsettings.DEFAULTS['host'][k]}
        if host:
            out['host'] = host
        else:
            del out['host']
    # LocalSend (P308, 20 December 2026): only the keys that differ from their defaults, so images built before P308
    # (and before P222, which refuse names they do not know) still take the file.
    if 'localsend' in out:
        localsend = {k: v for k, v in out['localsend'].items() if v != tcsettings.DEFAULTS['localsend'][k]}
        if localsend:
            out['localsend'] = localsend
        else:
            del out['localsend']
    # The USB block (P309, 20 December 2026): only the keys that differ from their defaults, so images built before
    # P309 (and before P222, which refuse names they do not know) still take the file.
    if 'usb' in out:
        usb = {k: v for k, v in out['usb'].items() if v != tcsettings.DEFAULTS['usb'][k]}
        if usb:
            out['usb'] = usb
        else:
            del out['usb']
    # The same for the sign-in gate (P193, 9 December 2026): its keys go in only when they are set.
    if not out['tailnet']['signin_address'] and not out['tailnet']['signin_hosts']:
        out['tailnet'] = {k: v for k, v in out['tailnet'].items() if k not in ('signin_address', 'signin_hosts')}
    return out


def builtin_logo(profile, profile_path):
    """The logo built into the image (owner, 10 December 2026: "replace the initial splash image"): the profile's
    start_screen.logo_file, the same file the signed settings publish, so a new or rewritten stick shows the
    deployment's own logo from the first second instead of ours until its first settings arrive. (bytes, name) or
    None. The logo is the deployment's, so it lives with the private profile, never in this repository."""
    rel = (profile.get('start_screen') or {}).get('logo_file') or ''
    if not rel:
        return None
    path = (Path(profile_path).resolve().parent / rel).resolve()
    blob = path.read_bytes()
    if len(blob) > tcsettings.LOGO_MAX_BYTES:
        raise ProfileError('start_screen.logo_file: larger than 2 MB')
    if path.suffix.lower() == '.png' and blob.startswith(b'\x89PNG\r\n\x1a\n'):
        return blob, 'builtin-logo.png'
    if path.suffix.lower() == '.svg' and b'<svg' in blob[:4096]:
        return blob, 'builtin-logo.svg'
    raise ProfileError('start_screen.logo_file: an .svg or .png file')


# P374 (owner, 26 December 2026; CONTRACT section 16): the never-allowed hosts, which the ERP writes and the image
# carries (tcsettings.WEB_NEVER_FILE). TC_WEB_NEVER names another copy (build_in_container.sh mounts it, as the module
# alone is mounted there).
# In the build container the module sits alone at /module, so there is no repository above it: no default there.
WEB_NEVER_SOURCE = (HERE.parents[1] / 'erpnext_drive_integrations' / 'thinclient_sessions' / 'web_never.json'
                    if len(HERE.parents) > 1 else Path('/nonexistent/web_never.json'))


# The coordinator, 26 December 2026: no image goes out without the list. A missing file, or one whose four lists are all
# empty, stops the build; only a test build may go on, with TC_WEB_NEVER_ALLOW_EMPTY=1: a loud warning, and the image's
# build info (etc/thinclient/build.json) says "web_never_empty": true.
WEB_NEVER_ALLOW_EMPTY = 'TC_WEB_NEVER_ALLOW_EMPTY'
EMPTY_NEVER_WARNING = ('WARNING: TEST BUILD: {name} is {what}; this image carries EMPTY never-allowed lists '
                       '(TC_WEB_NEVER_ALLOW_EMPTY=1; build.json "web_never_empty": true). Never roll it out.')


def web_never_text(path=None):
    """(the file for the image, a warning or None). A file that is not {"version": 1, "hosts": {"mail": [...],
    "transfer": [...], "storage": [...], "social": [...]}} with host names stops the build; so does a missing file or one
    with every list empty, unless TC_WEB_NEVER_ALLOW_EMPTY=1 (then empty lists and a loud warning)."""
    path = Path(path or os.environ.get('TC_WEB_NEVER') or WEB_NEVER_SOURCE)
    groups = {g: [] for g in tcsettings.WEB_NEVER_GROUPS}
    allow_empty = os.environ.get(WEB_NEVER_ALLOW_EMPTY) == '1'
    empty = json.dumps({'version': 1, 'hosts': groups}, indent=2) + '\n'
    if not path.is_file():
        if allow_empty:
            return empty, EMPTY_NEVER_WARNING.format(name=path.name, what='missing')
        raise ProfileError(f'{path.name} was not found ({path}): the image needs the never-allowed hosts '
                           f'(the ERP writes the file); a test build only: {WEB_NEVER_ALLOW_EMPTY}=1')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ProfileError(f'{path.name}: not JSON ({exc})') from None
    if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('hosts'), dict) or \
            set(data['hosts']) - set(groups):
        raise ProfileError(f'{path.name}: {{"version": 1, "hosts": {{"mail": [], "transfer": [], "storage": [], '
                           f'"social": []}}}} expected')
    for group, hosts in data['hosts'].items():
        if not isinstance(hosts, list):
            raise ProfileError(f'{path.name}: hosts.{group} must be a list')
        for h in hosts:
            if not isinstance(h, str) or tcsettings.never_hosts({'version': 1, 'hosts': {group: [h]}}) != \
                    [h.lower().rstrip('.')]:
                raise ProfileError(f'{path.name}: hosts.{group}: {h!r} is not a host name')
        groups[group] = sorted({h.lower().rstrip('.') for h in hosts})
    if not any(groups.values()):
        if allow_empty:
            return empty, EMPTY_NEVER_WARNING.format(name=path.name, what='empty')
        raise ProfileError(f'{path.name}: all four lists are empty: the image needs the never-allowed hosts; '
                           f'a test build only: {WEB_NEVER_ALLOW_EMPTY}=1')
    return json.dumps({'version': 1, 'hosts': groups}, indent=2) + '\n', None


def render(s, out, version, logo=None):
    if not VERSION.match(version):
        raise ProfileError('version: letters, digits, dot, dash or underscore (up to 64)')
    # P374: the never-allowed hosts first, so a build without them stops before anything is written
    never, warning = web_never_text()
    out = Path(out)
    for rel, text in rootfs_files(s).items():
        path = out / 'rootfs' / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
    for src in sorted(STATIC.rglob('*')):
        if src.is_file() and '__pycache__' not in src.parts and src.suffix != '.pyc':
            path = out / 'rootfs' / src.relative_to(STATIC)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(src.read_bytes().replace(b'\r\n', b'\n'))
    # P265: an office desktop removes the thin client from its own start menu ("Remove the thin client from this PC")
    # with the same uninstaller a stick's bundle carries.
    own = out / 'rootfs' / SELF_UNINSTALL
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_bytes((HERE / 'linux' / 'uninstall-thinclient.sh').read_bytes().replace(b'\r\n', b'\n'))
    # P296 follow-up (owner, 20 December 2026): the published updates' short numbers (v1.N), for the start menu
    shorts = out / 'rootfs' / 'usr/local/lib/thinclient/versions.txt'
    shorts.parent.mkdir(parents=True, exist_ok=True)
    shorts.write_bytes((HERE / 'versions.txt').read_bytes().replace(b'\r\n', b'\n'))
    # P374: the never-allowed hosts (the Web window and thinclient-settings read them)
    target = out / 'rootfs' / tcsettings.WEB_NEVER_IMAGE.lstrip('/')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(never, encoding='utf-8', newline='\n')
    if warning:     # a test build allowed to go on with empty lists: loud, and said in the image's build info
        print('\n' + '!' * 78 + '\n' + warning + '\n' + '!' * 78 + '\n', file=sys.stderr)
        info = out / 'rootfs' / 'etc/thinclient/build.json'
        data = json.loads(info.read_text(encoding='utf-8'))
        data['web_never_empty'] = True
        info.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8', newline='\n')
    if logo:   # the deployment's own logo, shown until (or without) a signed one
        blob, name = logo
        pages = out / 'rootfs' / tcsettings.PAGES_DIR.lstrip('/')
        (pages / name).write_bytes(blob)
        (pages / 'logo.js').write_text(tcsettings.logo_script(name), encoding='utf-8', newline='\n')
    (out / 'build.env').write_text(build_env(s, version), encoding='utf-8', newline='\n')
    (out / 'stick-cmdline.txt').write_text(kernel_args(s, version, stick=True) + '\n', encoding='utf-8', newline='\n')
    # The boot menus and the PC's boot entry: always BOOT_NAME (15 December 2026; P206 named them by brand_name).
    (out / 'boot-name.txt').write_text(BOOT_NAME + '\n', encoding='utf-8', newline='\n')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('command', choices=('check', 'render', 'settings'))
    ap.add_argument('--profile', required=True)
    ap.add_argument('--out')
    ap.add_argument('--version', default='dev')
    ap.add_argument('--serial', type=int, default=0, help='settings: the serial of the signed file')
    a = ap.parse_args(argv)
    try:
        profile = json.loads(Path(a.profile).read_text(encoding='utf-8'))
        s = check_profile(profile)
        if a.command == 'render':
            if not a.out:
                raise ProfileError('render needs --out')
            render(s, a.out, a.version, logo=builtin_logo(profile, a.profile))
        if a.command == 'settings':
            if not a.out:
                raise ProfileError('settings needs --out (the settings.json to sign)')
            Path(a.out).write_text(json.dumps(settings_file(s, a.serial), indent=2) + '\n', encoding='utf-8',
                                   newline='\n')
    except (ProfileError, tcsettings.SettingsError, json.JSONDecodeError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 2
    # Never print the settings themselves: printer addresses and the Desk address are private.
    print(f"profile ok: {len(s['printers'])} printer(s), bluetooth {'on' if s['bluetooth'] else 'off'}, "
          f"debian {s['debian']['suite']} {s['debian']['snapshot'] or 'live mirror'}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

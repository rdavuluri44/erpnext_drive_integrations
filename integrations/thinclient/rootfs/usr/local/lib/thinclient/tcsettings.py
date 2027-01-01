"""The thin client's operational settings, from a signed file (P194; owner, 7 December 2026).

The image holds no operational values. It carries only the address of one settings file and the public key that signs
it (/etc/thinclient/settings-source.json and /etc/thinclient/settings-keyring.gpg). The Desk address, the hosts the
browser may open, the printers, the private network's control server, the support-screen consent rules, the update
address and the like are in that file. It is fetched at every start and every few minutes (a pull: a thin client
behind a branch router cannot take a push), and applied only when gpgv accepts its signature with the keyring built
into the image. The last good copy is kept (on the stick or the desktop's TC_DATA partition when there is one), so a
missing or bad file never locks a branch out, and an older file (a lower serial) is never applied over a newer one.
The per-device network key is never in the file.

Every setting has a default (DEFAULTS) and a range checked in code (check). This module is used inside the image
(thinclient-settings) and at build and signing time (integrations/thinclient/thinclient.py, sign_settings.py), so
the same rules apply everywhere. Written with AI assistance (Claude).
"""
import copy
import ipaddress
import json
import os
import re
import shlex
import subprocess
import tempfile
from urllib.parse import urlsplit

import tcphoneupdate   # update.phone_approval is checked by its reader (same folder, in the image and the build)

# What each locale sets (owner, 22 December 2026, default india). A short list on purpose: each one is checked here.
#   india: the browsers in English (India), en-IN (Chromium shows its own screens in British English, en-GB), and the
#          time zone Asia/Kolkata;
#   uk:    English (United Kingdom), en-GB, and Europe/London.
# The system's own locale stays C.UTF-8 (built into the C library): the image has no locale data (Debian's "locales"
# package) and nothing on it prints dates through it; Chromium carries its own.
LOCALES = {
    'india': {'language': 'en-IN', 'timezone': 'Asia/Kolkata'},
    'uk': {'language': 'en-GB', 'timezone': 'Europe/London'},
}
DEFAULTS = {
    'serial': 0,                     # raised by the signing tool at every signature; an older file is never applied
    'desk_url': '',                  # the Desk, https://; '' = no Desk yet (the kiosk shows a waiting page)
    'allowed_hosts': [],             # empty: the Desk's domain and its subdomains
    # The locale (owner, 22 December 2026: "build 'locale' as configurable item with default set to india"): it gives
    # the browsers' language and the PC's time zone (LOCALES below). language and timezone, when set, win over it; ''
    # (the default) = the locale's.
    'locale': 'india',
    'language': '',
    'timezone': '',
    'keyboard_layout': 'us',
    'display_scale': 1.0,
    'silent_printing': False,
    'printers': [],
    'default_printer': '',           # empty: the first printer
    'printer_retry_seconds': 60,
    'update_url': '',                # the stick's update address (https folder with latest.json); '' = no updates
    'update_max_kbps': 512,
    'boot_server': '',               # retired (network boot, 7 December 2026): accepted and ignored so an earlier signed file still passes
    'tailnet': {
        'login_server': '',          # the control server (Headscale), https://; '' = the node never joins
        'hostname_prefix': 'thinclient',
        # The support screen's port. Fixed at 5900 from the "Get help" image on (CONTRACT.md section 17, owner,
        # 26 December 2026): the relay dials 5900 on every client. Still accepted and checked, so an earlier signed file
        # that carries it passes, but its value is no longer used (tailnet.json always says VNC_PORT).
        'vnc_port': 5900,
        # P193 (owner, 9 December 2026): the "thin client only" group signs in only through our thin clients. Once
        # the node has joined, these sign-in host names are sent to the sign-in gate's private address (the hosts
        # file), so the sign-in service sees the request come through the gate. '' and [] = off.
        'signin_address': '',        # the sign-in gate's private-network IPv4 address
        'signin_hosts': [],          # the sign-in host names (e.g. the single sign-on host), at most 10
    },
    'support': {
        'consent_timeout_seconds': 30,   # an unanswered support request is refused after this
        'max_session_minutes': 60,       # a support session ends by itself after this
        # How often the thin client sends its support report (the Wi-Fi start note and its own services' log since
        # this start) to the settings server, through the sign-in gate (owner, 10 December 2026: the HP's Wi-Fi log was
        # out of reach). 0 = never. Sent only when the gate is set (tailnet.signin_address).
        'report_minutes': 60,
    },
    'settings_interval_minutes': 5,  # how often the thin client fetches this file again (images without LS_broadcast)
    # P374 (owner, 23 December 2026: "keep 5 minutes now, and go to fetch-on-broadcast plus an hourly safety fetch once
    # LS_broadcast ships"): an image that listens for the server's signed nudge (LS_broadcast, on the LocalSend port of
    # the private network) fetches at its start, at once on a nudge, and then every this many minutes. Older images do
    # not know it and keep settings_interval_minutes. Left out of the signed file at its default.
    'settings_safety_minutes': 60,
    # P198 (29 December 2026, the same as the Windows client's offline_hours): how long the last copy of the person's own
    # Inbox decisions and tasks may be read without a connection, counted since it was read, sleep included; 0 = none.
    # In memory only (the consent extension's offline.js); gone with the browser at a restart and at the sign-out.
    'offline_hours': 12,
    # A Desk that does not answer (owner, 1 January 2027: "yes, show the frozen-Desk box after 6 seconds"; tcfrozen.py):
    # how long the Desk's page has to answer Ctrl+` before the thin client shows its own box. 6, not 2: a big sheet keeps
    # the Desk busy about 6 seconds (the Windows client's trials). Read by thinclient-web-ctl (web.json). Left out of
    # the signed file at its default, so images built before it still take the file.
    'desk_answer_seconds': 6,
    # The first screen at every start (owner, 7 December 2026): the logo comes together from small square tiles, then
    # the Desk opens. The logo is not in the image: it is published next to this file (logo.svg or logo.png) and this
    # file carries its SHA-256, so it is changed like any other setting. '' = the logo built into the image (ours).
    'start_screen': {
        'logo': '',                  # '' (built in), 'logo.svg' or 'logo.png' (next to the settings file)
        'logo_sha256': '',           # the logo file's SHA-256 (64 hex digits); required with a logo
        # owner, 8 December 2026: "60 lines, flip left to right" (replaces the 12 by 12 tiles of 7 December)
        'style': 'flip',             # 'flip': vertical lines flip in from left to right; 'tiles': square tiles
        'grid': 60,                  # flip: how many lines; tiles: tiles per side (at most 24)
        'seconds': 4,                # how long the logo takes to come together
        # P207 (owner, 10 December 2026): "make it stay always but reverse the animation 2nd time": the start screen
        # stays until the next page, and the lines go over the logo again, left to right, then right to left, ...
        'repeat': 'alternate',       # 'alternate' or 'once' (the logo comes together once and stays)
    },
    # P218 (owner, 10 December 2026): the office desktop's boot menu, which lists every system the PC has. How long it
    # waits, and which line starts when nobody chooses: 'thinclient', or 'other' (the first other system found, Windows
    # when there is one). Written into the desktop's TC_DATA/grubenv, where the menu reads it at the next start.
    # P249 (owner, 14 December 2026: yes; replaces P218's 5 seconds): 0, the menu stays hidden and holding Space (or
    # Shift or Esc) while the PC starts shows it. A value of 0 never reaches images from before P249 (their range is 1
    # to 30 and they would refuse the whole file): the signing tool leaves a key at its default out of the file.
    # 20 December 2026 (the owner's 5-second start screen, decided while the owner was away, for review): 5, the
    # screen shows "Thin client" and each other system for 5 seconds where another system is found; a PC with the
    # thin client only shows none. 0 keeps it hidden until Space is held (replaces P249's default of 0).
    'boot_menu': {
        'seconds': 5,                # 0 (hidden until Space is held) to 30
        'default': 'thinclient',     # 'thinclient' or 'other'
        # P313 (owner, 20 December 2026: "go with B, add it to this build"): a stick's start screen, "Starting the thin
        # client… Press Space for the start menu", 0 (none: the start menu is then reached only from a stick started
        # with another image) to 10 seconds; on the stick's start line as tc_keywait= (thinclient-stick).
        'stick_seconds': 3,
    },
    # P219 (owner, 10 December 2026): the "Web" app, a second, sandboxed browser for a short list of outside sites
    # (government portals and their payment pages), opened from the Desk bar. Off while the list of sites is empty, so
    # an image or a signed file without sites behaves as before. The group is left out of the signed file while it
    # holds only defaults (thinclient.leave_out_defaults), so images built before P219 still take the file.
    'web': {
        # The sites: [{id, name, url, hosts, icon}]. id: a short name (a-z, 0-9, -); name: the tile's text; url: the
        # https address the tile opens; hosts: the host names the site may open, each with its subdomains (default:
        # the url's host); icon: '' (the Desk draws the first letter) or an inline image, a data:image/... address
        # of at most 16 KB (the Desk cannot load an image from this machine or from the site).
        'sites': [],
        # No key or mouse input in the Web window for this long: saved, then wiped. 60 since the session lock (owner,
        # 21 December 2026: "15min is too short. when we're planning a locked session, make it something bigger, say
        # 1hr?"); the session itself ends after this long without input anywhere (thinclient-lock), range kept.
        'idle_minutes': 60,
        'save_seconds': 60,          # after the idle time, how long the Desk has to save downloads before the wipe
        'handover_mb': 256,          # the handover folder's size in memory (files from Drive and downloads)
        'memory_max_mb': 1200,       # the Web browser's memory ceiling, so it can never push the Desk out
        'ports': [80, 443],          # the outside ports the Web browser may reach (443 also over UDP, for HTTP/3)
        'pdf_download': True,        # PDFs are downloaded (and saved to Drive), not opened in the browser
        # Camera and microphone in the Web window (owner, 23 and 24 December 2026: the "Camera and microphone" tick per
        # site on the ERP's page "Web sites on thin clients"): the ids of the sites whose pages use them without a
        # question (Chromium's VideoCaptureAllowedUrls and AudioCaptureAllowedUrls, each site's hosts with their
        # subdomains). Every other site is refused with no question, as before. [] = none. A key of the group, not of
        # each site, so images that do not know it leave it out and still take the file (P222).
        'media_sites': [],
        # P374 (owner, 26 December 2026; CONTRACT section 16): uploads and downloads per site, the "Upload files" and
        # "Download files" ticks on the ERP's page. None (the key absent, as from an ERP that does not know it): every
        # listed site keeps both on, as before ("sites already on the list keep upload and download on"). A list,
        # [] included: only the sites in it ([] = none). Keys of the group, like media_sites, so older images leave them
        # out (P222) and keep their former behaviour.
        'upload_sites': None,
        'download_sites': None,
    },
    # P236 (owner, 13 December 2026): the personal profile, a full and sealed browser in memory. Whether it is offered,
    # to whom, when, its idle time and the extension lists are the company's admin settings in the ERP (Thin Client
    # Profile Settings); these are only what this machine gives it. Left out of the signed file while they hold their
    # defaults, so images built before P236 still take the file.
    'personal': {
        'memory_max_mb': 1500,       # the personal browser's memory ceiling, so it can never push the kiosk out
        'session_mb': 1024,          # its folder in memory: profile, extensions, cache and downloads together
        'ports': [80, 443],          # the outside ports it may reach (443 also over UDP, for HTTP/3)
        # Addresses an extension may be installed from besides the Chrome Web Store (Chromium's ExtensionInstallSources
        # patterns, https only): [] = the Web Store only.
        'extension_sources': [],
        # How long the start page waits for the ERP's answer on Personal before it goes on to Work (seconds; 0: no
        # wait). A later answer still shows the choice while nobody has signed in (single update, 13 December 2026).
        'offer_wait_seconds': 20,
    },
    # P247 (owner, 14 December 2026): touchpads behave as on Windows. sway's libinput defaults were never set, so on a
    # laptop a tap did not click and two-finger scrolling went the other way. Mice are never touched (only sway's
    # "input type:touchpad"); the touchpad is always ignored while typing (dwt), and a two-finger tap is a right click.
    # Left out of the signed file while they hold their defaults, so images built before P247 still take the file.
    'touchpad': {
        'tap': True,                 # a tap clicks (true) or only a press of the pad does (false)
        'scroll': 'natural',         # 'natural': the page follows the fingers, as on Windows; 'traditional': reversed
    },
    # P251 (owner, 14 December 2026: "let the thinclient switchoff the monitor and also power down if the wait is
    # longer"). Minutes with no key, mouse or touchpad input. The monitor goes off (DPMS) on the sign-in page and in a
    # session alike, and any input brings it back with the session as it was. The PC powers off only at the sign-in
    # page, with nobody signed in and no update being written, after a notice in the last minute. 0 = never. Applied
    # without restarting the kiosk (thinclient-power reads its file at every round). Left out of the signed file while
    # they hold their defaults, so images built before P251 still take the file.
    'power': {
        'screen_off_minutes': 10,
        'poweroff_minutes': 60,
    },
    # The session lock (owner, 21 December 2026: "we didn't build a session lock. we need it and unlocking by the passkey
    # again"; "setup win+L for locking / also, make 15min as autolock interval / this is not changing our already setup
    # screen off time and switch off timers"). "Lock" in the person's menu locks at once (Win+L until 25 December 2026);
    # the screen locks by itself after idle_minutes without input while someone is signed in, and only that person's
    # passkey unlocks it (thinclient-lock, tclock.py). Read by
    # thinclient-lock at every round: nothing restarts. Left out of the signed file at its defaults, so images built
    # before it still take the file.
    'lock': {
        'idle_minutes': 15,          # no key, mouse or touchpad input for this long: the screen locks
        'unlock_seconds': 120,       # an unlock (the sign-in service's passkey page) not finished within this: back
                                     # to the lock screen with "Unlock did not work. The screen is still locked."
        # "Unlocking by it" (P422, owner, 1 January 2027): unlock with the two characters the company phone app shows,
        # as on the sign-in page, when the server's "offered" also says unlock. Replaces Decision 2's two digits
        # (22 December 2026: "build but dont apply until mobile app is ready"). Off until the phone app's code way and
        # its server part are live.
        'phone_unlock': False,
        # owner, 1 January 2027: "yes, restart it by itself and report why": a kiosk that did not end at the session's
        # end even when killed is waited for this many seconds more (the screens covered), then a fault report
        # (kiosk_not_ended) and the PC restarts
        'stuck_restart_seconds': 300,
    },
    # P422 (owner, 1 January 2027: signing in on a computer with a two-character code from the phone; tcphone.py). Our
    # own switches: the way shows only while ours and the ERP's `offered` are both on. Read by thinclient-profile-ctl
    # at every use: nothing restarts. Left out of the signed file at its defaults, so images built before it still take
    # the file.
    'phone_signin': {
        'sign_in': False,            # the sign-in page's field for the phone's code (the ERP's computer_sign_in too)
        'unlock': False,             # the same on the session lock (needs sign_in; the ERP's unlock too)
        # below this signal strength a phone's number is not taken at all; the ERP's minimum_signal wins where it
        # gives one (a guess until measured, the contract's -75 dBm)
        'minimum_signal': -75,
    },
    # P258 (owner, 15 December 2026: "when a delta is installed, can we give a small popup asking them to reboot to get
    # new updates?"). Once an update is written into the spare slot, the kiosk shows "An update is ready. Restart to
    # finish it." with "Restart now" and "Later"; Later hides it for remind_hours. Read by thinclient-profile-ctl at every
    # "Later" (nothing restarts). Left out of the signed file at its default, so images built before P258 still take the
    # file.
    'update': {
        'remind_hours': 4,
        # No longer used (owner, 23 December 2026: Windows jobs removed from the image; the code is at the tag
        # archive/tc-next-to-windows-20261223). Still accepted, within its old range, so signed settings that name it
        # are not refused; nothing reads it.
        'windows_job_idle_minutes': 0,
        # Updates approved on an administrator's phone (owner's choice B, 25 December 2026; guide, section 30). The
        # image comes with them off; after the ERP release the first list of phones and the switch come here:
        # {"mode": "key-and-phone", "trusted_phones": <the ERP's desktop_updates first_phones("thinclient")
        # ["trusted_phones"], exactly>}, or {"mode": "off"}. None (left out) = off, as before. One way: the first file
        # that switches it on is kept on TC_DATA (tcphoneupdate.settings_latch); later files cannot switch it off or
        # replace that list. Not written into update-notice.json (files).
        'phone_approval': None,
    },
    # The PC's clock (owner, 21 December 2026: "detect and correct time to local in next update"; approach agreed
    # 22 December 2026): at every start the usual internet time is waited for this long; when it has not arrived, the
    # time comes from our own server's HTTPS answer (thinclient-clock net, tcclock.py). Read once per start. Left out of
    # the signed file at its default, so images built before it still take the file.
    'clock': {
        'server_wait_seconds': 30,
    },
    # The camera and the microphone without a question (owner, 22 December 2026: "make sure cam, mic, speaker work. we
    # might use matrix voice calls and video conference in future"; for our own sites only). The Desk's own host always
    # has them; these are the other hosts that do, each exactly (no subdomains), for example the chat's host, whose
    # frame in the Desk holds the calls. Each must be one of our own: the Desk's host or under one of allowed_hosts.
    # [] = the Desk's host only. Left out of the signed file while empty, so images built before it still take the file.
    'media': {
        'hosts': [],
    },
    # P279 (owner, 16 December 2026: "i want the vm to run even in thinclient session ... this way the admin can make
    # use of total fleet of thinclients for build purposes when needed"; "anytime with low priority"; then "set switchon
    # as default. admin is the only person using this anyway. setup strict mechanism only admin can access it. also
    # setup that if not under use, the vm will not hold the resources. all of it goes to thinclient"). A build VM, a
    # separate machine, on a thin client installed on its own disk. On by default, but it holds nothing until the
    # admin's build machine connects over the private network: then it starts, at the lowest priority with a capped
    # share, and it stops itself after idle_stop_minutes without a connection or work. Read by thinclient-buildvm
    # (tcbuildvm.py). Left out of the signed file at its defaults, so images built before P279 still take the file.
    'builds': {
        'enabled': True,             # the switch; false = never on any thin client
        # The thin clients it is on for: their private-network names (thinclient-1a2b3c) or the last six hex digits of
        # the wired card's address (1a2b3c). [] = every thin client that qualifies.
        'machines': [],
        'skip_machines': [],         # thin clients it is off for (the same names), whatever machines says
        'memory_percent': 50,        # the VM's memory ceiling: this share of the PC's memory (the VM gets a little less)
        'cpu_percent': 50,           # the VM's processor ceiling: this share of all the PC's processor threads
        'disk_gb': 60,               # the VM's disk (TC_BUILD on the PC's own disk) must be at least this big
        'idle_stop_minutes': 10,     # no connection and no work for this long: the VM shuts down, all goes back
        # P279 (owner, 21 December 2026: "At night, with nobody working, it isn't competing with anyone. / then it can
        # get maximum, say 7gb"; then "yes" to "the build VM's ceiling follows sign-in (about 6 GB on 8 GB, measured
        # first), and is stopped if a person signs in mid-build"). Nobody signed in: the VM's ceiling is the PC's memory
        # less this (what the PC and its sign-in page use). PROVISIONAL: to be measured on a real 8 GB desktop before
        # the number is fixed (1792 leaves about 6 GB on an 8 GB PC).
        'host_reserve_mb': 1792,
        # Someone signs in: the VM gives its memory back (balloon) down to memory_percent within this time, or it is
        # stopped (the person comes first; the admin runs the build again).
        'give_back_minutes': 3,
        # The VM's build user takes the admins' SSH keys (admin.ssh_keys, P287): one list for every admin door.
    },
    # P287 (owner, 17 December 2026: "you should be able to probe and see inside without waiting forever"; then "dont
    # limit yourself. those are company owned computers and we can do whatever is needed. internal policy is what
    # should be the limit"). The admins' SSH public keys: with at least one, the thin client runs an SSH server on its
    # private-network address only (thinclient-ssh), root by key only, no passwords, every session in the journal.
    # None: nothing listens. Left out of the signed file while empty, so images built before P287 still take it.
    'admin': {
        'ssh_keys': [],
    },
    # P281 (owner, 16 December 2026: "we'll always have 8gb min. so give 2 desks and a builvm by default ... 1st
    # priority to desk-1, 2nd to desk-2 and build.vm gets least priority on resources"; "yes, capped by graphic ports":
    # up to 4 desks, the number an admin setting, default 2, range 1-4). On a PC installed on its own disk with
    # virtualization and at least min_memory_gb, the thin client becomes a small host: each desk is its own thin client
    # in a VM, on its own monitor with its own keyboard and mouse (thinclient-host, tchost.py). The PC is a thin client
    # of its own too (owner, 17 December 2026: "The PC joins too"): these come from its own signed settings; the host
    # keeps a copy on TC_DESKS for the next start's decision (desk VMs ignore them). Left out of the signed file while
    # they hold their defaults, so images built before P281 still take the file.
    'host': {
        'enabled': True,             # false: one desk directly on the PC, as before P281, wherever this runs
        'min_memory_gb': 8,          # the PC's memory must be at least this (as sold: 8 GB shows as about 7.6 GiB)
        # Desk 2 and more only from this much memory (owner, 21 December 2026: "if 8gb, one desk and one buildvm with
        # the desk priority rule, if 16gb, second desk is available"; desk 2 was ended by the out-of-memory killer on
        # an 8 GB PC). Under it a host runs desk 1 only (a desk VM, so adding memory needs no setting change: "i dont
        # want the need for configuration chnage when i add more ram"). Measured at every start, as sold.
        'second_desk_memory_gb': 16,
        'desks_max': 2,              # desks on one PC, capped by how many monitors its graphics can drive at once
        # Desks run only on a PC with at least this many processor cores and this many monitors connected at the start
        # (owner, 19 December 2026, "go, iii and iv as proposed": an old 2-core PC with one monitor ran one desk as a
        # virtual PC, about 75 s more at every start and a core kept busy). Otherwise the thin client runs directly on
        # the PC, with no virtual PC and no build VM. Monitors: 1 since 21 December 2026 (owner: "it needs to be
        # connected at startup? if yes, its not acceptable", then "yes" to a second desk started by plugging in a
        # monitor): a host starts with one monitor and desk 2 starts when its monitor is plugged in later.
        'min_cpu_cores': 4,
        'min_monitors': 1,
        # On a PC that runs desks (owner, 21 December 2026): compressed memory (zram, this share of the PC's memory;
        # 0: none) and a swap file of this many GB on TC_DESKS ("keep swap at 32gb"; 0: none), encrypted with a new
        # random key at every start, so nothing in it is readable after power-off. The build VM never swaps
        # (MemorySwapMax=0).
        'zram_percent': 50,
        'swap_gb': 32,
        'desk_memory_mb': 0,         # each desk VM's memory; 0: shared out by the PC's memory (tchost.desk_memory)
        # Devices and monitors pinned to a desk: {"desk": 1-4, "usb": "1-2.3"} (a USB port path, as the support report
        # lists it: every device on that port or a hub behind it) or {"desk": 1-4, "output": "HDMI-A-2"} (a monitor
        # port). [] = the default: monitors in port order, keyboards bound by a key press on the screen that asks
        # (desk 1 by itself with one keyboard), mice and the rest following their keyboard's hub or receiver.
        'seats': [],
        # Bluetooth shared between the desks (owner, 18 December 2026: one Bluetooth adapter per PC; "switch BT to the
        # desk that requires login"; "after 2 minutes"): the longest one desk holds the PC's controller for a phone
        # sign-in before the host takes it back (tcbt.py). Sooner when the sign-in finishes.
        'bluetooth_hold_seconds': 120,
        # LocalSend for desks (P326 with P281; owner, 21 December 2026, "i dont see v15 on my windows localsend"): the
        # PC's port forwarded to desk 1's LocalSend; desk N uses this + N - 1. The PC announces a desk on the office
        # network with its port only while someone is signed in there. Applies at the next start.
        'localsend_port': 53318,
        # No longer used (owner, 23 December 2026: no desks next to Windows; the stick's desk room is removed, its code
        # at the tag archive/tc-next-to-windows-20261223). Still accepted, within its old range, so signed settings
        # that name it are not refused; nothing reads it.
        'desk_room_margin_mb': 512,
    },
    # P308 (owner, 20 December 2026: "can you build local send within ts.image and make it a configurable item"; "lets
    # accept files from all users on lan for now ... when full onboarding is finished, we'll restrict sharing within
    # organization / both this will be an admin setting"). Files to and from ordinary LocalSend apps, while a person is
    # signed in (thinclient-localsend, tclocalsend.py). The service reads /etc/thinclient/localsend.json every few
    # seconds: nothing restarts. Left out of the signed file at its defaults, so images built before P308 still take it.
    'localsend': {
        'receive': True,                 # others may send to this thin client (the Desk asks Accept or Decline)
        # the person may send files from Drive: any file they can open there (owner, 20 December 2026: not only
        # from Downloads)
        'send': True,
        'max_mb': 10,                    # the largest file, and all files of one transfer together, either way
        # the file types taken and sent (tclocalsend.TYPES); the owner, 20 December 2026, on a draft without a type
        # limit: "i didn't say this"
        'allowed_types': ['documents', 'images'],
        'peers': 'all',                  # 'all': the office network and the private network; 'organization': the
                                         # private network only
    },
    # P309 (owner, 20 December 2026: "usb ports shouldn't work except printer, keyboard, mouse, wifi/bt dongle.
    # usb.sticks are specifically restricted", then "go, both into this build"): USB interfaces are allowed by class
    # (tcusb.py, thinclient-usb). Mass storage and cameras (08, 06) are never allowed by a class setting: only the stick
    # the system runs from and "Make a new stick" before sign-in use one. Vendor-specific (ff) is allowed only with a
    # network or Bluetooth driver. Left out of the signed file at its defaults, so images built before P309 still take it.
    'usb': {
        'block_storage': True,       # the switch (owner only): false = every USB device works, as before P309
        # The interface classes allowed besides those rules: 01 audio (headsets), 02 communications and 0a CDC data
        # (network adapters, modems), 03 HID (keyboards, mice, FIDO keys, some signature tokens), 07 printer, 09 hub,
        # 0b smart card / CCID (digital signature tokens; owner, 20 December 2026: "let digital signature keys (usb)
        # work"), 0e video (USB cameras on the PC itself; owner, 22 December 2026: "yes" to allowing them; since 27
        # December 2026 also on the desk of their seat, tcusb.DESK_CLASSES), e0 wireless controller (Bluetooth, RNDIS).
        # Two lower-case hex digits each; 03 and 09 must stay.
        'allow_classes': ['01', '02', '03', '07', '09', '0a', '0b', '0e', 'e0'],
        # USB devices ('vvvv:pppp', lower-case hex) whose vendor-specific (ff) interfaces are allowed: a signature
        # token that has no class of its own. Their storage part (a driver CD) stays blocked. [] = none.
        'allow_ids': [],
    },
}
# Settings that were removed: a file (or a PC's kept copy) that still carries one passes, and the value is left out
# without a word. host.desk_keys (P295): the desks' keys service was removed completely (owner, 19 December 2026:
# "remove it completely"); each desk of a multi-desk PC enrols with its own one-time approval code.
RETIRED = {'host': ('desk_keys',)}
LIMITS = {
    'allowed_hosts': (0, 40), 'printers': (0, 10), 'display_scale': (0.5, 3.0), 'printer_retry_seconds': (15, 3600),
    'update_max_kbps': (0, 1000000), 'vnc_port': (1024, 65535), 'consent_timeout_seconds': (10, 120),
    'max_session_minutes': (5, 480), 'report_minutes': (0, 1440), 'settings_interval_minutes': (1, 60), 'serial': (0, 2 ** 53),
    'grid': (4, 120), 'seconds': (1, 10), 'signin_hosts': (0, 10), 'menu_seconds': (0, 30), 'stick_seconds': (0, 10),
    # P374 (owner, 26 December 2026): 100 sites, 400 hosts, 100 ids per list (20 sites and 100 hosts before).
    'web.sites': (0, 100), 'web.site_hosts': (1, 20), 'web.hosts_total': (0, 400), 'web.idle_minutes': (5, 240),
    'web.save_seconds': (10, 300), 'web.handover_mb': (32, 1024), 'web.memory_max_mb': (400, 3000),
    'web.ports': (1, 10), 'web.port': (1, 65535), 'web.media_sites': (0, 100),
    'web.upload_sites': (0, 100), 'web.download_sites': (0, 100), 'settings_safety_minutes': (5, 240),
    'offline_hours': (0, 12),
    'desk_answer_seconds': (3, 30),
    'personal.memory_max_mb': (400, 4000), 'personal.session_mb': (256, 4096), 'personal.ports': (1, 10),
    'personal.extension_sources': (0, 10), 'personal.offer_wait_seconds': (0, 60),
    'power.screen_off_minutes': (0, 120), 'power.poweroff_minutes': (0, 1440),
    'update.remind_hours': (1, 24), 'update.windows_job_idle_minutes': (0, 240),
    'update.phone_approval.phones': (1, 20),   # tcphoneupdate.PHONES_MAX: the first list of phones
    'clock.server_wait_seconds': (5, 600),
    'media.hosts': (0, 10),
    'lock.idle_minutes': (1, 120), 'lock.unlock_seconds': (30, 600), 'lock.stuck_restart_seconds': (60, 3600),
    'phone_signin.minimum_signal': (-90, -50),   # P422: dBm
    'builds.machines': (0, 500), 'builds.skip_machines': (0, 500), 'builds.memory_percent': (25, 75),
    'builds.cpu_percent': (10, 90), 'builds.disk_gb': (30, 200), 'builds.idle_stop_minutes': (5, 120),
    'builds.host_reserve_mb': (1024, 16384), 'builds.give_back_minutes': (1, 15),
    'admin.ssh_keys': (0, 10),
    'host.min_memory_gb': (8, 64), 'host.desks_max': (1, 4), 'host.desk_memory_mb': (1024, 16384),
    'host.seats': (0, 32), 'host.bluetooth_hold_seconds': (30, 600),
    'host.min_cpu_cores': (2, 64), 'host.min_monitors': (1, 4),
    'host.second_desk_memory_gb': (8, 64), 'host.zram_percent': (0, 100), 'host.swap_gb': (0, 64),
    'host.localsend_port': (1025, 65532), 'host.desk_room_margin_mb': (256, 2048),
    'localsend.max_mb': (1, 100), 'localsend.allowed_types': (1, 5),
    'usb.allow_classes': (2, 16), 'usb.allow_ids': (0, 32),
}
VNC_PORT = 5900      # CONTRACT.md section 17: the support port, fixed (tailnet.vnc_port is accepted, never used)
GROUPS = ('tailnet', 'support', 'start_screen', 'boot_menu', 'web', 'personal', 'touchpad', 'power', 'update',
          'builds', 'admin', 'host', 'localsend', 'usb', 'clock', 'lock', 'media', 'phone_signin')
TOUCHPAD_SCROLL = ('natural', 'traditional')
TOUCHPAD_FILE = '/etc/thinclient/touchpad.json'   # P247: read by tctouchpad at every sway start
POWER_FILE = '/etc/thinclient/power.json'      # P251: what thinclient-power reads at every round
UPDATE_NOTICE_FILE = '/etc/thinclient/update-notice.json'   # P258: what thinclient-profile-ctl reads at "Later"
CLOCK_FILE = '/etc/thinclient/clock.json'      # what thinclient-clock net reads at every start
LOCK_FILE = '/etc/thinclient/lock.json'        # the session lock: what thinclient-lock reads at every round
PHONE_SIGNIN_FILE = '/etc/thinclient/phone-signin.json'   # P422: what thinclient-profile-ctl reads (tcphone.SETTINGS)
BUILDS_FILE = '/etc/thinclient/builds.json'   # P279: what thinclient-buildvm reads at every start
BUILD_MACHINE = re.compile(r'^([a-z][a-z0-9-]{0,30}-)?[0-9a-f]{6}$')   # thinclient-1a2b3c, or 1a2b3c
ADMIN_KEYS_FILE = '/etc/thinclient/admin_authorized_keys'   # P287: sshd's AuthorizedKeysFile (thinclient-ssh)
# P287: an admin's SSH public key line: its type, the key (base64), an optional plain comment. No options (from=,
# command=): the lines are written as they are.
ADMIN_KEY = re.compile(r'^(ssh-ed25519|ecdsa-sha2-nistp(256|384|521)|sk-ssh-ed25519@openssh\.com|'
                       r'sk-ecdsa-sha2-nistp256@openssh\.com|ssh-rsa) [A-Za-z0-9+/]{40,1400}={0,3}( [\w.@:+-]{1,80})?$')
LOCALSEND_FILE = '/etc/thinclient/localsend.json'   # P308: what thinclient-localsend reads every few seconds
LOCALSEND_PEERS = ('all', 'organization')
LOCALSEND_TYPES = ('documents', 'images', 'audio', 'video', 'archives')   # tclocalsend.TYPES; or ['any'] alone
USB_FILE = '/etc/thinclient/usb.json'          # P309: what thinclient-usb reads (the udev rule and every apply)
USB_CLASS = re.compile(r'^[0-9a-f]{2}$')
USB_ID = re.compile(r'^[0-9a-f]{4}:[0-9a-f]{4}$')
USB_REQUIRED = ('03', '09')                    # keyboards and mice, hubs: a PC without them cannot be used
USB_NEVER = ('00', '06', '08', 'ff')           # never by a class: still image, storage; ff by its driver; 00 is no class
# P326 with P281: ports the desks' LocalSend ports (host.localsend_port and the next three) must leave free on the PC:
# LocalSend's own (tclocalsend.PORT), the build VM's SSH forward (tcbuildvm.SSH_PORT) and the local APIs on 127.0.0.1
# (8765 downloads to 8770 LocalSend's Desk calls).
HOST_PORTS_TAKEN = (53317, 22220, 8765, 8766, 8767, 8768, 8769, 8770)
HOST_DESKS_MAX = 4                             # tchost.DESKS_LIMIT
HOST_FILE = '/etc/thinclient/host.json'        # P281: what a desk VM hands its host (thinclient-desk), and the host reads
HOST_USB_PORT = re.compile(r'^[0-9]{1,3}-[0-9]{1,3}(\.[0-9]{1,3}){0,6}$')   # a USB port path: bus-port[.port...]
HOST_OUTPUT = re.compile(r'^[A-Za-z][A-Za-z0-9-]{0,31}$')               # a monitor port, as the kernel names it
MENU_DEFAULTS = ('thinclient', 'other')
LOGO_NAMES = ('logo.svg', 'logo.png')
LOGO_MAX_BYTES = 2 * 1024 * 1024
# P374 (26 December 2026): the signed settings file at most this large (256 KB before; 100 sites with icons need more).
SETTINGS_MAX_BYTES = 2 * 1024 * 1024
SHA256 = re.compile(r'^[0-9a-f]{64}$')
PAGES_DIR = '/usr/share/thinclient/pages'      # the start page, its settings and the logo in force
START_PAGE = 'file://' + PAGES_DIR + '/start.html'
TAILNET_RESERVED_PORTS = {41641}
ENROL_PAGE = 'http://127.0.0.1:8769'          # P235: the enrolment page (thinclient-enrol serve; 8768 is P219's helper)
# The first run after the start of the two timers whose interval the settings set in a drop-in. Their units in the
# image say the same (a test compares them). A drop-in must state it again: an empty "OnUnitActiveSec=" clears every
# trigger of the timer, OnBootSec= too (systemd.timer). Without it the support report never ran on a Universal Client
# (14 December 2026), whose image carries the drop-in from the first second: the timer was left with only
# "an hour after the last run", and there was no last run.
REPORT_FIRST_SECONDS = 240     # thinclient-support-report.timer: the Wi-Fi, the vault and the node are up by then
PRINTERS_FIRST_SECONDS = 90    # thinclient-printers.timer
HOST = re.compile(r'^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$')
HOST_PATTERN = re.compile(r'^(\*\.)?' + HOST.pattern[1:])
PRINTER_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_-]{0,31}$')
PATH = re.compile(r'^/[A-Za-z0-9._/-]{1,120}$')
LANGUAGE = re.compile(r'^[a-z]{2,3}(-[A-Z]{2})?$')
TIMEZONE = re.compile(r'^(UTC|[A-Z][A-Za-z_]+(/[A-Z][A-Za-z0-9_+-]+){1,2})$')
ZONEINFO = '/usr/share/zoneinfo'


def language(s):
    """The browsers' language: the language setting, or the locale's (22 December 2026)."""
    return s.get('language') or LOCALES.get(s.get('locale'), LOCALES[DEFAULTS['locale']])['language']


def timezone(s):
    """The PC's time zone: the timezone setting, or the locale's (22 December 2026)."""
    return s.get('timezone') or LOCALES.get(s.get('locale'), LOCALES[DEFAULTS['locale']])['timezone']


LAYOUT = re.compile(r'^[a-z]{2,8}(\([a-z0-9_-]{1,20}\))?$')
HOSTNAME_PREFIX = re.compile(r'^[a-z][a-z0-9-]{0,30}$')
UNSAFE = set(' "\'\\<>`$')
# The consent extension's fixed identity (its public key is in the extension's manifest).
CONSENT_EXTENSION_ID = 'oeamfjpiepmaannnpmndjggndklooipa'
OFFLINE_PAGE = 'chrome-extension://' + CONSENT_EXTENSION_ID + '/offline.html'   # P198, 29 December 2026
RELOAD_PAGE = 'chrome-extension://' + CONSENT_EXTENSION_ID + '/loading.html'    # 1 January 2027: "Load again"
CONSENT_EXTENSION_DIR = '/usr/share/thinclient/consent-extension'
# P219: the Web app. Its browser runs as the user tcweb in its own sandbox, which sees WEB_ETC in place of the kiosk's
# policy folder; its pages and its extension are in the image.
WEB_EXTENSION_ID = 'lhoaaknafkhmaobgejemdbnnmagkahfd'
WEB_BT_HOST = 'in.unformat.thinclient_webbt'   # P310: the Web app's one native helper (thinclient-web-bt-host)
WEB_EXTENSION_DIR = '/usr/share/thinclient/web-extension'
WEB_PAGES_DIR = '/usr/share/thinclient/web'
WEB_TILES = 'file://' + WEB_PAGES_DIR + '/tiles.html'
# P257 (owner, 15 December 2026): the Web app's tab strip, the Web browser's first window (an extension page: one tab per
# open site, and the sites' tiles below them while no site is in front).
WEB_STRIP = 'chrome-extension://' + WEB_EXTENSION_ID + '/tabs.html'
WEB_ETC = '/etc/thinclient-web'
WEB_HOME = '/home/tcweb'
WEB_DOWNLOADS = WEB_HOME + '/Files'          # the handover folder, as the Web browser sees it
# P374 (owner, 26 December 2026; CONTRACT section 16): the hosts no site may open (private mail, file sharing, storage,
# social media), {"version": 1, "hosts": {"mail": [], "transfer": [], "storage": [], "social": []}}. The ERP writes
# the file (thinclient_sessions/web_never.json); the image build copies it here. An entry covers the host and everything
# below it and wins over every listed site.
WEB_NEVER_IMAGE = '/usr/share/thinclient/web-never.json'
WEB_NEVER_FILE = os.environ.get('THINCLIENT_WEB_NEVER', WEB_NEVER_IMAGE)
WEB_NEVER_GROUPS = ('mail', 'transfer', 'storage', 'social')
WEB_DESK_MARKER = 'thinclient=1'            # the query parameter on the Desk's start address (the Desk side reads it)
SITE_ID = re.compile(r'^[a-z][a-z0-9-]{0,31}$')
SITE_NAME = re.compile(r'^[\w][\w .,()&/-]{0,39}$')
ICON = re.compile(r'^data:image/(png|svg\+xml|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}$')
ICON_MAX = 16 * 1024
# The browser's own pages (P194, 11 December 2026). Since Chromium 147 the blocklist's "*" no longer covers them: on the
# kiosk's Chromium 156, Ctrl+H, Ctrl+J, Ctrl+Shift+Delete and Ctrl+Shift+O opened history, downloads, "clear browsing
# data" and bookmarks, and chrome://settings, policy and flags opened as well (checked on the test VM). Chromium 156
# honours an entry per scheme; the pages the shortcuts and the menu open are also listed by name, so they stay blocked
# if a later Chromium narrows the scheme entries as it narrowed "*".
INTERNAL_SCHEMES = ['chrome://*', 'chrome-untrusted://*', 'devtools://*', 'view-source:*']
INTERNAL_PAGES = ['chrome://history', 'chrome://downloads', 'chrome://settings', 'chrome://bookmarks',
                  'chrome://policy', 'chrome://flags', 'chrome://extensions', 'chrome://inspect', 'chrome://version',
                  'chrome://about', 'chrome://chrome-urls', 'chrome://net-internals', 'chrome://task-manager',
                  'chrome://newtab', 'chrome://password-manager', 'chrome://management']
# The browser pages the kiosk itself needs: print preview, its preview pane and the PDF viewer (printing needs them).
KIOSK_BROWSER_PAGES = ['chrome://print', 'chrome-untrusted://print', 'chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai']


class SettingsError(ValueError):
    pass


def host_ok(text):
    """A host name or an IPv4 address."""
    if not isinstance(text, str):
        return False
    try:
        ipaddress.IPv4Address(text)
        return True
    except ValueError:
        return bool(HOST.match(text.lower())) and not text.replace('.', '').isdigit()


def is_ip(text):
    try:
        ipaddress.IPv4Address(text)
        return True
    except ValueError:
        return False


def plain_url(text, schemes=('https',), path_ok=True):
    """A plain address: the scheme, a host, no user, no query, no shell or HTML characters."""
    if not isinstance(text, str) or any(c in UNSAFE for c in text):
        return False
    u = urlsplit(text)
    return (u.scheme in schemes and bool(u.hostname) and host_ok(u.hostname) and not u.username and not u.password
            and not u.query and not u.fragment and (path_ok or u.path in ('', '/')))


def in_tailnet_range(address):
    """The shared range private networks use (100.64/10): first number 100, second 64 to 127."""
    first, second = ipaddress.IPv4Address(address).packed[:2]
    return first == 100 and 64 <= second <= 127


def signin_errors(tn):
    """P193: the sign-in gate's address (a private-network address) and the host names sent there, both or neither."""
    errors, address, hosts = [], tn.get('signin_address', ''), tn.get('signin_hosts', [])
    if not isinstance(hosts, list) or len(hosts) > LIMITS['signin_hosts'][1]:
        return ['tailnet.signin_hosts: a list of at most 10 host names']
    if address:
        try:
            ok = in_tailnet_range(address)
        except (ValueError, TypeError):
            ok = False
        if not ok:
            errors.append('tailnet.signin_address: a private-network address (100.64/10)')
    if any(not isinstance(h, str) or is_ip(h) or not host_ok(h) for h in hosts):
        errors.append('tailnet.signin_hosts: host names only, no addresses')
    if bool(address) != bool(hosts):
        errors.append('tailnet.signin_address and tailnet.signin_hosts go together')
    return errors


def signin_allowed_errors(s):
    """P198 (review of c75a75446): each sign-in host must open in the Desk window (under the Desk's host or one of
    allowed_hosts, as its URLAllowlist; without allowed_hosts the Desk's domain, as check fills it in). Outside it, a
    step of the sign-out at the sign-in service would be refused there and could leave the person signed in.
    Not part of check(): it stops the render and the signed file (thinclient.py), never a PC in the field, which logs
    it and applies the file anyway (thinclient-settings load), so a kept last good copy is never refused for it."""
    hosts = (s.get('tailnet') or {}).get('signin_hosts') or []
    if not s['desk_url'] or not isinstance(hosts, list):
        return []
    desk = (urlsplit(s['desk_url']).hostname or '').lower()
    allowed = [h.lower()[2:] if h.startswith('*.') else h.lower() for h in s['allowed_hosts'] if isinstance(h, str)]
    if not allowed and desk:
        parts = desk.split('.')
        allowed = [desk if len(parts) <= 2 or is_ip(desk) else '.'.join(parts[1:])]
    return [f"tailnet.signin_hosts: {h!r} does not open in the Desk window (not under the Desk's host or allowed_hosts)"
            for h in hosts if isinstance(h, str) and not any(_under(h.lower(), d) for d in [desk] + allowed if d)]


def _int(errors, name, value, key=None):
    low, high = LIMITS[key or name]
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        errors.append(f'{name}: a whole number from {low} to {high}')


def _list(errors, name, value):
    low, high = LIMITS[name]
    if not isinstance(value, list):
        errors.append(f'{name} must be a list')
        return False
    if not low <= len(value) <= high:
        errors.append(f'{name}: {low} to {high} entries')
        return False
    return True


def merged(raw, ignored=None):
    """The defaults with the file's values. A name this version does not know is refused, unless `ignored` is a list:
    then it is left out and its name added there (P222, 11 December 2026: a thin client takes a signed file written
    for a newer version; the signing tool and the profile check stay strict)."""
    if not isinstance(raw, dict):
        raise SettingsError('the settings must be a JSON object')
    out = copy.deepcopy(DEFAULTS)
    unknown = set(raw) - set(DEFAULTS) - {'_comment'}
    if unknown and ignored is None:
        raise SettingsError('unknown settings: ' + ', '.join(sorted(unknown)))
    for key, value in raw.items():
        if key == '_comment':
            continue
        if key in unknown:
            ignored.append(key)
            continue
        if key in GROUPS:
            if not isinstance(value, dict):
                raise SettingsError(key + ' must be an object')
            value = {k: v for k, v in value.items() if k not in RETIRED.get(key, ())}
            extra = set(value) - set(DEFAULTS[key])
            if extra and ignored is None:
                raise SettingsError(f'unknown {key} settings: ' + ', '.join(sorted(extra)))
            if extra:
                ignored.extend(f'{key}.{name}' for name in sorted(extra))
            out[key].update({k: v for k, v in value.items() if k not in extra})
        else:
            out[key] = value
    if ignored is not None:
        ignored.sort()
    return out


def check(raw, ignored=None):
    """Return the complete settings, or raise SettingsError listing every problem. With `ignored` (a list), names this
    version does not know are left out and listed there instead of refused; every known value is checked as before."""
    s = merged(raw, ignored)
    errors = []
    _int(errors, 'serial', s['serial'])
    if s['desk_url'] and not plain_url(s['desk_url']):
        errors.append('desk_url must be a plain https:// address')
    if _list(errors, 'allowed_hosts', s['allowed_hosts']):
        for h in s['allowed_hosts']:
            if not isinstance(h, str) or not HOST_PATTERN.match(h.lower()):
                errors.append(f'allowed_hosts: {h!r} is not a host name (a leading "*." is allowed)')
    if s['locale'] not in LOCALES:
        errors.append('locale must be one of ' + ', '.join(sorted(LOCALES)))
    if not isinstance(s['language'], str) or (s['language'] and not LANGUAGE.match(s['language'])):
        errors.append('language must look like en-IN, or be "" (the locale\'s)')
    if not isinstance(s['timezone'], str) or (s['timezone'] and not TIMEZONE.match(s['timezone'])):
        errors.append('timezone must be UTC or Area/City, or "" (the locale\'s)')
    if not isinstance(s['keyboard_layout'], str) or not LAYOUT.match(s['keyboard_layout']):
        errors.append('keyboard_layout must be an XKB layout such as us or de(nodeadkeys)')
    scale = s['display_scale']
    if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not \
            LIMITS['display_scale'][0] <= scale <= LIMITS['display_scale'][1]:
        errors.append('display_scale: 0.5 to 3.0')
    if not isinstance(s['silent_printing'], bool):
        errors.append('silent_printing must be true or false')
    names = []
    if _list(errors, 'printers', s['printers']):
        for i, p in enumerate(s['printers']):
            if not isinstance(p, dict):
                errors.append(f'printers[{i}] must be an object')
                continue
            extra = set(p) - {'name', 'address', 'path', 'description', 'location'}
            if extra and ignored is None:
                errors.append(f'printers[{i}]: unknown keys ' + ', '.join(sorted(extra)))
            elif extra:
                ignored.extend(f'printers[{i}].{name}' for name in sorted(extra))
                for name in extra:
                    del p[name]
            name = p.get('name')
            if not isinstance(name, str) or not PRINTER_NAME.match(name):
                errors.append(f'printers[{i}].name: a letter, then letters, digits, - or _ (up to 32)')
            elif name in names:
                errors.append(f'printers[{i}].name: {name} is used twice')
            else:
                names.append(name)
            if not host_ok(p.get('address')):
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
    _int(errors, 'printer_retry_seconds', s['printer_retry_seconds'])
    if s['update_url'] and not plain_url(s['update_url']):
        errors.append('update_url must be a plain https:// folder address')
    _int(errors, 'update_max_kbps', s['update_max_kbps'])
    if s['boot_server'] and not host_ok(s['boot_server']):
        errors.append('boot_server must be a host name or IPv4 address')
    tn = s['tailnet']
    if tn['login_server'] and not plain_url(tn['login_server'], path_ok=False):
        errors.append('tailnet.login_server must be a plain https:// address (or "" for no join)')
    if not isinstance(tn['hostname_prefix'], str) or not HOSTNAME_PREFIX.match(tn['hostname_prefix']):
        errors.append('tailnet.hostname_prefix: a lower-case letter, then letters, digits or - (up to 31)')
    _int(errors, 'tailnet.vnc_port', tn['vnc_port'], 'vnc_port')
    if tn['vnc_port'] in TAILNET_RESERVED_PORTS:
        errors.append('tailnet.vnc_port: not 41641')
    errors.extend(signin_errors(tn))
    _int(errors, 'support.consent_timeout_seconds', s['support']['consent_timeout_seconds'], 'consent_timeout_seconds')
    _int(errors, 'support.max_session_minutes', s['support']['max_session_minutes'], 'max_session_minutes')
    _int(errors, 'support.report_minutes', s['support']['report_minutes'], 'report_minutes')
    _int(errors, 'settings_interval_minutes', s['settings_interval_minutes'])
    _int(errors, 'settings_safety_minutes', s['settings_safety_minutes'])     # P374
    _int(errors, 'offline_hours', s['offline_hours'])     # P198, the last copy (29 December 2026)
    _int(errors, 'desk_answer_seconds', s['desk_answer_seconds'])     # 1 January 2027 (tcfrozen.py)
    ss = s['start_screen']
    if ss['logo'] not in ('',) + LOGO_NAMES:
        errors.append('start_screen.logo: "", "logo.svg" or "logo.png"')
    if ss['logo'] and not (isinstance(ss['logo_sha256'], str) and SHA256.match(ss['logo_sha256'])):
        errors.append("start_screen.logo_sha256: the logo file's SHA-256, 64 lower-case hex digits")
    if not ss['logo'] and ss['logo_sha256']:
        errors.append('start_screen.logo_sha256 without a logo')
    if ss['style'] not in ('flip', 'tiles'):
        errors.append('start_screen.style: "flip" or "tiles"')
    _int(errors, 'start_screen.grid', ss['grid'], 'grid')
    if ss['style'] == 'tiles' and isinstance(ss['grid'], int) and ss['grid'] > 24:
        errors.append('start_screen.grid: at most 24 tiles per side')
    _int(errors, 'start_screen.seconds', ss['seconds'], 'seconds')
    if ss['repeat'] not in ('alternate', 'once'):
        errors.append('start_screen.repeat: "alternate" or "once"')
    _int(errors, 'boot_menu.seconds', s['boot_menu']['seconds'], 'menu_seconds')
    _int(errors, 'boot_menu.stick_seconds', s['boot_menu']['stick_seconds'], 'stick_seconds')
    if s['boot_menu']['default'] not in MENU_DEFAULTS:
        errors.append('boot_menu.default: "thinclient" or "other"')
    errors.extend(web_errors(s))
    errors.extend(personal_errors(s))
    errors.extend(touchpad_errors(s))
    for key in ('screen_off_minutes', 'poweroff_minutes'):     # P251
        _int(errors, 'power.' + key, s['power'][key])
    _int(errors, 'update.remind_hours', s['update']['remind_hours'])     # P258
    _int(errors, 'update.windows_job_idle_minutes', s['update']['windows_job_idle_minutes'])     # Windows jobs
    errors.extend(phone_approval_errors(s['update']['phone_approval']))     # phone-approved updates (choice B)
    _int(errors, 'clock.server_wait_seconds', s['clock']['server_wait_seconds'])     # the clock
    _int(errors, 'lock.idle_minutes', s['lock']['idle_minutes'])     # the session lock
    _int(errors, 'lock.unlock_seconds', s['lock']['unlock_seconds'])
    _int(errors, 'lock.stuck_restart_seconds', s['lock']['stuck_restart_seconds'])
    if not isinstance(s['lock']['phone_unlock'], bool):
        errors.append('lock.phone_unlock must be true or false')
    for key in ('sign_in', 'unlock'):     # P422: the phone's code
        if not isinstance(s['phone_signin'][key], bool):
            errors.append(f'phone_signin.{key} must be true or false')
    _int(errors, 'phone_signin.minimum_signal', s['phone_signin']['minimum_signal'])
    errors.extend(builds_errors(s))     # P279
    errors.extend(admin_errors(s))     # P287
    errors.extend(host_errors(s['host']))     # P281
    errors.extend(localsend_errors(s))     # P308
    errors.extend(usb_errors(s))     # P309
    errors.extend(media_errors(s))     # the camera and the microphone
    if errors:
        raise SettingsError('the thin-client settings have problems:\n  ' + '\n  '.join(errors))
    if s['desk_url'] and not s['allowed_hosts']:
        host = urlsplit(s['desk_url']).hostname.lower()
        parts = host.split('.')
        s['allowed_hosts'] = [host if len(parts) <= 2 or is_ip(host) else '.'.join(parts[1:])]
    s['default_printer'] = s['default_printer'] or (names[0] if names else '')
    s['web']['sites'] = [dict(site, hosts=[h.lower() for h in site.get('hosts') or [urlsplit(site['url']).hostname]],
                              icon=site.get('icon', '')) for site in s['web']['sites']]
    return s


def phone_approval_errors(value):
    """update.phone_approval: off (None or {"mode": "off"}) or on with the thin client's first list of phones, its
    shape and keys checked by the reader itself (tcphoneupdate.settings_switch)."""
    phones = value.get('trusted_phones') if isinstance(value, dict) else None
    if isinstance(phones, dict) and isinstance(phones.get('phones'), list):
        low, high = LIMITS['update.phone_approval.phones']
        if not low <= len(phones['phones']) <= high:
            return [f'update.phone_approval.trusted_phones.phones: {low} to {high} phones']
    try:
        tcphoneupdate.settings_switch(value)
    except tcphoneupdate.Refused as exc:
        if exc.code == 'config_phones':
            return ['update.phone_approval.trusted_phones: the thin client\'s first list of phones, exactly as the ERP '
                    'gives it (product thinclient, channel stable or trial, no prev, 1 to 20 phone keys)']
        return ['update.phone_approval: {"mode": "off"}, or {"mode": "key-and-phone", "trusted_phones": {...}}']
    return []


def our_domains(s):
    """The Desk's host and the allowed hosts (without "*."), or the Desk's domain when no host is allowed (as check
    fills it in): the sites that are ours."""
    desk = (urlsplit(s['desk_url']).hostname or '').lower() if s['desk_url'] else ''
    hosts = [h.lower()[2:] if h.startswith('*.') else h.lower() for h in s['allowed_hosts'] if isinstance(h, str)]
    if desk and not hosts:
        parts = desk.split('.')
        hosts = [desk if len(parts) <= 2 or is_ip(desk) else '.'.join(parts[1:])]
    return [h for h in [desk] + hosts if h]


def own_hosts(s):
    """P198 (CONTRACT section 10, 25 December 2026): the hosts of our own sites, for the kiosk extension (desk.json): the
    Desk's host and allowed_hosts (without "*."; each covers its subdomains, as in the Desk window's URLAllowlist), then
    media.hosts (each exactly; they are under those already). A link to one of them opens in the running Desk."""
    media = [h.lower() for h in (s.get('media') or {}).get('hosts') or [] if isinstance(h, str)]
    return list(dict.fromkeys(our_domains(s) + media))


def media_errors(s):
    """The hosts that use the camera and the microphone without a question: host names or addresses, each exactly, and
    each one of ours (the Desk's host or under one of allowed_hosts)."""
    errors, hosts = [], s['media']['hosts']
    if _list(errors, 'media.hosts', hosts):
        ours = our_domains(s)
        for h in hosts:
            if not isinstance(h, str) or not (HOST.match(h) or is_ip(h)):
                errors.append(f'media.hosts: {h!r} is not a host name in lower case (no "*.": each host exactly)')
            elif not any(h == d or (not is_ip(h) and h.endswith('.' + d)) for d in ours):
                errors.append(f"media.hosts: {h} is not one of ours (the Desk's host or under allowed_hosts)")
    return errors


def media_urls(s):
    """The camera and microphone policy's entries: the Desk's host and media.hosts, each exactly ("https://" and the
    host, no "[*.]"), so no other site under our domains, and nothing outside them, gets them without a question."""
    desk = (urlsplit(s['desk_url']).hostname or '').lower() if s['desk_url'] else ''
    return ['https://' + h for h in dict.fromkeys(h for h in [desk] + list(s['media']['hosts']) if h)]


def localsend_errors(s):
    """P308: LocalSend's switches, the size limit, the file types and who may send."""
    errors, ls = [], s['localsend']
    for key in ('receive', 'send'):
        if not isinstance(ls[key], bool):
            errors.append(f'localsend.{key} must be true or false')
    _int(errors, 'localsend.max_mb', ls['max_mb'])
    types = ls['allowed_types']
    if types != ['any'] and _list(errors, 'localsend.allowed_types', types):
        if any(t not in LOCALSEND_TYPES for t in types) or len(set(types)) != len(types):
            errors.append('localsend.allowed_types: ' + ', '.join(LOCALSEND_TYPES) + ', each once; or ["any"] alone')
    if ls['peers'] not in LOCALSEND_PEERS:
        errors.append('localsend.peers: "all" or "organization"')
    return errors


def builds_errors(s):
    """P279: the build VM's switch, the thin clients it is on and off for, its shares, idle time and the admin's keys."""
    errors, b = [], s['builds']
    if not isinstance(b['enabled'], bool):
        errors.append('builds.enabled must be true or false')
    for name in ('machines', 'skip_machines'):
        if _list(errors, 'builds.' + name, b[name]):
            for m in b[name]:
                if not isinstance(m, str) or not BUILD_MACHINE.match(m):
                    errors.append(f"builds.{name}: {m!r} is not a thin client's name (thinclient-1a2b3c) or the end of "
                                  'its address (1a2b3c)')
            if all(isinstance(m, str) for m in b[name]) and len(set(b[name])) != len(b[name]):
                errors.append(f'builds.{name}: a thin client is listed twice')
    for key in ('memory_percent', 'cpu_percent', 'disk_gb', 'idle_stop_minutes', 'host_reserve_mb',
                'give_back_minutes'):
        _int(errors, 'builds.' + key, b[key])
    return errors


def admin_errors(s):
    """P287: the admins' SSH public keys: one public key line each (no options, never a private key), each once."""
    errors, keys = [], s['admin']['ssh_keys']
    if _list(errors, 'admin.ssh_keys', keys):
        for i, key in enumerate(keys):
            if not isinstance(key, str) or not ADMIN_KEY.match(key):
                errors.append(f'admin.ssh_keys[{i}]: one SSH public key line (type, key, optional comment; no '
                              'options, never a private key)')
        blobs = [k.split()[1] for k in keys if isinstance(k, str) and len(k.split()) > 1]
        if len(set(blobs)) != len(blobs):
            errors.append('admin.ssh_keys: a key is listed twice')
    return errors


def usb_errors(s):
    """P309: the USB block's switch and the classes it allows."""
    errors, u = [], s['usb']
    if not isinstance(u.get('block_storage'), bool):
        errors.append('usb.block_storage must be true or false')
    classes = u.get('allow_classes')
    if _list(errors, 'usb.allow_classes', classes):
        if not all(isinstance(c, str) and USB_CLASS.match(c) for c in classes):
            errors.append('usb.allow_classes: USB interface classes, two lower-case hex digits each (such as "07")')
        elif len(set(classes)) != len(classes):
            errors.append('usb.allow_classes: a class is listed twice')
        else:
            never = sorted(set(classes) & set(USB_NEVER))
            if never:
                errors.append('usb.allow_classes: never ' + ', '.join(never) + ' (storage and cameras stay blocked; '
                              'use usb.block_storage, owner only)')
            missing = [c for c in USB_REQUIRED if c not in classes]
            if missing:
                errors.append('usb.allow_classes: must keep ' + ', '.join(missing) + ' (keyboards and mice, hubs)')
    ids = u.get('allow_ids')
    if _list(errors, 'usb.allow_ids', ids):
        if not all(isinstance(i, str) and USB_ID.match(i) for i in ids):
            errors.append('usb.allow_ids: USB IDs, "vvvv:pppp" in lower-case hex (such as "096e:0807")')
        elif len(set(ids)) != len(ids):
            errors.append('usb.allow_ids: an ID is listed twice')
    return errors


def host_errors(h):
    """P281: the host's switch, its memory floor, the number of desks, each desk's memory, the pinned seats and how
    long one desk may hold the shared Bluetooth."""
    errors = []
    if not isinstance(h.get('enabled'), bool):
        errors.append('host.enabled must be true or false')
    _int(errors, 'host.min_memory_gb', h.get('min_memory_gb'))
    _int(errors, 'host.desks_max', h.get('desks_max'))
    _int(errors, 'host.min_cpu_cores', h.get('min_cpu_cores'))
    _int(errors, 'host.min_monitors', h.get('min_monitors'))
    _int(errors, 'host.second_desk_memory_gb', h.get('second_desk_memory_gb'))
    if not errors and h['second_desk_memory_gb'] < h['min_memory_gb']:
        errors.append('host.second_desk_memory_gb: not under host.min_memory_gb')
    _int(errors, 'host.zram_percent', h.get('zram_percent'))
    _int(errors, 'host.swap_gb', h.get('swap_gb'))
    _int(errors, 'host.bluetooth_hold_seconds', h.get('bluetooth_hold_seconds'))
    _int(errors, 'host.localsend_port', h.get('localsend_port'))
    _int(errors, 'host.desk_room_margin_mb', h.get('desk_room_margin_mb'))
    port = h.get('localsend_port')
    if isinstance(port, int) and not isinstance(port, bool) and \
            any(port <= taken < port + HOST_DESKS_MAX for taken in HOST_PORTS_TAKEN):
        errors.append('host.localsend_port: the desks\' ports (this and the next three) must not include '
                      + ', '.join(str(p) for p in HOST_PORTS_TAKEN))
    memory = h.get('desk_memory_mb')
    if memory != 0:
        _int(errors, 'host.desk_memory_mb', memory)
        if errors and errors[-1].startswith('host.desk_memory_mb'):
            errors[-1] += ', or 0 (shared out by the PC\'s memory)'
    if _list(errors, 'host.seats', h.get('seats')):
        seen = set()
        for i, pin in enumerate(h['seats']):
            where = f'host.seats[{i}]'
            if not isinstance(pin, dict) or set(pin) - {'desk', 'usb', 'output'} or len(pin) != 2 or 'desk' not in pin:
                errors.append(f'{where}: {{"desk": 1-4, "usb": "1-2.3"}} or {{"desk": 1-4, "output": "HDMI-A-2"}}')
                continue
            desk = pin['desk']
            if isinstance(desk, bool) or not isinstance(desk, int) or not 1 <= desk <= 4:
                errors.append(f'{where}.desk: a whole number from 1 to 4')
            if 'usb' in pin and not (isinstance(pin['usb'], str) and HOST_USB_PORT.match(pin['usb'])):
                errors.append(f'{where}.usb: a USB port path such as 1-2 or 1-2.3')
            if 'output' in pin and not (isinstance(pin['output'], str) and HOST_OUTPUT.match(pin['output'])):
                errors.append(f'{where}.output: a monitor port such as HDMI-A-2 or DP-1')
            key = ('usb', pin['usb']) if 'usb' in pin else ('output', pin.get('output'))
            if isinstance(key[1], str):
                if key in seen:
                    errors.append(f'{where}: {key[1]} is pinned twice')
                seen.add(key)
    return errors


def _under(host, domain):
    return host == domain or host.endswith('.' + domain)


def desk_domains(s):
    """The Desk's own host, its allowed hosts and the sign-in hosts: the Web browser must never open them, so it can
    never carry the Desk's session."""
    out = [(urlsplit(s['desk_url']).hostname or '').lower()] if s['desk_url'] else []
    for h in list(s['allowed_hosts']) + list(s['tailnet'].get('signin_hosts') or []):
        if isinstance(h, str):
            out.append(h.lower()[2:] if h.startswith('*.') else h.lower())
    return [h for h in out if h]


def web_errors(s):
    """P219: the Web app's settings. The sites' hosts are host names (no addresses, no private names), never the
    Desk's own domains."""
    errors, w = [], s['web']
    for key in ('idle_minutes', 'save_seconds', 'handover_mb', 'memory_max_mb'):
        _int(errors, 'web.' + key, w[key])
    if not isinstance(w['pdf_download'], bool):
        errors.append('web.pdf_download must be true or false')
    ports = w['ports']
    low, high = LIMITS['web.ports']
    if not isinstance(ports, list) or not low <= len(ports) <= high or any(
            isinstance(p, bool) or not isinstance(p, int) or not 1 <= p <= 65535 for p in ports) \
            or len(set(ports)) != len(ports):
        errors.append(f'web.ports: {low} to {high} different port numbers from 1 to 65535')
    sites = w['sites']
    if not isinstance(sites, list) or not LIMITS['web.sites'][0] <= len(sites) <= LIMITS['web.sites'][1]:
        return errors + [f"web.sites: a list of at most {LIMITS['web.sites'][1]} sites"]
    ids, total = [], 0
    try:
        desk = desk_domains(s)
    except (TypeError, ValueError, AttributeError):   # a bad Desk address is reported by its own check
        desk = []
    for i, site in enumerate(sites):
        where = f'web.sites[{i}]'
        if not isinstance(site, dict):
            errors.append(where + ' must be an object')
            continue
        extra = set(site) - {'id', 'name', 'url', 'hosts', 'icon'}
        if extra:
            errors.append(f'{where}: unknown keys ' + ', '.join(sorted(extra)))
        sid = site.get('id')
        if not isinstance(sid, str) or not SITE_ID.match(sid):
            errors.append(f'{where}.id: a lower-case letter, then letters, digits or - (up to 32)')
        elif sid in ids:
            errors.append(f'{where}.id: {sid} is used twice')
        else:
            ids.append(sid)
        if not isinstance(site.get('name'), str) or not SITE_NAME.match(site['name']):
            errors.append(f'{where}.name: up to 40 letters, digits, spaces and .,()&/-')
        url = site.get('url')
        if not plain_url(url) or is_ip(urlsplit(url).hostname or ''):
            errors.append(f'{where}.url must be a plain https:// address with a host name')
            url = None
        hosts = site.get('hosts', [urlsplit(url).hostname if url else ''])
        low, high = LIMITS['web.site_hosts']
        if not isinstance(hosts, list) or not low <= len(hosts) <= high:
            errors.append(f'{where}.hosts: {low} to {high} host names')
            continue
        total += len(hosts)
        for h in hosts:
            if not isinstance(h, str) or is_ip(h) or not host_ok(h) or '.' not in h:
                errors.append(f'{where}.hosts: {h!r} is not a host name with a domain (no addresses)')
                continue
            h = h.lower()
            if h.endswith(('.local', '.lan', '.internal', '.home.arpa', '.ts.net', '.localhost')) or h == 'localhost':
                errors.append(f'{where}.hosts: {h} is a private name')
            if any(_under(h, d) or _under(d, h) for d in desk):
                errors.append(f"{where}.hosts: {h} is the Desk's own domain (the Web browser never opens the Desk)")
        if url and isinstance(hosts, list) and all(isinstance(h, str) for h in hosts) and \
                not any(_under(urlsplit(url).hostname.lower(), h.lower()) for h in hosts):
            errors.append(f"{where}.url: its host is not under the site's hosts")
        icon = site.get('icon', '')
        if icon and not (isinstance(icon, str) and ICON.match(icon) and len(icon) <= ICON_MAX):
            errors.append(f'{where}.icon: "" or a data:image/png, svg+xml, jpeg or webp base64 address up to 16 KB')
    if total > LIMITS['web.hosts_total'][1]:
        errors.append(f"web.sites: at most {LIMITS['web.hosts_total'][1]} host names together")
    for key in ('media_sites', 'upload_sites', 'download_sites'):
        chosen = w[key]
        if chosen is None and key != 'media_sites':
            continue        # P374: absent, every listed site keeps uploads and downloads on
        if _list(errors, 'web.' + key, chosen):
            for sid in chosen:
                if not isinstance(sid, str) or sid not in ids:
                    errors.append(f'web.{key}: {sid!r} is not the id of one of web.sites')
            if len(set(m for m in chosen if isinstance(m, str))) != len(chosen):
                errors.append(f'web.{key}: each site once')
    return errors


EXTENSION_SOURCE = re.compile(r'^https://(\*\.)?[a-z0-9.-]{1,200}(/[A-Za-z0-9._~*/-]{0,200})?$')


def personal_errors(s):
    """P236: the personal profile's machine settings."""
    errors, p = [], s['personal']
    for key in ('memory_max_mb', 'session_mb', 'offer_wait_seconds'):
        _int(errors, 'personal.' + key, p[key])
    ports = p['ports']
    low, high = LIMITS['personal.ports']
    if not isinstance(ports, list) or not low <= len(ports) <= high or any(
            isinstance(x, bool) or not isinstance(x, int) or not 1 <= x <= 65535 for x in ports) \
            or len(set(ports)) != len(ports):
        errors.append(f'personal.ports: {low} to {high} different port numbers from 1 to 65535')
    sources = p['extension_sources']
    low, high = LIMITS['personal.extension_sources']
    if not isinstance(sources, list) or not low <= len(sources) <= high or any(
            not isinstance(x, str) or not EXTENSION_SOURCE.match(x) for x in sources):
        errors.append(f'personal.extension_sources: at most {high} https:// address patterns (Chromium\'s '
                      'ExtensionInstallSources)')
    return errors


def touchpad_errors(s):
    """P247: the touchpad's settings."""
    errors, t = [], s['touchpad']
    if not isinstance(t['tap'], bool):
        errors.append('touchpad.tap must be true or false')
    if t['scroll'] not in TOUCHPAD_SCROLL:
        errors.append('touchpad.scroll: "natural" or "traditional"')
    return errors


# ---------- what the settings become on the thin client ----------

def chromium_flags(s, consent=True):
    flags = ['--kiosk', '--no-first-run', '--no-default-browser-check', '--noerrdialogs',
             '--disable-session-crashed-bubble', '--disable-features=Translate,MediaRouter',
             '--ozone-platform=wayland', '--password-store=basic',
             f"--lang={language(s)}", f"--force-device-scale-factor={s['display_scale']}"]
    if s['silent_printing']:
        flags.append('--kiosk-printing')
    if consent:   # the support-screen consent prompt and banner (P194): our own extension, loaded from the image
        flags[5] = '--disable-features=Translate,MediaRouter,DisableLoadExtensionCommandLineSwitch'
        flags.append('--load-extension=' + CONSENT_EXTENSION_DIR)
    if (s.get('web') or {}).get('sites'):
        # P219: while the Web app is in front the Desk's window is hidden, and Chromium would slow its timers; the Desk
        # must keep saving the Web app's downloads within seconds (its download sweep), so it is never slowed.
        flags += ['--class=thinclient-desk', '--disable-backgrounding-occluded-windows',
                  '--disable-renderer-backgrounding', '--disable-background-timer-throttling']
    return flags


def chromium_policy(s, wifi=False, consent=True):
    allow = []
    desk_host = urlsplit(s['desk_url']).hostname if s['desk_url'] else None
    for h in ([desk_host] if desk_host else []) + s['allowed_hosts']:
        h = h[2:] if h.startswith('*.') else h
        if h not in allow:
            allow.append(h)
    # Chromium's Local Network Access (owner's HP, 10 December 2026): the sign-in host is reached through the sign-in
    # gate's private-network address (P193), and Chromium blocks a page on a public address (the Drive) from calling
    # an address on a private network unless a policy allows that page. Our own sites are allowed; nothing else is.
    local_network = [('https://' if is_ip(h) else 'https://[*.]') + h for h in allow]
    allow.append('file://' + PAGES_DIR)          # the start page (logo, then the Desk; or why it waits)
    if consent:
        allow.append(OFFLINE_PAGE)               # P198: the last copy, for a Desk tab whose load failed (offline.js)
        allow.append(RELOAD_PAGE)                # 1 January 2027: "Load again" passes the Desk's tab through it
    if wifi:
        allow.append('http://127.0.0.1:8766')   # the start-up Wi-Fi page (thinclient-wifi)
    allow.append('http://127.0.0.1:8767')       # the administrator-approval page (thinclient-tailnet)
    allow.append(ENROL_PAGE)                    # P235: the Universal Client's enrolment page (thinclient-enrol)
    # P236: the start page's Work and Personal buttons open the helper's /choose, which goes on to the Desk.
    allow.append('http://127.0.0.1:8768/choose')
    # Print preview and the PDF viewer are browser pages; blocking them breaks printing. An allowed entry wins over a
    # blocked one when it is the more specific (chrome://print over chrome://*).
    allow += KIOSK_BROWSER_PAGES + ['about:blank']
    policy = {
        'URLBlocklist': ['*'] + INTERNAL_SCHEMES + INTERNAL_PAGES,
        'URLAllowlist': allow,
        'LocalNetworkAccessAllowedForUrls': local_network,
        # The Desk shows the Drive and the DMS in frames. Chromium 156 lets a frame use the allowance above only when
        # its parent page passes it on, which the Desk does not; this makes frames of the listed sites count as
        # allowed too. It widens nothing: a site not in the list above stays blocked (owner's laptop, 11 December 2026).
        'LocalNetworkAccessPermissionsPolicyDefaultEnabled': True,
        'DeveloperToolsAvailability': 2,
        'BrowserSignin': 0,
        'SyncDisabled': True,
        'PasswordManagerEnabled': False,
        'AutofillAddressEnabled': False,
        'AutofillCreditCardEnabled': False,
        'BrowserAddPersonEnabled': False,
        'BrowserGuestModeEnabled': False,
        'IncognitoModeAvailability': 1,
        'DefaultBrowserSettingEnabled': False,
        'MetricsReportingEnabled': False,
        'TranslateEnabled': False,
        'BookmarkBarEnabled': False,
        'TaskManagerEndProcessEnabled': False,
        'PrintingEnabled': True,
        # Our own extensions load again (P194, owner, 11 December 2026: "go, remove the no-extn rule"). Chromium 156
        # refuses every --load-extension under ExtensionInstallBlocklist ["*"], our consent extension included. No other
        # extension can arrive: the store and the extensions page are blocked, Chromium refuses extension files from
        # websites, the profile is empty at every start, and extensions placed by other programs are refused here.
        'BlockExternalExtensions': True,
        # P190: no login box from the browser (our sign-in is by tokens, never by Basic authentication).
        'AuthSchemes': 'negotiate',
        # The camera and the microphone for our own sites only (owner, 22 December 2026: "make sure cam, mic, speaker
        # work. we might use matrix voice calls and video conference in future"): the Desk's host and media.hosts (the
        # chat's host), each exactly, use them without a question, so a call in the Desk's chat (its frame has
        # allow="camera; microphone") works on a kiosk that may not show Chromium's question. Any other page that can
        # open at all still asks the person. Review of 22 December 2026: no longer every allowed host with its
        # subdomains ("[*.]"), which reached sites under our domains that are not ours to vouch for. Before the bar, no
        # page had the camera without the person's yes (P235's enrolment page had it for its QR code until 15 December
        # 2026).
        'VideoCaptureAllowedUrls': media_urls(s),
        'AudioCaptureAllowedUrls': media_urls(s),
        # P140 (owner, 25 December 2026: calls over the private network only, with screen sharing in the Desk window):
        # sharing the screen, a window or a tab (getDisplayMedia) only from our own sites, the same list as the camera
        # and the microphone (the Desk's host and media.hosts, each exactly). Every other page is refused without a
        # question (ScreenCaptureAllowed false; a site in ScreenCaptureAllowedByOrigins is not held to it, Chromium 95
        # and later on Linux). The person still picks what to share in Chromium's own picker. The Web window keeps
        # ScreenCaptureAllowed false with no exception (web_policy).
        'ScreenCaptureAllowed': False,
        'ScreenCaptureAllowedByOrigins': media_urls(s),
        # A call rings before the first click (owner, 1 January 2027: "yes, allow it for our own pages only, build"):
        # sound and video may start by themselves on the same pages as the camera (the Desk's host and media.hosts, each
        # exactly). No AutoplayAllowed: every other page stays silent until a click. The Desk's chat frame already passes
        # autoplay on (place_holder.html). The Web window gets no such list (web_policy).
        'AutoplayAllowlist': media_urls(s),
        # P310 review (20 December 2026): no page may use Web Bluetooth (the system bus is visible for passkeys by
        # phone). Passkeys by phone do not need it: Chromium's device/fido asks the adapter directly
        # (device::BluetoothAdapterFactory in fido_request_handler_base.cc); the guard is read by Web Bluetooth only.
        'DefaultWebBluetoothGuardSetting': 2,
        'DownloadDirectory': '${home}/Downloads',
        'PromptForDownloadLocation': False,
    }
    if s['desk_url']:
        policy.update({'HomepageLocation': s['desk_url'], 'RestoreOnStartup': 4,
                       'RestoreOnStartupURLs': [s['desk_url']]})
    if s['desk_url'] and (s.get('web') or {}).get('sites'):
        # 28 December 2026 (tcabove.py): a Desk popup over the Web window is a window the Desk's page opens when a key
        # was pressed in the Web window (no click or key in the Desk's own page, which Chromium's pop-up blocker asks
        # for). The Desk's own origin only, and only with the Web app; every other page keeps the blocker.
        desk = urlsplit(s['desk_url'])
        policy['PopupsAllowedForUrls'] = [f'{desk.scheme}://{desk.netloc}']
    if consent:
        policy['ExtensionInstallAllowlist'] = [CONSENT_EXTENSION_ID]
        policy['NativeMessagingAllowlist'] = ['in.unformat.thinclient_consent']
        policy['NativeMessagingBlocklist'] = ['*']
    return policy


def desk_start_url(desk_url):
    """The Desk's start address with the thin-client marker (P219): the Desk shows its "Web" button only when a thin
    client opened it. Any query and fragment are kept (the kiosk launcher does the same in shell)."""
    if not desk_url:
        return ''
    base, hash_, fragment = desk_url.partition('#')
    sep = '' if base.endswith(('?', '&')) else ('&' if '?' in base else '?')
    return base + sep + WEB_DESK_MARKER + hash_ + fragment


def web_never(path=None):
    """P374: the never-allowed hosts (WEB_NEVER_FILE, every group together), lower case, sorted. [] when the file is
    missing or not in the agreed form (the image build warns about a missing file and refuses a broken one)."""
    try:
        with open(path or WEB_NEVER_FILE, encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    return never_hosts(data)


def never_hosts(data):
    """The hosts of a web_never.json document, or [] when it is not {"version": 1, "hosts": {group: [host, ...]}}."""
    if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('hosts'), dict):
        return []
    out = set()
    for group in WEB_NEVER_GROUPS:
        for h in data['hosts'].get(group) or []:
            if isinstance(h, str) and '.' in h and host_ok(h.lower()) and not is_ip(h):
                out.add(h.lower().rstrip('.'))
    return sorted(out)


def never_covers(host, never):
    """True when a never-allowed entry covers the host (the entry itself or a host below it)."""
    host = (host or '').lower()
    return any(host == n or host.endswith('.' + n) for n in never)


def web_open_sites(s, never=None):
    """P374: the sites the Web window may open: a site whose own address is never allowed is left out (the client
    refuses to open it), and a never-allowed host is taken out of every site's hosts (the entry wins over every listed
    site). Each site carries `upload` and `download` (true or false), from web.upload_sites and web.download_sites;
    an absent key (None) means on for every listed site (owner, 26 December 2026), a list (even []) only those in it."""
    never = web_never() if never is None else never
    w = s['web']
    up = None if w.get('upload_sites') is None else set(w['upload_sites'])
    down = None if w.get('download_sites') is None else set(w['download_sites'])
    out = []
    for site in w['sites']:
        if never_covers(urlsplit(site['url']).hostname, never):
            continue
        hosts = [h for h in site['hosts'] if not never_covers(h, never)]
        out.append(dict(site, hosts=hosts, upload=up is None or site['id'] in up,
                        download=down is None or site['id'] in down))
    return out


def web_hosts(s, never=None):
    """Every host the Web browser may open (each with its subdomains), in the sites' order (P374: never a
    never-allowed host)."""
    out = []
    for site in web_open_sites(s, never):
        for h in site['hosts']:
            if h not in out:
                out.append(h)
    return out


def web_file_blocks(s, key, never=None):
    """P374: Chromium's per-URL lists for the sites with uploads (key 'upload') or downloads ('download') off: each of
    their hosts with its subdomains, unless a site with it on shares the host (the extension then decides by the
    window's site)."""
    sites = web_open_sites(s, never)
    on = {h for site in sites if site[key] for h in site['hosts']}
    out = []
    for site in sites:
        if not site[key]:
            for h in site['hosts']:
                entry = 'https://[*.]' + h
                if h not in on and entry not in out:
                    out.append(entry)
    return out


def web_media_urls(s):
    """The Web window's camera and microphone entries (Chromium's VideoCaptureAllowedUrls and AudioCaptureAllowedUrls):
    every host of each site in web.media_sites, with its subdomains, over https. With VideoCaptureAllowed and
    AudioCaptureAllowed false, these pages use them without a question and every other page is refused without one."""
    media = set(s['web'].get('media_sites') or [])
    out = []
    for site in web_open_sites(s):
        if site['id'] in media:
            for h in site['hosts']:
                entry = 'https://[*.]' + h.lower()
                if entry not in out:
                    out.append(entry)
    return out


WEB_DEVICES_BASE = ('char-drm rw',)                              # the unit's own DeviceAllow lines (thinclient-web.service)
WEB_DEVICES_MEDIA = ('char-alsa rw', 'char-video4linux rw')       # the sound cards and the cameras


def web_media_dropin(s):
    """The Web browser unit's devices for the camera and the microphone (thinclient-web.service.d/media.conf): the
    sound cards (ALSA, for the microphone and the site's sound) and the cameras, only while at least one site has the
    tick. Without one: an empty file, the unit as before (DevicePolicy=closed, the screen only). The unit's audio and
    video groups give tcweb no device by themselves: systemd's device policy shuts every device not listed here. This
    file is for the next start; web_media_command changes a running Web browser at once."""
    if not web_media_urls(s):
        return ''
    return ('# Written by thinclient-settings from web.media_sites (the ERP page "Web sites on thin clients").\n'
            '[Service]\n' + ''.join(f'DeviceAllow={d}\n' for d in WEB_DEVICES_MEDIA))


def web_media_command(s):
    """P374 (owner, 24 December 2026: "Saved. Thin clients use it within a minute."): the same devices for a Web
    browser that is already running, without restarting it (its windows and pages stay): systemd applies a unit's
    device policy to its running processes at once. `--runtime` keeps it until the next start of the PC, when
    media.conf decides. DeviceAllow= first empties the list, then the unit's own lines come back."""
    allow = WEB_DEVICES_BASE + (WEB_DEVICES_MEDIA if web_media_urls(s) else ())
    return (['systemctl', 'set-property', '--runtime', 'thinclient-web.service', 'DeviceAllow=']
            + [f'DeviceAllow={d}' for d in allow])


def web_flags(s):
    """The Web browser's flags (P219). --app gives windows with no address bar and no tabs of Chromium's own (P257:
    one window per open site, and our tab strip above them, all placed by tcwindow); the policy folder is its own (the sandbox shows WEB_ETC/policy in place of the kiosk's); the profile is in memory and wiped."""
    return ['--class=thinclient-web', '--ozone-platform=wayland', '--no-first-run', '--no-default-browser-check',
            '--noerrdialogs', '--disable-session-crashed-bubble', '--password-store=basic',
            '--disable-features=Translate,MediaRouter,DisableLoadExtensionCommandLineSwitch',
            f"--lang={language(s)}", f"--force-device-scale-factor={s['display_scale']}",
            '--load-extension=' + WEB_EXTENSION_DIR]


def desk_host(s):
    """The Desk's host name (lower case), or '' when there is no Desk."""
    return (urlsplit(s['desk_url']).hostname or '').lower() if s['desk_url'] else ''


def desk_origin(s):
    """The Desk's origin ("https://" and its host, with any port), or '' when there is no Desk."""
    return '{0.scheme}://{0.netloc}'.format(urlsplit(s['desk_url'])) if s['desk_url'] else ''


def web_policy(s):
    """The Web browser's own policy (P219): only the sites' hosts, no way to this machine or the office network
    (the firewall is the real wall), no printing, downloads into the handover folder, nothing kept."""
    # P219 follow-up (owner, 19 December 2026): the same hosts over secure WebSockets too (WhatsApp Web keeps its
    # session over wss://web.whatsapp.com/ws/chat). Each entry covers the host's subdomains, as the https ones do; no
    # ws://, no other scheme. blob: URLs need nothing: Chromium's URL filter never blocks them (url_blocklist_manager).
    never = web_never()
    hosts = web_hosts(s, never)
    allow = ['https://' + h for h in hosts] + ['wss://' + h for h in hosts]
    content = ['https://[*.]' + h for h in hosts]
    sites = web_open_sites(s, never)
    # P276 (owner, 16 December 2026): our own ERP (the Desk's host) never opens in the Web browser, even when a site's
    # hosts cover it (a company website at the same domain): the more specific host wins over a site's allowed domain.
    # The Web extension then hands the address to the Desk (thinclient-web-ctl).
    desk = desk_host(s)
    return {
        # Since Chromium 147 "*" no longer covers chrome:// pages; they are listed on their own.
        # P374: the never-allowed hosts, each with everything below it; more specific than a site's allowed domain,
        # so the entry wins (a listed example.com never opens a refused mail.example.com).
        'URLBlocklist': ['*', 'chrome://*', 'chrome-untrusted://*', 'devtools://*', 'view-source:*', 'file://*'] +
                        ([desk] if desk else []) + never,
        # P257: the tab strip is our extension's own page; with "*" refused it must be allowed by name.
        'URLAllowlist': allow + ['file://' + WEB_PAGES_DIR, 'about:blank', 'chrome-extension://' + WEB_EXTENSION_ID],
        'LocalNetworkAccessBlockedForUrls': ['*'],
        'LocalNetworkBlockedForUrls': ['*'],
        'LoopbackNetworkBlockedForUrls': ['*'],
        # Pop-ups only from the sites (payment pages); where a new window may go is our extension's rule.
        'DefaultPopupsSetting': 2,
        'PopupsAllowedForUrls': content,
        'DeveloperToolsAvailability': 2,
        # Not ExtensionInstallBlocklist "*": Chromium then refuses our own unpacked extension too (owner, 11 December
        # 2026). No extension from outside the image; the Web Store and the extensions page are behind the URL filter.
        'BlockExternalExtensions': True,
        'ExtensionInstallAllowlist': [WEB_EXTENSION_ID],
        # P310: one helper only, for a site's passkey prompt on a PC with several desks (the shared Bluetooth).
        'NativeMessagingAllowlist': [WEB_BT_HOST],
        'NativeMessagingBlocklist': ['*'],
        'BrowserSignin': 0,
        'SyncDisabled': True,
        'PasswordManagerEnabled': False,
        'AutofillAddressEnabled': False,
        'AutofillCreditCardEnabled': False,
        'BrowserAddPersonEnabled': False,
        'BrowserGuestModeEnabled': False,
        'IncognitoModeAvailability': 1,
        'DefaultBrowserSettingEnabled': False,
        'MetricsReportingEnabled': False,
        'TranslateEnabled': False,
        'BookmarkBarEnabled': False,
        'TaskManagerEndProcessEnabled': False,
        'ForceEphemeralProfiles': True,
        'DiskCacheSize': 64 * 1024 * 1024,
        'DownloadDirectory': WEB_DOWNLOADS,
        'PromptForDownloadLocation': False,
        'AllowFileSelectionDialogs': True,     # uploads (the dialog sees only the handover folder: the sandbox)
        # Known-dangerous file types never reach Drive. P374: no download at all while no site has "Download files"
        # (Chromium has no per-site form; per site, the Web extension cancels the download).
        'DownloadRestrictions': 1 if any(site['download'] for site in sites) else 3,
        # P374: the File System Access pickers and the async clipboard (a copied picture) for the sites with the tick
        # off; the file chooser, drag and drop and pasting are the Web extension's (files.js).
        'FileSystemReadBlockedForUrls': web_file_blocks(s, 'upload', never),
        'ClipboardBlockedForUrls': web_file_blocks(s, 'upload', never),
        'FileSystemWriteBlockedForUrls': web_file_blocks(s, 'download', never),
        'AlwaysOpenPdfExternally': s['web']['pdf_download'],
        'PrintingEnabled': False,
        # A page cannot go full screen: the bar with "Desk" and "Close" stays reachable (sway: no key switches back).
        'FullscreenAllowed': False,
        'AuthSchemes': 'negotiate',
        'DnsOverHttpsMode': 'off',
        'ScreenCaptureAllowed': False,
        # Camera and microphone (owner, 23 and 24 December 2026): no question to the person, ever. The sites the admin
        # ticked on the ERP's page (web.media_sites) get them; every other page is refused (with Allowed false,
        # Chromium refuses without asking and lets only the allowed URLs through).
        'AudioCaptureAllowed': False,
        'VideoCaptureAllowed': False,
        'AudioCaptureAllowedUrls': web_media_urls(s),
        'VideoCaptureAllowedUrls': web_media_urls(s),
        'DefaultGeolocationSetting': 2,
        # P310 review (20 December 2026): no page may use Web Bluetooth (the system bus is visible for passkeys by
        # phone). Passkeys by phone do not need it: Chromium's device/fido asks the adapter directly
        # (device::BluetoothAdapterFactory in fido_request_handler_base.cc); the guard is read by Web Bluetooth only.
        'DefaultWebBluetoothGuardSetting': 2,
        'DefaultNotificationsSetting': 2,
    }


def web_settings(s):
    """What the Web app's root service reads (thinclient-web-ctl): the sites, the idle time, the sizes and ports; and
    (1 January 2027, tcfrozen.py) how long the Desk has to answer Ctrl+`, which that service times."""
    w = s['web']
    keys = ('id', 'name', 'url', 'hosts', 'icon', 'upload', 'download')
    return {'sites': [{k: site[k] for k in keys} for site in web_open_sites(s)],
            **{k: w[k] for k in ('idle_minutes', 'save_seconds', 'handover_mb', 'memory_max_mb', 'ports')},
            'desk_answer_seconds': s['desk_answer_seconds']}


def lock_settings(s):
    """What thinclient-lock reads: the lock's own settings, and when the session ends (web.idle_minutes without input,
    then the Web app's save time)."""
    return dict(s['lock'], session_minutes=s['web']['idle_minutes'], save_seconds=s['web']['save_seconds'])


def company_hosts(s, settings_url=''):
    """P236: every host name of the company the personal profile must never reach: the Desk, the allowed hosts
    (sign-in, mail, Drive, chat), the sign-in gate's hosts, the private network's control server, the update server and
    the settings server. Each covers its subdomains (the DNS filter and the policy match by suffix)."""
    out = []
    try:
        out += desk_domains(s)
    except (TypeError, ValueError, AttributeError):
        pass
    for url in (s.get('update_url'), (s.get('tailnet') or {}).get('login_server'), settings_url):
        host = (urlsplit(url).hostname or '').lower() if isinstance(url, str) and url else ''
        if host:
            out.append(host)
    return list(dict.fromkeys(h for h in out if h))


def personal_settings(s):
    """What the personal profile's root service reads (thinclient-profile-ctl)."""
    return dict(s['personal'])


def touchpad_commands(s):
    """P247: the sway commands that set every touchpad as the settings say, and only touchpads ("type:touchpad";
    mice and other pointers keep libinput's defaults). Sent by tctouchpad at every sway start and when the settings
    change."""
    t = s['touchpad']
    on = {True: 'enabled', False: 'disabled'}
    return ['input type:touchpad tap ' + on[t['tap']],
            'input type:touchpad tap_button_map lrm',      # one finger: left, two: right, three: middle (Windows)
            'input type:touchpad natural_scroll ' + on[t['scroll'] == 'natural'],
            'input type:touchpad dwt enabled']             # ignored while typing


def printers_conf(s):
    lines = ['# name|uri|description|location (from the signed settings; P166, P194)']
    for p in s['printers']:
        uri = f"ipp://{p['address']}{p['path']}"
        lines.append('|'.join([p['name'], uri, p['description'] or p['name'], p['location']]))
    lines.append('default=' + s['default_printer'])
    return '\n'.join(lines) + '\n'


def kiosk_env(s):
    layout = s['keyboard_layout']
    return f"XKB_DEFAULT_LAYOUT={layout.split('(')[0]}\n" + (
        f"XKB_DEFAULT_VARIANT={layout.split('(')[1].rstrip(')')}\n" if '(' in layout else '')


def files(s, build=None):
    """The files the settings become, by path inside the system, and the group each belongs to (what to restart)."""
    build = build or {}
    out = {
        'etc/thinclient/desk-url': (s['desk_url'] + '\n' if s['desk_url'] else '', 'kiosk'),
        'etc/thinclient/desk-origin': ('{0.scheme}://{0.netloc}\n'.format(urlsplit(s['desk_url']))
                                       if s['desk_url'] else '', 'kiosk'),
        'etc/thinclient/browser-flags': (' '.join(shlex.quote(f) for f in chromium_flags(s)) + '\n', 'kiosk'),
        # P231 (owner, 12 December 2026): with the Web app the Desk runs as an app window (the launcher's --app), which
        # shows no browser bars when it is not full screen, so the Web window can float above it under the Desk bar.
        # Without sites: '' (the kiosk exactly as before, one full-screen window).
        'etc/thinclient/desk-window': ('app\n' if (s.get('web') or {}).get('sites') else '', 'kiosk'),
        'etc/chromium/policies/managed/thinclient.json':
            (json.dumps(chromium_policy(s, wifi=bool(build.get('wifi'))), indent=2) + '\n', 'kiosk'),
        'etc/thinclient/kiosk.env': (kiosk_env(s), 'kiosk'),
        'etc/thinclient/printers.conf': (printers_conf(s), 'printers'),
        'etc/systemd/system/thinclient-printers.timer.d/retry.conf':
            (f"[Timer]\nOnUnitInactiveSec=\nOnBootSec={PRINTERS_FIRST_SECONDS}s\n"
             f"OnUnitInactiveSec={s['printer_retry_seconds']}s\n", 'printers'),
        'etc/thinclient/tailnet.json': (json.dumps(
            dict({k: s['tailnet'][k] for k in ('login_server', 'hostname_prefix', 'signin_address', 'signin_hosts')},
                 vnc_port=VNC_PORT), indent=2) + '\n', 'tailnet'),
        'etc/thinclient/support.json': (json.dumps(s['support'], indent=2) + '\n', 'support'),
        'etc/systemd/system/thinclient-support-report.timer.d/interval.conf':
            (f"[Timer]\nOnUnitActiveSec=\nOnBootSec={REPORT_FIRST_SECONDS}s\n"
             f"OnUnitActiveSec={max(s['support']['report_minutes'], 1)}min\n", 'report'),
        # The start page's settings (a script: a page opened from a file cannot read a JSON file).
        PAGES_DIR.lstrip('/') + '/config.js': ('window.TC = ' + json.dumps(
            {'desk': s['desk_url'], 'style': s['start_screen']['style'], 'grid': s['start_screen']['grid'],
             'seconds': s['start_screen']['seconds'], 'repeat': s['start_screen']['repeat'],
             'offer_wait': s['personal']['offer_wait_seconds']})
            + ';\n', 'kiosk'),
        # The kiosk extension sends a page the thin client may not open (the website a sign-out ends on, an outside
        # link) back to the Desk, which shows the sign-in page when nobody is signed in (owner, 7 December 2026).
        # P198: and opens a link to one of our own sites (own_hosts) in the running Desk; and keeps the last copy for
        # at most offline_hours (29 December 2026).
        CONSENT_EXTENSION_DIR.lstrip('/') + '/desk.json': (json.dumps({'desk': desk_start_url(s['desk_url']),
                                                                       'own_hosts': own_hosts(s),
                                                                       'offline_hours': s['offline_hours'],
                                                                       'signin_hosts': list(s['tailnet'].get('signin_hosts') or [])}) + '\n',
                                                           'kiosk'),
        # P218: the desktop's boot menu (thinclient-stick menu writes it into TC_DATA/grubenv); P313: a stick's start
        # screen too (stick_seconds, on its start line as tc_keywait=).
        'etc/thinclient/boot-menu.json': (json.dumps(s['boot_menu'], indent=2) + '\n', 'bootmenu'),
        # P219: the Web app. Its browser reads these at its next start (an open Web window keeps its settings).
        WEB_ETC.lstrip('/') + '/flags': (' '.join(shlex.quote(f) for f in web_flags(s)) + '\n', 'web'),
        WEB_ETC.lstrip('/') + '/policy/web.json': (json.dumps(web_policy(s), indent=2) + '\n', 'web'),
        WEB_ETC.lstrip('/') + '/web.json': (json.dumps(web_settings(s), indent=2) + '\n', 'web'),
        'etc/systemd/system/thinclient-web.service.d/memory.conf':
            (f"[Service]\nMemoryMax={s['web']['memory_max_mb']}M\nMemorySwapMax=0\n", 'web'),
        # The camera and the microphone for the sites with the tick (web.media_sites); empty without one.
        'etc/systemd/system/thinclient-web.service.d/media.conf': (web_media_dropin(s), 'webmedia'),
        WEB_PAGES_DIR.lstrip('/') + '/config.js': ('window.TCWEB = ' + json.dumps(
            {'sites': [{k: site[k] for k in ('id', 'name', 'url', 'icon')} for site in web_open_sites(s)]}) + ';\n',
            'web'),
        # P257: the sites themselves too, for the tab strip (names, icons, which site an address belongs to)
        WEB_EXTENSION_DIR.lstrip('/') + '/sites.json': (json.dumps(
            {'hosts': web_hosts(s), 'tiles': WEB_TILES, 'strip': WEB_STRIP, 'desk': desk_origin(s),
             'never': web_never(),      # P374: the extension refuses them too, under an allowed domain
             # 27 December 2026: our own names (the Desk, its hosts, the sign-in gate, the update, settings and private
             # network's servers): typed in a + tab's box, they are never sent to the search
             'own': company_hosts(s),
             'sites': [{k: site[k] for k in ('id', 'name', 'url', 'hosts', 'icon', 'upload', 'download')}
                       for site in web_open_sites(s)]})
            + '\n', 'web'),
        # P236: the personal profile reads these at its next start (a running one keeps its settings).
        'etc/thinclient-personal/personal.json': (json.dumps(personal_settings(s), indent=2) + '\n', 'personal'),
        # P247: the touchpad, set in the running sway at once (tctouchpad) and at every sway start.
        TOUCHPAD_FILE.lstrip('/'): (json.dumps(s['touchpad'], indent=2) + '\n', 'touchpad'),
        'etc/thinclient-personal/company-hosts': ('\n'.join(company_hosts(s)) + '\n', 'personal'),
        'etc/systemd/system/thinclient-personal.service.d/memory.conf':
            (f"[Service]\nMemoryMax={s['personal']['memory_max_mb']}M\nMemorySwapMax=0\n", 'personal'),
        # P251: the monitor's and the PC's idle times. thinclient-power reads the file at every round: nothing restarts.
        POWER_FILE.lstrip('/'): (json.dumps(s['power'], indent=2) + '\n', 'power'),
        # P258: the update notice's reminder. thinclient-profile-ctl reads it at every "Later": nothing restarts.
        # Without phone_approval, which is no notice setting (thinclient-settings keeps it on TC_DATA, one way).
        UPDATE_NOTICE_FILE.lstrip('/'): (json.dumps({k: v for k, v in s['update'].items() if k != 'phone_approval'},
                                                    indent=2) + '\n', 'update'),
        # The clock: thinclient-clock net reads it once per start: nothing restarts.
        CLOCK_FILE.lstrip('/'): (json.dumps(s['clock'], indent=2) + '\n', 'clock'),
        # The session lock: thinclient-lock reads it at every round (nothing restarts). The session's end after
        # web.idle_minutes without input and the Web app's save time go with it, so the lock reads one file.
        LOCK_FILE.lstrip('/'): (json.dumps(lock_settings(s), indent=2) + '\n', 'lock'),
        # P422: the phone's code. thinclient-profile-ctl reads it at every use: nothing restarts.
        PHONE_SIGNIN_FILE.lstrip('/'): (json.dumps(s['phone_signin'], indent=2) + '\n', 'phone_signin'),
        # P279: the build VM. thinclient-settings restarts thinclient-buildvm when this changes (it reads it at start).
        BUILDS_FILE.lstrip('/'): (json.dumps(s['builds'], indent=2) + '\n', 'builds'),
        # P287: the admins' SSH keys (sshd reads the file at every connection); thinclient-settings restarts thinclient-ssh
        # when it changes, so the server starts with the first key and stops when the last goes.
        ADMIN_KEYS_FILE.lstrip('/'): (''.join(k + '\n' for k in s['admin']['ssh_keys']), 'admin'),
        # P281: the host's settings. On a host, thinclient-host reads them every few seconds (pins at once, the number
        # of desks and their memory at the next start); a desk VM ignores them. Nothing restarts.
        HOST_FILE.lstrip('/'): (json.dumps(s['host'], indent=2) + '\n', 'host'),
        # P308: LocalSend. thinclient-localsend reads it every few seconds (and opens or closes its port): nothing restarts.
        LOCALSEND_FILE.lstrip('/'): (json.dumps(s['localsend'], indent=2) + '\n', 'localsend'),
        # P309: the USB block. thinclient-settings runs thinclient-usb apply when it changes (nothing restarts).
        USB_FILE.lstrip('/'): (json.dumps(s['usb'], indent=2) + '\n', 'usb'),
        # The locale's time zone (22 December 2026): Debian's name file here, /etc/localtime pointed at it by apply().
        'etc/timezone': (timezone(s) + '\n', 'locale'),
    }
    if s['update_url']:
        out['etc/thinclient/update.json'] = (json.dumps(
            {'update_url': s['update_url'], 'update_max_kbps': s['update_max_kbps']}, indent=2) + '\n', 'update')
    return out


def point_localtime(root, zone):
    """/etc/localtime to the zone's file (the system clock's time zone; Chromium and the services read it). True when
    it changed; nothing when the zone's file is not in the image."""
    target = ZONEINFO + '/' + zone
    if not TIMEZONE.match(zone) or not os.path.isfile(os.path.join(root, target.lstrip('/'))):
        return False
    link = os.path.join(root, 'etc/localtime')
    try:
        if os.path.islink(link) and os.readlink(link) == target:
            return False
        tmp = link + '.settings-new'
        if os.path.lexists(tmp):
            os.unlink(tmp)
        os.symlink(target, tmp)
        os.replace(tmp, link)
        return True
    except OSError:
        return False


def apply(s, root='/', build=None, previous=None):
    """Write the files the settings become under root. Return the groups whose files changed. A file that the
    previous settings wrote but these do not (update.json when the update address is removed) is removed."""
    changed = set()
    wanted = files(s, build)
    for rel, (text, group) in wanted.items():
        path = os.path.join(root, rel)
        try:
            with open(path, encoding='utf-8') as handle:
                if handle.read() == text:
                    continue
        except OSError:
            pass
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.settings-')
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        changed.add(group)
    if point_localtime(root, timezone(s)):
        changed.add('locale')
    if previous is not None:
        for rel, (_text, group) in files(previous, build).items():
            if rel not in wanted:
                try:
                    os.unlink(os.path.join(root, rel))
                    changed.add(group)
                except FileNotFoundError:
                    pass
    return changed


# ---------- the signed file ----------

def verify(data_path, signature_path, keyring):
    """True when gpgv accepts the detached signature with the keyring built into the image (as the stick's updates)."""
    if not os.path.exists(keyring):
        return False
    done = subprocess.run(['gpgv', '--keyring', keyring, signature_path, data_path], capture_output=True)
    return done.returncode == 0


def load_signed(data, signature, keyring, workdir, ignored=None):
    """Check a fetched pair: the signature first, then the settings. Return the settings or raise SettingsError. With
    `ignored` (a list), names this version does not know are left out and listed there (P222)."""
    os.makedirs(workdir, exist_ok=True)
    fd, data_path = tempfile.mkstemp(dir=workdir, prefix='settings-')
    with os.fdopen(fd, 'wb') as handle:
        handle.write(data)
    fd, sig_path = tempfile.mkstemp(dir=workdir, prefix='settings-sig-')
    with os.fdopen(fd, 'wb') as handle:
        handle.write(signature)
    try:
        if not verify(data_path, sig_path, keyring):
            raise SettingsError('the settings file does not carry a good signature')
        try:
            raw = json.loads(data.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SettingsError('the settings file is not JSON: ' + str(exc)) from None
        return check(raw, ignored)
    finally:
        for path in (data_path, sig_path):
            try:
                os.unlink(path)
            except OSError:
                pass


def logo_ok(blob, s):
    """True when a fetched or kept logo is the one the signed settings name (size and SHA-256)."""
    import hashlib
    ss = s['start_screen']
    return bool(ss['logo']) and blob is not None and len(blob) <= LOGO_MAX_BYTES and \
        hashlib.sha256(blob).hexdigest() == ss['logo_sha256']


BUILTIN_LOGOS = ('builtin-logo.svg', 'builtin-logo.png')   # the deployment's own logo, built in (owner, 10 December 2026)


def builtin_logo(pages=PAGES_DIR):
    """The logo the start page shows before (or without) a signed logo: the deployment's own, when the image was built
    with one (start_screen.logo_file in the build profile), else ours (default-logo.svg)."""
    for name in BUILTIN_LOGOS:
        if os.path.isfile(os.path.join(pages, name)):
            return name
    return 'default-logo.svg'


def logo_script(name):
    """The start page's choice of logo: a file in PAGES_DIR."""
    return 'window.TC_LOGO = ' + json.dumps(name) + ';\n'


def newer(candidate, last):
    """A fetched file replaces the last good one only when its serial is not lower (no rollback to an old file)."""
    return last is None or candidate['serial'] >= last['serial']

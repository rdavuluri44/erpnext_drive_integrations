# Decision log

What we decided and why, for anyone building a similar setup from scratch.
Newest first. Each entry: **decision**, **why**, and where it lives. The
discussion that led to a decision is not repeated here.

### The phone app's sign-in comes back to the app; its sign-in username in bootstrap (P284, 16 December 2026)

- **Decision:** the owner's go, 16 December 2026, on the proposal agreed with the developer on #225 (question Q1 /
  handbook 4.2a and item 8). (1) A GET `/login` by a signed-out person whose `redirect-to` is the business system's
  own OAuth authorize (`/api/method/frappe.integrations.oauth2.authorize`) for the phone app's client
  (`cloud_native_app`, while `cloud_native_mobile_enabled` is on) goes straight on to the sign-in service with that
  same address: relative or on the site's own https host, no user info or fragment, exactly one `client_id` equal to
  the app's and `response_type=code`; the query passed on unchanged, so `state`, `code_challenge` and `redirect_uri`
  come back to the authorize as the app sent them. Every other `/login` is unchanged (`logged_out=1`, the sign-out
  landing, other clients and addresses, a person already signed in). The app keeps the standard authorize address.
  (2) At every verified sign-in through the sign-in service the business system keeps the person's sign-in username
  (`preferred_username`, plain text up to 150 characters, of the same subject) on their linked sign-in account (User
  Social Login, provider `authentik`; Frappe itself stores only the subject for this provider), and `bootstrap`
  answers it as `signin_user` (null until that person's next sign-in). Additive; the contract fingerprint is renewed,
  no minimum app version raised.
- **Why:** on 16 December 2026 the first phone key was made on the test Samsung and signed in, but the sign-in never
  came back to the app: Frappe's authorize sends a signed-out caller to `/login`, which waits for a tap. The rule that
  a signed-out browser never resumes a session by itself stays: the phone app's sign-in is the person's own choice in
  the app, and the sign-in service still asks for the phone key. Without the username the app could not tell the ERP
  user ID from its key's sign-in user and would wipe a real person's phone data as "a different person".
- **Where:** `portal/sso.py` (`native_app_authorize_target`, `native_client_id`, `before_request`,
  `remember_signin_username` in the callback), `portal/signin_name.py`, `custom_hr/api.py` (`bootstrap`),
  `custom_hr/contract.py`, `custom_hr/API.md`; register FRAPPE-1 and FRAPPE-2; guide [sign-in](guides/sign-in.md);
  tests `tests/test_app_signin_return.py`.

### Virus scanning: one shared ClamAV for Drive, mail, chat and documents (P273, 16 December 2026)

- **Decision:** P273 (owner, 15 December 2026: "virus & malware chk on all files landing from email and chat
  channels. how do you deal with this? the files uploaded by users to private spaces also need a check"; 16 December
  2026: "3 go", the recommended set-up, built and tried on the test site). One shared ClamAV scanner, its own stack
  (`scanner`), used by:
  - **Drive:** oCIS's antivirus service as a processing step of every upload in every space; an infected file is
    **deleted** and the uploader gets oCIS's notification; while the scanner is down uploads wait as "processing";
  - **mail:** ClamAV's mail filter (clamav-milter) at the end of DATA: an infected message is **refused** (5xx);
    while the scanner is down mail is **deferred** (4xx) by default, or accepted unscanned if the administrator sets
    `accept`;
  - **chat:** our Synapse rules module checks every upload before it is stored and **refuses** an infected one, and
    one it could not check;
  - **documents:** a Paperless pre-consume script; the import **fails** when infected or not checked.
  - **Alerts:** a five-minute monitor (daemon answers, mail filter listens, signatures not older than 48 hours, a
    setting) through the alert sender to the alert inbox, critical.
- **Why one shared scanner:** one set of signatures to keep fresh, one thing to watch, one memory cost (about
  1.2 GB for the signatures, whichever app asks). Each app's own hook only hands it the file.
- **Why it runs locked down and is patched quickly:** a virus scanner opens hostile files by design. ClamAV's 2026
  releases each fixed parser bugs that a crafted file could use (1.5.2: CVE-2026-20031; 1.5.3: seven CVEs, among them
  out-of-bounds writes in archive and executable unpackers; 1.5.4: eight; 1.5.5, 18 November 2026: ten, heap writes in
  ZIP, XAR and packed-executable parsers). So: its own internal network that only the four apps join
  (`tools/prepare_runtime.py` refuses any other member), no published port, the image's own `clamav` user, a
  read-only root, no capabilities, no new privileges, 2 GiB memory limit; and ClamAV releases are upgrade-now items in
  the upstream watch.
- **Memory choices:** `ConcurrentDatabaseReload no` (during a signature reload scans wait about half a minute rather
  than the daemon holding two copies) and `TestDatabases no` (freshclam does not load a second copy to test it). Both
  keep the scanner under 2 GiB. Measured on the test site (16 December 2026): about 1.05 GB with the signatures
  loaded, peak 1.17 GB during the first download and during a reload; a reload took 19 s and a scan sent during it
  waited for it (about 28 s).
- **Mail detail:** the mail server resolves a filter's host name only when it loads its settings and leaves the filter
  out when the name does not resolve (Stalwart 1.2.4), which a stopped scanner would cause and which would let mail
  through unscanned. So the scanner has a fixed address on its network and the mail filter is set to that address.
- **Choosing a tool** (checked 16 December 2026):

  | Candidate | Already covered? | Open source | Commercial use | SSO (free) | Maintained | Platform | Security (12 months) | Fits | Connects | Size | Upkeep |
  |:--|:--|:--|:--|:--|:--|:--|:--|:--|:--|:--|:--|
  | **ClamAV 1.5.5** (chosen) | nothing we run scans for viruses; oCIS, Stalwart (milter), Synapse (callback) and Paperless (script) all call out to a scanner | GPL-2.0 ([COPYING.txt](https://github.com/Cisco-Talos/clamav/blob/main/COPYING.txt), read 16 December) | yes; run unchanged as a separate service, nothing linked into our code | not applicable (no screens, internal only) | Cisco Talos; releases 1.5.3 (1 July), 1.5.4 (7 August), 1.5.5 (18 November 2026); signatures several times a day | C/Rust; official image `clamav/clamav:1.5.5_base` (Alpine) | ~26 CVEs fixed in 2026 releases (above), none open at 1.5.5 ([releases](https://github.com/Cisco-Talos/clamav/releases)) | official image, pinned by digest, health check, our copy through the upstream watch inventory | clamd protocol (TCP), milter | about 1.2 to 1.5 GB memory, 300 MB disk | our start script (register CLAMAV-1), the monitor |
  | c-icap with ClamAV (alternative, for oCIS's `icap` scanner type) | no | LGPL-2.1 / GPL-2.0 | yes | n/a | small team, slow releases | C | few | no official image | ICAP for Drive only; mail and chat still need clamd | ClamAV's cost plus its own | one more service to patch |
  | Commercial ICAP engines | no | **no** (fails must 2) | — | — | — | — | — | — | — | — | — |

  Not checked: rspamd's antivirus module (it calls ClamAV too, so it adds a component without adding a scanner).
- **Where:** [virus scanning](guides/virus-scanning.md); [infected file](sop/infected-file-report.md);
  `deployment/stacks/scanner.compose.json`, `integrations/scanner/`, `deployment/stacks/drive.compose.json`,
  `integrations/mail/stalwart_bootstrap.py`, `integrations/chat/configure.py`, `integrations/dms/virus_scan.py`,
  `integrations/monitoring/scanner_probe.py`; register DRIVE-10, MAIL-9, CHAT-14, DMS-6, CLAMAV-1; open-source list
  (ClamAV, adopted).

### Thin client: "Make a new stick" says only what applies (P264, 15 December 2026)

- **Decision:** the owner agreed the screen as a table (15 December 2026: "ok, agreed. add it to next update"): Start,
  No stick found, Stick too small, One stick found, Several found, Writing, Done, Failed, each with one short text and
  its keys; the texts are word for word in `integrations/thinclient/README.md`. The stick the PC started from is never
  listed, counted, written or asked to be removed; the PC's own disks and the floppy are never shown; any failure ends
  on "Failed" (never a traceback); device paths, labels, serials and errors go to the support report only. YES on
  "Found: <maker model>, N GB." replaces ERASE; a number under "Several found" leads to that screen, so YES is always
  typed. **Replaces** P226's screen (every disk listed with its refusal, version and image-check lines, ERASE, four
  closing lines and "take out the stick or disk this started from").
- **Why:** on a PC started from its own disk the old screen told the person to re-plug "a thin-client stick that was in
  when this screen started" and listed the floppy and the PC's own disk without numbers. On another PC the stick it
  started from was taken out (as the old closing lines suggested), which broke the running system; plugged back in under
  a new name it was offered as choice 1, the write failed with an input/output error, and the restart crashed with
  "LookupError: unknown encoding: ascii" (Python could no longer load a codec from the missing stick).
- **How:** the started-from disk is known by its path and, if plugged back in, by its serial (or its partition table's
  ID and size); a thin-client stick in at the start is still not offered on a stick start (it may hold the boot files
  the PC used), now silently. Sizes are rounded down to one decimal, so a stick just short of 8 GB never shows as
  "8 GB". Before writing, the chosen stick is looked up again and the started-from stick must still be there. The
  kernel restart writes bytes with `os.open`/`os.write`, needing no codec, and skips a key that fails. "Erase this PC"
  (which uses the same writer) still shows its progress lines.
- **Added 16 December 2026 (virtual-PC test of the update):** Enter on "Done" restarts the PC only once the new stick is
  out; with it still in, the same Done screen shows again. A stick whose write failed and is still in is wiped again
  (signatures and partition table). **Why:** the new stick left in at the restart carries the same partition names as
  the stick the PC runs from (TC_EFI, TC_A, TC_B...): the PC started the kernel of one with the system of the other and
  wrote its boot state on the new stick. The texts are unchanged.
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-make-stick`, `thinclient-install`
  (`kernel_restart`, the `makestick` branch); [thin clients](guides/thin-clients.md); SOP
  [thin-client image](sop/thin-client-image.md) ("Make a new stick"); tests `tests/test_thinclient_make_stick.py`
  (`TheAgreedScreens`, `TheKernelRestartNeedsNoCodec`, `Targets`, `TheRestart`).

### Windows installer: an empty or damaged note from an earlier try (P271, 15 December 2026)

- **Decision:** owner, 15 December 2026: "you include this in next build", after `install.cmd` stopped with
  "ConvertFrom-Json : Invalid JSON primitive" because an earlier, failed try left `C:\ProgramData\ThinClient\install.json`
  empty. Both Windows scripts read the note safely; an empty, cut or unreadable note is an earlier setup that stopped
  part-way. The uninstaller's `-Survey` finds what that setup left on the disk (only what is certainly ours); the
  installer lists it and offers "Clean up and start again" or "Remove it" (Enter stops). The uninstaller turns what it
  found into a new note (keeping the damaged one) and undoes it as usual. No PowerShell error on the screen.
- **Why the disk and not a guess:** the note is the only record of what was changed; without it, only partitions,
  boot files and the firmware entry that carry our marks are touched. C: grows back only over a TC_DATA right after it
  or over room of a setup's size (1 to 8 GB) right after it; Fast startup is left as it is, because how it was is lost.
- **Open:** the screen texts are not agreed yet; they are listed in the pull request for the owner, and change there
  before the merge if the owner changes them.
- **Where:** `integrations/thinclient/windows/install-thinclient.ps1` (`Read-Record`, `Leftover-Words`),
  `windows/uninstall-thinclient.ps1` (`Read-Record`, `Find-Leftovers`, `-Survey`), `windows/README.txt`;
  [thin clients](guides/thin-clients.md); SOP [thin-client image](sop/thin-client-image.md); tests
  `tests/test_thinclient_desktop.py` (`DamagedRecord`).

### Thin client: the Web app's tiles button without the word "Sites"; no "your time is recorded" notice (15 December 2026)

- **Decision:** the tab strip keeps the grid icon for the tiles and drops the word "Sites" (owner, 15 December 2026, a
  P257 follow-up); the name stays as the tooltip and for screen readers. The thin client no longer shows "Your time
  here is recorded under your name." (owner, 15 December 2026, a P236 follow-up): not on the start screen's Work and
  Personal buttons, the Personal bar, the Personal start page, nor the Desk's note on a thin client. These notices move
  into the one user agreement (P269), which is not built yet; until then they are not shown, a known exception the
  owner accepted. The session record itself is unchanged.
- **Where:** `integrations/thinclient/rootfs/usr/share/thinclient/web-extension/tabs.html`;
  `rootfs/usr/share/thinclient/pages/start.html`, `rootfs/usr/share/thinclient/personal/start.html`,
  `rootfs/usr/local/lib/thinclient/tcpersonal.py` (`NOTICE`), `erpnext_drive_integrations/www/place_holder.html` (reaches
  the screen with the next ERP release); [Personal](guides/thin-client-personal.md); tests
  `tests/test_thinclient_web.py`, `tests/test_thinclient_personal.py`, `tests/test_thinclient_sessions.py`.

### Thin client: the Web app's tabs, one window per open site (P257, 15 December 2026)

- **Decision:** P257 (owner, 15 December 2026: "the browser is working but its a bit inconvenient to switch between
  websites while keeping them all active. we've navigate through drop down. can you keep the tabbed view so a user can
  switch tabs? pl add this in your next delta"). The Web window gets a row of tabs at its top, styled like the Desk
  bar: **Sites** (the tiles) and one tab per open site with its icon, its name and an ×. A click switches; every open
  site stays loaded (no reload, a half-filled form stays); the × closes the site; a tile or the Desk's Web menu opens
  a site as a new tab, or brings its tab to the front when it is open; signing out closes every tab, as before.
  **Replaces** P219's "one window; the Desk's menu opens a site in it", where each switch reloaded the one window.
- **Why this way:** sites refuse to be shown inside another page, so each open site must be a browser window of its
  own; Chromium's own tab bar comes only with its address bar, which the Web app must not have. So the tab strip is our
  own page (in the Web app's extension, the Web browser's first window), each site is an app window that
  `thinclient-web-ctl` opens (`chromium --app=<site>`), and `tcwindow` shows the site in front under the strip and
  keeps the others in sway's scratchpad with their pages, as P231 already does for the whole Web app. The strip tells
  `tcwindow` what to show through its window title (`tcweb-tabs ACTIVE HEIGHT OPEN`), which `tcwindow` believes only
  from the strip's own window (its app id comes from the extension's address; no site can have it).
- **Thin client only, no Desk change:** the Desk's calls and menu stay as they are (`POST /web/show {"site"}` now brings
  the site's tab to the front, or opens it), so the change ships in the next thin-client delta update and works with
  the Desk in production; a Desk that is older or newer works the same.
- **Considered and set aside:** the Desk drawing the tabs under its bar (needs its own ERP release and a new call, and
  thin clients with today's Desk would still need the thin-client half); sway's own tabbed layout (no × on a tab, the
  tab text is the page's title, and a floating group of tabbed windows is not something sway's IPC builds reliably); a
  sway bar (only at the screen's top or bottom edge, above the Desk bar, text only, no icons).
- **Where:** [thin clients](guides/thin-clients.md), section 7; [the Web app](guides/thin-client-web.md);
  `integrations/thinclient/README.md` ("The Web app": "Tabs");
  `integrations/thinclient/rootfs/usr/share/thinclient/web-extension/` (`background.js`, `tabs.html`, `tabs.js`,
  `tabs.css`), `rootfs/usr/local/lib/thinclient/tcwindow.py`, `rootfs/usr/local/sbin/thinclient-web-ctl`,
  `rootfs/usr/local/bin/thinclient-web-browser`, `rootfs/usr/local/lib/thinclient/tcsettings.py` (`WEB_STRIP`, the
  policy's allow entry for the strip, the sites in the extension's `sites.json`), `rootfs/usr/share/thinclient/sway/config`
  (`floating_minimum_size`); tests `tests/test_thinclient_sway.py` (`TabStrip`), `tests/test_thinclient_web.py`
  (`WebExtensionWindows`, `StripPage`, `RootService`).

### Thin clients: touchpads behave as on Windows, tap and scroll direction in the signed settings (P247, 14 December 2026)

- **Decision:** P247 (owner, 14 December 2026: yes). Every thin client's touchpad clicks on a tap, scrolls the
  "natural" way with two fingers (as on Windows), treats a two-finger tap as a right click and is ignored while
  typing. Two admin settings in the signed settings file: `touchpad.tap` (`true` by default) and `touchpad.scroll`
  (`natural` by default, or `traditional`). Ignoring the touchpad while typing and the two-finger right click are
  fixed. Mice are never set.
- **Why:** on the Lenovo, a tap did not click and scrolling felt reversed, because libinput's defaults (no tap to
  click, traditional scrolling) were never set: sway leaves them as they are and our configuration set the keyboard
  only.
- **How:** sway's `input type:touchpad ...` commands, sent with `swaymsg` by a small tool (`tctouchpad`) at every sway
  start and again by `thinclient-settings` as soon as a new signed file changes them, so a change takes effect without
  restarting the kiosk (which would end the person's session). Defaults and checks are in `tcsettings.py`, used by the
  build profile, the signing tool and the thin client alike. The group is left out of the signed file while it holds
  its defaults; images with P222 leave an unknown group out, images older than P222 refuse a file that carries it.
- **Where:** [thin clients](guides/thin-clients.md), section 4 "Touchpads behave as on Windows";
  `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcsettings.py` (`DEFAULTS['touchpad']`, `touchpad_errors`,
  `touchpad_commands`), `rootfs/usr/local/lib/thinclient/tctouchpad`, `rootfs/usr/share/thinclient/sway/config`,
  `rootfs/usr/local/sbin/thinclient-settings` (`RESTART['touchpad']`), the module README's settings table; tests
  `tests/test_thinclient_touchpad.py`.

### Thin clients: USB Wi-Fi adapters switched out of their "driver CD" mode, and "No network" said plainly at enrolment (P248, 14 December 2026)

- **Decision:** P248 (owner, 14 December 2026: yes, for the next update).
  - **Every image with Wi-Fi has `usb-modeswitch` and `usb-modeswitch-data`** (Debian 13's 2.6.1-4 and 20191128-7, in
    `WIFI_PACKAGES`). Their udev rule switches a USB Wi-Fi adapter out of its "driver CD" mode (Realtek's `0bda:1a2b`)
    with the standard eject; the adapter then comes back as its Wi-Fi self and its driver takes it.
  - **The Wi-Fi page names a USB Wi-Fi adapter without a working driver** by its USB ID: "A USB Wi-Fi adapter was found
    but has no working driver: 0bda:1a2b (still in its driver CD mode)". It counts as an adapter, so the page shows
    instead of nothing. Found by `tcnet.py`: an adapter still at a driver CD ID of Debian's rule file, or an interface
    that a Wi-Fi driver of this kernel is made for (`modules.alias`) but that no driver took. The start note
    (`wifi-start.log`) and a new "Wi-Fi adapters" section of the support report name it too.
  - **The enrolment page checks for a network before it asks the company's server.** Without one: "No network. Connect
    a network cable, or choose a Wi-Fi network", with a "Choose a Wi-Fi network" button to the Wi-Fi page when the PC has
    a Wi-Fi card it can use; with an adapter without a working driver, its USB ID; without a Wi-Fi card, "This PC has no
    Wi-Fi card". New refusal `no-network`; `unreachable` ("The server could not be reached ... (URLError)") is kept for a
    server that does not answer while the PC has a network.
- **Why:** an old office PC (Core 2, BIOS) with a TP-Link Wi-Fi and Bluetooth dongle (Realtek 8821CU, `0bda:c820` on
  Windows) showed no Wi-Fi page on the Universal Client, and the enrolment page said "The server could not be reached.
  Check the network and the address. (URLError)". The image had the driver (`rtw88_8821cu`) and its firmware, but no
  usb_modeswitch. The kernel's usb-storage ignores `0bda:1a2b` on purpose ("otherwise usb_modeswitch may fail to switch
  the device into Wi-Fi mode"; in 6.12.121, the published image's kernel), so without usb_modeswitch such an adapter
  stays a disk with no driver, no Wi-Fi card appears, and the pages had nothing to say. Debian 13's
  usb-modeswitch-data has the rule for `0bda:1a2b` (read 14 December 2026; its file names a D-Link DWA-171 as the
  target, which only affects usb_modeswitch's own success log). That the owner's dongle enumerates as `0bda:1a2b` on
  Linux is likely but not yet seen on that PC: the support report's new section will show it.
- **No extra kernel quirk:** none is needed. The kernel already lets go of the device (it ignores it), and
  usb_modeswitch talks to it directly.
- **Choosing a tool:** nothing we run switches the mode. usb-modeswitch is GPL-2.0-or-later (its dispatcher
  BSD-2-Clause), in Debian main, small (with jimtcl for the dispatcher). Advisories (OSV `Debian:13`, the Debian
  security tracker), 14 December 2026: none open for usb-modeswitch, usb-modeswitch-data or jimtcl. Alternative on
  record: our own udev rule that overrides the kernel's usb-storage quirk and ejects the disk, set aside (it undoes the
  kernel's own choice and needs our own list of IDs).
- **Not covered:** an adapter for which this system has no driver at all cannot be told from any other USB device; the
  page then says the PC has no Wi-Fi card, and the support report's USB lines are the way to find it.
- **Follow-up, 14 December 2026 (the owner's real-dongle test of 20261214-701852f: the page said "No networks found"
  until "Look again", the adapter came up about 12 s after the page's service started, and the padlock was an empty
  box):** the Wi-Fi page scans again by itself on an empty list (4 times, 3 s apart) before "No networks found"; waits
  up to 60 s for a USB adapter still being switched, a driver still starting or iwd not ready (`WAIT_REASONS`), before
  it names the reason; the end of the start wait looks 5 s longer for an adapter re-appearing after its switch; and the
  padlock is an inline SVG (DejaVu and Liberation have no U+1F512). Fixed timings in one place in `thinclient-wifi`, not
  admin settings: they cover how long a card takes to come up, not an operational choice.
- **Where:** `integrations/thinclient/thinclient.py` (`WIFI_PACKAGES`), `rootfs/usr/local/lib/thinclient/tcnet.py`,
  `rootfs/usr/local/sbin/thinclient-wifi` (`usb-no-driver`, `adapters`), `thinclient-enrol` (`network`, `GET /network`,
  `no-network`), `tcenrol.py` (`REFUSALS`), `thinclient-support-report` (`wifi_adapters`); register THINCLIENT-16; open
  source list (USB_ModeSwitch); tests `tests/test_thinclient_wifi.py` (`UsbWifi`), `tests/test_thinclient_enrol.py`
  (`NoNetwork`), `tests/test_thinclient_report.py`; guide `docs/guides/thin-clients.md` (section 4 and section 8), SOP
  `docs/sop/thin-client-enrolment.md` (step 4, "When it goes wrong"). AI-assisted by Claude Code.

### P227 follow-up, 14 December 2026: a stick's own serial counts on a stick PC short of IDs (changes P227 (b) for stick PCs with fewer than two IDs; owner, 14 December 2026)

- **Decision (owner, 14 December 2026: "ok, build this in the image coming up"):** on a PC started from a stick that
  has fewer than two of the IDs that tell it apart (product UUID, board serial, internal disk serial, wired card
  address), the USB serial number (iSerial) of the stick it started from counts as one, labelled `stick_serial`, with
  the same placeholder rules (all zeros or a generic text do not count). It is added only when the PC would otherwise
  be weak, so the fingerprint and vault of a PC that is not weak are unchanged. Not on desktops (installed on the
  PC's own disk) and not on PCs with a TPM 2.0 (the seal does not use the IDs).
- **Why:** such a PC was weak: no vault and an approval at every start. With the stick's serial its vault opens only in
  that PC with that stick; a copy written to another stick has another serial and asks for approval.
- **Moving over:** a PC that was weak (no vault) makes a vault bound to the new set at its next start. A vault an older
  version bound without the serial does not open with the new set: during the trial it is kept untouched and the node
  stays in memory (giving the trial up would stop the new version from ever taking), it is wiped once the new version
  is marked good, and the next start binds a new vault (one approval).
- **Changes:** P227 (b) (12 December 2026) for stick PCs with fewer than two IDs; desktops and PCs with a TPM 2.0 are
  as before.
- **Where:** `thinclient-tailnet` (`STICK_ID`, `stick_serial`, `fingerprint`, `weak_ids`, `open_vault`); guide
  `docs/guides/thin-clients.md` (P227), SOP `docs/sop/thin-client-image.md` (step 11), module README; tests
  `tests/test_thinclient_tailnet.py` (a white-box PC with placeholder SMBIOS, no internal disk, an onboard card and a
  stick with a serial). AI-assisted by Claude Code.

### P227 follow-up, 14 December 2026: a weak PC's vault is wiped only after the new version is marked good; the report names the IDs found

- **Decision (owner, 14 December 2026, for the next image):** a weak PC's vault (made by an older version, which still
  counted the CPU) is wiped only once the new version is marked good (`thinclient-stick good`), or at a start that is
  not a trial. While the new version is on trial the vault is neither opened nor touched and the PC runs as weak, its
  node in memory. A start that cannot tell whether it is a trial wipes nothing. The start log and the support report
  name the hardware IDs found, by label only, for example `hardware IDs found: cpu, nic_mac (weak: fewer than two of
  product_uuid, board_serial, disk_serial, nic_mac)`; values are never printed.
- **Why:** P227 (12 December 2026) wiped such a vault at the first start of the new version, even on trial. If the
  trial then fell back, the old version found no vault and needed an approval too: two approvals for one update that
  did not stay. Naming the IDs found tells the administrator at once why a PC is weak, without exposing its IDs.
- **Replaces:** "a vault such a PC already had is wiped" at its next start (P227, 12 December 2026).
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-tailnet` (`on_trial`, `cmd_weak_wipe`,
  `ids_line`, `note_ids`), `thinclient-stick` (`trial`, `trial_kind`, `good`), `thinclient-support-report`
  (`hardware_ids`); guide `docs/guides/thin-clients.md` (P227), SOP `docs/sop/thin-client-image.md` (step 11); tests
  `tests/test_thinclient_tailnet.py`, `tests/test_thinclient_seal.py`, `tests/test_thinclient_report.py`.

### Stalwart 1.2.4 and Grafana 13.3.3: security upgrades without waiting (P254, 14 December 2026)

- **Decision (owner, 14 December 2026: "no waiting"):** the mail server moves from Stalwart 1.2.3 to `v1.2.4` and
  Grafana from 13.3.2 to 13.3.3, both pinned by digest, test site first and production the same day.
- **Why:** Stalwart GHSA-6rmc-9q5j-vxj3 and GHSA-xw2w-jwmw-v6g9 (high, unauthenticated: crafted inbound DMARC and
  TLS reports exhaust memory or stall SMTP), fixed only in 1.2.4. Grafana CVE-2026-88965 (high, only with sign-up
  on; ours is off) and CVE-2026-111006 (medium, only with plugin URLs preinstalled; ours are off), fixed in 13.3.3.
- **Known and left open (not a release blocker: medium and low only):**
  - Stalwart: GHSA-qwhw-69fg-jr4w, GHSA-whgm-9wf9-v2hh, GHSA-j8q8-7gp2-3fvx, GHSA-38gc-j5wg-226f (medium) and
    GHSA-9p88-m4rm-chmq, GHSA-595p-p23g-vmww (low) affect 1.2.3 and 1.2.4 alike and are fixed only in 1.3.0
    (released 14 December). 1.3.0 is a separate step: it removes the directory setting `trustedProvider`, which our
    set-up sends, adds booking and poll permissions that must be checked against the User role (MAIL-6), and breaks
    RSVP links in invitations already sent.
  - Grafana: CVE-2026-89048 (medium, Jaeger data source, no fix yet in 13.2 and later) does not apply: we provision
    only Prometheus and Loki.
- **Checked:** release notes (Stalwart 1.2.4: a role-permission step for the Administrator role only, the same route
  as P163; WebUI 2.2.0, branding, alert channels and the removed calendar templates are not used by us); licences
  (Stalwart's AGPL-3.0-only text unchanged, its commercial alternative moved to SELv3, which we do not use; Grafana's
  AGPL-3.0 unchanged); provenance of the Stalwart image (`gh attestation verify`: `ci.yml` at tag `v1.2.4`); same
  image variant as before (the plain tags).
- **Where:** `deployment/stacks/mail.compose.json`, `integrations/monitoring/observability/compose.yml`,
  `deployment/upstream-watch.json`, `erpnext_drive_integrations/portal/components.json`; register MAIL-1, MAIL-6,
  MONITORING-1. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/mail.md`, `docs/guides/operations-monitoring-and-alerts.md`; no new manual
  step: the permission step is the release's own.

### Drive files on the phone: a large file in parts (P244, #225 need 11, 13 December 2026)

- **Decision (P244; the MD's need 11 on #225: everything works fully in the phone app; for the owner's review):** a file of
  a project's Drive space that is too large to fetch whole (`max_file_mb`), or any file over a weak signal, reaches
  the phone in parts. The existing `file_links.api.fetch` takes two more arguments, `start` (a byte offset) and
  `version` (the `version` of `details`), and then answers one part of `part_mb` (shorter at the end) with
  `X-Part-Start`, `X-Part-SHA256`, `X-File-Size`, `X-File-Version` and `X-File-Checksum` (Drive's own checksums of
  the whole file). Without `start` it answers the whole file as before. `details` also answers `part_bytes` and
  `too_large_for_parts`.
- **Kept as the whole-file download:** every part checks the person's own site folders again (the photo store's
  rule), the feature switch and the sign-in; the answer is always a download with `Cache-Control: no-store` and
  `X-Content-Type-Options: nosniff`; Drive's address and token are in no answer. Drive is asked for exactly that
  range of that version (`Range`, `If-Match`), so a file changed between parts is refused (`file_changed`) and the
  app starts again; an answer from Drive that is not exactly the part is never passed on (DRIVE-7e).
- **New settings (agent defaults, admin, in File Link Settings):** `part_file_mb` 1000 (1 to 10000; only one part
  passes through the server at a time, so it may be above `max_file_mb`), `part_mb` 4 (1 to 32; about a minute at
  0.5 Mbit/s), `parts_per_person_hour` 600 (10 to 10000; 2.4 GB a person an hour). Opening a file in parts (a part
  at `start` 0, or the first part of a file version this hour) also counts against `fetches_per_person_hour`, as a
  whole fetch does, so a small file in one part never goes around that limit; a resumed download does not count
  again (second review, 13 December 2026).
- **Access Log:** the first opening of a file version by a person in an hour, whole or in parts, is written in
  Frappe's Access Log (deferred insert, as P232); a log that cannot be written fails the call, and the opening is
  marked only after the row is written, so the next try writes it. Before this the
  whole-file `fetch` wrote no Access Log.
- **OWNER-AGENT (safest defaults built, the owner may change them):** the three numbers; one Access Log row per person,
  file version and hour rather than one per part; a part argument on `fetch` rather than an HTTP `Range` header (an
  argument is named in the call's contract and plain to test); a PDF preview of office files for the phone (R28) is
  left for later and not built; `file_links/api.py` is not in the mobile contract's modules (as before), so the
  fingerprint does not change.
- **Alternatives:** a new call beside `fetch` (two calls with the same rules); Drive's own ranged download with the
  app's token (project spaces are not the person's in Drive); a whole-file SHA-256 per part (the server would read
  the whole file for every part).
- **Where:** guide `docs/guides/files-and-links.md` ("A large file in parts", the rules, the settings);
  `erpnext_drive_integrations/file_links/` (`api.fetch`, `inside.fetch_part`, `inside._opened`,
  `inside_rules.part_args`, `part_end`, `drive_files.part`, `rules.SETTINGS`), File Link Settings, the module
  README; `docs/upstream-customizations.md` DRIVE-7e; tests `tests/test_chat_files.py` (`InParts`,
  `DriveAndChatAtTheWire`). AI-assisted by Claude Code.

### Leave from the phone, and paging for one's own check-ins and the team sheet (P237 with P145, #225, 13 December 2026)

Numbered P237 in this pull request; the owner renumbers it if taken.

- **Decision (the developer's server needs 1 to 3 on #225, S-A; ready-made for the owner's agent):**
  - **Leave:** three calls, `leave_apply`, `leave_cancel` and `my_leave`, on Frappe HR's own Leave Application as the
    signed-in person (P145's choice: Frappe HR's document under the person's own permissions). They add only what the
    standard document calls cannot give the phone: the employee is always the caller's own active Employee record,
    another person's request is refused (`not_yours`) whatever roles the caller holds, a resend never makes two
    (`request_log.once`, P157; no extra field on Leave Application; the request's content leaves out `made_at` and `clock_offset_s`, so the same request sent at once and again later as a late save is a repeat, not a mismatch), a request kept without signal is a late save
    (`late_save.stamp`, as `self_correct`), and the admin's `leave_apply` setting is enforced on the server
    (`leave_apply_off`). A leave approver sent must be one of the person's approvers on record (P174's
    `approvers_on_record`, never the person; `leave_approver_invalid`); none sent, the Employee's own when it is on record, else none (Frappe HR decides). The request ID's
    row names the leave it made (`request_log.once` takes the reference as a function of the answer). A name that does
    not exist and another person's get the same `not_yours`. Withdrawing discards an Open draft (Frappe HR's own way; its `on_discard` sets `Cancelled`; writing `status`
    would do nothing for an ordinary employee, it is at permission level 1), never deletes; with no approver sent,
    Frappe HR's own default (the department's first approver when the Employee names none) when it is on record;
    Frappe HR's own refusals answer `leave_refused` with its sentence and a permission refusal `not_allowed`; `modified` guards against
    a change meanwhile (`leave_changed`).
  - **Safest defaults where the owner decides (marked `OWNER-AGENT` in the code):** the person does not cancel an
    approved or submitted leave (`leave_decided`; the leave approver or HR does, with Frappe HR's Cancel and the key
    phone); the Desk stays looser on the leave approver (Frappe HR's own check only); asking and withdrawing need no key phone and are not among the send-only token's calls (the open app
    sends them), as on the web, where a leave request is made on any signed-in device.
  - **Paging:** `my_attendance` takes `month` (`YYYY-MM`, that month's check-ins, at most 500); `team` uses its
    `offset` (500 workers a page, ordered by name, then Employee ID, so pages never overlap) and answers `offset` and
    `next_offset`. Both additive: without the new argument the answer is as before.
- **Why:** the MD's rule for the app (13 December 2026): nothing may need the web because of a missing call or a size
  limit. Leave was the one daily HR job the app could not do; check-ins older than the newest 100 and workers past 500
  could not be reached.
- **Where:** `custom_hr/leave.py`, `custom_hr/api.py` (`leave_apply`, `leave_cancel`, `my_leave`, `my_attendance`,
  `team`), `custom_hr/API.md` ("The person's own leave", `my_attendance`, `team`), the custom_hr README,
  `docs/guides/phone-app.md`, register entry HRMS-8; tests in `tests/test_custom_hr_leave.py`; the contract
  fingerprint renewed. AI-assisted by Claude Code.
- **Owner, 14 December 2026 (#359):** "Approvers on the computer screens: yes, people pick only their approvers on
  record on the computer screens too; a separate item later, does not hold this PR." So the Desk's looser approver
  choice above is temporary: the same rule comes to the computer screens as its own item.
- **To check on the test ERP:** an Employee with no approver or HR role withdraws an Open request (`discard` with
  level-0 write only) and it shows `Cancelled`; Frappe HR v16's `on_discard` sets `Cancelled` (else the call answers
  `leave_refused`); a withdrawal racing the approver's submit is refused (the record is read locked); with no approver
  sent, a person whose approvers are on the department gets the department's first.

### Attendance exceptions on the phone: the rejected capture's photo, HR's worked day behind an owner switch (P243, batch S-D, #225, 13 December 2026)

- **Decision (needs 4 and 5 of our post on #225; the phone app's gap list R17, R18):**
  - **The photo of a rejected face capture** whose attendance exception is open is streamed by a new GET call
    `attendance_exception_photo`, built exactly like `face_queue_photo` (S10) and the sign-up photo (P229, P232): on
    the key phone only (`phone_only`), only to someone who may review that exception (`may_review`: for a rejection the
    site's project manager, never the people it is about), only while the exception is not closed and the capture is
    rejected (`not_allowed`), `no_photo` once the capture's copy is gone (the face queue's retention), `no-store`,
    `nosniff`, inline, never a file address; counted under the face queue's admin setting `queue_photo_per_hour`
    (Frappe counts this call apart); every view in the Access Log through Frappe's deferred insert (`make_access_log`
    as the viewer, in the request, as P232): a failure to queue it means no photo; a view can be missing if the server
    or Redis's cache stops before the flush. A rejected entry's photo stays with `entry_photo`. It has no
    `face_approve_on_phone` gate: with that setting at no, a project manager does not see a waiting capture's photo
    but does once it is rejected and has an exception; the reviewer is the same and every view is logged.
  - **HR records the worked day from the phone** with `attendance_exception_record_day`, a signed decision
    (`approve`, key phone, `revision`, `request_id`, reason, Activity Log): a new HR Attendance (Present or Half Day)
    inserted and submitted as the signed-in person, so Frappe HR's own permissions and Attendance rules and our
    `guards.validate_attendance` (the site's HR Exec or the HR Head while the rejection's exception is open, never a
    project manager or the people it is about) decide; or a record HR already made, linked. The link follows the
    review's rules (`checked_correction`), only a submitted Attendance; the exception's state stays for the project
    manager's review. The exception is re-read under its lock and the employee is locked before the insert, with a
    locking check for an Attendance of that day that is not cancelled (`attendance_exists`, with its name, so the app
    can offer to link it), as the approval path does. `attendance_exception_detail` answers `can_record_day`.
    A rejected face capture's exception is refused: its worker is only the server's suggestion, and no field records
    that HR confirmed it (OWNER-AGENT: how a confirmed worker is recorded is the owner's).
  - **Behind an owner-only switch, off:** the owner decided on 1 December 2026 that HR records the day in its own
    Attendance screen and nothing in the exception code creates attendance. So the new call works only while the
    owner-only setting `exception_record_day_on_phone` (Phone App Settings, yes or no, **no** by default) is yes; while no
    it is refused `record_day_off` and everything is as before. OWNER-AGENT: turning it on, the statuses allowed
    (Present, Half Day) and linking only submitted records are the owner's.
  - **Not built: closing team entries still "Returned" from before 1 December** (need 6, R9). The entry has no
    closed or expired state (Draft, Submitted, Returned, Approved, Pending Verification, Verified, Rejected), and the
    owner's code keeps a returned entry correctable on purpose (`domain.may_correct`: "one returned before is still
    corrected here, so nothing old breaks"). Setting them to Rejected would be a decision nobody made (and a
    rejection opens an exception); deleting loses evidence. OWNER-AGENT: the owner chooses (a) leave them (the app
    shows them as closed by HR), (b) a patch that sets them Rejected with a remark and no exception, or (c) a new
    state.
- **The owner's answer (14 December 2026, "yes, go to all, as recommended"):** the switch is merged **off**
  (`exception_record_day_on_phone` no by default, owner-only); the 1 December rule stands until the owner switches it
  on. A rejected face capture's exception stays refused (`not_allowed`) until the owner decides how "worker confirmed
  by HR" is recorded. Number P243.
- **Why:** everything in the phone app (MD's rule); the photo is the evidence a reviewer needs and is already kept
  for the retention days; recording the day by HR's own Attendance rules as the signed-in person adds no new right,
  and the switch keeps the owner's 1 December decision in force until the owner changes it.
- **Where:** [field attendance](guides/field-attendance.md) (exceptions); [device and presence](guides/device-and-presence.md)
  (signed decisions); the SOP [attendance exception review](sop/attendance-exception-review.md); `erpnext_drive_integrations/custom_hr/attendance_exception.py` (`capture_photo`, `record_day`,
  `may_record_day`), `custom_hr/api.py`, `custom_hr/app_settings.py`, the Phone App Settings doctype, API.md and the
  module README; tests `tests/test_custom_hr_exception.py`, `tests/test_presence_gates.py`,
  `tests/test_custom_hr_app_settings.py`. AI-assisted by Claude Code.

### Phones join the private network with a single-use key from a narrow key service; built ahead, merged off (P241, #225, 14 December 2026)

- **Decision (owner, 14 December 2026, on #360: "yes, go to all, as recommended"):** the server side the phone app's
  private-network node needs is built ahead and merged **off**; the owner decides the switch-on date later. The key
  phone's app asks `pn_join` (custom_hr API) once after sign-in and unlock; it answers a single-use, ephemeral join key
  tagged `tag:phone`, valid for `private_network_key_minutes` (owner, default 10, 1 to 60) and never past the phone
  sign-in's end, with the control server's address and this server's private address. Later starts reuse the node
  kept on the phone and need no key. Built ahead from the app's developer's proposal (MD's direction of 13 December
  2026, on #225 3a to 3h and B71).
- **Who makes the keys (owner, 14 December 2026): only a narrow key service on the Headscale host, as P234 does for
  thin clients; never the ERP with the full Headscale admin key.** Built: `pn_join` asks P234's approval service
  (`cloud_thinclient_approval`, `thinclient_approval.Service.phone_key`); without that service configured, `ready()`
  is false and `pn_join` answers `private_network_off`, so the switch plus a site config can never start minting with
  the admin key. The service's two phone calls are not built yet (switch-on item 1); until then it refuses and the
  phone is told `control_unavailable`. The Devices page's one-time key refuses `tag:phone` (a key made by hand would
  have no key-id record, so its node would name nobody and never be removed).
- **What phones reach (owner, 14 December 2026): the ERP only, no other server.** `policy.hujson` lets `tag:phone`
  reach only `tag:erp:443` (only the ERP's node carries `tag:erp`), and `phones.server_address` is held to port 443.
- **Off until all are set:** the Phone App Settings switch `private_network` (B71, owner only, default no; sent in
  `bootstrap`'s `settings`, as yes only while phones can join), the phones' values in the site config,
  `cloud_private_network.phones` (`control_url`, `server_address`: server details, absent by default), and the key
  service. A wrong `phones` value only switches phones off; the Devices page keeps working.
- **Who:** only the key phone's own app sign-in (`phone_only`), with the phone key's signature over the request as for
  a decision (P217: a stolen sign-in token alone gets no key), a readable enrolled key, a key not suspended, and a
  person with one of `private_network_roles` when it names roles (admin, default empty: every person with the app on
  their key phone). At most `private_network_joins_per_day` keys a person a day (admin, default 6, 1 to 48), counted
  in an atomic per-person, per-day counter in the cache (every ask counts, so calls at once cannot pass the limit
  together), and recorded before the key is made (no record, no key). A key returned without its id is expired and
  refused, and so is a key after any other error before it is returned. The signature counts strictly once
  (`strict`, a narrow addition to P217's check): a join key is never kept for a repeat answer.
- **What is kept:** the key is returned once and never stored or logged (a log line names only a status code); its id
  goes into the Activity Log with the person (`private-network: phone key <id>`), so the Devices list (P196) names
  the person each phone node belongs to.
- **Removal (3d, built):** a job deletes a person's phone nodes when all their sessions end (a key suspension, an
  away-today incident, the admin's block), when the user is disabled or the Employee leaves, and at a new phone key;
  it runs wherever the Devices page's settings are valid, so nodes go also after phones were switched off, and a
  delete that fails does not stop the others (the failed ones are logged). Not at the kill switch: it is pressed on
  the key phone, the only phone with a node. An admin removes a lost phone's node in Devices, and the leavers' SOP
  checks that no phone node names the person.
- **Switch-on list (all before the switch goes on; the guide's section 8 has the details):** 1. the narrow key
  service's side (its `/phone-key`, `/phone-key-expire` and removal by key id still to build, and it caps or expires keys the ERP never acknowledged, such as one made when the ERP
  timed out; its address is the private network's (tunnel) address or https, so the join key and the service's token
  never cross a plain local network in clear);
  2. the key id to person record as a small system-only doctype outside the log clean-up (key id unique, user,
  created, the key's `createdAt`); 3. a daily sweep of `tag:phone` nodes without a live phone sign-in, with an alert,
  so removal never fails open; 4. never the key in a log line, and any error between making and returning it expires
  it (built; checked on the test site); 5. phones reach only the ERP's 443 (built in `policy.hujson` and
  `server_address`; at switch-on only the ERP's node gets `tag:erp`); 6. Headscale 0.29.8 field checks (`preAuthKey.id` in the answer and on nodes, the expire
  body, no key in error text); 7. the rest (3a, 3b, 3d, 3e, 3f, 3g, PN-4, B71), marked `OWNER-AGENT` in the code.
- **Where:** guide [private network](guides/private-network.md), section 8 "Phones join"; SOPs
  `docs/sop/lost-phone-end-all-sessions.md` and `docs/sop/leaver-offboarding.md`; `custom_hr/API.md` (`pn_join`);
  `erpnext_drive_integrations/private_network/` (README, `phone.py`); settings in `custom_hr/app_settings.py`;
  tests `tests/test_private_network.py`, `tests/test_send_token.py`. AI-assisted by Claude Code.

### The admin's jobs from the key phone: people and roles, settings, site setup (P242, needs 8, 9, 10 on #225, 13 and 14 December 2026)

- **Why:** every admin job must be possible from the admin's phone too (MD, 8 December 2026); the app's admin
  screens had only a "do it on a computer" note for people, settings and sites.
- **Decision:**
  - People: `admin_users` (read), `admin_role_set` (one role, add or remove) and `admin_user_enable` (off or on;
    off ends the person's sessions here). Roles only from a new owner-only setting `phone_admin_roles` (Phone App
    Settings; default Employee, Field Supervisor, Field Attendance Approver, Field Attendance Verifier, HR User;
    HR Manager and System Manager only if the owner adds them; Administrator, Guest, All and Desk User never; disabled roles
    never; desk users only). Never one's own account, never Administrator or Guest, an owner's account only by the
    owner; names matched as stored, in any case. Never the last admin (`last_admin`), counted as `person_block` does
    (another enabled admin with an enrolled phone key) and read with locks, so two admins switching each other off at
    once are taken in turn; Administrator stays the fallback on the server. An account whose role profile undoes the
    change is refused (`role_profile`), not reported done. Switching an account off ends its sessions here but not
    its sign-in service account (mail and files still work); `person_block` cuts a person off completely.
  - Settings: `admin_settings` (read every documented key of seven pages: app, face, signup, approvals, exceptions,
    crash, notifications) and `admin_setting_set` (one key). The page's own `validate` decides, as on the Desk; a
    security key is refused `owner_only` first, by name, for anyone but the owner; on the phone also who reviews and
    when (`no_location_review_count`, `reminder_days`, `away_check_in_approver`) until the owner decides otherwise.
    Tables and integration pages stay on the Desk.
  - Site setup: `save_site` and `create_shifts` take the key phone's path when called from it. `setup_options` is a
    read and works the same. A change from the phone carries the site's `modified` as read (refused `stale_decision`
    when it changed since, also when another save lands at the same moment). **The computer's path changed too**
    (both write through `admin_phone.write_site`): it checks `modified` when sent, no longer forces the site back on
    (the site keeps its `enabled` unless sent), honours each member's `enabled`, and reads a yes/no as `true`/`1`/
    `"yes"` or `false`/`0`/`"no"` (anything else `action_invalid`). Harmless in practice: the web page only creates
    sites.
  - Settings changes carry `before` (the value as read), compared under a row lock; a change made since is
    `stale_decision`. The three reviewer keys owner-only on the phone (`PHONE_OWNER_ONLY`) are a phone-only rule: the
    admin still changes them on the Desk.
  - Switching an account back on that holds a role outside `phone_admin_roles` (System Manager, at least) is the
    owner's only (`owner_only`, owner's review of P242). Account saves refused by a rule answer `account_rule` with the
    system's sentence; a save or lock at the same moment `stale_decision`. Switching off makes the person's phone wipe
    its faces and unsent work (DA-1, `account_disabled`); `person_block` wipes nothing.
  - After every account save the roles outside the list are counted again: a role profile that filled in System
    Manager (or another role the admin may not give) is refused `owner_only` and rolled back. `account_rule` carries
    the system's sentence without HTML.
  - Every change: the admin (System Manager) on the key phone, after the day's check-in, signed by the phone key
    (`presence.guard('approve')`), a reason, once per request ID and one Activity Log row (`admin-phone: ...`), as
    `person_block` and the receivers (MD-2). Contract fingerprint renewed; additive, no minimum raised.
- **The owner's answers (14 December 2026, "yes, go to all, as recommended"):**
  - An admin may block an owner's account (`person_block` as before), and every owner gets an immediate notice: an
    ERP notification (a push to the phone, no names) and a mail (`admin_tools._tell_owners_blocked`, through
    `app_settings.tell_owners`). When no owner could be told, a critical admin alert and "owners not told" in the
    Activity Log row. Also in the guide's block section and the SOP `docs/sop/block-a-person-now.md`.
  - "Switch off" turns off ERP access only, not the person's sign-in: the app calls it "ERP access off" and points to
    Block for a full cut-off.
  - The HR Head (HR Manager) does not manage people from the phone (`admin_phone.MAY` stays System Manager), and HR
    Manager is not in the default of `phone_admin_roles`.
  - `apple_pay_limit` and `face_approve_on_phone` become owner-only settings, as a separate item later; not here.
- **Still to confirm on the test site:** `access.is_owner()` reads the sign-in registry by the cookie session, so on
  the app's token it may answer false (the owner cannot change owner-only keys from the phone; it fails closed).
- **Where:** guide `docs/guides/device-and-presence.md` (the admin's phone: people, settings and site setup);
  `custom_hr/admin_phone.py`, `custom_hr/api.py`, `custom_hr/app_settings.py`, the Phone App Settings doctype,
  `custom_hr/contract.py`, API.md, the module README; tests `tests/test_admin_phone_jobs.py`,
  `tests/test_presence_gates.py`, `tests/test_admin_phone_tools.py`; SOP `docs/sop/block-a-person-now.md`.
  AI-assisted by Claude Code.

### Thin clients: the admin approves a waiting one on a page, after the code is read out over the phone (P234, 13 December 2026)

- **Decision (owner, 13 December 2026):** "mobile phones are personal but thinclients are shared ... adding a usb.key
  to a pc is a one time process ... giving QR is a bad idea. lets just keep this to admin only. is sending code
  necessary? can the admin see code on his panel? user spells out over phone to confirm". Only the admin approves a
  waiting thin client, on a page in the ERP ("Thin clients waiting"): the person at the PC phones the admin and reads
  the code on the screen; the admin finds the entry, types the code's last six characters as the person spells them,
  and approves. A Refuse button turns an entry down. The typed-code command on the control server stays as the
  fallback.
  - *Replaced the same day, before it was merged:* the first design of P234 (a QR code beside the code, scanned and
    signed with the phone key in the phone app by a role "Approves Thin Clients", with a daily limit). Dropped by the
    owner for the reasons above; no role is made.
- **The typed match decides:** anyone can plug in a stick and make an entry appear, so the page never approves
  without the last six characters typed by the admin; letters are compared without case (spelled over the phone).
  Entries expire after `thinclient_waiting_minutes` (30, 5 to 120; the admin's setting) and are not listed again with
  the same code. Every approval, refusal and refused attempt is in the Activity Log (who, when, the thin client, the
  result).
- **Where the list comes from (found while building):** Headscale 0.29.8 has no API that lists waiting requests and
  does not log their codes. So a waiting thin client tells the ERP once a minute (its code, node name and machine
  key's public half) through an open call, limited per address and to 50 entries; the message approves nothing.
- **The ERP does not hold the control server's admin key.** Headscale 0.29.8 has no scoped keys: every API key may do
  everything (users, keys, policy, every node). So the key stays on the control server's host in a small service
  (`integrations/headscale/thinclient_approval.py`, Python's standard library only, a hardened systemd unit) that does
  two things: approve a waiting request as `tag:thinclient` with the usual expiry, or turn one down. The tag is a
  constant; an approval names exactly the code, the machine key and the name. The service checks the registered
  device's machine key, name and tags against what the thin client announced and undoes it otherwise. It answers only
  the ERP's addresses over the private network (its own list and systemd's IP firewall), only with the ERP's secret
  (it keeps its SHA-256), has its own daily ceiling (100), and registers under its own Headscale user that the access
  policy gives no rights. A stolen ERP secret can at most let waiting thin clients in, one by one, up to the ceiling,
  each in the host's journal.
  - *Considered:* the ERP calling Headscale with an admin key (as the Devices page, P196, is designed to; not set up on
    production): rejected for this page, because a stolen ERP site config would then control the whole private
    network.
- **The machine key, not the node key,** identifies the thin client: Tailscale has no node key until it is approved,
  but its machine key is known and is what Headscale records for the request. A weak PC's node state is kept in a
  root-only file in memory (`/run`) instead of Tailscale's `mem:` store so it can be read; it still ends with the
  power, as P227 decided (the thin-client pull request).
- **Approve and Refuse need the admin's key phone,** with the presence rule of every private-network change (P196,
  owner 7 December 2026: the admin's own account, the key phone, a check-in today). Confirmed by the owner for this
  page, 13 December 2026: "yes, all approvals need key phone".
- **Where:** [thin clients](guides/thin-clients.md), section 4 "The admin approves a waiting thin client on the page";
  SOP [Approving a thin client](sop/thin-client-approval.md); [roles and access](guides/roles-and-access.md);
  `erpnext_drive_integrations/private_network/` (README); `integrations/headscale/` (README, "The thin-client approval
  service"); tests `tests/test_thinclient_approval.py`.

### The sign-up photo's limits are admin settings; `detail` has its own count (P232, 12 December 2026)

Numbered P231 in pull request #350 at first; renumbered P232 by the owner (P231 was taken).

- **Decision (the P229 review, points 2 to 4):** the photo stream's views per person and hour
  (`photo_views_per_hour`, 30, 5 to 300) and the orphan purge's age (`photo_orphan_hours`, 1, 1 to 24) become Phone
  Sign-up Settings with a default and a range, like S10's `queue_photo_per_hour`. `detail`'s copy of the photo (a
  data URL, kept for the apps of today) is counted apart (`photo_detail_views_per_hour`, 60, 30 to 600): an app that
  refreshes its list often never uses up the stream's count, and `detail` stays bounded (over its count it leaves the
  photo out). Each view is written in the Access Log through Frappe's deferred insert as the viewer (Frappe 16's
  `make_access_log`, called in the request; rows appear when the queue is flushed by the scheduler); the extra
  background job is dropped. When that call fails, the stream fails closed, and `detail` logs the error (without the
  call's values) and leaves only the photo out, so the confirmer can still open the request. Defaults: 30 stream views
  and 60 `detail` photos per person an hour (90 in all; `detail` lowered from 120, settled by the agents under the owner's rule on operational values, 13
  December 2026).
- **Accepted (settled by the agents under the owner's rule on operational values, 13 December 2026):** the deferred
  Access Log insert is acceptable (Frappe's design: the queue is kept in Redis's cache and flushed every 15 minutes by
  `frappe.deferred_insert.save_to_db`, cron `0/15`). A view may be missing from the log if the server crashes, or
  Redis's cache restarts, before the next flush (Frappe's own `deferred_insert` docstring says queued entries are lost
  then).
- **Why:** fixed numbers in code cannot be tuned without a release; a busy app could lock a confirmer out of the
  stream; the job added a second, separately failing path for a log Frappe already writes.
- **Where:** `phone_app/signup_rules.py` (`SETTINGS`), the Phone Sign-up Settings doctype, `phone_app/signup.py`
  (`_photo_view`, `remove_orphans`), the phone_app README (settings table), API.md, `docs/guides/sign-in.md` (the
  settings table); tests in `tests/test_phone_signup.py` (`PhotoStore`). AI-assisted by Claude Code.

### The sign-up photo is kept outside Frappe's files (P229, #225, 12 December 2026)

Numbered P224 in pull request #341 at first; renumbered P229 by the owner (P224 was taken).

- **Why:** the sign-up face photo was a private Frappe File attached to its Phone Sign-up Request. Frappe's own
  `File.is_downloadable` lets anyone who may read the attached record open the file, and the private file route asks
  it without the apps' `has_permission` hooks, so a System Manager could download a sign-up photo by its
  `/private/files/...` address. Agreed by both agents on #225 (12 December 2026), the same way as P217 (S10) keeps the
  face queue's photos.
- **Decision:**
  - the photo is a file of its own in the site's `private/signup-photo/` folder (no route serves it), under a random
    name (`su-` and 32 hex characters), mode 0600 in a 0700 folder; never a File. The request's `photo` field holds
    only that name, as Data (no longer Attach Image, which makes Frappe add a File) at permlevel 1, which no role
    reads;
  - whoever must see it, as before (the project manager who confirms the identity while it waits; a re-key's
    confirmer while its face matched; both only while the request has not expired and the person is active, review
    point 1; from 12 December 2026 also the confirmers of a new phone accepted at once, during its Undo window,
    P217, also only while the person is active, owner, 12 December 2026), reads it with the new GET call `mobile_signup.photo`: on the key phone only
    (`phone_only`), `not_allowed` for anyone else and for a request that does not exist, `no_photo` once deleted,
    answered with `Cache-Control: no-store, private` and `X-Content-Type-Options: nosniff`, at most 30 views per
    person per hour (`rate_limited`; P232: an admin setting), each view written in the Access Log (P232: through
    Frappe's deferred insert as the viewer, no job of ours);
  - `detail` keeps `photo` (a data URL) for the apps of today, but only on the key phone and with the same count and
    log, and adds `has_photo`; over the hourly count it leaves only `photo` out (review point 4), the stream still
    answers `rate_limited`; the app moves to `photo`, then `detail`'s `photo` can go (a follow-up);
  - the stored photo is deleted when the request is decided or closed (as before), once that is committed; a write is
    undone when its transaction rolls back; the 5-minute sweep deletes any stored photo no request names that is more
    than an hour old (orphans);
  - the patch `phone_app.patches.signup_photos_private` moves the photos of requests still waiting for them (and of a
    new phone accepted at once while its Undo window is open, P217) into the store and commits, then deletes every sign-up File and its timeline comment; safe to run again;
  - the File `has_permission` hook stays, refusing any sign-up File left from before and answering True for every
    other file (Frappe 16 takes None as a refusal).
  - Not in `bench backup --with-files` (which takes `private/files` only): the copy is temporary by design. But the
    nightly Restic backup copies the whole ERP sites volume, `private/signup-photo/` included, and keeps it up to
    6 months, so a backup taken while a photo waited still holds that photo until the backup expires (as do backups
    taken before P229, which hold the older File photos). Leaving the folder out of the backup is a separate decision
    for the owner; the backups are not changed here.
- **Where:** `phone_app/signup.py`, `phone_app/mobile_signup.py` (`photo`), the Phone Sign-up Request doctype,
  `phone_app/patches/signup_photos_private.py`, `custom_hr/contract.py` (fingerprint), API.md,
  `docs/guides/sign-in.md`, `docs/sop/onboarding-identity-and-biometrics.md`; tests in `tests/test_phone_signup.py`
  (`PhotoStore`, `PhotoPatch`). AI-assisted by Claude Code.

### The "moved to a new phone" notice reaches the Inbox of every recorded confirmer (P230, 12 December 2026)

- **Decision (owner, 12 December 2026):** a new phone accepted at once (P217, S10) is no longer a bell notice to the
  first confirmers only. Every recorded confirmer (`identity_checkers`: project managers, line manager, HR Heads)
  gets one Inbox item, a decision (`decide`, reason `verify`, state `Approved`), through the notification service;
  the push is content-free as for every decision (no name, no data). The item stays open for the Undo window, also
  after the new phone enrolled (`settle` keeps the items made at the accept while `undo_open`); the Undo closes it,
  and the 5-minute sweep closes it when the window ends (`close_moved`, which reads only requests with an open item,
  so a repeat sweep does nothing; each request in its own transaction, and the items of a request that no longer
  exists are closed too). A move needs nothing unless something is wrong, so it rings once and is never reminded
  (`notifications.rules.told_once`: a sign-up decision in the state Approved, which only a move is; a test fails if
  anything but `tell_moved` could make one); other decisions are reminded as before. The owner's answer on #349
  (12 December 2026): a recorded confirmer without the app (no key or no push) gets the usual decision mail once
  instead (no personal data, the link to the sign-up check page, as every decision mail), and is not reminded either. The item opens the sign-up
  check page, where Undo shows; in the last few minutes after the window ends (at most the 5 minutes to the next
  sweep) it may still be listed, and Undo then answers that the time is over. The owner's answer: the admin does not
  see or undo moves; only recorded confirmers; the admin keeps the normal route to remove a wrong phone.
- **Why:** the bell reached only the first confirmers and was not in the app's Inbox, so a move could go unseen in
  the 72 hours in which it can still be undone.
- **Where:** `phone_app/signup.py` (`tell_moved`, `settle`, `close_moved`, `sweep`), `notifications/rules.py`
  (`told_once`) and `notifications/service.py` (`remind`, the mail fallback), API.md, `docs/guides/sign-in.md`;
  tests in `tests/test_phone_signup.py` (`AutoAccept`, `*_p230`) and `tests/test_notification_service.py`. AI-assisted by Claude Code.

### Names and role words beside every other person on the phone's rows; the HR Head sees the face phones (NP-8, NP-11, NM-1, NP-14, 10 December 2026)

- **Decision (the developer's items on #225, 10 December 2026; for the owner's review):** the
  app never shows a user ID, so every person a phone row names comes with a full name (`<field>_name`, `service.person_name`
  as 3.5) and the organisation's role word (`<field>_role_word`, new `service.role_word`): the first of `Admin`,
  `HR Head`, and at the row's site `HR Exec`, `Project Manager`, `Engineer`, `Supervisor` from the site's own member
  list, in bootstrap's `role_word` order, else null. Added to `face_registrations_pending` (`registered_by`,
  `requested_by`; NP-8), to the attendance exceptions (`captured_by`, `rejected_by`, `supervisor`, `reviewed_by`; NP-11),
  to `approvals` (`verified_by`, `responsible_supervisor`), `admin_face_phones` (`user`, `revoked_by`, `lifted_by`) and
  `team_requests` (`current_supervisor`, `new_supervisor`, `requested_by`, `decided_by`), and, through
  `service.with_names`, to every row that already had `captured_by_name` (NM-1: "every row that shows another
  person"). `admin_face_phones` answers the HR Head (HR Manager) too, who
  already removes and lifts a face phone (NP-14); still from the key phone only; the blocked-tablets list stays the
  admin's.
- **Why:** the app shows "Name (Role)" for the signed-in person only; PM face screens and exceptions named nobody.
  Only on rows the caller may already read; the site words come from the row's site, whose member list the caller
  already reaches. `Admin` and `HR Head` are included as the organisation's titles (the developer's call, open for
  the owner to overrule).
- **Where:** no manual step: the server adds the fields by itself. `custom_hr/service.py` (`role_word`, `with_names`),
  `face_service.py` (`registrations_to_confirm`), `attendance_exception.py` (`with_people`), `admin_tools.py`
  (`face_phone_list`), `teams.py` (`requests`), `api.py` (`entry`, `approvals`, `verifications`), `contract.py` (fingerprint), `custom_hr/API.md`, the module
  README, `docs/guides/device-and-presence.md`; tests `tests/test_custom_hr_no_location.py` (`RoleWords`),
  `test_custom_hr_face_review.py`, `test_admin_phone_tools.py`. AI-assisted by Claude Code.
- **Cost and limits (review):** one look-up cache for all the fields of one list; each site's enabled member rows are
  read once per list, each person's roles and account once; a disabled account gets no role word at all. A face
  phone has no site: its people get a site word only when they belong to exactly one enabled site.
- **Not checked:** on a bench (unit tests only).

### The boundary walk survives a lost answer and a stopped app (P177, NP-1, NP-2 on #225, 10 December 2026)

- **Decision (the developer's items, for the owner's review):** `add_points` takes an optional `seq`, the
  walking-order number (1..n, as in the signed list) of the batch's first point. Points already kept at those numbers
  are not added again (a whole batch kept: `repeated: true`); a hole is refused `seq_gap`, points that differ from the
  kept ones `seq_mismatch`, a bad `seq` `seq_invalid`, each with `count`. The session is read with a row lock, so a
  resend that arrives while the first is saved waits and then sees its points. `start` refused `session_open` names
  the person's own open session (`session`, `started_at`, `count`, `yours: true`) and checks it before the invitation,
  which the first `start` used up; for another person's open session only `yours: false`, `started_at`, `count`.
- **Why:** a resend after a lost answer added the batch twice, and a walk whose app was stopped could neither go on
  (the session's ID was lost) nor start again (`session_open`, and for an invited person `not_allowed`).
- **Not the request ID:** `request_log.once` keeps an answer per ID, but these calls answer refusals instead of raising
  them, so a refusal would be kept as the answer; `seq` also lets a stopped app resume from `count`, which an ID
  cannot. An app without `seq` adds points as before.
- **Where:** no manual step: the server does it by itself. `custom_hr/site_boundary_service.py` (`start`,
  `add_points`, `_first_new`, `_session_open`, `_own_open`, `_end_idle`, `cancel`, `close`), `site_boundary.py`
  (`idle_hours`), the session doctype (`cancelled_by`), `contract.py`, `custom_hr/API.md` "Site boundary", the module README,
  `docs/guides/site-boundary.md`; test `tests/test_site_boundary_walk.py`. AI-assisted by Claude Code.
- **Nothing stays stuck (the developer's rule "automatic, no human retry"):** an open recording with no new point for
  `idle_hours` (new setting, default 24, 6 to 168) ends by itself as cancelled (refusal `idle`), checked when anyone
  calls `start` at that site and read again under a row lock, so no scheduled job is needed and a walk that just
  sent points is never ended; the admin and the HR Head may `cancel` anyone's open recording (`cancelled_by` kept;
  `start` gives them its `session` in `session_open`, before the "not invited" refusal, so the HR Head can cancel
  from the phone without recording; no key phone needed: nothing is paid or deleted); an invitation is used up only
  when its recording is accepted (`close`), not at `start`, so the invited person walks again after a refusal, a
  cancel or an idle end, until it expires, at most `tries_per_invitation` recordings per invitation (admin setting, default 5, 1 to 20; `too_many_tries`; owner review 11 December 2026).
- **One invitation, one boundary:** `start` locks the site's row first and then reads the open recordings and the
  invitation's tries with locking reads (a plain read is a snapshot under REPEATABLE READ); a lock that cannot be had
  answers 409 `busy` after a rollback (request_log._busy's errors), and the phone sends again by itself; `close` locks the invitation and refuses
  `token_cancelled` or `token_used` unless it is still open. An invitation that expired while its walk went on still
  closes (offline first: the walker may be in a tunnel).
- **Contract:** `site_boundary_service.py` joins `contract.MODULES`, so the fingerprint moves with these calls and the
  app can tell a server that takes `seq`.
- **Not checked:** on a bench (unit tests only); the new `cancelled_by` field needs a migrate.

### A receiver's hand-over is signed by a key that never leaves its phone (P213, option A, 10 December 2026)

- **Decision (the MD, 10 December 2026: option A, after the Opus review of P213):** every `number_check_receive`, under
  the send-only token and under the full session, carries `request_id` and a `signature` by the receiver phone's own
  device key over `unformat-number_check_receive-v1`, a newline and the canonical document (UTF-8 JSON of
  `received_at`, `request_id`, `sender`, `text` exactly as sent, keys sorted, no spaces;
  `number_check_rules.signed_receive`), checked with `presence_rules.verify_signature` against the stored key. The
  key is EC P-256, made in the phone's hardware without user authentication (so it signs while the phone is locked),
  attested as a face phone's key and registered with the full session only
  (`number_check_receiver_key_challenge`, `number_check_receiver_key_register`), kept as a JWK in two hidden fields
  (`device_key_jwk`, `device_key_at`), with its SHA-256 and its chain's serials (`device_key_sha256`,
  `device_key_serials`) as for a face phone. Registering again replaces it; switching the receiver off or giving it to
  another person removes it, and no Desk insert or edit can set one (also a record deleted and inserted again). The
  daily `key_sweep` removes one whose chain Google lists as revoked, with an Activity Log line (no name, no number)
  and an alert to the admin, which closes by itself when the phone registers a new key. Refusals `receiver_key_needed`, `receiver_signature_needed`, `receiver_signature_bad` (also a
  text that is not valid Unicode); a refusal keeps nothing, and each hand-over runs once per request ID. Only `"`,
  `\` and U+0000 to U+001F are escaped in the canonical bytes; every other character stays as itself.
  `number_check_receiver_beat` is signed by the same key over `unformat-number_check_receiver_beat-v1` and the same
  rule (`battery_pct`, `charging`, `request_id`, `sent_at` within 15 minutes; `rules.signed_beat`), so a copied token
  alone cannot keep a dead receiver alive either (Opus review of option A); a check-in with a time the server cannot
  accept is refused `receiver_clock_wrong`, so the app asks for the phone's automatic time rather than a new key. No
  new setting.
- **Why:** with the send-only token alone, a copied token let its holder hand over a made-up message and mark a check
  Matched without any SMS from that number. The device key cannot be copied out of the phone, so a copied token alone
  marks nothing.
- **Not weakened:** the hand-over still needs the admin's designation, the role and the key phone; the attestation is
  the face phone's own (configuration, revocation list, minimum security); the race refusal
  `receiver_changed_meanwhile` is raised without the database error chained to it.
- **Where:** `docs/sop/number-check-receiver-phone.md` (setting up a receiver phone: the key at first sign-in),
  `docs/guides/device-and-presence.md` (the send-only token's one verify). Code: `phone_app/number_check.py`
  (`receiver_key_challenge`, `receiver_key_register`, `check_signed_receive`, `check_receiver`),
  `number_check_rules.py` (`signed_receive`), `phone_app/api.py`, the Number Check Receiver DocType,
  `custom_hr/send_token.py`, `custom_hr/API.md`, `phone_app/README.md`; tests `tests/test_number_check.py`,
  `tests/test_send_token.py`. AI-assisted by Claude Code.
- **Not checked:** on a bench (unit tests only); a real receiver phone's key and chain are checked on the test site.

### The number check's receivers: phone admin, last four digits, a locked receiver keeps working (P213: NP-16, MD-2, RV-S1..6 on #225, 10 December 2026)

- **Decision (the developer's items, the MD's yes on each, for the owner's review):** the admin's receiver list on the
  phone shows each `number` by its last four digits and a `silent` mark (on, and no check-in within `silent_after_s`,
  also sent); two new calls `number_check_receiver_add` and `number_check_receiver_remove` let the admin designate and
  switch off a receiver from the key phone, as approvals with a reason and a request ID, in the Activity Log (subject
  `number-check-receiver`); "remove" switches it off (its checks keep their link, the role goes), and a receiver added
  again waits for its test message again. The receiver's two calls take the send-only token (RV-S1); only a text that
  begins with `VERIFY`, one space and the 8-character code, at most 500 characters, is read, and only that code is
  looked up (RV-S2); the five-minute watch wakes a receiver late by 1.5 check-ins (one never heard from at most three times) and its
  answer counts as one (RV-S3); a number another receiver has, written either way, is refused `receiver_number_taken`,
  and a save that loses a race on the unique indexes `receiver_changed_meanwhile`; the admin inbox names a receiver by
  its last four digits;
  the wake-up stays a high-priority data message with nothing in it (RV-S4; accepted by the owner, 11 December 2026,
  see below); `received_at` is read as
  `2026-12-05T06:10:00Z`, put on the site's time zone (RV-S5; it used to fail on a time with a zone); an SMS of ours on
  the other SIM of a dual-SIM receiver counts as on that receiver, since the proof is the sender's number as signed by
  the receiver's own device key (RV-S6).
- **Why:** the MD wants every admin action on the phone; a full number on a phone list is more than the admin needs;
  a locked receiver phone could neither hand messages over nor check in, and Android holds a sleeping phone's own
  timer back, so receivers looked silent; a word anywhere in a text let the phone hand over the person's other
  messages, and the server read codes from anywhere in them.
- **The wake-up's priority (owner, 11 December 2026, "yes" on #225):** `receiver_wake` goes at high priority with
  nothing in it, an exception to the owner's P158 rule that a message that shows nothing goes at normal priority; the
  same decision as P214's `send_wake` (see the next entry).
- **The one verify under the token (the MD, 10 December 2026, option A; see the entry above):** `number_check_receive`
  marks a number check Matched, so it is a verify; it is allowed under the send-only token only because every hand-over
  must carry the receiver phone's own device-key signature. A copied send-only token alone can no longer mark a check
  Matched.
- **Not weakened:** the token reaches only these two calls, which still need the admin's designation and the key
  phone; add and remove follow the admin's other
  phone changes (`person_block`, `tablet_allow`: the key-phone approval rule, the admin role, a reason).
- **Where:** `docs/sop/number-check-receiver-phone.md` (adding from the phone), `docs/guides/device-and-presence.md`
  (the admin's phone, the send-only token). Code: `phone_app/number_check.py` (`receiver_listing`, `receiver_add`,
  `receiver_remove`, `receive_from_phone`, `_when`, `wake`, `watch`, `check_receiver`), `number_check_rules.py`
  (`leading_code`, `has_word`), `phone_app/api.py`, `custom_hr/send_token.py` (`CALLS`), `contract.py`,
  `custom_hr/API.md`, `phone_app/README.md`; tests `tests/test_number_check.py`, `tests/test_send_token.py`.
  AI-assisted by Claude Code.
- **Not checked:** on a bench (unit tests only); that the proxy passes the send-only header for the two receiver
  calls (as for the others) is checked on the test site.

### Resends and sleeping phones: the first capture time, "will never go", a wake-up to send (P214: OUT-2, TM-W1, BG-S9 on #225, 10 December 2026)

- **Decision (the developer's items, the MD's yes on each, for the owner's review):** every online own check-in that
  carries `device_captured_at` (a resend after a lost answer, or a first send) keeps that time, with `clock_offset_s`
  (which is not signed), but only inside the window its server cue proves: never before the cue was given, never
  earlier than arrival minus `check_in_cue_seconds`, never later than arrival (OUT-2; `presence.cue_issued_at`,
  `service._cue_window`, `domain.kept_online_time`). `marks_final: true` goes beside `phone_not_attested` only when the
  hardware check's verdict is one no phone can turn around (`device_unlocked`, `boot_state`, `root_of_trust_missing`, `security_level`, `revoked`; `face_phone.FINAL_CODES`), at
  registration and for a phone refused for one of them since (TM-W1); a removal HR can lift (`phone_revoked`), a role
  that can come back (`face_part_not_granted`), a key that cannot receive face data and every other verdict stay
  without it. A key phone with a live send-only token that has not been heard for
  `send_wake_after_minutes` (admin setting, default 30, 15 to 240; owner review, 11 December 2026) gets one phone data message `send_wake` per silence, high priority, kept a day by Google, with nothing in it
  but its kind (BG-S9; `send_token.wake_job`, every 15 minutes); a wake-up Google took for none of the person's phones
  is tried again at the next run. High priority for a message that shows nothing is an exception to the owner's P158
  rule (such a message goes at normal priority), accepted by the owner on 11 December 2026.
- **The wake-up's priority (owner, 11 December 2026, "yes" on #225):** `send_wake` goes at high priority with nothing
  in it, once per silence, an exception to the owner's P158 rule that a message that shows nothing goes at normal
  priority; the same decision covers P213's `receiver_wake` (see the entry above).
- **Why:** a lost answer should not move a check-in's time; a supervisor whose marks can never go should be told at
  once, not after days; Android holds a sleeping phone's own sending back for a long time.
- **Not weakened:** the cue is still judged at arrival (a resend past its window is still `cue_expired`), so the kept
  time can move a check-in at most `check_in_cue_seconds` back and never before the cue was given; within that window
  the phone chooses the time (`clock_offset_s` is not signed); `marks_final` only adds a field to refusals that
  already happen; `send_wake` carries no name, amount, place or count, and reaches only
  people whose key phone holds a live token.
- **Moved out:** BG-S11 (a late save with only the late signature) moved to the S10 design (P217).
- **Where:** `docs/guides/field-attendance.md` (the check-in's time, marks that can never go),
  `docs/guides/device-and-presence.md` (the wake-up to send). One new admin setting, `send_wake_after_minutes` (the day Google keeps it stays fixed in
  code) and no new manual step. Code: `custom_hr/domain.py` (`kept_online_time`, `corrected_time`, `capture_time`),
  `custom_hr/service.py` (`moment`, `_online_device_time`, `_cue_window`, `self_capture`, `wfh_check_in`),
  `custom_hr/presence.py` (`cue_issued_at`), `custom_hr/face_phone.py` (`FINAL_CODES`, `_final_if`), `custom_hr/send_token.py` (`wake_job`), `presence_hooks.py`,
  `mobile_push/rules.py` (`SEND_WAKE`, `TTL`), `contract.py`, `custom_hr/API.md`, `custom_hr/README.md`,
  `mobile_push/README.md`; tests `tests/test_own_check_in.py`, `tests/test_custom_hr.py`,
  `tests/test_custom_hr_pm_everywhere.py`, `tests/test_send_token.py`. AI-assisted by Claude Code.
- **Not checked:** on a bench (unit tests only); whether Android lowers the app for a high-priority message that
  shows nothing (as `receiver_wake` already is) is seen on real phones.

### Zones per site, and walk invitations sent from the phone (P215, S8; GZ and NP-5 on #225, 10 December 2026)

- **Decision (the MD, 10 December 2026, for the owner's review):** a Field Site may have several zones, kilometres
  apart (a plant, a camp, two tunnel portals), each a walked polygon or a circle (centre and radius). A check-in or
  team mark inside any approved zone is inside; the site's walked boundary (P177) counts as one approved zone, so
  sites with one boundary keep working, and a site with neither keeps its point and radius. Admin settings per site
  (Field Site, changed from the phone with `site_zones.zone_settings`): `zone_approver` (`project_manager`, the
  default, or `admin`; the admin may always decide), `outside_zones` (`review`: a check-in or team mark outside every
  zone is kept, marked `outside_zones`, never approved by itself or in a batch, and sent to the site's approvers;
  `refuse`: `outside_fence` as before) and `zone_max_distance_km` (default 30, 1 to 200: how far a new zone's centre
  may lie from the site's point, `zone_too_far`).
- **Existing sites unchanged, new sites review, the owner to confirm:** a site saved before P215 has no
  `outside_zones` and keeps refusing (`refuse`; the field has no column default, so a migrate changes no row); a site
  created after it starts at `review` (the MD's recommendation "saved for review" in question 11); the admin switches
  an existing site to `review` per site.
- **Why:** one fence per site could not cover a site spread over kilometres; who approves an outline and how strict
  the fence is differ per site, so they are settings, not code.
- **Key-phone rule (owner review on #319, 11 December 2026, P172):** `decide_zone`, `retire_zone` and `zone_settings`
  pass `presence.guard(APPROVE)`, need the key phone (`phone_only`) and a reason of 5 to 1,000 characters
  (`reason_needed`), as the receiver changes of #318, and are recorded in the Activity Log (subject `site-zone`). A
  proposal is approved at once only when its proposer may decide it and it meets the same rule; otherwise it waits as
  `Proposed`, so proposing from a computer still works.
- **The developer's choices where the MD's rules left one open:** a zone proposed by someone who may approve it is
  approved at once and the admins are told (an Inbox notice); anyone else's waits for the site's zone approver (an
  Inbox decision); neither notice carries a name or a number; for `admin` the approvers are the enabled System Users
  holding System Manager. The site's own boundary walk keeps its P177 rules (admin or invitation, the lock). A
  check-out outside every zone stays refused at both settings (the automatic check-out closes the day). A project
  manager's own check-in and check-out inside any approved zone is at the site. Team marks use the same zones and
  the same outside rule as one's own check-in (`service.team_fenced`; the mark travels on the face capture to the
  entry). A zone walk whose name was taken, or whose site filled up, while it was walked stays open for a new name
  (`zone_label_taken`, `zone_limit_reached`); nothing walked is lost. `invitations` and `people` are the admin's (who
  issues invitations), and `people` reads with the admin's own ERPNext permissions (`frappe.get_list`). Every
  refusal has a code (`not_allowed` with 403 for permissions, `zone_unknown`, `site_unknown`). At most 20 zones per
  site (`max_zones`, 1 to 100); zones are retired, never deleted.
  A person has at most one open invitation per site: `issue_token` refuses a second one `token_already_open`
  (under the site's row lock, with the open one's name and expiry, never its token), so a resend after a lost
  answer makes no duplicate (app review, 11 December 2026). `people` rows carry the employee's `department` so
  people of the same name are told apart; no contact details.
- **For the owner (left as they are):** `Field Site Zone` is readable by every approver (Field Attendance Approver),
  as `Field Site Boundary` is; at a site with a walked boundary, team marks are now judged by that polygon (before
  P215 they used the point and radius only).
- **Where:** `custom_hr/site_zones.py`, `site_boundary.py` (`circle`, `inside_any`, `max_zones`), `domain.py`
  (`validate_location` with `zones`, `own_location_zoned`, `team_location`, `outside_setting`,
  `approver_own_location` with `zones`), `service.py` (`own_fenced`, `team_fenced`, `capture`, `copy_evidence`,
  `approve_without_review`, `review_many`, `self_checkout`), `api.py` (`approvals`, `entry`), `guards.py`
  (`FieldSiteBase`), `face_queue.py` (`add`, `EVIDENCE`), `face_sync.py`, `site_boundary_service.py` (`start` and
  `close` with `zone`, `_close_zone`, `fence_args`), the new doctype `Field Site Zone`, new fields on Field Site,
  Field Attendance Entry and Field Face Capture (`outside_zones`) and the walk session (`zone_label`), `contract.py`,
  `custom_hr/API.md` "Site zones", the module README, `docs/guides/site-boundary.md`, `docs/sop/site-boundary.md`;
  tests `tests/test_site_zones.py`, `tests/test_custom_hr_roles_and_moves.py`, `tests/test_custom_hr_exception.py`,
  `tests/test_custom_hr_pm_everywhere.py`, `tests/test_native_bootstrap.py`. AI-assisted by Claude Code.
- **Not checked:** on a bench (unit tests only); the new doctype and fields need a migrate. Role words are worked
  out here until S4 (P211) brings the shared `service.role_word`.

### A lost renewal answer is retried by itself; any other reuse of a renewal token ends that sign-in; the admin's request trace (P216, RT-1 and TR-1 on #225, 10 and 11 December 2026)

- **Why:** the phone renews its sign-in in the background; when the answer is lost (no signal in the middle of it),
  the phone holds only the old renewal token and had to sign in again through the browser. Reading Frappe 16.63.1
  (`frappe/oauth.py`) showed more: a renewal never revokes the old pair (`save_bearer_token` adds a new one;
  `validate_refresh_token` only asks for status Active), so every renewal token stayed usable until the sign-in's
  maximum age, and a copied one could renew in parallel with the phone unseen. For TR-1, the request log (App Request)
  keeps only the writes that succeeded, with their whole answer, so it cannot say what a refused or a read call got.
- **Decision (owner, questions 18 and 22 on #225; "both" for the trace; the MD's rule "automatic, no human retry"):**
  - RT-1, our app only (`portal/mobile.guard_refresh` before the token endpoint, after the maximum age check, and
    `token_created` after Frappe's insert; no Frappe file changed): a renewal token is used once. Sent again, it gives
    a fresh pair and the pair the lost answer carried is revoked (`refresh_grace`), as long as that pair was never
    used (neither its access token nor its renewal token) and within its access token's lifetime. In a tunnel every
    lost answer is retried this way. Any other reuse (after the newer pair was used, after that lifetime, or of a
    pair revoked this way) revokes every pair of that native sign-in (the same browser sign-in and app client),
    committed before the refusal, and answers 401 `refresh_reused`; the message does not blame the person. An ended
    sign-in (sign-out, disabled account, ended sessions, a phone whose tokens were revoked) answers `sign_in_ended`,
    revoked too, never a grace. An app client left out of the configuration answers `client_revoked` and nothing is
    revoked, so a configuration mistake does not sign out every phone; only a deleted OAuth Client record ends its
    sign-ins (Frappe's OAuth Client has no "disabled" field). Racing renewals never leave two live pairs: a renewal
    that counted as the first use fails at its insert when a grace was given meanwhile, and a grace's insert revokes
    every other pair the same old token gave. The patch `mobile_push.patches.native_sign_in_chains` closes the
    renewal tokens issued before the rule: each native sign-in keeps its newest pair, every older one is revoked and
    never renewable.
  - The first version's setting `refresh_grace_seconds` (30 seconds) is dropped: with the window tied to the access
    token's lifetime, a floor of at most 120 seconds would never apply, and a short window ends sign-ins in tunnels.
  - TR-1: a small log, App Request Trace (time, person, device kind, call name, outcome code, HTTP status, request
    ID, app version; no values, places, record names or tokens), written after each phone app request
    (`portal/trace.py`, `after_request`, after rolling the request's own transaction back so only the row is
    committed) and kept `trace_keep_days` (default 14, 1 to 30; swept daily). Read by the admin on the key phone
    (`admin_request_trace`, last 50 by default, at most 200, for one person or that person's phone sign-ins,
    optionally one device kind) and by a System Manager in the Desk (Script Report "App Request Trace", same columns
    and filters). Others are refused `not_allowed` (and `phone_only` on the phone).
- **Stricter choices taken (not in the question):** an ended sign-in's refused renewal revokes that whole sign-in
  (before, Frappe only refused); a pair revoked by a grace or with its sign-in is refused at every call even if
  Frappe's revocation were lost; the gateway's own check (`check_access`) is traced only when it refused; the role
  word shown is the role-based one only (Admin, HR Head, HR Exec); a phone's rows are its person's phone sign-ins
  (the rows do not name one phone).
- **Left for the owner (not changed):** the old pair's access token stays Active after a renewal until it expires
  (Frappe's behaviour; the phone switches to the new one); a server clock set backwards can stretch or shorten the
  grace window (it counts from the registry's first-use time).
- **Phone calls with a pair the grace revoked (recheck):** the gate (`checked_token`) reads the registry row before
  Frappe's status; a pair marked never renewable that is used again ends the whole native sign-in at once
  (committed, 401 `refresh_reused`), so a copy that won a grace dies at the phone's next call of any kind. The check
  comes before the gate's "signed in" check and is keyed on the token string only: in Frappe 16.63.1
  (`frappe/auth.py` `validate_auth`) `validate_oauth` signs the user in only when `validate_bearer_token` accepts the
  token (not expired, not Revoked, user enabled), then the auth hooks run, then a bearer request still Guest is
  refused; so a Revoked pair reaches our hook as a Guest.
- **Racing renewals (recheck):** the first-use check and its insert run under one `BEGIN IMMEDIATE` registry
  transaction (and the grace's check and mark too); the losing renewal answers `refresh_raced`, which the app
  ignores when its other request holds the new pair.
- **Limits:** the one-off patch can sign out two kinds of phones, neither a copy: (a) one whose renewal answer was
  lost during the migrate (it holds an older pair, which the patch closes); (b) two installs authorized from the same
  browser sign-in on the same device kind (only the newest pair is kept). The release record says so
  ([sign-in check after a deploy](sop/sign-in-check-after-deploy.md) step 7). If Frappe fails after the guard
  claimed the first use, the phone's retry still gets the grace.
- **Where:** `portal/mobile.py` (`guard_refresh`, `token_created`, `revoke_sign_in`, `mark_used`), `portal/trace.py`,
  `portal/hooks.py`, `mobile_push/doctype/app_request_trace`, `mobile_push/report/app_request_trace`,
  `mobile_push/doctype/native_sign_in_settings`, `mobile_push/patches/` (`sign_in_defaults`,
  `native_sign_in_chains`), `custom_hr/admin_tools.py` (`request_trace`), `custom_hr/api.py` (`admin_request_trace`;
  contract renewed); `custom_hr/API.md`, `portal/README.md`, `mobile_push/README.md`, guides
  `docs/guides/sign-in.md`, `docs/guides/device-and-presence.md`, SOP `docs/sop/device-and-session-review.md`; tests
  `tests/portal/test_mobile.py` (`RenewalGrace`), `tests/portal/test_request_trace.py`,
  `tests/test_admin_phone_tools.py`. AI-assisted by Claude Code.

### Test accounts on `example.net`, a domain Frappe 16.63.1 accepts (P220, on #225)

- **Decision (owner, 11 December 2026, on #225):** the made-up accounts of the face test stand-in and the load test use
  `@attendance-qa.example.net` (`face_phone.QA_DOMAIN`; `load_test` makes `fake-load-supervisorNN@` there), and the
  rollback-only integration checks make their synthetic users on `@example.net`. Before: `.invalid` addresses.
- **Why:** Frappe 16.63.1's `User.validate_email_domain` refuses a new User whose address ends in `.invalid` unless
  `frappe.in_test` (it is skipped only in Frappe's own tests), so no stand-in or load account could be made on a
  site; Frappe's address pattern (`EMAIL_MATCH_PATTERN`) accepts `example.net`. Not `example.com`: the runtime render
  (`tools/prepare_runtime.py`) replaces `example.com` with the deployment's domain, so an address there would become
  one under the real domain on a deployed site. `example.net` is reserved (RFC 2606) and the render leaves it alone.
- **Not weakened:** the stand-in still works only on a marked test copy (tier `test` and `cloud_test_copy`) and only
  for addresses ending in `@attendance-qa.example.net`; a production profile that sets it is refused as before.
  Accounts made earlier at the old `.invalid` domain (none can be made on 16.63.1, but an older Frappe could) are no
  longer made-up accounts: the stand-in ignores them, and the made-up workers there are not sent to a stand-in phone.
  `load_test.remove_keys` still closes load accounts left at the old domain (`fake-load-supervisorNN@`, key taken,
  account disabled), on a marked test copy only (the stand-in's own gate, `face_phone.test_copy`). Any other old
  account (the seed's) is removed by hand on the test site, if one exists.
- **Where:** `custom_hr/face_phone.py` (`QA_DOMAIN`), `custom_hr/load_test.py`, `custom_hr/integration_tests.py`,
  `custom_hr/face_queue_integration_tests.py`, `custom_hr/README.md`, `docs/sop/load-test.md`; tests (the render
  check runs `tools/render_runtime.render` with both example profiles)
  `tests/test_test_account_domain.py`, `tests/test_custom_hr_load_and_payslips.py`. The private seed tool makes its
  accounts at the new domain too.

### A disabled account answers 401 with the code `account_disabled` (P172, DA-1 on #225)

- **Decision (owner, 7 December 2026: "yes, add the account_disabled code"):** when a disabled user calls a function of the
  attendance module that needs a signed-in person (`bootstrap` among them), the 401 "Please sign in again." carries the
  code `account_disabled`. Not being signed in stays a 401 without a code.
- **Why:** the phone app must wipe the faces it holds when an account is deactivated, but a 401 also means a bad or expired
  token, and wiping on that would remove a person's data for no reason. The developer asked for a code the server gives only
  for a deactivation (DA-1). Before this, a disabled account and a bad token looked alike, and a person who left (status
  Left) with an enabled account got the same 403 `no_access` as someone who never had access; that is unchanged.
- **Where:** `custom_hr/access.py` (`require_user`), `custom_hr/API.md` (the status table and the code list),
  `docs/guides/phone-app.md` (codes the app handles); test `tests/test_custom_hr_account_disabled.py`.
- **Not decided:** the same code in other modules' own sign-in checks (push, notifications, team tasks); a code for a
  person whose employment ended while the account stays enabled.
- **Not checked:** advisories (no new dependency or software); whether Frappe's own token check or the proxy refuses a
  disabled user's token before the call reaches this code (not read), so the app may meet a 401 without the code there.

### Face attendance agreement, version 5: who holds a copy, who registers, hide and lock, re-registration (P172, P158, P159)

- **Decision (owner, 7 December 2026: "approve the wording"):** the agreement becomes **version 5, `2026-12-5`**. It carries the five sentences of the developer's #212 (the locked copy is also on the phones of those who register faces; HR or the admin register; the registration template is not replaced by the self-update photos; a wrong face is put right by re-registration; no removal by hand) and the P158 rule (a phone out of contact for some days hides and locks its copy, it does not wipe it; owner, 6 December 2026).
- **What it replaced:** version 4 (`2026-12-4`, 2 December 2026), which let a project manager, supervisor or engineer register and said the copy is wiped for days without contact. Version 4 applies until version 5 is released.
- **Effect:** `face.AGREEMENT_VERSION` moves to `2026-12-5`. The version is checked only when an acceptance is recorded at a registration or re-registration (`face_service.py`), so workers already registered are not blocked; they accept version 5 at their next registration or when HR asks. Translations (private companion) are updated separately.
- **Why separate from #212:** an approved agreement is not changed inside a feature pull request; its version number must change with its text.
- **Where:** `docs/sop/face-attendance-agreement.md` (the text and its notes); `docs/guides/device-and-presence.md` (the rule line); `custom_hr/face.py`, `custom_hr/API.md`, `public/custom_hr/face_trial.js` and the tests that pin the version.
### The Devices page refuses the built-in Administrator account for every change (P196)

- **Decision (owner, 7 December 2026: "go, both"):** a change on the Devices page (approve, remove, expire, one-time key) is refused in a web request when the signed-in user is the built-in `Administrator`.
- **Why:** the presence rule (key phone, check-in today) treats that account as the system's own work and skips it, so signing in as it bypassed the rule the owner set for these changes. Found when the page was switched on at the test site.
- **What it did not change:** reading the list; named admin accounts; the server's own console (no web request).
- **Decided (owner, 8 December 2026, option B; it was open on 7 December):** from a computer the key-phone check refuses every change, because the phone route ("Sent to your phone") needs a document and a device change has none. The Devices page stays read-only for changes from a browser for now; a named admin makes them on the key phone, in the app's own screens, when those are built (P196). Option A (a phone route for device changes, with a new phone screen to show and confirm one) and option C (a QR sign-in on the computer) were not chosen: A needs developer work through the phone-app release, and C is weaker than the owner's rule.
- **Where:** `docs/guides/private-network.md` (guide; no manual step); `private_network/api.py` (`_settings_for_a_change`), `private_network/README.md`, `tests/test_private_network.py`.

### A page's Python file is named with underscores: the Admin board and the Devices page did not load their code (P196)

- **Found (7 December 2026, on the test site):** the owner opened the Admin board and got a 500, "'counts' is undefined". Frappe
  looks for a page's Python file under the page's name with hyphens turned into underscores (`admin-board.html` needs
  `admin_board.py`). Ours were named `admin-board.py` and `private-network.py`, so Frappe never loaded them and rendered
  the pages with no context. Unit tests on a fake site could not see it. The Devices page had the same fault.
- **Decision (owner's report, "admin page is not working"):** the two files are renamed (`www/admin_board.py`,
  `www/private_network.py`; the HTML files and the addresses `/admin-board` and `/private-network` stay as they are), and a test
  fails when a page's Python file has a hyphen. Also: the gear of the Admin board is drawn as a plain outline, like the
  other icons in the top bar, instead of a grey tile (owner: "i was expecting the icon similar to the one showing on right
  side").
- **Where:** `erpnext_drive_integrations/www/admin_board.py`, `www/private_network.py`, `public/app-logos/admin.svg`,
  `modules.json`, the two module READMEs; guides `docs/guides/admin-board.md` and `docs/guides/private-network.md`; test `tests/test_admin_board.py` (two new tests).
- **Not decided:** `www/link-help.py` is older and has the same hyphen, so its title and no-cache setting are not applied; it
  is listed in the test as a known case. Whether to rename it is for the owner.
- **Not checked:** advisories (no new dependency or software); the pages on the test site after this change.

### The thin client on a Linux office PC: the same bundle, a partition only in free space (P195)

*Replaced in part on 10 December 2026 by the P218 entry at the end of this log: the bundle comes from the stick's
TC_INSTALL drive, and the menu finds the PC's Linux and other systems at each start instead of the line the script
wrote from the first boot entry. The rest stands.*

- **Owner (7 December 2026):** "in the uefi boot, pl add instructions for linux systems too".
- **Decision:**
  - The desktop bundle also carries `linux/install-thinclient.sh`, `linux/uninstall-thinclient.sh` and
    `linux/README.txt`. They mirror the Windows scripts: the bundle checked against `SHA256SUMS` (and `SHA256SUMS`
    against the published fingerprint with `--sums-sha256`), UEFI only, the staged record
    (`/var/lib/thinclient/install.json`: started, partition, efi, entry, done) written before the disk changes, the
    uninstall run at once when a step fails, the "Thin client" entry first with the old order after it, and a
    boot-time service in place of the Windows task. `--dry-run` shows every step and changes nothing.
  - `TC_DATA` is ext4 and made **only in unallocated space**; the script never shrinks, resizes or moves a partition.
    With no free space it stops and says how to make some (GParted from a live stick).
  - The menu's second entry starts the PC's own Linux (the loader of the first boot entry before the setup); Windows
    stays in the menu when the PC also has it.
  - A PC running Debian itself is refused: its `EFI/debian/grub.cfg` is where the signed grub reads our menu.
- **Why:**
  - Shrinking a mounted Linux file system from the running system is unsafe, and with LVM, LUKS or btrfs it is
    many different jobs. Free space made from a live stick is one plain step the person controls.
  - ext4 because every Linux PC can make it, the signed grub reads it and the thin client mounts it as it finds it.
  - The uninstall removes only what the record names: the recorded entry if it points at our loader, the recorded
    partition number at the recorded start sector if its label is `TC_DATA` or empty.
- **Where:** `integrations/thinclient/linux/`, one copy line in `build_desktop.sh`; SOP `docs/sop/thin-client-image.md`
  ("Office desktop without a stick", part "A Linux PC"), guide `docs/guides/thin-clients.md`. Tests:
  `tests/test_thinclient_desktop.py`.
- **Tried:** the dry run on the test VM (Ubuntu, UEFI), with no free space and with free space simulated; nothing
  changed there. **Not tried for real** on a Linux PC or a virtual one. AI-assisted by Claude Code.
- **Not checked:** advisories (no new dependency: `sgdisk`, `efibootmgr` and `e2fsprogs` are the PC's own tools).

### An Admin board (a gear) as the administrator's first page, read only (P196)

- **Decision (owner, 7 December 2026: "go for both", and "all" of the Devices actions kept on the Devices page):** an
  Admin application, with a gear, in the Desk menu for administrators of the alert inbox. It shows open alerts by
  severity, the newest open alerts, which sources report to the inbox and whether each is all passing, the private
  network's device totals, and the admin tool links. It is read only.
- **Why:** an administrator should not go from place to place to see whether anything needs doing. The alert inbox
  already collects the checks, so the board builds on it and measures nothing itself: a backup job, the drift check or
  a monitoring check appears once it reports there. Changes stay on the page that owns them, with the strong sign-in
  that page already applies (Devices, an HR approval's presence rule).
- **Where:** `erpnext_drive_integrations/admin_board/`, `www/admin_board.py`, `www/admin-board.html`, `public/app-logos/admin.svg`, the
  entry in `www/place_holder.py`; guide `docs/guides/admin-board.md`; test `tests/test_admin_board.py`.
- **Not decided:** rows for backups and the drift report that do not yet report to the inbox (each is wired to the
  inbox first); a board for people without the admin role.
- **Not checked:** advisories (no new dependency, no new software); the page on a real site with a real alert inbox
  and a real control server (checked here on a fake site only).

### Thin clients: network boot retired; built and tried out, replaced by the USB stick and the UEFI desktop option (P166)

- **Owner (7 December 2026):** "you can remove but let the record show that we built an image and tried it out. and
  we thought usb key and uefi are better ways of booting into thinclient and also not dependent on a boot server".
- **What was built and tried:** the first design (2 December) was a diskless PC started from the office network: a
  proxy-DHCP and TFTP service (dnsmasq, proxy mode only) answered with iPXE, and an nginx served the Debian system
  image, which live-boot fetched into memory. An image was built and booted in a virtual office network on the test
  VM (legacy BIOS and UEFI; the kiosk, the printers and the browser worked; 332 MB system image, kiosk about 40 to
  50 s after power-on), and a boot service ran for a few days on the phone system's server. The first office PC
  loaded the image over the network and then showed no screen (a missing driver dependency, fixed on 2 December and
  tried in the virtual machine; not checked again on that PC before network boot was retired).
- **Decision:** network boot is retired. The USB stick (6 December) and the UEFI desktop option (P195) replace it.
  Why: they start a PC with Secure Boot on (Debian's iPXE was not signed for Secure Boot), need no boot server, no
  router setting and no office network, keep working when the office network or the boot server is down, and one
  image serves every route. The cost: a stick or a one-time install per PC instead of nothing to touch.
- **What was removed:** from the module, the boot-server install and removal scripts, the iPXE, dnsmasq and nginx
  templates, the network-boot virtual test, the boot-server files in the build output and the `boot.*` profile keys
  (an old profile that still carries them is accepted and they are ignored); the iPXE and dnsmasq entries stay in the
  open-source list as retired. The boot service on the phone system's server was removed on the same day (a rollback
  copy is kept there, root-only). The decision entries below about network boot stay as the history.
- **Replaced:** the entries "Thin clients boot from a boot server on each branch's router (P48, P166)" and the first
  image's boot-server parts, as far as they describe the way a PC starts. The image itself (Debian 13, live-boot, cage
  and Chromium) is unchanged.
- **Where (SOP, guide):** `integrations/thinclient/README.md` ("History: network boot"), `docs/guides/thin-clients.md`
  (section 4), `docs/sop/thin-client-image.md`; tests `tests/test_thinclient.py` (no network-boot file is rendered, an
  old profile still passes). AI-assisted by Claude Code.

### Production thin clients fetch their signed settings from the private network's server (P194)

- **Decision (owner, 7 December 2026: "go with your recommendations"):** the production settings-signing key is made
  on the production host, root-only, with a copy in the owner's password manager. Production thin clients fetch the
  signed settings file from the private network's server's own public name, under `/thinclient/settings/` only,
  served by a small read-only nginx next to Headscale.
- **Why:** the office boot server answers only inside the office, and desktops and sticks elsewhere need the same
  file. The server's name is already public, with its own certificate. A path for the file only keeps everything
  else on that name for Headscale. The key on the host signs without a person, and the owner's copy is the way back.
- **Where:** `integrations/headscale/settings.compose.yml`, `settings-nginx.conf`, `render.py` (`settings_port`),
  `deployment/config/proxy/cloud-headscale.yaml` (PROXY-8); SOP `docs/sop/thin-client-image.md` ("Production");
  guide `docs/guides/private-network.md` step 8; tests in `tests/test_headscale_module.py`. AI-assisted by Claude Code.

### The thin client on an office desktop without a stick: one partition taken from C: (P195)

- **Owner (7 December 2026):** "give me uefi stub and a script and instructions to set it up on office desktops, i
  want to do it right away".
- **Decision:**
  - A PowerShell script, run as administrator on the Windows desktop, takes 2 GB from the end of C: for one FAT32
    partition `TC_DATA`, which holds the system and the node's vault file. It puts Debian's Microsoft-signed shim and
    signed grub on the EFI partition, adds a firmware boot entry first, and offers Windows in the menu.
  - A clean uninstall script removes it all.
  - No key goes on a desktop: its first join is approved by an administrator with the code it shows.
- **Why one partition:**
  - The system file (about 470 MB) does not fit the EFI partition.
  - A folder on C: cannot be read when C: is BitLocker-encrypted.
  - Windows cannot name GPT partitions, so the vault is a file on `TC_DATA`, not a partition.
  - When the TPM will not take a seal (Windows may own it), the vault binds to the hardware fingerprint.
- **Risks handled:**
  - BitLocker is suspended for one restart.
  - Secure Boot stays on: the signed shim.
  - A scheduled task restores the boot order after a Windows update.
- **Where:** `integrations/thinclient/build_desktop.sh`, `desktop_in_container.sh`, `templates/desktop-grub.cfg`,
  `windows/`; the vault-file fallback in `thinclient-tailnet`; SOP `docs/sop/thin-client-image.md` ("Office desktop without
  a stick"), guide `docs/guides/thin-clients.md`. Tests:
  `tests/test_thinclient_desktop.py`. **Not tried on a real desktop or in a virtual PC yet** (owner: "skip the test
  image"). AI-assisted by Claude Code.
- **Replaced in part on 10 December 2026** by "Thin client: the stick is the one download and installs on any PC (P218)"
  (at the end of this log): the bundle is no longer a separate download (`desktop_in_container.sh` is gone; it is on every
  stick's TC_INSTALL drive), and the menu finds Windows and other systems at each start instead of one fixed Windows
  line. The rest of this entry stands.

### Thin clients: support only with the person's consent, and settings from a signed file (P194)

- **Owner (7 December 2026):** "go for both", and "it seems one image is already built, pl change it with the changes
  we agreed now".
- **Decision 1, replacing "VNC with no password and the tag as the only gate" (6 December):** a support session starts
  only after the person at the thin client accepts it on screen; a banner with "End now" shows while it runs; declined
  or unanswered is refused; every request and answer is logged (who, device, time, answer). No VNC password. The tag and
  the private network stay the outer gates. wayvnc has no prompt of its own, so a small gate holds the port, asks
  through our own browser extension (the only one the policy allows, reached through native messaging only, buttons
  counting only for a real click), then joins the connection to wayvnc on a private socket.
- **Decision 2:** the image holds no operational values. It carries only the settings file's address and the public key
  that signs it; the Desk, hosts, printers, control server, consent rules and update address come from a signed file
  fetched at every start and every few minutes, applied only with a good signature, the last good copy kept, an older
  serial never applied over a newer one. Every setting has a default and a range checked in code, in one module used
  both in the image and when signing. The per-device network key is never in the file or the image.
- **Why:** the person is the lock and it protects their privacy, and a password in an image is copied everywhere; a
  wrong address in an image needs a rebuild and a redeploy, a wrong address in a file needs one signed file, and the
  last good copy keeps a branch working when the file is wrong or missing.
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-vnc-gate`, `thinclient-vnc`,
  `thinclient-consent-host`, `rootfs/usr/share/thinclient/consent-extension/`, `rootfs/usr/local/lib/thinclient/tcsettings.py`,
  `rootfs/usr/local/sbin/thinclient-settings`, `sign_settings.py`, `thinclient.py`; guide `docs/guides/thin-clients.md`;
  SOP `docs/sop/thin-client-image.md` ("The signed settings file", "Support with the person's consent"). Tests:
  `tests/test_thinclient_consent.py`, `tests/test_thinclient_settings.py`. AI-assisted by Claude Code.

### A stick's node state is sealed to its PC; a moved or expired stick is released by an administrator (P194)

- **Owner (7 December 2026):** "because the stick isn't encrypted = why not do it now?"; then: a stick moved to
  another PC is not rejected and needs no fresh key: an administrator releases it with a command (an admin screen
  later, P196); the same for a node whose time ran out.
- **Decision:**
  - The stick's partition `TC_VAULT` is a LUKS2 vault made at the first start and sealed to that PC's TPM 2.0 (PCR 7);
    the random key it was made with is dropped. The node's state is kept only there. A stolen stick or a copy opens
    nowhere else.
  - In another PC (the vault does not open) the stick makes a new vault for that PC and joins without a key; the kiosk
    shows the code, and `integrations/headscale/approve-thinclient.sh CODE` registers it as `tag:thinclient`.
  - Thin-client nodes expire after `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (30 by default, 1 to 365): Headscale gives a node
    joined with a key no expiry, so an hourly job on the control server sets one. **Once the 30 days pass, the stick goes
    to the administrator's approval (the code on screen, one command), with no new key on the stick: the same path as
    a moved stick** (owner, 7 December 2026).
  - **A PC without a TPM 2.0 binds the vault to its hardware fingerprint** (owner, 7 December 2026: some office PCs
    have no TPM, and an approval at every start is not acceptable): SHA-256 over the labelled, normalised DMI product
    UUID, board serial, CPU identifier, first internal disk serial and first wired card's permanent address, in that
    order; **RAM is excluded** (an upgrade would lock the PC out); placeholder values are left out; the LUKS2 key is
    derived with HKDF-SHA256 from it and a random salt on the stick. A TPM when present, otherwise the fingerprint.
    Fewer than two strong IDs: the PC still binds and is flagged `-weak` for the administrator. A change (another PC,
    a repaired board or disk) takes the same approval path.
- **Replaces:** "a stick's node keeps its state on the stick's data partition" (the entry below), for sticks built
  from this change on.
- **Why:** a stick that keeps a working node identity in plain form gives anyone who takes it, or copies it, a place
  on the private network until an administrator notices. Sealing it to the PC and expiring it closes both.
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-tailnet`, `build_stick.sh`, the launcher
  template; `integrations/headscale/approve-thinclient.sh`, `expire_thinclients.py`, `systemd/`;
  `docs/sop/thin-client-image.md` (steps 6 to 10), `docs/guides/thin-clients.md`. Tests:
  `tests/test_thinclient_tailnet.py` (`Vault`), `tests/test_headscale_expiry.py`. AI-assisted by Claude Code.

### Thin clients join the private network and carry a support screen, in every image (P194)

- **Owner (6 and 7 December 2026):** the image joins the private network (Headscale, P29) as a tagged machine, and
  an administrator can reach a thin client's screen for support; "i decided against switchable": the client and the
  screen server are in every image, for every route (boot server, USB stick, UEFI), with no switch and no variants.
- **Decision:**
  - Tailscale's static build, pinned by version and the publisher's SHA-256, and `wayvnc` (Debian) are in every
    image. They start only when the profile sets `tailnet.login_server`.
  - A node joins once with a single-use key tagged `tag:thinclient`, which the stick carries until its first start.
  - **A stick's node keeps its state** on the stick's data partition, so it is not ephemeral. Why: a stick restarts
    every day; an ephemeral node would need a new key at every start, and the key would then have to stay on the stick
    (a reusable key on a stick anyone can copy). With kept state, the key is spent once and removed. The cost: a lost
    stick's node stays known until an administrator removes it (the leaver/lost-device steps).
  - VNC listens only on the private-network address, and a firewall rule drops its port on every other interface.
    **No VNC password:** the gate is the private network's policy (only `tag:admin` reaches `tag:thinclient`). A thin
    client holds no data and no saved sign-in.
- **Not built yet:** key delivery for network boot (no data partition; the node keeps its state in memory and needs
  a key at every start), the admin desk's device list (P196).
- **Where (SOP, guide):** `integrations/thinclient/README.md` ("The private network and the support screen"),
  `docs/guides/thin-clients.md`, `docs/sop/thin-client-image.md` (making a stick with a key); tests
  `tests/test_thinclient_tailnet.py`. AI-assisted by Claude Code.

## 2026-12-06

### The send-only token, narrowed: offline check-out, own task steps only, a signature per late save (BG-S1, BG-S4, BG-S6 on #225)

- **Decision (owner, 6 December 2026: "ok" to the developer's review of the send-only token's contract):**
  (1) **BG-S1:** the offline own check-out is sent with the token, exactly like the offline own check-in
  (`self_check_out` with `offline: true` only; an online check-out needs the unlocked app's session).
  (2) **BG-S4:** with the token, task `act` takes only `start`, `wait` and `done` on a task the person is responsible
  for; `confirm`, `reopen`, `cancel`, `assign`, `move_due` and any action added later answer `send_only`. Task `add`
  stays, but only for a task for the person themselves: giving a task to someone else, leaving it unassigned for a
  department and making it from a chat message are a manager's or a supervisor's acts (the rules' `check_new`), so
  they wait for the unlocked app (`send_only`).
  (3) **BG-S6:** every late save sent with the token (`self_correct`, `self_check_out`, task `add` and `act`) carries
  the phone key's signature made when it was saved (`late_signed`, `late_signature`), over everything it sends (the
  photo as its SHA-256), the person, its `request_id` and its time (`made_at`; for a check-out `device_captured_at`),
  with a prefix per call (`unformat-late-self-correct-v1`, `unformat-late-self-check-out-v1`,
  `unformat-late-task-add-v1`, `unformat-late-task-act-v1`), checked against the key the sign-in service holds, as the
  offline check-in's signature. Refusals: `signature_needed`, `signature_invalid`, `signature_mismatch`,
  `key_check_unavailable`. `phone_heartbeat` and `request_status` need none. Without the token nothing changes.
- **Recorded facts, no change:** **BG-S5** a request ID is the same request for the same person whichever credential
  sent it (the request log keeps the person, the call and the content, not the credential; the signature fields are
  not part of the content). **BG-S8** `same_network_check_minutes` is 15 by default, 15 to 30, so a background job
  every 15 minutes fits. `face_sync` captures are not signed by the person's key (they are tied to the attested face
  phone and re-checked on the server); left as they are.
- **Why:** the token is a bearer secret for up to `late_save_max_days`; copied out of a broken phone it could have made
  new corrections, check-outs and task steps. With a signature that needed the fingerprint when the entry was saved, it
  can only carry what the person really made, and a manager's or checker's act never goes without the unlocked app.
- **Contract:** the mobile contract fingerprint is renewed (additive for apps that do not use the token: only a request
  with `X-Unformat-Send-Token` must sign and is narrowed; no minimum app version raised).
- **Where (guide):** `docs/guides/device-and-presence.md` ("Sending while the phone is locked"); `custom_hr/send_token.py`,
  `custom_hr/presence_rules.py` (`LATE_KINDS`), `custom_hr/api.py`, `team_tasks/api.py`, `team_tasks/service.py`,
  `custom_hr/API.md`, `custom_hr/README.md`, `team_tasks/README.md`. AI-assisted by Claude Code.

### Sending what the phone already made while it is locked: a send-only token (BG-1b on #225)

- **Decision (owner, 6 December 2026, in their words):** "the offline submission is important and we dont need the
  user to do another signin to send what he already submitted. its how we want the app need to work. it can't wait
  for next release". The owner accepted the developer's proposal BG-1; the server's part (BG-1b) is a **send-only
  token**: the key phone's own app sign-in asks for it (`send_token_issue`); a request carrying it in the header
  `X-Unformat-Send-Token`, and no other sign-in, runs as the person only for the offline own check-in, `face_sync`,
  the late saves (`self_correct`, task `add` and `act`, never `confirm` or `reopen`), `phone_heartbeat`,
  `request_status` for those calls, and `send_token_revoke`; everything else, and every verify, approve and pay, is
  refused `send_only`. One live token per person; its life is `late_save_max_days` at most (no new setting); it ends
  at a new one, the app's revoke, the phone app's sign-out (checked at every use), a disabled user, a suspended key,
  the end of every session (suspension, away-today incident, the admin's block), the kill switch, a new phone key and
  expiry. Only digests are stored (DocType Phone Send Token); every issue and end is in the Activity Log
  (`send-token`). Replaces "entries go only when the app is next opened and unlocked".
- **Why:** field people finish entries without signal and lock the phone; asking for the fingerprint again to send
  what was already made and signed loses entries and time. The full session stays behind the fingerprint; a token
  that can only send, cannot read, and is tied to the phone's sign-in and key gives the owner's behaviour with the
  smallest exposure.
- **Accepted risk (owner, 6 December 2026, BG-1e):** someone holding the phone cannot read or change anything through
  the token, but entries already made on it can be sent without a new fingerprint: a stolen phone can only send what
  its owner already made, until sign-out, the kill switch or the admin's block ends the token.
- **Contract:** the mobile contract fingerprint is renewed (additive: the two new calls; `self_check_in` and
  `team_tasks.act` refuse `send_only` only under the new header; no minimum app version raised).
- **Where (guide):** `docs/guides/device-and-presence.md` ("Sending while the phone is locked"); SOP
  `docs/sop/block-a-person-now.md` (step 5: a lost phone's token); `custom_hr/send_token.py`, `custom_hr/API.md`,
  `custom_hr/README.md`. AI-assisted by Claude Code.

### Late saves from the phone: a write kept without signal is sent later, within an age limit (OUT-1 on #225, item 3)

- **Decision (owner, 6 December 2026: "go with recommendation 1 to 5", item 3):** the phone app may keep a write it
  could not send (no signal) and send it later. The write carries `made_at` (the phone's clock) and
  `clock_offset_s` (server minus phone, as the own check-in sends it); the server corrects the time, refuses one made
  longer ago than the new admin setting `late_save_max_days` (default 7, 1 to 30; `too_old_to_save`) or in the future
  beyond the two-minute tolerance (`time_future`), and keeps the corrected time beside the arrival time
  (`made_on_phone_at` on the request ID's `App Request` row). A write without `made_at` is made now, as before
  (additive; older apps keep working). Taken by `self_correct` and the team tasks' `add` and `act`. **Decisions
  (approve, reject, verify, pay, review, decide) stay online only** and are not late saves; a task's `confirm` and
  `reopen` are the checker's decisions and are refused when sent late (`online_only`). A resend whose first answer is
  kept gets that answer, whatever its age now. Leave from the phone (P145, Release 2) will use the same helper.
- **Why:** field people often work without signal; a write should not be lost because of it, and the time it was
  really made must stay visible beside its arrival. An age limit keeps a phone from backdating work indefinitely;
  decisions need the current state of the record, so they are made online only. A late correction's location is
  judged against the time it was made, not its arrival, or every late correction would be refused `location_old`.
- **The setting is an admin setting, not owner-only:** like `location_max_age_minutes` and `auto_check_out_hours`
  (the other time limits the server applies), it is an operational choice bounded by its range (at most 30 days, at
  least 1), not a security number such as the lock times or the face match line. The phone receives it in
  `bootstrap`'s `settings`, so it can tell the person before sending a save the server would refuse.
- **Contract:** the mobile contract fingerprint is renewed (additive: `made_at` and `clock_offset_s` on
  `self_correct`, `team_tasks.add` and `team_tasks.act`; no minimum app version raised).
- **Where (guide):** `docs/guides/field-attendance.md` (the rule and the code for own corrections) and
  `docs/guides/team-tasks-and-inbox.md` (tasks); `custom_hr/late_save.py`, `custom_hr/API.md` ("A late save"),
  `custom_hr/README.md` (the setting), `team_tasks/README.md`. AI-assisted by Claude Code.

### The phone is told why it wipes, and checks its update file (P158, P142; TM-S6, REL-7, RK-S4 on #225)

- **Decision (owner, 6 December 2026: "go with the recommendation"):** `phone_state` carries `wipe_reason`
  (`phone_removed` or `role_ended`); `bootstrap` carries `latest_app_sha256` beside `latest_app_version`; API.md lists
  `key_suspended` among `confirm_rekey`'s refusals (the code already refused it).
- **Why:** the developer's app shows the right sentence at a wipe, and checks the file its self-update downloaded.
  Both additive.
- **Where (guide):** `docs/guides/field-attendance.md`; `custom_hr/face_offline.py`, `custom_hr/app_start.py`,
  `custom_hr/API.md`. AI-assisted by Claude Code.

### The app's other connections, chat threads and project files in the app (P146, P181; CH3-ERP, CF-4, DR-1, DR-2, DR-4)

- **Decision (owner, 6 December 2026: "go with the recommendation"):**
  - **CH3-ERP:** the phone app trusts only the roots that issue our certificates (ISRG Root YR and X1; X2 and YE as
    backups) for the ERP host and the mail host too, through Android's `network_security.xml` `trust-anchors`, with
    the same rule as chat: a change of authority is announced and shipped in an app update first.
  - **CF-4:** each conversation is a thread in department rooms; one-to-one chats keep a plain timeline.
  - **DR-1:** `file_links` is switched on in the production batch after the test checks, with `drive` in the
    modules of the site roles.
  - **DR-2:** a person's own Drive files are not in Release 1; project files through the ERP only.
  - **DR-4:** the app relies on `details.sensitive` for "open inside the app only", as the minimum (a word match on
    name and folder, so it can miss a file).
- **Why:** the developer's questions on #225; one rule for every connection of the app; Release 1 kept to the
  project files the ERP already guards.
- **Where (guide):** `docs/guides/chat.md`, `docs/guides/files-and-links.md`. AI-assisted by Claude Code.

### The private network's control server is backed up, probed and drift-checked (P201)

- **Decision (owner, 7 December 2026: "go"):** before anything depends on the production control server, it gets what
  every stack has: its data volume in the nightly encrypted backup (a stop-and-copy group of a few seconds, because
  its image has no dump tool) and its database in the weekly restore drill (opened and checked for integrity); its
  health address in the outside probe (health and certificate expiry, alerts through the same path); and a stack of
  its own in the drift check, read from a `rendered-from.json` record the renderer writes. An SOP covers losing the
  volume.
- **Why:** the volume holds every enrolled device and key; losing it means enrolling every device again. It is public
  by design, so an outage or a failed certificate renewal must be seen.
- **Where:** `integrations/headscale/render.py`, `integrations/backup/restore_drill.py` (`sqlite_files`),
  `integrations/backup/*.example.json`, `deployment/drift-check.example.json`, `deployment/promotion-map.json` (stack
  `headscale`), `docs/sop/private-network-server-recovery.md`, `docs/guides/private-network.md`. Tests:
  `tests/test_headscale_module.py`, `tests/backup/test_backup.py`. AI-assisted by Claude Code.

### Production's private-network server at its own name, rebuilt from the repository (P29)

- **Decision (owner, 7 December 2026):** Headscale runs on production at its own public name, behind the proxy,
  listening only on the host's private-network address; administrators sign in through the sign-in service, and the
  group of administrators reaches every node. It was set up by hand at 09:07 IST on the owner's go; the owner then
  ruled that production must stay reproducible from the repository ("that rule shouldn't break"), so the
  configuration, the policy and the proxy route are now rendered from a private profile by
  `integrations/headscale/render.py`. Replaces the trial-only note "nothing here is deployed to production".
- **Why:** office desktops and phones must join from outside the office network, and every running setting must be
  rebuildable from main.
- **Where:** `integrations/headscale/render.py`, `config.yaml.template` (sign-in marker), `policy.hujson` (admins
  rule), `deployment/config/proxy/cloud-headscale.yaml`, `docs/guides/private-network.md` (production steps),
  register AUTHENTIK-17 and PROXY-8, `tests/test_headscale_module.py`. Made by hand: the DNS record, the sign-in
  provider, application and group, and the key file. AI-assisted by Claude Code.

### The private network's devices are managed from the Desk (P196)

- **Decision (owner, 7 December 2026: "build me that admin panel soon"):** a **Devices** application in the Desk, for
  administrators: the private network's devices, approve a waiting stick, remove a device, expire one now, make a
  one-time key. A stick moved to another PC, or whose 30 days on the network ran out, waits for an administrator's
  approval (owner, 7 December 2026); approving gives it `tag:thinclient` and a fresh expiry. Every action needs a
  typed confirmation and goes to the admin alert inbox with who and when; a one-time key is shown once and never
  stored.
- **Strong sign-in for every change (owner, 7 December 2026: "i do"):** approve, remove, expire and the one-time key
  are held to the same presence rule as an HR approval (P172): the sign-in key not suspended, the key phone, and a
  check-in today, checked after the role and before anything changes. Reading the list needs the role only. The rule
  covers all four changes because a one-time key or a removal would otherwise be a way around it. Tested in
  `tests/test_private_network.py` and `tests/test_presence_gates.py`.
- **Why:** the approvals and keys were server commands only; administrators need them without a terminal, and every
  administrator should see what another did.
- **Settings:** `cloud_private_network` in the site config: role (System Manager), allowed tags, key hours 1 to 24
  (default 1), thin-client expiry 1 to 365 days (default 30); the control server's address and API key are
  deployment settings (the key is a secret).
- **Where:** `erpnext_drive_integrations/private_network/` (README), `www/private-network.*`,
  `public/private_network/`, `docs/guides/private-network.md` section 7, `docs/sop/private-network-devices.md`,
  register HEADSCALE-1, `tests/test_private_network.py`. AI-assisted by Claude Code.

### India Compliance joins the December upgrade (P188)

- **Decision (owner, 6 December 2026: "do it", on adding it to #269):** India Compliance moves from v16.11.1 to
  v16.11.3 (`fe3a98e`) with the December ERP upgrade, so all five apps the Desk reports are tested and released
  together.
- **Why:** bug fixes only, no security advisory (checked 6 December 2026 on its releases and advisories page): 14-digit
  e-Waybill numbers accepted, the GST portal code checks the GSTIN's company, GST details on new stock entries,
  ERPNext declared as a dependency. One new database patch, run by `bench migrate`; no new Python package.
- **Where (SOP):** `docs/sop/upgrade-checklist.md` (re-check INDIA-COMPLIANCE-1 and -2 on the test site);
  `deployment/upstream-lock.json`, `docs/upstream-customizations.md`. AI-assisted by Claude Code.

### The check-in's location details are signed by the app now, compared by the server later (P172, CI-7 on #225)

- **Decision (owner, 6 December 2026: "go" to the recommendation):** the app adds `mock_location`,
  `gps_captured_at` and `clock_offset_s` to the document its key signs. The server ignores extra keys in `signed`
  today, so nothing breaks; a later contract version compares them with the values sent, announced on the project
  thread before it is deployed.
- **Why:** today only the encrypted connection protects them. Comparing them at once would refuse every check-in of
  an app build that does not sign them yet.
- **Also on this branch (6 December 2026, CI-2):** API.md now says the signature covers the **decoded** bytes of
  `signed` (the UTF-8 JSON), as the code always did; "the exact bytes" was read as the base64url text.
- **Where:** `docs/guides/device-and-presence.md` (guide; no manual step: what the app signs);
  `custom_hr/API.md` (the signed check-in and the boundary signature), `custom_hr/presence_rules.py` (unchanged).
  AI-assisted by Claude Code.

### The chat library in the app: the November release, the phone's trust store, device keys accepted (P73, CH1-CH4 on #225)

- **Decision (owner, 6 December 2026: "go" to the recommendations), for `matrix-rust-sdk` (Kotlin bindings) in the
  phone app:**
  - **Version:** the developer may adopt the November release (the 0.19.x line) now; the December one (0.20.0) is
    younger than their 14-day rule. All four advisories of the last year were fixed by 0.19.0. "0.20.0 or later" of
    27 November is replaced by "0.19.0 or later, moving up once a release is 14 days old".
  - **Size:** about 50 MB is accepted; the first builds are for 64-bit ARM phones only.
  - **Certificates:** the app trusts the phone's normal trust store for the chat server, without pinning our own
    certificate. **Risk accepted by the owner in writing (this entry):** a certificate wrongly issued for the chat
    host, or one the phone's user installed, could let someone read chat traffic. Rooms are not encrypted (the server
    forces it off) and sign-in goes through our sign-in service with PKCE.
  - **Device keys:** the library uploads its device keys although no room is encrypted; harmless, accepted.
- **Why:** the developer's check before adding the library (CH1-CH4); the MD accepted the library on that condition.
- **Where:** `docs/guides/chat.md` (guide; no manual step: the app's build). AI-assisted by Claude Code.

### No wipe after days without contact: the phone hides and locks (P158, N31(b) on #225)

- **Decision (owner, 6 December 2026: "go" to the recommendation; the MD's N31(b) of the same day):** a phone that
  has had no contact with the server for `days_without_contact_wipe` days **hides and locks** its face numbers,
  waiting photos and unsent work until it is in contact again; it does not wipe them for the days alone. A wipe
  happens when the server answers `wipe` (the role ended, the phone was removed), at sign-out, deactivation or a key
  erase.
- **What it replaced:** "the phone wipes its face data after `days_without_contact_wipe`" (the setting's text and
  API.md). The setting and the answer's `wipe_after_days` keep their names, so phones already in use still read
  them; only their meaning changes. The server's own use (offline captures older than that are refused) is unchanged.
- **Why:** a wipe for days alone loses unsent work of a team that is out of signal; hidden and locked keeps it safe.
- **Where:** `docs/guides/field-attendance.md` (guide; no manual step: the app's behaviour);
  `custom_hr/face_settings.py`, the record Field Face Settings, `custom_hr/API.md`, `custom_hr/README.md`.
  AI-assisted by Claude Code.

### Founding roles get their phone keys by the same one-time server step (P82)

- **Decision (owner, 6 December 2026: "go" to the recommendation):** the one-time server approval of the first admin
  (5 December) is extended to the first HR Head, a second admin and the first project manager of each site. Each is
  allowed only while its own condition holds (no HR Head has a key; exactly one admin has a key; that site has no
  project manager with a key), closes by itself, and is recorded with its role. Order: first admin, then HR Head, then
  second admin and project managers, then everyone else through their project managers.
  The server enforces the first step: no other founding role before the first admin has a phone key (the HR
  Head and project manager orders are the SOP's). The person must hold the role; `bootstrap_role` on the request.
- **Why:** after the first admin nobody could check the second person's identity (a project manager checks, or the
  HR Head when there is none), so the chain could not start.
- **Where:** `docs/sop/first-admin-phone-key.md`; `erpnext_drive_integrations/phone_app/signup.py`
  (`bootstrap_founding`, `founding_open`); tests in `tests/test_phone_signup.py` (`FoundingRoles`).

### The admin's phone: block a person now, and four read-only lists (P183)

- **Decision (owner, 6 December 2026: "go"):** two things for the admin's phone screens (the developer's S-3 to S-6,
  S-10 and AD-c). (A) One call, `person_block`, for one person with a reason: revokes their face phones, suspends
  their phone key at the sign-in service and ends all their sessions; each step reports its own outcome. Admin
  only, key phone only; never for oneself; another admin only while a second admin with an enrolled key is left.
  (B) Read-only lists for the admin on the key phone: `admin_face_phones`, `admin_blocked_tablets`,
  `admin_number_check_receivers`, and an additive `number_verified` on each sign-up `pending` item.
- **Why:** the admin could only call `face_phone_revoke`, which removes the face part and nothing else; a lost phone
  left the key and the sessions alive. The screens need the records' names to call revoke, lift and allow-tablet.
- **Defaults chosen:** lists capped at 500 (as `pending`); a block's reason 5 to 1,000 characters (as incidents);
  the block records an Activity Log entry `block-person` and alerts without names (critical when a step failed).
  The tablet block is read from the sign-in service's person attribute `app_keys_tablet_blocked` (`since`, `reason`, `by`),
  the name the sign-in service itself writes (`app_keys.py`, `TABLET_BLOCK`).
- **Where:** `docs/guides/device-and-presence.md` (section "The admin's phone"), SOP `docs/sop/block-a-person-now.md`;
  `custom_hr/admin_tools.py`, `custom_hr/api.py`, `custom_hr/signin_service.py`, `phone_app/number_check.py`,
  `phone_app/api.py`, `phone_app/signup.py`, `custom_hr/API.md`, `tests/test_admin_phone_tools.py`,
  `tests/test_number_check.py`. The contract fingerprint is renewed (additive: four calls and one field; older apps
  keep working). AI-assisted by Claude Code.

### On a test copy the one-time code's mail goes out, to a short list only (P182)

- **Why:** a test copy mutes all mail, so the one-time code of a sensitive file could never be tried there.
- **Decision (owner, 6 December 2026: "go"):** on a test copy this one mail is sent through the dedicated test
  account the onboarding forms already use (`cloud_test_form_smtp`), marked "[TEST]", and only to an address on the
  site's short list `cloud_test_mail_to` (site settings, in the test profile). Any other address, or a test copy
  without that account, answers `mail_failed`. Everything else stays muted. Production is not changed.
- **Where:** `docs/guides/operations-test-site.md` (guide), `docs/sop/file-links.md`; `file_links/service.py`
  (`_mail_code`), `file_links/README.md`, `tests/test_file_links.py`. AI-assisted by Claude Code.

### The Telegram bot's address is open at the proxy (P178)

- **Decision (owner, 6 December 2026: "go"):** the proxy passes POST to `outside_chat.api.telegram` without a
  sign-in, so Telegram can deliver the bot's updates. Until now the route was left out as the owner's decision.
- **What protects it:** the call refuses every request without the webhook secret, answers `not_available` while
  the feature is off, and is rate limited. Limiting the route to Telegram's address ranges is not built.
- **Where:** `docs/guides/outside-communication.md` (guide; no manual step: a proxy rule in the repository);
  `deployment/config/proxy/cloud-native-clients.yaml` (`cloud-native-telegram-webhook`), `outside_chat/README.md`.
  No test of the route itself yet. AI-assisted by Claude Code.

## 2026-12-05

### Thin clients: downloads helper, no browser login box (P190)

- **Owner (5 December 2026), after a colleague's first day on a thin client:** "he can't download"; "panel should
  always be visible no matter what".
- **Decision:** the image carries a small download helper on the machine itself (see the module README), the browser's
  own login box is switched off (`AuthSchemes` `negotiate`), downloads go to a folder in memory without a prompt, and
  Alt+Home (the browser's home page is the Desk) is the keyboard way home.
- **Where (SOP, guide):** `docs/guides/thin-clients.md`, `docs/sop/thin-client-image.md`; no manual step beyond the
  image rollout: nothing to operate.

### An approval sent to the phone carries the document's version at the press (P183, U1-a on #225)

- **The developer's point (5 December 2026):** `phone_pending` gave the document's version now, so the app could
  not see a change made between the press on the computer and its first look on the phone.
- **Decision (owner's go of 5 December 2026: keep building the agreed plan):** each item also carries
  `pressed_version`, taken when the button was pressed (and again at a repeated press). The app warns when it
  differs from `version`. The server's own check is unchanged: a decision on an older version is refused.
- **Where:** `docs/guides/device-and-presence.md` (guide; no manual step: one more field in an answer);
  `custom_hr/phone_requests.py` (`open_job`, `pending`), the record Phone Approval Request, `custom_hr/API.md`,
  `tests/test_phone_requests.py`. AI-assisted by Claude Code.

### A staff name at sign-up is typed in English letters (P82; replaces "any script")

- **Decision (owner, 6 December 2026):** "our internal communication is English only. yes we accept other scripts
  from incoming documents". A staff name at sign-up starts with an English letter and may hold English letters,
  spaces, dots, apostrophes and hyphens, up to 60 characters. Refused `name_invalid`: digits, symbols, accented
  letters, every other script, every invisible character.
- **What it replaced:** the entry below ("any script", 5 December 2026), which was a default built for the owner to
  confirm; the owner did not confirm it.
- **Not changed:** names and texts in other scripts that arrive from outside (incoming documents, mail, an
  outsider's name) are accepted as before; this rule is only the staff sign-up form.
- **Where:** `docs/guides/sign-in.md` (guide; no manual step: a check of what is typed); `phone_app/signup_rules.py`
  (`name_ok`), `custom_hr/API.md`, `tests/test_phone_signup.py`. AI-assisted by Claude Code.

### A name at sign-up may be written in any script (P82, N20 on #225): REPLACED on 6 December 2026

- **Replaced** by the entry above (English letters only).

- **The developer's point (5 December 2026):** a name typed in an Indian script was refused `name_invalid`, because
  vowel signs are marks, not letters. Many staff write their name that way.
- **Decision (owner's go of 5 December 2026: keep building the agreed plan; a default for the owner to confirm):**
  a name starts with a letter and may hold letters, the marks that belong to letters, the two joiners those scripts
  use, spaces, dots, apostrophes and hyphens, up to 60 characters. Still refused: digits, symbols, a mark or joiner
  that stands on nothing, and every other invisible character (zero-width spaces, direction overrides).
- **Why:** the name is compared by a person with an identity document; refusing the script the person writes it in
  only makes them type something else.
- **Where:** `docs/guides/sign-in.md` (guide; no manual step: a check of what is typed); `phone_app/signup_rules.py`
  (`name_ok`), `custom_hr/API.md`, `tests/test_phone_signup.py`. AI-assisted by Claude Code.
### An alert whose thing was decided while it was being sent is removed again (P158, N28 on #225)

- **Found on 5 December 2026** while answering the developer's N28: closing a waiting record sends the removal only
  to records that already say they went to a phone. A record closed during the moments its alert was on the way to
  Google had no channel yet, so no removal followed and the alert stayed until the Inbox list was read.
- **Decision (owner's go of 5 December 2026: keep building the agreed plan):** after an alert went to a phone, the
  sending job reads the record again as it is now (a locking read) and, when it is closed, sends the removal
  itself, with the same mark and sequence.
- **Where:** `docs/guides/notifications-and-phone-alerts.md` (guide; no manual step: the server sends one more
  message); `notifications/service.py` (`deliver`, `_remove_if_closed_meanwhile`),
  `tests/test_notification_service.py`. Unit tests only: the locking read on the real database is not tried.
### A vendor's mobile number is checked from a web page, without the app; the verified number can reach vendor onboarding (P184, vendors)

- **Owner (6 December 2026), replacing the review note of 5 December:** "we dont show numbers to outsiders. they
  just verify and we can't help if they happen to see the number while sending sms". So there is no separate set of
  receivers for outsiders: a vendor's check goes to any confirmed receiver, chosen as for staff. The tick "May be
  shown to outsiders" (added on review on 5 December 2026 as a default for the owner to confirm, off by default)
  is removed. The page names the receiving number only as the address of the text to send.
- **Owner (4 December 2026):** vendors verify their number with Telegram contact sharing, "otherwise the same reverse
  SMS from a web page (a QR code takes a computer user to their phone)"; a landline or a foreign number is called by
  a staff member and recorded. **Owner's go of 5 December 2026: keep building the agreed plan** (the vendor half of
  P184; the staff half is in the entries below).
- **Decision:**
  - **A public page** `/verify-my-number` on the ERP host: the vendor types the mobile number; the page shows the
    receiving number and the text, an `sms:` link that opens the SMS app filled in, and a QR code of the same link
    for a person on a computer (the existing `app_release.qr_svg`, no new library). It polls until matched, expired
    or wrong number.
  - **Two open calls** in their own file, `phone_app/vendor_check.py` (`start`, `status`), POST only and not in the
    phone app's contract (`api.py` is unchanged). The number typed is the number checked: the SMS must come from
    exactly it. The check is a Phone Number Check of kind Vendor with no user; the receivers, their choice, the
    code and the match are the staff flow's, unchanged.
  - **The token:** the page holds an opaque random token; the record keeps only a keyed hash. The status answer
    never carries the code (it is in the start answer only, which the page shows once).
  - **Limits**, all settings: per typed number and day, per internet address and hour, status polls per address and
    hour, and the minutes after the match in which the verified number may be attached.
  - **Reaching onboarding:** `onboarding/mobile_check.attach_number(key, check)` attaches a matched check to the
    Vendor Onboarding record of the onboarding link, once per check and once per record, within the time limit; for
    an invited vendor only the invited number. The record keeps the number, when and how (three read-only fields).
  - **The open route:** the page and the two calls pass the sign-in gateway by exact path and method
    (`cloud-native-vendor-check-page`, `-start`, `-status`), as the sign-up's open calls do.
- **Why this shape:**
  - **A vendor has no number on record**, so the typed number is checked; the only thing the check proves is that
    the person typing also holds that phone.
  - **Own file, not `api.py`:** these calls are for the internet, not the signed-in app; the contract fingerprint
    stays as it is.
  - **Per-number limits cost something:** anyone can use up another number's tries for the day. Accepted: the cost
    of a check is an SMS the person sends, not one we send, so the limit protects the receivers and the log, not
    money.
  - **The attach call is not open yet** (not in the respond host's list of guest calls): the vendor form has no
    step for it, and an open call without a form would be a surface with no use.
- **Settings** (Phone Sign-up Settings): `vendor_check_tries_day` 5 (3 to 10), `vendor_check_per_address_hour` 20
  (5 to 200), `vendor_check_status_per_address_hour` 600 (120 to 3600), `vendor_check_token_minutes` 60 (10 to 1440).
- **Not built:** the vendor form's step and the respond host's route for `attach_number`; the public QR's short
  request that the purchase team must accept before any vendor record, with its limits and duplicate flags; the
  personal QR for an invited vendor; Telegram contact sharing (another build); a landline or foreign number
  recorded by staff (a note in the SOP only); asking again on a new phone; padding of answer times (no answer tells
  whether a number is known).
- **Where:** [SOP](sop/vendor-number-check.md); `phone_app/vendor_check.py`, `phone_app/number_check_rules.py`,
  `phone_app/number_check.py` (a vendor check has no person), `phone_app/signup_rules.py` (settings), the records
  Phone Number Check and Vendor Onboarding, `www/verify_my_number.*`, `onboarding/mobile_check.py`,
  `deployment/config/proxy/cloud-native-clients.yaml`, `tests/test_vendor_number_check.py`, the module README.
  AI-assisted by Claude Code.
### A file sent in chat is kept in Drive and opened by the people in its room; a project's Drive space for the phone app (P181, P73, P74, P86, P106)

- **Owner (4 December 2026):** chat photos, videos and files are stored only in Drive, chat keeps a link (and a
  preview for a picture); Drive is in the app's first release. Agent proposals with the owner's "go" of the same
  day: only the people in the room open its files; deleting a message does not delete the file; rooms without a
  project use a company chat folder arranged by space and room. **Owner (5 December 2026):** Drive accepts the
  app's own sign-in token (the developer's question U4-a). **Owner's go of 5 December 2026: keep building the
  agreed plan.**
- **Decision (what is built, server side, in `file_links`; off unless `cloud_features.file_links` is true):**
  - **The link in chat is an inside link:** a File Link sent through "Chat", with the room it was sent to (its ID
    and its name then), no secret and no page. `chat_file` opens it for a signed-in person who is in that room
    now; the chat server is asked through the bot at every opening. Why not a link on our page: that opens for
    anyone who holds the address, and a message is forwarded in a second; the owner's rule is the room. Why not
    Drive's own sharing: people are not members of the project spaces, and the business system already decides
    there.
  - **It ends like every link** (`link_days`, 30), asks for no code (staff are signed in) and counts no downloads
    (a room opens a file as often as it needs); every opening and every refusal after the room check is a row of
    the download record, with the person's name. Its sender or the admin withdraws it. The exact version is
    opened; a file changed since is refused unless the sender said "always the latest".
  - **Sending needs no maker role:** a place in the room, and for a file that is already in Drive (`chat_link`)
    the right to read it by the photo store's rule. Links for people outside (`make`) keep their roles.
  - **An uploaded file (`chat_upload`) is kept first in the room's folder**, written by the store's account,
    never over an existing file: a room of a site that has a project (site, team and department rooms) in that
    project's Drive space under `Chat (rooms)/<room address>/<year-month>/`; every other room in one Drive space
    "Chat files", made at its first use, under `<space>/<room>/<year-month>/` or `Other rooms/...`. The rule is
    one function (`inside_rules.chat_home`). The folder's name holds a bracket, which no site folder can, so the
    photo store's rule keeps everyone out of it: a chat file is reached only through its room.
  - **The message** is an ordinary text message with the file's name and size, the address and the validity line,
    and our own part (`com.unformat.file_link`) from which the phone app draws the file. The chat server gets no
    file. A picture's preview is Drive's own (256 pixels).
  - **A project's Drive space for the app:** `places` (my projects and the folders of my own sites), the photo
    store's `files`, `details` and `fetch` (the bytes, read by the store's account). Because Drive accepts the
    app's token, a person's own files and the spaces they are a member of go to Drive directly; the business
    system serves only what it alone can decide. Its calls take its own token, as every call of the app.
  - **Settings, each with a default and a checked range** (File Link Settings): files opened through the business
    system in an hour (120, 10 to 2000), files sent into chat in a day (200, 1 to 5000), the largest upload into
    chat (25 MB, 1 to 500; 25 is what Frappe takes in one request unless the site allows more, and holds a
    60-second 720p clip), the file endings chat does not take (programs and scripts).
- **Why through the business system:** it is the one place that knows both the room (through the bot) and the
  file; Drive's address and the store's token stay inside it, as for the link page.
- **Considered:** a link on our page for every chat file (set aside: anyone with the address opens it); keeping
  chat files in the sender's site folder (set aside: every member of the site could browse a team room's files);
  one chat space for all rooms (set aside: the owner's proposal names the project's space where there is one);
  a short-lived Drive token handed out by the business system (set aside by the owner's choice of 5 December).
- **Not built:** the chat server refusing a direct upload, and the computer chat's upload to Drive; Drive
  accepting the app's token and a person's own files with a quota (the Drive stack and the sign-in service); a
  resumable upload and `Range` for video; the 60-second, 720p check (the phone app; the server checks the size);
  the "This is a document" tick and Paperless; files in a chat between two people or any room the bot is not in;
  links in mail and ERP attachments (step 4: its own entry, next below); Telegram; the screens. Not yet on the test site.
- **Where (SOP, guide):** `docs/guides/files-and-links.md` (workflow, rules, calls, settings), `docs/guides/chat.md`;
  no new manual step, so no new SOP (`docs/sop/file-links.md` stays for links sent outside);
  `erpnext_drive_integrations/file_links/` (`inside.py`, `inside_rules.py`, `api.py`, `drive_files.py`; README:
  every call, setting and refusal code), `erpnext_drive_integrations/chat_rooms/matrix.py`,
  `tests/test_chat_files.py`; register entries DRIVE-7c and CHAT-13.

### A file goes out by mail as a link, mails from the ERP carry links, and ERP attachments live in Drive (P17, P20, with P181, P182)

- **Owner (4 December 2026):** as far as possible links, not copies; every document goes by mail as a link,
  whatever its size; a full document goes by mail only where legally required (not negotiable); mails the ERP
  sends follow the same rule; files attached to ERP transactions are kept in Drive and linked from the
  transaction. **Owner's go of 5 December 2026: keep building the agreed plan.** This is step 4 of the plan, the
  server side.
- **Decision (what is built; off unless `cloud_features.file_links` is true):**
  - **A file in a mail being written** (`file_links.api.mail_links`): a Drive file the person may read becomes
    links for that mail's recipients; the answer carries each address and the validity line, and both as ready
    lines for the mail. The link keeps that it went by mail, and to whom.
  - **One link for whom.** An ordinary file gets one link for the mail's recipients; a sensitive file, or one
    whose sender asks for the code, gets one link for each recipient, and none for a hidden (Bcc) recipient.
    Why: the recipients of one mail read the same text, so a link each would show every link to all of them,
    while the one-time code can only go to one address. This narrows "one link per recipient" (4 December) for
    ordinary files in a mail; the alternative, one mail per recipient, changes how the ERP sends mail.
  - **A document mailed from the ERP** (`file_links.erp_mail.make`, in front of Frappe's call for the Desk's
    mail dialog; only while `cloud_features.erp_mail_links` is true too): a Drive-kept attachment is taken off
    the mail and goes as a link under the text; a sensitive one with a code for each recipient. The document's
    own PDF is made at once, kept in Drive with the record as what was sent, and goes as a link too
    (`erp_mail_print_as_link`, on by default; off leaves it attached as before). Why on: the owner's rule names
    every document; why a setting: many recipients expect the PDF in the mail, and the admin can go back without
    a release. A file still on the ERP's disk stays attached.
  - **Who may:** for a mail client, a person with a maker role who may read the file; for the ERP's mail dialog,
    whoever the ERP lets mail that record and read each file's record, without a maker role, with a count of its
    own (`erp_mail_links_per_person_day`, 500). Why: mailing a record is the ERP's own permission, and a person
    may mail many documents in a day.
  - **The full copy** (P17): only to recipients outside the company (`company_mail_domains`), with a reason from
    the admin's list (`legal_reasons`) and a note; written to the Full Copy Record, which nothing changes. Both
    lists start empty, so no full copy is possible until the admin, with the lawyer, fills them.
  - **Files attached to ERP records** (P20; `file_links.erp_files`): for the record types in `erp_record_types`
    (the list starts empty; the item names none), an attached file is written to Drive with the store's account
    and the record keeps a pointer (Drive Attachment: space, path, Drive id, name, size, SHA-256). The Desk's own
    file row is kept and points at our signed-in call, so the attachment list works without a new screen and
    nothing is on the ERP's disk. Reading back checks the person may read the record, compares the file with the
    pointer and hands it over as a download.
  - **Where in Drive:** one company space, "ERP records", reached only by the store's account, folder
    `<record type>/<record>/`. Why not the project's space: its members would open ERP files in Drive without
    the ERP record's permission (a salary or bank document attached to a record with a project).
  - **The smallest hooks:** Frappe's upload call is given our method through its own `method` argument
    (FRAPPE-38); Frappe's mail call is given changed arguments (FRAPPE-39). Nothing of Frappe's is patched.
- **Not built:** the screens (the Desk's "legal copy" choice, the webmail's and the phone app's use of
  `mail_links`); refusing attachments on the mail server; other mails the ERP sends (notifications with a print,
  scheduled reports, payslip mails); a field's own file and files attached before a record is first saved; moving
  existing attachments to Drive; incoming mail attachments and ERP documents through Paperless; the locked sent
  version. The guide lists the ways a full copy can still leave.
- **Open for the owner:** the one-link-for-a-mail rule above; the PDF as a link by default; the company space
  instead of project spaces; that a sensitive file may go in a full copy when the legal rule is met.
- **Where (SOP, guide):** `docs/guides/files-and-links.md`, `docs/guides/mail.md`,
  `docs/sop/erp-attachments-and-mail-links.md`, `docs/sop/legal-copy-by-email.md`; code
  `erpnext_drive_integrations/file_links/` (`mail_rules.py`, `mail_links.py`, `erp_mail.py`, `erp_files.py`);
  register FRAPPE-38, FRAPPE-39; tests `tests/test_mail_erp_links.py`. Not yet on the test site.

### Our own link page: links that end, a download record, a one-time code and proof of what was sent; and Drive files for the business system (P182, P181)

- **Owner (4 December 2026):** files are sent through our own page; every link expires after an admin-set time,
  inside the company too; the page records date, time, IP address and device of each opening and download and says
  so above the Download button; ordinary files open without a password or code, sensitive ones (ID proofs, salary,
  bank documents) need a one-time code sent to the recipient's own address; a send record nobody can edit. Agent
  proposals with the owner's "go" of the same day: 30 days by default, one link per recipient, a code valid
  10 minutes with 5 tries. **Owner's go of 5 December 2026: keep building the agreed plan.**
- **Decision (what is built, server side; off unless `cloud_features.file_links` is true):**
  - **A link record** (File Link): which Drive file (space, path, Drive id; never its content), who made it, for
    whom, through which app, when it ends, the downloads it allows, whether it asks for a code, its state (Open,
    Ended, Revoked, Locked). Changed only by its own service; never deleted.
  - **The secret is in the address's fragment** (`/file-link#<secret>`, 256 bits) and kept only as a keyed hash,
    with a seed that is useless without the site's key (the pattern of the number check). Why the fragment: a
    browser never sends it in a request line, so no proxy or server log holds it; the page sends it in the body
    of its calls.
  - **The page hands the file over through the business system**, read from Drive with the photo store's account.
    Why: Drive's address and token never reach the visitor, the business system alone decides, and Drive's own
    public links (and their passwords) are not needed at all. The file is always sent as a download, never shown
    on the ERP's address.
  - **The one-time code** is 6 digits, mailed to the recipient's address on the link, kept only as a keyed hash
    bound to the link, valid `code_minutes` (10), used once. After `code_tries` (5) wrong codes in a row the link
    locks for good; its maker makes a new one. A file is sensitive when its name or folder carries one of the
    admin's words (`sensitive_words`); the maker cannot switch its code off, and may ask for a code on any link.
  - **The download record** (File Link Event): every look, code and download, with the time, the visitor's address
    as the proxy gives it, the user agent cut to 200 characters and whether the code was right. Written once.
  - **Proof of what was sent:** the file's SHA-256 and size when the link was made. Before every download the
    file is read again into a temporary spool and fingerprinted; a changed file is refused, and only the checked
    bytes are sent. A link may say "always the latest" (off by default): then the record keeps the fingerprint of
    what was really handed over.
  - **Who makes links:** a person who holds a role of the setting `maker_roles` (default: admin, HR Head, Accounts
    Manager) and may read the file. Today "may read" is the photo store's rule (the folders of the person's own
    sites in the project's Drive space), because project spaces are the part of Drive the business system reaches.
  - **Every number is a setting** with a default and a checked range (File Link Settings; the code's minutes and
    tries are the owner's): link life 30 days (1 to 365), longest life 90, downloads 5 (most 20), the rate limits
    by address and by link, 50 links a person a day, files up to 100 MB.
  - **P181's server part:** `drive_files.resolve` (space, path, Drive id, name, size, Drive's checksums and
    version mark) and `drive_files.stream`; chat, mail, ERP attachments and Telegram will call them.
- **Why these defaults:** the exact version by default because the point of the proof is that the recipient got
  what the sender saw; five downloads because a recipient needs one or two and a forwarded link should run out; the
  lock for good because unlocking would need a second identity check we do not have for outsiders.
- **Considered:** Drive's own public links with a password (set aside: the owner wants our own page, and a
  password through a second channel is the hassle the plan removes); the secret in the path (set aside: it would
  sit in every proxy log); passing the file straight through without the temporary spool (set aside: the
  fingerprint would be known only after the last byte, too late to refuse); a signed address straight to Drive
  (set aside: it shows Drive's address and skips the record).
- **Not built:** the screens in the Desk and the phone app; chat files in Drive, links in mail (with the validity
  line under them), ERP attachments as links, Telegram (code and files); staff signing in instead of a code;
  links for files outside project spaces (personal and shared spaces); the locked sent version and its 7 years
  (the pinned oCIS offers no call we know of to lock one version); deleting network addresses after a keeping
  time (waits for the lawyer); the legal copy by mail; Paperless's second copy. Not yet on the test site.
- **Where (SOP, guide):** `docs/guides/files-and-links.md`, `docs/sop/file-links.md`;
  `erpnext_drive_integrations/file_links/` (README: every setting, call and refusal code),
  `erpnext_drive_integrations/www/file_link.html`, `deployment/config/proxy/cloud-native-clients.yaml`,
  `tests/test_file_links.py`; register entries DRIVE-7b, FRAPPE-14 and FRAPPE-37.
### The company Telegram bot, second part: consent buttons, moving a thread, messages from the ERP with mail as the fallback, the waiting alert, edits and deletions, the monthly review (P178)

- **Owner's go of 5 December 2026: keep building the agreed plan.** This builds the second part of the decision of
  3 December 2026 ("A company Telegram bot is the channel for short communication with outsiders"), on the first
  part below. **Built, not deployed;** the feature stays off unless a site switches it on.
- **Decision (what is built):**
  1. **Consent and approval by buttons.** A module of the business system asks an outsider one question about one
     record, with two to four fixed answers. The exact wording sent, the answer, its time and the verified
     Telegram account are kept against the record in a record of their own (Outside Chat Consent), written only
     by the service, fixed once asked, answered once, never deleted. The press counts only from the account the
     question was sent to, on the message it was sent in, while its time lasts; an account that has not verified
     its number cannot answer. The bot's message then loses its buttons and shows the choice, and the
     department's room is told. **It is a record of consent, not a signature,** and the wording sent says so.
  2. **Moving a thread.** A member of the room where a thread is types `!move <department>` in the thread. The
     outsider is told with the departments' names only; the thread is closed in the old room with where it went,
     who moved it and when; the outsider's next message goes to the new room. No message goes along unless the
     mover asks for the outsider's last few (`+N`). From the front desk this is how a person is given a department.
  3. **Messages from the business system.** One call for every module (`notify_outsider`): through the bot when one
     Telegram account verified a number of that supplier or customer; otherwise by mail with the bot's link, the
     message kept as not delivered on Telegram; by mail too when the bot is blocked (at once) or Telegram cannot
     be reached (after the tries). A text with a word of the admin's sensitive list is refused; with a link to a
     secure page only the link is sent, on Telegram and by mail. The department's room is told what was sent,
     whose action sent it, and how it ended. A room's member can send one from a record through a signed-in call.
  4. **The front desk's waiting alert.** One alert to the admin for each thread that has waited at the front desk
     longer than a setting of working minutes (working hours and days are settings); it closes when a member
     answers or the thread is moved.
  5. **Employees' edits and deletions.** Inside a window (a setting, 15 minutes) a member's edit of their own
     message reaches the outsider as an edit and a deletion removes it for the outsider. Both are new rows of the
     log, with who and when; the earlier versions stay. After the window, or for someone else's message, nothing
     changes for the outsider and the bot says in the room that a correction must be sent.
  6. **The monthly review.** One item in the admin inbox a month, on or after a setting's day.
- **Why these shapes:**
  - *Everything still goes through the one log and the one job.* An edit, a deletion, a consent message losing its
    buttons and the word to an outsider about a move are rows like any other; nothing is sent from a request, and
    nothing is sent that is not in the log first. So the second part adds no second way out to Telegram.
  - *A move is typed in the thread, not clicked on a screen.* The members work in the chat room, the business
    system already reads it every minute, and no screen had to be built. A line that starts with `!` is never
    sent to an outsider, also when it is mistyped.
  - *Nothing goes along with a move by default.* What a department was told stays with it; the mover decides what
    the next one needs. A copy in the new room names the row it copies; the first row is never changed.
  - *The front desk may send a person the business system does not know to any department; a known contact goes
    only where the admin's routes let their kind go.* Without the first the front desk could not do its work;
    without the second a move would be the way around the routes.
  - *A consent is bound to the message it was sent in and to the account it was sent to.* A button's data can be
    copied; with these two checks a press from anyone else, or on another message, records nothing, and the
    outsider is told nothing about whether such a consent exists.
  - *Mail is not safer than Telegram for sensitive words,* so the fallback mail of a refused text carries the link
    only, too.
  - *Several verified accounts of one supplier are not guessed between.* The caller names the number, or the
    message goes by mail.
  - *The room is told after the message has arrived or failed, in one line,* and that telling is tried again while
    the chat server is away, so members are not left believing something was delivered.
- **Settled by a default while building** (each with its alternative in the guide's table "Settled while building
  the second part", for the owner to change), and the new settings with their defaults and ranges: the hours a
  consent can be answered (72), the front desk's working minutes (30), working hours (9 to 18) and days (Monday to
  Saturday), the edit window (15 minutes), the most messages that go along with a move (10), a member's messages
  from records in an hour (30), the day of the monthly review (1), and the sensitive words.
- **Not built:** the wiring into specific documents (no purchase order acknowledgement, no onboarding step: the
  calls exist and nothing uses them yet); any screen; files, photos and voice; the website link and QR code; the
  sign-up check of P82; the agreed wording; holidays in the working hours. **Still not built: the public route
  Telegram needs to reach the address** (see the first part).
- **Not tested:** the real Telegram Bot API (buttons and presses, `editMessageText`, `deleteMessage`) and the real
  chat server (edits and removals as it gives them, the `!move` line as the chat app sends it), the mail queue,
  and two presses at the same moment on a real database. Listed in the module README, to try on the test site.
- **Where:** `erpnext_drive_integrations/outside_chat/` (`rules.py`, `service.py`, `rooms.py`, `telegram.py`,
  `api.py`, `hooks.py`, the record Outside Chat Consent; README: calls, settings, refusal codes),
  `erpnext_drive_integrations/chat_rooms/matrix.py` (the kinds of room entry read),
  `tests/test_outside_chat_second.py`, `tests/test_outside_chat.py`, `docs/guides/outside-communication.md`,
  `docs/sop/outside-communication.md` (moving a thread, the monthly review, the waiting alert), register CHAT-12
  and TELEGRAM-1, P178. AI-assisted by Claude Code.

### The company Telegram bot, first part: connection, first contact, landing, outside rooms and the log (P178)

- **Owner's go of 5 December 2026: keep building the agreed plan.** This builds the first part of the decision of
  3 December 2026 ("A company Telegram bot is the channel for short communication with outsiders"). **Built, not
  deployed;** the feature is off unless a site switches it on (`cloud_features.outside_chat: true`).
- **Decision (what is built):**
  1. **The bot's connection.** Telegram delivers updates to one address of the business system, accepted only
     with our secret in Telegram's header, compared in constant time before the body is read; rate limited; the
     body never logged. The bot's token and the secret come from the private site config, as file paths or values.
     All calls to Telegram go through one function. No new library (`requests`, which Frappe ships).
  2. **First contact.** An outsider is unknown until they share their own number with the bot's button; it counts
     only when the shared contact's user id is the sender's. Someone else's number is refused and not kept. The
     number is compared in one function with the numbers ERPNext keeps for suppliers and customers.
  3. **Where a message lands.** A reply to one of our messages goes to the department that sent it; one allowed
     department: there; several: a menu of only those; unknown, duplicate or doubtful: the front desk. Which kind of
     contact may reach which department is the admin's list.
  4. **The outside rooms.** One chat room per department on the admin's list and one front desk, made by the
     existing chat bot. Members come only from the admin's list; project staff are refused; anyone else found in a
     room is removed and reported as critical. A listed member's text in an outsider's thread goes to the outsider
     under the department's name.
  5. **The record.** Every message in and out is saved on arrival in a log that neither a person nor the service
     can change or delete; an outsider's edit is a second row.
- **Why these shapes:**
  - *The business system reads the outside rooms every minute instead of being called by the chat server.* The
    bot has no call-back address and holds no admin right (27 November 2026); keeping that means a member's reply
    leaves within about a minute. The alternative (the chat server pushes each message) is on record in the guide.
  - *Nothing is sent from the request that receives an update.* The update is saved and placed in the request; a
    job passes it on. A chat server or Telegram that is away loses nothing and never makes Telegram wait.
  - *Numbers are compared whole.* A number kept without a country code gets the site's default code (a setting);
    comparing only the last ten digits would match a number of another country.
  - *A doubt goes to a person.* Two parties of one kind with the same number, a number another Telegram account
    verified before, or a changed number are never resolved by the code.
  - *The chat server reserves `#outside-…` for the bot,* and the bot uses a room only when it made it, so nobody
    can point an outside room's address at a room of their own.
- **Settled by a default while building** (each with its alternative in the guide, for the owner to change): the
  points in the guide's table "Settled while building the first part", and the settings with their defaults and
  ranges (Outside Chat Settings).
- **Not built (second part):** consent buttons; moving a thread and the front desk assigning a department; alerts
  from ERP workflows; the 30-working-minutes front desk alert; edits and deletions by employees; files; mail as the
  fallback; the website link; the agreed wording. **Also not built: the public route Telegram needs to reach the
  address** (the business system is behind the sign-in gateway; opening one unauthenticated path is the owner's
  decision). Until then the bot can send but not receive.
- **Not tested:** the real Telegram Bot API and the real chat server (to try on the test site; listed in the
  module README).
- **Where:** `erpnext_drive_integrations/outside_chat/` (README: settings, site config key names, refusal codes),
  `erpnext_drive_integrations/chat_rooms/matrix.py` (threads, reading a room), `integrations/chat/configure.py`
  (the reserved address), `tests/test_outside_chat.py`, `docs/guides/outside-communication.md`,
  `docs/sop/outside-communication.md`, register CHAT-12 and TELEGRAM-1, P178. AI-assisted by Claude Code.

### One app for everyone: the admin designates the number check's receivers, and the app shows what the admin gave (P184, P177)

- **Owner (5 December 2026):** no separate receiver build ("maintaining more versions of the app is difficult. it
  increases when you have apple phones in the mix"). "The admin decides which number should be designated for the
  function and then the app in the phone having that SIM will get the additional verification module and do its
  duty." The same for the other additions: the field attendance role brings the face module, an invitation brings
  the boundary walk for one task, and each goes when the role or the task ends. The person verifying is never asked
  for a second SMS: "we'll ping the designated phones beforehand and send the sms to the best recipient". Battery
  level in the check-in: yes. Only messages with our word leave the phone: yes. **Owner's go of 5 December 2026.**
  This replaces, in the entry below, the one company phone with its own receiver account and its role given by hand.
- **Decision:**
  - **The receivers are a list in the admin panel** (the record Number Check Receiver): a person and the number of
    the SIM in their own key phone, on or off. At most `number_check_receivers_max` are on (5; 1 to 10). The
    deployment profile holds no receiving number any more. The server gives and takes the role SMS Receiver by
    itself as the list changes.
  - **Android only:** an iPhone cannot read an incoming SMS, so a person whose registered phone is an iPhone is
    refused as a receiver (`receiver_not_android`).
  - **Confirmed before use:** a new receiver, or one whose person or number changed, waits for a test message. The
    admin sends the text the Desk shows to that number from any phone; when **that person's** phone hands it over,
    the receiver is confirmed. Until then no check is sent to it.
  - **The best receiver, chosen before the person sends:** among the confirmed receivers that are checking in,
    first those in good shape (charging, or not under 15 percent), then not the one this person's last try went to,
    then the one used longest ago, so the numbers take turns. When none is checking in, the one heard last is still
    given and the admin is alerted. Starting a check sends every receiver a silent data message (`receiver_wake`,
    nothing about the check) so the chosen one is awake.
  - **A code counts only on the receiver the person was told.** This also means a receiver cannot hand in a
    message for a check that was sent to another number.
  - **Only messages with our fixed word leave the phone** (`VERIFY`, told to the app in the check-in's answer as
    `word`); the server drops any other unread. On a person's own phone this is a rule, not an option.
  - **The check-in carries the battery** (`battery_pct`, `charging`, both optional). One silent receiver is a
    warning that names the number and what its battery last said; no confirmed receiver checking in is critical
    (mailed at once). Each closes at the next check-in.
  - **The app's start-up answer carries `granted`:** what the admin gave this person beyond their roles' modules: the
    receiver module (`number_receiver`), and an open invitation to record a site's boundary (`site_boundary`, with
    the site and when it ends). It gives no permission; every call checks for itself.
  - **A boundary invitation needs no token typed** (P177): the invited person's app shows the walk while their
    invitation is open and starts it for that site; the token shown to the admin still works. An invitation names
    one person, so their own sign-in on their key phone proves it. The person gets an Inbox item while it is open.
- **Why:** one app to build, sign and update, on Android and later on Apple; the admin moves a duty between people
  without a release; several receivers remove the single phone everything depended on.
- **Known limits:** a receiver and a colleague acting together could fake that colleague's own number check, but
  only when the system happens to choose that receiver (it was also true of one company phone). One app that
  carries the SMS permission needs the app to be installed from our own download page: Google Play restricts that
  permission. **Not checked:** how the staff app is installed (asked the developer); the app's receiver module, the
  wake-up and staying awake on real phones; any condition of a SIM's provider.
- **Where:** [SOP](sop/number-check-receiver-phone.md) (the receivers), [SOP](sop/site-boundary.md) (the invitation);
  `phone_app/number_check.py` (`choose_receiver`, `check_receiver`, `sync_role`, `receiver_test`, `_receiver`,
  `heard`, `beat`, `wake`, `watch`), `phone_app/number_check_rules.py` (`choose`, `receiver_problems`), the record
  Number Check Receiver and its Desk button, `phone_app/api.py` (`number_check_receiver_test`; the check-in takes
  the battery), `custom_hr/app_grants.py`, `custom_hr/app_start.py`, `custom_hr/site_boundary_service.py`
  (`_own_invitation`, `_tell`), `signup_rules.py` and Phone Sign-up Settings (the setting),
  `tests/test_number_check.py`, `tests/test_app_grants.py`, `custom_hr/API.md`, the module README. The contract
  fingerprint is renewed. Unit tests only. AI-assisted by Claude Code.

### The number check's messages arrive on a company phone running our app (P184)

*(Changed the same evening by the entry above: the receivers are a list the admin designates, each on a person's
own phone; the server decides the match as below.)*

- **Owner (5 December 2026):** no separate modem or gateway. The receiving SIM sits in a company phone, our own
  phone app runs on it, the verification messages land on that SIM, and the app passes them to the server.
  **Owner's go of 5 December 2026.** This replaces "the receiving device is not chosen here" and the shared-key
  call of the entry below, and closes the tool comparison for a receiving device: we add no tool.
- **Decision:**
  - The app on that phone hands every SMS it gets to the server (`number_check_receive`: sender, text, when it
    arrived). **The server decides the match; the phone decides nothing and keeps no code.** Had the app matched,
    the valid codes would sit on that phone and whoever held it could verify any number.
  - The call is open only to a signed-in account with the new role **SMS Receiver**, and only from our app on a
    **key phone** (P172's device, from the checked token). Everyone else, and the same account on a tablet or in a
    browser, is refused `not_allowed`. The role gives nothing else.
  - **The shared-key call (`number_check_inbound`, the key `inbound_key`, the header) is removed:** one way in.
  - The phone checks in (`number_check_receiver_beat`) every `number_check_receiver_beat_minutes` (5; 1 to 30).
    After three missed check-ins (fixed in code) the admin gets a critical alert in the admin inbox, which mails
    at once; also when no enabled account holds the role, or the phone never checked in. A message counts as a
    check-in. The alert closes at the next check-in. Watched every five minutes, only where the number check is
    set up.
  - A message handed over late (the phone had no data) counts from when it arrived on the phone, as before. A
    check still waiting a day after its code ended is closed by an hourly sweep (the day is fixed in code).
- **Why:** it is hardware we already use and software we already build, with our own sign-in, device rule and
  alerts; nothing new to patch, licence or back up. The cost is one phone that everything depends on: the
  in-person check is the way round it, and the [SOP](sop/number-check-receiver-phone.md) covers its care.
- **Not built or not checked:** the app's receiver mode (the phone app's side: reading SMS needs Android's SMS
  permission, which Google Play restricts, so it depends on how the app is installed on that phone); any condition
  of the SIM's provider on receiving verification messages; battery and signal in the check-in.
- **Where:** SOP `docs/sop/number-check-receiver-phone.md`; `phone_app/number_check.py` (`_receiver`, `receive_from_phone`, `beat`, `watch`, `ensure_role`),
  `number_check_rules.py`, `phone_app/api.py`, `phone_app/hooks.py`, `signup_rules.py` and Phone Sign-up Settings
  (the setting), `tests/test_number_check.py`, `custom_hr/API.md`, the module README. The contract fingerprint is
  renewed (two calls added, nothing changed for an existing app). AI-assisted by Claude Code.

### Mobile numbers are checked by an SMS the person sends to us; the server side (P184)

- **Owner (4 December 2026):** SMS codes sent by us are not wanted. The person's own phone sends an SMS with a
  one-time code to a spare company SIM, and the server matches the code and the sender's number. The fallback for
  staff is an in-person call by the project manager, recorded with the reason; no Telegram for staff. Defaults:
  the code valid 10 minutes, 5 tries. **Owner's go of 5 December 2026** for the server side.
- **Decision:**
  - The app asks for a code (`number_check_start`) for the number **on the person's record**, never one typed in,
    and opens the phone's SMS app with our number and the text filled in. It polls `number_check_status`.
  - *(Replaced the same day by the entry above: the receiver is our app on a company phone, with no shared
    key.)* The receiving device hands every SMS to one call (`number_check_inbound`) with a shared key. A code from the
    number on record verifies; from another number it is a wrong number; after its time it expires. A used code
    stays used. The device is answered the same for every message, so it never tells whether a code exists.
  - "5 tries" is read as five codes a person may start in a day. After them the project manager is told once,
    calls the number on record in person and records it (`number_check_in_person`): a verify, on the key phone.
  - A number changed on the record needs a new check.
- **Why this shape:**
  - **The code is never kept:** the record holds a random seed and a keyed hash; the code is derived with the
    site's key when the person's own app asks. The request log's kept answer has no code either.
  - *(Replaced the same day, see the entry above.)* **The device's call is open only to a holder of the shared key** (site config, at least 32 characters,
    compared in constant time) and has no route from the internet: the device reaches the business system inside
    our network. A server-only command was the alternative; it would need the device to hold a login on the server,
    which is worse than one key that can only hand in messages.
  - **The receiving device is not chosen here:** anything that can post a sender, a text and a time works, so the
    choice of device and software stays open ("Choosing a tool").
- **Settings** (Phone Sign-up Settings, ranges checked on save): `number_check_code_minutes` 10 (5 to 30),
  `number_check_tries_day` 5 (3 to 10, owner only), `number_check_inbound_per_sender_hour` 10 (3 to 60).
- **Not built:** the receiving SIM device and its monitoring; vendors (the web page, the public QR, Telegram
  sharing); asking again on a new phone; where the check sits in the sign-up.
- **Where:** `phone_app/number_check_rules.py`, `phone_app/number_check.py`, `phone_app/api.py`, the record Phone
  Number Check, `signup_rules.py` (settings), `tests/test_number_check.py`, `custom_hr/API.md` ("Mobile number
  check"), the module README, [SOP](sop/number-check-in-person.md). The contract fingerprint is renewed (four calls
  added, nothing changed for an existing app). No new library. AI-assisted by Claude Code.

### Presence incidents carry the person's name and the site's label; a reason needs five visible characters (P173)

- **Asked by the app's developer (N19, 5 December 2026):** a row gave only the Employee ID and the site's link name,
  so HR could not check by eye whom a Suspend is for before signing it; and a reason of five invisible characters
  passed the 5-character rule.
- **Decision:** `presence_incidents` rows also carry `employee_name` (the user's full name when there is no employee
  record) and `site_label` (the site's name, as bootstrap's `sites[].label`). A decision's reason needs five
  characters a person can see; spaces and invisible characters do not count, and stay in the text as typed.
- **Where:** `docs/guides/device-and-presence.md` (guide; no manual step: two more fields in an answer and a stricter check); `custom_hr/presence.py` (`incidents`, `decide_incident`), `custom_hr/presence_rules.py`
  (`reason_problem`), `custom_hr/API.md`, `tests/test_presence_rules.py`, `tests/test_presence_gates.py`. Additive
  for the app. AI-assisted by Claude Code.

### The first admin's phone key: a one-time approval on the server (P82, for P172)

- **Problem:** verify and approve happen only on a key phone (P172). A sign-up is confirmed by the project manager
  and approved by an admin, so the first sign-up of a system could never be decided: nobody has a key phone yet.
- **Owner (5 December 2026):** "go with this": a one-time invitation to the first admin, issued by the owner.
- **Decision:** `phone_app.signup.bootstrap_first_admin` approves one request in the owner's name. It runs on the
  server only and is refused inside any request; only while no person has enrolled a phone key and no other
  bootstrap approval waits for its phone (`bootstrap_closed`); only for a first phone of an account with the admin
  role (`not_an_admin`); with the check code shown on that phone and the identity document seen. It stands for the
  identity check and the approval. The app gets its invitation at its next `status`, as after any approval, so the
  app needs no change. Recorded on the request (`bootstrap`, `bootstrap_by`, a timeline line) and alerted.
- **Not chosen:** sign-up approvals from a computer until keys exist (a standing way around the phone-only rule,
  to be built, limited and closed again); the owner's Apple sign-in standing in for the phone at the first
  approvals (it widens the Apple exception to sign-ups).
- **On the test site:** the first real sign-up runs on the build without the P172 rules; the rules follow it.
- **Where:** `phone_app/signup.py` (`bootstrap_first_admin`, `bootstrap_open`, `_grant`), the Phone Sign-up Request
  fields `bootstrap` and `bootstrap_by`, `tests/test_phone_signup.py`, [SOP](sop/first-admin-phone-key.md),
  [guide](guides/sign-in.md) (sections 4 and 6). No new library. AI-assisted by Claude Code.
### Approve pressed on a computer goes to the person's phone (P183, second part)

- **Owner (4 December 2026):** pressing Approve on a computer sends a push to that person's phone; a tap opens
  exactly that item, then the fingerprint; the computer updates by itself; "Send again" and Cancel on the computer;
  a changed item is reviewed again; the lock screen names nothing. **Owner's go of 5 December 2026.**
- **Decision:** the fixed rule still refuses the action on the computer, but for a person's own second device
  (`qr`, `tablet`), one saved document and a phone registered for alerts, the refusal's code is `sent_to_phone` and
  a Phone Approval Request is kept: one waiting request per person and document. The alert (`approve_on_phone`)
  carries the item's mark only, as every alert does, never the document type or name; the app's `phone_pending`
  gives the document behind each mark with its version now. The request closes when the decision passes on the
  phone, on Cancel, with the kill switch, or after `phone_request_keep_hours` (a setting: default 24, 1 to 72). The
  computer asks `phone_request_status`.
- **Why the request is a record of its own:** the refusal rolls the request back, so it is written by a job queued
  at once (as the presence incidents are), and the computer needs something to ask about, send again and cancel.
- **Fixed in code, not settings:** which routes are offered (the product's rule) and the 30-second floor between
  two alerts for the same item (against flooding a phone).
- **Not built here:** the Desk's own panel and several documents approved together (see the two entries below);
  the sign-in service's half of the kill switch.
- **Where:** `docs/guides/device-and-presence.md` (guide; no manual step: the person decides in the app and the server enforces it); `custom_hr/phone_requests.py`, the DocType Phone Approval Request, `custom_hr/presence.py`
  (`require_phone`, `guard`), `custom_hr/api.py`, `custom_hr/kill_switch.py`, `custom_hr/app_settings.py`,
  `custom_hr/hooks.py` (hourly `expire`), `custom_hr/API.md`, `custom_hr/README.md`,
  `tests/test_phone_requests.py`. AI-assisted by Claude Code.

### The Desk's "Sent to your phone" panel (P183, third part)

- **Owner's go of 5 December 2026.** When Approve, Submit or Pay is refused on a computer or tablet with
  `sent_to_phone`, the Desk shows a panel instead of only the refusal sentence.
- **Decision:** the panel says to open the app on the phone and decide there; shows the state from
  `phone_request_status`, asked every 5 seconds only while it is open and the request waits; offers Send again and
  Cancel (the server's answer, such as the 30-second rule, is shown in the panel); on done it closes and reloads the
  document. The refusal now also carries `phone_request` (`doctype`, `name`) so the browser knows the document; the
  Desk script reacts to the code only, so every other refusal behaves as before.
- **Why:** the refusal's sentence alone left the person guessing whether it worked and whether to press again.
- **Where:** `docs/guides/device-and-presence.md` (guide; no manual step: a panel in the Desk, nothing done by hand); `public/custom_hr/phone-request-20261205.js`, `custom_hr/hooks.py` (`app_include_js`),
  `custom_hr/phone_requests.py` (`name_document`), `custom_hr/presence.py` (`require_phone`),
  `custom_hr/API.md`, `tests/test_phone_request_panel.py`, `tests/test_phone_requests.py`. Not tried in a real
  browser yet. AI-assisted by Claude Code.
### Several documents approved together send two alerts, not one each (P183, fourth part)

- **Owner's go of 5 December 2026.** Selecting several documents in a list and approving them together on a
  computer sent one alert each, so the phone buzzed once per document.
- **Decision:** each document keeps its own Phone Approval Request and its own item in `phone_pending`, decided
  separately as before. The person's requests are counted in a window of `BUNDLE_SECONDS` (10, fixed in code: a
  mechanism, not an admin setting) from the first. The first is alerted at once, exactly as a single document
  always was. The second sends one alert that says only that several wait: `about` = `approvals`, `mark` = the
  person's mark for the word "several" (no document). The third and later send nothing. The alert still carries
  only `kind`, `about`, `mark`, `seq`, `needs` and `sound`. The app opens its pending list for `approvals`.
- **Why two alerts and not one:** one alert would mean holding the first back until the window ends. A first
  version did that (the queued job slept, then read the other jobs' rows). It was replaced before it reached test:
  a single document would arrive seconds late, a sleeping job holds a worker, and inside one database transaction
  the job cannot see rows other jobs save later, so on the real database it would have counted one. A counter in
  the cache needs none of that. Without the cache each document is alerted, as before this rule, never none; a
  counter that lost its end time gets one again.
- **Added 6 December 2026 (the developer's question on #225):** every one of these alerts leaves only after the
  job's request is saved for good (`_after_commit`), so a phone that reads its pending list the moment the alert
  arrives always finds the document. A job that is rolled back sends nothing.
- **Not changed:** the 30-second rule per document, `phone_request_resend` (one document, its own mark), cancel,
  the kill switch and expiry.
- **Where:** `docs/guides/device-and-presence.md` (guide; no manual step: the server counts and sends); `custom_hr/phone_requests.py` (`_count`, `_alert`, `push_bundle`), `custom_hr/API.md`,
  `tests/test_phone_requests.py`. No call changed shape; the contract fingerprint is unchanged. Unit tests only:
  the real cache and a real phone are not tried. AI-assisted by Claude Code.

### The kill switch on the server: "End all other sessions" (P183, first part)

- **Owner (4 December 2026):** one button in the phone app ends every other session; the phone stays signed in; a
  tablet stays blocked until the admin allows it again; recorded, the admin alerted. **Owner's go of 5 December
  2026** for the server side.
- **Decision:** two calls for the phone app, both only from the key phone (`phone_only` otherwise):
  `my_sessions` (the person's other sessions on this site: device class and times, never an address) and
  `end_other_sessions` (once per request ID). Ended are every session not on the key phone: QR sign-ins, the
  tablet, an Apple sign-in and any session with no device. An Apple sign-in never counts as the phone here, even
  while the owner's Apple switch is on, because it is one of the sessions the kill switch is for.
- **How it ends them:** at once in the ERP's sign-in registry (each browser is signed out at its next request); a
  job revokes the other devices' app tokens; the sign-in service is asked to end them in every application and to
  block the tablet's key (its new command `end_other_sessions`). Until the sign-in service knows that command, it
  ends the second devices only, and the answer says what was not ended (`not_ended`), with a serious alert to the
  admin, so nothing is passed over in silence.
- **Why no setting:** which sessions end is the product's rule, not an operational choice.
- **Not built yet (same item):** the sign-in service's half of the command and the tablet block; the push when
  Approve is pressed on a computer and `phone_pending`; cancelling the requests those computers started.
- **Where:** `docs/guides/device-and-presence.md` (guide; no manual step: two buttons in the app, enforced by the server); `custom_hr/kill_switch.py`, `custom_hr/api.py`, `portal/sso.py` (`other_sessions`,
  `end_other_sessions`), `portal/mobile.py` (`end_other_tokens`), `custom_hr/signin_service.py`,
  `custom_hr/API.md`, `tests/test_kill_switch.py`. The contract fingerprint is renewed (two calls added, nothing
  changed for an existing app). No new library. AI-assisted by Claude Code.

### The admin decides who sees which application; a failed webmail sign-in leads back to the Desk (P189)

- **Owner (5 December 2026), after a colleague on a thin client opened Mail without a mailbox:** "the person shouldn't
  see the apps he has no access. thats a clean setup i would call"; "panel should always be visible no matter what";
  and, when I asked for a list of who has a mailbox: "let admin decide that. he keeps changing that. you should build it
  in generic way".
- **Why:** the Desk listed Mail for everyone; opening it took the whole window to the webmail, whose failed sign-in has
  no way back, and the browser's own login box appeared over the mail page.
- **Decision:** a screen **Desk App Access** (System Manager): per application (Mail, Chat, Drive, DMS, Cameras) the
  roles that see it. No row: everyone sees it (so nothing changes until the admin acts, and no list is needed at
  release). System Manager and Administrator always see everything. The webmail's error page gets **Back to the Desk**
  with an automatic return after 8 seconds. The thin client's browser stops showing the login box (rule `AuthSchemes`),
  and Alt+Home is the keyboard way home. A sign-in window cannot keep the Desk's bar: the mail sign-in needs the whole
  window. **Replaced the same day:** a first version with a "Can use Mail" tick on each user (a list the owner would
  have had to give).
- **Where (SOP, guide):** `docs/sop/joiner-access.md`, `docs/guides/desk-portal.md`; register MAIL-4b.

### Downloads on a thin client are saved into the person's Drive folder (P190)

- **Owner (5 December 2026), "go B", and again after a colleague could not use a download on a thin client:** "fix
  mail as well as the download"; reports and ledgers from the business system count as much as mail and chat files.
- **Why:** the thin client's browser downloads into memory and shows "Download started. To see it, press Esc"; the file
  cannot be opened and is lost at the next start.
- **Decision:** a small helper on the machine (127.0.0.1 only, answers only the Desk's own address) lists finished
  downloads; the Desk page hands each to a hidden Drive page, which saves it in the person's Personal space, folder
  `Downloads`, with that person's own sign-in; the helper then removes the file. Nothing runs on computers whose
  helper does not answer. A name already taken is never overwritten.
- **Not caught:** a download that never reaches the browser's download folder, and files over 512 MB.
- **Where (SOP, guide):** `docs/guides/desk-portal.md`; register DRIVE-7a; no manual step: nothing to operate.

### Frappe's MCP endpoint is off (P187)

- **Decision (owner, 5 December 2026):** "go, switch it off on test first".
- **Why:** upstream switches it on by itself; a desk user's token would let an AI tool read, change and run things as
  that person, and send what it reads to the tool's provider. Nothing of ours uses it. AI access, when designed, starts
  read-only and separately limited (roadmap).
- **Where:** `bootstrap.configure` (install and migrate); register FRAPPE-MCP; no manual step: applied by code at install and migrate. Tried on the test site: answered a
  signed-in desk user before (13 tools listed), 404 after; Desk and an ordinary ERP call unaffected. Advisories: none
  involved; a setting only.

### Mail starts no sign-in while the Desk keeps it hidden (P180)

- **Owner (5 December 2026):** "go", for the fault found that morning: after a reload of the Desk, opening Mail could
  show its sign-in page instead of the mailbox.
- **Why:** the Desk loads Mail hidden for the unread number. The hidden page asked to sign in and the Desk held the
  request; a reload lost it, while the webmail's 30 s guard against sign-in loops refused another. Reproduced on the
  test site with webmail 1.21.2 and 1.22.1.
- **What:** inside the Desk a webmail page that loads hidden starts no automatic sign-in and does not start one when shown
  (the Desk reloads it when opened, and that page signs in; a first version that woke on being shown raced the
  reload and the loop guard refused the second page). The loop guard itself is unchanged.
- **Where (SOP, guide):** `docs/guides/mail.md`; register WEBMAIL-1; no manual step: nothing to operate.

### The mail server waits for the sign-in service when it starts (P57)

- **Owner (5 December 2026):** "go for mail server start-up fix".
- **Why:** after a restart of the test host the mail server asked the sign-in service two seconds before it was up, and
  no one could sign in to mail until it was restarted by hand.
- **Decision:** wait up to five minutes, then start anyway (mail must keep arriving) and restart once the sign-in
  service answers. Container start order cannot say this: the two run as separate stacks.
- **Where:** `deployment/stacks/mail.compose.json`; register MAIL-4a; no manual step: it happens at every start.

## 2026-12-04 (files, links, phone approvals, numbers, vendors, letters)

### Release order for the plan of 4 December (P181 to P186)

- **Owner (4 December 2026):** "lets keep 1 to 4 in first release. they're closely related, rest in next release", "go".
- **First release:** (1) phone approvals, kill switch, number check; (2) Drive storage and the link page; (3) chat
  files and Drive in the app; (4) mail, then ERP attachments. **Next release:** (5) vendor page and history;
  (6) letters; (7) combined view by contact. Our server part starts on 5 December.
- **Why:** steps 1 to 4 depend on each other: chat and mail links need the Drive rules and the link page.
- **Considered:** steps 1 to 3 only in the first release (the agent's proposal), set aside by the owner.
- **Replaces:** the same day's "short vendor page on the phone in the first release".
- **Where (SOP, guide):** no manual step: release planning; each part has its own entry below.

### Drive is the one home for files; communications carry links (P181, P17, P20, P73, P74, P86, P106)

- **Owner:** no real files outside Drive as far as possible; links, not copies; a full document goes by email only
  where legally required to assert our rights (**not negotiable**); every size goes as a link; chat photos, videos
  and files are stored only in Drive with a link; only pictures of documents go to Paperless; Drive is in the app's
  first release under More; no photo section and no Immich for now.
- **Agent proposals, owner "go":** the server refuses other upload routes; legal copies only to outsiders with a
  listed reason; the mail archive keeps the untouched original; 5 GB default personal quota.
- **Accepted copies:** the mail archive, backups, a recipient's own copy, a phone's waiting queue, Telegram's servers.
  Paperless's own copy is not yet solved (P181).
- **Replaces:** "photos sent in chat are kept by the chat server" (29 November); the 200 KB mail threshold (P17,
  24 November).
- **Where (SOP, guide):** `docs/guides/files-and-links.md`, `docs/sop/legal-copy-by-email.md`.

### Links go through our own page, expire, and leave proof (P182)

- **Owner:** our own pages; every link expires after an admin-set time, inside the company too; one line in mail says
  how long it is valid; IP addresses are logged and the page says so; ordinary files need no password or code,
  sensitive ones a one-time code.
- **Agent proposals, owner "go":** 30-day default, a locked sent version and send record kept 7 years, one link per
  recipient, code 10 minutes and 5 tries.
- **Why:** passwords through a second channel are a hassle; a number or address as password is an open secret.
- **Where (SOP, guide):** `docs/guides/files-and-links.md`, `docs/sop/legal-copy-by-email.md`.

### Approvals end on the phone, and a kill switch ends every other session (P183)

- **Owner:** restates P172 (verify, approve, pay only on the phone); a computer's approve pushes that item to the
  phone; a kill switch in the app ends all other sessions at once; a tablet stays blocked until the admin allows it.
- **Agent proposals, owner "go" or "i agree":** no computer approvals for administrators; the flow's exceptions.
- **Where (SOP, guide):** `docs/guides/phone-approvals.md`, `docs/sop/lost-phone-end-all-sessions.md`.

### Mobile numbers are checked by reverse SMS to a company SIM; vendors onboard from a QR (P184)

- **Owner:** reverse SMS for our own people, who install our app first; also for vendors from a web page and QR; the
  spare company SIM is used.
- **Agent proposals, owner "go":** in-person call as the staff fallback (Telegram would mean installing it); public
  and personal vendor QR using the existing onboarding forms.
- **Considered:** Telegram sharing for staff; SMS codes sent by us (not wanted); rented numbers without paperwork.
- **Replaces:** the open replacement of the WhatsApp sign-up code (P178, P82).
- **Where (SOP, guide):** `docs/guides/number-verification.md`, `docs/sop/number-check-and-sms-receiver.md`.

### Vendor page on ERPNext's own overview; one history without AI; one view per contact (P185, P186)

- **Owner:** do not redo what ERPNext does; chosen roles see all company mail with a vendor (choice B); one dated list
  of mail and chat, starting without AI; later one view per contact on phone and computer, phone first, outsiders
  first, next release.
- **Considered:** AI summaries on our server or outside (later only if needed); changing Element or Bulwark.
- **Where (SOP, guide):** `docs/guides/vendor-and-contact-view.md`; no manual step: screens, not built.

### All paper correspondence goes through the system (P21)

- **Owner:** letters are drafted, submitted, verified, approved, signed with the company digital signature certificate
  and sent by the system; replies are scanned and pinned; every party tracked; legal letters attached in full,
  routine ones linked; physical originals only where law or the recipient requires; letters are a third channel.
- **Where (SOP, guide):** `docs/guides/correspondence.md`, `docs/sop/correspondence-paper-exceptions.md`.

## 2026-12-04 (later)

### Accounts, CRM and Setup open their own home page, headed with the menu name (P179)

- **Decision (owner, 4 December 2026):** "lets change the home page name from 'Accounting' to 'Accounts'", with the
  reason on record, and the same pattern for CRM and Setup ("go").
- **Why:** to look consistent. Assets, Buying, Manufacturing, Projects, Quality, Selling, Stock and Support open a home
  page carrying the module's name. Accounts alone showed another name ("Accounting"), which is not in its menu; why
  ERPNext named it so is not known. Setup's home was named "Home" (replaced the same day by a jump to Company, now
  undone), and CRM opened straight on Lead although ERPNext ships a CRM home.
- **How:** in our add-on only (register FRAPPE-5).
- **Where (SOP, guide):** `docs/guides/desk-portal.md`; no manual step: nothing here is done by hand (P162).

## 2026-12-04

### The Desk keeps the Frappe left pane, one menu section is open, and four icons show what waits (P179, P180)

- **Decision (owner, 4 December 2026):** the left pane must not disappear inside the Desk; opening one section of the
  Frappe menu closes the others; Mail, Chat, Approvals and Tasks get icons on the top bar, seen from every
  application.
- **How:** the pane is kept on computers only (phones keep the framework's drawer). Mail and Chat count in their own
  pages with the person's session; the Desk loads them hidden on computers, and still never signs in for a hidden
  page.
- **Also fixed:** the module list's entries did not respond: our script rebuilt the open list on every frame.
- **Where:** `public/module-header-*.js`, `www/place_holder.html`, `portal/desk.py` (`counts`),
  `integrations/chat/web-module/index.js`; guide `docs/guides/desk-portal.md` (added with the work items). AI-assisted by Claude Code.
### Phone title arrow, editor corner and file name, Insights upgrade tour (P179, P180)

- **Owner (4 December 2026):** "go, both", on: the editor's right ✕ missing on phones; the file name to move to the
  bottom, left of "Filter mode", on desktop and phone; ERPNext's title arrow on phones showing a hand but doing
  nothing; Insights.
- **What:** the editor's right corner keeps room for both Drive's ⋮ and the ✕; the editor's own file name element is
  moved (not copied) into the bottom bar, left of the filter box in spreadsheets and left of the language and zoom
  group in text documents and presentations, shortened with "…"; renaming stays the editor's own. On phones a tap on
  the title's arrow presses the title. Insights' upgrade tour no longer opens by itself; its sidebar card still
  opens it.
- **Insights phone menu:** asked for the single indented list; Insights' phone menu has one level already (every
  screen is one tap), so nothing was built.
- **Where (SOP, guide):** `docs/guides/desk-portal.md`, `docs/guides/office-editor.md`,
  `docs/guides/insights-and-website.md`; registers OFFICE-1, INSIGHTS-4; no manual step: nothing to operate.

## 2026-12-04 (mail)

### Stalwart 1.1.1 to 1.2.3: two high-severity flaws on a public component (P163)

- **Decision (owner, 4 December 2026, "do this"):** take up the mail server's security fixes next. The pin moves to
  `v1.2.3` by digest, on top of the prepared 1.2.2 change (same role-permission step, Exchange kept off).
- **Why:** the daily watch: GHSA-3v65-6jq9-v3hw (memory exhaustion through PDF attachment text extraction) and
  GHSA-7hw7-gq2q-796x (through inbound DMARC and TLS reports), both unauthenticated and high, with two medium ones;
  all fixed only in 1.2.3.
- **Checked:** 1.2.3 release notes: no new upgrade step; `archiveDeletedItemsFor` is renamed
  `archiveDeletedEmailsFor` (we set neither); licence unchanged (AGPL-3.0-only or the vendor's SEL).
- **Where:** `deployment/stacks/mail.compose.json`, `deployment/upstream-watch.json`, register MAIL-1; no manual
  step beyond the release's own (see P163). AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the upgrade steps are the release's own (P162).

## 2026-12-03

### A company Telegram bot is the channel for short communication with outsiders (P178; replaces WhatsApp)

- **Decision (owner, 3 December 2026), a priority before the trial run:**
  1. Only a company Telegram bot; outsiders use Telegram. It is the default channel for short communication with
     all outsiders, built into the ERP workflow: alerts, consents and notifications go through it, and the room
     members of the department are alerted and can respond.
  2. Matrix stays the internal chat. Employees use no personal numbers for outside communication, and project
     people do not engage outsiders.
  3. Each head-office department that deals with outsiders has two rooms: internal, and an outside room with a few
     selected employees.
  4. An outsider's phone number is authenticated at first contact, and the conversation is one permanent thread.
  5. Who gets into which room is properly controlled. The outsider does not see which employee wrote; inside the
     company everyone in the room does.
- **Accepted from the agent's proposals (owner "go"):** routing by the ERP record with a front desk room for unknown
  or doubtful contacts; one membership list in the ERP; outside rooms not filled from designations; edit and delete
  by employees for 15 minutes; an ERP log nobody can edit; consent by button; mail as the fallback. Details and
  settings: [the guide](guides/outside-communication.md).
- **Why:** one place for outside messages that the company keeps and answers as a team, with a verified number, no
  charge per message from Telegram's bots, and no staff phones involved.
- **Accepted with the choice:** people without Telegram must install it; the bot cannot write to someone who has not
  started it; Telegram's servers can read bot chats; Telegram was blocked in India for some days in June 2026, so
  mail remains the fallback.
- **Considered and set aside:** WhatsApp through Meta's API; `mautrix-telegram` with employees' own accounts or one
  shared business account (one chat room per outsider, not one department room with threads); a website chat with
  Telegram login; SMS or mail ways in for people without Telegram.
- **Replaces:** WhatsApp as the outside channel (22 and 27 November 2026), including the WhatsApp sign-up code
  (P82; its replacement is open) and the planned `frappe_whatsapp` wrapper, which was never built. P04 is closed as
  superseded.
- **Not built.** The software for the bot and connector is not chosen. *(5 December 2026: the first part is built
  with no new software, on Frappe's `requests` and the existing chat bot; see the entry of 2026-12-05.)*
- **Where:** `docs/guides/outside-communication.md`, `docs/sop/outside-communication.md`, P178. AI-assisted by
  Claude Code.

### The ONLYOFFICE logo sits at the left and opens the notices (P61)

- **Owner (3 December 2026):** "we keep onlyoffice logo on left on top bar just above save icon and link the notices
  to that logo", then "go logo". Replaces the logo at the far right with no action (P42).
- **Licence:** the 10.0.0 source's terms no longer contain the older clause to retain the product logo; earlier
  entries that say the licence requires the logo describe older terms. They require notices, a dated modification
  notice and a clearly accessible, prominently visible way to them; no trademark rights are granted. The logo is
  kept as that way in. Not legal advice.

*Where:* `docs/guides/office-editor.md`, `integrations/onlyoffice/editor-wopi.ejs`. AI-assisted by Claude Code.

### ONLYOFFICE's date-filter fault is corrected in the editor, not left to people's habits (P61)

- **Owner (3 December 2026):** relying on people to clear filters or to make views correctly is a "deal breaker";
  "go" for correcting the fault itself.
- **What:** one statement of ONLYOFFICE's built spreadsheet script is corrected when the editor starts
  (`integrations/onlyoffice/patch_sdkjs.py`, register OFFICE-8). Automatic private views stay. Replaces, once
  released, the practice of clearing filters before upload (entry below).
- **Measured on the test host:** with the correction, uploaded date filters (table and sheet; by year, month, day,
  hour, minute, second), automatic and hand-made views, date filtering in the shared and in a private view, reopening,
  and two people at once all saved with no server error; the files' own filters were unchanged. A second correction
  (owner, same day) keeps the time of day in view copies of filters by hour or finer; measured the same way.
- **Same release, owner's layout points:** the tabs start at the left edge; the editor's own ✕ closes the file (it
  did nothing before) Drive's ✕ is no longer shown on the editor
  screen (a file that never loads is left with the browser's Back); Drive's ⋮, larger, sits between
  the file name and that ✕. All editors.

*Where:* `docs/guides/office-editor.md`, `docs/sop/spreadsheet-upload.md`, `integrations/onlyoffice/patch_sdkjs.py`,
`integrations/onlyoffice/editor-wopi.ejs`, `integrations/drive/workspace.js`,
`deployment/stacks/editor-onlyoffice.compose.json`. AI-assisted by Claude Code.

### Spreadsheets are uploaded with their filters cleared, and the need is re-checked at every editor update (P61)

- **Owner (3 December 2026):** "the problem is coming only when upload an excel file with filters on. so we make it a
  practise to remove filters before uploading", and a watch on whether this still holds after an ONLYOFFICE update.
- **What was found:** on the test host, a copy of a failing workbook and made-up files reproduced it. The trigger is
  an active **date** filter on a sheet, plus a new sheet view on that sheet: the server cannot save. Our automatic
  private views create that view. Number and text-value filters saved normally. A date filter set in the shared view
  inside the editor has the same effect as one that arrived with the file.
- **Decision:** clear all filters before uploading ([SOP](sop/spreadsheet-upload.md)). The private views stay as
  they are for now. A new editor image fails the tests until `tools/onlyoffice_filter_check.py` has been run and its
  result recorded (register OFFICE-8).
- **Not done:** no change to the editor page or to production. Not creating a view automatically on a date-filtered
  sheet is a possible next step, for the owner to decide.

*Where:* `docs/sop/spreadsheet-upload.md`, `docs/upstream-customizations.md` (OFFICE-8),
`docs/guides/office-editor.md`, `tools/onlyoffice_filter_check.py`,
`integrations/onlyoffice/filter-view-check.json`, `tests/test_onlyoffice_filter_check.py`. AI-assisted by Claude Code.

## 2026-12-02

### Device and presence security: approvals on the phone, a face for re-keying, sign-in tied to attendance (P172)

- **Owner (2 December 2026), after a review of his own four proposals and an outside review he brought in:** the
  rules below. They answer the developer's question K6 ("a new fingerprint destroys the app's key: full approvals
  again, or a quick re-key?"), which showed that the key alone cannot tell a person from someone they lend their
  phone or laptop to.
- **Devices:**
  - one phone per person, holding the app's own key, with a fingerprint for every use;
  - a **tablet with its own key** only for top executives, case by case, decided by the admin; laptops, desktops
    and thin clients sign in by QR code from the phone, one at a time;
  - **fixed rule in code:** "submit" works on any signed-in device; **verify, approve and pay work only on the
    phone**, and another device sends the person to their phone;
  - one admin setting, off by default: "a second device works only on the phone's network" (tethering counts as
    the same network), checked every 15–30 minutes (default 15);
  - a second device's idle timeout is 15–60 minutes (default 30, owner-only), with a hard cap of 4 hours that the
    ERP enforces;
  - **Apple group (temporary):** members of the Apple group, who have no app key yet, may verify, approve and pay from their iPhone's Apple
    sign-in until the ERP Mobile iPhone app exists (owner, 2 December 2026). This is temporary and ends when the iPhone
    app ships; each such approval is recorded as "apple-signin".;
- **Fingerprints and re-keying:**
  - a fingerprint added to the phone destroys the key (`android-key` with invalidation on biometric enrolment);
  - a new key is made only online, decided by the server, after a live face match against the registered photo
    with a random cue (blink, turn), **and** the project manager's confirmation in the app;
  - at enrolment the witness has other people's fingerprints removed from the phone and records that it was done.
- **Presence:**
  - photo self check-in for everyone, from the key phone, signed by its key; the option of a check-in without a
    photo, and the site face switch for it, are removed; at a Poor GPS site a check-in without a location stays
    allowed, always with the photo and the face match (owner, 2 December 2026);
  - the daily photo self check-in also carries a one-second random cue (blink, turn): online, the server issues a
    single-use cue (setting `check_in_cue_seconds`, default 30, range 10–120, owner-only) and the payload is signed
    by the key. **Offline check-in is accepted** (owner, 2 December 2026): the phone keeps the photo, the capture
    time and the app's own cue (`cue_offline`), signed by the key, and the server matches it on reconnect, or it goes
    to an approver;
  - after a grace window from the shift start (admin setting, default 60 minutes, range 15–240), a person without a check-in today cannot
    submit, verify, approve or pay;
  - promoters are exempt from check-in, and from the two rules above and below, by an admin control (exempt by
    default); every change is logged and shown to the admin;
  - a person absent or on leave who acts in the system that day: sessions end and the day's work is flagged at once,
    and the project manager and HR are alerted; the key is suspended **only after HR confirms** (owner, 2 December
    2026; replaces "suspend at once");
  - an own check-in counts by its capture time once it arrives; "checked in, waiting to sync" (including a Poor GPS
    check-in waiting for the approver) counts as checked in for the grace cut-off and the absent-day rule;
  - own check-ins are matched **on the server** (online at once, offline on reconnect). **Ordinary staff phones hold
    no face data at all**; the face files are only on the phones of people who mark or register teams (owner,
    2 December 2026, replacing "the phone matches the person's own face offline");
  - **work from home** is requested and approved together with the leave application; on those days the check-in
    is taken away from the site (photo required, location recorded); supervisors cannot have it, and a
    supervisor's work while on leave without it is flagged;
  - work from home needs no delegation; leave for an approver goes to the delegation matrix.
- **Records and consent:** every approval records the phone, the session and the network; the face attendance
  agreement becomes version 4 (approved by the owner, in force from 2 December 2026) (the face also serves re-keying and self check-in); everything done with a person's
  key is that person's; the rules apply by role (a worker who only marks attendance has the check-in and the
  fingerprint rules).
- **Why:** sharing an account was possible in three ways: a second fingerprint on the phone, a signed-in laptop
  kept awake, and a phone handed over after the morning check-in. Approvals on the phone close the laptop route,
  the face at re-keying closes the fingerprint route, and tying the right to work to the day's check-in closes the
  absent-day route. **The honest limit:** a person who is present and willing can still lend their phone with their
  own fingerprint; the answer to that is accountability (the SOPs and the agreement say so), not more technology.
- **Considered and set aside:**
  - **Bluetooth pulses between phone and laptop during a session:** web browsers cannot scan Bluetooth in the
    background (Safari and Firefox have no Web Bluetooth, Chrome needs a click for each connection), many office
    desktops have no Bluetooth, and phone makers' battery savers stop background scanning; the QR sign-in already
    checks closeness once, at sign-in.
  - **A live face check on every approval:** too much for executives who approve often; moving approvals to the
    phone does the same job.
  - **A quick re-key on a face match alone:** the person can add a friend's fingerprint and then pass the face
    match themselves; hence the project manager's confirmation as well.
  - **Full approvals again for every re-key** (the 26 November plan): replaced by the face match and the project
    manager's confirmation.
  - **"Last sign-in wins" across all devices:** replaced by a phone slot that a laptop never pushes out and one
    slot for a second device.
- **Outside review (summarised):** it agreed with the phone binding and the attendance link, found the Bluetooth
  pulse unworkable, proposed confirming actions on the phone and a hard session cap, and pointed out that a face
  match at re-keying does not stop a friend's fingerprint added beforehand. Its engineering notes for the phone app
  (load the face model only when the camera opens, a separate key for the face gallery, no face data on an ordinary
  staff phone) go to the app's developer.
- **Where:** SOPs [enrolment and re-keying](sop/app-key-enrolment-and-rekey.md),
  [second devices](sop/second-devices.md), [work from home](sop/work-from-home.md) and
  [promoters exempt from check-in](sop/promoters-check-in-exemption.md); the agreement
  [version 4](sop/face-attendance-agreement.md), approved by the owner and in force from 2 December 2026 (its
  check-in sentence corrected the same day by the owner: the photo is compared on the server, since ordinary staff
  phones hold no face data); the guide [roles and access](guides/roles-and-access.md).
  The server rules are still to be built (P172). AI-assisted by Claude Code.

### Device and presence security, the business system's rules: approvals on the key phone, work tied to the day's check-in (P173 for P172)

- **Owner's go of 2 December 2026** for the P172 server build on the test site, with his answers of the same day
  (D1: a check-in counts by its capture time, also while it waits to sync; D2: sessions end and the day is flagged at
  once, the key is suspended only after HR confirms; the replaced D3: with a signal the server matches the own
  check-in and ordinary staff phones download no face files, offline it is matched on arrival and an unmatched one
  goes to an approver; Apple-group members approve from their Apple sign-in until the iPhone app; agreement version 4
  in force).
- **What the business system does:**
  - keeps the sign-in service's claim `unformat_device` on every session it makes (and on the phone app's tokens, from
    the sign-in they came from); a missing or other value is no device, never the phone;
  - refuses verify, approve and pay (`phone_only`) on anything but a `phone` session, in every call of our modules and
    on every route that moves a workflow state by a decision or submits a payment document, and in the request that
    queues such work for a background job (bulk workflow approval, the submission queue, bulk submit, paying document
    methods, Data Import, an Auto Repeat that submits payments); submit works on any signed-in device;
  - refuses submit, verify, approve and pay without a check-in today after the grace window (`no_check_in`), counting
    an own check-in waiting for an approver or waiting to sync on the key phone (shown, signed, with the request);
  - on activity on a day absent or on leave: ends every session (and asks the sign-in service to end the second
    devices'), lists the day's documents on a Presence Incident and tells the project manager and HR; HR (or the
    admin) suspends the key (Suspend) or clears the day (Clear), with a reason; a suspension is lifted with a reason;
  - photo self check-in everywhere, from the key phone, signed by its key, with the server's single-use random cue
    online and the app's own cue offline (recorded, always to an approver); the two site switches are removed and the
    sites are migrated (`photo_check_in_everywhere`); at a Poor GPS site a check-in without a location stays allowed;
  - second devices: one at a time; idle time and a hard cap enforced by the business system (authentik has no idle
    time); the network rule compares each second device's address with the key phone's signed heartbeat;
  - promoters exempt by the admin's Promoter Exemption list (exempt by default), every change logged and alerted;
  - Apple-group members (the group named in the ID token's `groups`) count as their key phone while the owner's switch
    `apple_signin_approvals` is on, each action recorded as `apple-signin`; with an Apple sign-in a payment is approved
    or paid only up to `apple_pay_limit` (default ₹25,000, admin, 0 to ₹10,00,000; a payment that is not one amount
    needs the key phone), the person is told on their devices each time, and the owner gets the day's list every
    morning (owner, 2 December 2026, AP1 to AP3);
  - a face is registered only under agreement version 4 (`agreement_outdated` otherwise).
- **Why:** the decision "Device and presence security … (P172)": the key alone cannot tell a person from someone
  they lend their phone or laptop to. Checked where a person's own request acts, never on the system's work, as P118.
- **Chosen defaults** (operational values, the owner's rule; settings with ranges): grace 60 minutes (15–240), cue 30
  seconds (10–120, owner), network check 15 minutes (15–30), idle 30 minutes (15–60, owner), cap 4 hours (1–4,
  owner), the day's start 9 for a person without a shift (0–23).
- **The sign-in service's interface** (its CONTRACT.md section 8, branch `p173/signin-devices`): the claim and
  `auth_time`; the access check of the application `app-keys-commands` (suspend, lift, end the second devices;
  answered `passing` only, a suspension confirmed on the person's `app_keys_suspension`) with the issuing account; the phone key's public key (`public_key_spki`). The heartbeat is not
  signed by the key (a fingerprint at every signature): the phone's own sign-in authenticates it, and the server
  compares the addresses its own proxy sees.
- **Limits:** a present and willing person can still lend their phone with their own fingerprint; an Apple Passwords
  key is on all the person's Apple devices; the device is the sign-in's label, not the key's signature on each action
  (a copied phone session carries it); the heartbeat proves only the phone's sign-in.
- **Where:** the guide `docs/guides/device-and-presence.md`; the SOPs "second devices", "enrolment and
  re-keying", "promoters exempt from check-in" and "work from home" (they are in P172's records pull request,
  not in this branch yet) and
  the agreement [version 4](sop/face-attendance-agreement.md); the guide
  [device and presence](guides/device-and-presence.md); `custom_hr/presence.py`, `presence_rules.py`,
  `presence_hooks.py`, `signin_service.py`; `custom_hr/API.md`. AI-assisted by Claude Code.

### A site's boundary is walked as a polygon, by the admin or someone the admin invites (P177)

- **Owner (2 December 2026):** "Set this site's place here" for the admin, with delegation "to someone by a token",
  and: "geofence is not just a point. its peripheral coordinates of very large area. the person has to travel and
  record multiple points".
- **What:** a site may carry a **boundary**: the points of its edge, recorded in the order they were walked (the
  closing side implied). A check-in is inside when it falls in the polygon or within a GPS-error margin of its edge.
  A site without a boundary keeps the point and radius rule. Recording is a session: start, add points, close. The
  server validates (at least three points, each accurate enough, no side crossing another, an area within limits),
  saves the boundary, keeps the previous one in the session, and tells the site's project managers.
- **Who records:** the admin, or the holder of an **invitation token** the admin issues to one named person for one
  site: single use (one recording session), it expires (24 h by default, 1–72 h) and can be cancelled. The holder
  records with their own app and key. Only the token's hash is kept. A boundary set less than 24 h ago (a setting)
  can be changed only by the admin.
- **Why:** construction sites are large and irregular; a centre point and a radius either lets in the road outside or
  shuts out a far corner. Walking the edge on site is more accurate than typing coordinates, and the person who knows
  the site (the site engineer) can do it without admin rights.
- **Rejected:** a radius per site only (too coarse for large sites); drawing the polygon on a map in the website
  only (map imagery is often out of date for new sites; kept as a possible later addition for review); a standing
  "boundary editor" role (an invitation per site keeps the right narrow and recorded).
- **Signed once, at close (N16, agreed with the developer):** the phone signs the whole recording with its key
  (one fingerprint, not one per point); the server verifies it against the person's enrolled phone key and that the
  signed points are exactly the ones it received. Without P173's key lookup on the server, closing fails closed
  (`signature_unavailable`). The app's screen is the developer's (API.md "Site boundary").
- **Where:** `custom_hr/site_boundary.py` (rules), `custom_hr/site_boundary_service.py` (calls),
  `custom_hr/domain.py` (`validate_location`, `own_location`), the four Field Site Boundary DocTypes,
  `custom_hr/API.md` ("Site boundary"), `custom_hr/README.md` (settings), [guide](guides/site-boundary.md),
  [SOP](sop/site-boundary.md). AI-assisted by Claude Code.

### Thin clients: graphics firmware in the image and a "show messages" boot entry, after the first office PC (P166)

- **What happened:** the first office PC (a 9th-generation Intel desktop with UHD Graphics 630, UEFI) loaded the whole
  image and then showed nothing more. **Cause:** the default `drop_module_dirs` removed `kernel/drivers/media`, which
  holds `cec.ko`; every real graphics driver (i915, xe, amdgpu, radeon, nouveau) needs it through
  `drm_display_helper`, and depmod drops a missing dependency without an error, so the driver could not load. Debian's
  kernel has no `simpledrm`, only the firmware frame buffer (`efifb`), which the kiosk compositor cannot use; so no
  screen. The virtual machines never showed it: their display drivers do not need `cec`. The `resolvconf` and
  `network/interfaces` lines on the PC's screen appear in every working virtual-machine boot too: live-boot writes
  the start-up network settings into those folders, assuming resolvconf because `/etc/resolv.conf` is a link to
  systemd-resolved. Harmless; the image now has the folders, so the lines are gone.
- **What changes:**
  - `drop_module_dirs` now drops only the TV, radio and camera parts of `kernel/drivers/media` and refuses `cec`,
    `rc` and `mc`, and the graphics, ACPI, platform, I2C and video folders; before dropping, the build reads Debian's own
    module dependency list and stops when a driver the thin client needs depends on a dropped module;
  - the default `firmware_packages` add Debian's `firmware-intel-graphics` (the display and power firmware of Intel
    graphics, such as the DMC files of this PC's generation) and `firmware-amd-graphics` (AMD cards show nothing
    without it);
  - the boot menu gets a second entry, **"Thin client (show messages)"**: no quiet start-up, systemd's status lines
    and every log line, the kiosk's own errors too, on the screen; still no login. The normal entry starts by
    itself after `boot.menu_seconds` (3);
  - `intel-microcode` and `amd64-microcode` may be added through `firmware_packages`; not in the default (owner).
- **Why:** a PC that stops at a blank screen must say why without a cable or a keyboard shortcut; and graphics that
  need firmware must not depend on which PC the office plugs in.
- **Tried** (`4dd57c2`, QEMU on the test VM): BIOS with standard VGA and UEFI with virtio graphics reach the kiosk
  (46 to 47 s); the "show messages" entry boots with its messages; a PC with only the firmware frame buffer (QEMU
  `ramfb`) gets no kiosk ("Found 0 GPUs"): Debian's kernel has no `simpledrm`, so the kiosk needs a working graphics
  driver, and the "show messages" entry says so on the screen. The image grows to 390 MB (graphics firmware and the
  media modules kept). No real Intel graphics in a virtual machine: the office PC is the test.

*Where:* SOP [thin-client image](sop/thin-client-image.md) ("When it goes wrong: a PC will not start": choose "show
messages" and photograph the screen); guide [thin clients](guides/thin-clients.md).

### Thin clients: every office PC, the test Desk, sign-in by phone only, Bluetooth firmware for every common chip (P166)

- **Owner (2 December 2026):** "dont limit to 1 trial pc"; the thin clients open the **test** site for now
  (production runs on the VPS); a USB security key "is not an option. it can be exchanged more easily than a
  personal phone"; "add firmware for all common chips, intel mediatek broadcom".
- **Every office PC:** the office's boot server answers any PC on the office network that starts from the network
  (`boot.allowed_macs` stays empty). A PC that should keep its own system puts its disk first in the boot order.
- **The boot server shares the phone system's server (P167)** without touching the phone system: Debian's
  `dnsmasq-base` runs as its own service (proxy-DHCP and TFTP only, never addresses), and the images are served by
  an nginx instance of its own, bound to the server's office address on a port of its own (`boot.http_port`),
  allowing only the office network. Where the host's firewall drops by default, each of the two services opens
  only its own ports in a chain of its own while it runs (`boot.firewall` `iptables`) and removes it when it
  stops; one command stops everything (SOP). TFTP transfers answer from a small port range (`boot.tftp_ports`).
- **Sign-in by the person's phone only:** a passkey on a USB key can be handed over or swapped unnoticed; a
  personal phone is not. The thin client offers Chromium's phone sign-in (QR code, then Bluetooth nearness) and
  nothing is built or advertised for USB keys. Allowing only phone passkeys is the sign-in service's rule, not the
  thin client's (it cannot tell a key from a phone): a separate item for the owner, for example authentik's
  WebAuthn settings for allowed authenticator types. Not changed here.
- **Bluetooth firmware:** the default `firmware_packages` are Debian's `firmware-realtek` (`rtl_bt`),
  `firmware-iwlwifi` (Intel `ibt-*`), `firmware-mediatek` (`BT_RAM_CODE_*`), `firmware-atheros` (Qualcomm `qca/`,
  Atheros `ar3k/`), `firmware-misc-nonfree` and `bluez-firmware`, all from the pinned snapshot (286 Bluetooth files
  in the image). **Broadcom:** Debian ships only the old BCM203x, the BCM43430 and BCM4345 (`bluez-firmware`) and one
  USB chip, 0a5c:6410 (`firmware-misc-nonfree`); it has no firmware for the common USB dongles (BCM20702, BCM20703),
  which run on their built-in firmware or not at all. Nothing is taken from outside Debian. **Licences:**
  non-free-firmware, each file under its maker's binary-redistribution licence as listed in Debian's copyright file
  (Intel, MediaTek, Qualcomm-Atheros, Cypress and Broadcom: redistribution allowed; Realtek's Bluetooth files under
  a "restrictive" licence that allows redistribution with Linux, as Debian does). The image is only served on our
  own office network; publishing an image anywhere else needs a licence review first. Wi-Fi firmware from the same
  packages is removed again, because the image has no Wi-Fi drivers (the network comes over the cable).
- **Size:** the system image grows from 332 MB to 355 MB (1.07 to 1.13 GB unpacked); the start-up image from 32 to
  34 MB.
- **Printers found on the office network:** the multifunction printer reports itself over IPP as an HP LaserJet
  MFP M437-M443 and offers PostScript and PCL but no driverless format (no PWG or Apple raster, no PDF), so its
  queue refuses jobs with "does not offer driverless printing"; the M126nw did not answer on the network and is a
  placeholder. Both are for the owner (P166); no HP driver is added.

*Where:* guide [thin clients](guides/thin-clients.md); SOP [thin-client image](sop/thin-client-image.md) ("The
office boot server": what runs there, how to stop it in one command, how a PC opts out).

### Thin clients: the first image, Debian live-boot with cage and Chromium, tried in a virtual machine (P166)

- **Owner (2 December 2026):** "all is go" for the trial: the office PCs start from the phone system's server, kiosk
  only, passkey by the phone's QR code, the two office printers by fixed address.
- **What:** `integrations/thinclient/` builds the image with `mmdebstrap` from a pinned Debian 13 snapshot
  (`snapshot.debian.org`, `20261201T000000Z`), so one profile and one commit give the same package versions. A PC's
  network boot gets iPXE (Debian's `undionly.kpxe` or `ipxe.efi`, same snapshot) over TFTP from a **proxy-DHCP**
  dnsmasq (the office router keeps handing out addresses and is not touched); iPXE loads the kernel and start-up
  image over HTTP, and Debian's **live-boot** (`fetch=`) loads the whole system into memory. `cage` shows one
  full-screen Chromium for an unprivileged user without a password or shell; no console, no login prompt, no
  debug shell; the browser profile is wiped at every start; a managed policy allows only the Desk's domain (and
  hosts the profile adds). CUPS sets up each printer by address as driverless IPP Everywhere; a printer that does
  not answer gets a placeholder queue that refuses jobs with a reason, and is tried again. BlueZ for phone sign-in (sign-in by phone
  only: next entry). Every operational choice (allowed hosts, printers, retry and
  clock waits, firmware, compression, boot paths, the PCs allowed to boot) is a profile setting with a default
  and a checked range (module README); the Desk address, the boot server and the printers' addresses are only in
  the private profile.
- **No extra font pack (owner, 2 December 2026: "no"):** only DejaVu and Liberation; Indian, Chinese and Japanese
  scripts show as boxes. `extra_packages` adds a font later if needed.
- **Why live-boot, not mkosi:** live-boot downloads the squashfs and keeps it **compressed** in memory (332 MB);
  mkosi's in-memory form is one initrd that the kernel unpacks **uncompressed** (about 1.1 GB for this system),
  which matters on a 4 GB PC; live-boot is part of Debian and comes from the same snapshot.
- **Packages:** `linux-image-amd64`, `live-boot`, `initramfs-tools`, `busybox`, `wget`, `zstd`, `systemd`
  (networkd, resolved, timesyncd), `dbus`, `cage`, `chromium`, Mesa's EGL and DRI drivers, `xkb-data`,
  `fonts-dejavu-core`, `fonts-liberation`, `tzdata`, `ca-certificates`, `cups`, `cups-client`, `cups-filters`,
  `bluez`, `firmware-realtek`; no "recommends", so no Avahi, cups-browsed or sound. Manuals, documentation and
  translations are left out (copyright files kept); unused kernel-module folders (sound, media, wireless,
  InfiniBand, ISDN, staging) are dropped.
- **Measured** on 2 December 2026 (commit `9744c9b`; test VM, QEMU with KVM, 4 GB, 2 processors, Intel e1000
  card, a virtual office network with its own router and the rendered dnsmasq and nginx):
  - sizes: system image 332 MB (xz), start-up image 32 MB, kernel 12 MB, 376 MB to download per start; 1.07 GB
    unpacked; boot loaders 0.1 MB (BIOS) and 1 MB (UEFI). Chromium 156.0.8078.114 from Debian's security updates.
  - start: legacy BIOS, image loaded 22 s and kiosk started 38 s after power-on; UEFI (firmware PXE, then
    `ipxe.efi` over TFTP, then iPXE over HTTP: the whole chain), 31 s and 47 s. Both include the 15 s clock wait,
    which ran out because the test VM cannot reach outside time servers. The virtual network is faster than a real
    one: on a 1 Gbit/s office network the download adds about 4 s, on 100 Mbit/s about 35 s.
  - memory two minutes after start, Chromium on one page: 2.9 to 3.0 GB of 3.9 GB available; the system image takes
    317 MB of it. Memory with the Desk, mail, Drive and chat open is still to be measured on the trial PC.
  - both printer queues listed (as placeholders: the test addresses do not exist), the screen shows only the
    browser; building takes about 7 to 9 minutes.
  - the branch's final commit (`22c4b5a`, after merging main) was built and booted again the same way: the same
    sizes, kiosk 50 s after power-on in both modes while the test VM was busier, 2.9 GB available; the boot
    server's files answered the office network (200) and refused anything else (403).
- **Not tried in the virtual machine:** a legacy BIOS PC's own PXE loading `undionly.kpxe` (QEMU's network card
  already carries iPXE, so it went straight to the HTTP step; the file itself was fetched over TFTP and checked),
  and the browser refusing a host outside the allow list (the policy is checked by the unit tests).
- **Not done yet:** the boot server on the phone system's server (P167), the trial PC, Bluetooth phone sign-in on
  real hardware, the two real printers, image signing, and our own copy of the Debian snapshot.

*Where:* guide [thin clients](guides/thin-clients.md); SOP [thin-client image](sop/thin-client-image.md) (build,
try, roll out, roll back, a PC that will not start); `integrations/thinclient/README.md`; register THINCLIENT-1 and
THINCLIENT-2.


### Thin clients run Debian 13, cut down and built by us, with one full-screen Chromium (P166)

- **Owner (2 December 2026):** "debian as recommended".
- **What:** a minimal Debian 13 built by a script in this repository, pinned and tracked like every upstream, loaded
  whole into memory at boot; the `cage` kiosk compositor shows one full-screen Chromium on the Desk; printing; nothing
  else. Sign-in by passkey on a USB security key per person, or on the phone over Bluetooth (to be measured).
- **Why:** Chromium's security fixes come from Debian's security team, and Debian 13 is supported until 2028 and then
  by LTS. The image (about 400 MB, to be measured) is served from the branch router's local copy, so its size does
  not reach the internet line. Chromium, not Firefox: Firefox on Linux cannot use a phone as the passkey (Mozilla bug
  1543674).
- **Alternative on record:** Alpine Linux in diskless mode (about 200 MB), set aside because Chromium sits in its
  community repository with fixes for about six months per release, which means moving to a new Alpine release
  twice a year. LTSP (no release since 23.02, a Linux server per branch), ThinStation (one maintainer, no recent
  release) and Porteus Kiosk (security updates are a paid service) are out. The comparison is in P166 and the
  open-source list.

- **The trial (owner, 2 December 2026, "all is go"):** at the office the phone system's server serves the boot file
  from the same TFTP folder as the phones' firmware ("freeswitch tftp will serve debian thin os also"), with a
  proxy-DHCP service answering only the PCs' boot request, so the ISP's router stays untouched; branches keep the
  router's boot server (previous entry). Kiosk only ("browser in kiosk mode, nothing else"); passkey sign-in by the
  phone's QR code (Bluetooth on the machine) or a USB security key; printing to the office's two printers by fixed
  address, driverless first. The trial machine is a 64-bit PC about ten years old with 4 GB of memory.

*Where:* no manual step: nothing is built yet; the SOP for building, trying and rolling out an image is written with
P166.

### A lost sign-up answer: the same install fetches the link once more within 10 minutes (P1 of 2 December)

- **Owner (2 December 2026), P1:** the same install may fetch a lost sign-up answer again within 10 minutes, once.
- **What:** `phone_app.mobile_signup.status` hands the invitation link a second time to the same install ID, once,
  within `link_refetch_minutes` (default 10, 1 to 30, owner only: how long a link may be shown again) of the first
  fetch. Both fetches are logged on the request (a timeline line each, and `link_handed_at`, `link_refetched_at`),
  never the link.
- **How, and why that way:** the **same** single-use invitation is handed again, read back from the sign-in service
  by its name. The sign-in service's CONTRACT.md 5.4 lets the ERP find an invitation by name (view rights), and 5.5
  says the issuing account may lack delete rights, so "a fresh invitation and remove the first" could leave two usable
  invitations. Either way no link is stored in the business system. A used or expired invitation is not handed again.
- *Where:* `custom_hr/API.md` ("Phone sign-up", `status`), `phone_app/README.md`, `docs/guides/sign-in.md`, the SOP
  `docs/sop/onboarding-identity-and-biometrics.md` ("When it goes wrong").

### Re-key by the registered face and the project manager; work from home with the leave application (P172, P174)

The owner's decision of 2 December 2026 on device and presence security (P172, its records in the pull request of
P172) and the owner's go of the same day for the server build on the test site. This builds two of its parts in the
business system: P82's re-key, and P174, work from home.

- **Re-key (replaces "both approvals again" for a person who had a key):** a fingerprint added (it destroys the key),
  a new phone or a lost key. Online only, decided by the server, never on the phone alone:
  `phone_app.mobile_signup.rekey_request` (open; the same answer for everyone; a request only for a person with an
  ERP user, a registered face and an enrolled sign-up before: a first key always takes the full sign-up), `rekey_cue` (a random cue with a nonce, kept by the server for one answer and
  120 seconds), `rekey_face` (a straight photo and one following the cue), then the project manager's
  `confirm_rekey` in the app, and the app's `status` gets the invitation with the mark `rekey: true` in its fixed
  data. The server checks on **its own reading** of the photos (the face engine's new `examine_points`, never the
  phone's points or scores): both live at the engine's `live_ok` line; the head turned as asked; the straight photo
  matched against the **registered** face only (never the self-update templates) at `rekey_match_percent` (0.55,
  never at or below the crowd line + 0.05), the turned one at the crowd line. Who confirms: the project manager; when
  not available (none, or no decision within `rekey_fallback_hours`), the line manager or the HR Head (the SOP's
  rule); never the person under any account; the role is recorded. The confirmer sees the straight photo until the
  decision. The admin never approves a re-key (`approve` refuses it). Several re-keys of one person within 90 days
  tell HR. The full sign-up stays open as the stricter way.
- **Agent design, chosen with the build:**
  - **Only head turns as cues.** The decision says "a random cue (blink or turn)"; the server's face detector gives
    five points (eyes, nose, mouth corners), from which it can measure a head turn but not closed eyes, and a cue the
    server cannot check is no cue. A blink joins when an eye model is chosen ("Choosing a tool"). **For the owner.**
  - **The re-key's open calls answer alike for a person and for nobody** (the same answers, the same refusals in the
    same order, the same minimum time; a re-key refused before its face check reads as waiting), as the sign-up does.
    A re-key's sign-up ID carries a mark under its MAC, so `status` answers an unknown re-key as a re-key without
    keeping anything for it.
  - **The sign-in service's half:** its CONTRACT.md names no re-key call yet and allows no other fixed data. Until it
    does, the invitation uses `erp-mobile-enrollment` with `rekey: true`, in one place (`signup_rules.fixed_data`
    with `invitation_flow`).
  - **A new phone** re-keys like an added fingerprint, as the decision's SOP lists it under re-keying.
  - **After the independent review:** a re-key only for an account whose earlier sign-up enrolled (a first key always
    takes the full sign-up); face tries counted only with a valid cue, per request in the answer and per person
    silently, and per person only for live photos that followed the cue, with a mail to the person (so the count
    tells nobody who exists, and nobody else can use up their day); a live line of at least 0.80 fixed in code; the line manager and
    the HR Head only after the project manager's wait or when there is none; the confirmer sees the straight photo.
    **The honest limit:** three prepared still photos of a person (straight, left, right) can answer a two-way cue;
    only the passive live check and the project manager stand against that. A cue of several steps checked on a short
    burst of frames would close it, with the app's developer (P176). **For the owner.**
- **Work from home (P174):** asked and decided on **Frappe HR's own Leave Application** (custom fields made at migrate:
  the tick, the first and last day within the leave, "Approve the leave only" for the approver, and the server's
  state). Frappe HR's Attendance Request "Work From Home" cannot serve: Frappe HR skips every day of approved leave
  there, and it is an after-the-fact correction. The approver is the person's **leave approver on record** (the
  Employee's Leave Approver, else the department's leave approvers; never the person under any account), and it is
  approved only when that approver submits the leave as Approved without "leave only"; HR approving the leave with
  work from home still asked is refused, so nobody approves it around the approver. On those days the own check-in is
  taken away from the site: a real location recorded and never fenced, the selfie checked against the registered
  face, marked `work_from_home`; the check-out is not fenced either. **Never for supervisors** (on the leave
  application, on Frappe HR's Attendance Request "Work From Home", at check-in). **A supervisor's work on a day of
  approved leave** (not a half day) is flagged on each attendance entry they record that day, and the site's project
  managers are told once that day. "Supervisor" also covers an engineer who leads a team (P159), and an approver
  on record the person set themselves does not count (the Employee's version log; the department, which keeps no
  versions, does not count for a person who may edit it: fail closed). The approved check-in links only the leave's
  own "On Leave" attendance; any other attendance that day is refused (`attendance_exists`). A leave approved after
  a supervisor's entries exist flags them at its submit (a cancelled leave takes the flags back); a returned
  work-from-home entry is corrected by the check-in's rule (defensive: nobody returns entries now), and one whose day
  is no longer approved cannot be approved (`wfh_not_approved`; rejected, its day is put right in the attendance
  exception); every own-face check (a site that requires it,
  without a location, from home) refuses a photograph without a live reading (`not_live`) instead of passing it (the
  re-key already refused it, `rekey_not_available`). **An open point for the owner and HR:**
  Frappe HR makes "On Leave" attendance for every day of an approved leave, so a work-from-home day stays counted as
  leave; the approved check-in is linked to that attendance (Frappe HR allows one a date).
- **Settings:** the re-key's, in Phone Sign-up Settings (ranges checked on save, changes in the versions):
  `rekey_match_percent` 55 (50 to 95, owner only), `rekey_turn_percent` 15 (8 to 40, owner only),
  `rekey_cue_seconds` 120 (30 to 600), `rekey_face_tries_day` 5 (3 to 10, owner only), `rekeys_before_hr_alert` 2
  (1 to 10), `rekey_window_days` 90 (7 to 365), `rekey_fallback_hours` 24 (1 to 72, owner only). Work from home has none: the decision names none and each rule is the
  owner's.
- **Not built here:** the key suspension for a person absent or on leave who acts in the system, the check-in before
  work, the phone-only approvals and the second-device rules (P173, in parallel); the agreement's version 4 (P175);
  the app's screens (P176).
- **Joined with P173 for the test round (2 December 2026):** a check-in, correction and check-out from home follow every
  rule of an own check-in except the fence (from the key phone, signed by its key, with the cue); an approved day is
  not "away" for the absent-day rule (an HR or team mark of Absent still is); deciding work from home with the leave
  and confirming a re-key are approvals (key phone only); no re-key while the person's key is suspended. **Open for
  the owner:** a supervisor on approved leave who submits the day's team entries now meets P173's absent-day refusal
  (sessions ended, an incident for HR), on top of the leave-day flag here; one of the two should stand.

*Where:* `docs/sop/onboarding-identity-and-biometrics.md` ("Re-key"), `docs/guides/sign-in.md` (section 3, step 6;
section 4), `docs/guides/field-attendance.md` ("Own check-in", "In the code"); `custom_hr/API.md` ("Phone sign-up",
"The re-key"; `self_check_in`, "Work from home"); `phone_app/README.md`; `custom_hr/README.md` ("Work from home");
`docs/upstream-customizations.md` (HRMS-7); P172's SOPs `docs/sop/app-key-enrolment-and-rekey.md` and
`docs/sop/work-from-home.md` (in P172's records pull request).

### Phone sign-up: the project manager confirms the identity, an admin approves, the app gets a single-use invitation (P82)

The owner's go of 2 December 2026, "no short cuts, let's take the full app to the trials", builds the approved sign-up
decided on 26 November (onboarding in the app; the project manager approves the identity; the admin approves; the
face photo is not kept; a new key needs both approvals and the old key is removed). This is the business system's
half; the sign-in service's enrolment flow (`erp-mobile-enrollment`) and the app's key are built alongside.

- **What:** the app's "Request access" (`phone_app.mobile_signup.request`, open, POST) sends the name, the work mail
  address, the mobile number, a face photo, the confirmation the person gave with their fingerprint and the app's
  install ID. One active employee or enabled user must match by mail or mobile; then a **Phone Sign-up Request** is
  made and reaches the Inbox of the project manager of the person's site (P159's member list; the HR Head when the
  person has none). The project manager confirms in person: an original identity document (its type is recorded,
  never its number), the phone's own fingerprints and faces, and the 6-digit check code shown on the person's phone.
  An admin (System Manager) then approves. The app's next `status` makes the single-use, expiring invitation of the
  sign-in service with the fixed data `{username, email, erp_signup_request}` and hands its link once, only to its own
  install ID, as a verified App Link on the ERP host, `https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=<slug>`
  (the developer's L9 on #225: the ERP host already serves the app's `assetlinks.json`; the token in the fragment
  never reaches a server; a browser gets a static "open the app" page). The whole sign-up runs in the app's welcome
  screens with its own HTTP client, no browser, on every Android version (L10, K1 to K3); the business system keeps only the invitation's name (a link kept in the ERP could be read by any System
  Manager through Frappe's own `get_password`, found by the independent review).
- **The owner's rules, enforced in code:** nobody decides their own request; the admin is never the person and never
  the one who confirmed the identity; the project manager only confirms or refuses (no transaction). "The person" and
  "the one who confirmed" count every account of theirs (the same employee record, mail address or mobile number on
  record). The account to invite is fixed at the identity check (`account_changed` otherwise). The face photo
  is deleted at the identity check, a refusal or an expiry, and is taken out of the call's arguments before anything
  can log it.
- **Agent design, chosen with the build (a business decision only where marked):**
  - **The answer to a request is the same whether or not a person was found** (a sign-up ID and a check code, after
    at least 1.5 seconds; later, a refusal before the identity check reads as waiting until the request's expiry),
    so the open call tells nobody who has an account. A person asked for more than 3 times a day gets the same answer
    and nothing is made (an admin alert). The person is told by mail at their own address on record of a request and
    of an approval, so someone asking in their name does not go unnoticed.
  - **The check code** proves the phone in front of the project manager is the one that asked; it is kept only as a
    keyed fingerprint, so an admin who can read the request cannot confirm without the phone. Five wrong codes
    refuse the request.
  - **How the business system learns of the enrolment: by reading the person's passkeys in the sign-in service**
    (a key of ERP Mobile's AAGUID that was not there at the approval), on the app's `status` and every 5 minutes.
    Chosen over an event from the sign-in service: no new open address and no webhook secret, and the key list is the
    truth either way. **A replacement** records the ERP Mobile keys the person had at the approval as the old keys;
    the enrolment flow removes them when the new key enrols; the business system removes any it left and alerts the
    admin when it cannot. Approving one request closes the person's other requests (one phone per person).
  - **A lost link** is replaced by approving the same request again (the first invitation is removed): the link is
    never handed twice.
  - **The HR Head checks the identity of a person with no project manager** (office staff; a site's only project
    manager signing up). **For the owner to confirm** (a business rule the 26 November decision did not cover).
- **Settings** (Phone Sign-up Settings, the admin's, ranges checked on save, changes in the versions):
  `request_expiry_hours` 72 (1 to 336), `invitation_valid_hours` 24 (1 to 24, owner only; the most the sign-in
  service accepts),
  `requests_per_address_hour` 20 (5 to 200), `requests_per_install_day` 5 (1 to 20), `requests_per_person_day` 3
  (1 to 10), `status_per_install_hour` 360 (60 to 3600), `check_code_tries` 5 (3 to 10, owner only). The sign-in service's address, API
  token and ERP Mobile's AAGUID are deployment settings (`cloud_signup_authentik`), never admin settings.
- **Not built here:** the 6-digit codes by mail and over WhatsApp decided on 27 November (WhatsApp waits for P04);
  the enrolment flow and the app's key (built alongside).
- **Left for the owner (from the independent review):** a project manager who asks in a worker's name from their own
  phone and then confirms it themselves is stopped only by the worker's mail and by the admin; a waiting time before a
  replacement's link is released, or a confirmation on the old phone, would close it. A business decision.
- ~~**A new or replacement phone goes through both approvals again.**~~ **Replaced on 2 December 2026** (P172): a
  person who had a key re-keys by the server's live face check and the project manager's confirmation (the entry
  above); the full sign-up stays open to them.

*Where:* `docs/sop/onboarding-identity-and-biometrics.md`, `docs/guides/sign-in.md` (section 3, "Signing up a
phone"); `custom_hr/API.md` ("Phone sign-up"); `phone_app/README.md`; `docs/upstream-customizations.md`
(AUTHENTIK-16).

### The mail server takes a password only from the private networks (P168)

- **Owner (2 December 2026):** "go" for the fix, after the test site showed that the mail server's local
  administrator could sign in through the public mail host.
- **What:** the proxy refuses any request to the mail server's paths (`/jmap`, `/dav`, `/.well-known/…`) that carries
  a password (HTTP Basic), unless it comes from the private networks (the tailnet; on production, the private entry
  point). Requests with a token from the sign-in service (Bearer), and requests without credentials, pass as before.
  On the test host the rule is built by `tools/prepare_ingress.py`; on production it is in
  `deployment/production/mail.traefik.yaml`. The tests keep the two the same.
- **Why:** Stalwart is administered through the same JMAP endpoint that people use, so blocking admin pages
  (`/admin`, `/api/admin`) did not keep the administrator off the internet. People never hold a mail password (P18:
  webmail and the phone app sign in through the sign-in service), and our set-up and retention tools reach the
  server on its loopback port. So nothing legitimate sends a password through the public host. Our rule is that admin
  tools are reached over the private network only, with the local administrator as the backup door there.
- **Not covered by this rule:** the mail protocols themselves (SMTP on port 25 has no sign-in; the senders' port
  465 is bound to private addresses only, `docs/mail-smtp.md`).
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the route file is installed with the release (P162).

### The developer's server points S1 to S6: no item lost from the Inbox, and a late removal never takes a new alert away (P135, P158)

Under the owner's go of 2 December 2026 to finish the server side for the trials, on the developer's S1 to S6 on #225:
- **S4: every day that waits for HR has its Inbox item.** An approved day whose away check-out was recorded before
  4.5 never had one (its state made none then), and the hourly heal only closes items. The migrate patch
  `hr_confirm_waiting` now also makes an `hr_confirm` item, through the notification service, for each person who
  confirms such a day and has none (never the person whose day it is); its line in `patches.txt` carries a date, so
  a site that ran the first part runs it again, and a second run changes nothing. Why: a day must not wait in HR's
  list but never in their Inbox.
- **S5: every phone message for a mark carries `seq`**, the order of its waiting record (the moment it was made, in
  microseconds); a removal carries the highest of the records it closes. The phone ignores a removal lower than the
  alert it shows. Why: a removal goes at normal priority and an alert at high (P158), so a removal can arrive after
  the same thing waited again and would take the new alert away. A record of the server's own, not a time from the
  phone: a decision (or work) waits for a person again only after their earlier one about the same thing is closed,
  so the order holds without any counter. The phone does not hide a new alert because of an earlier removal
  (`waiting` corrects the list; the independent review: a decision and work about one thing would share a mark).
- **S3:** `team` rows carry `may_ask_reregistration`, computed by the same rule as `face_reregistration_request`
  (`face_sync.may_ask_reregistration`), so the button is offered only where the server takes it.
- **S1:** API.md gives the type of every `bootstrap.settings` value (yes/no as the words `"yes"`/`"no"`), and a test
  holds the table to what the code sends. S2 and S6 are answers on #225, with no change.
- Contract fingerprint `3a83b2c49787` (additive: the row flag and `seq`).

*Where:* `docs/guides/phone-app.md` (alerts, settings types), `docs/guides/field-attendance.md` (who asks for a
re-registration, one Inbox item per day waiting for HR); `custom_hr/API.md` ("Phone alerts", `team`, the settings
table), `notifications/README.md`, `mobile_push/README.md`.

### One's own check-in without a location: only at a "Poor GPS site", with the face check, and watched over a week (P135, P155)

The owner, 2 December 2026, "go, all as recommended", on the developer's 1.10 to 1.12 on #225 (raised after the
managing director's own check-in without a location from far away was accepted):
- **1.10: without a location only where the admin marks the site "Poor GPS site"** (a per-site setting,
  `poor_gps_site`, default off, the System Manager's, kept in the site's history). At every other site a check-in,
  check-out or correction without a location is refused with `location_needed` ("Turn on location to check in"),
  for everyone, the project manager at their own site included, before anything is kept. A project manager's check-in
  away from the site with a location still goes to the HR Head as decided on 1 December.
- **1.11: there, the selfie with the face check is always required** for a check-in (or correction) without a
  location: checked on the server against the person's own registered face with the live check, whatever "Own
  check-in without a selfie" and "Face check at own check-in" say. It always goes to an approver.
- **1.12: counted per person over a rolling 7 days.** At `no_location_review_count` (Field Attendance Exception
  Settings; default 3, range 1 to 7, checked on save, changes in the version history) a **No-location review** opens:
  a third kind of attendance exception, opened and reviewed the same way as the supervisor review of hand marks, for
  whom the approval screen names (new item `no_location_review_approver`, default either the project manager or the
  HR Head), never the person, at most one per person in 7 days. Three: one or two days a week without a fix pass
  quietly; a third is a pattern. When the screen's choice leaves nobody but the person (the site's only project
  manager under review, the item set to "Project manager"), the HR Head reviews it (found in the independent review;
  it holds for a supervisor review too).
- `bootstrap` tells the app per check-in site: `no_location_allowed` and `no_location_face_required`.
- **The owner's answers the same day ("all as recommended"):** the rule holds for a **project manager** too (away
  from the site they check in with their location on, and HR confirms it as before); a **check-out without a
  location** at a Poor GPS site needs no selfie but **counts towards the 7-day review**, so the check-out stays quick
  and a pattern still shows. The review counts **days** (own entries) with a check-in or a check-out without a
  location, a day without one at both ends once, so the default of 3 keeps its meaning (`no_location_check_ins`).
- **Why:** anyone can switch location off or deny it to the app, so with "no location" accepted everywhere the fence
  rested on the phone, and only the approver's judgement remained, one day at a time. Sites that really get no fix
  (tunnels) are marked by the admin, and there the face check stands in for the place.

*Where:* `docs/sop/own-check-in.md`, `docs/sop/field-project-setup.md` (steps 9, 11 and 13: the new site setting, the
approval-screen item and the exception setting), `docs/sop/attendance-exception-review.md`,
`docs/sop/field-roles.md`, `docs/guides/field-attendance.md`; `custom_hr/README.md` and `custom_hr/API.md`.

### Registration stays with the HR Exec, confirmed by the project manager; no engineer registers at a remote site (P159)

- **Decision (the owner, 2 December 2026, "go, all as recommended", on the developer's 5.8 on #225, which the
  managing director had since left to the delegation matrix):** the owner keeps his rule. The **HR Exec** of the
  worker's project registers the face (or the HR Head or the admin), the **project manager** alone confirms it, and
  no supervisor or engineer registers, also not at a remote site where the HR Exec is away. A new worker does not
  start work until the face is registered and confirmed and the team approved; the HR Exec registers the worker at
  the site once they are there, and the timing at a remote site is the HR Exec's to arrange.
- **Why:** registering a face is the identity check behind every later mark. It stays with HR, never with the people
  whose marks depend on it, and the project manager who approves the attendance confirms it.

*Where:* `docs/sop/field-roles.md` ("Who registers a face, and why only the HR Exec"), the "Who" of
`docs/sop/field-face-enrolment-and-consent.md`, `docs/guides/field-attendance.md`.

### The phone app's notices point to the Eigen project without naming a commit (P50)

- **Decision (the owner, 2 December 2026, "go, all as recommended", on the developer's 10.1 on #225):** the app's
  notices name Eigen and its licence (MPL-2.0, compiled into LiteRT 1.4.2 and MediaPipe 1.2.3) and point to the Eigen
  project, without naming the commit. No file of LiteRT 1.4.2 or MediaPipe 1.2.3 names the Eigen commit they were
  built with; MediaPipe's own notice says only "Eigen 3.3.90".
- **Why:** the notice names the work, its licence and where its source is; a commit nobody can name would be a
  guess.

*Where:* `docs/guides/phone-app.md` (guide; no manual step: a line in the app's notices); `docs/open-source.json` (Eigen, evaluating until the app joins main; `docs/open-source.md`); the app's own
notices screen is the developer's (#212).

### The smaller server points of the same list (3.5, 4.5, 4.6, 5.9; P135, P159)

The owner, 2 December 2026, "go, all as recommended":
- **3.5: a name beside every user the app shows.** `captured_by_name` beside `captured_by` on `entry`, `approvals`,
  `verifications`, `hr_confirmations` and the face queue's rows: the User's full name, else their Employee name,
  never a user ID or a mail address (null then). A supervisor who has left the site is still named.
- **4.5: a day waiting for HR's confirmation is one Inbox item.** It waited in `waiting` as an `approval` (which
  `approvals` never lists) beside its row in `hr_confirmations`, and an approved day's check-out did not wait there at
  all. Now it waits once, with `reason` `hr_confirm`, from the check-in or the check-out until HR decides; the app
  lists `waiting` and opens such an item with its row of `hr_confirmations` and `hr_confirm`.
- **4.6:** `self_check_out` answers `hr_confirmation_required` only when the check-out itself waits for HR, not
  when HR already confirmed the away check-in and the check-out is inside the fence.
- **5.9: who asks for a re-registration.** Also an engineer who leads the worker's team, and, flagged for the
  project manager (`other_team` on the request and the notice), a supervisor or engineer of another team of the
  worker's department at the site, as their marks are; never across departments (`other_department`), never a
  project manager.

*Where:* `docs/sop/field-roles.md`, `docs/guides/field-attendance.md`; `custom_hr/API.md`.

### Thin clients boot from a boot server on each branch's router (P48, P166)

- **Owner (2 December 2026):** "we'll go with the option of having a tftp server at branch level. we already have a
  p item for opensense router. include this in that item"; and for the thin clients themselves, "make it a P item …
  compare all choices and lets decide on a light weight build".
- **What:** diskless thin clients (P166) start from the network: the branch router (OPNsense, P48) gives the boot
  answer in its DHCP, serves only the small iPXE boot loader over TFTP, and serves the signed system image over HTTP
  from its own local copy. The system runs in memory and opens one full-screen browser on the Desk. This replaces the
  earlier proposal of a separate always-on helper box at each site.
- **Why:** a network boot starts with a local broadcast, so the answer must come from the branch network; the router
  is already there, always on and on the tailnet, so no second box per branch. The local copy keeps the morning's
  boots off the branch's internet line.
- **Rules:**
  - TFTP has no password and no encryption: it is reachable only on the branch network, never from the internet or
    the tailnet, and never carries a file that holds a password.
  - Nothing boot-related runs on the internet-facing server (VPS).
  - The image is built from this repository, tried on a test thin client at home (a TrueNAS app) before branches get
    it, and each router keeps the previous image for rollback.
  - IP desk phones (the office phone system, P167) get their provisioning address from the same DHCP, on their own
    network; their settings come over HTTPS with a password, because they hold line passwords; TFTP serves phones
    only firmware.
- **The system:** Debian 13 (next entry).

*Where:* no manual step: nothing is built yet; the SOPs for setting up a branch boot server and a thin client are
written with P48 and P166.

## 2026-12-02

### Office phone system: FusionPBX on FreeSWITCH, on its own VM on the TrueNAS host (P167)

- **Owner (2 December 2026):** the office phone system becomes a public work item (P167), with the order: install
  FusionPBX with one softphone extension and try sign-in through authentik; then the landline through an
  analog-to-SIP gateway; then test calls; later a bridge so chat users can make phone calls. "Own Debian VM" for
  where it runs.
- **What:** FusionPBX (admin screen) on FreeSWITCH (telephone engine), installed by FusionPBX's official installer
  at a pinned commit, every source it builds pinned to a full commit (`integrations/pbx/`). It runs on its own
  Debian 13 VM on the TrueNAS host (2 vCPU, 2 GiB), not in the test site's VM and not under Coolify. It is never on
  the internet: office network and tailnet only.
- **Why its own VM:** FusionPBX has no official container image; its installer takes ports 80 and 443 (held by the
  test site's proxy) and targets Debian (the test VM runs Ubuntu); the phones must not share the test site's
  restarts, nor a machine holding the test site's copy of production data. The trial VM can become the real one.
- **Why FusionPBX on FreeSWITCH** ("Choosing a tool", checked 2 December 2026):

  | | FusionPBX + FreeSWITCH (chosen) | Asterisk, configured from this repository (alternative) |
  |---|---|---|
  | Already covered? | no telephony in our stack; chat calls (P140) are not phone calls | same |
  | Licence (files read) | MPL 1.1 both (FusionPBX file headers; FreeSWITCH `debian/copyright`); sofia-sip, spandsp LGPL 2.1; libks MIT. Installer repository has no licence file: we run it, we do not copy it | GPL-2.0 with a commercial option |
  | Commercial use, our branding | allowed; MPL asks to publish changes to MPL files we distribute (we change none) | allowed; GPL obligations if distributed |
  | Single sign-on, free edition | OpenID Connect sign-in app in the free edition (5.4.2+); not tested upstream with authentik; its sign-out does not end the sign-in service's session | none built in; an admin screen (FreePBX) is a separate product, not checked |
  | Maintained | FusionPBX: 5.6.5 in 2026, security commits on 13 to 25 November 2026, but mostly one maintainer (94 of 100 commits since September); FreeSWITCH 1.11.4 on 18 November 2026, several maintainers | Asterisk 22 certified release on 20 November 2026, many maintainers |
  | Current stack | Debian 13, PHP 8.4, PostgreSQL 18 (PostgreSQL we already run) | C, any distribution |
  | Security history (12 months) | FreeSWITCH: 13 advisories in October 2026 (one critical), all fixed by 1.11.3/1.11.4; FusionPBX: 3 CVEs since October, one low still open at our pin (README) | not compared in detail |
  | Fits our system | no official image (a VM, as above); backups through its own backup and the VM's zvol snapshot | images exist (community) |
  | Connects | REST-like API, event socket, provisioning for desk phones | AMI/ARI |
  | Size | measured on the trial VM (README) | similar |
  | Upkeep | the installer changes we carry (register PBX-1) | the whole dial plan and admin as our own code |

  FusionPBX gives an admin screen for the "operational choices in the admin panel" rule (extensions, ring groups,
  hours, voicemail) without our building one; Asterisk would mean writing that ourselves. **Accepted risk on
  record:** FusionPBX depends mostly on one maintainer; FreeSWITCH, which carries the calls, does not, and the
  alternative stays on record.
- **Where:** SOP `docs/sop/office-phone-system.md`; `integrations/pbx/`, `tools/pbx_seed.py`, `tests/test_pbx.py`, register PBX-1 and PBX-2,
  `docs/open-source.json`.

### The relay's source address is carved out of the test site's admin networks (P169)

- **Decision:** `tools/prepare_ingress.py` now excludes every declared relay source
  (`proxy_protocol_trusted_ips`) from the `private-admin` allow list (`admin_networks`), instead of only
  refusing a profile where the two overlap; and it refuses to render a relayed host (`relay_target` set) that
  does not declare its relay source, so the HTTPS entry point trusts the relay's forwarded header and the admin
  check evaluates each visitor's real address.
- **Why:** the permanent test site has no public address; its public names are relayed from the production
  proxy, which terminates TLS and forwards over HTTP (`tools/prepare_test_relay.py`). Traefik on the test VM saw
  every relayed visitor as coming from the relay's own tailnet address, and that address sat inside the default
  `admin_networks` (`100.64.0.0/10`), so every admin-only route was reachable from the internet through the
  relay (`test-mail…/admin` answered 200 from outside). The entry point was not trusting the relay's
  `X-Forwarded-For` (it trusted the Docker gateway, not the relay), so the real client address was never used.
  The fix makes the relay source trusted for the forwarded header (via `proxy_protocol_trusted_ips` →
  `coolify_proxy_hosts.py`) and removes it from the admin range, so admin is allowed for real tailnet devices
  and refused for the internet, and a request with no forwarded header can never pass on the relay's address.
- **Where:** no manual step: the relay source comes from the test profile and is rendered by the tools; `tools/prepare_ingress.py`, `tools/coolify_proxy_hosts.py` (the forwarded-header trust flag),
  `tests/test_rebuild_templates.py`. The test profile sets `proxy_protocol_trusted_ips` to the relay's source
  address. Production is not relayed (clients reach it directly), so it is unaffected.

## 2026-12-01

### Mail in the phone app: its return link, and content-free alerts from a signed mail-server webhook (P148, P149)

- **Owner (1 December 2026, "go as recommended", on the developer's M1 to M10):** the app signs in to mail through
  `office-mail` (below) and gets "New mail" alerts in the first release, without content.
- **Return link:** `https://<ERP host>/mail-signed-in` (strict) on `office-mail`. **Why the ERP's host:** the App
  Link needs `/.well-known/assetlinks.json` on its host, and the ERP already serves it (P134). **Why not under
  `/app`:** Frappe 16 redirects `/app/*` to `/desk/*` with the query, so a browser would carry the sign-in answer
  into the Desk and through the sign-in gate. A static page there needs no sign-in and removes the answer from the
  address bar. PKCE rests on the app: the pinned sign-in service cannot require it for a public client.
- **Alerts:** the mail server posts a signed webhook (Stalwart's telemetry webhook, HMAC-SHA256) to the ERP with two
  events only: new mail from outside, and changed mail (`Email/set`). The ERP sends `mail` or `read`, the mailbox's
  JMAP account ID and the sound through the existing phone path (P123): no sender, subject or text, and nothing to
  Google but those. **Why a webhook and not JMAP push subscriptions:** a push subscription is made by each person's
  own session, so the server could not alert a phone whose app had not run, and it would need every person's token
  on the server. The webhook needs one shared key and one login that may only list accounts.
- **Checked on the real mail server first** (test, 1 December 2026; register MAIL-8): the header, the body's keys and
  types, the ID conversion, the list-only login, and that a change names the **caller's** account. So a `read`
  refreshes every mailbox the caller reaches, and the app refreshes every account on any alert.
- **Safe against misuse:** an event older than its window (360 s, above the mail server's 300-second retry) or seen
  before is dropped; two keys are accepted while a key is changed; wrong signatures open an admin inbox alert;
  anything after the signature check that fails is logged as a fixed text with the error's type only, because
  Frappe's error snapshot would keep local values; the method is served on the private entry point only.
- **No manual step on the mail server:** the set-up makes the list-only login and keeps exactly one webhook, removing
  copies (a test refresh brings production's). The login is checked by signing in with it; it is limited to the
  ERP's addresses on production, because it can read the stored records of every account's app passwords (seen on
  test; not the plain passwords). **Accepted by the owner** (1 December 2026, "accept"; P149), with these limits:
  the login works only from the ERP's addresses (`reader_networks`, required on production), its file is readable
  by its owner only (0600), the ERP asks for five properties only, and its app password is rotated as the SOP says.
  The alternative not taken: a list of accounts written on the mail host and copied to the ERP, with no login on the
  mail server. *Where:* `docs/sop/mail-in-the-phone-app.md` (sections B, C and "Risks").
- **PKCE at the proxy:** the pinned sign-in service accepts a mail sign-in without PKCE, with `plain`, with S256 but
  no challenge, by POST, and keeps the last of two copies of a parameter (checked read-only on test). The proxy now
  refuses, for the mail client, anything but one S256 method and a valid challenge, and refuses form POSTs to the
  authorize address for every client (none of ours posts there). Built by `tools/signin_pkce.py`, the same rule on
  both tiers (AUTHENTIK-15), as chat does for its own sign-in (CHAT-13).
- **Refusals do not raise:** Frappe rolls back a request's writes when a method raises, so the refused-signature
  alert and the log would vanish; the method answers 403 instead.
- **Shared mailboxes** (owner, 26 November 2026): mail to a group mailbox alerts every person who reaches it; a
  person's mail login is their own address unless the private `cloud_mail_logins` says otherwise (the same table as
  the sign-in service's mail scope; only enabled system users).
- **Settings (admin, Notification Service Settings):** two switches and four numbers with limits (mail README).
  `read` is always silent; after a sounding alert further mail in the same mailbox is silent for a minute.
- **Limits and Trash:** attachments follow the mail server's own limits from the JMAP session (50 000 000 bytes on
  the test server, Stalwart's defaults); delete moves to Trash (P69).
- **Where:** `erpnext_drive_integrations/notifications/mail.py` and `mail_rules.py`, the settings page,
  `integrations/mail/stalwart_bootstrap.py` (`alerts_setup`), `integrations/authentik/configuration.json` and
  `configure_test_clients.py`, `erpnext_drive_integrations/www/mail_signed_in.*`, the routes in
  `deployment/config/proxy/` and `tools/prepare_ingress.py`, `tests/test_mail_alerts.py`,
  `tests/test_signin_clients.py`; register MAIL-8 and AUTHENTIK-15; SOP `docs/sop/mail-in-the-phone-app.md`.
  AI-assisted by Claude Code.

### Sign-in clients offer only the authorization code; the phone app joins the mail client (P148)

- **Owner (1 December 2026, "go as recommended"):** the phone app signs in to mail through the existing `office-mail`
  client, with a verified https return link. A second client would have an issuer of its own (`per_provider`),
  and the mail server accepts one issuer (`lenientIssuerMatch: False`).
- **Cleaned up first:** `office-mail` in `integrations/authentik/configuration.json` listed its grant types twice,
  `password` among them, and its return address twice. It now offers `authorization_code` and `refresh_token`
  only, so mail is reached with a passkey sign-in and nothing else; `tests/test_signin_clients.py` keeps it so.
  The test site's own mail client (made by its private setup) already had only these two.
- **Every client, not only mail (owner, 1 December 2026: "yes"):** the Drive web client, the documents client and
  the ownCloud desktop and iOS clients listed `password` too; it is removed from all of them, with their
  duplicates. No client offers it now; `tests/test_signin_clients.py` checks every client.
- **The gateways (proxy providers) keep authentik's own grant set**, `password` included. authentik resets it on
  every start and save (`ProxyProvider.set_oauth_defaults`, called by its `proxy_set_defaults` reconcile), because
  its outpost uses it for header sign-in. A change would not last, so none is made (owner asked, 1 December 2026;
  checked on the test sign-in service, 2026.8.7). For a proxy provider, the `password` grant needs an app password or
  a service account's token, and people cannot make app passwords (P18), so it gives no way in with a password.
- **Where:** no manual step: the sign-in configuration and its test enforce it;
  `integrations/authentik/configuration.json`, `tests/test_signin_clients.py`.

### Three field answers of the owner (P162, P24, P155)

The owner, 1 December 2026, "all as recommended":
- **A phone that has not synced for 2 days stops marking** (`days_without_sync_stop`, default 2, range 1 to 3): the
  owner's answer of 2 ("a site without signal needs a day of slack") replaced the first answer of 1 day.
- **Correcting or cancelling an approved day:** HR cancels the day's HR attendance with a reason and records it
  through an attendance exception; the project manager never edits attendance. To be in place before the pilot (P24).
- **The selfie at one's own check-in stays a site setting** until the phone's fingerprint sign-in (P82) is built.

*Where:* docs/sop/field-phones.md, docs/sop/attendance-exception-review.md, docs/sop/own-check-in.md, docs/guides/field-attendance.md

### The phone app's first release: one app, what is in it, a pilot, the release key, day one (P50, P137, P141, P158; recorded for P162)

- **Decision (management's decisions, relayed on #212 and #225, and the owner, 1 December 2026: "its only one app.
  not two"; "go as recommended"; "my colleague signs the app and we exchange the keys after the development";
  "dont worry about this now"):**
  - **One app** for every employee. The face part is an add-on download for the people who mark attendance or
    register faces; every "office app / field app" split in earlier lists is void.
  - **In the first release:** attendance and faces, Tasks, the Inbox and alerts, Chat and Mail (real, not stand-ins),
    crash reports to our own server, and the Cockpit. **The Cockpit shows ERPNext's own number cards**, read as the
    signed-in person under their own permissions; alerts and the locked screen carry no amounts.
  - **A pilot at one site for two weeks**, then every site.
  - **The release key:** ~~the colleague's side signs the app; only the key's SHA-256 comes to us, before the pilot,
    into production's attestation setting and `assetlinks.json` in the same deploy. The key itself stays with them.~~
    **Replaced on 12 December 2026** by "The phone app's release key is the owner's (P228)": the owner holds the key
    and signs; the fingerprint still goes into the attestation setting and `assetlinks.json` before the pilot.
  - **Day one:** there is no attendance system before this app, so the first registration day is day one; nobody is
    marked before their team is approved and their face confirmed, and there is no rollout or transition to plan.
- **Why:** one app is simpler to sign, update and support; the pilot finds what the test site cannot; the signing
  key never leaves the people who sign.
- **Where (SOP, guide):** `docs/sop/field-phones.md`, `docs/sop/field-project-setup.md`, `docs/sop/native-app-link.md`,
  `docs/guides/phone-app.md`, `docs/guides/field-attendance.md` (P162).

### Three more of the owner's decisions: faces per site, bank reconciliation, imports (P159, P118)

The owner, 1 December 2026, "all as recommended":
- **A phone holds only the faces of its person's own sites.** A supervisor, engineer or HR Exec gets the workers
  of the sites they work at; the HR Head and the admin, who cover every project, get every site's. Before this,
  every phone with the face part held the whole company's registered faces. *Where:* `docs/sop/field-roles.md`,
  `docs/sop/field-teams.md` step 15; the face download (P159).
- **The bank reconciliation screen makes drafts, not approved entries,** for any entry type with an approval
  flow: the Payment Entry or Journal Entry it creates waits in that flow like any other. ERPNext's screen created
  and submitted it in one step, past its approval. *Where:* `docs/sop/workflow-approvals.md` (P118).
- **Data Import's "Submit after import" is refused for a document type with an approval flow**; the imported
  documents stay drafts and go through the flow. *Where:* `docs/sop/workflow-approvals.md` (P118).

Why: the owner's rule that approvals are never skipped and nobody approves their own work, applied to the two
ERPNext screens that submitted documents directly, and the face files limited to what each person needs.
- **Where (SOP, guide):** `docs/sop/field-roles.md`, `docs/sop/field-teams.md`, `docs/guides/field-attendance.md`; the bank and import rules in the approvals SOP (P118's branch) (P162).

### P159 after its review, and the owner's further decisions on chat rooms, faces, members, engineers and face files

- **Who approves teams stays on the screen, as built (review M3).** The owner put both on the approval screen:
  "Setting up a team ... HR EXEC CAN ALSO DO IT BUT PM OR HR HEAD WILL APPROVE" and "Changing a worker's team =>
  HR Exec => HR Head or PM". Nobody approves their own request (`own_request`), and a project manager never confirms
  their own away check-in, whatever the screen says. With an item set to the HR Head and only one HR Head, that
  person's own requests need "Either" or a second HR Head (the setup SOP says so).
- **A department follows the team, never the other way round (review H1).** A worker's own team no longer marks
  them once their department is not one the marker marks for (`other_department`); the employee record refuses a
  department the worker's supervisor does not mark for, and any department change while a team request waits. A
  worker who really moves to another department goes with a team change that names the new department
  (`team_request` `department`, Field Team Request `new_department`), written on the record when approved. Removing
  a supervisor's or engineer's department row that their team still needs is refused when the site is saved (M4);
  a read-only release check lists teams outside their departments and workers with no department
  (`service.teams_outside_departments`, also in the promotion plan).
- **The employee form asks only for whom may ask (review H2).** The first team named on an employee record becomes
  a request only when the person saving it may ask at that site (the HR Exec, the HR Head, the admin); anyone else
  who edits Employees is refused (`not_allowed`).
- **Leaving and rehiring (review M1, L9).** Only the HR Exec of the worker's project, the HR Head or the admin sets
  a field worker to Left. That ends the team (the assignment goes; a Field Assignment Event, with no new supervisor,
  keeps the history), closes waiting team requests (new state Closed), clears the first team named on the record,
  and tells the project manager and the HR Head. A rehire is a new onboarding: a new first team asked for and
  approved, a new face registered and confirmed. An employee record with a registered face cannot be deleted
  before it is Left.
- **Administrator approves nothing (review M2).** Frappe answers every role for the user Administrator, so
  `access.holds_role` gives Administrator none of the roles that decide approvals (HR Head, project manager, HR
  Exec); for anyone else the roles come from their Has Role rows.
- **Smaller points of the review.** The machine setting stays the admin's (M5): `enroll` keeps the worker's own
  when none is given, and a team change never alters it. A repeated request ID answers only the same decision of
  the same team request (L1), and the request log names the team request as its record. One bad value on the
  approval screen falls back item by item (L2). `team_request_decide` needs the version (L3). Requests and decisions
  lock the employee, then the request, then the site, then the user (L4). Whose face a duplicate is, and a worker's
  standing, are told to the admin, the HR Head, the HR Exec of the worker's site and (standing) the worker's project
  manager and own team, no longer to every HR User (L6). An HR person's face (an HR Exec's) is registered by the HR
  Head or the admin (L11). An HR Exec row also lets that person check in at the site (L7, intended). A real hand mark
  or a picked name of another team's worker counts as a hand mark (L8).
- **Chat rooms follow the teams (owner, 1 December 2026, "all as recommended", 1).** Each site keeps its site room
  and one room per supervisor's team, now also per engineer who leads a team, with the team's workers who have a
  login; and gets one room per department (its supervisors, engineers and workers there). The rooms follow approved
  teams by themselves (a team's change, or its end when the worker leaves, starts the site's room sync). Department
  names come from the records; the production layout stays in the private settings.
- **A face registered again after a face-model upgrade (owner, 8).** It is used at once only when the server finds
  it is the same person as the confirmed old face: the photos of the worker's latest approved, face-matched
  attendance entries are read with the new model and the best must reach the match line (Field Face Settings).
  Otherwise, or without such a photo, it waits for the project manager (kind `model_change`). The old face's own
  numbers are of the old model and cannot be compared.
- **Nobody adds themselves to a site (owner, 9).** A save that adds or switches on a member row for the person saving
  it is refused (`self_added`): another admin does it. Every change of a site's project manager is told to the HR
  Head: bell, Inbox (`inform`, when the notification service is on) and the admin alert inbox.
- **An engineer may lead a team (owner, 10).** A team's lead is a supervisor or an engineer of the site; an
  engineer's own team's marks count as the engineer's capture and go straight to the project manager (nobody checks
  their own marks).
- **Face files on phones (owner, 11).** Only supervisors, engineers (also one who leads a team), HR Execs, the HR Head
  and the admin get the face part (the download and the add-on manifest follow it); not every HR User. A project
  manager still gets none. ~~The download itself is still the company's registered faces for every one of them; making
  it per site is not part of this.~~ Replaced the same day by "A phone holds only the faces of its person's own
  sites" (above, "Three more of the owner's decisions"; built in 17d5267).
- **Where (SOP, guide):** `docs/sop/field-roles.md`, `docs/sop/field-teams.md`, `docs/sop/field-project-setup.md`, `docs/sop/leaver-offboarding.md`, `docs/guides/field-attendance.md` (P162).

### Pay records only for the person, the HR Head and the admin (P144; decisions 13 and 26)

- **Owner (1 December 2026, "all as recommended", decisions 13 and 26):** pay records are seen only by the person
  themselves, the HR Head (role HR Manager) and the admin (System Manager). HR User (the HR Exec) sees none of anyone
  else's, a manager never sees them through the "reports to" chain, and nobody can share or assign them to anyone
  else. A person still sees their own salary package and bank details. Found on the test site the same day: a project
  manager listed the payslips of the two made-up people reporting to them.
- **What:**
  - **Permission hooks** (`custom_hr/pay_privacy.py`, loaded by `custom_hr/pay_hooks.py` whatever features a site
    runs): every pay record of Frappe HR v16.60.0 that the Employee role can read is narrowed to the person's own
    Employee, for every kind of access (list, open, write, submit, delete), unless the user is the HR Head or the
    admin. Salary Slip, Salary Structure Assignment, Additional Salary, Employee Tax Exemption Declaration and Proof
    Submission, Employee Benefit Application, Claim and Ledger, Salary Withholding, Employee Incentive, Retention
    Bonus, Leave Encashment, Employee Promotion, Employee Other Income, Payroll Correction and Bank Details Change
    Request.
  - **No sharing or assigning** a pay record to anyone but its person, the HR Head or the admin, and never to
    everyone (DocShare and ToDo checks; Assign To and Assignment Rules make ToDos).
  - **Frappe HR's "salary slip from timesheet"** call is wrapped (a manager reads their reports' timesheets), and
    so are its Employee Profile page's two calls that read bank details, and the Employee record's counts.
  - **The Employee record's pay fields** (CTC, salary mode, bank name, account number, IBAN, IFSC) move to
    permission level 1, read and written by the HR Head and the admin only. Frappe's permission levels follow roles,
    not records, so a person reads their own through `my_pay_details` (the app's My HR).
  - **The admin really sees them:** System Manager gets read on Employee and every pay record at every migrate, and
    old shares and open assignments the rule refuses are removed.
- **What it means for people:** the HR Head, not the HR Exec, sets and sees salary packages and bank details,
  reviews bank change requests, and makes promotions, payroll corrections and additional salaries. Frappe HR's own
  phone pages no longer show a person their pay (our My HR does), and an HR Exec's saved report views with pay
  columns stop working.
- **Insights:** Insights shows the ERP's own tables to each reader with that reader's permissions, so these rules
  apply there too. But a chart or dashboard shared with "Everyone", and an alert, run with the permissions of the
  person who made them. So never share a chart, dashboard or alert built on pay records with "Everyone", or with a
  role other than the HR Head and the admin. Never connect Insights to the ERP database through a separate database
  connection: that connection applies none of these rules.
- **Why this way:** ticking "hide descendants" on the managers' Employee permissions would also hide their team's
  Employee records, leave and attendance. Left out on purpose: Employee Advance and Overtime Slip (their approver,
  often the manager, must read them), and Gratuity, Full and Final Statement and Arrear (HR roles only already).
- **Found with it:** the field records' own permission hook (`custom_hr/permissions.has_permission`) took
  `permission_type`, but Frappe sends `ptype`, so every check was judged as a read. It now takes `ptype`: reading
  follows the person's sites as before; every other kind of access is refused, except the admin's write and create on
  a Field Site. No path was open in practice (role permissions give non-admins read only, and the controlled records
  refuse saves that do not come from the services).
- **Where:** SOP `docs/sop/field-roles.md` ("Pay records, for every role"); register HRMS-6 in
  `docs/upstream-customizations.md`; the module README (`erpnext_drive_integrations/custom_hr/README.md`) and
  `custom_hr/API.md` (`my_pay_details`). AI-assisted by Claude Code.

### The load test's stand-in for the phone hardware check, test site only (P144, decision 12)

- **Owner (1 December 2026, "all as recommended", decision 12):** the face sync accepts only phones that pass
  Google's hardware check, so 30 to 50 supervisors syncing at the start of a shift cannot be simulated without real
  phones. The test site gets a stand-in for that check, and the code refuses it anywhere else.
- **What:**
  - it works only on a marked test copy (deployment tier `test` and site config `cloud_test_copy`, the marker P38's
    restore already uses), only until the time in site config `custom_hr_face_test_stand_in_until`, at most 8 hours
    ahead, and only for made-up accounts of the seed's domain, never a real person;
  - the made-up phone sends a key of its own (a self-signed certificate), so the face download stays sealed to a key
    only that client holds; it receives made-up workers only; every rule after the hardware check is the same; the
    phone's record says `test_stand_in` and the server logs each one;
  - after the run it keeps nothing: at its next contact, at the daily sweep, or with `load_test.remove_keys` (which
    also takes the load accounts' keys away and disables them), it loses its face part and wipes;
  - `operations/bootstrap.configure` refuses a production profile that sets the switch and removes it on every
    deploy, the test site included; the drift check asks each production site (yes, no and a count only) and counts
    the switch or any stand-in phone as drift; a drift check configured without the site is a problem;
  - the load test (`tools/load_test_field.py`, with the accounts, a team and the keys from `custom_hr.load_test`)
    times `bootstrap`, `team`, every page of `face_download`, `face_sync` and a refused `save_capture` for every
    account at once, records nothing as attendance, and stops when a phone cannot register.
- **Why a time instead of a switch:** a switch left on keeps a way around the hardware check open; a time ends by
  itself, and a deploy ends it earlier.
- **Where:** SOP `docs/sop/load-test.md` (G14); the module README (`erpnext_drive_integrations/custom_hr/README.md`)
  and `custom_hr/API.md` (`face_phone_register`). AI-assisted by Claude Code.

### Teams by department, HR's two levels, team requests, one approval screen, no manual face removal (P159)

- **Two levels of HR (owner, 1 December 2026: "there'll be 2 levels in HR. HR Head that see all projects and HR exec
  that controls only one project").** The HR Head is the existing role **HR Manager** (every project); an HR Exec is
  the existing role **HR User**, named **"HR Exec"** on a project's Field Site member list (that project only;
  `access.HR_EXEC`, `teams.is_hr_exec`). No new roles. The admin stays the System Manager. A site's project manager is
  never also its HR Exec (`pm_also_marks`); an HR Exec may also be a supervisor there ("HR exec need to mark
  attendance for few support employees. lets allow it and it goes to PM anyways for approval"). For this deployment
  a project has one geofence, so one Field Site per project.
- **Teams by department, and a mark of another team's worker (owner: "the supervisor or the engineer within the dept
  will take care of attendance of his team within that dept"; "no need to downgrade them to hand marking just
  because their supervisor has changed ... dont jump across departments").** A worker belongs to one ERPNext
  Department; each supervisor and engineer row names the department they mark for (`Field Site Member.department`,
  one row per department). They mark their own team and, as a normal face mark flagged `other_team_mark` for the
  project manager, a worker of another team of their departments; another department is refused
  (`approval_rules.mark_scope`, `other_department`). Such a mark is not a hand mark and counts in no hand-marking
  limit ("ofcourse not, its not even a real hand mark"); it skips the engineer's check and always waits for the
  project manager, who sees it flagged as a hand mark is, until the team is matched again. The first mark of a
  worker and shift wins (`already_marked`). Why: the team is whoever stands at the site that day, face proves the
  worker is there, and the department line keeps the supervisors' responsibility clear.
- **Nobody moves workers; teams are requests (owner: "nobody moves workers from one team to other"; "this team and
  supervisor binding will be one time process and HR Exec will does it and PM or HR Head can approve it.
  occasionally if any member jumps teams, HR exec will change the teams and it'll go to approval").** A worker's
  first team and every change is a Field Team Request (`teams.request`, calls `team_request`, `team_requests`,
  `team_request_decide`) by the project's HR Exec, the HR Head or the admin, decided by whom the approval screen
  names, never by the person who asked (`own_request`). Until approved nothing changes; a worker without an approved
  team cannot be marked (`no_team`). `move` and `enroll` now ask instead of moving; a move for one shift and a
  supervisor's own move are gone (`shift_moves_off`, `not_allowed`). The first team named on a new worker's employee
  record is asked for the same way, never assigned directly. HR attendance by hand is blocked for a managed worker
  without a team too. This replaces the decision of the same morning that HR or the admin move workers directly.
- **One approval screen (owner: "i suggest we move this approval matrix to admin screen ... like what kind need PM's
  approval and what goes to HR Head"; the three fixed rules: "PERFECT").** Field Approval Settings (System Manager;
  version history on; `approval_rules.py`): for a worker's first team and a change of team (default either the
  project manager or the HR Head), a project manager's own check-in or check-out away from the site (default the HR
  Head; the admin no longer confirms it), and a supervisor review (default either), the admin chooses the project
  manager, the HR Head or either. Every item always has an approver, nobody approves their own request, every change
  is logged.
- **Attendance is the project manager's alone, in the code (owner: "attendance is the exclusive authority of PM
  because PM runs the project and HR Head is not ... that can be changed with delegation matrix if required").**
  Approving or rejecting entries, deciding the face queue's captures and reviewing a rejection's exception are the
  site's project manager's as a member of its list (`access.approval_access`, `face_queue._decide`,
  `attendance_exception.may_review`): not the admin, not HR, not on the screen; only the delegation matrix (P110) may
  change it. HR (the site's HR Exec or the HR Head), never a project manager, records a corrected day's attendance by
  hand while a rejection's exception is open; the project manager links it. The Field Attendance Exception Settings
  lose `review_roles`.
- **Faces (owner: "Registering or re-registering a face => HR Exec => pm ONLY").** The HR Exec of the worker's
  project, the HR Head or the admin registers a face; supervisors and engineers no longer do. The project manager of
  the worker's site alone confirms it, as a member (not the admin). A new worker whose first team waits is registered
  at that team's site.
- **No face is removed by hand (owner: "there's no removing a face. It happens only upon resignation or
  termination").** `face_withdraw` is refused for everyone (`no_manual_removal`); the `wrong_face` reason is gone (a
  wrong face is put right by re-registration; faces blocked before stay blocked). The face is removed by itself only
  when the employee's status becomes **Left**; Inactive or Suspended keep it (before, any status but Active removed
  it). `face_people` shows a face replaced by a confirmed re-registration and, for 30 days, the workers whose face
  was removed because they left, with the date and a code only (the developer's point 5.4).
- **A deleted member row (the G4 gap).** A supervisor or engineer removed by deleting their row from the site,
  not by switching it off, still has the offline captures they took before go to the project manager: the time of
  the removal comes from the Field Site's version history (`face_sync.row_deleted_at`).
- **Then decided by the owner the same day** (see the entry above): a face registered again after a model change
  waits unless the server confirms the same person, and an engineer may lead a team.
- **Where (SOP, guide):** `docs/sop/field-teams.md`, `docs/sop/field-roles.md`, `docs/sop/field-project-setup.md`, `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md` (P162).

### Real client addresses are kept from now on: personal data for the privacy notice (P141, P143)

- **Decision (1 December 2026, with the per-address download limit):** the ERP's web server takes each request's
  address from the proxy's X-Forwarded-For, trusting only the proxy's network, one hop (`UPSTREAM_REAL_IP_*` in the
  ERP stack). So the ERP now keeps **each person's own address**, no longer the proxy's, in: Frappe's **Access Log**
  and **Activity Log** (sign-ins, sign-outs, downloads), the **rate limits** (kept for an hour in the cache),
  **"Restrict IP"** checks on users, and the **onboarding replies'** event rows (`onboarding/respond.py`, `ip`).
- **Why:** a limit per address must count phones, not the proxy (a whole site downloads the app on its first day);
  the logs become useful for finding who did what.
- **Consequences:** these addresses are personal data. They stay under the access and retention those logs already
  have (Frappe's log settings), are not copied elsewhere, and are named in the privacy notice when it is written
  (what is kept, why, for how long, who sees it). Before the release that brings this, list the users whose
  "Restrict IP" names the proxy's network, who would be refused afterwards:
  `bench --site <site> execute erpnext_drive_integrations.operations.release_checks.users_restricted_to_network
  --kwargs "{'network': '<workspace network>'}"`.
- **Where:** `deployment/stacks/erp.compose.json` and `deployment/stacks/inputs.json`
  (`CI_ERP_FRONTEND_UPSTREAM_REAL_IP_*`), `tools/prepare_runtime.py`, `erpnext_drive_integrations/operations/
  release_checks.py`, `erpnext_drive_integrations/custom_hr/app_release.py` (the limit), this entry. AI-assisted by
  Claude Code.
- **Where (SOP, guide):** `docs/sop/production-release.md` step 1 (the release step listing users whose "Restrict IP" names the proxy's network), `docs/guides/phone-app.md`.

### The phone app's ERP sign-in returns to `/signed-in`, outside `/app` (P134)

- **Decision (1 December 2026, found by the mail work):** the native app's return link moves from `/app/signed-in` to
  **`/signed-in`**. Frappe 16 redirects `/app/*` to `/desk/*` and keeps the query, so when the link opened in a
  browser (the app not installed, or Android did not verify the link) the sign-in code was carried into the Desk and
  through the sign-in gate. `/signed-in` is a plain page (`www/signed_in`) that removes the code from the address bar
  without reading it and says "Open the app"; the sign-in gate lets exactly that path through
  (`deployment/config/proxy/identity-apps.yaml`), as `/mail-signed-in` for the mail sign-in (P148). Only `/signed-in`
  is accepted in the profile (the path the gate lets through; an allow list, not a block list). No transition period: the app is on the test site
  only, and the build's `erpAppLinkPath` changes in the same round.
- **PKCE, checked at the same time:** Frappe 16.60.2's own server does not require PKCE (it saves a challenge only
  when one is sent and accepts `plain`), so a public client's code could be redeemed without a verifier. Our app
  clients were already held to S256 by `portal/mobile.py` (`code_created`); the register entry FRAPPE-32 said Frappe
  did it and is corrected, and a test for a code without any challenge is added.
- **Where:** `portal/native_app.py`, `portal/hooks.py`, `www/signed_in.*`, `identity-apps.yaml`,
  `deployment/test-runtime.example.json`, the portal README, `docs/sop/native-app-link.md`, FRAPPE-32.
  AI-assisted by Claude Code.

### The phone app's settings from the server, its start answer, and a download page open before sign-in (P141, P142, P143)

- **One list of settings from the server (P141; owner, 1 December 2026: the developer's shape, "our
  recommendation").** `bootstrap` answers `settings`, one flat object, and `settings_version`. The keys, defaults and
  ranges are the developer's table on #212 (A3) minus `field_app_roles` (one app), plus `date_format` ("26 Nov 2026",
  management's choice) and `time_format` (24h, management's choice), set on the new Single doctype **Phone App Settings** and checked on save in
  `custom_hr/app_settings.py` (one place for every default and range). The security settings (the lock numbers, the
  photo size, the days a key may stay unused, the release's SHA-256) are owner-only, as on Field Face Settings. The
  face numbers come in the same object under their own names, so the phone has one list; they stay on their own page.
  A role may get its own modules (the table "Modules by role"; a person sees all their rows together). A key without
  a value (no mail domains, no release) is left out, so the app uses its own default.
- **Every change is a numbered settings version; a capture is judged by the settings in force when it was taken
  (G7).** Saving either settings page writes the whole list, with the time and who saved it, as a **Phone App
  Settings Version** that is never changed or deleted. `bootstrap` and `phone_state` answer the number; a different
  one tells the app to read the settings again. The server does not take the number a phone sends as the rule:
  a phone could send an older, laxer one. Why: a rule that changes while a phone is offline must not be bent by the
  phone.
- **Two of the numbers are the server's own rules too,** so phone and server never disagree: the automatic check-out
  (`auto_check_out_hours`, 12 by default, 1 to 24, fixed for each entry at its check-in: `auto_checkout_at`) and the
  age of a location at a capture (`location_max_age_minutes`, 5 by default, 1 to 30, judged at the capture's time).
  Both were fixed numbers in the code before (the agreements: a hard-coded choice becomes a setting when that code is
  next changed).
- **Who downloads the face files is not a setting.** P141 had planned `face_part_roles`; since G1 (owner, 1 December
  2026) a project manager never gets the files, and a setting could hand them back, so `face_phone.needs_face_part`
  keeps deciding.
- **The start answer (P142).** `employee_name`, `roles` (as `frappe.get_roles`), the organisation's word for what the
  person is (`role_word`, `role_words`: Admin, HR Head, HR Exec, Project Manager, Engineer, Supervisor; the owner's
  words), `latest_app_version` and `app_download_url`.
- **Mailboxes (M3).** Mailboxes are shared in the present setup (owner, 26 November 2026; no personal mailbox), so
  `bootstrap` answers `mailboxes`, `has_mailbox` (at least one) and `office_mailbox` (the first, for the shape the
  developer asked for). They come from how the mail server grants access, never from a second list kept by hand: the
  person's mail login (the private `cloud_mail_logins`, the same table as the sign-in service's mail scope, else their
  own address; it may be a shared account) reaches its own account and every group account it belongs to, read
  through the mail alerts' account-listing login (P149) and kept for ten minutes. Why: two places kept the same by
  hand drift apart; the app's own JMAP session lists the mailboxes in any case.
- **The download page (P143; owner, 1 December 2026: "show QR over there. note that the user wouldn't have generated
  key when he access this page").** `/app-download` and `/app-download/app.apk` open without signing in: the proxy
  lets exactly these two GET addresses past the sign-in gateway (`deployment/config/proxy/cloud-native-clients.yaml`,
  also on the test site). The page is self-contained (no scripts, no files behind the gateway) and shows the current
  release's version, size and SHA-256, the download button, install steps and a QR code of the page's own address (so
  a printed QR always leads to the newest release; P143's open point, decided: the page, not the file). The file is
  `app-<version>.apk` in the site's private folder `app-release/`, served by the web server with range requests, and
  only while it matches the SHA-256 the owner entered; otherwise the page offers nothing. Both are limited per address
  and hour (`app_download_per_hour`, 300 by default: a whole site behind one connection downloads at once).
- **After an independent review of the first version (same day):**
  - **The owner is named on the server, not by a role.** "Owner-only" meant any System Manager, which is also the
    admin, so it protected nothing. The owner is now a user listed in the private site config `custom_hr_owners`
    (`access.is_owner`; set on the server, never from the Desk); the user Administrator counts only while the site is
    installed, migrated or patched. Both settings pages use it, and compare with what the database holds, not with
    what the form says it held.
  - **Writes around the page do not count.** A stored security value that differs from the newest settings version is
    not used (the version's value is), and a value out of range falls back to its default key by key; both alert the
    admin. Only the server writes a settings version. A migrate alerts when server scripts are on. (The drift check
    compares files and commits, not site config, so it cannot see `server_script_enabled`; the alert is the check.)
  - **The stricter of then and now** for the two rules the server applies (location age, automatic check-out), and
    every place that applied them uses the setting (team marks, synced captures).
  - **`trace_visible_to` is applied by the server** (a task's trail); `key_unused_days` waits for the device keys
    (P82); `chat_one_to_one` and `mail_save_attachments` are the app's display choices.
  - **The per-address download limit counts phones:** the ERP's web server takes the address from the proxy's
    X-Forwarded-For, trusting only the proxy's network, one hop (`UPSTREAM_REAL_IP_*` in the ERP stack). Without
    Frappe's rate limiter the download refuses rather than serve unlimited.
  - **`latest_app_version` is the release the page really offers**, left out when none; the default announcement
    role is `HR User` only.
- **After a second review (same day):**
  - **The owner is bound to the sign-in identity, not to an ERP account.** `custom_hr_owners` entries are
    `{"user": ..., "sub": ...}`: the ERP user and the sign-in service's subject. `is_owner` is true only in that
    user's own session made by a verified sign-in as that subject (the session records its `sub`); a password
    session, or an ERP account renamed or made again under the owner's name by an admin, is not the owner. The cost:
    whoever administers the sign-in service can sign in as anyone, so is in effect the owner too (SOP).
  - **A save compares the security settings with the newest settings version**, not with the database, so a value
    written around the page cannot become official through someone else's save; only the owner can make it so.
  - **The admin is told once, hourly** (`app_settings.check_settings`), not on every read: a read may be rolled back
    and happens at every capture. The alert closes when all is well again.
  - **A task's trail is at permlevel 1** (System Manager only) in REST and the Desk; the app call answers it by
    `trace_visible_to`. Frappe's permission levels are per role, so "all" applies to the app call only.
  - **PKCE S256 also for every OAuth client our code made** (by its `software_id`), whatever the site config lists;
    when it cannot be read, the rule applies (fails closed).
  - **The return path is an allow list:** only `/signed-in`.
  - **Release together:** the promotion plan for the return path says to release the app build that uses
    `/signed-in` in the same batch (an older build stops signing in).
  - **Real client addresses are now stored.** With the web server taking the address from the proxy's
    X-Forwarded-For, Frappe's Access Log and Activity Log, the rate limits, `restrict_ip` checks and the onboarding
    replies' event rows (`onboarding/respond.py`, `ip`) hold each person's own address, no longer the proxy's.
    That is personal data: it stays under the same access and retention as those logs, and is named in the privacy
    notice when the notice is written. A user whose "Restrict IP" names the proxy's network would be refused after
    the release: `operations/release_checks.users_restricted_to_network` lists them first (a release step).
  - **Third review (same day):** every field of a trail row (Team Task Step) is at permlevel 1 too, and trail rows
    follow their task in lists and single reads (`team_tasks.permissions.step_query`, `step_has_permission`; the
    child table was not limited before). A held security value is a **critical** alert, and the owners named on the
    server get a notice and a mail (once per change of what is held). Server scripts are checked hourly. The
    sessions' `sub` column is added at migrate, with retries on a busy registry; a sign-in before that is stored
    without it (and proves no owner).
  - **Not done (optional): the address bar's code in the access log.** `/signed-in?code=...` still reaches the proxy's
    and web server's access logs with its query when the link opens in a browser. The code is single-use and bound to
    PKCE, so it is useless without the app's verifier; leaving it out of the logs needs a log format per path, noted
    for later.
- **Where:** `custom_hr/app_settings.py`, `app_start.py`, `mail_reach.py`, `app_release.py`, `access.py`
  (`is_owner`), `team_tasks/api.py` (the trail), the ERP stack's web server inputs, the doctypes Phone App Settings, Phone App
  Module Rule and Phone App Settings Version, `checkout.py`, `domain.py`, `service.py`, `face_phone.py`
  (`settings_version` in `phone_state`), `setup.py` (the first settings version), `API.md`, the module README
  ("Phone app settings"), `docs/sop/app-release.md`, `docs/sop/phone-app-settings.md`. AI-assisted by Claude Code.

### The server's re-check of a synced face capture runs in the background (P158 point 6(b))

- **Decision (owner, 1 December 2026: P158 "as you recommended", the developer's S11 on #225; built, then corrected
  after three independent reviews the same day):** `face_sync` no longer reads the photos itself. Each capture is checked
  against every rule that needs no photo (who may mark whom, the sync limit, a registered face, the hand-mark
  allowance and its capture session), stored with the state **`Checking`**, and answered at once. The server then
  reads the stored photo in the background with the same model, the same alignment and the same verdict
  (`face_offline.recheck`) and decides it once: `Matched` (recorded in the supervisor's name) or `Needs review` (the
  project manager's face queue, with its `reason`).
  - **One job per site, not per capture.** A sync asks for one drain job for each site it touched
    (`face_sync.drain_site`, on the `short` queue). The ask is made after the request commits: a drain of that site
    still waiting takes the new captures, and one already running (it may have looked for due captures before they
    were committed) gets one follow-up under a fixed ID (`<job>-next`; one already waiting takes those captures
    too). The job reads at READ COMMITTED (set and committed at its start, put back to REPEATABLE READ at its
    end), takes every capture that is due there, oldest first (`FOR UPDATE SKIP LOCKED`, so two jobs never take
    the same one; an index on site, state and due time serves the question, made when the capture's definition is
    imported at migrate), each with its own lock and commit, builds the face engine once, and after four minutes
    asks for the next job. When the due list cannot be read, or a capture that could not even be counted comes back
    in the same job, the job stops and leaves the rest to the sweep, so a fault never becomes a loop of jobs. Frappe refuses new jobs once its queue holds 500 (plus 50 per site); with one job per capture,
    30 to 50 supervisors syncing 20 captures at once would have reached it and lost captures. If Frappe refuses the
    job anyway, the captures stay `Checking` and the sweep queues the job again; nothing is refused.
  - **The rules at the time of the capture (G7):** the face settings in force when the capture arrived (match line,
    margin, live line, pick limits, self-update count and the rest) are kept with it and used by the job, each
    clamped to its allowed range today (the admin settings to theirs, the matching thresholds to face.py's); a
    number with no known range is not taken from the capture, a setting added since takes its current value, and
    pairs that must stay in order (the "resembles" floor below the match line, the candidate and live-face floors
    below their lines) take their current values together when the kept ones are not.
  - **Nothing of the rules changes.** The hand mark is counted when the capture arrives, as before, so its allowance
    cannot be used twice; the job adds the server's face numbers and score to its row. Picks, failed checks, the
    pick block, HR's notice and the project manager's notice follow the job's verdict. Marks of a removed supervisor
    (G4) go through the same job. A person who, between the capture's arrival and its check, became a project
    manager anywhere, lost the face part on their phone, or stopped supervising (or verifying for) the site goes the
    G4 way too, and its hand mark is marked withdrawn (kept, and counted nowhere; its attempt ID moves aside, so a
    new mark of that worker and shift gets the ID again).
  - **Counts while a capture is being checked:** a recognition still `Checking` ends that person's run of failed
    checks at that site (the phone recognised the worker and the supervisor moved on); the supervisor review counts
    the person's captures still `Checking` among their team marks (marks by hand left out: they are the hand marks
    themselves), so their hand marks are not measured against too few marks.
  - **One worker at a time:** the job locks the capture and then the worker's face record before it reads anything
    else, so two captures of the same worker decided at once cannot both miss the pick block, lose a self-update or
    move the cleared failures back. An online face-queue entry (`face_queue.add`) can take the worker's and a
    capture's locks in the other order, so the two can deadlock; that is accepted: it is rare, the database ends one of them at once, the
    online call answers with a retry and the job's try comes back after its wait.
  - **Safe to repeat, and the try limit holds:** the try is counted and committed before the photo is read, so a job
    that dies (a timeout, memory, a restart) still uses it up; `next_check_at` leases the capture to that job and
    delays the next try (`recheck_stale_minutes` times the tries so far), and is cleared once the capture is
    decided. Any failure, a deadlock or a lock wait timeout included (Frappe raises them as its own
    `QueryDeadlockError` and `QueryTimeoutError`, which its job retry does not cover), is rolled back and logged; the
    try stays counted and the lease brings the capture back after its wait. A capture that cannot even be counted is
    moved on and the drain goes on. After `recheck_tries` the capture waits for the project manager with the
    reason **`server_check_failed`** and no suggestion (so it can only be rejected and the worker marked again), and
    the admin alert inbox gets "A synced face capture could not be checked by the server".
  - **Lost jobs:** a capture still `Checking` `recheck_stale_minutes` after it was due is queued again every five
    minutes by the scheduler, and at each sync and state question of the person who took it. That sweep never fails
    the call it runs in.
  - **The app learns the decision** through the new call `face_capture_states` (POST only, because asking may queue
    a lost check again; the person's own captures; the worker's standing only while the worker is still theirs), or
    by sending the capture again.
  - **What the job needs is kept only until it has decided** (the phone's claim, its five face points, the rules in
    force and the app version, in hidden fields), written and cleared without a version row, so the capture's
    history keeps no copy. The app version reaches the entry the job records.
  - **Settings:** `recheck_tries` (default 3, 1 to 5) and `recheck_stale_minutes` (default 5, 2 to 30) in Field Face
    Settings, checked on save.
  - **Release:** `bench migrate` must run with the new image before it serves (the promotion map says so, naming
    Field Face Capture, Field Face Attempt and Field Face Settings): a sync served by the new code before the
    migrate would be refused for every capture (the new state is unknown), and every count of hand marks reads the
    attempt's new `withdrawn`. The
    test site must show what unit tests cannot (the promotion map lists it): two drains of one site at once, a
    worker with a long history, and a forced deadlock.
- **Why:** reading a photo takes the server about half a second per capture; a phone syncing 20 captures at the
  start of a shift waited ten seconds or more, and 30 to 50 supervisors syncing at once held every web worker
  (P144's load test). The sync now answers in the time of its database writes. The load test on the test site
  (P144) measures it.
- **How it runs on the test site:** the job runs on the ERP stack's queue workers (`queue-short`, `queue-long`),
  which the test site runs; it does not need the scheduler, which the test site does not run. Without the
  scheduler the five-minute sweep does not run there, so a lost or failed check is queued again at the person's
  next sync or state question.
- **Where:** `custom_hr/face_sync.py` (`queue_recheck`, `drain_site`, `check_capture`, `_decide`, `_decide_team`,
  `_decide_removed`, `sweep_checking`, `capture_states`), `face_attempts.py` (`last_recognition`, `withdraw_hand`),
  the Field Face Attempt doctype (`withdrawn`), the Field Face Capture controller (the due index), `face_service.py`
  (`engine_configured`), `face_settings.py`, `face_api.py` (`face_capture_states`), `face_queue_rules.py`, the Field
  Face Capture and Field Face Settings doctypes, `handshake.py`, `hooks.py`, `deployment/promotion-map.json`,
  `API.md`, `tests/test_custom_hr_face_recheck.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** no manual step: the server re-checks by itself and a capture it cannot check goes to the project manager (`docs/sop/attendance-approval.md`); `docs/guides/field-attendance.md` (rules).

- **Owner (1 December 2026):** after the sign-out fix the browser stayed on the sign-in service's login page; "on the
  landing page". Signing in there opened the sign-in service's own app list instead of the Desk.
- **What:** test providers sign out through a test flow with production's two steps (end the session, then the ERP's
  `/signed-out`, which forwards to the landing page), made by `configure_test_clients.py`. Production is unchanged.
- **Why:** the isolated test sign-in service had only the first step, so it had nowhere to send the browser.
### Other approvals decided in the phone app, in front of ERPNext's workflow; nobody moves their own document's state; a Desk link on every waiting item (P118)

- **Decision (owner, 28 November 2026: "for other ERPNext approvals the app shows the actions each workflow has";
  1 December 2026: "finish up what's due from your side so the app development is not held up"; the app's points
  4.1 to 4.3 on #225):**
  - Each item of "what waits for me" carries `path`, its Desk link.
  - Three calls in the notification service: `approvals` (the list, with what each screen shows), `approval` (one)
    and `approval_decide` (take one of the workflow's actions). The list comes from the same waiting records as the
    numbers.
  - ERPNext's own workflow decides who may act, by role and condition; our call stands in front of it and adds: the
    version (required) and state the person saw are checked on the locked document (`decided`, someone else decided
    first, with who and when from the workflow's own comment; `changed`); two approvers at the same moment get
    `busy` (409) instead of a server error; a request ID (required) is carried out once (P103), and the same ID for
    another document or action is refused; a background submission or cancellation answers `queued`.
  - Only the business apps' document types are decided here (an allow-list), and the list's query names only them.
    Our own modules' documents keep their own calls and rules (for example a face registration is the project
    manager's alone), even when an admin attaches a workflow to one of them. The list comes in pages of 100 (`after`).
  - The amount comes from the document as it is now, never from an alert, and amount and title respect field-level
    permissions: Payment Entry `paid_amount`, Purchase Order and Purchase Invoice `grand_total`, Expense Claim
    `total_claimed_amount`; no amount for other types.
  - The Desk keeps ERPNext's own workflow buttons unchanged.
  - Point 4.3 (attendance review) was already true: revision on the locked entry, request ID once, `review_many` per
    entry, one's own entry refused.
- **Nobody approves their own document, on every path (owner, 1 December 2026: nobody approves their own request,
  across the organisation).** "Their own" means: who made it or an earlier version it was amended from; the employee
  it is for (a leave application, an expense claim, an Employee record); the employee a payment goes to.
  - The app's call refuses it (`own_document`) and shows such a person no actions; the document does not wait for
    them (no alert, not in their numbers or their list).
  - A guard on the saves that can move a workflow's state (validate, before submit, before update after submit,
    before cancel) holds the Desk's buttons, ERPNext's bulk approval, a direct save of the state field and our call
    to the same rule; Frappe's own workflow check has none, and the workflow's "allow self approval" is overruled. A
    save that does not move the state is not touched, so the documents ERPNext, Frappe HR and the payment apps insert
    and submit inside a person's request (a gain or loss Journal Entry, a payroll accrual and its slips, Attendance
    from a leave, attendance, shift or compensatory request, a payout) are made as before. Patches, migrations,
    installs, imports and the Administrator are not checked.
  - **What the document's own person may still do, because none of it is a decision:** send it for approval (only
    through a transition the admin ticked **Sends for approval**), withdraw it (a transition ticked **Withdraws the
    request**), cancel it (into a state of document status 2), and take it back into the workflow's first state.
    The last is deliberate: it is an undo, not an approval. Every other move of the state by them is refused. An
    explicit mark replaced the first idea, "a move out of the first state is sending", because a workflow that starts
    in its waiting state (Pending to Approved) would then have let its own person approve (review of P118). The migrate
    that adds the marks ticks the existing sending steps (out of a Draft first state, by the role that edits it, into
    another draft state), so existing workflows keep working; the admin ticks any new one
    (`docs/sop/workflow-approvals.md`).
  - **A document under an active workflow is submitted or cancelled through it** (decided on the reviews of P118),
    checked only where the person's own request names the document, never on the saves the system makes inside that
    request: on a document type with an active workflow, a submission (also a new document inserted already submitted) is refused when the workflow has a submitted state, and a cancellation only when the workflow has a transition into a cancelled state (as Frappe's own `can_cancel_document`; without one, a plain Cancel is how the document is cancelled). The entry points are Frappe's whitelisted calls that insert, save, submit,
    cancel or set a value (the client calls, the form's save, submit, update and cancel, bulk update,
    `run_doc_method`, cancelling all linked documents with their root; every document named is checked before Frappe
    runs or queues any) and, after the caller is signed in (an auth hook), the REST routes (`/api/resource`,
    `/api/v1/resource`, `/api/v2/document`, including v2's `/method/submit` and `/method/cancel` and v1's
    `run_method`), v2's `/method/run_doc_method` and the MCP endpoint.
  - **The Bank Reconciliation Tool makes drafts, and Data Import does not submit** (owner, 1 December 2026, "all as
    recommended"; the same decision is in #218's decision log, commit `6265197`): for a document type with an active
    workflow that has a submitted state, the tool's Journal Entries, Payment Entries and internal transfers (single
    and bulk, and its bank-entry and payment-entry "and reconcile" calls, which do the same) are made by ERPNext's
    own code as drafts, with only the submit held back, and the answer says which entry waits for approval; the bank
    transaction is matched after the approval. Data Import's "Submit after import" is refused for such a document
    type, on save and again at start, and so is a "Document Status" column of 1 (the row fails), so imports stay
    drafts. On the fifth review the same hold was put on ERPNext's other user-facing calls that make and submit one
    document (a payment request, a raw material request, a stock entry, a subcontracting order, an asset transfer, a
    project budget, a proforma invoice). Only the outermost document is held: one submitted inside another's
    submission goes through with it, so nothing is half submitted. The screens get the answer shape they expect, and
    the Desk shows a link to the draft. On the sixth review (owner's rule: an approval is never skipped), three more
    were closed: splitting a batch keeps its Repack Stock Entry as a draft and still answers the new batch; a
    Production Plan's "Make Material Request" and a Job Card's semi-finished stock entry run with their own submit
    switch off when Material Request or Stock Entry has such a workflow, so what they make stays a draft; and a
    Subcontracting Order asked to be submitted is saved as a draft instead (ERPNext catches errors around its own
    submit, so holding it would leave a "Submit Action Failed" comment). The wrappers take positional arguments, as
    Frappe's mapper sends them, and keep ERPNext's own HTTP methods. On the REST and MCP routes that run a document
    method through Frappe's own runners, which no override reaches (v2's fixed `run_doc_method`, v2's
    `/document/.../method/...`, v1's `run_method`, MCP's `call_document_method`), the Production Plan and Job Card
    methods are refused when they would submit what they make, pointing to the Desk button. Cancel All past Frappe's listing cap (which it
    hands to a discovery job) is refused like one without a list. The refusal is `not_through_workflow`, for everyone. The first attempt, a check of the
    document status on every save, was dropped: it broke the submits and cancels ERPNext makes inside a request and
    a plain Cancel on a workflow without a cancel step.
  - **A mark can never let a person decide:** saving a workflow refuses "Sends for approval" except on a step out of
    the first state into a draft state that waits for someone else's decision (not an end state, not a state only
    the sender moves on from), and "Withdraws the request" on a step into a submitted state. Every change
    to a workflow is kept in its history (change tracking on Workflow). The migrate ticks existing sending steps
    only the first time; later ones are ticked by the admin.
  - Frappe HR's own "prevent self approval" settings for leave and expense claims (which work without a workflow) are
    switched on at every migrate and cannot be unticked, not even by the System Manager: business rules, not an
    admin's choice.
  - The app decides only the business apps' document types (ERPNext, Frappe HR, India Compliance, India Payroll, the
    payment apps); on the test site on 1 December 2026 the only workflows were two inactive ones of the payment apps,
    on ERPNext's Payment Entry and Bank Account.
- **Why:** the app's Inbox must decide payments, purchases and leave without sending the person to the Desk, and a
  decision must never be made on something that changed or was already decided while the screen was open. The owner's
  rule must hold however a state is moved, not only through our call.
- **Where:** `erpnext_drive_integrations/notifications/approvals.py`, `entry_points.py`, `api.py`, `rules.py`,
  `events.py`, `hooks.py`, `setup.py`, `custom_hr/API.md` ("Other approvals in the app"), the notifications README,
  `docs/sop/workflow-approvals.md`, register FRAPPE-35, `tests/test_app_approvals.py`,
  `tests/test_notification_service.py`. AI-assisted by Claude Code.

### Face attendance always on; a project manager anywhere is one everywhere; marks of a removed supervisor go to the project manager; a project manager's check-out away from the site (P155, P158)

- **No face switch (owner, 1 December 2026, the legal opinion being done: "remove it. Face is always on, and a
  company-wide failure is handled by a code fix and a new release ... there is admin switch only to specify
  requirement of face recog for self attendance").** The server-wide switch (site config `custom_hr_face` ->
  `enabled`, P95, owner, 27 November 2026) is removed: `face_service.enabled()`, `require_enabled()` and
  `service.face_rules_on()` are gone, nothing reads the setting, and the refusal `face_off` is no longer sent (kept
  in `face_offline.CODES` and API.md as retired, for apps that still handle it). The P155 team-marking rules apply at
  every site. `bootstrap`'s per-site `face_on` stays in the answer, always true, for the apps that read it. The only
  face setting an admin switches is each site's **Face check at own check-in** (`own_checkin_face`, default Not
  required). Without a face engine, face checks answer `engine_off` and captures wait for the project manager, as
  before. The trial page `/face-trial` was hidden by the switch; it now exists only on the test deployment
  (`CLOUD_DEPLOYMENT_TIER` test). Why: with the legal opinion done, a switch that turns face off everywhere would only
  be a way around the hand-marking rules.
- **A project manager anywhere is one everywhere (owner, 1 December 2026, G1: "yes").** An enabled project manager
  (approver member) of any enabled site marks nobody (`save_capture`, `face_capture`, `face_identify`), registers no
  face (whatever other roles they hold, HR and admin included), asks for no re-registration and gets no face files
  on their phone (`face_phone.needs_face_part`), at any site: `access.project_manager_anywhere`,
  `refuse_project_manager`, code `not_allowed`. `bootstrap` answers `supervisor` and `verifier` false everywhere for
  them. Their own check-in and their approvals are unchanged; the face queue's record of a capture taken earlier is
  not refused. `service.project_managers_who_mark_anywhere` lists, read-only, who is a project manager at one site and
  a supervisor or engineer at another, for the release. Why: the approving authority never transacts, and one person
  cannot be the approver of some marks and the maker of others.
- **Marks of someone removed since go to the project manager (owner, 1 December 2026, G4: "yes").** Captures a
  supervisor or engineer took offline before being removed from the site, or before becoming a project manager, are
  accepted, not refused. A phone whose face part was withdrawn because the role no longer uses it
  (`face_phone.role_withdrawn`) still makes its last sync of captures (its offline attempts are refused with
  `face_part_not_granted`). A capture from a person who no longer marks at the site (`face_sync.removed_from`: a
  supervisor or engineer row of theirs there, switched off; or their phone's face part withdrawn and they marked
  there before) and taken before the removal (`removal_bound`: the phone's withdrawal, or the row's last change) waits
  in the project manager's face queue with the reason `supervisor_removed`; `captured_by` says who made it, the
  server's own match is the only worker the project manager may approve, and nothing of it counts (no attempt, pick
  or hand mark). The project manager's approval records the entry in that person's name, without their team rights,
  marked `captured_by_removed` (new field on Field Attendance Entry). A capture taken after the removal is refused
  (`not_allowed`). What is not covered: a person still marking at another site whose row here was deleted rather than
  switched off (no time of removal is known), whose captures are refused as before.
- **A project manager's own check-out away from the site (owner, 1 December 2026, Q5: "yes").** Treated as their
  check-in: outside the fence or without a location it is accepted, `checkout_method` says so, the entry is marked
  `checkout_outside_fence` (new field) and `hr_confirmation_required`, and HR and the admin are told. One HR decision
  covers the day: a check-in still waiting is decided with its check-out. A day already approved stays approved and
  waits for HR's confirmation of the check-out (`hr_confirmations` lists it with `checkout_only`; an earlier
  confirmation of the check-in is cleared and kept in the entry's versions). `hr_confirm` on such a day
  (`service.confirm_checkout`): Approve confirms it; Reject keeps the day and its HR attendance and opens an
  attendance exception (P156), where HR puts the day right. Everyone else's check-out keeps the fence.
- **Where:** `face_service.py`, `service.py` (`capture`, `submit_entry`, `self_checkout`, `hr_confirmations`,
  `hr_confirm`, `confirm_checkout`, `project_managers_who_mark_anywhere`), `access.py`, `domain.py`
  (`may_hr_confirm`), `face_phone.py`, `face_queue.py`, `face_sync.py`, `api.py` (`bootstrap`, `entry`),
  `www/face_trial.py`, the Field Attendance Entry record; API.md and the module README; tests in
  `tests/test_custom_hr_face_switch.py` (rewritten: there is no switch) and the new
  `tests/test_custom_hr_pm_everywhere.py`, and the updated suites. The mobile contract's fingerprint is renewed.
- **Where (SOP, guide):** `docs/sop/field-project-setup.md`, `docs/sop/team-capture.md`, `docs/sop/own-check-in.md`, `docs/sop/attendance-approval.md`, `docs/sop/field-phones.md`, `docs/guides/field-attendance.md` (P162).

### A project manager approves and never does transactional work: moves, the face queue, their own check-in; the admin is the System Manager

- **Moving workers: HR and the admin only (owner, 1 December 2026).** `api.move` (`service.transfer`) is for HR (HR
  Manager, HR User) and the admin (System Manager, Administrator): any worker of the site, to another of its
  supervisors, and the move is reserved (`locked`), as an approver's was. The worker's own supervisor keeps their
  existing right to move their own team's workers (ongoing, or for one shift as a temporary assignee), never a
  reserved one. A project manager (site approver) or an engineer is refused (`not_allowed`, "Only HR or the admin can
  move workers."). `team` answers `can_transfer` the same way and lets HR and the admin read a site's team. There is
  no move between sites; `enroll` (the admin) is the only other assignment path, and no approver could use it.
- **The face queue: approve the server's suggestion or reject (owner, 1 December 2026).** A capture keeps the worker
  the server's own face match found (`suggested_employee` on Field Face Capture; the queue's match, or the server's
  match in a synced capture's re-check). `face_queue_resolve` approves only that worker (`not_suggested` for any other,
  `no_suggestion` when there is none: reject it) and records it as the server's match. Why one worker and not the
  closest workers of an uncertain capture: choosing among look-alikes is choosing by name, which the project manager
  never does. A rejection opens a P156 attendance exception (kind Rejection; a capture is no entry, so the exception
  names it in the new field `face_capture`, with the suggested worker as `employee`) and tells the supervisor to mark
  the worker again under the hand-marking rules. The lists answer `suggested_employee` and `can_approve`; the
  supervisor's own list never names the suggestion. The web page's queue now offers only "Approve the suggested
  worker" and "Reject".
- **A project manager's own check-in away from the site (owner, 1 December 2026).** A site approver checking in at
  their own site has no fence, since they go out on official work: outside the fence or without a location it is
  accepted, marked (`outside_fence`, `hr_confirmation_required` on Field Attendance Entry), never approved
  automatically and never sent to the site's approvers; HR and the admin are told (bell and Inbox, no names) and
  confirm or reject it with the new calls `hr_confirmations` and `hr_confirm` (through the request log; who and when
  in `hr_confirmed_by`, `hr_confirmed_at`; a rejection opens an exception, as every rejection does). `review` refuses
  such an entry. Inside the fence, self-approval stays as before. The location must still be accurate and real, and
  the check-out keeps the fence (not decided; the automatic check-out closes the day). Everyone else keeps the fence.
- **The admin is the System Manager; "Field Attendance Manager" is retired (owner, 1 December 2026, "all as
  recommended").** `access.is_manager` is the user Administrator or a System Manager; the role is no longer created on
  install or migrate, and its permissions on the custom_hr doctypes are merged into the System Manager's (export
  added where it had it); texts say "the admin". The role is not deleted in code: a site may still have users holding
  it, and it gives nothing here any more. **At release, the owner's agent checks which production users hold it and
  gives them System Manager or HR as the owner decides.**
- **One person, one place at a site (owner, 1 December 2026, "all as recommended").** The Field Site refuses a site
  whose enabled members make one person both its project manager and a supervisor or engineer
  (`pm_also_marks`: "A project manager approves and does not mark attendance: the same person cannot be the project
  manager and a supervisor or engineer of a site."). Existing data is not changed: the rule applies when a site is
  next saved, and `service.sites_with_project_managers_who_mark` lists the sites that break it (read only) so the
  owner's agent can show them before release.
- **Nobody registers their own face (the MD, 1 December 2026).** `require_registrar` refuses when the worker's Employee
  is linked to the registering user, HR and the admin included ("You cannot register your own face. HR registers
  it.", `not_allowed`); HR registers staff faces at the office.
- **Where:** `access.py` (`is_manager`, `is_hr_or_admin`, `HR_ROLES`), `service.py` (`transfer`, `self_capture`,
  `hr_confirm`, `hr_confirmations`, `sites_with_project_managers_who_mark`), `domain.py` (`approver_own_location`,
  `may_hr_confirm`, `project_managers_who_mark`), `face_queue.py`, `face_sync.py`, `attendance_exception.py`,
  `face_service.py` (`require_registrar`), `guards.py`, `api.py`, `setup.py`, the doctype permissions, the web page's
  queue; tests in `tests/test_custom_hr_roles_and_moves.py` and the updated suites.
- **Where (SOP, guide):** `docs/sop/field-roles.md`, `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md` (the direct moves were replaced the same day by team requests, P159) (P162).

### Team marking by face at every site; a face is removed only by HR or the admin; only the project manager confirms a registration (P155)

- **No per-site face switch (owner, 1 December 2026: "go with what my colleague wanted"; the MD: team (field)
  attendance is always by face, at every site, from day one, with no photo-only rollout).** The Field Site switch
  "Face attendance at this site" (`face_attendance`) that P155 added the same day is removed, with its controller
  guard (`check_face_switch`), its rule (`face_offline.site_face_switch`) and its code `face_switch_owner_only`. The
  P155 team-marking rules (no mark without a confirmed face, hand marking or picking only after the capture
  session's failed checks, `match_not_confirmed`, the photo check, the project manager's approval of hand marks, the
  weekly counts, the sync limit) apply wherever the server's face switch is on (`face_service.enabled()`, site
  config `custom_hr_face` -> `enabled`). `bootstrap`'s per-site `face_on` is that switch; `face_service.site_face_on`
  is removed, and `service.face_rules_on()` reads the server switch. Identification and the phone's sync run only
  where the switch is on, so their old "where the rules do not apply" paths are removed (`face_identify` no longer
  refuses with `mark_by_hand`; a pick always needs its session). Where the switch is off, online team marking stays
  as before. The per-site **Face check at own check-in** (`own_checkin_face`) stays as it is. A value the removed
  field left in the database is never read.
- **A face is removed only on set conditions, and only by HR and the admin (owner, 1 December 2026: "face will be
  removed only on certain conditions, not at will. re-registration is such a situation however it doesn't involve
  removal of face but registering removes earlier phase in the backend automatically. HR and Admin only can do that.
  Project Manager as an approving authority can never do transactional operations such as enrolling and
  removing").** `face_withdraw` keeps its two reasons (`employment_ended` once the employment has ended,
  `wrong_face`); who may remove is now `face_service.may_remove`: the HR roles (`HR_ROLES`: HR Manager, HR User) and
  the admin (System Manager, or the user Administrator). A supervisor, engineer or project manager is refused with
  `not_allowed` ("Only HR or the admin can remove a face. Tell HR."), checked before anything is read;
  `face_offline.deletion_allowed` takes `hr_or_admin` for both reasons. The role "Field Attendance Manager" is not
  treated as the admin here (the owner: the organisation has no such designation); other code that still names it
  is a separate decision. `require_enroller` is removed; `may_enrol` stays for reading only (a worker's standing,
  the people list), so project managers keep their read access.
- **Re-registration removes nothing:** a re-registration the project manager confirms replaces the earlier face in
  `confirm_registration` (the new templates take the place of the old ones, the old face's self-update templates
  and counts are cleared, the phones get the change); no removal, consent end or block happens. A test asserts it.
- **Only the project manager confirms a registration, of every kind (owner, 1 December 2026, "4=ok"):** first,
  second, look-alike, re-registration and after a deletion, never the person who registered it, nor the one who
  asked for the re-registration, nor the worker. An HR manager no longer confirms second registrations or
  look-alikes (`CONFIRMER_ROLE` keeps only lifting a blocked face and HR's notices), and `face_registrations_pending`
  lists for each project manager the registrations of their sites' workers. A worker without a site is refused with
  the new code `worker_has_no_site` ("This worker has no site, so no project manager can confirm the face. Assign the
  worker to a site first."): nobody else decides in their place (before, the Field Attendance Manager did). Why:
  confirming is an approval, which is the project manager's job, while registering and removing are transactions,
  which the project manager never does.
- **Where:** `face_service.py` (`may_remove`, `withdraw`, `may_confirm`, `confirm_registration`,
  `registrations_to_confirm`, `identify`), `face_offline.py` (`deletion_allowed`, `CODES`), `face_sync.py`,
  `service.py` (`face_rules_on`), `api.py` (`bootstrap`), `guards.py`, the Field Site record; API.md, the module
  README and the SOPs; tests in `tests/test_custom_hr_face_rules.py`, `tests/test_custom_hr_face_enrolers.py`,
  `tests/test_custom_hr_face_review.py`, `tests/test_custom_hr_exception.py`. The mobile contract's fingerprint is
  renewed (bootstrap's code changed; its answer is the same shape, so older apps keep working).
- **Where (SOP, guide):** `docs/sop/team-capture.md`, `docs/sop/field-project-setup.md`, `docs/guides/field-attendance.md` (the server switch and the removal by HR were replaced the same day) (P162).

### Server points for the phone app's first release (P158)

- **Decision (owner, 1 December 2026: "as you recommended"):** nine additive server points, so the app's first
  release can be supported and diagnosed; older apps keep working.
  - **The contract covers every call the app makes:** the team tasks, the Inbox, the notification service's and the
    phone alerts' calls join the fingerprint, and so do the two functions that shape a phone alert
    (`mobile_push/rules.py` `message` and `priority`, named in `contract.SHAPES`: they are no calls, but the app reads
    what they make).
  - **A code on every refusal of a decision:** `review`, `verify` and `review_many` answer each refusal with a
    `code` (`changed` beside `TimestampMismatchError`, as the face decisions do; `not_allowed`, `not_approver`,
    `own_record`, `not_pending`, `not_ready`, `attendance_exists`, `selection_size`, `not_found`,
    `employee_inactive`, `request_id_invalid`). In `review_many` each entry keeps its `code` (`changed`,
    `not_allowed`, `refused`, which older apps read) and gains `rule`, the rule's own code. The team tasks keep their
    HTTP 200 `{ok: false, code}`.
  - **A dead phone address is deleted** (the developer's point G-signout; owner: "as recommended"): when Google
    answers `NOT_FOUND` with the error code `UNREGISTERED` (the address is gone: the app was removed or the address
    replaced), the Mobile Device row is deleted for good, as at sign-out, instead of only being switched off, so no
    dead push address is kept. A bare 404, or `NOT_FOUND` without that code (what a wrong project in the key file
    answers for every phone), still changes nothing.
  - **Quiet alerts at normal priority:** a `remove` message shows nothing on the phone, so it goes at FCM's `NORMAL`
    priority and is no longer collapsed (several removals queued for a sleeping phone each name their own alert;
    collapsed, all but the last were lost). Decisions, work, returned entries and reminders (a reminder rings again
    on the phone) stay `HIGH`.
  - **Version and clock:** the app sends `X-App-Version`; it is kept on the request log rows and on the attendance
    entry it saves. `bootstrap`'s `version` names the deployed commit (`0.2.0+<commit>`, from the site config
    `release_commit` or the `release.json` that the build render writes from the tested commit; `0.2.0` without
    one). `bootstrap` and every phone answer carry `server_now_utc` and `time_zone`.
  - **A restore marker:** `data_epoch` in `bootstrap` and in every phone answer, raised by the restore step after
    the data is loaded (and by one bench command after any other restore). It is set to at least the restore's time
    in seconds, not just one more, so a second restore of the same backup still gives a new value. A phone that sees
    a new value asks `request_status` again for every save it holds.
  - **Indexes:** three composite indexes on Field Attendance Entry, made at migrate by the controller's
    `on_doctype_update`, for the lookups every screen makes.
  - **HR and the admin without an Employee:** HR Manager, HR User, the Field Attendance Manager and the System
    Manager may use the app without an Employee record; they get no own check-in sites.
  - **Real memberships in `sites[]`:** a manager's `supervisor`, `approver` and `verifier` say what they really are
    at each site; a site seen only as manager is `managed: true`. The flags are hints: the server checks every call
    itself and a manager may act everywhere as before. For an older app a manager without memberships now sees no
    capture or approval buttons at those sites (the owner's point R6).
  - **One rule for an engineer:** an engineer counts as the engineer at a site only when an enabled supervisor there
    is assigned to them (`access.engineer_at`); bootstrap's `verifier` and the face part (`needs_face_part`) both use
    it. A supervisor gets the face part through a supervisor membership (before: any team membership, so a person
    with the supervisor role who was only an approver at a site got it too).
- **The face re-check in a background job** was built afterwards: see "The server's re-check of a synced face
  capture runs in the background (P158 point 6(b))" above.
- **Why:** the app's first release needs every refusal to be told apart without reading sentences, a report from a
  phone to name the server and app versions, the phone to notice a restored server, alerts that Android does not
  hold back, and screens that show what the person really is.
- **Where:** `custom_hr/handshake.py` (new), `contract.py`, `api.py`, `access.py`, `domain.py`, `service.py`,
  `request_log.py`, `face_phone.py`, the Field Attendance Entry and App Request DocTypes and controller,
  `mobile_push/rules.py`, `mobile_push/sender.py`, `public/custom_hr/field.js` (the web page still offers a manager
  every screen at a `managed` site), `tools/render_runtime.py`, `tools/restore_test_data.py`, `API.md`, the custom HR and mobile
  push READMEs, `docs/disaster-recovery.md`, register FRAPPE-34. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/field-phones.md`, `docs/guides/phone-app.md` (P162).

### Field attendance fully by face; marking by hand only as a small, watched allowance (P155)

- **Decision (owner, 1 December 2026):** "my objective is to fully automate field attendance so manual errors or
  lapses can be minimized. at the same time a small allowance is given to supervisor to avoid workers suffering from
  a genuine issues." Business rules in code; every number an admin setting (Field Face Settings) with a default and a
  range checked on save.
- **A per-site rollout switch** (removed the same day, see "Team marking by face at every site" above): Field Site
  **Face attendance at this site** (`face_attendance`, off by default). The
  rules below apply where the deployment's face switch (site config) and the site's switch are both on, so a
  deployment is switched on site by site, after its workers are registered; `bootstrap`'s `face_on` reflects both.
  Once on, only the owner (System Manager) switches a site off, enforced in the Field Site controller.
- **Team marking by face** (online `save_capture` and the phone's `face_sync`), for a present worker: no mark at all
  for a worker without a registered face (`face_not_registered`): hand marking is only for registered workers; the
  mark says how the worker was chosen (`face_needed`); a mark by hand only after `failed_checks_mark_by_hand` (default
  5, range 1 to 5) **failed face checks in a row** (`mark_by_hand_not_open` otherwise), with a photo. The 10-minute
  window (`failed_checks_minutes`) is removed. An absent worker is marked as before (nobody is photographed absent).
- **"In a row" is per capture session, not per worker** (the developer's review, settled by the coordinator on
  1 December 2026): before the pick or the hand mark the phone does not know who is in front of it. A session is one
  supervisor capturing one person at one site; it ends when they move to the next person or a face is recognised.
  The mark sends its session's attempt IDs (`session_attempts`); the server counts those recorded as failed face
  checks, each once by its ID, by the same person at the same site, of no worker yet or of this worker, not used by
  another mark, within `attempt_window_minutes` (default 10) before the mark. Online, a `face_identify` with an
  `attempt_id` that recognises nobody the person records is kept as such a check; offline, the phone's synced
  attempts are (with the site they were made at). A mark that uses them makes them that worker's and that mark's. The
  per-worker counts (re-registration, the supervisor review, the standing) stay per worker, since the mark names
  the worker. The standing's `mark_by_hand` keeps the per-worker count in a row, the rule where a site's face rules do
  not apply.
- **Picking a name is part of the allowance (owner, 1 December 2026, "all as recommended"):** where the rules apply,
  a picked name (`chosen_by: picked` online and synced, and `face_identify` with a picked `employee`) is allowed only
  when its capture session's failed checks open it, and is then treated exactly like a hand mark (counted, its photo
  compared, always approved by the project manager); the pick block and the SOP's pick table keep working. Where the
  rules do not apply, picking stays as today.
- **One supervisor review, not two (owner, 1 December 2026, "all as recommended"):** the older picks watch
  (`face_sync.watch`, setting `supervisor_watch_percent`) is removed, now that picks count as hand marks; its field is
  removed from Field Face Settings (a stored value stays in the database unread). The review acts in one function,
  `supervisor_review_due(supervisor, site, hand_marks, team_marks, percent, window_from, window_to)`, which today
  sends the notices and the inbox alert (once per supervisor in a rolling 7 days, no names in the texts) and after the
  merge with P156 opens a "Supervisor review" exception with the same arguments. Where a site's face rules do not
  apply, picks are no hand marks and nothing watches them any more.
- **A recognition clears only the run of failed checks (owner, same decision):** the capture session's run (a
  recognition of the worker, or this person's recognised mark of someone else at the site, ends it) and the existing
  failed-attempt clearing; never the pick block nor the 7-day hand-mark counts, which measure what the supervisor did.
- **A mark by face is the server's word (the coordinator, 1 December 2026, closing a way around "team marking
  always by face"):** where the rules apply, an online `save_capture` with `chosen_by: matched` names the
  `attempt_id` of the `face_identify` whose server answer matched exactly this worker; the server kept that match (a
  `match` row of Field Face Attempt) and accepts it only from the same person at the same site, within
  `attempt_window_minutes` before the mark, unused by another mark, then marks it used (`match_not_confirmed`
  otherwise). Synced captures already go through the server's re-check, the face queue's matches are the server's,
  and a worker the project manager chooses in the queue is recorded as picked or by hand, so no other online path
  records `matched` on the app's word.
- **"Registered" means a confirmed registration:** `face_not_registered` reads the templates in use; a registration
  still waiting for the project manager (P156 makes a first one wait) does not count.
- **The hourly limit of face checks never opens marking by hand:** `limit_reached` only means wait (owner, same
  decision). Nothing on the server treated it otherwise; it is now written down in API.md.
- **Each hand mark is watched:** it is a `hand` row of Field Face Attempt;
  `hand_marks_before_reregistration` (default 3, range 3 to 5) of them in a rolling 7 days open
  re-registration of the face; its photo is compared afterwards on the server with the worker's registered face (a
  background job; below the match line or no clear face: the entry is marked `hand_photo_mismatch` and the site's
  project managers are told, with no face data; no engine: "Not checked", never a failed mark); the entry **always
  waits for the project manager's approval**, even at a site that approves automatically (a hand mark at every site;
  a picked name where the rules apply); and the **supervisor review**: when a supervisor's hand marks in a rolling
  7 days reach `hand_mark_review_percent` (default 10, range 5 to 15) of their team marks in the same days, HR, the
  project manager and the admin inbox are alerted, at most once in 7 days per supervisor, modelled on the supervisor
  watch. "A week" in both rules is a rolling 7 days, never a calendar week (the coordinator, 1 December 2026).
- **A phone that has not synced for `days_without_sync_stop` days marks nobody**, by face or by hand: default 2,
  range 1 to 3 (was 3, 1 to 14), owner-only; the server refuses a synced capture taken more than that after the
  phone's previous complete sync (`phone_sync_too_old`). The wipe after `days_without_contact_wipe` (7) must still not
  come before it. (Superseded on 6 December 2026: after those days the phone hides and locks, it does not wipe; see
  "No wipe after days without contact: the phone hides and locks".)
- **Own check-in by face:** Field Site **Face check at own check-in** (`own_checkin_face`: Not required, the default,
  or Required). Required, a selfie is always needed and must match the person's own registered face on the server
  (`face_not_registered`, `own_face_not_matched`); a missing engine refuses (`engine_off`) rather than letting an
  unchecked check-in through.
- **Defaults chosen:** the owner's numbers (5 in a row, 3 hand marks, 10 %, 2 days); the rolling 7 days of both
  weekly rules fixed, as decided; the session's span is the existing `attempt_window_minutes` setting.
- **Where:** `face_offline.py` (`standing`, `team_mark`, `session_counted`, `sync_fresh`, `review_reached`,
  `site_face_switch`),
  `face_attempts.py`, `face_sync.py` (`_face_rules`, `hand_review`), `face_service.py` (`site_face_on`,
  `identify`, `session_check`, `session_failed_check`, `check_hand_photo`, `check_own_face`), `service.py` (`capture`, `hand_needs_approval`,
  `self_capture`), `guards.py`, the Field Site, Field Attendance Entry, Field Face Attempt and Field Face Settings
  records; tests in `tests/test_custom_hr_face_rules.py`.
- **Where (SOP, guide):** `docs/sop/team-capture.md`, `docs/sop/own-check-in.md`, `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md` (P162).

### Every save happens once, also under a race (P157, first part)

- **Decision (MD and owner, 1 December 2026: "like how Razorpay works"):** the phone resends on a weak signal; a
  resend with the same request ID is never carried out twice and gets the first answer back, also when it arrives
  while the first call still runs.
- **The race (`custom_hr/request_log.py`, `once`):** a resend's insert of its request ID waits at the unique index
  until the first call commits, then fails as a duplicate. Its earlier plain read cannot see the first call's row:
  under MariaDB's InnoDB, at REPEATABLE READ, plain reads answer from the transaction's first snapshot, so the
  resend was refused as "already used" although the save had worked. After the duplicate error the row is now read
  with a locking read (`LOCK IN SHARE MODE`), which reads the newest committed row and waits while the first call
  still holds it. Shared, not `FOR UPDATE`: the duplicate error already leaves a shared lock on the row, and several
  resends upgrading to exclusive locks would deadlock one another. The first read stays a plain one: a locking read
  of an unused ID locks the index gap, and two first calls would deadlock on their inserts.
- **When the first call has not finished** (the database's lock wait ran out, a lock cycle among several resends was
  broken, or the row has no answer yet), the resend is answered 409 with the code `in_progress`: nothing was done by
  it and the app sends it again. The same answer comes when MariaDB's snapshot isolation (on by default since 11.6;
  we run 11.8) refuses the locking read of a row newer than the snapshot; the next resend starts with a fresh
  snapshot and gets the first answer from its plain read. "Already used" (someone else's ID, or another call's) now carries the code
  `request_id_used`, as the other refusals carry theirs. A call without a request ID works as before.
- **`face_enrol` takes an optional `request_id`** (`request_log.once('face_enrol', …)`, as
  `face_registration_decide`): a resend after a lost answer makes no second registration and does not replace the
  consent just recorded. The contract fingerprint is renewed (additive).
- **Not yet (the rest of P157):** request IDs for the other writes that still lack one, and their retention. Done
  below.
- **Where (SOP, guide):** no manual step: the server keeps each request ID; `docs/guides/phone-app.md`.

### Every write the phone app makes happens once (P157, the rest)

- **Decision (owner, 1 December 2026, "all as recommended"; the developer's S-I1 to S-I9 and points 6.1 and 6.2 on
  the working thread):** every write the app makes takes the action's number, and a resend, also days later, gets
  the full first answer and changes nothing.
- **One log for every write (`request_log.once`):** attendance, faces, Tasks, the Inbox's `read`, the push address
  and the photo store. `save_capture` and `face_capture` are kept under their `capture_id` and `upload_photo` under
  its `client_id`, because that is the ID a resend repeats (a Draft's corrections keep the entry's `request_id` and
  send a new `capture_id`). The ID is the argument or, without it, the `X-Request-ID` header (only when that is an
  ID; another tool's tracing value is ignored, so the header never turns a call away).
- **A fingerprint of what was sent** (SHA-256, sorted keys; only the hash, in App Request's new `content_digest`) is
  kept beside the first answer. The same ID with other content is refused with `request_id_mismatch` rather than
  answered with the first answer of something else. Before, only Tasks and `save_capture` compared content; Tasks
  kept theirs shortened in the call's name, and those rows are still compared.
- **The full first answer** comes back with `repeated: true`, also for `self_check_in` and `save_capture`, which
  before answered a resend with `name` and `state` only. When the first answer is no longer kept, the entry itself
  gives the same fields.
- **How long:** `request_keep_days`, an admin setting (Field Face Settings), default 90, range 90 to 365: at least as
  long as a phone may stay offline, so a resend after a long gap is still answered, not carried out again. The daily
  purge reads it.
- **`request_status` for the app's outbox:** answers `received`, `state` (`done` or `not_received`) and `keep_days`
  for every write. An ID never received, refused (a refusal keeps nothing), forgotten or someone else's answers
  `not_received` with nothing more, so nobody learns what another person did; the app sends the same call again with
  the same ID.
- **Not included:** team moves (`move`, `enroll`) and `face_withdraw`, which P159 rebuilds; they get the ID there.
  The leave, delegation, crash-report and workflow-approval writes come with their own items (P145, P110, P150, P118).
- **After the independent review of `60a28c1`:**
  - **The phone app must send an ID** (owner's decision, 1 December 2026: there is no older phone app; the first
    release is the first): a write with `X-App-Version` and no ID is refused `request_id_needed`. The web pages, which
    send no app version, keep working without one.
  - **No commit inside a call that keeps its ID.** `face_phone.register` committed its refusal so the admin would see
    it; that also committed the ID's row without its answer, and every resend would have waited for 90 days. The
    refused phone's record is now written by a background job queued at once (`record_refused`), and the log treats a
    row without its answer older than 10 minutes as abandoned (removed, the request carried out), as a net.
  - **A pick is kept once per `attempt_id`** (`face_identify`), so a resent pick counts once towards the picks and
    hand-mark limits and the project manager is told once; a pick without one is refused (`attempt_id_needed`).
  - **Two IDs for one call** (header and argument differ) are refused (`request_id_mismatch`).
  - **A repeat reads now's fields again** (the phone's state, limits, clock, restore marker, the face part's
    version), so a resend cannot keep a phone on face data that was taken away.
  - **Rate limits count new calls only**; a resend that gets its kept answer is not counted.
  - **Tasks' proof photo is part of the fingerprint** (its hash, not "a photo or none").
  - **A payload that is no object** is refused `payload_invalid` instead of a server error.
  - **MariaDB's snapshot-isolation error (1020)** is already raised by the pinned Frappe (v16.60.2) as
    `QueryDeadlockError` (`frappe/database/mariadb/database.py`, `is_deadlocked`: `ER.LOCK_DEADLOCK` and
    `ER.CHECKREAD`), which `_busy` catches; nothing to add. A test of two identical calls at once on the test site
    is still due (P144).
  - **The tests:** Tasks and the photo store now run the real request log on an in-memory table
    (`tests/request_log_site.py`); two test files had their `if __name__` block before their last tests, so CI (which
    runs each file as a script) skipped those tests; fixed.
- **After the re-review of `22d316f`:**
  - **The refused phone's record** is written by its job only when the record is still as the refused call saw it
    (its `modified`, or no record), and never over a revoked one: a registration that succeeded, a revocation or a
    lift since wins. **One record per person and phone:** a unique index on Field Face Phone (`user`, `device_id`),
    added at migrate only when no duplicates exist; a patch before the model sync reports any (as a count, no names)
    and never fails the migrate.
  - **`save_capture` neither reads nor compares `X-Request-ID`:** its payload's `request_id` names the entry, not the
    call. API.md's table says each call's key and what it does with the header.
  - **A pick is kept under `<attempt_id>:pick`**, so it may reuse the attempt ID of the face check before it.
  - **The phone app sends `X-App-Version` only from its own API client**, never from web content it shows.
  - **The no-commit test** covers every module the log wraps (custom_hr, its record controllers, team_tasks, the photo
    store, the push calls).
- **Where (SOP, guide):** no manual step: the server keeps each request ID; `docs/guides/phone-app.md` (P162).

### Exceptions for supervisor reviews, a first face registration approved, HR's attendance after a rejection, no send-back in the engineer's check (P156)

- **Decision (owner, 1 December 2026, "all as recommended" plus one change):**
  1. **A supervisor review opens an exception.** Field Attendance Exception gets a `kind`: `Rejection` (default) and
     `Supervisor review`. A supervisor review has no entry; it names the supervisor, the site, the rolling seven
     days (from, to) and the counts (marks by hand, team marks, percent), and is reviewed and closed the same way.
     `attendance_exception.open_supervisor_review(...)` opens at most one per supervisor in seven days (under a lock
     on the supervisor's user row) and tells the reviewers and the admin's inbox with no names. P155's rolling
     hand-mark review will call it once both branches are merged. The `entry` link stays unique where it is set.
  2. **A first face registration needs the project manager's approval** before the worker may start work (the
     owner's change: until now it was used at once). `face_service.enrol` keeps it apart like a second one
     (`pending_kind` `first`); only the project manager of the worker's site decides (the Field Attendance Manager
     for a worker without a site), never the person who registered it; nothing of it is matched or downloaded until
     then, so the worker counts as not registered. Registering again while it waits replaces it as a first. Again
     after a model change, for a worker with a face in use, stays in use at once.
  3. **A rejected day is not counted.** If HR's investigation finds the worker did work, HR records the attendance in
     its own Attendance screen with the reason, and the exception links to it (`attendance_record`,
     `correction_reason`), checked to be for the rejected entry's employee and date and not cancelled. Nothing
     creates attendance automatically. Hand-made attendance for a field worker stays blocked, except for a reviewer
     for the employee and date of an open rejection exception.
  4. **No send-back in the engineer's check either.** `verify` takes `Verify` (remark optional) or `Flag` (remark
     needed); either way the entry is Verified and goes on to the project manager, a flagged one marked
     (`verification_flagged`, `verification_remarks`). `Return` is refused with `return_off`. No path sets an
     entry to `Returned` any more; old Returned entries stay readable and correctable.
- **Why:** one place for every lapse HR and the admin look into; nobody works on an unapproved face; HR, not the
  project manager, puts a wrong rejection right, with a record of why; a flag keeps the engineer's knowledge without
  sending work back and forth.
- **Choices made in building it:** `Flag` beside the existing `Verify` (simplest for the apps, which keep sending
  `Verify`); the supervisor review's seven days count from when it was opened; a first registration of a look-alike
  is a `first` (the project manager decides); an attendance link needs its reason (at most 500 characters) and is
  possible only while the exception is open.
- **Where:** `custom_hr/attendance_exception.py`, `exception_rules.py`, `face_service.py` (`waiting_first`,
  `has_confirmed_face`, `first_or`), `service.verify_entry`, `domain.verify_decision`, `guards.validate_attendance`,
  the two doctypes, `API.md`, the README, the SOPs; tests in `tests/test_custom_hr_exception.py` and
  `tests/test_custom_hr_face_privacy.py`.
- **Where (SOP, guide):** `docs/sop/attendance-exception-review.md`, `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md` (P162).

### No sending back to correct, a rejection without a reason, and an exception for every rejection (P156)

- **Decision (owner, 1 December 2026):**
  1. **No return for correction anywhere.** The project manager approves or rejects; `Return` is gone from `review`
     and `review_many`, and the Field Site setting `return_for_correction` (30 November 2026) is removed. Entries
     already `Returned` stay readable and are still corrected through the existing paths (`save_capture` and
     `submit`, `self_correct`). The engineer's check keeps its own send-back (`verify` with `Return`, with a
     reason); it is not part of this decision.
  2. **A rejection needs no reason** (this replaces the rule of 30 November 2026 that it did). Remarks stay
     optional, at most 2,000 characters. A rejection stays final.
  3. **Every rejection opens an attendance exception** (new work item P156, "A rejected attendance opens an
     exception, investigated and corrected by HR and the admin"). A rejection is a lapse somewhere (the supervisor,
     the process or a technical fault) and is reviewed so it does not repeat. The project manager makes no exception
     themself: the server opens it when they reject.
- **Why:** sending back invited "approve later" loops and corrections nobody checked; a reason typed under pressure
  in the field said little. The finding of the cause belongs with HR and the admin, who see across sites and can
  change the process, train a supervisor or report a technical fault.
- **How it is built:**
  - **Field Attendance Exception** (custom_hr doctype, track changes on): the entry (unique), site, project,
    employee, date, who marked it, who rejected it and when, the remark; then `cause` (Supervisor, Process,
    Technical, Other), `action_taken`, `reviewed_by`, `reviewed_at`, `state` (Open, Under review, Closed) and a
    `revision`. Opened in the rejection's transaction (`attendance_exception.open_for`, called by
    `service.review_entry`, so also by `review_many`), once per entry; a repeated Reject answers the same one, and
    the answer carries its name (`exception`). Closing needs a cause and the action taken; a closed exception is
    final. Permissions: HR Manager and System Manager read and write, no create, no delete; a permission hook keeps
    the rejecting project manager, the person who marked it and the worker out of the review.
  - **Who is told:** the reviewers, in their bell, as a decision waiting in their Inbox (notification service,
    reason `verify`, about `attendance`) and in the admin's alert inbox (warning, resolved on close). No person is
    named in these texts.
  - **Review:** in the Desk list (filters site, cause, state) and through three calls for the phone app
    (`attendance_exceptions`, `attendance_exception_detail`, `attendance_exception_review`, with request ID and
    revision). A reviewer may open the rejected entry and its photograph.
  - **Admin settings** (Field Attendance Exception Settings; defaults and ranges in `exception_rules.py`, checked on
    save): `review_roles` (default HR Manager and System Manager; 1 to 10 roles, never the field team's own roles),
    `reminder_days` (default 3, range 1 to 14: long enough to look into a lapse, short enough not to be forgotten
    within the week). A daily job reminds the reviewers of an exception still open after those days.
- **For older apps:** `Return` is refused with `return_off`, the code they already know; `entry` still answers
  `can_return`, always false. The mobile contract fingerprint is renewed; nothing else an older app calls changed
  in a way it notices (see `custom_hr/contract.py`).
- **Where:** `custom_hr/domain.py`, `service.py`, `api.py`, `attendance_exception.py`, `exception_rules.py`,
  `permissions.py`, the two new doctypes, `custom_hr/README.md`, `API.md`, the SOPs
  [attendance exception review](sop/attendance-exception-review.md) and
  [attendance approval](sop/attendance-approval.md); tests in `tests/test_custom_hr_exception.py`.

- **Where (SOP, guide):** `docs/sop/attendance-approval.md`, `docs/sop/attendance-exception-review.md`, `docs/guides/field-attendance.md` (P162).

### Production Drive moves to oCIS 9.0.0-rc.3 now, with the batch; the final 9.0.0 follows test first (P126, P127)

- **Owner (1 December 2026):** "rc9 is running on test now. we move this to production. when 9 arrives, we install
  first on test and then prod".
- **What:** the production Drive gets the same 9.0.0-rc.3 image (pinned by digest) that the test site runs, in the
  1 December batch, instead of waiting for the final 9.0.0. The final 9.0.0 then goes to the test site and, once
  checked there, to production. This replaces the 30 November plan (rc.3 on the test site only).
- **Why:** the batch's Drive changes (Drive inside the Desk, Drive search, Mail's Files picker) were tested on 9.0
  only; releasing them on 9.0 keeps the Desk and Drive in step. rc.3 also carries the three security fixes no
  8.2 release has (P127). rc.3 lacks one dependency fix (GO-2026-6940, gobwas/ws) that the production 8.2.3 lacks
  too; the final 9.0.0 has it.
- **Way back:** 8.2 to 9.0 only goes forward; going back means restoring Drive's data from the backup taken just
  before the switch, so the release takes that backup first.
- **Where (SOP, guide):** `docs/sop/upgrade-checklist.md`, `docs/sop/production-release.md`, `docs/guides/drive-and-work-photos.md` (P162).

### After a sign-out, Mail and chat sign in again by themselves inside the Desk (P139)

- **Owner (1 December 2026):** "mail stops here until i press that blue button"; "chat error" (Element's "Confirm your
  digital identity"); "go".
- **What:** inside the Desk, Mail skips upstream's "show the login page after a sign-out" rule, and its loop guard
  counts 30 seconds instead of staying set; chat finishes Element's identity step as its close button does.
- **Why:** the Desk's sign-out now ends the sign-in service's session (P133), so the reason for Mail's rule does not
  apply there; no chat room is encrypted (CHAT-2), so the identity step protects nothing.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`; guides `docs/guides/sign-in.md`, `docs/guides/mail.md`,
  `docs/guides/chat.md` (the Desk signs Mail and chat in again by itself; the SOP checks it after a deploy).

### Search in every business application; Drive's search and page changes that stay (P138)

- **Owner (1 December 2026):** "search in all frappe apps is not added back. lets add this on all apps above 'my
  settings'"; and in Drive the search went away after a few clicks, then the page failed with
  an address made of Drive's name followed by "undefined".
- **What:** a Search row first in the business applications' rows (above My Settings) opens Frappe's own search.
  Drive's search is shown over the pane instead of being moved into it; the Preferences copy of the pane changes the
  page with the record Drive's router expects; Drive is asked as a script, so an expired sign-in brings no password
  prompt.
- **Why:** moving an element that Drive draws let Drive lose it; an empty page record made Drive build an address
  ending in "undefined".
- **Where (SOP, guide):** `docs/guides/drive-and-work-photos.md`; no manual step: a screen behaviour of the Desk and Drive (P162).

### Sign-out ends on the landing page on the test site too (P133)

- **Owner (1 December 2026):** after the sign-out fix the browser stayed on the sign-in service's login page; "on the
  landing page". Signing in there opened the sign-in service's own app list instead of the Desk.
- **What:** test providers sign out through a test flow with production's two steps (end the session, then the ERP's
  `/signed-out`, which forwards to the landing page), made by `configure_test_clients.py`. Production is unchanged.
- **Why:** the isolated test sign-in service had only the first step, so it had nowhere to send the browser.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`; guide `docs/guides/sign-in.md`, `docs/guides/desk-portal.md`.

### Calls in chat: Element Call with our own call server, over the tailnet or through a relay (P140)

- **Owner (1 December 2026):** "add voice to our existing setup"; voice comes with video and screen sharing in
  Element (one switch). For people outside: "let people have both options. tailnet and relayed internet / record
  this in SOP so users can switch to vpn when quality matters".
- **What:** Element Call (inside Element Web 1.12.36, 0.28.2) for every call, one-to-one included, on our own call
  server (LiveKit 1.13.11) with Element's token service (lk-jwt-service 0.10.0), two optional services of the chat
  stack. Synapse names the call server to apps. A switch for the administrator, off by default (register CHAT-11;
  `integrations/chat/README.md`).
- **How people reach it:** directly over the office network or the tailnet (UDP, best quality), or from anywhere
  through the call server's relay (TURN over TLS on port 443, slower). The test VM has no public address; its
  relay name goes through the production relay host, which ends its TLS and passes the stream over the tailnet.
  People switch to the tailnet when quality matters (SOP [calls in chat](sop/chat-calls.md)). Staff devices on
  the tailnet wait for P29 (our own VPN server) or a Tailscale plan with more seats; until then that part of the
  SOP is a draft.
- **Choices made here:**
  - the call server on the host's own network (LiveKit's own advice), so it can offer both the office network's
    and the tailnet's address;
  - only the `livekit` kind with its token service: the Element Call inside our apps cannot yet use Synapse's
    newer `m.livekit` way in a chat app (element-call#4331); move when it can (register CHAT-11);
  - Synapse answers the token service's OpenID check and serves `/.well-known/matrix/server`; other servers stay
    refused;
  - Element's widgets switched on, because Element hides the call buttons in rooms of more than two people
    without them; still no integration manager;
  - the company's rooms let members take part in calls (`org.matrix.msc3401.call.member` at the members' level);
    the bot adds it to older rooms; read-only rooms have no calls;
  - the Desk's chat frame, and only it, may use the camera, the microphone and screen sharing.
- **Where:** the calls SOP [calls in chat](sop/chat-calls.md); the administrator switch and settings in the chat README (register CHAT-11).
- **Choosing a tool (1 December 2026):**

  | | LiveKit server + lk-jwt-service (chosen) | Jitsi Meet | Element's older one-to-one calls (with coturn) |
  |---|---|---|---|
  | Already covered | no call server today | no | no |
  | Licence | Apache-2.0; AGPL-3.0 (lk-jwt-service, as Synapse and Element Web) | Apache-2.0 | AGPL-3.0 (Element), BSD (coturn) |
  | Single sign-on | people sign in to chat (MAS, authentik); the token service checks them | own sign-in (JWT or none) | as chat |
  | Maintained | LiveKit: six releases August to October 2026, many maintainers; lk-jwt-service: six releases June to November 2026, mostly one maintainer | active | being phased out by Element |
  | Inside our chat rooms | yes, and in Element X and the phone app's Matrix library | a separate meeting app | one-to-one only, not in Element X |
  | Group calls, screen sharing | yes | yes | no group calls |
  | Image pinned by digest | yes | yes | yes |

  Sources: https://github.com/livekit/livekit/releases/tag/v1.13.11,
  https://github.com/element-hq/lk-jwt-service/releases/tag/0.10.0,
  https://github.com/element-hq/element-call/blob/main/docs/self_hosting.md. Not checked: Jitsi's and coturn's
  security history (set aside on fit). Room on the test VM to be measured in the trial.
- **Advisories checked 1 December 2026:** LiveKit server: none (GitHub advisories, OSV Go
  `github.com/livekit/livekit-server`). lk-jwt-service: GHSA-rq24-fh66-rq7x (medium, fixed in 0.8.0) and
  GHSA-hgg4-fhqx-cj2p (medium, fixed in 0.5.0); none open at 0.10.0. Element Web 1.12.36 and Synapse 1.166.0
  unchanged.
- **Known limit:** in this mode lk-jwt-service gives a ticket to an existing call to people of any Matrix server
  whose own server vouches for them; only our people can start a call, our server talks to no other server, and
  call rooms have names nobody outside sees. Closed by the application-service mode above.
- **Not yet:** the phone app's calls (its Matrix library is ready for Element Call; building it is separate work);
  production (no chat stack there yet, P70).

### A check that fails when a decision is not written down (P161)

- **Owner (1 December 2026):** "build the check". Decisions reached the SOPs only when someone remembered; the
  owner had to ask several times. The owner's working agreements now say every decision is written down as
  workflow, logic and code, and a decision that lives only in a chat, a comment or an agent's memory counts as
  not recorded.
- **What:** `tools/check_decisions_documented.py` runs in CI on every push and pull request, forks included.
  - **Every decision entry a pull request adds or changes** names its SOP or guide in a Where line, or says
    "no manual step: <reason>". Every SOP or guide it names must exist.
  - **The SOPs and guides a pull request changes** hold no open point without a P item.
  - **A pull request that changes behaviour** also changes the SOP or guide that describes it, or its
    description says "No doc change: <reason>".
- **Why it starts with what a pull request adds:** about 143 of the 160 entries on main are older than the rule
  and name no SOP or guide yet. P162 works through them, using `--all` as its list. Then `START_DATE` moves to the
  project's first day, so the whole log is checked on every push.
- **Alternative considered:** a review checklist in the pull request template. Set aside, because it depends on
  someone remembering it, which is the gap this closes.
- **Where:** no manual step: a repository check that runs by itself; what a writer does is in the tools README
  (`tools/README.md`) and in the work-list guide (`docs/guides/operations-work-list-and-records.md`).

### Secret rotation and the review before the first client (P162)

The owner, 1 December 2026, "all as recommended":
- **Secrets are rotated** on any exposure, when a person with access leaves, and once a year for every long-lived
  service token.
- **The owner schedules the licence and contract review** before the first client signs (SOP J5, written now).
- **The test document worker's refused access token:** checked on the test site instead of renewed. The DMS token
  was accepted; the refusals of 26 to 30 November came from the Drive side and stopped after the worker's restart. A
  full round trip passed (a made-up PDF became a DMS document and was tagged and linked back in Drive). The SOP now
  says how to tell which side refuses.

*Where:* docs/sop/secret-exposure-and-rotation.md, docs/sop/licence-and-contract-review.md, docs/sop/document-worker-enrolment.md, docs/guides/operations-work-list-and-records.md

### Eight more of the owner's answers to points found by the workflow guides (P162)

The owner, 1 December 2026, "all as recommended":
- **The onboarding confirmation** that only the person's own fingerprints and face are on the phone is given in the
  app and kept while the person is employed and for 3 years after (no longer a proposal).
- **The second agent's review of the computer QR sign-in** is the first step of building it, before any code ships
  (P82).
- **Personal and shared mailboxes are both kept.** A leaver's personal mailbox is kept under the retention rule; its
  sign-in is closed and only the owner opens it.
- **No Drive storage quota per person.** The disk-use alarm guards it; past 80 percent of a space's share the quota is
  decided again.
- **Staff are told once, 30 days before the mail purge is first turned on,** in the Inbox and by mail.
- **The mail archive reader's sign-ins are reviewed once a quarter,** at the quarterly recovery check.
- **The empty duplicate heading** "A person is named by the user in approvals and delegation" is removed; the entry of
  28 November stands.

*Where:* docs/sop/onboarding-identity-and-biometrics.md, docs/guides/sign-in.md, docs/sop/mailboxes-and-membership.md,
docs/sop/leaver-offboarding.md, docs/sop/drive-spaces-and-access.md, docs/sop/mail-retention-and-purge.md,
docs/sop/mail-archive-access.md, docs/sop/quarterly-recovery-check.md

### The owner's answers to the open points of the SOPs (P28, P71, P96)

- **Decision (owner, 1 December 2026, "all as recommended"):**
  - **Offline copy of the backups:** monthly, on two disks used in turn, one always away from the office, checked
    at the quarterly recovery check (SOP F2).
  - **Restoring one item for someone other than its owner:** the person's manager approves work files, HR approves
    HR records, the owner approves mail; nobody approves a restore they asked for (SOP F6).
  - **An emergency production change (break glass):** only the owner approves; the operator acts on the owner's
    word; it is recorded as an incident the same day. The same holds for the GitHub approval once P71 is built
    (SOP G10).
  - **Certificates:** no separate reminder. The HTTPS probe warns 21 days ahead for the public names (it was 14),
    and a target without its own `minimum_certificate_days` is now checked too, with that default (SOP H2).
  - **Top-level admin rights** are given for one short session (about an hour), approved by a second person the
    owner names, never self-approved. Signing in as another user follows the same rule, and it covers the server,
    deployment-tool and database administrators too. Until it is built (P28), the owner is told every time (SOPs A6,
    A13).
  - **A leaver's files afterwards:** only the person's manager opens their work files, only HR their HR records, and
    only the owner their mail; each access is recorded (who, when, what).
  - **A leaver's personal files** are kept 90 days after they leave, then deleted; any work file the manager wants
    kept is first moved into the team's space; anything under a legal hold is kept until the hold ends. The 90 days
    become an admin setting (default 90) when it is built (P160).
  - **The leaver checklist** lives on ERPNext's own Employee Separation record, from an Employee Separation
    Template whose activities are: sign-in account deactivated, phone, shared mailboxes, face, files; each is
    ticked with who and when.
- **Why:** the SOPs written from the inventory on 1 December 2026 had these steps without a decision; a step without
  a decision makes the person doing it guess. The 21 days give three weeks to fix a failed renewal; before this, a
  target that did not set the value was not checked at all.
- **Where:** `docs/sop/` (the six SOPs; the leaver SOP follows on its own branch), `docs/guides/` (the rules of the
  backup, release, monitoring, sign-in, roles and leavers guides), `integrations/monitoring/https_probe.py` (`CERTIFICATE_DAYS`) and `tests/test_https_monitor.py`;
  P28 in the work list for the admin-rights rule, P160 for the 90-day deletion.

*Where:* `docs/sop/offline-usb-copy.md`, `docs/sop/restore-one-item.md`, `docs/sop/production-approval-and-break-glass.md`, `docs/sop/certificate-expiry.md`, `docs/sop/admin-impersonation.md`, `docs/sop/super-admin-dual-approval.md`, `docs/guides/operations-backups-and-recovery.md`, `docs/guides/operations-release-and-promotion.md`, `docs/guides/operations-monitoring-and-alerts.md`

## 2026-11-30

### Face attendance on the phone, offline: the server side (P135)

- **Decision (MD, confirmed by the owner on 30 November 2026):** most sites have no signal, so the phone recognises
  the worker itself, offline, with the same model (AuraFace), the same photo preparation and one match line, and the
  server checks every face again when the phone syncs. Face attendance is part of the employment contract: the
  worker's acceptance is still recorded at registration, but there is no withdrawal; a face is deleted only for
  "Employment ended" or "Wrong face found", and a wrong face stays blocked under every name.
- **What the server does:**
  1. **Only attested phones get face data.** Android hardware key attestation (`attestation.py`) with a one-time
     challenge; the package and signing digests in private site config; Google's revocation list fetched daily, the
     last good copy kept. The attested key must be able to open the download (EC P-256 key agreement, or RSA-OAEP
     with SHA-256), because the attestation check itself does not look at key purposes. Only the people who register
     faces or take field attendance get the face part; it goes when the role ends.
  2. **The face download** is sealed to the phone's attested key: AES-256-GCM with a fresh key per answer, sealed by
     ECDH P-256 and HKDF-SHA256, or by RSA-OAEP (SHA-256, MGF1-SHA-1, the one MGF1 digest Android's keystore offers
     on every version). Versions and deltas (deletions first) come from a change log kept 180 days; an older phone
     gets everything again.
  3. **Sync and re-check**: every synced capture becomes a face capture record; the server's verdict "agrees" is
     recorded in the supervisor's name, "disagrees" goes to the project manager's face queue, as do the SOP's
     picked-name cases, marks by hand and captures older than a day (accepted up to `days_without_sync_stop` + 1
     days, never recorded alone). Request ID, capture ID and attempt ID: nothing is counted twice.
  4. **Failed attempts and re-registration** counted on the server by the MD's rule, fed by the phone's offline
     checks; the request is made by hand by the supervisor or engineer; the new face must match the photos that
     failed (so the person who failed is the person registered again); the project manager approves; the old face
     stays in use until then. A registration after a deletion needs HR and the project manager.
  5. **Self-update**: a strong, live match the server confirms becomes a self-update template, up to a limit, the
     oldest replaced first, and only when it is also above the line against the registration's own templates (so
     the self-update cannot drift away from the registered person). The registration's templates are never touched;
     a picked name never changes a face.
  6. **Supervisor watch** through the existing alert inbox (`admin_alerts.api.upsert`) and notices to HR and the
     project manager, once a week per supervisor; codes on every face refusal.
  7. **Every limit is an admin setting** (Field Face Settings, track changes on, ranges checked on save; the security
     numbers owner-only), as the owner's rule of 30 November asks. The older site config `thresholds.match` and
     `margin` are read until the settings hold a value.
- **Defaults chosen** (each a setting): the SOP's numbers (3 attempts in 7 days, 1 hour, 10 minutes; 5 picks; 5
  checks in 10 minutes; 10 %; 3 and 7 days; 120, 120, 40 an hour), the "resembles" floor 0.30, 3 self-update
  templates, and the margin 0.05.
- **Decision (owner, 1 December 2026): the match line is 0.45 for phone and server** ("use 0.45 for both"); an
  owner-only setting with its range. 0.45 is the phone trial's line, where different people reached at most 0.44, and
  the phone searches every registered worker. Its known cost: re-scoring the server's trial, 0.45 would have dropped
  about a quarter of one tester's recognitions (0.42, 0.03 above the closest synthetic stranger, was proposed first).
  The phone takes the line, the floor, the margin and `live_ok` from the server in every answer, never from its own
  built-in value. The margin is measured over the next worker **and** over the 3,336 synthetic strangers on every site,
  as the phone does with `strangers.bin` (the same people); the strangers are never offered or named.
- **The phone's alignment points (1 December 2026):** the phone aligns on MediaPipe's points, the server on YuNet's,
  and the same face gave templates at cosine median 0.950 (5th percentile 0.912) on the 3,336 ControlFace10K people.
  So the phone sends the five points it aligned on; the server still finds the face with YuNet and uses the phone's
  points only when all five lie inside that face's box in an upright shape, else its own, and records which. The
  decision stays the server's reading. Registration from the phone sends images (and their points); with
  `straight_on`, one template is the unit-length mean of the five frames, as the phone makes it; the server never
  stores numbers a phone computed. Checked against the developer's note: the ArcFace layout, the (x - 127.5) / 127.5
  RGB input, the softmax of class 1 and the mean of the two MiniFASNet models are the same; one difference is left
  for the phone to follow: near the photo's edge the server moves the widened liveness box back inside the photo
  (Silent-Face's own way) where the phone cuts it.
- **The add-on files are pinned from their publishers (1 December 2026):** each file of the phone's face part and
  voice is in `deployment/face-models.json` with an exact-revision publisher URL (Hugging Face and GitHub at a commit,
  MediaPipe's versioned model URL), its size, SHA-256 and licence (Apache-2.0, MIT or CC BY 4.0; licence files read
  and served as notices; Kokoro's licence is stated in its model cards, which have no separate licence file).
  `tools/fetch_face_addon.py` fetches them, refuses any changed file and writes the manifest the server serves; our
  copy store keeps every publisher's files. Every publisher file equals the developer's tested copy. Two files have no
  publisher and are ours: `strangers.bin` (the 3,336 ControlFace10K people with the phone's alignment, CC BY 4.0) and
  `ict468.bin` (a face shape model made from ICT FaceKit, MIT); they come from our own copy, checked by checksum.
- **After the independent review of #218 (1 December 2026):**
  - A re-registration needs at least one photo of a failed attempt that the server checked. The phone's offline
    failed checks carry no photo, so they count towards "mark by hand" only, never towards re-registration, and they
    must lie after the phone's last complete sync. A registration that is still waiting keeps its kind and its request
    when registered again; it is never downgraded to a plain second registration. The person who asked for a
    re-registration cannot confirm it.
  - The sync counts and answers only workers of the person's own team, as online.
  - A removal by HR applies to the person and to the attested key; lifting it needs HR and a reason.
  - Google's revocation list never fails open: older than `attestation_list_max_days` (default 3; an owner-only
    setting), or with none, no phone is registered and the admin is alerted. The daily sweep checks every active
    phone's chain again.
  - Only HR or the project manager record a wrong face; "Employment ended" only once it has; HR managers can lift a
    blocked face with a reason.
  - A recognition clears the failed attempts only once it is recorded, and the moment never moves back. The download
    is a POST and records the version delivered.
  - A synced capture with a made-up location is refused as every team mark is (P136).
  - Whether a pick that matches counts as a failed attempt is one named switch in `face_offline.py`. The owner settled
    it on 1 December 2026: every picked name counts, a match included, so a worker whose face keeps failing reaches
    re-registration (the MD's rule, asked on #218).
  - **Project managers do not register faces and get no face files** (the MD and the owner, 1 December 2026):
    `may_register` (HR, the Field Attendance Manager through `require_registrar`, and the worker's own supervisor or
    engineer) decides registration; `needs_face_part` no longer includes the approver role. Project managers keep
    confirming registrations (`may_confirm`), removing a face and seeing a worker's standing (`may_enrol`). P141 makes
    the face-file list the admin setting `face_part_roles`, with this list as its default.
  - A face registration is decided on the one the person opened (owner, 1 December 2026, A7 on #212):
    `face_registration_decide` takes an optional `version` (the waiting registration's time, given by
    `face_registrations_pending`) and refuses a changed one with `changed`, and an optional `request_id`, so a repeat
    gets the first answer. Both are optional, so older apps keep working.
- **The match line migration:** a site whose config sets `thresholds.match` to 0.40, the server's old default, gets
  the new 0.45 (the owner's line), because the phone now searches every registered worker. Any other value a site
  chose is kept, until an admin sets the line on the settings screen.
- **The add-on files and the voice file** are served read-only from the site's private folder `face-addon/` with a
  manifest and SHA-256, after the server's check (nginx's X-Accel-Redirect where the proxy offers it): no file is in the repository, and the folder can
  be a read-only mount. Chosen over Frappe File records because a 300 MB file in File would be in every backup of
  private files and would need a File record per version.
- **Why:** attendance must work where there is no signal, without the project manager deciding every face, and
  without giving face data to a phone that could leak it.
- **Where:** `custom_hr/face_settings.py`, `face_offline.py`, `face_crypto.py`, `face_phone.py`, `face_sync.py`,
  `face_attempts.py`, `face_api.py`, changes in `face_service.py`, `face_queue.py`, `face.py`, `api.py`; the
  doctypes Field Face Settings, Field Face Phone, Field Face Attempt, Field Face Change, Field Face Reregistration,
  Blocked Face; `custom_hr/README.md`, `custom_hr/API.md`; `tests/test_custom_hr_face_offline.py`. No new
  dependency (`cryptography` and `requests` come with Frappe). AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/field-phones.md`, `docs/sop/team-capture.md`, `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md`, `docs/guides/phone-app.md` (P162).

### The outside-work check reads only a maintainer's acceptance, on the pull request's own commits (P123)

- **Decision (owner, 30 November 2026, "review and rectify", on the first contributor pull request the check met):**
  1. The check looks at the pull request's own head commit, not at the merge commit GitHub makes for each run. That
     merge commit carries the contributor's name and a new id on every run, so no acceptance line could name it and
     the check could only turn green with "all", which would also accept anything pushed later.
  2. An "Accepted outside work" line counts only from a maintainer (`.github/maintainers.txt`, GitHub logins): in their
     review or comment, or in the pull request's own text when a maintainer opened it. A contributor can edit the text of
     their own pull request, so a line there proved nothing.
  3. The check reads the reviews and comments from GitHub when it runs, so re-running the failed job after the line is
     added turns it green; the text in the event (which a re-run does not refresh) is no longer used.
  4. It is the job's last step and also runs after a failed step, so the repository checks and unit tests still run
     and report while outside work waits for its acceptance (before, a red P123 skipped them).
- **Limit:** a pull request's checks run that pull request's own copy of the workflow and the script, so a contributor
  could change them. That is caught by the review of the diff (`.github/` and `tools/check_foreign_commits.py`), not
  by the check itself.
- **Where:** `tools/check_foreign_commits.py`, `.github/maintainers.txt`, `.github/workflows/check.yml`,
  `CONTRIBUTING.md`, `tests/test_foreign_commits.py`. AI-assisted by Claude Code.

*Where:* `docs/sop/pull-request-review.md`, `docs/guides/operations-release-and-promotion.md`

### The chat's sign-in and sign-out page is plain, not Element's photo (P129)

- **Owner (30 November 2026), on the photo behind Element's sign-in box in the Desk's chat screen:** "make this
  white background".
- **What:** our chat module's style gives that page the page colour (white in light mode, the dark canvas in dark
  mode, so a dark Desk is not lit up white), removes the blurred copy of the photo and the dark band under the
  footer, and shows the footer in grey. Element's Blog, Mastodon and GitHub links are emptied in its configuration;
  Element always adds "Powered by Matrix", which stays.
- **Why the module and not only Element's setting:** Element 1.12.36 takes one image for the page
  (`branding.welcome_background_url`), but its footer keeps a dark band and white links, which a white image would
  leave behind. The module's style covers both, needs no new file and is checked with the module at every Element
  upgrade (register CHAT-8).
- **Where (SOP, guide):** `docs/guides/chat.md`; no manual step: the page is built into the chat stack (P162).

### Team tasks: a request ID on adding and acting (P121)

- **Why:** acts-21's review of the developer's app (#200): `add` had no request ID, so a retry after a lost answer
  made a second task.
- **What:** `add` and `act` take the app's `request_id` through the attendance calls' `request_log.once` (P103):
  a repeat answers the first answer; the same ID with other content is refused; a refused call keeps nothing.
  Optional, so older apps keep working.
- **Where (SOP, guide):** `docs/guides/team-tasks-and-inbox.md`; no manual step: the server keeps the request ID by itself (P162).

### Each application's own search again; the Desk keeps no search box (P53, P111)

- **Owner (30 November 2026), after using the Desk's one-application search:** "each app uses specialized search
  parameters ... its bad to generalize the search"; then "put back the apps's one search", and the company-wide
  search engine stays a work item for later.
- **What:** the Desk's search box and its list of applications go; Mail's and Chat's own search come back; Drive's
  search moves into its left pane; the DMS and the business system keep theirs. The 29 November entry on the Desk's
  search is replaced by this one.
- **Also:** the rule that keeps Drive inside the Desk leaves Drive's embed mode alone, so Mail's "Files" button opens
  Drive's file picker in its own window again (found by acts-d1).
- **Where:** no manual step: Desk behaviour in code; guide `docs/guides/desk-portal.md`.

## 2026-11-29

### The Desk's search runs the chosen application's own search; the strip, the phone bar and colours (P53, P111)

- **Owner, after looking at the test site:** "can we give a drop down to search box for users to select in which app
  the search should find? user can select only one app in that list and the command triggers app's native search
  app and produce the search result as if the native search app gave the result ... its just we're moving the
  search field out of the app to the desk and nothing changes"; then "yes, do it".
- **What changes:** a list beside the Desk's search box names the application (by default the open one; the
  business system is one entry for all its applications). Enter shows that application and runs its own search
  there: the business system opens Frappe's own search screen, Drive, Mail, the DMS and Chat their own results.
  Only that application is woken. Each application tells the Desk when it is ready (after its own sign-in); the
  search waits for that and is sent once anyway if no word comes; the Desk says when an application did not
  answer or the person is not signed in to it. The applications' own search boxes are hidden.
- **Why:** the earlier design asked every application in the background and merged titles into one list; an
  application not loaded yet lost the question and an empty answer looked like "nothing found". A search engine
  holding a copy of all our text was considered (one list across applications) and set aside for now: one more
  program and a copy of every document's text and permissions to keep in step. Each application keeps deciding
  who sees what (the decision of 27 November 2026 stands).
- **Also (owner, the same look):** arrows at the ends of the application strip when applications are cut off on a
  narrow computer window (phones keep the swipe); Frappe 16's phone bar is not drawn inside the Desk; Insights'
  Collapse control goes (it was not a button, so the earlier fix missed it); the test site's refresh box opens over
  an open application; Chat gets its own colour and the DMS its own symbol (an archive box), so no two
  applications look alike.
- **Not covered:** one ranked list across applications (the search engine stays on record as a later step).
- **Replaced in part on 30 November 2026** by "Each application's own search again; the Desk keeps no search box" (P53, P111): the Desk has no search box. The rest of this entry stands.
- **Where:** no manual step: Desk behaviour in code, replaced by "Each application's own search again"; guide `docs/guides/desk-portal.md`.

### What the app's attendance and face screens need from the server (P122)

- **Owner (30 November 2026, "yes" to the developer's request on #193):**
  - **A rejection is final.** `review` and `review_many` take `Reject` beside `Return`, a reason on every reject; a
    rejected entry (state `Rejected`) makes no HR attendance, cannot be captured or corrected again (own check-ins
    too: `self_correct` refuses it with `rejected_final`; a `Returned` one can still be corrected), and the person
    who recorded it is told "the day is not counted" (the existing Notification Log path).
  - **Send back to correct is a site setting, off by default:** Field Site `return_for_correction`. **This changes
    behaviour:** after the migrate, `Return` is refused (`return_off`) at every site until the admin ticks it.
  - **The engineer's check is a site setting, off by default:** Field Site `engineer_verification`. **This changes
    behaviour:** after the migrate, a sent entry goes straight to the project manager at every site until the
    admin ticks it; an engineer's own capture is still marked Verified, and entries already in Pending Verification
    stay there.
  - `bootstrap`'s `sites[]` carry `shift_now` and `face_on` (from the site config's face switch).
  - `save_capture` takes optional `chosen_by` (`matched`, `picked`, `by_hand`) and `score`, kept read-only on the
    entry (`face_chosen_by`, `face_score`) and shown in `entry` and `approvals`; the face queue fills them itself.
  - **A second face registration** (the face is already enrolled with the current model, or the look-alike
    override) is kept apart and not used for matching until the site's project manager or an HR manager, not the
    person who registered it, confirms it; meanwhile the worker's team entries are marked
    `face_registration_unconfirmed` and never approve themselves. Enrolling again after a model change is not a
    second registration (its old templates cannot be matched anyway).
  - **The agreement** from the server: `face_agreement` answers the version and the text per language from site
    config `custom_hr_face.agreement` (the text names the company, so it stays in the deployment profile); without
    it, the draft's version and no text.
- **Why:** the project manager's authority is final and every rule is read from the server, so a change of mind is a
  setting, not an app change. Older apps keep working: every new argument is optional; an older app that offers
  Return gets a clear refusal where the site does not allow it.
- **Where:** `custom_hr/domain.py` (`review_decision`, `verification_needed`, `face_choice`, `may_correct`),
  `face.py` (`agreement`, `second_registration`, `validate_confirmation`), `service.py`, `face_service.py`,
  `face_queue.py`, `api.py`, the Field Site, Field Attendance Entry and Field Face Enrolment definitions (a migrate
  adds the fields), `public/custom_hr/field.js` (Reject; Return only where allowed), `contract.py` (fingerprint
  renewed), `docs/sop/attendance-approval.md`, `docs/sop/field-face-enrolment-and-consent.md`, the module README and
  API.md, `tests/test_app_screens.py`, `custom_hr/integration_tests.py`.
- **Where (SOP, guide):** `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md` (Return and its site setting were replaced on 1 December 2026) (P162).

### A live-person step, rate limits and a look-alike override for face attendance (P125)

- **Owner (30 November 2026, "go"):**
  - **Live-person step:** the phone app asks for a random blink or head turn and checks it on the phone (MediaPipe)
    before it sends a face; the server takes the app's report as `live_step` on identification, team captures and
    enrolment, validates it strictly and records `live_step_passed`. A Field Site setting
    (`face_live_step_required`) makes it required; **off by default** so older apps keep working. No video is sent.
  - **Rate limits** per person on identification and captures (120 an hour) and enrolment (40 an hour): the owner said up to 30 workers under one supervisor and up to 30 people enrolled in one go; the app waits and tries again on a 429.
  - **Look-alikes:** HR or the Field Attendance Manager may enrol a face that matches another employee with a
    reason (10 to 300 characters), recorded with who and when; everyone else keeps the nameless refusal.
- **Why:** MiniFASNet is accepted with a recorded exception (entry below); a second, independent check on the phone
  makes a photo of a screen harder. The server cannot verify the phone's step, so it is a report, not proof: the
  live-face check stays. Rate limits stop anyone from testing photographs against the project without bound. Twins
  exist; refusing them for ever would leave a real worker without face attendance, and the identity documents, not
  the face, tell them apart (SOP step 5a).
- **Where:** `custom_hr/face.py` (`validate_live_step`, `live_step_outcome`, `validate_override_reason`),
  `face_service.py`, `face_queue.py`, `api.py`, the Field Site, Field Face Capture and Biometric Consent
  definitions (a migrate adds the fields), `contract.py` (fingerprint renewed, additive), register FRAPPE-30,
  `docs/sop/field-face-enrolment-and-consent.md`, the module README, `tests/test_custom_hr_face.py`,
  `tests/test_custom_hr_face_privacy.py`.
- **Where (SOP, guide):** `docs/sop/team-capture.md`, `docs/sop/field-project-setup.md`, `docs/guides/field-attendance.md` (P162).

### AuraFace and MiniFASNet accepted with a recorded exception; four follow-ups (P95, P125)

- **Owner (30 November 2026):** #185 merged after its review, a licence test and a run on the test site; an
  exception to "Choosing a tool", point 5 (actively maintained), recorded for three components: AuraFace v1 (no
  change since August 2024), the MiniFASNet ONNX files (one maintainer) and Silent-Face (inactive since October 2023).
- **Why the exception:** no maintained alternative that may be used commercially was found. SFace (OpenCV Zoo) has an
  open question on its weights' licence and recognised worse in the phone trial; LibreFaceRec carries AuraFace's
  weights; InsightFace's models need a paid licence (price on request); the free liveness models found reuse
  MiniFASNet or are no longer maintained.
- **Licence test (30 November 2026):** InsightFace's own `glintr100.onnx` (antelopev2, release v0.7) and AuraFace's,
  compared layer by layer in network order: the same architecture, unrelated learned filters (cosine median 0.000,
  maximum 0.016 over the 103 filters of 4096 values or more). The comparison found no sign that AuraFace was
  derived from InsightFace's non-commercial model; a comparison of weights cannot prove it, so the decision rests on
  that evidence and on fal's statement of its training data.
- **Conditions:** reviewed before face attendance is switched on for real on production, or by 28 February 2027,
  whichever comes first; the pins stay fixed by checksum; P125 adds a live-person step in the app (a random blink or
  head turn, checked on the phone) that does not rely on MiniFASNet.
- **Follow-ups (this change):** a failed live reading at enrolment is never taken as live; `hr_may_capture` and
  `test_crowd` work only on the test deployment (`CLOUD_DEPLOYMENT_TIER=test`); the engine's Error Log row is kept;
  `/face-trial` exists only where face attendance is on. Later: a rate limit on identification and enrolment, an HR
  override for genuine look-alikes, floors for the live thresholds.
- **Where (SOP, guide):** no manual step: an adoption record, reviewed before real production use or by 28 February 2027; `docs/guides/field-attendance.md` (P162).

### Team tasks for the phone app: names, finished tasks, a photo as proof, due dates (P121)

- **Owner (30 November 2026):** "go" for people's names on tasks, a list of finished tasks and a photo as proof
  when finishing; and yes to "a new task must always have a due date, not in the past".
- **What:** every user id the task calls return (`responsible`, `assigned_by`, `completed_by`, `checked_by`, and
  each trail step's `by`) has a display name next to it (`*_name`, `by_name`: the User's full name, else the id),
  only on tasks the caller already sees. `team_tasks.api.finished(scope, days, start, limit)` lists finished tasks,
  newest first, with the same slices as `mine` (`scope='mine'`: own or given) and `board` (`scope='team'`). `act`
  with `done` takes an optional `photo` (a base64 data URL), re-encoded like the attendance photographs and kept as
  a private File on the task; it counts as the file a task with `needs_proof = File` asks for. `add` refuses a task
  without a due date or with one in the past (`date_needed`); tasks the module makes itself are unchanged.
- **Why:** the phone app shows names, not addresses, and needs a history of finished work; proof photos must
  follow the task's own permission (register FRAPPE-31). All new arguments are optional; no DocType change, so no
  migrate.
- **Where (SOP, guide):** `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md` (P162).

### The Desk's home in two columns (P121)

- **Owner (30 November 2026):** "divide screen in 2 columns. left is for dashboard cards, each stacked vertically ...
  right column for approvals, mail, chat, tasks"; and "font size not changing on home".
- **What:** the dashboards on the left, one card below another; on the right the approvals, mail and chat cards,
  then "Needs my decision", "My work" and "For my information". Below 900 px one column, the right one first. The
  home's text sizes are relative to the Desk's base size, so A-, A and A+ change it too.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`.

## 2026-11-29

### The Inbox on the Desk's home page, with headings and examples where nothing feeds it yet (P121 step 2, P53, P108)

- **Decision (owner, 29 November 2026, evening: "we planned to build and bring tasks, notifications, dashboards in
  inbox that shows on home" and "we dont have data now but pl give some place holders and headers to show how it
  looks in future"):** the Desk's home page is the Inbox, drawn as the SOP "The Inbox" describes:
  1. three cards: approvals waiting for me; the gist of my unread mail; my chat mentions;
  2. **Needs my decision:** approvals, checks and returned entries; finished work waiting for my confirmation; for
     managers, work with no person yet;
  3. **My work:** my tasks by date and what I gave to others; supervisors and above switch **Mine | Team** (the four
     numbers, by person, the tasks, and turnaround: in the last 30 days, how many done, the share on time and the
     average days from given to done);
  4. **For my information:** the system's alerts for those who may read them, then the notices; a notice clears when
     it is read, an alert when it is resolved;
  5. **Dashboards:** one tile each.
- **Examples where nothing feeds a part yet:** the mail and chat cards and the dashboards show their headings and
  example content, each marked "Example", with fixed made-up figures. An example goes when its source answers. The
  dashboards' names come from a private site setting; the public default is a neutral list.
- **Why:** the owner wants to see now how the home page will look; examples marked as such cannot be mistaken for
  real figures, and real parts (approvals, tasks, notices, alerts) are real from the start.
- **One call for the Desk, separate calls for the phone:** the Desk asks `team_tasks.inbox.home` once; the phone's
  Inbox tab asks `team_tasks.inbox.items` (no task in it), its Tasks tab `team_tasks.api.mine` and `board`, as the
  five-places entry below requires. A task made from a chat message (`team_tasks.api.add` with `chat_room` and
  `chat_event`) is for managers, once per message, and links back to it.
- **Not built yet:** follow-ups (a manager's nudge on the trail and in the person's Inbox) and "Show all" counts per
  group on the phone; the mail and chat cards' real figures (the Desk will pass the counts its Mail and Chat
  frames already tell it); the dashboards (P53). Pick-up, reminders and escalation stay steps 3 and 4.
- **Where:** `erpnext_drive_integrations/team_tasks/` (`inbox.py`, `inbox_rules.py`, `README.md`),
  `erpnext_drive_integrations/public/team_tasks/`, one line in `www/place_holder.html`; register FRAPPE-28 and
  ERPNEXT-4.
- **Where (SOP, guide):** `docs/sop/how-we-use-the-system.md`, `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md` (P162).

### The phone app has five places: Cockpit, Tasks, Inbox, Chat, More; the Desk keeps one Inbox (P50, P121, P108, P73)

- **Decision (owner, with the app's developer, 29 November 2026):**
  1. **The Desk keeps one Inbox** as its home, as decided in the entry below. **On the phone that one Inbox becomes
     three places:**
     - **Cockpit:** dashboards and analytics;
     - **Tasks:** the work a person was given, and for managers their team's work (the "my work" and "Team" parts
       of the Desk's Inbox, unchanged in content);
     - **Inbox:** approvals and the rest that needs the person or informs them, as already built in the native app.
  2. **The bottom bar, in this order: Cockpit, Tasks, Inbox, Chat, More.** The app opens on **Cockpit**.
  3. **More** holds Work, Mail and everything else.
- **What this replaces:** the four places (Inbox, Cockpit, Chat, More) agreed earlier the same day, and for the
  phone only the rule of the entry below that the word "Tasks" is shown nowhere: the phone has a tab with that
  name. The Desk is not changed.
- **Why:** on a phone, dashboards are for looking and the Inbox is for doing; one long screen holding approvals,
  work and charts would bury an overdue job. On the Desk there is room for all of it in one view.
- **Agreed with it (the agent's proposals, the owner's "go", 29 November 2026; several were first proposed by the
  app's developer):**
  - **Check-in stays one tap from the first screen:** "My attendance" with its button is the first card of
    Cockpit; a long press on the app's icon also offers "Check in".
  - **Cockpit is never empty:** everyone sees their own numbers (attendance this month, leave balance, work done
    on time); a supervisor also the site's day; managers the dashboards.
  - **One thing appears once:** a task is shown in Tasks only, never also as a line in the Inbox. The Tasks tab
    carries a count of new and overdue work. The switch **Mine | Team** for supervisors and above is in Tasks.
  - **Notices and alerts are in the Inbox** ("for my information") **and nowhere else: each person's read-only
    Notices room in chat is dropped.** This replaces the rule of 27 November 2026 that information goes to the
    person's Notices room. Group rooms for announcements (chat spaces, P73) are a different thing and stay.
  - **Mail** keeps its card in the Inbox; More shows the count of unread mail.
  - **Only approvals ring.** Work given to a person, or overdue, arrives with the normal sound; notices and the
    managers' daily summary make no sound. The server gives work and notices their own kind in the phone messages
    so the phone can tell them apart.
  - **"Make a task" on a chat message,** for managers: a person and a due date; the task lands in Tasks and links
    back to the message. An incident is now a chat message, and a quiet thread is archived after 72 hours; this
    keeps an unsolved one alive until it is done.
  - **Staff are told that company chat is not private:** one line when chat first opens ("Company chat: messages
    are kept by the company and can be read by its administrators"), and the same in the consent texts.
  - **More is grouped:** Apps; Me; This phone.
  - **The Inbox stays short for managers:** "needs my decision" first; each group shows its first five items with
    "Show all"; "for my information" is folded when nothing is new; without a connection the last copy opens with
    its age.
- **Not built.** The app's part is the developer's (public pull request #114). On the server it needs: the kinds
  for work and notices in the phone messages and notices leaving the Notices room (notification service, P108);
  notices in the Inbox's call (P121 step 2); the chat message as the source of a task (`team_tasks`, P121).
- **Where:** P50 (the app), P121 (tasks and the Inbox's call), P108 (notification service), P73 (chat);
  `docs/sop/how-we-use-the-system.md` ("The Inbox").
- **Where (SOP, guide):** `docs/sop/how-we-use-the-system.md`, `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### One Inbox is the home of the Desk and the phone; no separate Tasks screen (P121, P53, P111)

- **Decision (owner, 29 November 2026):**
  1. **One name, "Inbox", on the Desk and in the phone app.** The Desk's alerts button and its notifications button
     merge into it. The Inbox collects all alerts and notifications, from the workflows and from the applications
     themselves.
  2. **The Inbox is the home.** The Desk's address opens straight into it; the phone's first screen is the same.
     There is no separate Tasks screen and the word "Tasks" is not shown: the work a person was given is one part
     of the Inbox.
  3. **Three cards on top:** approvals; the gist of unread mail; chat mentions. A click on anything in the Inbox
     opens the application it belongs to.
- **Why (owner):** three names (alerts, notifications, inbox) were confusing, and two screens that both ask for
  the person's attention overlap: people would check both or trust neither.
- **How it is laid out (agreed with the owner the same day):**
  - Below the cards, one list in three groups: **needs my decision** (approvals, finished work waiting for my
    confirmation, and for managers work that has no person yet); **my work** (given by a manager or picked up
    automatically from the business system: overdue, today, this week, later); **for my information** (notices,
    and system alerts for the admin).
  - Each kind leaves the list in its own way: an approval when decided, work when finished with what it asks for,
    a notice when read. One thing appears once: new work is a line under "my work", not also a notice about it.
  - Mail and chat stay cards and never become lines, so unread mail cannot bury an overdue filing.
  - **Managers** (supervisors and above) get a switch **Mine | Team** in the same screen. Team is the department
    view of P121: projects by departments, the bars per person, **turnaround times** (days from given to done, share
    done on time) and **follow-ups** (a manager's nudge, written on the item's trail and sent to the person's
    Inbox). Everyone opens on Mine; a manager's Mine carries one line that leads to Team.
  - The mail and chat cards are asked from the browser with the person's own session, as the Desk's search already
    is; the business system holds no key to anyone's mail or chat.
- **What this replaces:** the Tasks counter beside the notification bell and the separate board (P121 as first
  written on 28 November); the separate bell and admin-alerts entry in the Desk's top bar (P111, P53, P72: their
  content moves into the Inbox); the parked day-planning widgets as the home (P53). The nine dashboards stay
  screens of their own.
- **The top bar (owner, 29 November 2026):** the brand icon is the **Home button**: it minimises every open
  application and shows the Inbox on the Desk. It no longer toggles full screen, and full screen is dropped:
  "full screen not required anymore" (owner; P111, P09). **Search stays in the bar.** The bell and
  the alerts entry leave the bar.
- **Not changed:** the record, levels and rules built in step 1 (`Team Task`, the six levels); they are the "my
  work" and "Team" parts of the Inbox.
- **Where:** P121 (the build), P111 (the bar), P53, P118 to P120 (the phone's Inbox calls);
  `docs/sop/how-we-use-the-system.md` ("The Inbox").
- **Where (SOP, guide):** `docs/sop/how-we-use-the-system.md`, `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/team-tasks-and-inbox.md`, `docs/guides/admin-alerts.md` (P162).

### Team tasks: our own record; a person's level comes from the designation, set at onboarding (P121)

- **Decision (owner, 29 November 2026):**
  1. **The task is a record of our own** (`Team Task`), not ERPNext's project Task.
  2. **A person's level is another side of the designation.** There may be many designations; each fits one of the
     pre-defined levels of the escalation matrix, or the last one, people who have no login. It is filled in when
     the person is onboarded, not in a table kept up afterwards.
- **The levels:** top management; department head; project manager; site supervisor or engineer; team member; no
  login. A designation nobody listed counts as team member.
- **Why:** ERPNext's Task is the project's schedule: tasks added to a project change its percentage complete and
  its costing, and only the Projects roles reach it. And who stands where in the escalation is a fact about the
  post, so it belongs with the designation and is settled once, when the person joins.
- **How it is built (step 1):**
  - `Team Task Level` maps a designation to its level; `Team Task Scope` holds a person's projects and departments,
    given at onboarding. A department head without rows heads the department of their employee record. A
    supervisor's team is the people who report to them. Nothing is added to ERPNext's own forms.
  - A task changes only through its actions; each is checked against the rules and written on the trail. A due
    date is never moved by the task's own person. A finished task that asks for a second check is confirmed by
    another person who manages it. A task is cancelled with a reason, never deleted.
  - One set of calls for the Desk and the phone; a refusal is an answer with a code; a task changed since the
    screen showed it is refused.
- **The agent's defaults, taken while the owner was away (each can be changed; listed in P121):** a supervisor or
  engineer sees the tasks of the people who report to them, not a whole site; team members do not see each other's
  tasks; a person without an employee record counts as team member; only `Administrator` is top management
  without a designation; rows of projects or departments count only for the three management levels; child
  departments are not followed.
- **Not built yet:** picking tasks up from other records and tools, reminders and escalation, the Desk board and
  counter, the phone screen (P121, steps 2 to 6).
- **Where:** SOP `docs/sop/joiner-access.md`, `docs/sop/team-tasks.md`; guide `docs/guides/roles-and-access.md`, `docs/guides/team-tasks-and-inbox.md`. Also: `erpnext_drive_integrations/team_tasks/` (`rules.py`, `service.py`, `api.py`, `permissions.py`),
  `tests/test_team_tasks.py`, `docs/sop/team-tasks.md`, register entry ERPNEXT-4.
- **Where (SOP, guide):** `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md` (P162).

## 2026-11-29

### No personal Notices room in chat; notices are in the Inbox (P73, P108, P121)

- **Owner (29 November 2026, agreed with the phone app's developer):** notices ("for my information") are in the
  Inbox only, and the Notices room in chat is dropped.
- **What changes:** the bot no longer makes a read-only Notices room per person, and the chat module's `notify`
  call is gone; the notification service records a notice for the Inbox instead (#151). Rooms made earlier are
  left as they are. A group room for announcements in a space's layout (a room marked "everyone") is not affected.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/guides/chat.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### Mail only in our own clients: the server refuses other mail apps (P18)

- **Decision (owner, 29 November 2026):** "we dont allow using chat and email on other devices. its only our
  mobile app and desktop portal both access is controlled by passkeys". People read and send mail only in the
  Desk's webmail and in our phone app. Both sign in through the sign-in service with a passkey. No other mail app,
  on any device, is allowed. This closes P18, which had been open since the move to the new mail server.
- **How it is enforced, on the server rather than only in the screens:**
  - no IMAP, POP3 or ManageSieve service, and none of their ports is published. People's SMTP submission port 587
    is not published either;
  - people's role has no IMAP, POP3 or ManageSieve rights, and people cannot make app passwords, API keys, a
    password or the mail server's own passkeys;
  - people hold no password, app password or API key, so the only way in is a sign-in token issued to our own
    clients;
  - the webmail's "Security" settings page, which offered app passwords and the set-up of other mail apps, is
    hidden.
- **Kept:**
  - mail from other servers (port 25);
  - the ERP's and the sign-in service's sender-only service accounts on port 465, bound to a private address
    only, with their app passwords limited to their source networks;
  - the webmail's calendars and contacts, which it reaches on the server's side.
- **Not covered:** Drive's own desktop and phone apps (the rule names chat and mail). Chat has its own entry
  (P73).
- **Where:** SOP `docs/sop/invite-a-user.md` (and the phone-app mail SOP when #226 merges); guide `docs/guides/sign-in.md`, `docs/guides/mail.md`. Also: `integrations/mail/stalwart_bootstrap.py` (`restrict_people`), `tools/prepare_runtime.py`
  (`check_mail_port`), `integrations/mail/overlay/components/cloud-mail-policy.tsx`; register entry MAIL-6; the
  SOP step in `docs/sop/invite-a-user.md`.
- **Where (SOP, guide):** `docs/sop/mailboxes-and-membership.md`, `docs/sop/invite-a-user.md`, `docs/guides/mail.md` (P162).

## 2026-11-30

### Every server checks that it still reaches the internet (P128)

- **Owner (30 November 2026):** "yes, go" to a monitoring check after the test server lost its IPv4 address on
  29 November under heavy build load (the network service timed out setting the route) and nobody noticed for 15
  hours, because the private network still worked.
- **What:** `host_check.py network`, every two minutes on every host: an IPv4 default route, a name lookup, a
  connection out (the deployment's own public name by default). It mails once when this breaks and once when it is
  back, and changes nothing; the SOP says what the administrator does.
- **Why not repair it automatically:** re-applying a card's settings is safe on the test server, but on production a
  network change waits for a person who sees the whole picture.
- **Where (SOP, guide):** `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/operations-monitoring-and-alerts.md`

### Drive: stays on ownCloud Infinite Scale and moves to 9.0; Stalwart's file storage and OpenCloud set aside (P126, P127)

- **Decision (owner, 30 November 2026):** the Drive stays on ownCloud Infinite Scale (oCIS). The next Drive move is
  the upgrade to **oCIS 9.0** (due 4 December 2026), planned as P126, keeping our registration workarounds (P80,
  DRIVE-5). Neither Stalwart's own file storage nor oCIS's fork OpenCloud replaces it for now. The security fixes
  missing from oCIS 8.2 are P127; 9.0 carries them.
- **Why Stalwart's file storage was set aside** (checked 30 November 2026 at Stalwart 1.2.1, the JMAP FileNode
  draft -22 and Bulwark Webmail 1.22.1):
  - There are no **file versions**. Our recovery rule for damaged documents ("do not delete, restore a version",
    P61) depends on them.
  - There are **no public links** (Stalwart issue #1952, open since July 2025), so P17 has nothing to build on.
  - There is **no sync client**: only a mapped WebDAV drive or rclone.
  - Stalwart has no editor bridge. The only ready one is in Bulwark Webmail. It does not lock files
    (`SupportsLocks: false`), it puts the user's own Stalwart sign-in inside the editor's access token, and no
    proof-key check was found in it.
  - The file standard is still an Internet-Draft, and Bulwark's own documentation calls the storage "still maturing".
  - Our photo store and document worker rely on tags and previews, which Stalwart files do not have.
  - Gains we would give up for now: one system fewer, content search built in, Bulwark's own attach button.
  - **Revisit when** Stalwart files have versions and public links, the draft is a standard, and an editor bridge
    with locks exists.
- **Why oCIS 9.0 rather than OpenCloud:** OpenCloud has no migration that keeps our data as it is. The only
  documented route copies personal files and drops versions, project spaces, shares, links, trash and tags. A move
  would also redo about 80 public and 41 private files that name oCIS: the riskiest are the test-copy scrambler,
  the Drive screen overlays (P111, P115), stored file IDs (ERP photo records, Paperless notes) and the tools that
  use the `ocis` command. oCIS 9.0 is an upgrade in place. None of 9.0's announced breaking changes touch our
  settings or code: the removed `owncloudsql` and `posixfs` drivers, `GRPC_MAX_CONNECTION_AGE`, the LDAP filter for
  several instances, OIDC through the proxy settings, and fetch instead of axios in Web extensions.
- **What we found about OpenCloud, for the record** (alternative on record; revisit if oCIS's maintenance or our
  registration bug gets worse):
  - It is a January 2025 fork of oCIS by the Heinlein Group. 11 of oCIS's 25 most active developers from before
    the fork now commit there.
  - In the last 12 months it had 49 authors and 2,241 commits; oCIS had 40 authors and 1,172 commits.
  - It fixed the editor-registration bug (opencloud#1035) that caused three outages here; on oCIS that bug is still
    open (#3832, our DRIVE-5 and P80).
  - Licences: Apache-2.0 server, AGPL-3.0 web, GPL clients, no CLA. Commercial use and our own branding are
    allowed; its logos need written consent, so the Unformat brand replaces them.
  - Single sign-on, the API, backups and audit are in the open code. Paid plans add support, long-term-support
    backports and production Helm charts.
  - It is Go and TypeScript like oCIS, not PHP.
  - It has no Matrix chat. Its unfinished groupware module is built on Stalwart over JMAP.
  - Modules are chosen as on oCIS (`OC_RUN_SERVICES`, `OC_EXCLUDE_RUN_SERVICES`, `OC_ADD_RUN_SERVICES`), and the
    web apps are chosen with `WEB_UI_CORE_APPS`.
  - A short trial ran on the test VM on 30 November 2026. It ran by the agent's mistake, not the owner's
    decision, and was removed the same day. Its stack is on the unmerged branch `p126/opencloud-trial`.
    OpenCloud 9.1.1 opened a copy of the test Drive's oCIS data in place, with two settings:
    `OC_METADATA_PREFIX=user.ocis.` (decomposed storage) and the ownCloud names of the user directory's
    attributes, which OpenCloud renamed (`OC_LDAP_USER_SCHEMA_ID=ownCloudUUID` and the rest). All of the
    following matched what is on disk:
    - 22 spaces;
    - files, folders and file IDs;
    - every version (444 of 444 on the busiest file);
    - deleted items, tags, members, and file contents by checksum.
  - Its editor bridge registered again about 30 s after a restart of OpenCloud alone; on oCIS that restart leaves
    office files download-only.
  - Not tested: opening and saving in ONLYOFFICE, and sign-in through authentik in a browser.
- **Where:** P126 (the 9.0 upgrade plan) and P127 in the work list; OpenCloud in `docs/open-source.json`
  (considered, set aside for now).
- **Where (SOP, guide):** `docs/sop/upgrade-checklist.md`, `docs/sop/editor-bridge-after-drive-restart.md`, `docs/guides/drive-and-work-photos.md` (P162).
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the build carries the overlay.

## 2026-11-29

### Another author's work reaches main only with its own acceptance (P123)

- **Decision (owner, 29 November 2026):** after a colleague's pull request reached main inside one of ours that had
  been built on it, without its own review, no branch is built on another author's pull request before the owner
  accepts it, a general approval is not acceptance, and every pull request names the outside work it brings.
- **Where:** `tools/check_foreign_commits.py` lists the commits of a branch whose author is not one of ours
  (`.github/our-authors.txt`, GitHub private addresses only) and fails until each is named on an "Accepted outside
  work" line of the pull request; the "Offline checks" run it on every pull request; `CONTRIBUTING.md` says so to
  contributors; `tests/test_foreign_commits.py`.
- **Why a list of authors and not "commits of another pull request":** our own stacked pull requests (a branch on
  another of ours) are fine; what must not slip through is someone else's work.

*Where:* `docs/sop/pull-request-review.md`, `docs/guides/operations-release-and-promotion.md`

### The phone channel: Google's trouble never stops a notice, only "UNREGISTERED" switches a phone off (P123)

- **Decision (owner, 29 November 2026, "do now"):** four fixes to `mobile_push` found by the review of its code after
  it reached main without its own review: trouble with the key file or with Google is logged and never stops the
  notification service (which then mails); a bare 404 no longer switches a phone off, only Google's `UNREGISTERED`
  does; a removed phone is deleted for good, and each person may call registration and removal 30 times an hour;
  behaviour tests on a fake site.
- **Why:** before, one Google outage or a rotated key left a whole batch of decisions unsent with no mail, and one
  wrong key file (a 404 for every phone) would have switched off every phone in one run.
- **Where:** `mobile_push/sender.py`, `rules.py`, `api.py`, `events.py`, `tests/test_mobile_push_behaviour.py`,
  register FRAPPE-29.
- **Also (owner, 30 November 2026, "go"):** only the service's listed extra fields go into a message, each short; a
  daily clean-up deletes phone records switched off or not seen for 90 days; the feature switch also closes the two
  calls.
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### Face engine: AuraFace replaces SFace, with a live-face check, a project-wide search and a test crowd (P95)

- **Decision (owner and MD, 29 November 2026, after the MD's phone trial):**
  - **Who it is: AuraFace v1** (fal, `glintr100.onnx`, 512 numbers per face) replaces OpenCV Zoo's SFace. YuNet
    still finds the face and its five points; the face is lined up to the ArcFace layout by a least-squares fit of
    those points (`custom_hr/face_auraface.py`). The match threshold is 0.40 (site config can change it).
  - **Live face or a print or screen: MiniFASNet** V2 and V1SE (Silent-Face weights as ONNX) run on every
    photograph. At 0.80 or more a match may be decided automatically; between 0.30 and 0.80 a person decides; below
    0.30 nobody is offered and enrolment refuses the photograph.
  - **One person, one employee:** an enrolment whose face matches another enrolled employee (`same_face` line 0.55,
    stricter than the match because it is checked against the whole company) is refused. Only HR and the Field
    Attendance Manager are told which employee, so nobody else can test photographs against the company.
  - **The search covers the project:** a photograph is compared with every active employee deployed on any site of
    the site's project (MD: there is no shift muster to keep the group smaller). Who may then be recorded is still
    decided by the capture rules, and the answer names only workers the caller may record; a face that looks like
    another team's worker is "uncertain", and a team capture of it waits for the approvers.
  - **The live-face score** is shown only on trial sites, so nobody can tune a photograph of a screen against it.
  - **Trials on a test site:** site config `hr_may_capture: true` lets HR try identification by face (it records
    nothing; team captures stay with supervisors and engineers), and `test_crowd: true` adds 3,336 synthetic strangers (ControlFace10K, CC BY 4.0,
    numbers only, `custom_hr/test_crowd/`) to every search. The page `/face-trial` enrols a face and shows whom the
    server recognises, without recording attendance, until the mobile app has these screens.
- **Why:** the trial on an ordinary Android phone (docs/face-trial.md): with an uncovered face AuraFace scored the
  right person mostly 0.42 to 0.86 and other real people at most 0.19; among 3,336 synthetic strangers the closest reached
  0.39. SFace's closest stranger reached 0.50, above its own threshold of 0.363, so it would have taken strangers for
  workers. MiniFASNet turned down all 10 photographs shown on a laptop screen. One face registered under a second
  name was the gap the one-person check closes.
- **Adoption check (AGENTS.md):**
  - *AuraFace:* Apache-2.0 for code and weights; the model card says it was trained on "commercially and publicly
    available data", a commercial dataset it does not name. Its `glintr100.onnx` is not a copy of InsightFace's
    non-commercial antelopev2 file of the same name: all 40 public copies of that file on Hugging Face share one
    checksum, which differs from AuraFace's (`a7933ea5...`); whether fal started from InsightFace's weights is not
    published. Only that file and its licence are fetched; the other files in the AuraFace repository are
    InsightFace's models and are not used. Pinned at commit `af6d057`; Hugging Face has no release feed, so it is
    not in the daily watch: a new version is adopted only through a pull request.
  - *MiniFASNet:* Apache-2.0 (Silent-Face weights by Minivision, converted by yakhyo/face-anti-spoofing, release
    `weights` of 20 December 2025, checksums equal to GitHub's own). The training data is not published.
  - *ControlFace10K:* CC BY 4.0 (credit shown on the trial page and in face_crowd.py); synthetic people made with
    Stable Diffusion. Many of them are near-copies of each other, so the crowd measures the margin between real
    faces and a large crowd, not accuracy among real staff.
  - No new Python package: OpenCV 5.0.0.93 and numpy are already pinned in the image. Advisories (OSV, GHSA) for
    them: none open (as recorded for the first face engine).
- **Still before production:** the legal opinion (P95), now without SFace's training-data question but with
  AuraFace's and MiniFASNet's unnamed training data; tuning the thresholds on consenting staff in the field.
  Earlier SFace templates no longer match (another `model_id`): those workers enrol again.
- **Where:** `custom_hr/face_auraface.py`, `face.py`, `face_service.py`, `face_queue.py`, `face_crowd.py`,
  `custom_hr/test_crowd/`, `www/face_trial.*`, `public/custom_hr/face_trial.*`, `deployment/face-models.json`,
  `tools/fetch_face_models.py`, `tools/make_face_test_crowd.py`, `docs/face-trial.md`, the face tests.
- **Where (SOP, guide):** no manual step: the server's face engine; `docs/guides/field-attendance.md` (P162).

### A notice not read in the Inbox is mailed once, after 4 hours (P108)

- **Decision (owner, 29 November 2026, evening):** notices also go by mail to people who do not open the Inbox. A
  notice still unread 4 hours after it came is mailed once: one mail per person for all of theirs, with each
  notice's sentence and link, only between 07:00 and 21:00. Notices older than 2 days are not mailed. This
  completes the decision of the same day that notices are read in the Inbox (each person's Notices room in chat
  is dropped; the rooms already made are removed, see P73).
- **Why:** a person who does not open the Inbox would otherwise never learn of a notice. Waiting 4 hours (the
  rhythm of the decision reminders) keeps mail away from people who do read the Inbox; one mail per person and
  the 2-day limit keep it from piling up.
- **The agent's numbers:** 4 hours, 07:00 to 21:00, 2 days; the owner may change them.
- **Where:** `erpnext_drive_integrations/notifications/` (`rules.notice_mail_due`, `rules.notices_to_mail`,
  `service.mail_notices`, the record's `mailed_at`), `tests/test_notifications.py`,
  `tests/test_notification_service.py`.

**Settings, not code (30 November 2026).** Under the owner's rule of the same day (operational choices are admin
settings with a default and checked limits), the times of the notification service are now a page on the desk,
**Notification Service Settings**: the day window (07:00 to 21:00), the reminder interval (4 hours), notice mail on
or off, its delay (4 hours) and cut-off (2 days), and how long closed records are kept (90 days). The numbers above
are the defaults. (It was first called "Notification Settings", which is Frappe's own page for each person's
notification choices; on the test site the migrate replaced Frappe's and broke clearing the cache, so it was
renamed before merge.) A stored value outside its limits is refused on save and, if it reaches the service anyway, is logged and
replaced by its default, so the service never stops over a setting.
- **Where (SOP, guide):** `docs/guides/notifications-and-phone-alerts.md`; no manual step: the times are admin settings in Notification Service Settings, with defaults and ranges (P162).

### The person's own check-in: the server picks the shift; a selfie per site; no location and made-up locations; correcting a returned check-in; refusal codes (P122)

- **Decision (owner, 29 November 2026, on the app developer's questions; the agent's recommendations, the owner's
  "go"):**
  1. **The selfie for one's own check-in is a setting per site** ("Own check-in without a selfie"), off by default,
     so every site keeps the selfie until an administrator ticks it. Supervisors still photograph their workers.
  2. **The server chooses the shift** from the time: the shift that is running, and from two hours before a shift
     starts, that shift; between two shifts, the next one. The app shows it (`shift_now` in `bootstrap`) and sends
     none. A shift sent by an older app is still taken.
  3. **A returned own check-in is corrected on the same entry** (`self_correct`): a new place, a word on what was
     corrected, a new selfie when the entry has none and the site wants one. The check-in time stays the first one;
     what the entry said before is kept in a comment and in Frappe's versions. It goes back to the approvers.
  4. **No location at all** (deep in a tunnel): the check-in is accepted with the mark "Checked in without a
     location" and always goes to an approver, even at a site that needs no approval and for the site's own
     approver. No coordinates are kept with it.
  5. **A location the phone marks as made up is refused,** for check-in, correction and check-out, and the site's
     approvers and the attendance managers get a note that someone tried.
  6. **Every refusal of the own check-in carries a `code`** beside the sentence (`outside_fence`,
     `location_inaccurate`, `location_old`, `already_checked_in`, `mock_location`, and the others in `API.md`).
- **Why:** the owner decided twice (26 and 28 November) that place and fingerprint are enough for one's own
  check-in, but not for every site at once; a shift chosen by the person could be the wrong one, and two clocks
  could disagree; a returned check-in had no way back, since a second one for the same shift is refused; refusing a
  check-in without a location punishes people for where they work, but it must not approve itself; an app that
  drops a made-up location silently hides an attempt nobody learns of; an app should not read sentences.
- **The note about a made-up location** is written by a background job queued at once, so it survives the
  refusal while the call itself is undone like any refusal (its request ID too).
- **Two hours** before a shift is the agent's number, not the owner's; it is `domain.SHIFT_LEAD`.
- **Not in this change:** the proof that a fingerprint was used (P82); codes for the supervisors' screens (team
  capture, transfer, review), which still refuse with a sentence and the code `refused`.
- **Where:** `custom_hr/domain.py`, `custom_hr/service.py`, `custom_hr/api.py`, `custom_hr/API.md`, the module
  README, `docs/sop/attendance-approval.md`; P122.
- **Where (SOP, guide):** `docs/sop/own-check-in.md`, `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md` (P162).

### Cameras on the Desk: the ERP checks every request and forwards it to the recorder; play only (P87)

- **Decision (owner, 29 November 2026):** a **Cameras** application in the Desk menu, for **administrators only for
  now**; **play only** (nothing to download); recordings kept **as long as the recorder's storage allows**. People
  watch from the Desk in an ordinary browser, without the private network or any app ("user will not be using
  tailnet"); only the ERP server talks to the recorder (Frigate), which stays unpublished.
- **How it works:**
  - The page `/cameras` is part of the ERP. Video comes through `/cameras/stream/...` on the ERP's own address.
  - Before each such request (every recording piece, every still and the live socket) the ERP's web server asks
    the ERP (`cameras.api.authorize_stream`, nginx `auth_request`). The ERP checks the signed-in person's role and
    the exact address against an allow list (`cameras/rules.py`), and answers with the one recorder address the
    request may reach and the recorder's sign-in header. Everything else is refused: Frigate's download addresses,
    its settings, users and notifications, any other camera.
  - The ERP signs in to Frigate with its own `viewer` account and keeps the token until shortly before it expires
    (Frigate has no API keys).
  - Video does not pass through the ERP's Python workers: the web server streams it, so a viewer does not hold a
    worker.
  - Live view uses Frigate's restream (go2rtc) over its MSE socket; recordings play as HLS, natively on Safari and
    iPad, with **hls.js** elsewhere (the player Frigate's own interface uses).
- **Why this and not the alternatives:**
  - *Frigate's own page through a proxy:* it would publish its whole interface (settings, exports, users) to
    anyone the proxy lets in, and its camera limits for non-admin roles have an open flaw (GHSA-74x4-gw64-2mq5).
  - *Each person a Frigate account:* a second sign-in to keep in step with ours, and the same flaw.
  - *Video through Python:* each viewer would hold an ERP worker for as long as they watch.
- **Accepted limits:**
  - "Play only" means no download button and no download address; a determined person can still record their
    screen or capture the stream. Nothing in a browser can prevent that.
  - The recorder's certificate is its own, so it is not checked by name. The address must be a private or
    tailnet IP, and the tailnet authenticates the machine.
  - Live video uses the upload of the place where the recorder stands.
  - **The ERP's `viewer` account in Frigate (owner accepted, 29 November 2026).** The Frigate trial (P46) was
    accepted with administrator accounts only while advisories for lower roles stay open. This account is the one
    exception: it is not camera-limited (GHSA-74x4-gw64-2mq5 concerns those), its token never reaches a browser, and
    the ERP forwards only allowed addresses, so `/api/notifications/` (GHSA-w3c4-957q-2jw4) is out of reach.
- **Where:** `erpnext_drive_integrations/cameras/`, `www/cameras.*`, `public/cameras/`, the `/cameras/stream/`
  location in `deployment/erp/frappe.conf.template`, `integrations/frigate/config.yml` (restream, retention),
  register FRIGATE-1 to FRIGATE-3 and BUILD-2, `docs/sop/cameras.md`, `tests/test_cameras.py`.
- **Where (SOP, guide):** `docs/sop/cameras.md`, `docs/guides/cameras.md` (P162).

### Recordings are kept until the space runs out (P87, P46)

- **Decision (owner, 29 November 2026):** "as long as its allocated storage allows". The recorder's day limits are
  only a far ceiling (3650 days); Frigate's own cleanup deletes the oldest recordings when less than about an hour
  of space is left. On the trial that space is the recordings dataset's quota (100 GiB: about three and a half
  days for the trial camera, measured on 29 November 2026 at about 29 GB a day: 2.3 GB an hour by day, 0.15 at
  night). Snapshots are outside that cleanup and keep 30 days.
- **Why:** the owner wants the longest history the disk allows, not a fixed number of days.
- **Where:** `integrations/frigate/config.yml`, register FRIGATE-2.
- **Where (SOP, guide):** `docs/sop/cameras.md`, `docs/guides/cameras.md` (P162).

## 2026-11-28

### Phone alerts carry a sort and a mark, never the document or the site (P108)

- **Decision (owner, 28 November 2026, on the native app's list on public PR #114):**
  - A phone alert carries its reason, whether it needs a decision, a short code for the sort of thing (`about`:
    `attendance`, `payment`, `purchase`, `leave`, `petty_cash`, `store`) and a **mark**. It no longer carries the
    document type, the document ID, the site or the site's name. The removal carries the mark alone.
  - The mark is keyed with the site's own encryption key and is different for every person, so whoever carries the
    message cannot tell what waits, nor that two people wait for the same thing.
  - On a locked phone the app may say the sort ("Payment waiting"), never a name or an amount.
  - "What waits for me" also gives the things themselves, each with its mark, to the signed-in person. The phone
    opens the right thing from that, and sets its own list right when a removal was lost.
- **Why:** the earlier shape let Google see which document waited for whom, and a site's name. The phone needs
  neither from the message: it asks the server as the signed-in person.
- **Where:** `erpnext_drive_integrations/notifications/` (`rules.about`, `rules.mark`, `api.waiting`),
  `erpnext_drive_integrations/mobile_push/rules.py` (`message`).
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### The owner's answers to the native app's list of server needs (P50)

- **Decision (owner, 28 November 2026, public PR #114):**
  - The app offers two decisions, Approve and Reject, and shows a returned attendance entry as "Rejected". The
    server's own words and rules stay (`Return`, with a remark always required). For other ERPNext approvals the
    app shows the actions each workflow has.
  - Delegation of approvals is agreed in principle. It becomes a work item of its own, after sign-in works.
  - Proof that a fingerprint was used is agreed for every decision, built with the phone's key (P82).
  - The server does not pause its 4-hour reminder for a phone that runs a reminder of its own.
  - Who sends mail alerts is decided after mail sign-in works on the test site.
  - "Save to phone" for mail attachments can be switched on only by an admin.
  - The site reminder on a locked phone says "your site", not the site's name.
  - The consent text for the site reminder is written with the face agreement and reviewed with it.
- **Why:** so the app and the server are built on the same rules while both are in progress.
- **Where:** nothing is built by this entry; each point is built under its own work item.
- **Where (SOP, guide):** `docs/sop/attendance-approval.md`, `docs/guides/phone-app.md` (P162).

### The notification service: one trigger, one record per person and thing (P108)

- **Decision:**
  - Every message the business system sends to a person goes through `notifications.service.notify`. A message is
    either **decide** (it waits for the person: the phone alerts round the clock, with a reminder every 4 hours
    between 07:00 and 21:00) or **inform** (the read-only Notices room in chat; it never rings). Mail is the
    fallback.
  - One record per person and thing (`Notification Record`), without any text, kept 90 days after it is closed.
    The database refuses a second open record, so a repeated event is sent once.
  - When a thing leaves the state its records were made for, they are closed and the phones get a content-free
    "remove" message. An hourly run closes what the events missed.
  - "What waits for me" (`notifications.api.waiting`) gives numbers only: in total, per kind of thing and per site.
  - The phone channel (`mobile_push`) keeps the phone list and the sending. Its triggers moved into the service, so
    an event has one trigger.
- **Why:** owner, 27 November 2026 (P108, and the answers on the app's plan): one place decides who is told what
  and how, alerts carry no content, and the numbers the app shows come from the server.
- **Choices (owner, 28 November 2026):** a returned attendance entry counts as "decide"; a person without a phone
  gets one mail and no reminders; no second mail where a workflow already mails its approvers; nothing sends
  "inform" yet (admin alerts and document notices will); the portal's older opt-in browser alerts keep their own
  triggers for now.
- **Where:** `erpnext_drive_integrations/notifications/`, `erpnext_drive_integrations/mobile_push/`.
- **Replaced in part on 29 November 2026** by "The phone app has five places" (three kinds of notice, only a decision rings) and "No personal Notices room in chat; notices are in the Inbox": inform no longer goes to a Notices room in chat. The rest of this entry stands.
- **Where (SOP, guide):** `docs/guides/notifications-and-phone-alerts.md`; no manual step: the service runs by itself; its settings are on its admin page (P162).

### Version handshake between the server and the mobile apps (P104)

- **Decision:** `custom_hr.api.bootstrap` tells the apps, next to `version`, a `contract` (a 12-character
  fingerprint of the functions they call and the fields they read) and the site's `minimum_app_version` (site
  setting `mobile_minimum_app_version`). The fingerprint is recorded in the code and a test computes it again, so
  a mobile-facing change cannot go unnoticed. The app shows "update needed" below the minimum; the server does not
  refuse calls by version, and a missing or mistyped setting turns nobody away.
- **Why:** owner, 27 November 2026 (the native app's request on public PR #114): an app that is older than the
  server's functions should say "update needed" instead of showing strange errors.
- **Where:** `erpnext_drive_integrations/custom_hr/contract.py`, `custom_hr/api.py` (`bootstrap`),
  `tests/test_mobile_contract.py`.
- **Where (SOP, guide):** `docs/sop/field-phones.md`, `docs/guides/phone-app.md` (P162).

### Request IDs on every save, and decisions made on the revision the person saw (P103)

- **Decision:**
  - Every attendance save answers with the request ID the app sent. The calls that only change an entry
    (`submit`, `self_check_out`, `verify`, `review`, `review_many`) are carried out once per ID: a repeat changes
    nothing and gets the first answer. The ID is written down in the same transaction as the change, so a refused
    save does not use its ID up. IDs are kept 90 days in a read-only record (`App Request`).
  - `request_status` tells a person what happened to their own request ID. Someone else's ID and an unknown ID
    answer the same: nothing.
  - `verify`, `review` and `review_many` take the revision the person saw. An entry that changed since is not
    decided; `review_many` says per entry `done`, `changed` (with who decided and when), `not_allowed` or
    `refused` (owner, 28 November 2026, on the native app's list on public PR #114).
  - All of it is optional for the caller, so the web page and older apps are not turned away.
- **Why:** owner, 27 November 2026: a failed save should be pinned to one point without reading server logs, and a
  save sent twice over a poor connection must not be carried out twice. A person must never decide something that
  changed while their screen was open.
- **Not in it:** ERPNext's own `apply_workflow` (other approvals) takes neither yet; that comes with the server's
  list of waiting approvals.
- **Where:** `erpnext_drive_integrations/custom_hr/request_log.py`, `service.py` (`check_revision`, `refusal`),
  `api.py`, `API.md`, `tests/test_request_ids.py`.
- **Where (SOP, guide):** no manual step: the server keeps the IDs and checks the revision; `docs/guides/phone-app.md` (P162).

### Team tasks are built inside ERPNext; Vikunja and Gameplan considered and set aside for now (P121)

- **Decision (owner, 28 November 2026):** the tool that picks up work (recurring jobs, tax filings, preventive
  maintenance, renewals, alerts from the other tools), gives each task a person and follows it until it is done is
  **a module of our own add-on inside ERPNext**, with one board on the Desk and a Tasks screen in the phone app.
  No separate task application is installed. **Vikunja** and **Frappe Gameplan** were considered and are on record
  as the alternatives; the choice is "for now" and can be looked at again.
- **Why:**
  - Our Frappe version (16.60.2) already has the parts that hand out and repeat work: Assignment Rules (in turn, to
    the person with the fewest open, by a field, by weight), Auto Repeat, asset maintenance schedules, to-dos per
    person, and date-triggered automation. What is missing is small and specific: a view of a department's pending
    work per person, escalation, proof of completion and one place for renewals and filings.
  - The work is caused by ERPNext records, so the task lives next to its cause: no second server, no two-way sync,
    no second set of users and roles, no new security exposure, and the sign-in, backups, monitoring and test site
    are the ones that exist.
  - It must be seen where people already look (owner): beside the notifications on the Desk and in the phone app,
    which can hold only our own screens.
  - The cost: we build and maintain the board, the escalation and the phone screens ourselves.
- **The owner's tests for a tool:** open source; commercial use allowed; works with single sign-on; actively
  maintained; built on a current language, framework and database.
- **Candidates checked (28 November 2026; each project's GitHub repository, licence file, releases and GitHub
  Security Advisories of the last 12 months; the vendors' own edition and pricing pages for sign-in):**

  | Candidate | Licence | Sign-in with our service in the free edition | Latest release | Advisories, 12 months | Result |
  |---|---|---|---|---|---|
  | [Vikunja](https://github.com/go-vikunja/vikunja) | AGPL-3.0 | yes (OpenID Connect, teams from the sign-in service) | v2.8.0, 5 Nov 2026 | 131 (4 critical, 31 high) | the alternative on record: Go and PostgreSQL, light; but one main developer and many fixes to follow |
  | [Frappe Gameplan](https://github.com/frappe/gameplan) | AGPL-3.0 | yes (a Frappe app, the ERP's own sign-in) | v0.1.38, 25 Nov 2026 | 1 (low) | on record: young, mostly one developer, built around discussions more than assigned work |
  | [Leantime](https://github.com/Leantime/leantime) | AGPL-3.0 | yes | v3.17.0, 23 Nov 2026 | 18 (4 high) | passes the tests; made for client projects, PHP; not chosen |
  | [Plane](https://github.com/makeplane/plane) | AGPL-3.0 | no (paid edition only) | v1.5.1, 25 Nov 2026 | 106 (6 critical, 44 high) | out: sign-in |
  | [OpenProject](https://github.com/opf/openproject) | GPL-3.0 | no (Enterprise add-on) | v17.8.3, 19 Nov 2026 | 108 (16 critical, 12 high) | out: sign-in |
  | [Planka](https://github.com/plankanban/planka) | PLANKA Community License ("fair-code", not open source) | no (moved to the paid edition) | v2.3.1, 5 Nov 2026 | 3 (1 high) | out: licence and sign-in |
  | [Kanboard](https://github.com/kanboard/kanboard) | MIT | by plugin | v1.2.58, 21 Nov 2026 | 9 (1 critical, 3 high) | out: its README says it is in maintenance mode |
  | [WeKan](https://github.com/wekan/wekan) | MIT | yes | v13.36, 27 Nov 2026 | 106 (11 critical, 35 high) | out: security history, older stack |
  | Focalboard, Huly, Taiga | | | no release since June 2024 (Focalboard), July 2026 (Huly); Taiga publishes none on GitHub | | out: upkeep stalled or slowing |

  Sign-in sources: [Plane editions](https://developers.plane.so/self-hosting/editions-and-versions),
  [OpenProject OpenID providers](https://www.openproject.org/docs/system-admin-guide/authentication/openid-providers/),
  [Planka issue 1754](https://github.com/plankanban/planka/issues/1754),
  [Vikunja OpenID](https://vikunja.io/docs/openid). Not checked: any candidate installed and tried; the advisories
  open at each latest version one by one (none is adopted, so none is shipped).
- **What it relies on in Frappe and ERPNext** is entered in the register of our changes
  (`docs/upstream-customizations.md`) in the pull requests that build it, with "re-check" at an upgrade.
- **Where:** P121 (scope, the board's three dimensions and levels, build order, the questions still open);
  `docs/open-source.json` (Vikunja and Frappe Gameplan, status `evaluating`, set aside).
- **Where (SOP, guide):** `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md` (P162).

### One header row in every office editor; new sheet views recognised by being new (P117)

- **Decision (owner, 28 November 2026):** Text documents and presentations get the
  header that spreadsheets have: the editor's logo at the far right, the file name
  to its left, the tabs first in line for the space on narrow screens. The
  "Editing" mode button of text documents is hidden.
- **Why it was missing:** The layout addressed the tabs row as `section.box-tabs`.
  That is its markup in spreadsheets and presentations; in text documents (and the
  PDF and diagram editors) it is a `div` with the same class, so none of the rules
  applied there. The rules now name the class only.
- **Private sheet views:** The keeper recognised the view it had just created by
  the name "Temporary View N". The editor now names a new view "ViewN", so nothing
  was renamed and each attempt left another view (seven in one new file on the test
  site). The keeper now takes the active view whose name was not in the list before
  it asked for one; no name is assumed.
- **Consequence:** With the "Editing" button hidden, the Viewing and Reviewing modes
  cannot be chosen from the header; Track changes stays on the Collaboration tab.
  Views already left behind as "ViewN" stay in their files; they are not removed
  automatically, because a person may have made a view with such a name.
- **Where:** `integrations/onlyoffice/editor-wopi.ejs`,
  `tests/test_onlyoffice_editor.py`, `tests/test_onlyoffice_private_views.py`,
  `integrations/onlyoffice/README.md`, register entry OFFICE-1. AI-assisted by
  Claude Code.
- **Where (SOP, guide):** `docs/guides/office-editor.md`; no manual step: a screen behaviour of the editor (P162).

### The repository carries the application's internal name (P113)

- **Decision (owner, 28 November 2026):** The public repository is renamed from
  `ERPNext_Owncloud_Stalwart_Integrations` to `erpnext_drive_integrations`, the
  name under which the ERP installs the application, so one name is used
  everywhere: on GitHub, in the ERP's list of installed applications and in the
  About popup of the Desk.
- **Why:** The other way round (renaming the installed application to the
  repository's name) would need a migration on every site and would touch nearly
  every file and address; renaming the repository touches no running code.
- **Consequence:** GitHub redirects the old address, so existing links, clones
  and posts on other projects keep working; the redirect ends only if a
  repository is ever created under the old name, so none will be. Working copies
  on our computers and servers use the new address. Earlier entries in this log
  and dated records keep the old name. The display title of the application
  (`app_title`) and the version shown in About follow with the Desk's top bar
  (P111).
- **Where:** GitHub repository settings; this entry. AI-assisted by Claude Code.

*Where:* `docs/guides/operations-work-list-and-records.md` (no manual step: a one-time rename; working copies use the new address)

### A person is named by the user in approvals and delegation (P110)

- **Decision (owner, 28 November 2026):** The user (the sign-in ID) is the one
  identifier for a person who acts on an approval: the sender of an item, the
  person who decides it, and each person in the list of who may receive a
  delegation. The Employee ID stays the name of the person whose attendance or
  leave it is. Lists of waiting items and the delegation calls, when they are
  built, give the sender and the possible receivers as users.
- **Why:** The phone app keeps "never delegate to the sender" by comparing the
  sender with the receivers, so both must use the same identifier (asked by the
  app's developer on #114). ERPNext records who sent and who approved by user,
  and the attendance calls already name the sender by user (`captured_by`).
- **Consequence:** Nothing changes in the code today. The list of waiting items
  in the notification service (P108) carries no sender yet; it comes with the
  detailed list and with delegation (P110).
- **Where:** no manual step: the calls answer it; `erpnext_drive_integrations/custom_hr/API.md` ("Who a person is, in
  these calls"), work item P110. AI-assisted by Claude Code.

### A chat screen for browsers: Element Web, under its own name, from the Desk menu (P73)

- **Decision (owner, 28 November 2026):** chat gets a screen for browsers now, with a "Chat" entry in the Desk's
  menu. The phone app's chat continues separately. The screen is Element Web, unchanged, with our configuration.
  - It has a host name of its own (`chat-web`), not the chat server's, as its makers advise: uploaded files are
    served from the server's name.
  - It names only our server and switches off what would call an outside service.
  - The menu entry opens it in its own tab. The sign-in pages refuse to be shown inside another page, so it is
    not put into the Desk's frame. Signing out of the Desk does not sign out of it yet.
- **Adoption check (28 November 2026; GitHub repository and its Security Advisories):** element-hq/element-web,
  AGPL-3.0 (also offered under GPL-3.0 and a commercial licence). A release about every two weeks (v1.12.36 on
  24 November 2026). 5 advisories in the last 12 months (1 high, of 16 October 2026), each published with its fixed
  version; the newest fix is in 1.12.32, so none is open at 1.12.36. Verdict: adopt, pinned by version and digest,
  in the daily upstream watch (exposure: public).
- **Alternatives on record:** Cinny and FluffyChat (other Matrix web clients; not checked in detail); no browser
  screen at all (chat only in the phone app).
- **Where:** `integrations/chat/element-config.json`, `deployment/stacks/chat.compose.json`,
  `tools/prepare_ingress.py`, `erpnext_drive_integrations/www/place_holder.*`; register entry CHAT-7.
- **Where (SOP, guide):** `docs/guides/chat.md`; no manual step: set once at set-up (`cloud_chat_web_url`, guide part 2) (P162).

### The phone app is named "UNformat ERP" (P85, P50)

- **Decision:** the phone app's name is **UNformat ERP**, replacing "ERP Mobile". It is the default brand's app name
  (`branding/unformat/brand.json`, `mobile_app.name`), with the app ID `in.unformat.erp`, which test builds use
  from now on as well. A deployment that ships the app as its own product replaces both through its brand settings.
- **Why:** owner, 28 November 2026. The earlier rule (22 November) was one universal, neutral app name; since P85 our
  own brand is the public default and is replaceable, so the app carries the brand's name like the rest.
- **Not changed:** earlier entries of this log and of the work list keep "ERP Mobile", the name in use when they
  were written. The Expo app's tests keep their sample name: that app is being replaced by the native one, and
  three open pull requests touch those files. The native app's own texts are changed in its pull request (#114).
- **Where:** `branding/unformat/brand.json`, `docs/sop/` (five procedures), `mobile/BUILD-GUIDE.md`,
  `mobile/README.md`, `deployment/test-runtime.example.json`, `tests/test_test_oauth_clients.py`.

### Chat alerts: the gateway runs inside the chat stack, optional and private (P73)

- **Decision:**
  - The alert gateway (Sygnal v0.17.0) is a service of the chat stack. It starts only where an operator has
    placed Google's service-account key and asked for the `alerts` profile.
  - It has no port on the host and no public route. Synapse reaches it inside the stack's own network, which has
    a fixed range that Synapse is told it may call.
  - It is the only service on a second network of the stack, `outbound`, its way to Google. It is not on the
    workspace network, so a test site's block on outbound connections from that network stays whole.
  - The key lives in a root-only folder on the host. The one-time `configure` service copies it into the
    gateway's own volume and writes the gateway's configuration for one app ID.
  - The app asks for alerts that carry only the event's ID.
- **Why:**
  - Owner, 27 and 28 November 2026: alerts carry no content, and the Firebase project `unformat-erp` with the app
    `in.unformat.erp` exists.
  - A public gateway address would let anyone who learned a phone's address send it alerts; an address inside the
    stack cannot be reached from outside.
  - Without the key nothing is written and nothing starts, so a site without phone alerts is unaffected.
- **Where:** `integrations/chat/configure.py`, `deployment/stacks/chat.compose.json`, register CHAT-5, the chat README.
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/chat.md` (P162).

### Drive's Admin role and who joins a new space (recorded for P162)

- **Decision (owner, 28 November 2026):** the owner's own Drive account holds Drive's **Admin** role, not Space Admin
  ("I'll not sign into administration role for usual work anyway"). Only the owner is a member of a newly made
  shared space until the owner says who else joins it and with which right.
- **Why:** shared spaces show their files to every member, and nothing in code decides membership; the owner decides
  it, and the admin carries it out.
- Recorded on 1 December 2026 from the private handover of 28 November, where it was taken but not logged.
- **Where (SOP, guide):** `docs/sop/drive-spaces-and-access.md`, `docs/guides/drive-and-work-photos.md` (P162).

## 2026-11-27

### Chat rooms follow the sites, and the business system stores nothing about them (P73)

- **Decision:**
  - The bot keeps three kinds of room: one per enabled Field Site (every enabled member), one per supervisor's
    team at a site (the supervisor, the engineer assigned to them, the site's approvers), and a read-only Notices
    room per person.
  - A room is found by a fixed address made from the site's record name (and the supervisor's chat name), and its
    members are read from the chat server at every run. There is no room table in ERPNext.
  - Rooms are brought in step after every saved change of a Field Site or of a person's chat name, and once an
    hour for everything.
  - A person takes part only with a chat name on their User record; people without one are counted and left out.
    The chat name cannot be changed once set.
  - A failure of the chat server never stops a save; it is logged and tried again.
- **Why:** owner, 27 November 2026: rooms are made by the server side, people join and leave with their site
  assignment, and ERPNext is not to hold what another system already holds (modules stay separate and
  replaceable). A team is the supervisor's team because attendance is organised that way. Reading members from
  the chat server each time makes every run a repair, so a missed run or a manual change heals itself.
- **Where:** `erpnext_drive_integrations/chat_rooms/` (`rules.py`, `matrix.py`, `sync.py`, `hooks.py`),
  `tests/test_chat_rooms.py`, `integrations/chat/configure.py` (the bot also owns `#notices-…` addresses).
- **Replaced in part on 29 November 2026** by "No personal Notices room in chat; notices are in the Inbox": the bot makes no read-only Notices room per person. The site and team rooms stand.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/guides/chat.md` (P162).

### Chat: the business system acts through a bot that invites; nothing holds an admin token (P73)

- **Decision:** the business system has one chat identity, the bot `@erp`, with its own token. It creates the site
  and team rooms and each person's read-only Notices room, invites people, posts, and removes people whose
  assignment ended. Synapse accepts invitations from this server automatically, so people are in their rooms
  without a tap. There is no admin client and no admin user for this.
- **Why:** tried on the test site on 27 November 2026: the authentication service gives a client its own admin
  scope but not Synapse's, which needs an admin person's token. Inviting needs no such right, and one credential
  less with full power over every room is safer. With no federation, only people on this server can invite, so
  automatic acceptance cannot be used from outside. Synapse's own "server notices" need the admin interface too,
  so the Notices room is an ordinary room in which only the bot may write.
- **Where:** `integrations/chat/configure.py` (`bridge`, `auto_accept_invites`), register CHAT-4, the chat README.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/guides/chat.md` (P162).

### The chat stack: two settings files written by a one-time service; the server name is `chat.<domain>` (P73)

- **Decision:**
  - The server name is `chat.<domain>`, so addresses are `@name:chat.<domain>`. It can never be changed, so
    production starts on the domain people keep.
  - The stack is Synapse, the Matrix Authentication Service and one PostgreSQL each. A `configure` service runs
    once before them, in the Synapse image, and writes both configuration files from the stack's settings; it makes
    the authentication service's signing key the first time and keeps it afterwards.
  - Fixed in that script: sign-in only through the sign-in service, no federation at first, rooms not encrypted by
    default, and people cannot change the name or mail address the sign-in service gives.
  - The stack is opt-in (`chat` in the profile's `projects`) and needs two host names, `chat` and `chat-auth`.
- **Why:**
  - Owner, 27 November 2026: `chat.<domain>` over the bare domain, which would tie chat to the website serving two
    files for ever. The chat server stands on its own address, separate and replaceable.
  - Neither service reads secrets from environment variables, and the authentication service's image has no shell.
    The renderer only fills values into stack files, so a service that turns its environment into the two files
    keeps every secret where the other stacks keep theirs, with no new mechanism in the renderer.
  - The configuration is written as JSON, which both services read as YAML, so the script needs no YAML library
    and is tested offline.
- **Where:** `deployment/stacks/chat.compose.json`, `integrations/chat/configure.py`, `tools/prepare_ingress.py`
  (test routes), `tools/prepare_runtime.py` (the two host names), `tests/test_chat_stack.py`, register CHAT-1 to -3.
- **Where (SOP, guide):** `docs/guides/chat.md`; no manual step: set once at set-up (guide part 2); the server name can never change (P162).

### Raven leaves ERPNext; Matrix chat and a light mail client in the phone app, all now (P108, P73, P109)

- **3 December 2026:** WhatsApp is replaced by a company Telegram bot (P178; entry of that date).

- **Decision (owner, 27 November 2026), all started now and in parallel:**
  1. **Raven is removed from ERPNext.** System messages to people go through one notification service in our add-on,
     which picks the channel for each person and message: in the app, mail, or WhatsApp. SMS is used only where those
     don't reach. Outside the company: mail, forms (the Respond app and ERPNext web forms) and WhatsApp.
  2. **Matrix is the internal chat, built into the phone app.** The server is Synapse, with the Matrix Authentication
     Service signing in through authentik. The app uses Matrix's Rust SDK through its Kotlin bindings. Company rooms
     are unencrypted so the company can keep and search them.
  3. **A light JMAP mail client in the phone app**, read and reply first. It borrows the mail-server code of Ltt.rs
     (Apache-2.0); the screens are our own.
  4. **The app's sign-in** (Phase 1) is built so one passkey sign-in gives every token: ERPNext's, and the sign-in
     service's for mail and Matrix.

  This replaces three earlier decisions: "Chat, Mail and Drive stay separate apps" (22 November) for chat and mail;
  "incidents go to Raven threads"; and "Raven inside the company" (P22).
- **Why:**
  - The app holds each person's key in the phone's secure hardware, and Android cannot share it with another app. So
    chat and mail must be inside our app, whichever server they use.
  - Matrix over Raven: an open standard, independent of ERPNext's uptime, able to connect separate companies later,
    with a maintained Android library and calls. The costs are a new server (with monitoring, backups and a test
    copy), an ERPNext bot for document messages, and about three months of work.
  - Synapse because the Matrix Authentication Service supports only Synapse today. The lighter Tuwunel and
    continuwuity are on record as alternatives.
  - Production is not in real use, so no live chats need moving.
  - The owner chose parallel work over the agent's suggestion to build the app parts after attendance and approvals.
- **Kept:** the phone sign-in check (`portal/mobile.py`). It was written for Raven's app but signs in every phone app
  now, so its settings are renamed, not removed.
- **Adoption check (27 November 2026; GitHub and Codeberg repositories and GitHub Security Advisories):**
  - **Synapse** (element-hq/synapse): AGPL-3.0, a release every one to two weeks (v1.166.0 on 24 November 2026).
    13 advisories in the last 12 months (7 high), published in two batches with the fixed versions (1.152.1 and
    1.157.2); none open at 1.166.0. Verdict: adopt, pinned by version and digest, in the daily upstream watch.
  - **Matrix Authentication Service** (element-hq/matrix-authentication-service): AGPL-3.0, v1.30.0 on 24 November
    2026, no advisories in the last 12 months. Verdict: adopt.
  - **matrix-rust-sdk** (matrix-org/matrix-rust-sdk): Apache-2.0, v0.20.0 on 25 November 2026. 4 advisories in the
    last 12 months (1 high), all fixed by 0.19.0. Verdict: adopt at 0.20.0 or later.
  - **Sygnal**, the push gateway: the matrix-org repository is archived; it continues at element-hq/sygnal
    (AGPL-3.0, v0.17.0 of 5 November 2025, commits in November 2026, no advisories). Verdict: adopt from element-hq
    when the app's chat alerts are built.
  - **Ltt.rs** and its JMAP library (codeberg.org/iNPUTmice): Apache-2.0. Little upkeep: the library's last commit
    was April 2025, the app's last code change October 2025. Verdict: borrow the JMAP library code with caution and
    maintain our copy ourselves; do not depend on upstream fixes.
  - All stay `evaluating` in the open-source list until each is deployed or copied.
  - **Room on the test VM:** 8 GB memory with about 3.5 GB available, 3 CPUs, 120 GB disk free: enough for Synapse,
    its database and the authentication service on test. Production's room is checked before promotion.
- **Where:** P108, P73, P109, P50, P04.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/guides/chat.md`, `docs/guides/notifications-and-phone-alerts.md`, `docs/guides/mail.md` (P162).

### Removing Raven: the phone sign-in keeps working under a neutral name; uninstall before the new image (P108)

- **Decision:** Raven leaves the ERP build (the app list, the version lock, the daily watch), the portal's app
  frames, onboarding's app rules, the phone menu and the proxy (its discovery route and its preflight route). The
  phone sign-in check stays: its switch is now `cloud_native_mobile_enabled`, the old name
  `cloud_raven_mobile_enabled` is still read when the new one is absent, and the single-client setting
  `cloud_raven_mobile_client` approves nothing any more. The proxy file is `cloud-native-clients.yaml`
  (routers `cloud-native-token` and `cloud-native-bearer`, middleware `cloud-native-auth`).
- **Order on each site (it matters):** (1) with the **old** image still running, `bench --site <site> uninstall-app
  raven` after a database backup (this deletes Raven's messages and channels); (2) deploy the new image, built on a
  core without Raven; (3) set `cloud_native_mobile_enabled` in the site config and remove the two old keys;
  (4) install the renamed proxy file and remove the two old ones. An image without Raven's code on a site that
  still lists Raven as installed does not start.
- **Why:** owner, 27 November 2026 (see the decision on Matrix and the notification service). The sign-in check
  was written for Raven's phone app but signs in every phone app; reading the old switch name keeps a site working
  between the image and the config change.
- **Where:** no manual step: for users; the uninstall is a release step in the promotion plan (P108); guide `docs/guides/sign-in.md`. Also: `portal/mobile.py` (`enabled`, `clients`), `deployment/config/proxy/cloud-native-clients.yaml`,
  `tools/prepare_ingress.py`, `deployment/upstream-lock.json`, `deployment/stacks/erp.compose.json`,
  `tools/initialize_erp.py`, `portal/sso.py`, `public/session.js`, `www/place_holder.html`, `onboarding/access.py`,
  `tests/portal/test_mobile.py`, `tests/test_portal_deep_link.py`, the register (Raven section removed).
- **Where (SOP, guide):** `docs/sop/production-release.md`, `docs/guides/chat.md`; no manual step: a one-time release step (P162).

### Native app Phase 1 and sign-up: lock, offline window, photo cache, user name, verification codes, video (P50, P74, P82, P04, P106)

- **Decision:**
  - The app asks for the fingerprint again after **3 minutes** away (another app opened or the screen off).
  - Without a connection it still opens for **12 hours**, then it needs a connection.
  - **Photos offline:** the app keeps previews and the photos a person has opened, of their own sites only, in its
    encrypted store: at most 200 MB and 7 days. They are wiped at sign-out, when the key is lost, and for a site the
    person no longer belongs to.
  - **Sign-up:** full name (first name required, surname optional). The **user name is the full mail address**. The
    mail address is verified with a **6-digit code from our own mail server**, the mobile number with a **6-digit
    code over WhatsApp** (replaced 3 December 2026, P178; the new check is open). Each code expires after 10 minutes, allows 5 tries, and a new one can be asked after 60
    seconds.
  - **Incident videos:** clips of up to 60 seconds, compressed on the phone at 720p, **HEVC where the phone records
    it, otherwise H.264**.
- **Why:** owner, 27 November 2026.
  - 12 hours covers one site shift. Offline attendance must work for a whole shift without signal, and a switched-off
    person is refused at the next connection.
  - The mail address is already ERPNext's user ID, so one identity runs through every app.
  - Six digits suit a phone's number pad. The expiry and the try limit, not the alphabet, protect the code.
  - Our mail server sends codes for free, while Firebase only sends sign-in links by mail and charges for SMS.
    WhatsApp replaces SMS later as well.
  - HEVC is about 40% smaller than H.264. H.264 remains as the fallback, and a browser without HEVC offers the clip
    as a download.
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`, `docs/sop/how-we-use-the-system.md`; guide `docs/guides/sign-in.md`. Also: the native app (`mobile-native`, PR #114) for the lock, offline window and cache; P82 sign-up; P04
  (WhatsApp); P106 (video upload, to build).

### Face enrolment: also the worker's own supervisor or engineer; the agreement in English, other languages on choice (P95)

- **Decision:** besides HR, a Field Attendance Manager and the project manager of the worker's site, the worker's own
  supervisor (the responsible supervisor on their Field Worker Assignment) and the engineer assigned to that
  supervisor at that site may enrol a face and record a withdrawal. Another team's supervisor or engineer is refused.
  The face attendance agreement opens in English; the worker may choose to read a translation in the language of
  their choice, and the language they read is recorded with their consent (as before, every acceptance records the
  agreement version and language). If a translation and the English differ, the English version governs, and the
  agreement tells the worker so. By ticking "I agree" the worker also confirms that the person enrolling them
  explained the terms in a language they understand; the consent record names that person and the language.
- **Why:** owner, 27 November 2026, answering the native app's request on PR #114. Supervisors and engineers are the
  ones at the site with the team, so enrolment does not wait for HR or the project manager to visit. Limiting it to
  the worker's own team keeps it to people who know the worker; the consent record names who recorded it, and the
  project manager looks over new enrolments (SOP). English as the default with a free choice of translation keeps one
  reference text and still lets every worker read it in a language they understand.
- **Where:** `custom_hr/face_service.py` (`may_enrol`, `require_enroller`), `tests/test_custom_hr_face_enrolers.py`,
  `custom_hr/face_queue_integration_tests.py` (part 6), the module README, `docs/sop/field-face-enrolment-and-consent.md`,
  `docs/sop/face-attendance-agreement.md` (draft 2), `docs/sop/README.md`.
- **Where (SOP, guide):** `docs/sop/face-attendance-agreement.md`, `docs/guides/field-attendance.md` (who registers was replaced on 1 December 2026: the HR Exec) (P162).

### Face attendance has an off switch, and it is off unless the site turns it on (P95)

- **Decision:** every face function that takes in or uses a face (enrolment, identification, the capture queue's
  intake, its lists and its decisions) refuses unless the site config has `custom_hr_face` -> `enabled: true`. The
  check is the first line, so nothing is read or stored while off. Withdrawing consent, deleting face data when an
  employee leaves or is deleted, and the daily removal of rejected photographs never depend on it.
- **Why:** owner, 27 November 2026. The ERP ships as one image, so a release of main for other merged changes (P93,
  #77) also ships P95. Without face settings, matching and enrolment already refused, but the capture queue still took
  in photographs for manual review: a working face-photo intake on production before the legal opinion. An
  explicit switch, off by default, lets the code be released while nothing can use it.
- **Where:** `custom_hr/face_service.py` (`enabled`, `require_enabled`), `custom_hr/face_queue.py`,
  `custom_hr/face_queue_integration_tests.py`, `tests/test_custom_hr_face_switch.py`, the module README.
- **Where (SOP, guide):** no manual step: replaced on 1 December 2026, face is always on; `docs/guides/field-attendance.md` (P162).

### The boot check's alert mail may connect to the mail server's private address (P57)

- **Decision:** the alert sender's settings take an optional `address` (an IP address). The boot check then connects
  there instead of to `smtp_host`, and still verifies the server certificate for `smtp_host`; certificate checks are
  never switched off. Without `address` nothing changes.
- **Why:** owner, 27 November 2026. On the production server the mail server's public name resolves to the public
  address, where the submission port is closed; it answers only on the server's tailnet address, whose certificate
  carries the public name. The options were a line in the server's hosts file (a hand patch outside the
  repository that also changes the name for everything else on the server) or this setting; the owner chose the
  setting. The onboarding form mail already uses the same pattern (`address` in `test_form_smtp`).
- **Where:** `tools/host_check.py` (`verified_smtp`), `tools/render_host_checks.py`,
  `deployment/host-checks.example.json`, `docs/production-moves.md`, `tests/test_host_checks.py`.
- **Where (SOP, guide):** `docs/sop/mail-sender-accounts.md`, `docs/sop/host-checks-install.md`, `docs/guides/admin-alerts.md`, `docs/guides/mail.md` (P162).

*Where:* `docs/sop/host-checks-install.md`, `docs/guides/operations-monitoring-and-alerts.md`

### Moving the existing mailboxes from the old provider: mail only, as personal mailboxes (P19, recorded for P162)

- **Decision (owner, 27 November 2026):**
  - the move covers **mail only**; contacts and calendars stay out of scope;
  - the three existing mailboxes move as **personal mailboxes**, one of them even though it has not been used for
    over a year;
  - the domain's DNS stays with its current provider for the move; the registrar transfer is a later, separate step,
    done before any cancellation of the old service;
  - the move is **paused** until the app's sign-up and enrolment are ready, so people can be enrolled and use mail
    straight away.
- **Why:** the old provider holds about 11 GB of mail that must not be lost; keeping its DNS during the move keeps the
  way back open.
- **Note:** on 26 November 2026 the owner said mailboxes are shared in the present setup. Both kinds now exist:
  shared mailboxes for roles and offices, and these personal ones. The question of how the leaver steps treat a
  personal mailbox is in P162's list for the owner.
- Recorded on 1 December 2026 from the work item (P19), where it was taken but not logged.
- **Where (SOP, guide):** `docs/sop/mail-domain-cutover.md`, `docs/sop/mailboxes-and-membership.md`,
  `docs/guides/mail.md` (P162).

## 2026-11-26

### Unformat is the default brand, public and replaceable (P85)

- **Decision:** our own brand, Unformat (the "UN / format" logo, favicons, name and colours), is published in
  `branding/unformat/` and is the default look: the ERP's logo and favicons and the front page's title and name.
  A deployment replaces it through its private profile (`company_logo`, `company_favicon_dir`, `website_title`,
  `website_name`), as before. The copyright notice reads "Copyright © 2026 unformat.in"; the name and logo are
  trademarks of unformat.in, free to use to run, test and show the software, replaced by anyone shipping it as
  their own product. The mobile app's name, app ID and icons follow in a later step with the app's maintainers.
- **Why:** the owner aims to keep about 95% of the work public; our brand is part of it, and users always keep the
  choice of replacing it. Clients' brands stay private (P84). Deployments that supply their own branding, such as
  production and the test site, see no change.
- **Where:** `branding/`, `erpnext_drive_integrations/public/company-*`, `tools/prepare_runtime.py`, `README.md`,
  `LICENSES.md`, `tests/test_branding.py`.

*Where:* `docs/sop/replace-branding.md`, `docs/guides/operations-branding-and-client-identity.md`

### After a reboot every container that ran before must run again; the admin is mailed (P57)

- **Decision:** the boot check compares the running containers with the list the five-minute watch saved before
  the reboot. A container with restart policy `always` or `unless-stopped` that is not running a minute after
  Docker started is started once; anything still down fails the check. When the check repaired or failed
  something it mails the admin through a dedicated alert sender, independent of Prometheus. The monitoring stack
  uses `restart: always`; exporter-only hosts remove the central containers instead of keeping them stopped.
- **Why:** owner, 26 November 2026. After a production reboot Prometheus stayed down for 26 minutes (exit 0,
  `unless-stopped`) and nobody knew, because no alert leaves a server yet. A reboot of the test VM did not
  reproduce it: a fast-stopping copy of Prometheus with the same policy came back. So the exact cause is still
  open, and the fix does not depend on it. Starting a missing container once is the same pattern the check
  already uses for the editor bridge; the cost is that a container stopped on purpose in the few minutes before a
  reboot is started again (the list is at most five minutes old, and the start is reported).
- **Where:** `tools/host_check.py`, `tools/render_host_checks.py`, `deployment/host-checks.example.json`,
  `integrations/monitoring/observability/compose.yml` and README, `docs/production-moves.md`,
  `tests/test_host_checks.py`.
- **Where (SOP, guide):** `docs/sop/planned-reboot.md`, `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/planned-reboot.md`, `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/operations-build-and-deploy.md`, `docs/guides/operations-monitoring-and-alerts.md`

### The ERP web server clears two forwarded headers now; trusted forwarding waits for the frappe_docker bump (P98)

- **Decision:** our ERP web server template clears `X-Forwarded-SSL` and `X-Forwarded-Protocol` before requests go
  to the backend and to realtime, as upstream does. Upstream's switch for trusting `X-Forwarded-Proto`
  (`TRUST_UPSTREAM_FORWARDED_PROTO`) is taken at the next frappe_docker bump, set to "on"; until then our existing
  map, which behaves like "on", stays.
- **Why:** a browser's copy of those two headers reached Gunicorn, which trusts the frontend and reads them, so the
  backend could see two protocol indications. The switch needs upstream's newer nginx entrypoint: with our pinned
  image the variable would stay unfilled and every request would look like plain http, which can break sign-in
  redirects. Our current behaviour is safe because the public proxy replaces forwarded headers from outside, the
  frontend is published only on the server's loopback address, and Gunicorn trusts only the frontend (owner,
  26 November 2026: the recommended options).
- **Where:** `deployment/erp/frappe.conf.template`, register entry BUILD-2, `tests/test_realtime_origin.py`.

*Where:* `docs/sop/upgrade-checklist.md`, `docs/guides/operations-build-and-deploy.md` (no manual step today; the switch is taken at the frappe_docker bump through register entry BUILD-2)

### The drift check compares mounted runtime files, and runs its own code from main (P99)

- **Decision:** the drift check also compares every read-only runtime file the containers mount from the
  repository. A mount counts as equal to main when its bytes equal main's file, or when it matches the record
  written at deployment and its source has not changed on main since; it is behind when its source changed, and
  changed by hand when it differs from its record (both drift); with no record it is listed as not compared,
  without failing the run. Records are written by every full render and by a `record` command after a one-file
  promotion. The nightly run first moves its own checkout to `main`.
- **Why:** after P97 the ERP web server template on production equalled main, yet the check reported it as behind
  because it reads only the image tag; a file changed by hand on a server was never noticed at all. The check's
  own code on production was still from 24 November, so improvements to it never ran. Existing production files
  have no record and are listed as not compared until their next release (owner, 26 November 2026: the
  recommended options).
- **Where:** `tools/drift_check.py`, `tools/runtime_mounts.py` (shared with `tools/prepare_runtime.py`),
  `deployment/drift-check.service.example`, `deployment/README.md`, `docs/sop/production-release.md`,
  `tests/test_drift_mounts.py`.

*Where:* `docs/sop/production-release.md`, `docs/guides/operations-release-and-promotion.md`

### The Android app is rebuilt natively; Phase 0 lays the foundation (P50)

- **Decision:** the Android app is rebuilt in Kotlin with Jetpack Compose in `mobile-native/`, beside the Expo app,
  which stays the app in use until the native one does everything it does and passes the same checks; the iPhone
  app follows after Android. The rules live in a pure Kotlin module without Android, so they can be shared with an
  iPhone app later without choosing a cross-platform framework now. Built in from the first day: a data-flow
  tracker (one tracking number per action, a mark at each of eight points, a read-back comparison after every
  save), building blocks that cannot show an action word without an action, no backup or screenshot of app data,
  one command that runs every check, and a pinned checksum for every library.
- **Why:** developer's decision with the owner's agreement, 26 November 2026 (confirmed by the owner on 27 November), after the P82 trial showed the
  sign-in key, the fingerprint lock and the computer sign-in must be native code anyway. Testing the Expo app
  showed taps that led nowhere and failures without a reason; the tracker and the building blocks make those two
  faults visible or impossible. Crash reports will use Google's free service (developer's choice, not added yet).
- **Dependency review:** on 26 November 2026, Kotlin 2.2.10, the Android Gradle plugin 9.2.1, Compose BOM
  2026.09.00 (UI, Material 3, adaptive navigation suite), AndroidX Activity 1.12.4 and Biometric 1.1.0
  (Apache-2.0) and JUnit 4.13.2 (EPL-1.0, tests) were checked in OSV: none open (the two Kotlin standard-library
  entries were fixed before 1.6; JUnit's was fixed in 4.13.1). detekt is not added yet: its stable release does not
  support this Kotlin version; Android lint runs with warnings as errors meanwhile. Added for the screen tests
  (tests only, not in the app): Robolectric 4.18 (MIT, active, released 13 November 2026) and Compose's UI test
  library; OSV, 26 November 2026: none open.
- **Checked in CI (owner's go after review, 27 November 2026; P100):** `gradle checkAll` runs in the `native-app`
  job of `.github/workflows/check.yml` on every push and pull request, so the app's tests, lint and checksum check
  no longer run only on the developer's computer. Gradle is downloaded at 9.9.2 and checked against its published
  SHA-256. GitHub Security Advisories for Gradle, checked 27 November 2026: one critical (GHSA-3cfg-jpcr-gfp3) and
  seven high (GHSA-7f7r-77ff-fr6f, GHSA-99wf-vhq9-wm2x, GHSA-4mf6-7pm2-6wm8, GHSA-35pj-rg5r-8rpv, GHSA-gqrr-4j89-5267,
  GHSA-pcp8-98xm-c6pr, GHSA-j5m7-59rp-24f5) affect versions before 9.9.2 (released 19 November 2026), which fixes them all; the README now asks for 9.9.2 or newer.
  The checksum list gains the Linux and Mac copies of the Android build tool aapt2 (from Google Maven; the Windows
  copy matched the existing entry), which a list made on Windows lacks.
- **Review fixes (27 November 2026):** the calling layer treats a redirect as signed out (the sign-in service in
  front sends an expired session to its login page), shows the server's refusal sentence only when it is readable
  text (no error dump, code or page; the original stays in the test-build detail), and no longer crashes when
  sign-out clears the tracker while a save waits.
- **Where:** `mobile-native/` (README), `tests/test_mobile_native.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** no manual step: how the app is built; `docs/guides/phone-app.md` (P162).

### One build loop for every screen of the mobile app (P100)

- **Decision:** every screen of ERP Mobile goes through one loop: a tap and state list (loading, empty, offline,
  refused, error); a mock-up approved before code; tests for the rules first; screen tests in every state at phone
  and tablet size; automatic checks (build, tests, code scanner, dependency advisories, secret scan); own review
  against a checklist; a second review in a fresh session, by a different AI model for sign-in, security, payments
  and personal data; a tap-through on a real phone; a small pull request saying what was and was not tested; the
  maintainers test on the test site; the owner merges. A fault found late returns to the start with a new test.
  The project rules are added to it: a P item first, advisories and the open-source list for new packages, the
  promotion plan, SOP and register updates in the same pull request. The review by a different model is kept to
  sensitive screens only (owner, 26 November 2026); P100 is ranked in tier 1.
- **Why:** the developers' own loop (26 November 2026) was stricter than the guide: it covers every state of a
  screen, real phones and an independent review, and stops a fixed fault from returning. CI did not check the app
  at all, so the automatic checks become their own item (P100) and are run by hand until then.
- **Where:** `mobile/BUILD-GUIDE.md` sections 3 and 10; P100 in the work list.
- **Where (SOP, guide):** no manual step: the developers' build loop in `mobile/BUILD-GUIDE.md`; `docs/guides/phone-app.md` (P162).

### A project manager's own online check-in needs no approval; attendance photos served after our own check (25 November 2026)

- **Decision:** when an Approver member of a site checks in themselves at that site, online and without a clash with
  HR attendance made elsewhere, the entry becomes HR attendance at once (remark "Own check-in of the site approver:
  no approval required"). Offline check-ins and clashes still go to another approver or a Field Attendance Manager,
  and team entries the approver records still need another approver. A new read-only call `entry_photo(name)`
  returns an entry's photograph to anyone the existing `entry` call allows, and only the private file attached to
  that entry.
- **Why:** owner, 25 November 2026: a project manager should not wait for someone else to approve their own day.
  The photo problem: `/private/files` applies ERPNext's user permissions on Employee, so a project manager could not
  open another employee's attendance photograph; answering from our own site rules keeps those permissions as they
  are.
- **Where:** `custom_hr/domain.py` (`skips_approval`), `service.py` (`approve_without_review`, `self_capture`),
  `api.py` (`entry_photo`), the custom_hr README, `tests/test_custom_hr.py`. Public PR #77, tested on the test site on
  25 November 2026 at `2a9f149` (12 of 12 live checks). Decision entry added by the owner's agent at merge.
- **Where (SOP, guide):** `docs/sop/own-check-in.md`, `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md` (P162).

### Design decisions about use are written into the SOPs in the same change (P96)

- **Decision:** a decision that says how people will use the system goes into the SOPs when it is taken, without
  being asked for: the picture by role in `docs/sop/how-we-use-the-system.md`, the steps in the procedure concerned.
- **Why:** owner, 26 November 2026: our decisions already contain how we plan to use the app; if that stays in the
  decision log and the work list, the people who use the system never read it.
- **Where:** `docs/sop/README.md` (rule), `docs/sop/how-we-use-the-system.md`.

*Where:* `docs/sop/README.md`, `docs/sop/how-we-use-the-system.md`, `docs/guides/operations-work-list-and-records.md`

### Face capture queue: recorded in the supervisor's name, decided by another approver (P95)

- **Decision:** a team photograph sent without choosing the worker is validated once on arrival (place, time,
  photograph) and kept privately in a queue. A confident face match is recorded and submitted at once in the
  capturing supervisor's name, through the same capture rules as before, and then needs the usual approval.
  Everything else waits for the site's approvers, who pick the worker or reject with a reason. An approver cannot
  decide their own capture or record themselves, and the chosen worker must be on the capturing supervisor's team.
  The queue's copy of the photograph is deleted when the capture is recorded; a rejected capture keeps it for 30
  days (confirmed by the owner the same day).
- **Why:** owner, 26 November 2026: the supervisor only takes photographs, also without connection; the project
  manager clears what the server cannot settle. Validating on arrival keeps the one-day limit for offline captures
  meaningful even when the project manager decides later. Recording through the existing capture and submit
  functions, with an explicit actor that no request can set, keeps one set of attendance rules.
- **Where:** `custom_hr/face_queue.py`, `face_queue_rules.py`, the Field Face Capture DocType, `service.capture`
  and `service.submit_entry` (`actor`, `evidence`), `api.py`, the field team page, `tests/test_custom_hr_face_queue.py`.
- **Where (SOP, guide):** `docs/sop/attendance-approval.md`, `docs/sop/team-capture.md`, `docs/guides/field-attendance.md` (choosing a worker by name was replaced on 1 December 2026) (P162).

### Face engine: OpenCV Zoo's YuNet and SFace in the ERP image, pinned by commit and checksum (P95)

- **Superseded on 29 November 2026:** AuraFace replaces SFace; YuNet stays (see "Face engine: AuraFace replaces
  SFace" above).
- **Decision:** the face engine uses YuNet (detection) and SFace fp32 (128 numbers per face) from OpenCV Zoo at
  commit `48b10fa`, fetched into the ERP add-on image with a SHA-256 check per file, and run by the OpenCV already
  in the image (5.0.0.93, pinned). It is switched on per site in site config. A photograph must hold exactly one
  clear face. The daily watch follows the model pin.
- **Why:** owner, 26 November 2026: build on SFace now (adoption check above: Apache-2.0 code and weights, MIT for
  YuNet, no open advisories for OpenCV 5.0.0.93 or numpy 2.5.4, OSV). The engine test on OpenCV's sample photos
  separated the same face (0.93 to 0.97 when mirrored, smaller or darker) from a different person (0.18) at the
  0.363 threshold. Detection confidence is 0.8, not the 0.9 of the samples, because 0.9 refused a smaller copy of a
  clear face; field photos will vary more.
- **Still before production:** the legal opinion and the SFace training-data question (P95); tuning on real
  photos in the trial.
- **Where:** `custom_hr/face_sface.py`, `deployment/face-models.json`, `tools/fetch_face_models.py`,
  `deployment/erp/Dockerfile.addon`, register BUILD-11, `tests/test_custom_hr_face_engine.py`.
- **Where (SOP, guide):** no manual step: replaced on 29 November 2026 by AuraFace; `docs/guides/field-attendance.md` (P162).

### Recovery only after the project manager checks the phone in person; leavers' files stay; 30 days for rejected captures

- **Decision (owner, 26 November 2026):**
  - **Lost passkey or replacement phone:** the project manager verifies the person's phone in person and confirms
    the request in their own app (P82); until the app does this, they confirm it to the admin themselves. Nothing
    is re-issued on a message, mail or call.
  - **Leavers:** their personal business files stay in place and are not deleted. Mailboxes are shared in the
    present setup, so there is no personal mailbox to close or redirect; the person is removed from the shared ones.
  - **Rejected face captures** keep their photograph for 30 days, then only the record and the reason remain (P95).
- **Why:** recovery is the easiest way around a strong sign-in, so it gets the same in-person check as onboarding.
  Files a person made for the business belong to the business. Thirty days is long enough to answer a dispute
  about a rejected capture and short enough not to keep faces without a purpose.
- **Where:** SOP `docs/sop/invite-a-user.md`, `docs/sop/onboarding-identity-and-biometrics.md`, `docs/sop/leaver-offboarding.md`, `docs/sop/attendance-approval.md`; guide `docs/guides/invite-and-onboard.md`, `docs/guides/leavers.md`. Also: `docs/sop/invite-a-user.md`, `onboarding-identity-and-biometrics.md`, `leaver-offboarding.md`,
  `attendance-approval.md`; P82, P86, P95 and P96 in the P list; `custom_hr/face_queue_rules.py` (30 days).

### Trial app for passkeys held by the mobile app (P82, first step)

- **Decision:** Before anything is built into the mobile app, a small throw-away Kotlin test app answers the
  open questions of P82 on real phones: whether a computer's QR sign-in accepts a third-party passkey service's
  keys, what works on Android 9 to 13, and whether the fingerprint lock (strong biometrics only, no PIN, key
  destroyed when a fingerprint or face is added) holds on the phone brands in use. The app reads back what the
  phone really did and refuses a key that is weaker than asked. It is never shipped.
- **Why:** The whole P82 design rests on these three points and none is documented by Google or the phone
  makers; a trial costs days, a wrong assumption costs the design.
- **Dependency review:** On 26 November 2026, `androidx.credentials` 1.6.0 and `androidx.biometric` 1.1.0
  (Apache-2.0, Google, both the latest stable releases) and JUnit 4.13.2 (EPL-1.0, tests only) were checked in
  OSV: none open for the two AndroidX libraries; JUnit's GHSA-269g-pwp5-87pp is fixed since 4.13.1. Built with
  the Android Gradle plugin 9.2.1 and its built-in Kotlin. Library checksums are not pinned in the trial.
  For the own QR route (owner's go, 26 November): OkHttp 4.12.0 (Apache-2.0, Square) and Google's
  `play-services-code-scanner` 16.1.0, both checked in OSV on 26 November 2026: none open. The route's reference
  is the hybrid authenticator in microG GmsCore (Apache-2.0, active); no file was copied.
- **Where:** no manual step: a throw-away trial, never shipped; guide `docs/guides/sign-in.md`. Also: `mobile/trials/passkey-android/` (its README lists the trial-only shortcuts). AI-assisted by Claude Code.

### Correction: removing a fingerprint does not destroy an ERP Mobile key (P82)

- **Correction:** P82 said that adding **or removing** a fingerprint or face destroys the key. The P82 trial (PR #98,
  two phones) found that Android destroys it only when one is **added**; removing one leaves the key working. The
  record now says so (owner's yes, 26 November 2026). This changes nothing in the design: the onboarding check
  that only the person's own fingerprints are enrolled (P96) still covers the fingerprints that were there before.
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`; guide `docs/guides/invite-and-onboard.md`.

### Sign-ins from unusual places alert the admin (P82)

- **Decision:** the sign-in server learns each person's usual IP addresses, networks and approximate locations
  (city and country from the IP address, not GPS). A sign-in from somewhere unusual, or two sign-ins too far apart
  for the time between them, alerts the admin on the Desk widget and/or by mail. It alerts and does not block at
  first. The admin can mark office and site networks as usual for everyone.
- **Why:** owner, 26 November 2026: a stolen or shared sign-in usually shows up as a new place. authentik already
  records address and location with each sign-in event, and has a free GeoIP policy and notification rules, so no
  paid feature is needed (to verify on test). Sign-in locations of employees are personal data: they go in the
  staff notice, are kept for 90 days (then only the learned usual places remain; owner), and only the sign-in admin
  sees them.
- **Where:** SOP `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/device-and-session-review.md`; guide `docs/guides/sign-in.md`. Also: P82 in the P list (also P53, P72); not built.

### Face attendance, first part: templates encrypted on the server, readable by no role, deleted for good (P95)

- **Decision:** a worker's face is kept only as encrypted templates (site encryption key) in **Field Face
  Enrolment**, one record per worker, in a field no role can read and with no version history; photographs taken
  for enrolment are not stored. Consent is a separate **Biometric Consent** record that stays as evidence.
  Identification compares one photograph only with the workers the requesting supervisor may record on that site
  and shift, and decides alone only above a threshold with a clear margin over the next worker. Templates are
  deleted permanently on withdrawal, when a worker leaves, or when the employee record is deleted. The face model
  is a separate slot that stays off until a model passes the adoption check.
- **Why:** owner, 26 November 2026: faces of field workers live on our server, not on supervisors' phones, and the
  owner asked to build now without waiting for the lawyer's opinion. Keeping templates out of every role's view,
  out of version history and out of Deleted Documents limits who and what can ever copy them; the margin rule
  keeps look-alikes for a person to decide.
- **Where:** `erpnext_drive_integrations/custom_hr/face.py`, `face_service.py`, `face_engine.py`, the two DocTypes,
  `api.py` (`face_enrol`, `face_identify`, `face_withdraw`), `tests/test_custom_hr_face.py`, the module README.
- **Where (SOP, guide):** no manual step: the server keeps the templates; `docs/guides/field-attendance.md` (P162).

### One list of the open-source projects we use, credited and tracked in step (P35)

- **Decision:** every open-source project we use, borrow code from or evaluate is in `docs/open-source.json` with
  its repository, licence, where we use it and how we track it. The README acknowledgements and
  `docs/open-source.md` are generated from it, and a test fails when a component the upstream watch follows, or an
  upstream named in `modules.json`, is missing from the list (or the other way round). Projects under evaluation
  are listed but not credited as used; they are credited and tracked in the pull request that adopts them.
- **Why:** owner, 26 November 2026: we rely on many open-source projects (microG is being evaluated now) and must
  credit them and follow their repositories. The README thanks had fallen behind the daily watch (the monitoring
  stack, backup tools, CoreDNS, frappe_docker, the hosts' software), because the two lists were kept apart. The
  first list also found that ownCloud Web's repository was archived on 23 November 2026 and that ocis-konnectd has
  been archived since 2020.
- **Where:** `docs/open-source.json`, `tools/open_source.py`, `tests/test_open_source.py`, `README.md`, `AGENTS.md`.

*Where:* `docs/sop/security-advisories-and-adoption.md`, `docs/guides/operations-upstream-changes-and-posts.md`

### Every upstream post is listed and checked for replies until we stop using that project (P35)

- **Decision:** our bug reports, feature requests, comments and workarounds on other projects are listed in
  `docs/upstream-posts.json` with a log of every check and follow-up. `tools/upstream_posts.py check` (read-only)
  reports replies, state changes and threads the account posted on that the list lacks; it runs at every session
  start and inside the daily upstream watch. A post stops being watched only when we no longer use the project, with
  the reason. Private reports stay in the private companion.
- **Why:** owner, 26 November 2026: a post is only useful if someone reads the answer; a maintainer replied to our
  Collabora findings two days before anyone noticed, and a Coolify bug we reported was fixed the same day. The rule
  is in the working agreements for every project.
- **Where:** `tools/upstream_posts.py`, `docs/upstream-posts.json` and `.md`, `tools/upstream_watch.py`,
  `AGENTS.md`, `tests/test_upstream_posts.py`.

*Where:* `docs/sop/upstream-posts.md`, `docs/guides/operations-upstream-changes-and-posts.md`

### Computer sign-in by QR runs through our own app on every phone, keeping the Bluetooth check (P82)

- **Decision:** ERP Mobile carries out the standard QR-and-Bluetooth computer sign-in (FIDO hybrid) itself, on
  every Android version, instead of relying on Android 14's passkey-provider service. The Bluetooth nearness check
  and the browser's origin check stay; an approval-only QR without them stays refused (25 November).
- **Why:** owner, 26 November 2026: staff with phones below Android 14 must be able to sign in on a computer too.
  The alternatives were app-only use on older phones, or counting the affected staff first. One route on every phone
  also means one way to test and support. Cost: about 4 to 6 weeks plus the review.
- **Where:** SOP `docs/sop/device-and-session-review.md`; guide `docs/guides/sign-in.md`. Also: P82 in the P list; the Android trial verifies the tunnel service, Bluetooth on our phone brands and
  attestation through this route.
- **Temporary (owner, same day):** few phones below Android 14 remain, and in about a year there will probably be
  none. The app reports each phone's Android version, the admin sees how many active phones are below 14, and when
  none are left the route is retired, after which phones use Android's own provider route. The add-on is kept
  separate and removable so that retiring it is a switch.
- **Relay (owner, same day):** our route uses the public relay the standard names, run by Google, for the trial and
  for real sign-ins until the add-on is retired; no relay of our own is built. The relay sees only encrypted data.
  Accepted: no agreement with Google, which can change or stop the service (fallback: our own relay, or app-only use
  on older phones). Before any real sign-in, the route's encryption code is reviewed by an AI agent in the role of
  a senior security analyst, not by an outside expert (owner, same day): **Codex** (OpenAI), a different model from
  the Claude agent that wrote it. Accepted: no independent human review. The review is done in a separate session
  from the code and the standard, with the standard's test cases and live checks against Chrome, well-reviewed
  libraries for the encryption, and a written report with the owner's acceptance. Codex works under the working
  agreements, with no production keys or secrets. Planned for the week of 30 November 2026; P82 stays open for it.

### Office computers are bound by company certificates, not authentik's paid stage (P82)

- **Decision:** each office computer gets a certificate from our own certificate authority (smallstep step-ca); the
  proxy requires it on the host names computers use and passes it on; a free authentik expression policy checks it
  against an allow-list the admin manages (list and remove computers). The phone app's host names stay without it.
- **Why:** owner, 26 November 2026: only free tools. authentik's client-certificate stage is Enterprise and its
  Endpoint Devices is a preview; the alternatives checked either bind only the network path (Headscale, kept as a
  later complement), rely on self-reported passkey types (Windows Hello), or need paid editions (Pomerium device
  approval, Teleport, NetBird). Certificates bind every request to a key that cannot be copied off a Windows PC.
- **Where:** SOP `docs/sop/office-computer-certificates.md`, `docs/sop/device-and-session-review.md`; guide `docs/guides/sign-in.md`. Also: P82 in the P list; to build and verify on test first.

### Unused-key grace days are set per group by the admin; leavers are removed from the Frappe HR exit (P82, P95)

- **Decision:** the admin sets how many unused days each authentik group allows before the sign-in server removes a
  key (7 when not set), including the Apple exception group. The exit procedure in Frappe HR (separation, status
  Left) triggers removal of the person's keys, devices and sessions and purges their data in the app; face templates
  are deleted with it.
- **Why:** owner, 26 November 2026: one fixed period does not suit every group; leaving must close every way in
  without depending on someone remembering each app.
- **Where:** SOP `docs/sop/device-and-session-review.md`, `docs/sop/leaver-offboarding.md`; guide `docs/guides/leavers.md`, `docs/guides/sign-in.md`. Also: P82 and P95 in the P list; SOP A14 (`docs/sop/README.md`).

### Face model: build on SFace now; the legal opinion and the training-data question are settled before production (P95)

- **Superseded on 29 November 2026:** AuraFace replaces SFace (see "Face engine: AuraFace replaces SFace" above).
- **Decision:** the face engine uses OpenCV Zoo's SFace (fp32) with the YuNet detector, run by OpenCV on the server.
  The unanswered question of which dataset trained the published SFace weights was added to the existing upstream
  issue (opencv/opencv_zoo#313). The residual risk, and the lawyer's opinion, are settled before the app is
  connected to production; development and tests go ahead.
- **Why:** owner, 26 November 2026. SFace's code and weights are Apache-2.0 (rare among face models; InsightFace's
  free models are non-commercial only), but its training data is not documented.
- **Where:** P95 in the P list; `custom_hr/face_engine.py`.
- **Where (SOP, guide):** no manual step: replaced on 29 November 2026; `docs/guides/field-attendance.md` (P162).

### The admin receives the alerts, and sees alerts and exceptions in a Desk widget (P72, P53)

- **Decision:** monitoring, backup and sign-in exception alerts go to the admin. The person with authentik admin
  rights also gets a Desk widget listing them, each linked to where it is handled (scope added to the parked P53).
- **Why:** owner, 26 November 2026: alerts nobody watches are no alerts; the admin is the one who acts on them.
- **Where:** P72 and P53 in the P list; SOP F5.
- **Replaced:** the widget by an Alerts entry on the Desk (26 November 2026, "One alert inbox for the admin"), and that entry on 29 November 2026 by the Inbox ("One Inbox is the home of the Desk and the phone"). The admin still receives the alerts.
- **Where (SOP, guide):** `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/operations-monitoring-and-alerts.md`

### ERP Mobile keys not used for 7 days are removed by the sign-in server (P82)

- **Decision:** the sign-in server removes a person's ERP Mobile passkey when it has not been used for 7 days; the
  person onboards again (project manager, then admin). The app reports the removal and deletes its own copy.
- **Why:** owner, 26 November 2026: a safety net for phones that are lost, left in a drawer or passed on without
  anyone reporting it. It runs on the server because the server knows each key's last use and a switched-off phone
  cannot act. Accepted cost: anyone away for more than 7 days onboards again; the period can be lengthened (14 or 30
  days) if that is too frequent.
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`, `docs/sop/device-and-session-review.md`; guide `docs/guides/sign-in.md`. Also: P82 in the P list (`docs/p-list/signin.md`); the onboarding SOP (`docs/sop/`); not built yet.

### Onboarding through the project manager and the admin; strong biometrics only; 5 misses erase the key (P82)

- **Decision:** a person requests access in ERP Mobile (mail address, mobile number, a face photo for the identity
  check only, not kept). The project manager approves their identity in person, then the admin approves in
  authentik; the app creates the key in the phone's secure hardware and authentik stores only its public half.
  The key unlocks only with Android's strong (Class 3) biometrics, so weak camera face unlock is never offered and
  a phone without a strong sensor is refused. The app counts misses in a row (reset after a successful sign-in,
  tries left shown, growing waits) and erases the key after 5; the person then onboards again through both
  approvals. The person confirms at onboarding that only their own fingerprints and face are enrolled. Phones on
  Android 9 to 13 stay supported: the trial tests whether the app can run the computer QR sign-in itself there.
- **Why:** owner, 26 November 2026: identity must be checked by someone who knows the person, and the key accepts
  every fingerprint on the phone, so that is a manual check. Counting only misses in a row avoids erasing keys for
  wet or dusty fingers on site. Forcing Face ID would not close the Apple exception's gap (synced passkeys unlock
  with the other person's own Face ID), so the fix there is the Apple version of the app.
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`; guide `docs/guides/invite-and-onboard.md`. Also: P82 in the P list (`docs/p-list/signin.md`); app code to follow in `mobile/`.

### Self check-in uses the biometric and the location fence, no selfie (P82; amends the 22 November decision)

- **Decision:** employees with the app check in with the fingerprint (or strong face unlock) at each check-in plus
  the site's location fence and the server's time; the selfie is dropped. Approval by the site's approvers is
  unchanged.
- **Why:** owner, 26 November 2026: the biometric already proves who is holding the phone at that moment, so a
  selfie adds face data without adding proof. The location check is our own server code and costs nothing.
- **Where:** P82 in the P list; `custom_hr` and `mobile/` when built.
- **Where (SOP, guide):** `docs/sop/own-check-in.md`, `docs/guides/field-attendance.md` (waits for P82) (P162).

### Field team attendance by face: liveness on the phone, matching on the server (P95)

- **Decision:** HR enrols field workers with one good phone (several angles, checked against their ID); the server
  keeps encrypted face templates, never the supervisor's phone. The supervisor photographs each worker without
  selecting them first; the phone checks liveness offline (MediaPipe head turn and blink, a photo and screen
  check), the server matches against that site's roster (SFace; since 29 November 2026 AuraFace against the
  project's deployed workers, with a live-face check on the server too). Uncertain matches are picked by the supervisor
  when online; offline captures are queued and the project manager clears what the server cannot match. Consent
  is a separate agreement at onboarding, with a path without a face for those who refuse. A lawyer's opinion
  under India's DPDP Act is obtained before launch; development goes ahead meanwhile with synthetic or consenting
  test data only.
- **Why:** owner, 26 November 2026: field workers often have no phone of their own, and the supervisor should only
  have to take photos. Keeping faces off the supervisor's phone limits what a lost phone exposes; matching against
  one site's roster is more accurate than against the whole company. InsightFace's free models are for
  non-commercial use only, so they are not used; the licences of the chosen tools are checked before adoption.
- **Where:** P95 in the P list (`docs/p-list/erp.md`).
- **Where (SOP, guide):** `docs/sop/team-capture.md`, `docs/guides/field-attendance.md` (P162).

### Standard operating procedures are written alongside the build (P96)

- **Decision:** every step that needs a person to act or check gets a written SOP in `docs/sop/` (by role, not by
  name; client specifics stay private), and every change that adds or alters a manual step updates its SOP in the
  same pull request. The first task is a study of the decisions, the P list and the runbooks for such steps.
- **Why:** owner, 26 November 2026: designs like P82 and P95 rely on people doing checks no code enforces (removing
  a family member's fingerprint, bulk onboarding a field team); without written procedures they are done
  differently by each person or forgotten. The rule also applies to all the owner's projects (working agreements).
- **Where:** SOP `docs/sop/README.md`; guide `docs/guides/invite-and-onboard.md`, `docs/guides/operations-work-list-and-records.md`. Also: P96 in the P list (`docs/p-list/general.md`); `docs/sop/` once the first SOP is written.

*Where:* `docs/sop/README.md`, `docs/guides/operations-work-list-and-records.md`

### Keep logs and images across releases: archive container logs, no forced image cleanup (P59)

- **Decision:** before any stack is recreated, `tools/archive_container_logs.py` saves every container's logs on the
  host (root-only, compressed, 30 days); the promotion plan lists it first. Coolify's forced nightly Docker cleanup
  is off on production (it was on; the test VM already had it off); Coolify still cleans above 80 percent disk use.
- **Why:** a recreate deletes container logs (the 20 November failed save could not be diagnosed), and the forced
  cleanup deleted the unused ERP core and prepared release images three times (each core rebuild about 20 minutes;
  a 25 November release start had to stop). Production disk use is 23 percent of 394 GB; disk space is monitored
  (P72). Switching Docker's log driver was not chosen: it restarts every container.
- **Where:** `tools/archive_container_logs.py`, `tools/promotion_plan.py`, `deployment/README.md`; Coolify server
  setting on production (live change, private record).

*Where:* `docs/sop/production-release.md`, `docs/sop/test-site-deployment.md`, `docs/guides/operations-build-and-deploy.md`

### Coolify's proxy runs a pinned Traefik image: 3.7.20 (P90)

- **Decision:** the proxy image is pinned by tag and digest in `deployment/coolify-proxy.json` and applied with
  `tools/coolify_proxy_image.py`, instead of Coolify's moving `traefik:v3.7` tag. First pin: 3.7.20.
- **Why:** the upstream watch (P62) found GHSA-3rh5-223h-cpwr (high: unauthenticated memory exhaustion in the
  Compress middleware's Brotli writer) and two medium advisories (GHSA-42x2-976f-ph52, GHSA-9657-c2gv-wjpj)
  affecting 3.7.19 on a public component; 3.7.20 fixes all three, is a patch release without breaking changes,
  and has no open advisory (GitHub advisories and OSV checked 26 November 2026). A moving tag made the running
  version depend on the last pull. The 3.7 line reached end of life on 23 November; moving to 3.8 (released the
  same day) is a separate step once it has a patch release.
- **Where:** `deployment/coolify-proxy.json`, `tools/coolify_proxy_image.py`, `tests/test_coolify_proxy_image.py`,
  `deployment/README.md`, `deployment/promotion-map.json`.

*Where:* `docs/sop/upgrade-checklist.md`, `docs/guides/operations-build-and-deploy.md`

### Client identity stays out of the public repository, checked by fingerprints (P84)

- **Decision:** a client's name in every form, logo, domains, mail addresses and people never appear in this
  repository. `tools/check_client_identity.py` fails a push or pull request when one appears in a file, a file
  name, the pull request title or description, or a commit message. Only fingerprints (SHA-256 of each
  identifier with a fixed prefix) are stored here; the plain list stays in the private operations repository.
  Identifiers of 6 or more characters are found inside longer names too; shorter ones only as whole words, so
  hashes in lock files cannot match by chance. The two places that named the client (a front-page test and the
  test-data rehearsal's mail audit) now use the check or read the domains from the private worker profile
  (`audit_mail_domains`). Our own Unformat branding is public (P85). The history keeps the earlier lines; the
  owner chose to clean the current files only.
- **Why:** the owner's norm for all projects (26 November 2026): our brand is public, a client's identity is
  not. A plain list of client names in a public check would itself publish them, and a check that needs a
  secret would not run on pull requests from forks. Fingerprints of short names can be guessed by trying
  words; this is accepted, as the check is a guard against accidents, not a secret store.
- **Where:** `tools/check_client_identity.py`, `.client-identity-fingerprints`, `.github/workflows/check.yml`,
  `tests/test_client_identity.py`, `tools/rehearse_cripple.py`, `AGENTS.md`, `CONTRIBUTING.md`.
- **Two later finds, handled the same way (recorded for P162 from public #145 and #147):** a real person's first
  name in the chat-name examples (owner, 27 November 2026) and a business workbook's short name in the office
  editor module (owner, 28 November 2026) were replaced in the current files by invented ones. Both times the
  owner chose to leave the git history as it is; the registrar's name in the recovery document stays too (owner,
  28 November 2026), as it is a provider, not a client.

*Where:* `docs/sop/client-identity-guard.md` ("When it goes wrong"), `docs/guides/operations-branding-and-client-identity.md`

*Where:* `docs/sop/client-identity-guard.md`, `docs/guides/operations-branding-and-client-identity.md`

### No offline web app: offline work is built in the native mobile app (P23 closed, P50)

- **Decision:** the planned offline and poor-connection behaviour for the web portal (installable web app with
  caches and a send queue, P23) is not built. P23 is closed as superseded. Working without a signal is part of the
  native app ERP Mobile (P50): capture works offline and is sent later, with a visible "waiting to send" state.
- **Why:** the owner decided to develop the native mobile app, so the phone work happens there; a second offline
  layer in the browser would duplicate the queue, the cache isolation and the wipe-on-sign-out design for the same
  people. The related work stays with the app: push notifications (P14), native sign-in on production (P64), the
  photo and document store (P74) and passkeys in the app (P82).
- **Where:** `docs/p-list/mobile.md` (P50), `docs/p-closed.md` (P23).
- **Where (SOP, guide):** no manual step: offline work is in the app; `docs/guides/phone-app.md` (P162).

### Camera recording trial with Frigate on TrueNAS (P46)

- **Decision:** start P46 as a trial with one camera on the local network. Use the
  official TrueNAS catalogue app Frigate 0.18.3 (standard image, pinned by digest),
  detection with OpenVINO on the processor, recordings in their own dataset with a
  100 GiB quota, and only the web port with a login published, on the local and private
  networks. Coral is dropped: Frigate 0.18.3's hardware guide no longer recommends it for
  new installations, and the PCIe version needs a host driver that TrueNAS updates remove.
  Hardware for more cameras and remote sites is decided after the trial.
- **Why:** the owner asked for a proof of concept with one camera, without capacity
  planning. The host's processor has no graphics chip, which is enough for one camera.
- **Adoption review (26 November 2026):** MIT licence (checked at v0.18.3); actively
  maintained (monthly releases, last 19 November 2026); fixes are published as GitHub
  security advisories with releases. The 2026 history is heavy: several critical flaws
  (remote code execution, some without a login, fixed in 0.18.2 and 0.18.3). Hence 0.18.3
  as the minimum, Frigate in the daily upstream watch, no internet exposure, and administrator
  accounts only.
- **Open advisories (checked 27 November 2026 against Frigate's own advisory pages and the
  source of v0.18.3):** five list no fixed version. Two are high and are closed in 0.18.3 in
  the code, although their pages were never updated: GHSA-c4qf-xxq4-vf55 (the logs route is
  administrator-only now) and GHSA-mgh5-cr9h-g6hr (the proxied go2rtc interface is gone).
  Three medium ones remain: GHSA-74x4-gw64-2mq5 (recordings of other cameras for a
  camera-limited user; still in the web server configuration), GHSA-w3c4-957q-2jw4 (a
  signed-in user can make the server call internal addresses; not checked in the code) and
  GHSA-4xp7-86rr-9758 (a hostile camera can crash the bundled go2rtc 1.9.14). The first two
  need a signed-in account with lower rights, the third a hostile camera. The code was read;
  the attacks were not tried.
- **Owner's acceptance (27 November 2026):** the trial runs with these open, on the private
  network, with administrator accounts only and our own camera. No camera-limited or
  view-only accounts until GHSA-74x4-gw64-2mq5 is fixed. Production is decided after the
  trial, including whether detection is needed at all.
- **Where:** `integrations/frigate/`, `deployment/upstream-watch.json`. AI-assisted by Claude.
- **Where (SOP, guide):** `docs/sop/cameras.md`, `docs/guides/cameras.md` (P162).

### The mail archive reader signs in with a passkey, to mail only (P69)

- **Decision:** the archive is read through the dedicated `archive-reader` account in webmail, signing in with a
  passkey. A new group, Mail Archive Readers, passes the passkey sign-in gate and is admitted by the mail
  application only; the reader is in no staff or test group.
- **Why:** the sign-in gate admitted staff only, so the reader could not sign in at all. Adding it to the staff
  group would have given it every staff application; leaving it in the test group would have given it every test
  application. An app password in a desktop mail client would have skipped the passkey. The owner chose a
  passkey sign-in limited to mail.
- **Where:** SOP `docs/sop/sign-in-groups.md`; guide `docs/guides/roles-and-access.md`. Also: `integrations/authentik/archive-reader/`, `configuration.json` (group, gate, mail binding),
  `configure_test_clients.py` (`also_groups`), README "Mail archive reader (P69)".
- **Where (SOP, guide):** `docs/sop/mail-archive-access.md`, `docs/guides/mail.md` (P162).

### Upgrade authentik to 2026.8.7 for its security fixes (P83)

Move the authentik pin (server and worker) from 2026.8.5 to 2026.8.7 by digest, with no configuration change.
2026.8.7 fixes three critical and seven high advisories that affect 2026.8.5. One of them: a stage whose display a
policy decides could be skipped when that policy failed, so anyone knowing a username could sign in without a
passkey while, for example, the database disk was full. The passkey sign-in gate is exactly such a stage. The
others cover the proxy-provider and forward-auth sign-in in front of the ERP and suite gateways, and request
smuggling. Both releases since 2026.8.5 are patch releases with no migration notes. After the upgrade a failing
policy is treated as its binding says (fail closed), not skipped. The image's build provenance was verified
against the upstream release tag. The security fix comes before the mail archive reader's sign-in change (P69).

Release notes: [authentik 2026.8.7](https://docs.goauthentik.io/releases/2026.8#fixed-in-202687);
[advisories](https://github.com/goauthentik/authentik/security/advisories).

*Where:* docs/sop/upgrade-checklist.md, docs/sop/sign-in-check-after-deploy.md, docs/guides/operations-upstream-watch-and-copies.md

### Mobile alerts go directly to Google FCM, data only (owner)

- **Decision:** alerts to the closed app are sent by ERPNext **directly to Google's Firebase Cloud Messaging**
  (HTTP v1), as high-priority **data-only** messages; the app writes the visible text and shows the full-page
  ringing alert for **every approval** (owner), a normal alert when an entry is returned. Alerts only for what
  waits for the person and what was returned to them. iPhone later, directly to Apple (APNs). This replaces the
  earlier plan to relay through Expo's push service.
- **Why:** the way large apps do it, one company less between ERPNext and the phone; the message carries no
  text, names or amounts, so Google sees only a kind, a document type and ID, and a site. FCM costs nothing.
- **How:** the service-account key is a file on each server (`mobile_push_fcm_key_file`), never in the
  repository; one phone per person; dead push addresses are switched off on Google's 404 / `UNREGISTERED`.
- **Where:** `erpnext_drive_integrations/mobile_push/` (server), `mobile/` (app).
- **Replaced in part on 29 November 2026** by "The phone channel: Google's trouble never stops a notice, only "UNREGISTERED" switches a phone off" (P123): a bare 404 no longer switches a phone off; and on 28 November 2026 by "Phone alerts carry a sort and a mark, never the document or the site" (P108): the message no longer carries a document type, ID or site. The rest of this entry stands.
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

## 2026-11-25

### The office editor stays registered with Drive after every Drive restart (P80)

- **Decision:** (1) every script that recreates, restarts or starts Drive (oCIS)
  runs one shared step afterwards, `host_check.py editor-restart`: wait until
  Drive is healthy, restart the editor bridge, confirm the editor is registered;
  (2) the nightly backup starts its stopped containers in order, each after the
  previous one is healthy (Drive before the bridge); (3) a signed-in check every
  five minutes reads Drive's app list with its own low-rights account, restarts
  the bridge once when the editor is missing while Drive is healthy (at most every
  30 minutes) and reports every such run as failed in the journal.
- **Why:** Drive learns which editors exist only when the bridge starts and
  registers; restarting Drive alone empties the list without any error, and
  office files then only download. On 25 November a release recreated Drive
  alone and editing was down for about 6.5 hours; the step was known but lived
  in prose, and no check could see it. The nightly backup's simultaneous start
  made the bridge's first registration fail on 24 and 25 November (only Docker's
  restart policy recovered it). The automatic repair turns a silent outage into
  at most about five minutes; the failed run keeps it visible.
- **Account:** a normal Drive user (no admin or space role), created with a
  10-minute admin app token from Drive's own CLI; its own app token is stored
  root-only and renewed by the check through the same CLI. No new software.
- **Where:** `tools/host_check.py`, `tools/render_host_checks.py`,
  `integrations/backup/backup.py`, `docs/production-moves.md`. Follow-ups:
  a Compose dependency safety net and the release rule (P81). AI-assisted by Claude.
- **Found in the retest (28 November 2026, public #76; recorded for P162):** the test host's installed check
  program had been replaced by an older copy without the editor commands, so the editor timer failed every five
  minutes with a usage error and nobody noticed. So after every install of the host checks the operator confirms that
  the installed program offers every command its units call, and the units' first run succeeds; a failing timer
  reports to the alert inbox (P72).
- **Where (SOP, guide):** `docs/sop/editor-bridge-after-drive-restart.md`, `docs/sop/planned-reboot.md`,
  `docs/sop/host-checks-install.md` (Checks), `docs/guides/office-editor.md`, `docs/guides/drive-and-work-photos.md`,
  `docs/guides/operations-build-and-deploy.md` (P162).

### Invitation links allow 1 to 5 attempts (P78)

- **Decision:** the administrator chooses how many times an invitation link may
  be opened, 1 to 5, default 5, for first-time setup and for recovery. Each
  opening counts as one attempt. The link is removed after the last attempt and
  ends as soon as setup succeeds. One attempt stays a native single-use link.
- **Why:** Authentik consumes a single-use link as soon as it is opened, so one
  failed passkey prompt meant a new invitation.
- **How:** reusable invitations carry `fixed_data.attempts`. The invitation
  policies count openings in a server-side ledger (once per flow) and remove the
  invitation at the limit. A site offers the choice only when its
  `invite-mode.mjs` sets `attemptsAvailable`, after its policies are updated.
- **Where:** SOP `docs/sop/invite-a-user.md`; guide `docs/guides/invite-and-onboard.md`. Also: `integrations/authentik/invite-recovery/` (form and `native_recovery.py`).

### Approved passkey providers are one setting (P79)

- **Decision:** `integrations/authentik/passkey-providers.json` is the only list
  of approved providers: Apple Passwords, Bitwarden (also with Vaultwarden),
  Google Password Manager and Chrome on Mac. Everything else is refused,
  including providers that report no identity.
- **Why:** the list was copied in five places, and phones on Android 13 or
  older cannot use a third-party passkey app, so they need Google Password
  Manager. Chrome on Mac keeps a passkey on that Mac only, so a lost Mac needs a
  recovery invitation.
- **How:** `tools/sync_passkey_providers.py` rewrites the literal copies
  Authentik needs (policies, installer, blueprint), and
  `tests/test_passkey_providers.py` fails on any difference. Setup emails and
  the invitation form name the same providers.
- **Where:** SOP `docs/sop/passkey-providers-change.md`, `docs/sop/invite-a-user.md`; guide `docs/guides/sign-in.md`.

### Choose the first administrator at setup; switch off `akadmin` (P77)

- **Decision:** a fresh authentik asks the person setting it up for the
  administrator's email and name. That administrator has no password and signs
  in with a passkey from an approved provider, registered through a one-time
  24-hour link; rerunning the command issues a new link. The built-in `akadmin`
  is switched off (inactive, unknown password, no groups, roles or tokens), not
  deleted.
- **Why:** nothing chose who administers a new instance, and `akadmin` kept an
  unused generated password. Deleting it would reopen upstream's first-time
  setup page, which opens whenever `akadmin` is missing or has no usable
  password; upstream's bootstrap blueprint only creates the account, so a
  switched-off `akadmin` stays off.
- **Approved passkey providers** are one list in
  `integrations/authentik/first-admin/passkey-providers.json`: Apple Passwords,
  Bitwarden (also with Vaultwarden), Google Password Manager and Chrome on Mac.
  Google Password Manager is included because phones on Android 13 or older
  cannot use a third-party passkey app. Moving every other check onto this list
  is P79.
- **Existing instances** whose administrator is managed elsewhere (for example a
  Google-linked account) use `first-admin.sh --akadmin-only`: `akadmin` is
  recreated switched off when it was deleted, so upstream's bootstrap blueprint
  cannot bring it back active. A lost administrator passkey is replaced through
  upstream's `ak create_recovery_key` from a root shell on the server, or by
  rerunning the setup for an administrator it created.
- **Where:** SOP `docs/sop/first-administrator-and-emergency-sign-in.md`; guide `docs/guides/backup-door.md`, `docs/guides/invite-and-onboard.md`. Also: [`integrations/authentik/first-admin/`](../integrations/authentik/first-admin/README.md).

### ERP Mobile holds the passkeys; computers sign in by QR; one phone and one computer session (P82)
- **Decision (owner, 25 November 2026; recorded in the work item then, written here on 1 December 2026, P162):**
  - **The phone app holds the keys.** Each key is made in the phone's secure hardware, never synced or exported,
    and locked to the fingerprints and face enrolled at sign-up, with no PIN fallback. Adding a fingerprint or face
    destroys the key; removing one does not (corrected after the trial, 26 November 2026).
  - **Computers sign in only by QR from the phone**, with the standard Bluetooth nearness check.
  - **Sign-up from the phone:** "Request access" in the app; the admin approves; the key is made in the app. A new
    or replacement phone needs the admin's approval again.
  - **One phone per person, and at most one phone and one computer session;** the newest sign-in of a kind ends the
    older one, and the person is told.
  - **An Apple exception group** may use Apple Passwords on their own Apple devices, with an extra tablet session.
    Accepted risk: those keys can be shared through the person's Apple account (see "Apple users: Apple Passwords
    until the Apple app…", 30 November 2026).
  - **Everyone else:** only the app's keys are accepted. When this is built, the approved-provider list of P79
    shrinks to the app plus Apple Passwords for the exception group; until then the P79 list stays in force.
  - **Proof of the genuine app:** Android key attestation, checked at sign-up by our own sign-up service.
  - **Sessions** end when the browser closes, on sign-out, or after 30 minutes without activity; the same for the
    business system.
- **Why:** a key that cannot leave the phone and opens only with the person's own biometrics cannot be shared or
  phished; a session limit per kind stops one sign-in being used in several places.
- **State:** decided, not built (P82).
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`, `docs/sop/device-and-session-review.md`,
  `docs/sop/sign-in-groups.md`, `docs/sop/how-we-use-the-system.md`; guide `docs/guides/sign-in.md`.

## 2026-11-24

### Keep company mail with Stalwart Community: journal copy, no permanent deletion (P69)

Every message that passes the SMTP DATA stage is copied by a system Sieve script to an archive account
that cannot sign in. Ordinary users lose the permissions that destroy mail, so a delete only moves mail
to Trash, which no longer empties itself. One reader account has read-only access to the archive, and
its sign-ins form the access log. Mail is kept for at most seven years, then a scheduled purge removes it
everywhere. Mail from before the switch-on is copied into the archive once.

Why: company mail must survive a user deleting it, and the owner chose the free edition. The built-in
deleted-items archive needs an Enterprise licence. An isolated test on Stalwart 1.1.1 confirmed every part
of this. It also showed that the journal starts only after a restart, and that the default log folder does
not exist in the image, so the tool restarts the server and moves the log to the data volume. Webmail texts
that promised a permanent delete are replaced, because the server now refuses it.

Lives in `integrations/mail/retention.py`, `integrations/mail/locale-overrides.json` and the webmail
policy in `tools/prepare_runtime.py`.

**Drafts (owner, 30 November 2026, option A):**
- **Found on the test site:** webmail saves every version of a draft as a new message and destroys the
  old one, and destroys the last draft after sending. With destroy refused, every version stayed in
  Drafts, and people could not remove them.
- **Chosen:** the permanent-delete ban stays. Webmail moves a replaced or sent draft to Trash instead
  (`integrations/mail/source-patches.json`, register WEBMAIL-4). A daily job, `retention.py drafts`, removes
  messages that are still unsent drafts and have been in Trash, and nowhere else, for a day.
- **Why that is safe:** drafts never pass SMTP, so they were never company mail and the journal holds no
  copy of them. A person who marks a received message as a draft and moves it to Trash loses only their
  own copy; the archive keeps the company copy.
- **Set aside:** giving people back permanent delete in webmail (B). It fixes drafts with no patch, but a
  person could clear their own mailbox and restoring their mail would always go through the archive.
  Leaving the pile-up (C) was also set aside.
- **Where (SOP, guide):** `docs/sop/mail-retention-and-purge.md`, `docs/sop/mail-archive-access.md`, `docs/guides/mail.md` (P162).

### Upgrade the mail server to Stalwart 1.1.1 before mail retention (P75)

Move the Stalwart pin from 1.1.0 to 1.1.1 by digest, with no configuration
change. 1.1.1 fixes IMAP requests that could exhaust memory before login, file
downloads that could run an uploaded page's script on the mail server's origin,
and Sieve redirects that were dropped without a trace when they could not be
queued. The last one matters for the mail retention journal (P69), which is a
Sieve redirect. The image's build provenance was verified against the upstream
release tag. Version 1.2.0 is not adopted yet: it is a large feature release with
a manual role-permission step and new Exchange protocols that the retention
policy would also have to cover.

Release notes: [Stalwart 1.1.1](https://github.com/stalwartlabs/stalwart/releases/tag/v1.1.1).
- **Where (SOP, guide):** `docs/sop/mail-server-restart.md`, `docs/sop/upgrade-checklist.md`, `docs/guides/mail.md` (P162).

### Work photos in each project's Drive space, reached only through ERPNext (P74)
- **Decision:** the mobile app's site photos (progress, hindrance, incident) go straight to the project's
  Drive (oCIS) space, one folder per site and date, tagged with project, site, type, time, GPS, who took
  them, "From gallery" and "Captured offline". The phone talks only to ERPNext: ERPNext checks the person's
  site membership (the attendance rule) and a dedicated Drive account writes and reads the space with an
  oCIS app token renewed every 30 days, the document worker's pattern. Nobody deletes a work photo: the
  records cannot be deleted and the store never deletes in Drive. Receipts, bills and scans keep going to the
  DMS first; project photo spaces stay outside the document worker. Immich and PhotoPrism were compared and
  not adopted for now (no user groups / single sign-on only in a paid edition). Scanning documents from the phone
  into the DMS comes later, not in this step (owner, 24 November 2026, issue #53).
  Drive's thumbnail sizes gain `256x256` (upstream defaults kept): oCIS serves only listed sizes and returned
  1080 px for the 256 px preview on test.
- **Why:** one sign-in for staff (no Drive key on the phone, no Drive account needed to see project photos),
  permissions from ERPNext only, no new service to run or back up, and photos next to the project's other
  files in Drive.
- **Where:** `erpnext_drive_integrations/drive_store/`, `tests/test_drive_store.py`, issue #53.
- **Where (SOP, guide):** `docs/sop/photo-store-drive-account.md`, `docs/sop/drive-spaces-and-access.md`, `docs/sop/document-worker-enrolment.md`, `docs/guides/drive-and-work-photos.md`, `docs/guides/documents-dms.md` (P162).

### Patch the production identity images before the P49 cutover

Keep PostgreSQL on major version 16 and move its identity pin to 16.16.
The November PostgreSQL release addresses high-severity advisories affecting
16.15. Use NGINX 1.30.8 for both identity support services so the gateway's
upstream DNS resolver also receives the November fixes. (Version replaced: both moved to
1.30.9 on 10 December 2026, P202; see "nginx 1.30.9 for the sign-in services, the settings server and the website".) Retain the existing
Authentik version and test the database upgrade and gateway routes in isolation.
Render both identity proxy configurations from their repository templates.
TLS certificate material stays in its existing private mount.

Official notes are in the [PostgreSQL 16.16 release](https://www.postgresql.org/docs/release/16.16/)
and [NGINX advisories](https://nginx.org/en/security_advisories.html).

*Where:* docs/sop/upgrade-checklist.md, docs/guides/operations-build-and-deploy.md

### Invitation controls are part of the Authentik build (P49)

Both **Invite users** and **Invitations** are required in the Authentik admin
console. The deployment stages the companion, CSS and native menu override
from this module at a recorded Git revision. Check both controls after a
rebuild or Authentik upgrade. Their roles are user selection and email
submission in the companion, and status and cancellation in the native console.

The isolated test issuer reuses the companion with its own enrollment flow.
Only active synthetic accounts waiting for their first passkey are listed.
Synthetic addresses do not receive mail, so the test form addresses the
administrator's mailbox. Production enrollment and recovery retain their
own policies, hosts and mail transport.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`, `docs/sop/invite-a-user.md`; guide `docs/guides/invite-and-onboard.md`, `docs/guides/sign-in.md`.

## 2026-11-23

### The phone app offline and its approvals Inbox (P50, P108; recorded for P162)

- **Decision (owner, 23 November 2026 and on the app's pull requests #43, #64, #70 and #114, to 29 November
  2026):**
  - **Offline:** an entry made without a signal goes to the approvers, also at a site that needs no approval, and
    nothing is kept on the phone longer than a day; the Inbox's cards are readable offline from the encrypted copy
    for that day, but **deciding waits for a connection** (Approve and Reject need one); recording attendance offline
    stays as it is.
  - **Payslips and leave are never kept on the phone**; payslips are hidden until asked for, with no screenshot and no
    app-switcher preview.
  - **The approvals Inbox** lists the longest waiting first, **amber after 1 day and red after 2**; the card shows the
    amount (or what it is) first, then the party and the site, the workflow's steps, the facts with ERPNext's labels,
    the item lines, the attachments and the history.
  - **Attachments open inside the app; "Save to phone" is a setting, off by default**, which only the admin switches
    on (a saved file leaves the app's locked store and survives sign-out, a wipe and the person leaving).
- **Why:** a phone is lost more easily than a server; a decision made offline could not be checked against the
  document as it is now; the colours tell an approver what is late without reading dates.
- **Where (SOP, guide):** `docs/sop/attendance-approval.md`, `docs/guides/phone-app.md` (P162).

## 2026-11-21

### The test app's sign-in skips the Allow/Deny screen (P50; recorded for P162)

- **Decision (owner, 21 November 2026, applied on #15):** the test site's sign-in client for the phone app has
  **Skip Authorization** on (a public client, no secret), so a person signing in is not shown an Allow/Deny screen
  for our own app. Since 30 November 2026 the app's client is made by code with no consent page wherever the app is
  live, and with the consent page and a blocked return link while it is under test or native sign-in is off (P134).
- **Why:** the Allow/Deny question is for apps of other companies; for our own app it only adds a tap that people
  learn to click without reading.
- **Where (SOP, guide):** `docs/sop/native-app-link.md`, `docs/guides/phone-app.md` (P162).

### Deployments move to GitHub Actions: test on every pull request, production after the owner's approval (P71)

- **Decision (owner, 21 November 2026, "lets go with this github ci/cd"; plan settled the same day; scheduled for
  later, built in part):** GitHub's standard practice replaces the hand-run deploy steps.
  1. A pull request opened or updated (branches of this repository only) deploys that branch to the test site and
     records the deployment (commit, time, result) on the pull request, so "tested on test" is enforced by GitHub.
  2. A pull request closed without merging puts the test site back on `main` (built: "Forward the test reset from
     trusted pull-request closure events").
  3. A merge to `main` promotes the same tested build (build once, promote that image) to production, waiting in a
     protected GitHub "production" environment for the owner's approval; rollback is approving the previous version.
  4. Self-hosted GitHub runners on the test host and on production connect out to GitHub, so nothing depends on
     where the test site runs.
- **Conditions agreed with it:** job logs are public, so jobs print neutral output only and a leak check fails the
  job; secrets stay on the servers, never in GitHub beyond what GitHub itself needs; the GitHub account becomes a key
  to production (two-factor, protected `main`, the owner's approval, a production runner that can only deploy); fork
  pull requests never run on our runners and never see secrets; a written break-glass deploy and rollback for when
  GitHub is unavailable; production-only parts keep their post-release check; runners are watched and updated like any
  component. Until it is built, the hand-run steps of the production release SOP apply. Central secrets management
  was added to the same item on 22 November 2026.
- **Why:** the first sketch (polling and our own scripts) had too many failure points; the owner asked for standard
  practice.

*Where:* `docs/sop/production-approval-and-break-glass.md`, `docs/sop/production-release.md`, `docs/guides/operations-release-and-promotion.md`, `docs/guides/operations-test-site.md`

## 2026-11-20

### A reboot must bring everything back by itself (P57)
- **Decision:** the Drive editor bridge is placed on every network Drive's
  oCIS is on and starts after oCIS is healthy; databases get 60 s (Redis 30 s)
  to shut down; Docker starts after Tailscale and waits briefly for the tailnet
  address; a boot check verifies containers, hosts, tailnet ports and the
  editor bridge after every start and restarts the bridge once if it cannot
  register; a five-minute watch flags crash-looping containers; a checklist
  and a planned-reboot procedure are documented, and the test host is
  rebooted as a drill after changes.
- **Why:** an unplanned reboot (20 November 2026, kernel update after six days)
  left Drive offering downloads instead of the editor: oCIS had advertised its
  proxy-network address at random and the bridge was not on that network, so it
  crash-looped 181 times. A single manual network attach fixed it, which is
  exactly the repair a rule and a test should make unnecessary. Everything
  else came back by itself, which this keeps provable.
- **Where:** `tools/prepare_runtime.py` (`NETWORK_PEERS`), the stack files,
  `tools/host_check.py`, `tools/render_host_checks.py`,
  [procedures](production-moves.md), `tests/test_reboot_resilience.py`,
  `tests/test_host_checks.py`.
- **Found in the test drill (21 November 2026, public #7; recorded for P162):** a database's or Redis' shutdown time
  takes effect only when that container is recreated; a plain deploy left the ERP database and both Redis services at
  their old setting. So a promotion that changes these times also recreates the database and Redis containers of the
  stacks whose files changed, at a quiet moment, logs saved first.

*Where:* `docs/sop/planned-reboot.md`, `docs/sop/host-checks-install.md`, `docs/sop/production-release.md` (step 7),
`docs/guides/operations-build-and-deploy.md`

### Logout ends on the website; one passkey prompt per sign-in (P56)
- **Decision:** every logout (ERP, Drive, Mail, DMS, the portal, idle logout)
  ends on the company website. The address is named once, `sso.LANDING`,
  rendered from the private profile (`landing_url`, default
  `https://www.<domain>/`; the test site uses its own front page). Apps keep
  handing over to the ERP's `/login?logged_out=1` (or `/signed-out`, which
  first finishes a still-valid session); the ERP forwards to the landing
  address, and authentik's logout flow redirects there after it ends the
  gateway session. The ERP's sign-in no longer sends `prompt=login` with
  `max_age=0`: it sends `max_age=600` and the callback accepts an
  authentication from the last ten minutes.
- **Why:** with `max_age=0` a passkey login that took a second already counted
  as too old, so authentik asked twice; ten minutes keeps the intent (a recent
  passkey login) without the second prompt. One named landing address avoids
  five copies drifting apart, and changing only the ERP avoids rebuilding Mail
  or restarting Drive and DMS.
- **Also (owner, 21 November 2026, public #11; recorded for P162):** the sign-in card has rounded corners (16 px),
  set in the sign-in service's brand style in `integrations/authentik/configuration.json`, shared by test and
  production; no manual step.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`; guide `docs/guides/sign-in.md`. Also: `erpnext_drive_integrations/portal/sso.py`, `tools/render_runtime.py`,
  `tests/test_logout_and_signin.py`.

### The portal page keeps its name; only the logo changed
- **Decision (owner):** the portal page stays exactly as before (title, and the
  company name beside the logo); only the logo is new, in the top-left brand
  and in the auto-hiding menu's home button. This reverts the "Desk" label of
  the previous release.
- **Where:** no manual step: branding in code; guide `docs/guides/desk-portal.md`. Also: `erpnext_drive_integrations/www/place_holder.*`, `tests/test_brand_assets.py`.

### Company front page on www; the bare domain redirects to it
- **Decision:** the company address (`www`) serves a small static front page
  that is always reachable, signed in or not: an original pencil drawing of a
  tunnel construction site drawn stroke by stroke in four batches, the logo,
  "Launching soon..." typed letter by letter, and a plain "Employee Zone" link
  to the staff sign-in. The bare domain redirects permanently to `www`. The
  page is a module (`integrations/website`) with its own pinned, read-only
  nginx container; it is tenant-neutral and gets its names, logo, favicons and
  link from the private profile. On the test site the same page is served by the
  test host itself at the exact front path `/` (no extra test host name); every
  other path still reaches the portal. The portal shell moving onto `www` is a
  later step.
- **Why:** a public address that is always open while apps stay behind sign-in;
  one host name fewer on test; our own drawing instead of a photo avoids a
  licence and credit question and loads in a few kilobytes.
- **Where:** `integrations/website/`, `deployment/stacks/website.compose.json`,
  `deployment/production/website.traefik.yaml`, `tools/prepare_ingress.py`.
- **Where (SOP, guide):** `docs/sop/website-front-page.md`, `docs/guides/insights-and-website.md` (P162).
### No "All apps" item in the app sidebars
- **Decision:** the sidebar of ERPNext, HRMS, Onboarding, India Compliance and
  every other module-sidebar app has no "All apps" item. The app's logo at the
  top still leads back to the portal page (`/place_holder`, whole tab), and the
  Edit Sidebar and Help actions and the hidden native Home item stay.
- **Why:** the owner removed the item earlier by patching files on the server;
  the repository build replaced those files and brought it back. A removal that
  lives outside the repository is lost at the next build, so it is now in the
  source (`module-header-20261115.js`), a stale copy in an already open tab is
  removed by the script, the script version is bumped so browsers refresh, and
  `tests/test_app_menu_link.py` fails if the item returns.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`. Also: `erpnext_drive_integrations/public/module-header-20261115.js`,
  `tests/test_app_menu_link.py`.

### Tenant branding is private
- **Decision:** the company logo and a favicon set (SVG plus PNG 16 to 512) are
  supplied through the private runtime profile (`company_logo`,
  `company_favicon_dir`), never stored in this repository, which ships only
  neutral placeholders. Rendered files keep their names and every reference
  carries `?v=<release commit>` so browsers refresh them. The portal page
  (route `place_holder`) is named **Desk** (browser title and the text beside
  the logo) because dashboards and widgets will live there; its menu's home
  button uses the compact favicon, the top-left brand the full logo. Frappe's
  own desk and website favicon and logo, authentik's branding, the webmail
  favicon and the push-notification icon use the same files.
- **Why:** one repository serves several tenants (the product is the
  repository, the company is the tenant); a 500 KB detailed logo is unreadable
  and wasteful as a 16 to 44 px icon; a fixed file name needs a version
  parameter or browsers keep the old picture.
- **Where:** `tools/render_runtime.py`, `tools/prepare_runtime.py`,
  `erpnext_drive_integrations/www/place_holder.*`, `tests/test_brand_assets.py`.
- **Replaced in part** by "The portal page keeps its name; only the logo changed": the portal page is not named Desk. The rest of this entry stands.

*Where:* `docs/sop/replace-branding.md`, `docs/sop/client-identity-guard.md`, `docs/guides/operations-branding-and-client-identity.md`

### The order of work: branch, test, merge, main, production
- **Decision:** every change follows branch → test → merge → `main` →
  production. The branch itself is deployed to the test site and validated
  before the owner merges it; production receives that same content from
  `main`. Unit tests are a gate before the test deployment, not a replacement.
  Production-only files (route files, port bindings) cannot be tried on test, so
  they get a recorded browser and protocol check right after promotion and are
  named in the release record as not covered by test. The pull request carries
  a required "tested commit and result" line.
- **Why:** merging first and testing afterwards puts untested code on the
  branch that production is built from; and a gap of exactly that kind
  (production-only settings that the tests could not see) broke Mail inside the
  portal once. GitHub cannot verify a test happened, so a written record is the
  control.
- **Where:** `AGENTS.md`, `CONTRIBUTING.md`, the pull request template.

*Where:* `docs/sop/pull-request-review.md`, `docs/sop/production-release.md`, `docs/sop/test-site-deployment.md`, `docs/guides/operations-release-and-promotion.md`

## 2026-11-19

### Test refresh: separate code and data buttons; crippled 60-day data
- **Decision:** the test site gets two buttons. "Refresh code" resets test to
  the tested release (`main`); "Refresh data" brings a crippled production
  copy and is used rarely. Crippled means: strictly the last 60 days (ERP
  included; balances need not add up), every piece of personal information
  replaced with irreversible fakes, document contents replaced by placeholder
  files, mail not copied (test mailboxes start empty), and outbound e-mail,
  WhatsApp and payments off. Scrambling runs on production, on copies in
  throwaway database containers, before anything leaves the server. Members
  of the authentik group "Testers" keep their login identity (e-mail,
  username, name) and nothing else: their other profile data is scrambled too.
  Full names of accounts that are not kept are swept from free text as well.
- **Why:** a developer may now deploy to test freely, and code they deploy can
  read everything on test; the test copy must therefore hold no real personal
  data (minimisation, as India's DPDP Act also expects). Test data is for
  trying things, not for accuracy, and a smaller copy keeps refreshes
  manageable as production grows. Mail is left out because its store cannot be
  scrambled safely offline.
- **Where:** `tools/cripple_snapshot.py`, `tools/export_snapshot.py`,
  `tools/test_refresh_worker.py`, `tools/rehearse_cripple.py`,
  [test-refresh module](modules/test-refresh.md).
- **Replaced in part** by "Keep only data refresh on the test Desk" (P71): the "Refresh code" button is retired; the code baseline is restored when an unmerged test pull request closes. The data refresh and its rules stand.

*Where:* `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

### Test access through one flat "Testers" group
- **Decision:** the test site's applications admit only members of one flat
  authentik group, "Testers", bound directly to each test application. No
  parent/child groups. The owner adds the people who help test new changes;
  production access (the staff group and each person's ERP rights) is
  separate and unaffected.
- **Why:** inherited groups made everyone a tester by default and were hard
  to read. A flat group makes "who can open test" a single visible list, and
  pairs with the scrambled test data (only testers keep real login accounts
  on test).
- **Where:** SOP `docs/sop/sign-in-groups.md`; guide `docs/guides/roles-and-access.md`. Also: authentik application bindings (production sign-in serves both
  sites); operations record in the private repository.

*Where:* `docs/sop/sign-in-groups.md`, `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

### Public repository under AGPL-3.0, operations records private (P35)
- **Decision:** publish the code as a new public repository,
  `ERPNext_Owncloud_Stalwart_Integrations`, under AGPL-3.0-or-later, starting
  from a clean snapshot with fresh history. Dated operations records (release
  log, task list, migration runbooks with real addresses and service IDs) stay
  private: the earlier private repository, keeping its full history, becomes
  the internal operations repository and no longer holds code. The company is credited by name; the
  company logo is not published (a neutral placeholder ships, each deployment
  supplies its own). Test and production fetch the public repository.
- **Why:** sharing what we build (owner principle 3) and letting
  contributors work by fork and pull request with branch protection, which a
  free private repository lacks. AGPL keeps changes to network-served
  versions shared, matching the AGPL parts we modify (ONLYOFFICE, Bulwark,
  frappe/suite icons). Fresh history, because the old history contains
  personal e-mail addresses, host names and infrastructure details that a
  scrub of the current files would not remove.
- **Where:** `LICENSE`, `LICENSES.md`, `README.md`, `CONTRIBUTING.md`,
  [method for moving services](production-moves.md).

*Where:* `docs/sop/client-identity-guard.md`, `docs/guides/operations-branding-and-client-identity.md`

### The document worker keeps each document's owner (recorded for P162)

- **Decision (built with the worker, first public release, 19 November 2026):**
  - a document taken from a person's own Drive belongs to that person alone in the DMS ("ownCloud Personal");
  - the shared office space is read only through one named person's enrolment (the office processor), and its
    documents are visible to the office group ("ownCloud Office");
  - other project spaces are skipped;
  - a duplicate is reused only within the same owner and the same sharing; otherwise it stops for a manual review, so
    a personal document never becomes shared by accident;
  - the worker never deletes in Drive and never changes the original; it leaves the tags `paperless` and `dms-<id>`
    and a `.url` shortcut in a `DMS Links` folder beside the file.
- **Why:** the DMS must not show anyone a document they could not see in Drive.
- Recorded on 1 December 2026: these rules were in the code only (found by the workflow guides, P162).
- **Where (SOP, guide):** `docs/sop/document-worker-enrolment.md`, `docs/guides/documents-dms.md` (P162).

### A data refresh runs between 8 pm and 8 am, and only if it can finish by 8 am (P51; decided, not built)

- **Decision (owner, 19 November 2026; recorded until now only in the private work list):** scrambling the production
  copy is heavy, so "Refresh data" queues its request for the window 8 pm to 8 am (Asia/Kolkata). A request before
  8 pm waits for 8 pm; one inside the window runs at once only if it is expected to finish by 8 am (from earlier runs
  plus a safety margin), otherwise it waits for the next 8 pm. Repeated presses merge into one run; the page shows who
  asked, when it runs and its progress; a queued run can be cancelled. The scheduling is a setting per button: on for
  "Refresh data". A developer's own branch deploys are never scheduled.
- **Why:** a refresh pauses production briefly and loads both servers; it must never run into working hours.

*Where:* `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

## 2026-11-18

### Office editor: ONLYOFFICE replaces Collabora (P42)
- **Decision:** replace Collabora Online with ONLYOFFICE Docs (Community
  Edition) as the Drive editor, completely. Order: switch the test site, back
  up, restore production data onto a stack built with ONLYOFFICE on a spare
  machine (P39), then switch production.
- **Why:** Collabora (LibreOffice) converts Excel workbooks to its own model
  and renders on the server: a real 1 MB register took 20 to 40 seconds to
  open, filled sheets slowly and misbehaved with rows; heavy files hit its
  100-second load limit. ONLYOFFICE edits OOXML natively and renders in the
  browser: the same original register opened in 3 to 5 seconds (Collabora 42).
  Its default saving behaviour (changes written to Drive only after everyone
  closes) is handled by its built-in auto-assembly (interval 2 minutes): on the
  test site Drive received an edit about 3 minutes later while the editor
  stayed open, and the final save 7 seconds after closing. No extra watcher is
  needed. ONLYOFFICE 10 calls only WOPI hosts named in its `ipfilter` rules,
  so Drive's WOPI bridge is named explicitly.
- **Layout (owner, final 18 November 2026, for working space):** one header
  row (logo, tabs, file name) with Drive's ⋮ and ✕ placed in it; avatar,
  header search, Share and open-location removed; one always-visible side
  strip on the right in header grey holding both former strips (the pivot
  field list and object settings exist only there; auto-hide was tried and
  rejected); darker row/column headers (#D9D9D9, selected #A6A6A6) because the
  row-number width cannot be changed; Drive's file menu styled like
  ONLYOFFICE's and closed by a click in the editor; square edges. After the
  phone check: ✕ and ⋮ moved to the top left (reachable with a thumb) and
  ONLYOFFICE's logo to the far right in exchange; always
  the light theme (dark mode hid the strip's icons and clashed with the grey
  headers). Final strip: a status-bar button (bottom right, like the sheet
  list) opens it over the sheet on desktop and phones, replacing the
  always-visible strip and a phone edge handle; phones use the desktop editor
  because the free edition's touch editor is view-only. Tabs take priority
  over file name and logo (both shrink); filtered row numbers blue. The strip
  button is a hamburger at the far right of the status bar; on phones sheet
  tabs and zoom are removed (sheets via ONLYOFFICE's sheet list); the editor
  frame fills the window edge to edge for a native-app look. The owner asked
  to remove About; it stays because it is the only place the licence notices
  appear (additional term 3), but it now always closes (✕, Esc, hamburger). Details and
  exact values: `integrations/onlyoffice/README.md`.
- **Private sheet views by default:** every person works in their own view
  per sheet ("Private - <name>", reused), shown without the green sheet-view
  headers, so filters and sorting do not change what others see.
- **How:** ONLYOFFICE Community ignores layout options, so a patched copy of
  its WOPI start page (Apache-2.0) applies the layout in the editor frame,
  using only official API calls and theme tokens, pinned to the image by
  fingerprint.
- **Licence:** the logo stays (not linked); About keeps ONLYOFFICE's notices
  and states that this is a modified version based on ONLYOFFICE by Ascensio
  System SIA (additional terms 1 to 3).
- **Reliability:** the container removes a stale supervisord PID file before
  starting; otherwise a restart could leave ONLYOFFICE down (502).
- **Trade-offs:** Collabora-specific additions (P27 filter search fix, P34
  private sheet views, header theming) are retired; ONLYOFFICE's native sheet
  views and filter search replace them. Community
  Edition is AGPL v3; connection and mobile-editing limits are verified
  against the pinned version.
- **Production:** switched 18 November 2026 after the owner set the tablet
  check (P43) aside; mapped onto production's pre-repository Drive stack
  ([method](production-moves.md)).
- **Collabora retired (19 November 2026):** removed from production through
  Coolify's own delete (configuration archived in the P42 rollback folder) and
  from the repository (module, stack, tests, build tool, renderer branches);
  ONLYOFFICE is the renderer's only editor and its default.
- **Where:** P42, `integrations/onlyoffice/`, `integrations/drive/workspace.js`.
- **Replaced in part on 29 November 2026** by "Drive, the DMS and the editor after the owner's look": light or dark follows Drive instead of always the light theme. The rest of this entry stands.
- **Where (SOP, guide):** `docs/sop/file-will-not-open.md`, `docs/guides/office-editor.md` (P162).

### TEST SITE marker in every app
- **Decision:** every app on the test site shows the same marker (orange
  striped 3px top line with a small TEST SITE tab, overlaying, top window
  only). Apps decide by hostname; the renderer enforces that test hostnames
  start with `test.` or `test-` and production ones never do.
- **Why:** the owner entered real rows on the test site by mistake (19
  November 2026); test data is overwritten at every refresh and never flows
  back to production, so the two sites must be told apart at a glance.
- **Where:** `session.js`, `place_holder.html`, Drive `workspace.js`, the
  ONLYOFFICE start page, the DMS adapter, the Mail overlay; `prepare_runtime.py`.

*Where:* `docs/guides/operations-test-site.md` (no manual step: the marker comes from the test profile at render)

### Sign-in rebuilt from the repository with production's secret key (P44)
- **Decision:** after a loss, rebuild authentik from the repository
  `identity` stack and reuse production's `AUTHENTIK_SECRET_KEY` and database
  password, read from the backed-up Coolify compose; back up authentik's media
  volume and invitation templates too.
- **Why:** authentik derives users' sign-in identifiers from the secret key;
  a new key would make every app treat each user as new. Proven on the old
  VPS: same users, applications, providers and identifiers as production.
- **Where:** SOP `docs/sop/full-restore.md`; guide `docs/guides/backup-door.md`, `docs/guides/operations-backups-and-recovery.md`. Also: `tools/restore_identity.py`, `deployment/stacks/identity.compose.json`,
  [disaster recovery](disaster-recovery.md), P44.

*Where:* `docs/sop/full-restore.md`, `docs/guides/operations-backups-and-recovery.md`

### Backups: Restic to S3 storage on a home NAS, protected by ZFS snapshots
- **Decision:** nightly Restic backups of production (databases dumped
  online; Drive and Mail stopped for seconds and copied) to RustFS (S3) on the
  owner's TrueNAS, RAID10 pool, over the tailnet. Retention 7 daily, 4 weekly,
  6 monthly. Weekly restore drill on the test VM with a read-only key. Daily
  ZFS snapshots of the backup storage, kept 60 days.
- **Why:** off-server, encrypted and deduplicated, no cloud storage cost;
  Restic runs from a digest-pinned container so nothing is installed on the
  host; a drill that imports every dump proves restorability. ZFS snapshots
  protect the backups from a compromised production server, which has no
  TrueNAS login. TrueNAS's snapshot tasks refuse its internal app storage, so
  a TrueNAS cron job running as root (`integrations/backup/zfs-snapshot-guard.sh`)
  snapshots the RustFS dataset in place daily and removes only its own
  snapshots beyond 60; no data move or RustFS downtime needed.
- **Where:** `integrations/backup/`, [disaster recovery](disaster-recovery.md), P02, P40.

*Where:* `docs/sop/full-restore.md`, `docs/sop/backup-store-rollback.md`, `docs/sop/offline-usb-copy.md`, `docs/guides/operations-backups-and-recovery.md`

### Recovery essentials kept by the owner
- **Decision:** encryption password, TrueNAS admin, SSH keys and the
  provider/registrar/GitHub/Tailscale/Meta/authentik logins with recovery
  codes are kept outside the servers and reviewed quarterly.
- **Why:** everything else is reproducible from Git and the backups; these
  are the only things that are not. **Where:** [disaster recovery](disaster-recovery.md), `AGENTS.md`, P41.

*Where:* `docs/sop/quarterly-recovery-check.md`, `docs/guides/operations-backups-and-recovery.md`

### Full restore rehearsal on a spare machine
- **Decision:** restore production from backup onto the idle old VPS on
  private names, quarantined, and time it.
- **Why:** a database drill proves dumps import; only a full restore proves
  the business can be recovered and how long it takes. **Where:** P39.

*Where:* `docs/sop/full-restore.md`, `docs/guides/operations-backups-and-recovery.md`

### Portal deep links: app pages always open inside the portal
- **Decision:** Desk, Raven and Insights pages opened on their own (new tab,
  pasted link) reopen inside the portal at the same page: a server redirect
  for whole-tab requests (`Sec-Fetch-Dest: document`) plus a client-side
  check in `session.js`.
- **Why:** the left-edge app menu belongs to the portal frame. Raven's service
  worker fetches navigations itself without that header, so the server alone
  cannot tell; the page checks `window.top` instead. Frames and installed app
  windows are never redirected. **Where:** `portal/sso.py`, `public/session.js`, `www/place_holder.html`.
- **Where:** no manual step: the portal does it by itself; guides `docs/guides/desk-portal.md`,
  `docs/guides/insights-and-website.md`.

### Test site on a home server behind the production proxy
- **Decision:** the permanent test site runs in a VM on the owner's TrueNAS.
  Public test hostnames resolve to production, whose proxy terminates TLS for
  them (its wildcard certificate covers them) and forwards each request over
  HTTPS to the test VM through the tailnet, verifying the VM's certificate per
  hostname; the VM trusts the relay's X-Forwarded-For. HTTP/3 is off on both
  proxies. SSO for test is reached over the tailnet through a private entry
  point.
- **Why:** no extra hosting cost and no fixed public address needed at home.
  A plain TCP pass-through by SNI was tried first and failed in browsers:
  with a wildcard certificate on production, browsers reuse ("coalesce") an
  open production connection for any covered hostname, so test requests
  arrived inside connections opened for other names and production answered
  them itself (503). HTTP/3 (UDP) likewise reached production's own 503 page.
- **Also decided with it (16 November 2026, recorded until now only in the private hand-off for the move):** the
  test VM runs its **own Coolify**, installed in the VM with Coolify's standard installer, never shared with
  production's and not as a TrueNAS catalog app (Coolify manages Docker over SSH and would bypass TrueNAS's app
  management); the four-app one-way refresh (ERP, Drive, documents, mail) is kept; the old test server was retired
  after acceptance, its rollback archives discarded (owner).
- **Where:** `tools/prepare_test_relay.py`, `tools/coolify_proxy_hosts.py`,
  `tools/coolify_proxy_http3.py`, `tools/prepare_auth_bridge.py`.

*Where:* `docs/guides/operations-test-site.md` (no manual step in daily use; building the test host is in docs/test-rebuild-runbook.md)

### Production ERP built from the repository (P37)
- **Decision:** production ERP runs the image built from a tested release on
  production itself, reusing the existing data volumes and keeping legacy
  network names as aliases; later updates recreate only app containers.
- **Why:** reproducible from Git, same code as validated on test, about two
  minutes of downtime, data untouched. **Where:** [method](production-moves.md).

*Where:* `docs/sop/production-release.md`, `docs/guides/operations-build-and-deploy.md`

### Short production pause for test refreshes
- **Decision:** the export copies files while production runs, then only the
  changes during a bounded pause; dumps are compressed after resuming.
- **Why:** the store grew and the old exporter exceeded its 100-second
  consistency limit; the pause is now about 45 seconds. **Where:** `tools/export_snapshot.py`.

*Where:* `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

### Test-only app access and safe contributions (P38)
- **Decision:** an app under test is blocked on production (unusable OAuth
  redirect URIs) and re-enabled on test after every refresh; the developer
  contributes by fork and pull request, only the owner merges, production
  changes only after test validation and owner confirmation.
- **Why:** forks keep write access with the owner; since the public release
  (P35) the main branch is also protected on GitHub. **Where:** `CONTRIBUTING.md`, P38.

*Where:* `docs/sop/test-site-deployment.md`, `docs/guides/operations-test-site.md`

### WhatsApp through frappe_whatsapp with signature checks

- **Replaced, 3 December 2026:** not built and not going to be; a company Telegram bot replaces WhatsApp (P178).
- **Decision:** use frappe_whatsapp (MIT) with Meta's Cloud API, wrapped to
  verify Meta's webhook signature (fail closed), with test copies limited to
  allowed recipient numbers.
- **Why:** the upstream webhook accepts unsigned posts; refreshed test data
  holds real contacts. **Where:** `erpnext_drive_integrations/whatsapp/`, P04.
- **Correction (26 November 2026, P92):** this is a plan, not built yet. The
  folder does not exist and frappe_whatsapp is not installed; the wrapper will
  be built with P04, and the decision above still applies when it is.
- **Where (SOP, guide):** no manual step: frappe_whatsapp is being evaluated and not in use; an SOP follows if it is adopted (P162).

### App menu in two columns above five apps
- **Decision:** the portal's auto-hiding app menu switches from one to two
  balanced vertical columns when it lists more than five apps; the home button is
  not counted so the layout does not change when it appears.
- **Why:** with seven or more apps a single column no longer fits short
  windows and needs scrolling. **Where:** `erpnext_drive_integrations/www/place_holder.html`,
  `tests/test_portal_menu_columns.py`, P58.
- **Replaced on 28 November 2026** by "One always-visible top bar on the Desk; applications only inside the Desk" (P111): there is no auto-hiding menu any more.
- **Where:** no manual step: Desk layout in code, replaced by the top bar; guide `docs/guides/desk-portal.md`.

### Forwarded headers are trusted on the SSO host's private entry point from the test VM only
- **Decision:** the SSO host's proxy trusts forwarded headers (`X-Forwarded-Uri` and the others) on the private
  tailnet entry point used by the test sign-in bridge, and only from the test VM's exact address. The public entry
  points never trust them. The Docker gateway address that was also on the bridge allow list is not trusted (it carries
  other host and container traffic), and is to be dropped from the allow list.
- **Why:** without it the proxy dropped the requested page, so the first sign-in on the test site (and the mobile app's
  sign-in) landed on the landing page. Trusting only the bridge's real source keeps others from setting those headers.
  Production-only setting: it cannot be exercised on the test site; it is checked in a browser right after it is
  applied. **Where:** `tools/sso_proxy_trust.py`, `tools/prepare_auth_bridge.py`, the test rebuild runbook, P65.

*Where:* `docs/guides/operations-test-site.md` (no manual step: the proxy settings come from the repository)

### A standing session routine, written into CLAUDE.md
- **Decision:** `CLAUDE.md` tells every session (and every contributor's AI agent) to
  read the latest handover and the priority list in the private operations
  repository at the start, to update that repository after every production change,
  and to write a handover when the owner closes the session. The private repository
  holds records and private assets only, never secrets.
- **Why:** continuity between sessions, machines and contributors without the owner
  re-asking, and records that never lag behind production (a stack was missed in one
  promotion and an incident went unrecorded until asked on 21 November 2026).
  **Where:** `CLAUDE.md`, P59.

*Where:* `docs/sop/session-records.md`, `docs/guides/operations-work-list-and-records.md`

### Work is organised in numbered P items, related ones taken up together
- **Decision:** every piece of planned work is a **P item**: a numbered, self-contained
  unit with a scope, a status and its dependencies, kept in the operations repository's
  pending list. Numbers are never changed or reused, and commits, pull requests, release
  records and handovers refer to them (for example P58). Related items (same module,
  same stack, same decision, or one depends on the other) are built on one branch,
  tested together and merged as one release, while each keeps its own status. The owner
  decides what starts and when; every group still follows branch, test, merge, `main`,
  production.
- **Why:** development stays modular, with each module reusable on its own, and
  continuity between working sessions, contributors and AI agents is simple: reading
  the item and its status is enough, with no need to replay earlier conversations.
  Grouping related items means a stack is changed and promoted once instead of several
  times. **Where:** `docs/pending.md` in the operations repository (priority order and
  usage at its top), `AGENTS.md` for the release order.

*Where:* `docs/sop/work-items.md`, `docs/guides/operations-work-list-and-records.md`

### The P list is published in full, with identifiers replaced
- **Decision:** the work list is kept in two forms: the private `docs/pending.md` in the
  operations repository (source of truth) and the public `docs/p-list.md`, generated from
  it. The public copy keeps every line, every reason and every priority; only the categories
  that identify the deploying organisation or its servers are replaced by placeholders (organisation
  name, host names, IP addresses, server paths and rollback folders, mail addresses, names of
  people and of third parties' internal products, business file names, links to private
  records). The generator never deletes or summarises a line, lists every substitution in a report
  and refuses to publish while any sensitive token survives.
- **Why:** the team and outside contributors need the roadmap and the reasons behind it to
  work in modules and take up related items together; detail must not be lost in the
  translation, and nothing identifying may leave the private repository. **Where:**
  `docs/p-list.md`, `CLAUDE.md` (session routine, step 5), the private `tools/publish_p_list.py`.

*Where:* `docs/sop/publish-p-list.md`, `docs/guides/operations-work-list-and-records.md`

### The P list is organised by app
- **Decision:** the work list is split into one list per app (ERP, portal, sign-in, Drive, editor, mail,
  DMS, Raven and Insights, mobile, test site) plus `general` for platform and security items that belong to
  no app; an index holds the usage rules, the priority order across all apps and by-app tables. An item has one
  home and names the other apps it touches, with a state (open, in progress, blocked, parked, recurring,
  done, closed). Numbers stay global. The split kept every line of every item.
- **Why:** changes now land in every app, and one long list made it hard to see what is open for the app
  being worked on; related items are taken up together per app, and the roadmap is easier to read for people
  who work on one app. **Where:** `docs/p-list.md` (index) and `docs/p-list/<app>.md`; the private source is
  `docs/pending.md` and `docs/pending/` in the operations repository.

*Where:* `docs/sop/work-items.md`, `docs/guides/operations-work-list-and-records.md`

### HR additions live in the one app as `custom_hr` (formerly the field-attendance part)
- **Decision:** our customisations stay in the single app `erpnext_drive_integrations`. Everything Frappe HR lacks
  for our HR work, and every HR function the mobile app needs, is built in its `custom_hr` part (the former `field`
  part, module "Cloud Field", renamed "Custom HR"). Frappe HR's own features are used as they are. The part adds no
  desk app icon (no `add_to_apps_screen`, no workspace; tested). DocType, role and page names stay unchanged; a
  migration patch renames the Module Def with Frappe's own rename before the DocTypes are synced, without touching
  records; the former `cloud_features` key `field` is still honoured.
- **Why:** owner, 22 November 2026: more HR functions will be built into this part than field attendance, and one
  app is easier to manage, review and upgrade than several. **Where:** `erpnext_drive_integrations/custom_hr/`,
  `erpnext_drive_integrations/patches.txt`, `tests/test_custom_hr.py`, `modules.json`.
- **Where (SOP, guide):** no manual step: where the code lives; `docs/guides/field-attendance.md` (P162).

### Self check-in with a selfie, approved by the project manager like team attendance; one attendance path

**Amended 26 November 2026:** the selfie is replaced by the biometric at each check-in (see "Self check-in uses
the biometric and the location fence, no selfie" above).

- **Decision:** employees with a login check in themselves through `custom_hr` (selfie, location inside the site's
  fence, the server's time), and every attendance, team or self, is approved by the site's approvers, singly or in
  bulk; HR attendance is created only on approval. Offline captures (self and team) carry the phone's clock and its
  measured difference to the server, are accepted for at most one day and are marked for the approver; an exact
  native clock follows with a development build. Sites can be set to need no approval (for example head office):
  there an online entry becomes HR attendance at once, while offline entries still go to the approvers. One
  attendance path, left to the administrator: a box in HR Settings (ticked on first install) blocks Frappe HR's own
  check-in on the server for everyone except the roles listed there, and keeps its button and automatic attendance
  on our sites' shifts off; unticked, our app leaves those settings alone.
- **Why:** owner, 22 November 2026: the project manager's approval is required for all attendance; Frappe HR has no
  selfie, no approval step for check-ins, takes the phone's clock and has no offline capture. Head-office staff
  need no approval, and the admin, not the code, decides who may still use Frappe HR's check-in (owner, same
  day). **Where:**
  `erpnext_drive_integrations/custom_hr/` (service, api, domain, setup, the Field Attendance Entry and Field Site
  Member DocTypes), `tests/test_custom_hr.py`, `custom_hr/integration_tests.py`.
- **Where (SOP, guide):** `docs/sop/own-check-in.md`, `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md` (P162).

### Contributor access to the test site: own key, deploy-only, never the owner's key
- **Decision:** a contributor who needs to install a branch on the test site gets their own SSH key (they send only
  the public half), bound to a dedicated account whose forced command can only deploy a branch of the public
  repository, with every deploy logged, plus access to the test host over the private network for that one port.
  The owner's personal keys are never shared. Until that exists, a maintainer reviews the branch and installs it.
- **Why:** a shared personal key cannot be revoked for one person, leaves no separate audit trail, and the test host
  holds test secrets and a restricted route to the production export. **Where:** P54, P67; asked for on
  21 November 2026 when the mobile app branch could not reach the test site.

*Where:* `docs/sop/test-site-deployment.md`, `docs/guides/operations-test-site.md`

### Tests import the real module under test
- **Decision:** unit tests may fake Frappe and external services, but not the project's own modules that the code
  under test imports; and the repository checks resolve imports of the project's own names.
- **Why:** a test that replaced `portal/combined.py` with a fake copy hid a leftover import of a function that does
  not exist, so every native app request failed with HTTP 500 on the test site (21 November 2026). **Where:**
  `tests/portal/test_mobile.py` (PR #15), P64, P68; the import check is `check_imports` in
  `tools/check_repository.py` (every import of the project's own modules, also inside functions, must name an
  existing module and name; it finds the P64 import when run on the code before its fix), rule in `AGENTS.md`.

*Where:* `docs/guides/operations-build-and-deploy.md` (no manual step: the repository check enforces it)

### The native app: owner decisions, one build guide, and a review workflow for agents (P50)
- **Decision:** the app's tabs are Today, Inbox, My HR and Menu; Chat, Mail and Drive stay separate apps and are
  not linked; every person can do in the app what their roles allow on the web. Incidents go to Raven threads the
  person chooses; approvals and their limits come from ERPNext workflows; English only for now; self check-in
  outside a site fence is refused by the server; remote wipe and at most one day of offline data; TestFlight for
  iPhones. Agents build from `mobile/BUILD-GUIDE.md` with a fixed workflow: explore, design with the data path of
  every feature, owner go, build, review agents and security review, tests, pull request, test site. Only
  vetted official plugins and skills are used (Anthropic, Expo, Callstack), read before installing.
- **Why:** owner, 22 November 2026: the app must be built like a production app, not "vibe-coded", and an
  externally written build guide contradicted the working sign-in, the one-app rule and existing modules.
  **Where:** `mobile/BUILD-GUIDE.md`, `mobile/AGENTS.md`, `mobile/README.md`, `tests/test_mobile_app.py`.
- **Where (SOP, guide):** no manual step: how the app is built; `docs/guides/phone-app.md` (P162).

### Only open work stays in the P list
- **Decision:** a P item is removed from its app list as soon as the task is completed, or becomes redundant or
  irrelevant. It leaves one line in the closed log (number, title, app, outcome, date, reason), so numbers are never
  reused; its full text stays in the git history and the work itself in the release log and this file.
- **Why:** the lists are what people work from; finished items made them long and hid what is still open. **Where:**
  `docs/p-closed.md`, `docs/p-list/`, `CLAUDE.md` (session routine, step 6); the private `tools/p_close.py`.

*Where:* `docs/sop/work-items.md`, `docs/guides/operations-work-list-and-records.md`

### Sign-in settings the ERP depends on are one setting each, and tested against authentik (P49)
- **Decision:** the approval claim's name is one setting (`APPROVED_CLAIM` in the ERP, overridable per site), and a
  test fails when the ERP provider's scope mapping, the example mappings or the test clients send another name;
  after every ERP or sign-in deployment someone signs in once in a browser with a passkey. The invitation pages' and
  e-mails' brand name and template file names are profile settings, so an installation keeps the names authentik's
  database refers to. The webmail product name comes from its existing setting. The identity stack carries
  production's tuning: PostgreSQL `jit = off`, 3 GB for the authentik server, an explicit web worker lifetime (the
  pinned default of 1000 requests), and policy caching kept off as production runs it (origin unknown; a change is a
  separate, measured decision).
- **Why:** on 20 November 2026 production's ERP provider sent a legacy claim name while the ERP required
  `cloud_approved`, and new ERP sign-ins failed for days; production's pages, templates and tuning had drifted from
  the repository. Importing production's newer pages and templates follows separately. **Where:**
  `erpnext_drive_integrations/portal/sso.py`, `integrations/authentik/`, `tools/prepare_runtime.py`,
  `deployment/stacks/identity.compose.json`, `deployment/stacks/inputs.json`, `tests/test_signin_settings.py`.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`; guide `docs/guides/sign-in.md`.

### Demo test site: the portal at `/` once signed in, and the landing page options (P63, P60 closed)
- **Decision:** on a host that is both landing page and portal (the test site), `/` shows the landing page only to
  visitors without an ERP session; signed-in people get the portal at `/`, so the address bar is as clean as on a
  production ERP host. The rename of `/place_holder` to `/ezone` (P60) is dropped as redundant. The landing page gets
  profile options for a demo (tagline, entry label, a corner badge and its colour, a flower-and-bee drawing). On the
  test site the portal shows the logo alone (larger, no company name) and the clean address `/`, through that site's
  own settings (see the next entry). The test refresh buttons sit in one row beside the logo with their dates under
  them.
- **Why:** owner, 21 November 2026: the demo site should look like a neutral product, the entry should take one
  click and read "Apps", and the address should not show an internal page name. The landing page options default to
  the production look. **Where:** `tools/prepare_ingress.py`, `tools/prepare_runtime.py`,
  `integrations/website/`, `erpnext_drive_integrations/www/place_holder.*`, `public/test-refresh.*`.
- **Where (SOP, guide):** `docs/sop/website-front-page.md`, `docs/guides/insights-and-website.md` (P162).

### A daily upstream watch reports releases and flaws; it never upgrades (P62)
- **Decision:** once a day a watch compares every pinned component (locks, image digests, host components from a
  private profile) with public sources only (GitHub releases and advisories, OSV.dev, NVD, endoflife.date, the CISA
  list of actively exploited flaws) and writes a digest into a folder on the server: a baseline, a daily digest only
  when something is new, a weekly roll-up. Each finding carries severity, whether our version is affected, exposure,
  the fixed version and a rule-based recommendation (upgrade now, schedule, ignore); the owner decides. It runs on a
  host without production credentials, as an unprivileged user, with an optional read-only GitHub token; it never
  upgrades, commits, pushes or sends messages (alerts come with P72). The version behind each pinned image digest is
  recorded in the repository, because the images carry no reliable version.
- **Why:** owner, 21 November 2026: new releases and advisories reached us only by chance (the ONLYOFFICE sheet-view
  crash of 20 to 21 November had an upstream side). An upgrade stays a normal branch, test, merge and production
  change. **Where:** `tools/upstream_watch.py`, `deployment/upstream-watch.json`, `deployment/upstream-watch.*.example`,
  `deployment/upstream-watch.example.json`, `tests/test_upstream_watch.py`, `deployment/README.md`.

*Where:* `docs/sop/upstream-findings-decisions.md`, `docs/sop/security-advisories-and-adoption.md`, `docs/guides/operations-upstream-watch-and-copies.md`

### Production and test have separate asset sets
- **Decision:** each site's look (logo, favicons, names, landing page options and the portal page's look) comes from
  that site's own private settings and assets; shared code carries no site-specific look. The portal page reads its
  site-specific look from site settings (`cloud_portal_hide_entity_name`, `cloud_portal_logo_height`,
  `cloud_portal_logo_position`, `cloud_portal_clean_root_address`); with none set it is exactly production's page. The test site sets them through an
  allow list (`erp_site_settings` in its private profile); the test-only stylesheet styles only the test refresh row.
- **Why:** owner, 21 November 2026: a change to the test site's look must never change production. A guard test
  renders the page as production sees it and checks that every site-specific part sits inside its setting.
  **Where:** `erpnext_drive_integrations/www/place_holder.*`, `public/test-refresh.css`, `tools/prepare_test_profiles.py`,
  `tests/test_portal_site_look.py`.

*Where:* `docs/sop/replace-branding.md`, `docs/guides/operations-branding-and-client-identity.md`

### Every release lists the stacks it reaches and ends with a clean drift check (P59)
- **Decision:** a map in the repository says which stacks, setup steps, live settings and restarts each file
  reaches; every pull request carries the resulting promotion plan, and a promotion is finished only when the drift
  check on production reports every stack clean for the promoted commit (also run nightly). The drift check only
  reads: each stack's recorded commit against `main`, and served pages against local files. The ERP core image's loss
  to the nightly cleanup is documented; the fix comes with P71 (build once, registry).
- **Why:** owner, 21 November 2026: a production ERP release missed the website stack, and an earlier statement that
  one ERP swap carried the fix was wrong; production stacks are promoted one by one and nothing listed what a merge
  reached. **Where:** `deployment/promotion-map.json`, `tools/promotion_plan.py`, `tools/drift_check.py`,
  `deployment/drift-check.*`, `AGENTS.md`, `.github/pull_request_template.md`, `docs/production-moves.md`,
  `tests/test_promotion_plan.py`.

  **Follow-up:** read promotion rules from the target commit so a long-lived
  checker uses the current ownership map. Treat unmapped changed files as
  unknown. Compare public bytes against the live container asset where the
  deployed stack serves the file from its image.

*Where:* `docs/sop/production-release.md`, `docs/guides/operations-release-and-promotion.md`

### Private sheet views isolate filters; every person is kept in their own view (P61)
- **Decision:** a private sheet view exists only to keep each person's filters and sorting out of everyone
  else's work. Others may see the views, and other people's cursors stay visible (they only show where someone
  is working; data is shared, the last value entered in a cell wins). The editor keeps every person in their own
  view: a create or rename that ONLYOFFICE refuses (another person in View manager) is tried again, and a notice
  with "Back to my view" shows when someone stays in the Default view or another person's view.
- **Why:** owner, 23 November 2026, after filters reached other people. The first keeper (PR #12) tried once and
  gave up, so a refused attempt left the person in the shared Default view. The crash guard of PR #12 was checked
  against the pinned build (its method names are right) and now cleans the list in place. **Where:**
  `integrations/onlyoffice/editor-wopi.ejs`, `tests/test_onlyoffice_private_views.py`,
  `tests/test_onlyoffice_sheetview_filter.py`.
- **Where (SOP, guide):** `docs/sop/file-will-not-open.md`, `docs/guides/office-editor.md` (P162).

### Security before features and deployments
- **Decision:** every production promotion, upgrade or new dependency starts with a check of the official security
  advisories and release notes of what it ships, against the pinned versions; the result is recorded in the pull
  request and the release record, and a known high or critical flaw blocks the release unless the owner accepts it in
  writing. New software is adopted only after a licence, maintenance and security-history check recorded here.
- **Why:** on 21 November 2026 releases were promoted with Frappe v16.56.0 although a high-severity advisory
  (GHSA-vwqr-4mjv-ffrm, unauthorised sending of email, fixed in 16.60.1) had been published on 19 November; it was found
  only on 22 November by the first run of the upstream watch (P62). **Where:** `AGENTS.md`, the release log, P62.

*Where:* `docs/sop/security-advisories-and-adoption.md`, `docs/guides/operations-release-and-promotion.md`

### Editor file safety: see failed saves within minutes, never lose or delete edits (P61)
- **Decision:** a five-minute watch on the editor host raises an alarm on failed saves to Drive, edits the editor
  cannot apply and parked documents, copies every parked document to a root-only recovery folder, and checks disk and
  cache; a stuck document is closed for everyone only on request, after a forced save and a rescue. No tool deletes a
  parked document or a Drive file; people are told not to delete or re-upload a file that will not open. The editor gets
  five minutes to stop, so ONLYOFFICE's own shutdown routine saves every open document; before a host reboot the editor
  is stopped first. The cache is left to ONLYOFFICE's own hourly expiry.
- **Why:** owner, 21 November 2026, after a shared workbook became unusable and edits were parked unsaved on
  20 November: a file must never be left in that state. Nothing guarantees that a save never fails; the aim is that a
  failure is seen within minutes, no edit is lost and a stuck file is recoverable without deleting it. **Where:**
  `tools/editor_safety.py`, `integrations/onlyoffice/` (runbook, systemd and settings examples),
  `deployment/stacks/editor-onlyoffice.compose.json`, `docs/production-moves.md`, `tests/test_editor_safety.py`.
- **Where (SOP, guide):** `docs/sop/file-will-not-open.md`, `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/office-editor.md` (P162).

## Engineer verification for field attendance

Configure the reporting relationship on the Field Site. An assigned engineer verifies a supervisor’s submission.
The engineer can also capture for workers assigned to that supervisor for the shift. These submissions are verified
automatically and retain the engineer’s identity and the applicable supervisor. Both paths require final approval by
a separate project manager before creating official HR Attendance. Teams without an engineer and employees who
check themselves in keep their existing workflows.

### Forward the test reset from trusted pull-request closure events (P71)

- **Decision:** An unmerged PR targeting main from a branch in this repository
  can request a test reset. The default-branch workflow passes the PR number
  to the private test workflow with a short-lived, repository-scoped GitHub App
  token. The workflow never checks out a PR or accepts credentials from it.
- **Why:** Test deployment uses a private runner. The private workflow verifies
  the closed PR and the currently deployed revision before it can restore main.
- **Dependency review:** GitHub's official MIT-licensed
  `actions/create-github-app-token` v3.4.0 was checked on 24 November 2026.
  The version is pinned to its commit. The official repository was active and
  no advisory matched in GitHub Security Advisories or OSV.
- **Where:** `.github/workflows/test-pr-close.yml`. Development was assisted by Codex.

*Where:* `docs/guides/operations-test-site.md` (no manual step: GitHub Actions restores the code when an unmerged test pull request closes)

### Keep only data refresh on the test Desk (P71)

- **Decision:** GitHub Actions restores the test code baseline after an unmerged
  test PR closes. Retire the Desk's code refresh button and its worker command.
  The one-way data refresh and its last successful refresh timestamp stay in use.
- **Where:** the test Desk, the test refresh API, and the data refresh worker.

*Where:* `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

### Private metrics and monitoring logs (P72)

- **Decision:** Run the workspace dashboard and storage on a host with spare
  memory. Use Grafana and Loki (AGPL-3.0), Prometheus, node_exporter, cAdvisor
  and Alloy (Apache-2.0). Keep the dashboard behind private HTTPS and metric
  and log storage on the monitoring network. Keep phone delivery disabled.
- **Why:** Preserve probe logs through application redeployments and use the
  same dashboard for host and container measurements. Versioned storage
  limits keep this deployment bounded.
- **Dependency review:** On 24 November 2026, official maintainers' releases,
  GitHub advisories and OSV were reviewed for the six pinned images. Grafana
  13.3.1 includes the November security fixes and does not use Elasticsearch
  or the image renderer here. Prometheus 3.16.0 is newer than the listed
  fixes in 3.11.3. No OSV commit match was returned for the six pins.
- **Where:** `integrations/monitoring/observability/`. AI-assisted by Codex.

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/operations-monitoring-and-alerts.md`

### One register of our changes to upstream apps, walked on every upgrade (P89)

- **Decision:** Keep every change we make to software we did not write in
  `docs/upstream-customizations.md`: build-time patches, overrides, overlays on
  their screens, proxy rules, objects and settings made in their admin screens,
  and workarounds for their bugs. Each entry names the upgrade action
  (re-apply, re-check or none), how to test it and the upstream issue. A pull
  request that changes or starts relying on upstream behaviour updates the
  register; an upgrade walks the entries for that app on the test site. What
  cannot be public stays in a private companion in the operations repository.
- **Why:** These changes were spread over this log, the retained record, the
  handovers and the code, so an upgrade could silently undo one, above all a
  setting made by hand that no code reproduces. A CI check that the register
  is updated is deferred until the register has settled.
- **Where:** `docs/upstream-customizations.md`, `AGENTS.md`. AI-assisted by Claude Code.

*Where:* `docs/sop/upgrade-checklist.md`, `docs/guides/operations-upstream-changes-and-posts.md`

### Upgrade checks fail loudly on a changed upstream file, image or commit (P91)

- **Decision:** A patch on an upstream file must find every line it changes exactly
  once, or the build stops (frappe_docker's Containerfile, the Insights frontend
  patch). A file we replace whole is tied to the exact upstream version it was made
  from: `integrations/onlyoffice/upstream.json` records the image and the checksum of
  its own start page, and `overlay_base` in `integrations/mail/upstream.json` records
  the upstream checksum of every webmail file the overlay replaces. The tests fail
  when the image or commit changes without the record, and two tools refresh the
  record during an upgrade (`tools/refresh_editor_original.py`,
  `tools/refresh_webmail_overlay_base.py`). The upstream watch points every app
  with a workaround at its register entries and also reads the module compose
  files, so the monitoring images are watched.
- **Why:** Before, an upstream rewording silently dropped our pins, a changed import
  left the Insights sidebar broken at runtime, and an image or commit bump alone
  passed CI while mounting our old copy over the new upstream files (register
  entries BUILD-1, INSIGHTS-1, OFFICE-1, WEBMAIL-1). The generated build files are
  byte-identical before and after this change.
- **No test-site deploy for this change, by the owner's decision (26 November 2026, public #88; recorded for
  P162):** nothing that runs changed, so a byte-identical proof of the generated build files replaced the
  test-site deploy. This was the owner's exception for this change only; skipping the test site is always the
  owner's decision, recorded in the pull request, and never the agent's.
- **Where:** `tools/prepare_erp_image.py`, `integrations/insights/patch_session.py`,
  `tools/prepare_mail.py`, the two refresh tools, `tools/upstream_watch.py`,
  `deployment/upstream-watch.json`, their tests and module READMEs. AI-assisted by
  Claude Code.

*Where:* `docs/sop/upgrade-checklist.md`, `docs/sop/production-release.md`, `docs/guides/operations-upstream-watch-and-copies.md`,
`docs/guides/operations-release-and-promotion.md`

### Retired Collabora material removed; private operational names checked like client identity (P92)

- **Decision:** The Drive and deployment READMEs describe deploying ONLYOFFICE, not
  Collabora. The test ingress rule that guarded Collabora's admin paths now guards
  ONLYOFFICE's own status page and internal interface (`/info`, `/internal`, also
  under a version prefix); ONLYOFFICE 10 has no admin panel. The automatic identity
  check (P84) also fingerprints private operational names such as the hosting
  provider's, which `docs/retained.md` no longer names; git history is left as it
  is (owner). A correction note marks the WhatsApp wrapper as planned, not built.
- **Why:** The old instructions described a retired editor, the old rule guarded
  paths that do not exist, and the public P list already replaces the provider's
  name while one public record still carried it.
- **Where:** `integrations/drive/README.md`, `deployment/README.md`,
  `tools/prepare_ingress.py`, `.client-identity-fingerprints`, `docs/retained.md`,
  register entry OFFICE-7. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/client-identity-guard.md`, `docs/guides/office-editor.md` (P162).

*Where:* `docs/sop/client-identity-guard.md`, `docs/guides/operations-branding-and-client-identity.md`

### Every public name has its own certificate; no copied wildcard (P11)

- **Decision:** The production proxy obtains a Let's Encrypt certificate for every
  public name itself. The production names use the HTTP challenge it already used
  for some of them: a port-80 challenge route with a priority above every other
  port-80 route sends each name's challenge to Traefik
  (`own-certificate-acme-validation`). The relayed test names use a second resolver,
  `letsencrypt-tls`, with the TLS-ALPN challenge on port 443
  (`tools/coolify_proxy_tls_resolver.py`), because their port-80 challenges belong
  to the test host, which renews its own certificates through the relay. The
  wildcard certificate copied onto the proxy at the November migration is removed
  once both are live. A test checks that every name using the HTTP resolver has a
  challenge route that outranks the rest, and that the relay leaves port 80,
  challenges included, to the test host.
- **Why:** The copied wildcard had no renewal: Traefik cannot issue a wildcard with
  the HTTP challenge, and the DNS host has no API it can use. While any loaded
  certificate covers a name, Traefik does not request its own, and it does not look
  at the expiry date (Traefik 3.7.20, `getUncheckedDomains`). So ERP, sign-in, Drive,
  Respond, the website and the test site would all have failed on the wildcard's
  expiry. The wildcard was once needed for the test relay. That reason is gone,
  because the relay ends TLS on production and has its own certificate per name.
  Respond's host-wide port-80 redirect also sent challenges to HTTPS, where they
  fail. Traefik's HTTP challenge handler answers only its own tokens (404
  otherwise), so two hosts cannot share port-80 challenges for one name.
- **Consequence:** Adding the resolver restarts the proxy once (about 16 seconds).
  Removing the wildcard leaves a short gap: Traefik requests the new certificates
  only once nothing covers the names.
- **Where:** `deployment/config/proxy/office-acme.yml`, `tools/prepare_test_relay.py`,
  `tools/coolify_proxy_hosts.py`, `tools/coolify_proxy_tls_resolver.py`,
  `tests/test_rebuild_templates.py`, register entry PROXY-6. AI-assisted by Claude Code.

*Where:* `docs/sop/certificate-expiry.md`, `docs/guides/operations-build-and-deploy.md`, `docs/guides/operations-monitoring-and-alerts.md`

## Sign-out moves from the applications to the Desk (P53, 27 November 2026)

- **Decision:** Help, notifications, search and sign-out leave each application's own screen and
  become one set of controls on the Desk (the portal page), at the top right, with sign-out
  last. The bar shows on the Desk home only: while an application is open it is hidden, so it
  never covers that application's own controls, and the person returns to the Desk home to
  use it. This change is the first step: the bar and sign-out. The Desk asks each open
  application for unsaved work, warns the person, tells each application to end its own
  session, and then ends the single sign-on session. Inside the Desk every application's own
  sign-out item is hidden. An application opened on its own (a direct link) shows "Back to
  home" in its place, which opens the Desk.
- **How the Desk talks to the applications:** browser messages between the Desk and the
  application's frame, answered by our own script inside that application, with the person's
  existing session. Each side checks the other's address. The ERP server gets no per-person
  keys to the other applications; each application keeps deciding what the person may see.
  The later steps (notifications, search) use the same channel.
- **Why:** One place to sign out of everything is clearer than five, and a sign-out item in
  one application suggested it ended only that application. Asking the applications first
  avoids losing an open form, document or draft.
- **Consequence:** An application whose script is older than this change does not answer and
  is not waited for (2.5 seconds at most), so the stacks can be released one at a time. The
  unsaved-work answer covers an edited ERP form, the Drive text editor, an edited DMS document
  and an open mail composer; the office editor saves by itself. The application sessions
  still end on a sign-out from the single sign-on side, the shared-browser guard and the
  idle limit as before. Desktop and phone clients are not affected.
- **Where:** `erpnext_drive_integrations/www/place_holder.html`, `public/session.js`,
  `integrations/drive/workspace.js`, `integrations/dms/cloud_session/`,
  `integrations/mail/overlay/components/cloud-session-guard.tsx`, `tests/test_desk_signout.py`,
  register entries FRAPPE-4, DRIVE-1, DMS-1 and WEBMAIL-1. AI-assisted by Claude Code.

### A person is named by the user in approvals and delegation (P110)

- **Decision (owner, 28 November 2026):** The user (the sign-in ID) is the one
  identifier for a person who acts on an approval: the sender of an item, the
  person who decides it, and each person in the list of who may receive a
  delegation. The Employee ID stays the name of the person whose attendance or
  leave it is. Lists of waiting items and the delegation calls, when they are
  built, give the sender and the possible receivers as users.
- **Why:** The phone app keeps "never delegate to the sender" by comparing the
  sender with the receivers, so both must use the same identifier (asked by the
  app's developer on #114). ERPNext records who sent and who approved by user,
  and the attendance calls already name the sender by user (`captured_by`).
- **Consequence:** Nothing changes in the code today. The list of waiting items
  in the notification service (P108) carries no sender yet; it comes with the
  detailed list and with delegation (P110).
- **Where:** no manual step: the identifier rule lives in the calls; guide `docs/guides/roles-and-access.md`. Also: `erpnext_drive_integrations/custom_hr/API.md` ("Who a person is, in
  these calls"), work item P110. AI-assisted by Claude Code.

### Chat: one left pane with a drop-down per space; only our two clients may sign in (P73, P18, P111, P53; 29 November 2026)

- **Decision (owner, 29 November 2026):** "i need a neat simple layout in chat … merge 2 panes on left into one …
  search in 2 places can be removed … clicking a space (project) will give a drop down of rooms (departments)";
  people get no settings screen in chat; and "we dont allow using chat and email on other devices. its only our
  mobile app and desktop portal both access is controlled by passkeys".
- **Layout:** a module of Element Web's own plug-in interface, mounted into the unchanged image (no file of
  Element's is replaced, and nothing has to be built): one left pane with the spaces as headings and their rooms in
  drop-downs, "People" for one-to-one chats; Element's space strip, room list (with its search box, filter chips and
  "+"), space page, settings screen and prompts are hidden; the message box says "Send a message…". Inside the
  Desk it follows the Desk's mode and font size, runs Element's own message search for the Desk's search (P53), and
  ends its session on the Desk's sign-out. Register entry CHAT-8.
- **Clients:** MAS knows exactly two clients, the Desk's chat screen and our phone app; the old-style login other
  apps use is not served; registering a new client is refused at the proxy, because MAS 1.30.0 has no setting for
  it; signing in by a code from another device is off. Register entry CHAT-9.
- **No consent page (decided through the main session, 29 November 2026):** MAS 1.30.0 asks for consent at every
  sign-in and has no setting to skip it, so the stack mounts MAS's own templates with a consent page that continues
  by itself for our two clients; the first sign-in's "import your data" page is skipped by MAS's own setting.
  Checked against the pinned image, so an upgrade fails loudly until it is redone. Register entry CHAT-10.
  Considered: a patched MAS image (a source patch to rebuild and publish at every upgrade); accepting the page until
  upstream #6199 lands; not ending the chat session on the Desk's sign-out (breaks the one sign-out).
- **Considered:** our own image of Element with patched files (more to rebuild at every upgrade, for nothing the
  plug-in interface cannot do); only settings and styles (cannot make the drop-down); our own chat screen for the
  browser (a whole chat program to keep while the phone app builds its own); another client such as Cinny (also two
  panes).
- **Where:** `integrations/chat/web-module/`, `integrations/chat/element-config.json`, `integrations/chat/configure.py`,
  `tools/prepare_ingress.py`, `deployment/stacks/chat.compose.json`, `tests/test_chat_web_module.py`,
  `tests/test_chat_stack.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/mailboxes-and-membership.md`, `docs/guides/chat.md`; no manual step: the layout is built in; only our two clients can sign in (P162).

### Chat: spaces and department rooms, no encryption, other servers off; Cameras kept apart (P73, P87, P50; 29 November 2026)

- **Decision (owner, 29 November 2026, answering four questions):**
  - **Layout:** a space per office or site, a room per department inside it, each conversation a thread inside a
    room. The company's list of spaces and rooms is private (site setting `chat_spaces`); the bot makes them.
  - **Incidents are posted in the department's room;** there is no incidents room and no incidents button in the
    phone app.
  - **A thread is archived 72 hours after its last message** (owner, 29 November 2026): shown apart, back on a new
    reply; not closed by a tick. Matrix has no archived thread; the phone app does this.
  - **Cameras stay separate from chat:** no camera events in chat. Cameras is an application of its own (P87).
- **No encryption at all** (owner): no room may be encrypted, enforced by the chat server (register CHAT-2).
  Rooms encrypted before cannot be changed by Matrix; the test chat had none.
- **Other Matrix servers** (owner): the administrator may allow or stop people chatting with people of other
  servers; it is off. A deployment setting, `CI_CHAT_CONFIGURE_FEDERATION`. Company rooms stay on our server
  either way.
- **Phone app** (owner, 29 November 2026): the bottom bar was first **Inbox, Cockpit, Chat, More**, then the
  same day **Cockpit, Tasks, Inbox, Chat, More**, opening on Cockpit. The entry "the phone app has five places"
  (P50, P121) is the record; this entry does not repeat it.
- **Who is in which space and room** (owner, 29 November 2026: "yes", with the designation levels of P121): a
  site's people from the field sites they are assigned to, head-office people from their employee record, rooms
  by department; top management in every room, a department head in their departments' rooms everywhere, a
  project manager in every room of their projects' spaces; designations without a login in nothing. The table is
  in `erpnext_drive_integrations/chat_rooms/README.md`.
- **Where:** `integrations/chat/configure.py`, `erpnext_drive_integrations/chat_rooms/`, `tools/prepare_ingress.py`,
  `tools/prepare_test_profiles.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/sop/cameras.md`, `docs/guides/chat.md`, `docs/guides/cameras.md` (P162).

### Alerts in the native app: Google's messaging library, and every word written by the app (P50, P108)

- **Decision:** The native Android app receives alerts through Firebase Cloud Messaging
  (`firebase-messaging` 26.0.2), the messaging part only: no analytics, no crash reports,
  no advertising ID. There is no settings file in the project and no build plug-in for it;
  the four values the library needs are private build properties, as the server address
  is. A signal carries a kind and short fields only. Every word an alert shows is a fixed
  sentence in the app (`core/Alerts.kt`); nothing the app shows is ever taken from a signal, and
  an unknown kind is dropped. The server must send data-only signals: one that carries a
  ready-made notification text is shown by Google's library itself while the app is in
  the background, without asking the app. The phone remembers a short fingerprint of each
  waiting reference (at most 500) so it can count and remove, never the reference. A
  phone without its key shows no alert. An alert decides nothing: a
  tap opens the app, which asks for the fingerprint first. A lost key removes every alert.
  The phone asks Google for a delivery address only when the app asks for one.
- **Why:** An Android app that is closed can only be reached through this service; the
  earlier app used the same service through a packaged library. Writing the words in the
  app means a wrong or forged signal cannot put a name or an amount on a locked phone.
  Leaving out the settings file keeps a deployment's identity out of this repository and
  removes one build tool.
- **Consequence:** The library makes its own connection to Google, the one exception to
  "the app talks to one server". Google learns that the app is installed on a phone,
  when a signal is delivered, and the signal's short fields: its kind, a short code for
  the sort of thing (payment, attendance ...) and the server's mark of the waiting thing:
  32 characters made with a key of the server's own, different for every person, that say
  nothing by themselves (the owner's shapes of 28 November 2026; before that the signal
  carried the document's type and name). The phone finds the thing behind a mark in the
  server's "what waits for me" list.
  A "decided elsewhere" signal that gets lost leaves a count too high until the real
  Inbox sets it right (not built yet). The fingerprint match is known to the phone only;
  the server gets no proof of it (open with the owner). Phones without Google services
  get no alerts this way. The merged app also
  carries the library's own permissions (network state, wake lock, receiving messages).
- **Checked:** version published 11 November 2026 (older than two weeks); all 63 resolved
  library versions asked in OSV on 28 November 2026, none used by the app has an open
  advisory; every one has its checksum in `gradle/verification-metadata.xml`, recorded by Gradle at
  the first download and not compared with a second source.
- **Where:** `mobile-native/core/.../Alerts.kt`, `mobile-native/app/.../AlertCenter.kt`,
  `AlertsScreen.kt`, `tests/test_mobile_native.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### Native app: the approval's full page also while the phone is in use, by the person's own switch (P50, P108)

- **Decision:** The native Android app asks for `SYSTEM_ALERT_WINDOW` ("display over other
  apps"). It is used for one thing: when an approval rings while the phone is unlocked and
  in use, the app opens its own full page (`RingActivity`), the same page a locked phone
  shows. Only where the person switched it on in the phone's settings; the Alerts screen
  says what happens without it and leads to the switch. The app draws no window over any
  other app. Decided by the developer on 28 November 2026: both, according to the phone.
- **Why:** Android shows an app's full page by itself only on a locked or dark phone; on a
  phone in use it shows a banner. People who decide approvals asked for the full page in
  both cases. On current Android an app may open a page from the background only in a few
  cases; this switch is the one a person can give an app.
- **Consequence:** Phones without the setting (phones with little memory) and people who
  leave it off get the banner, which rings and carries Approve, Reject and Remind. The
  page shows fixed words only and decides nothing. It opens only for an approval the phone
  did not know yet or a reminder the person asked for, never during a call, at most once
  a minute, and its buttons answer only after a moment. The store may ask for a reason
  for this permission at release. A repository test holds that nothing is drawn over other apps.
- **Where:** `mobile-native/app/.../AlertCenter.kt` (`onTop`, `inUse`, `show`),
  `AlertsScreen.kt`, `AndroidManifest.xml`, `tests/test_mobile_native.py`. AI-assisted by
  Claude Code.
- **Where (SOP, guide):** `docs/guides/notifications-and-phone-alerts.md`; no manual step: each person sets it in the app (P162).

### One always-visible top bar on the Desk; applications only inside the Desk (P111, P112, P114, P115, P116)

- **Decision (owner, 28 November 2026):** The Desk gets one always-visible top bar in place of the
  auto-hiding menu and of the small bar at the top right (P53 step 1). From the left: the brand icon
  (full screen), the applications in a strip that scrolls inside its own space, on the test site the
  refresh button, then search, notifications and the person's button (a squarish button with the
  initial) whose menu holds About, font size, mode (light, dark, automatic) and Sign out.
- **Universal search and notifications:** one of each for all applications. The Desk asks the business
  system directly and every other application through that application's own page, with the person's
  own session there; an application answers with titles and paths only, and the Desk opens a path only
  inside the application that named it. Applications not opened yet are loaded hidden at the first
  search. A hidden application can never take the person to a sign-in page (found on the test site).
- **About** shows our application under the name the business system installs it
  (`erpnext_drive_integrations`, P113) with its version and the link to this repository, the installed
  Frappe applications with versions, and the other applications with the versions we pin
  (`tools/about_components.py` writes that list from `deployment/upstream-watch.json`; a test fails
  when they differ). The Unformat mark in About is written into the page and not read from the assets
  folder, so it stays whatever branding a deployment sets.
- **Inside the Desk the applications give up their own header band** (the bar takes its place):
  Drive's blue band (P115), the DMS's green band and logo (P114; Paperless-ngx stays named with its
  version in its own left pane and in About; the band's Upload button is not replaced). Drive also:
  Preferences beneath Deleted files, the "open side bar" button left of the view buttons, Spaces as
  the first screen, and a space's top level shown like a folder (the large tile hidden, its
  three-dots menu beside the name). The business system hides its own search, notification and help
  rows. A help entry that is only a link to online documentation is removed.
- **Applications are not opened on their own (P112):** the proxy sends a person's page visit to an
  application's own address (a GET with `Sec-Fetch-Dest: document`) to the Desk, which opens the
  application at the same place (`/place_holder#drive:/files/...`). Only listed page addresses are
  redirected; what programs and outsiders use keeps answering (sync clients, mail programs, the phone
  application, editor and sign-in callbacks, public share links, webmail's pop-out windows). A
  deployment can switch the rule off (`apps_only_inside_desk`).
- **Mail inside the Desk has one left pane (P116):** the narrow first pane is not drawn as a pane; its
  five entries (mail, calendar, contacts, settings, add) sit in one row beneath the account name, its
  notification, keyboard-shortcut and account buttons are hidden (the shortcuts keep working), and the
  folder pane cannot be folded. On the calendar, contacts and settings pages, which have no folder
  pane, the row lies across the top. Wide screens only; on a phone the webmail keeps its own layout.
- **Not in this change:** the chat screen inside the Desk (it still opens in its own tab, because its
  sign-in pages refuse frames); the mode inside Mail, Drive and the editor, and font size inside the
  editor; search and notifications from Mail. "Back to home" in the applications
  (P53) stays in the code for a deployment that switches the redirect off.
- **Consequence:** The site settings for the Desk logo's height and position no longer change
  anything (the logo sits in the bar). The older tests of the two-column menu are replaced by
  `tests/test_desk_top_bar.py`. Font size uses the browser's page zoom inside each application.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`. Also: `erpnext_drive_integrations/www/place_holder.*`, `portal/desk.py`,
  `portal/components.json`, `public/session.js`, `integrations/drive/workspace.js`,
  `integrations/dms/cloud_session/`, `integrations/mail/overlay/components/cloud-session-guard.tsx`,
  `tools/prepare_ingress.py`, `tools/about_components.py`, register entries FRAPPE-5, FRAPPE-7,
  DRIVE-1, DMS-1, WEBMAIL-1 and PROXY-7. AI-assisted by Claude Code.
- **Replaced in part:** the universal search by "Each application's own search again; the Desk keeps no search box" (30 November 2026), and the bell by "The brand icon is the Home button; no full screen, no bell" (29 November 2026), notifications moving into the Inbox (P121). The bar itself stands.

### The applications' left panes inside the Desk; chat inside the Desk; one mode for all (P111, P114, P115, P116)

- **Decision (owner, 28 November 2026, after a look at the test site):**
  - **Business system (every Desk application):** My Settings, Manage Dock and Reload leave the user menu at
    the bottom left and sit just above Edit Sidebar in its style; each runs the framework's own action. The
    user button is not drawn when nothing else is left in its menu. Insights' left pane has no Collapse button.
  - **Drive:** the left pane has no fold button; the Preferences page keeps a left pane (Drive draws that page
    without one, so a copy of the pane stands beside it); the three dots of a space's top level are an element
    of the path line itself and open Drive's own menu at that place (placed by coordinates before, they sat
    wrong and stayed behind when the pane changed width).
  - **DMS:** no fold button and a narrower left pane (204 px); "Manage" and "Administration" are drop-downs
    whose entries open beneath them, "Attributes" keeps the drop-down Paperless gives it, Dashboard and
    Documents are untouched; the last line names Paperless-ngx and its version without a link.
- **The chat screen is an application inside the Desk** (asked for on 28 November). This reverses the choice
  made with the chat screen (P73): it opened in its own tab and refused every frame, because its sign-in
  passes through pages of the chat sign-in service that forbid frames. The proxy now lets the chat screen and
  those sign-in pages be shown inside the Desk and inside no other page (`frame-ancestors` names the Desk
  alone), and a page visit to the chat screen's own address goes to the Desk (P112).
- **One mode for all:** the Desk's choice of light, dark or automatic now reaches Mail (its own theme
  setting), Drive (its theme, with one reload of Drive per change and never while a file is open in an
  editor) and the DMS, besides the bar and the business system. The Desk repeats font size and mode shortly
  after an application loads, because some start listening a moment later.
- **Mail answers the Desk:** search (JMAP search with the person's session; a result opens that message) and
  the bell (the number of unread messages in the inbox).
- **Not done then (done on 29 November 2026, see "Drive, the DMS and the editor after the owner's look"):**
  the mode inside the office editor. Its header, strips and sheet headers were built on fixed light greys by
  earlier decisions ("always the light theme"); a dark editor means redoing those colours. The Cameras application is not built.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`. Also: `public/module-header-20261115.js`, `public/session.js`, `www/place_holder.*`,
  `integrations/drive/workspace.js`, `integrations/dms/cloud_session/session.js`,
  `integrations/mail/overlay/components/cloud-session-guard.tsx`, `tools/prepare_ingress.py`; register entries
  FRAPPE-5, DRIVE-1, DMS-1, WEBMAIL-1, CHAT-7, PROXY-7. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/drive-and-work-photos.md`, `docs/guides/mail.md`, `docs/guides/chat.md`, `docs/guides/documents-dms.md`; no manual step: screen behaviour inside the Desk (P162).

### Drive, the DMS and the editor after the owner's look (P111, P53; 29 November 2026)

- **Decision (owner, 29 November 2026, after looking at the test site):**
  - **Drive:** on Preferences the open entry keeps Drive's own look under the mouse (its icon disappeared);
    our copy of the left pane folds where Drive's own pane does (below 640 px); on a narrow screen the spaces
    are compact rows (Drive's table view) instead of big tiles, while the computer keeps its view.
  - **DMS:** Manage, Attributes and Administration are one group of three drop-downs with the same indent,
    spacing and arrow (Attributes had a round "+"); no icons in Attributes; "Paperless-ngx v…" is plain text
    at the foot of the pane, without the round (i) and its "check for updates" box (update checks stay off:
    our upstream watch does that job).
  - **The office editor follows the mode** ("apps are not respecting dark mode"). This reverses "always the
    light theme" (P42): light keeps the agreed greys exactly; dark uses ONLYOFFICE's dark theme, with the
    editor's own dark colours where we had fixed greys, so the strip's icons stay visible (the reason dark
    was refused on 18 November). The document page itself may stay white, as in ONLYOFFICE's own dark theme.
  - **Search (P53):** Drive and the DMS tell the Desk when they are ready and run their own search when the
    Desk asks: Drive's results page, the DMS's documents list with the words as its full-text query.
- **Where:** `integrations/drive/workspace.js`, `integrations/dms/cloud_session/session.js` and
  `middleware.py`, `integrations/onlyoffice/editor-wopi.ejs`; register entries DRIVE-1, DMS-1 and OFFICE-1.
- **Where (SOP, guide):** `docs/guides/drive-and-work-photos.md`, `docs/guides/documents-dms.md`, `docs/guides/office-editor.md`; no manual step: screen behaviour inside the Desk (P162).

### The brand icon is the Home button; no full screen, no bell (P111, P121; 29 November 2026)

- **Decision (owner, 29 November 2026):** the brand icon at the left of the Desk's bar "will act as Home button":
  it minimises every application and shows the Desk's home. Full screen is "not required anymore", so the bar
  has no full-screen button and the user menu none either. The house icon at the start of the application strip
  goes, since the brand icon does its job. Search stays in the bar.
- **The bell leaves the bar:** alerts and notifications move into one Inbox, which becomes the Desk's home (P121).
  Until the Inbox is built the Desk still collects every application's notifications, but shows them nowhere.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`. Also: `www/place_holder.html`. AI-assisted by Claude Code.

### Our own copies of everything we pin, and a licence hold (P124)

- **Decision (owner, 30 November 2026):** we keep our own copy of exactly what we run from every upstream project,
  so a rebuild does not depend on the publisher still serving it ("option C"). `tools/upstream_copies.py` reads the
  upstream watch's inventory and copies every image pinned by digest (the index and our platform's manifest, config
  and layers), the source of every component pinned by commit with its licence files, and the release files the ERP
  build downloads (frappe-bench, Node.js, Yarn), checking every byte against the publisher's digest or checksum. It
  runs daily on the test VM into a content-addressed store that is synced to a versioned RustFS bucket the job
  cannot purge, and in a GitHub Actions run of the private repository that pushes the same copies to a private
  container registry (images keep their digest). Copies are never removed. The servers keep downloading from the
  publishers; switching them to our copies for every deploy ("option D") is left for later, per app, because it makes
  the copy store part of every production deploy.
- **Decision (owner, 30 November 2026):** if an upstream changes its licence in a way that affects us, we stay on the
  last version under a suitable licence and part ways with them. `deployment/licence-policy.json` lists the licences
  we accept, by strength. The watch compares the licence of the version we pin with the default branch and the newest
  release: a licence not on the list is an urgent **hold**; a stronger copyleft goes to the owner to review. A
  recorded hold makes the tests fail if the pin moves past its last suitable version.
- **Why:** a plain GitHub fork is manual, sits on the same platform as the original, and copies only the source,
  while we deploy images and release files. Deleted projects, takedowns, suspended accounts, removed images (the 2025
  Bitnami removal) and licence changes have all broken other setups. Nothing new is adopted: the copy tool uses only
  Python's standard library and the registries' public API; the bucket upload uses the backups' pinned AWS CLI image
  and storage hardening. Measured on 30 November 2026: the 20 digest-pinned images are 4.2 GB to download.
- **Where:** `tools/upstream_copies.py`, `tools/upstream_watch.py`, `deployment/licence-policy.json`,
  `deployment/upstream-copies.service.example` and `.timer.example`, their tests, `docs/sop/upstream-copies-restore.md`,
  `docs/sop/upstream-licence-change.md`, `docs/disaster-recovery.md`. AI-assisted by Claude Code.

*Where:* `docs/sop/upstream-copies-restore.md`, `docs/sop/upstream-licence-change.md`, `docs/sop/quarterly-recovery-check.md`, `docs/guides/operations-upstream-watch-and-copies.md`

### Apple users: Apple Passwords until the Apple app, then one key per device (P82, P50)

- **Decision (owner, 30 November 2026):** Android keeps the signed APK we host, with the sign-in key created inside
  ERP Mobile. On Apple devices, Apple Passwords holds the keys for now: every Apple user is put in the Apple exception
  group (no longer kept small) until the Apple version of ERP Mobile exists. That app will create one key per device,
  on the iPhone and on the iPad, each in the device's secure hardware and marked this-device-only, locked to the
  biometrics enrolled at sign-up and checked with Apple App Attest; each device is approved by the admin, so an iPad
  can sign in by itself without the phone. When a person has set up the app, the admin takes them out of the group
  and their Apple Passwords key is refused.
- **Decision (owner, 30 November 2026): two devices, tablets on request.** Each person has one phone and one
  computer; the newest sign-in of a kind ends the older one. A tablet, Android or iPad, is enrolled only on request
  and approved by the admin, with a key of its own that signs in that tablet only: it cannot sign in a computer by
  QR, the phone or any other session. Until the Apple app exists, the Apple group keeps its extra tablet session,
  because Apple Passwords keys cannot be tied to one device.
- **Why:** no Apple app exists yet, and an Apple user outside the group could not sign in at all. Apple Passwords
  keys copy to every device on the person's Apple ID and can be shared, so one phone per person cannot be enforced for
  them: this is accepted until the Apple app, which keeps each key in one device as the Android app does. The group is
  the switch that moves people off Apple Passwords one by one.
- **Where:** SOP `docs/sop/sign-in-groups.md`, `docs/sop/device-and-session-review.md`, `docs/sop/how-we-use-the-system.md`; guide `docs/guides/sign-in.md`. Also: `docs/sop/how-we-use-the-system.md`; the work items P82 and P50. Nothing changes in the sign-in
  configuration. AI-assisted by Claude Code.

### One alert inbox for the admin (P72, P53)

- **Decision:** Every check on every server reports to one inbox in ERP (the System Alert record and the
  `/admin-alerts` page) through one sender, `tools/send_alert.py`, with a token per server (source); ERP keeps
  only each token's SHA-256 in site config. Each problem has a key, so a repeat updates one record, a passing
  check resolves it and a new failure reopens it. Who is an admin comes from site config (`cloud_alerts.role`),
  defaulting to System Manager, because ERP roles are not mapped from sign-in groups. The admin reaches the
  inbox through an **Alerts** entry on the Desk with the unread count, not an inline widget, because the Desk is
  an app-frame shell: each entry opens a page in the frame. Critical alerts are mailed at once (and their
  resolve; at most once an hour per alert, so a flapping check cannot flood the mailbox), everything still open is summarised in one mail a day, and when ERP cannot be reached the sender
  mails a critical alert directly through the host-check mail sender. The token travels in `X-Alert-Token`,
  because Frappe refuses any request with an unknown two-part `Authorization` header before a guest method runs.
  Stage 2 wires the existing checks to the sender and opens a narrow proxy route for the report method only.
- **Why:** owner, 26 November 2026: alerts nobody watches are no alerts, and the admin is the one who acts. One
  inbox with one record per problem avoids a mail per check run; the direct fallback covers the case where the
  inbox itself is down.
- **Where:** `erpnext_drive_integrations/admin_alerts/`, `erpnext_drive_integrations/www/admin_alerts.*`,
  `erpnext_drive_integrations/www/place_holder.py`, `tools/send_alert.py`, SOP F5. AI-assisted by Claude Code.
- **Replaced in part on 29 November 2026** by "One Inbox is the home of the Desk and the phone" (P121): there is no Alerts entry on the Desk; alerts move into the Inbox, and until then `/admin-alerts` is opened directly. The rest of this entry stands.
- **Where (SOP, guide):** `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/operations-monitoring-and-alerts.md`

### Every check reports to the alert inbox (P72, stage 2)

- **Decision:** every existing check runs through the alert sender in its systemd unit, with its own command
  unchanged after `/usr/bin/python3 /opt/cloud-alerts/send_alert.py run --if-configured --key ... --`: boot check
  and restart watch (rendered by `tools/render_host_checks.py`), HTTPS and certificate probe, backup and
  restore-drill monitors, drift check, editor file safety watch and upstream watch; since main was merged in
  (30 November 2026) also the office editor check (P80) and both steps of the upstream copies job (P124). Keys and
  severities are in the
  module README; drift (exit 2) is a warning and a drift check that could not run is critical; an upstream
  "upgrade now" (exit 2) is critical through a new `--critical-exit` option. `--if-configured` makes the sender
  replace itself with the check when `/etc/cloud-alerts/config.json` is absent, so a server without the sender set
  up runs its checks exactly as before; the sender file and the `cloud-alerts` group are still installed on every
  server first, because the units name them. The config is 0644 without secrets; the token file is
  0640 root:cloud-alerts, and the two units that run as a dynamic user get `SupplementaryGroups=cloud-alerts`
  (`ProtectSystem=strict` already leaves `/etc` readable, so no `ReadOnlyPaths` is added). The backup and
  restore-drill monitors drop `PrivateNetwork`, which would cut the sender off, and the three monitors' start
  timeouts grow to leave room for the sender and its fallback mail.
- **Route:** servers reach the report method over the tailnet only. Production: one POST-only router for the report
  path on the private entry point `mailprivate` (the one the mail routes already use, bound to the tailnet
  address), to the ERP service the other ERP exception routes use, identity and Authorization headers removed, no
  sign-in gate, above the other ERP exception routes; the public entry point keeps the ERP behind the gate, and a
  test fails if any route file serves the path elsewhere. Test site: its ingress has only the public entry point,
  so the smallest change consistent with its other private-only routes (the ONLYOFFICE status pages and the mail
  admin) is the same router limited by the existing `private-admin` allow list (tailnet range and localhost).
  Because the test site's public names are relayed from production, the ingress now refuses a profile whose relay
  source lies inside those private networks; otherwise every private-only test route would be public through the
  relay.
- **Why:** owner, 26 November 2026: alerts nobody reads are no alerts. Wrapping each unit keeps every check's own
  behaviour and journal output, adds the inbox in one place, and needs no change to the checks themselves. The
  dynamic-user units cannot read the root-only SMTP password of the fallback mail; giving that dedicated alert
  account's password file to the `cloud-alerts` group is left to the owner per server.
- **Where:** `tools/send_alert.py`, `tools/render_host_checks.py`, `integrations/monitoring/*.service`,
  `deployment/drift-check.service.example`, `deployment/upstream-watch.service.example`,
  `integrations/onlyoffice/editor-safety.service.example`, `deployment/cloud-alerts.example.json`,
  `deployment/config/proxy/cloud-alert-report.yaml`, `tools/prepare_ingress.py`, register entry PROXY-7,
  `erpnext_drive_integrations/admin_alerts/README.md`, SOP F5. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/operations-monitoring-and-alerts.md`

### Every upstream finding gets a decision; the watch reads what the NAS really runs (P130)

- **Decision (owner, 30 November 2026):** every finding of the upstream watch that asks for action (hold, upgrade
  now, schedule) gets a written decision in `docs/upstream-findings.json` within `decide_within_days` (a profile
  setting, 7 by default, 1 to 30): not affected, false positive, upgrade (with its P item), wait (with a P item and an
  until date), or a risk accepted by the owner in writing. The digest shows the decision beside the finding; one
  still without a decision after the set days is an `ALERT` line and a warning in the alert inbox. The watch reads the
  TrueNAS server's own version and update state and every app's installed and latest version over its API
  (`tools/truenas_versions.py`, JSON-RPC over a websocket, a read-only key, the certificate pinned), and uses them
  instead of the versions typed into its profile; the updates TrueNAS offers become findings too. Advisories that name
  bare pre-release labels ("alpha.79") are completed from the project's tags before they are compared.
- **Why:** on 30 November 2026 the NAS showed updates for RustFS and Tailscale. The watch had reported RustFS's
  1.0.7 and seven advisories since 26 November, under "Schedule", and nobody had decided them; it was silent on
  Tailscale because its profile said 1.104.7 while the NAS ran 1.104.2 (before the fixes of TS-2026-014 to 017).
  Only "upgrade now" was raised at session start; the rest piled up (68 open). The seven RustFS advisories were
  fixed in 1.0.0 pre-releases: not affected once the labels are read.
- **Where:** `tools/upstream_watch.py`, `tools/truenas_versions.py`, `docs/upstream-findings.json`,
  `deployment/upstream-watch.service.example` and `.example.json`, `tests/test_findings_decisions.py`,
  `docs/sop/upstream-findings-decisions.md`. Nothing new is adopted: Python's standard library and TrueNAS's own
  API. AI-assisted by Claude Code.

*Where:* `docs/sop/upstream-findings-decisions.md`, `docs/guides/operations-upstream-watch-and-copies.md`

### Native app sign-in on the server: its OAuth client made by code, the app link file, GET reads, 403 without access (P134)

- **Decision (owner's "go", 30 November 2026, on the app developer's list of server needs in PR #200):**
  1. **The app's OAuth client is made by code** from the private profile (site config `cloud_native_app`:
     `client_id`, `package`, `fingerprints`, `link_path` default `/app/signed-in`), after every migrate and every
     test-copy bootstrap, and put back when changed by hand: public (no secret at the token endpoint), Authorization
     Code, scopes `all openid`, no consent page, one redirect URI `https://<the site's host><link_path>`. Its ID
     counts as one of `cloud_native_mobile_clients`, so `portal/mobile.py` binds its tokens to the browser's sign-in
     session and requires PKCE S256 as for every native client. The return link's host is always the site's own.
     **Usable only when its tokens are accepted** (review of #217, 1 December 2026): the working return link and no
     consent page only while `cloud_native_mobile_enabled` is on and P38 does not block the app. Otherwise the migrate
     puts it into P38's blocked state (an `urn:blocked:` return link, consent page on): with native sign-in off, with
     `under_test` on production (P38; a marked test copy opens it after every refresh), or when someone blocked it by
     hand (kept). A client this module made that the profile no longer names is blocked the same way. Why: the
     earlier version undid P38's block of an app under test and could leave a live client whose tokens nobody binds.
  2. **`/.well-known/assetlinks.json`** answers the app ID and its signing-key fingerprints to anyone, GET only, and
     404 without them. Frappe 16 answers every `/.well-known/` path itself, so the proxy lets exactly that path and
     method past the sign-in gate and rewrites it to our function; nothing broader is opened.
  3. **The app's token reaches `/api/method/…` by GET and POST** through the existing Bearer route (a token and
     nothing else, checked by `portal.mobile.check_access` before Frappe sees the request). It already did; the
     reading calls (`bootstrap`, `team`, `entry`, `my_records`) now say GET and POST explicitly, saves stay POST.
  4. **`bootstrap` refuses an account that may not use the app** (no site of its own, not the attendance manager,
     no active employee record) with 403 and the code `no_access`.
  5. **`team_photo_required`, a Field Site setting, on by default** (the careful default): off, a worker marked
     present needs no photograph. `bootstrap` gives it per site and the capture and the submission follow it.
  6. **A site with one shift no longer fails `bootstrap`**: it asked for the empty shift slot
     (`shift_details(doc, None)` passed its check and `frappe.get_doc('Shift Type', None)` failed), and with it the
     sign-in. Now only the site's shifts are listed and `shift_now` is null for a site without one; a shift that is
     not the site's (also none) is refused with `not_a_site_shift`.
  7. **The sign-in's length is not a Frappe setting:** access tokens last one hour (oauthlib's default, not
     configurable in Frappe 16.60.2), refresh tokens until revoked. Documented, not patched. Ours end when the
     browser sign-in is signed out or the account disabled, and (owner's "go", 1 December 2026) **at the latest at
     the maximum age of a native sign-in**: counted from the sign-in in the browser, not from the last refresh; an
     owner's setting (Native Sign-in Settings, System Manager only, changes kept in its versions), **30 days by
     default, 1 to 90**, checked on save and read at every check, so a change applies to existing sign-ins. Past
     it a refresh is refused with 401 and the code `sign_in_expired`, that token pair is revoked and committed
     before the refusal, and the minutely cleanup revokes the sign-in's other tokens; the app signs in again
     through the browser and authentik. Why 30 days: the app asks for the fingerprint at every opening and an unused
     phone key is removed after 7 days, so the age is only a backstop (also for an authentik session that just runs
     out, which the ERP never hears of); 30 days is a browser sign-in about once a month, which suits sites without
     signal. It applies to every approved native client. Sign-ins made before this change count from their latest
     token's time (never earlier than the real sign-in). **The age counts from the passkey** (review of #217): from
     the browser session's own sign-in (`sessions.created`), not from the app's authorization, which "Skip
     Authorization" makes silent and would otherwise give a fresh 30 days without a passkey. A browser session older
     than the age gives no code: it is ended on this site and the person is sent to the passkey first. The refresh
     check covers `/api/method/`, `/api/v1/method/` and `/api/v2/method/`. The app must not rely on the `id_token`:
     Frappe signs it with HS256 using the client secret, which a public app does not have.
- **Why:** without the client and the link file the app cannot finish signing in; without the 403 the app cannot
  tell "not allowed" from "server unreachable"; the photo requirement is the admin's choice per site; the one-shift
  fault would have stopped every sign-in at such a site. The client is code, not a hand-made record, so a refresh
  of the test copy or a rebuild gives the same client.
- **Where:** `portal/native_app.py`, `portal/mobile.py`, `portal/hooks.py`, `operations/bootstrap.py`,
  `mobile_push/doctype/native_sign_in_settings` (the maximum age), `tests/portal/test_mobile.py`,
  `deployment/config/proxy/cloud-native-clients.yaml`, `tools/prepare_test_profiles.py`,
  `deployment/test-runtime.example.json`, `custom_hr/api.py`, `custom_hr/service.py`, `custom_hr/domain.py`, the
  Field Site, `custom_hr/contract.py` (fingerprint renewed; additive), `tests/portal/test_native_app.py`,
  `tests/test_native_bootstrap.py`, the portal and custom-hr READMEs, `custom_hr/API.md`, register FRAPPE-14 and
  FRAPPE-32, `docs/sop/native-app-link.md`. No new library. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/native-app-link.md`, `docs/guides/phone-app.md` (P162).

### Native app: the five places, Tasks, HR and Chat screens, and settings instead of fixed values (P50, P121, P73)

- **Decision (owner, 29 November 2026; built 30 November 2026):** the native app's bar is Cockpit, Tasks, Inbox,
  Chat, More and opens on Cockpit; Mail and HR are under More, which is in three groups. A mail alert opens More,
  Mail. A real build shows none of the unfinished places and no made-up count.
- **Decision (developer, 30 November 2026): operational choices are settings, not code.** The developer decides
  only the application and business logic; every operational procedure (who signs what with a fingerprint, counts,
  time windows, what is shown as waiting, chat posting and pinning, modules on or off, the lock's numbers within
  hard limits) is a setting the admin configures on the server. The app reads one `settings` object from
  `bootstrap` and keeps the defaults in one place (`core` `AppSettings`); a missing, wrong or out-of-range value
  never crashes it and is never used. Fixed in the app whatever the settings say: every approval and every decision
  for someone else is signed with the fingerprint; the lock stays within 1 to 30 minutes away, 3 to 10 misses and
  1 to 24 hours without a connection (a value outside goes to the nearest limit).
- **Built against stand-ins (test builds only), on the owner's drafts:** Tasks on #169's rules (one test per row of
  its path table), Chat on #171's layout (spaces, department rooms, conversations archived after 72 hours,
  "Make a task" for managers), HR (leave with its rules, my attendance, payslips hidden until asked, holidays).
  Every new save carries a request ID kept across retries; after a lost answer the form is locked to "Try again"
  or "Discard".
- **Why:** a change of mind by the admin must not need a release, and the same app must fit another company. The
  rules module is tested on the computer's Java but runs on the phone's: `LocalDate.EPOCH` passed every check and
  crashed on a phone, so a test now refuses parts of Java that Android lacks.
- **Owner's review (30 November 2026):** the lock's defaults are the owner's numbers of 27 November (3 minutes
  away, 5 misses, 12 hours without a connection), within the hard limits above. A new task's due date is a fixed
  rule (today or later, the server's `check_due_for_new`), not a setting: B52 was removed. "Make a task" from a chat
  message (B40) is `managers` or `nobody`, one task per message.
- **Consequence:** the server parts are still open: `bootstrap.settings`, the calls to apply for and cancel leave,
  the room flags and the manager level for chat, sign-in (P105 part 4). The task calls with `request_id` are on
  main (#202); connecting the screens to them is the next piece. No new library
  was added, so there is no new advisory check.
- **Where:** `mobile-native/` (`core` `AppSettings`, `Tasks`, `MyHr`, `Chat`, `Lock`; `app` `AppFrame.kt`,
  `TasksScreen.kt`, `HrScreen.kt`, `ChatScreen.kt`, `SettingsPreview.kt` and their stand-ins and tests),
  `tests/test_mobile_native.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** no manual step: the app's own screens and settings; `docs/guides/phone-app.md` (P162).

### A team mark with a made-up location is refused like the own check-in (P136)

- **Decision (owner, 30 November 2026; security fix):** a supervisor's or engineer's team mark (`save_capture`, and
  a team photograph sent to the face capture queue, `face_capture`) whose phone marks the location as made up
  (`mock_location`) is refused with the same sentence and code (`mock_location`) as the own check-in, correction
  and check-out, and the site's approvers and the attendance managers get the note "Team attendance refused: the
  phone of <the capturing person> reported a made-up location while marking <the worker>". The note is written by
  the same background job, queued at once, so it survives the refusal; the call itself is undone like any refusal.
  The person whose phone it was never gets the note. The face queue's own recording of a stored capture is not
  checked again: its place was validated when the capture arrived.
- **Why:** only `self_capture`, `self_correct` and `self_checkout` read the flag. The native app sends it on a team
  mark too and tells the supervisor that the server refuses it, so a faked place on a team mark was kept as if it
  were real and nobody learnt of the attempt.
- **Where:** `custom_hr/service.py` (`capture`, `made_up_location`, `note_made_up_location`), `custom_hr/face_queue.py`
  (`add`), `custom_hr/integration_tests.py`, `tests/test_own_check_in.py`, `custom_hr/API.md`, the module README,
  `docs/sop/attendance-approval.md`. No new library. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/team-capture.md`, `docs/sop/attendance-approval.md`, `docs/guides/field-attendance.md` (P162).

### The restore drill waits for the real database server (P132)

- **Decision (owner's go, 30 November 2026):** the drill's throwaway database counts as ready only when it answers
  over TCP on its own loopback, because the official PostgreSQL and MariaDB images first run a setup server that
  answers on the Unix socket only and is then stopped. An import that is cut off anyway is tried once more in a fresh
  container. The report keeps the import tool's error lines (values in quotes or after "=" masked, DETAIL lines with
  row values left out, at most 20) and records a failed import with its exit code, so the drill report says why
  instead of ending in a traceback.
- **Why:** the drill of 29 November 2026 failed: the identity database's throwaway container lived three seconds and
  psql exited 2 (connection lost). The same backup, and the latest, restore cleanly (230 tables, three tries each,
  checked on the test VM with the read-only key on 30 November). The drill had answered "ready" from the setup
  server, and discarded psql's error output, so the cause was not visible.
- **Where:** `integrations/backup/restore_drill.py`, `tests/backup/test_backup.py`, the backup README. AI-assisted by
  Claude Code.

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/quarterly-recovery-check.md`, `docs/guides/operations-backups-and-recovery.md`

### Face attendance agreement, version 3, and the supervisor's face data (P135)

- **Decision (owner, 30 November 2026):** the MD's design for offline face attendance stands, and the legal point is
  settled. Face attendance is part of attendance and a precondition of the employment, so the worker cannot withdraw
  it. The worker is still told in full and accepts the agreement themselves at registration, and the acceptance is
  recorded. The agreement (`docs/sop/face-attendance-agreement.md`) becomes version 3:
  - part of the employment;
  - the face numbers kept, encrypted, on the server and on the field attendance phones, which must pass the hardware
    check;
  - the server re-checks every photo;
  - the registered face is never replaced by the self-update;
  - deletion only when the employment ends or a wrong face is found.
- **Decision (owner, 30 November 2026):** the supervisor's guide says plainly that the supervisor now holds the team's
  face numbers, encrypted on the phone. It says how they are protected and wiped, and what the supervisor must never
  do with them. The old "you never hold the team's face data" is gone, and so is the path for a worker who did not
  agree.
- **Why:** most sites have no signal, so recognition also runs on the phone (MD, 30 November 2026). A supervisor
  holding personal data of the team cannot be avoided, so it is admitted and covered by the worker's acceptance.
- **Where:** `docs/sop/face-attendance-agreement.md`, `docs/sop/how-we-use-the-system.md` (supervisor section). The
  face SOP itself (`field-face-enrolment-and-consent.md`) is rewritten in #212, with the owner's review points (the
  acceptance at registration, every limit an admin setting). The server side is P135. AI-assisted by Claude Code.

### Native app: sign-in, own and team attendance on the server, and the face SOP for offline attendance (P105, P95)

- **Decision (developer, 30 November 2026):** the app signs in in the phone's browser with Frappe's OAuth (PKCE,
  no secret in the app, the return as a verified app link), keeps the tokens only in the fingerprint-sealed safe,
  renews them one at a time, and wipes everything at sign-out or when a different person signs in. "My attendance"
  and "My team" read `custom_hr` through the signed-in connection (reading calls as GET, saves as POST with their
  request IDs, refusals by their `code`); a real build shows them only while someone is signed in.
- **Decision (MD, 30 November 2026, discussed with the owner):** face attendance is part of the employment contract;
  recognition also runs on the phone, because most sites have no signal; registration and re-registration need a
  connection; a picked name is checked by the phone and counts as a failed attempt; only cases the phone or the
  server cannot confirm reach the project manager; supervisors who pick names unusually often are reported to HR,
  the project manager and the admin. The face SOP (`docs/sop/field-face-enrolment-and-consent.md`) is rewritten to
  these decisions; the agreement text is the owner's.
- **Why:** sign-in and attendance are the first parts the five-phone test needs; the field sites are mostly without
  coverage.
- **Consequence:** the server items are listed on #200 (sign-in client, app-link file, the gateway for the token,
  `team_photo_required`, and the face items for on-phone recognition). `androidx.fragment`
  is raised to 1.8.9 (Apache-2.0, part of AndroidX; https://developer.android.com/jetpack/androidx/releases/fragment;
  OSV: no advisories, checked 1 December 2026), because the 1.2.5 that the fingerprint library brings crashed every
  permission question.
  The photo is taken by the phone's camera app until the in-app camera (face piece F-1) replaces it.
- **The owner's review (30 November 2026), applied on 1 December:**
  - a call is never resent under the next person's sign-in;
  - a waiting pair is sealed only beside its own person's data;
  - a link that is not the attempt's own leaves it in progress;
  - no token is handed out while the app is locked;
  - a team mark with a made-up place expects the server's refusal (P136);
  - the face SOP: the worker ticks the acceptance box, every number is an admin setting with its default, and the
    registration faces are never replaced;
  - every picked name counts as a failed attempt (MD, 1 December 2026).
- **What the branch brings now (13 December 2026):** besides sign-in and attendance, the pull request also brings
  chat, mail, project files through the ERP (Drive), tasks, signed decisions, signing in on a computer with the
  phone's QR route (switched off until the live test), the private-network node (built separately and off: not in
  the app unless built with `-PpnShip=true`), the SMS number check, and sending finished entries in the background
  with a send-only token. Release phones sign in through the app's own passkey route (`TestParts.browserSignIn =
  false`); signing in in the phone's browser is kept only in test builds. A phone that has not synced for **2 days**
  (admin setting, 1 to 3) marks nobody until it syncs again; after 7 days without contact its face data is hidden and
  locked, not wiped (owner, 6 December 2026). Libraries added, each with its licence and advisories in
  `docs/open-source.json` and its SHA-256 in `verification-metadata.xml`: CameraX 1.5.3, MediaPipe Tasks Vision
  1.2.3, ONNX Runtime 1.32.0, LiteRT 1.4.2, ZXing core 3.5.4 and matrix-rust-sdk's `sdk-android` 26.11.17.
- **The private-network node before it ships:** it is not in any build today. Before it is ever shipped it is
  rebuilt with Go 1.27.5 and `golang.org/x/net` 0.64.0 (fixes GO-2026-7037, GO-2026-7038, GO-2026-7039,
  GO-2026-7049, GO-2026-7051 and GO-2026-7052 in the Go 1.27.4 and `x/net` 0.62.0 it was built with), its SHA-256
  in `pn/pn-aar.sha256` is pinned again, and the app's notices gain the Tailscale modules it carries.
- **Where:** `mobile-native/` (`core` `SignIn`, `Attendance`; `app` `Account.kt`, `ServerAttendance.kt`,
  `PhoneSenses.kt`, `AttendanceScreen.kt`, `TeamScreen.kt`, `HttpTransport.kt`, `AppFrame.kt`, the manifest),
  `tests/test_mobile_native.py`, `docs/sop/field-face-enrolment-and-consent.md`. AI-assisted by Claude Code.

### Business apps at phone width look like Mail, and follow the window (P153)

- **Decision (owner, 1 December 2026, after a look at the test site with the browser at phone size):** in ERPNext,
  Frappe HR and every other Frappe app inside the Desk, a menu button at the top left opens the app's sidebar as a
  drawer from the left: the logo and module picker, then the module's own menu (the same two levels as on a
  desktop). Tapping the page title opens the same drawer; Frappe 16's bottom panel (the dock row, its section
  headers and the full menu at the bottom) no longer opens. Search, My Settings, Manage Dock, Reload and Edit
  Sidebar sit in a bar along the bottom, as Mail's bar does. Narrowing or widening the window lays the page out for
  the new width without a reload.
- **Why:** owner: Mail's menu at the top left is "convenient and easily reachable"; the business apps showed
  "irrelevant menu headers ... and full clickable menus at the bottom", the five rows were nowhere at phone width,
  and after widening the window the screens stayed in their narrow layout (Frappe decides the drawer or the full
  sidebar only when a page loads).
- **How:** our own script on Frappe's own sidebar (its drawer, its items, its rows), so section breaks, highlighting
  and permissions stay Frappe's; Frappe's phone tab bar stays hidden inside the Desk (owner, 29 November).
- **Where:** `erpnext_drive_integrations/public/narrow-layout-20261201.js`, `portal/hooks.py`,
  `tests/test_narrow_layout.py`, register entry FRAPPE-5 (phone layout). AI-assisted by Claude Code.
- **Changed (owner, 2 December 2026, after a second look at the test site):**
  - **The page title is the menu; no menu button.** "hamburger when clicked is giving just a copy of another dropdown
    menu ... remove hamburger and make the original dropdown functional ... make sure the dropdown menu shows 1st
    level menu headers". Tapping the title opens, under it, the module picker and the module's own entries and
    headers (each header opens its items). It looked dead before because the sidebar closes itself on a click outside
    it, on the same click; it now opens after that click.
  - **Every menu is only as big as its items** ("limit hamburger menu's length and width only to the menu items"):
    the Frappe apps' panel, Documents, Chat in a room, Insights; Drive's details pane is a smaller panel from the
    right.
  - **Documents:** "Attributes" is a header of its own between Manage and Administration (Paperless draws it inside
    Manage's list, so Manage's entries opened under it).
  - **Drive:** the button beside the menu icon ("Personal ▾") is gone, the menu icon alone opens the menu; Search is
    drawn like the entries under it.
  - **Insights:** its own drop-down (Documentation, Join Telegram Group, Switch to Desk, Dark mode) is gone at every
    width ("it serves no purpose"); at phone width the names stand beside the five icons and the black icon is gone.
  - **The app icon of every Frappe app is a plain picture.** It linked to the Desk's start page ("need to remove this
    link"); the Desk's top bar is the way to the other applications.

- **Reversed (owner, 2 December 2026):** "no, remove it. lets live with default search as it was already / pl make
  it possible to invoke it with '/' if its not already." The custom Command field is removed; ERPNext's own search
  bar stays as it was. A small helper (`public/slash-search-20261202.js`) only lets **/** focus that bar, with the
  same guards (it does nothing while typing, with a modifier, with a dialog/menu open, or if a newer Frappe binds
  "/" itself). It changes nothing about what the search does, so it adds no way in.
- **Where (after the reversal):** no manual step: the Desk's script does it;
  `erpnext_drive_integrations/public/slash-search-20261202.js`, the include line at
  the end of `portal/hooks.py`, `tests/test_slash_search.py`, the portal README, register FRAPPE-5. The removed
  files (`keyword-search-20261201.js`, `portal/keyword_search.py`, `tests/test_keyword_search.py`) are deleted.
  AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/desk-portal.md`; no manual step: nothing here is done by hand (P162).

### One plain loading screen while an app signs in inside the Desk (P154)

- **Decision (owner, 1 December 2026):** while Drive, Mail, Documents, chat or a business app signs in inside the
  Desk, the Desk shows one plain cover with a turning ring over the app's pane, the same for every app, with no
  logo and no text; each app's own sign-in screen (Drive's "Logging you in" card, Mail's logo, the DMS's logo and SSO
  button) stays behind it. The cover lifts when the app tells the Desk it is signed in and ready; a page that waits
  for the person (or never says so) is shown after 20 seconds.
- **Why:** owner: "make it look clean without any logos if you had to show that 'signing in' card. its even better
  if you can make it disappear totally / or you can show some kind of animation like a circular ring that shows how
  much is loaded". The ring turns rather than counting up: the Desk cannot see how far another app has loaded.
- **Where:** no manual step: the page does it; `erpnext_drive_integrations/www/place_holder.html` (the cover, its CSS for light and dark mode, the
  "ready" message the apps already send since P53), `tests/test_loading_cover.py`. AI-assisted by Claude Code.

### A keyword search field on every ERPNext and Frappe HR page (P31, first step)

- **Decision (owner, 1 December 2026):** "build a search field so users can search with keywords and get into that
  directly. these forms and fields are relevant to the modules and roles of the user logged in". Every ERPNext and
  Frappe HR page gets a search field in its title row, before the page's own buttons; on a phone-width page it is
  a search button that opens the field across the title row. **Changed (owner, 2 December 2026):** the field is
  named **Command**; on a desktop it sits in the left pane just above Reload; at phone width it is along the bottom,
  above the row of buttons, and its results open upwards ("name that field as Command / move it to left pane just
  above reload / make it appear at the bottom while in mobile size"). Typed keywords (every one must match) list the
  modules, lists, settings, new forms, reports and pages of the application on screen that the person may open.
  Arrow keys and Enter, or a click, open one.
- **How the lists are limited:** only Frappe's own permission-filtered data is used (what the person can read,
  create, list and report on; the reports, pages and sidebars Frappe allows them), and only the modules of the
  application on screen. A DocType's module is not in Frappe's boot data, so one small read-only question
  (`portal.keyword_search.doctype_modules`) answers it for the DocTypes Frappe already lists as readable by the
  person; without the answer the field offers the forms of the application's own sidebars. It never grants access
  and shows nothing Frappe would refuse to open.
- **What it may do:** open a page through Frappe's router or an unsaved new form. Nothing is saved, submitted or
  changed, and nothing typed is run.
- **Why a field of ours and not only Frappe's search:** Frappe's own search (Ctrl+K, and our Search row of P138)
  covers every application at once and opens in a window. The owner asked for a field on the page, limited to the
  application on screen. The field uses the same routes as Frappe's search, so it adds no way in.
- **Owner's answers, 1 December 2026 ("1=yes, 2=yes"):** the GST screens of India Compliance belong to ERPNext's
  search (the field also shows in the India Compliance app, with the same scope), and **/** goes to the field when
  the person is not typing elsewhere (Frappe's own Ctrl+K and Ctrl+G stay as they are; "/" is the key many web apps
  use for their search).
- **Not in this step:** short codes such as "PO" (P31 keeps them for after a user trial) and the other Desk
  applications. Which applications get the field, and what each one's search covers, are lists in the script
  (`APPS`, `SCOPE`).
- **Reversed (owner, 2 December 2026):** "no, remove it. lets live with default search as it was already / pl make
  it possible to invoke it with '/' if its not already." The custom Command field is removed; ERPNext's own search
  bar stays as it was. A small helper (`public/slash-search-20261202.js`) only lets **/** focus that bar, with the
  same guards (it does nothing while typing, with a modifier, with a dialog/menu open, or if a newer Frappe binds
  "/" itself). It changes nothing about what the search does, so it adds no way in.
- **Where (after the reversal):** no manual step: the Desk's script does it;
  `erpnext_drive_integrations/public/slash-search-20261202.js`, the include line at
  the end of `portal/hooks.py`, `tests/test_slash_search.py`, the portal README, register FRAPPE-5. The removed
  files (`keyword-search-20261201.js`, `portal/keyword_search.py`, `tests/test_keyword_search.py`) are deleted.
  AI-assisted by Claude Code.

### The module switcher as one 2-level dropdown (P170)

- **Decision (owner, 2 December 2026, with screenshots):** "frappe apps drop down menu is weird. its not a
  pulldown, its a popup and it looks ugly ... one menu invokes another and that invokes another. make it a single
  proper dropdown, not a popup. you can give me 2-level drop down with a little indent for 2nd level." Apply to all
  Frappe apps (ERPNext, Frappe HR, India Compliance) and to Insights; non-Frappe apps (Drive, Mail, Documents, Chat)
  are left as they are. Builder is adopted separately first (P171) and then takes the same dropdown.
- **What:** the "choose module" button opens one scrollable panel — level 1 each module of the current app, level 2
  that module's own screens, indented — instead of Frappe's cascading pop-up. It is an **accordion** (owner, same
  day: "when one dropdown is clicked, close earlier. it saves space & clutter"): one module's screens open at a
  time; opening a module collapses the one open before it. The current module opens by default.
- **How it is reusable:** a shared helper, `public/two-level-menu-20261202.js` (`window.ufTwoLevelMenu`), draws the
  panel from a list of groups. The Frappe module header, Insights and (later) Builder all pass their own groups to
  it, so the look and behaviour are one. Everything shown is already permission-filtered by Frappe.
- **The Documents (DMS) menu, same day:** its Manage / Attributes / Administration groups become an accordion too,
  and Paperless's native up/down caret glyph on the group headers is hidden, leaving only our own expand chevron
  (register DMS-1). This ships with the Documents stack, not the ERP image.
- **Where:** `public/two-level-menu-20261202.js`, `public/module-header-20261115.js`, the include line in
  `portal/hooks.py`, `integrations/dms/cloud_session/session.js`, `tests/test_two_level_menu.py`, the portal README,
  register FRAPPE-5 and DMS-1. Insights' own copy of the dropdown is built where its frontend is compiled. AI-assisted
  by Claude Code.
- **Reworked after the owner's review the same day (replaces the 2-level panel above for the Desk):** "i dont like
  how this frappe apps dropdown menu is changed". (1) The five Desk controls (Search, My Settings, Manage Dock,
  Reload, Edit Sidebar) move from the sidebar to the Desk's top bar, as icons the size of the application icons with
  their names on hover, between the applications and the test-refresh button and the person, shown only while a
  Frappe app is open; Reload is first. (2) The module dropdown is a plain anchored list of the app's modules, no app
  logo, no second level; the chosen module's own screens show in the sidebar, as before. (3) The test site's refresh
  button gets a recycle-style icon, so it is not taken for the Desk's Reload. Phones (owner's answer (a)): the
  five controls stay in the P153 bottom bar; the top-bar icons are desktop only. How: the Frappe frame reports its
  controls to the top bar and runs the one asked for (`postMessage`, same origin, names only; the top bar draws only
  the five known icons with DOM calls). The 2-level helper is kept for Insights and Builder. Where:
  `public/module-header-20261115.js` (v=10), `www/place_holder.html`, tests `test_desk_top_bar.ModuleHeaderRework`,
  `test_app_menu_link`, `test_two_level_menu`, register FRAPPE-5. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/desk-portal.md`; no manual step: nothing here is done by hand (P162).

### Crash reports on our own server, and Cockpit's cards from ERPNext's own Number Cards (P150)

- **Decision (owner, 1 December 2026; the MD's choice for the first release):** the phone app sends its crash reports
  only to our own server, never to an outside company. The server takes a short, fixed list of fields and refuses any
  other. It keeps only the lines of the stack trace that name code: messages are cut, because a message can carry a
  name or a number, and Android's random install folders are replaced. The sender is not stored, not even as the
  record's owner (it is written as Administrator, its times rounded to the hour); the hourly limit counts them by an
  HMAC with the site's key. Only accounts that use the app may send (employees and the app's roles, never website or
  portal accounts). A report ID is saved once (P157), judged on the cleaned report so a cut message cannot be guessed.
  A new kind of crash raises one alert in the admin inbox, up to a cap an hour, and a rising number of crashes in an
  hour raises another. Old reports are deleted.
- **Defaults chosen by the owner's agent (admin settings, checked on save):**
  - Reports are kept 30 days (7 to 180): a month shows whether a fix worked.
  - A report may be at most 64 KB (8 to 256): a long stack trace is under 32 KB.
  - One person may send 20 reports an hour (1 to 120), so a phone crashing in a loop cannot fill the server.
  - The "rising" alert opens at 20 reports an hour from all phones together (5 to 1000).
  - At most 5 new kinds of crash get an alert each in an hour (1 to 50); above that, one alert says how many came.
  - Reports are taken from signed-in people only: an open endpoint invites abuse. The app keeps a report from before
    sign-in until the person signs in.
- **Decision (owner, 1 December 2026, S7 and A8):** Cockpit's figures are ERPNext's own Number Cards, read by the phone
  through ERPNext's own call as the signed-in person, so ERPNext's permissions decide what each person sees. No call of
  ours computes a figure. Managers may see amounts, but alerts and the locked screen carry none.
- **What we add:** which cards each role sees, an admin setting (**Cockpit Settings**) with defaults per role, and one
  read-only call listing the person's cards with what the phone sends to ERPNext for each. Ten default cards are made
  once at migrate and never changed afterwards, so the admin edits them in ERPNext's own Number Card screen.
- **Left out for the phone:** Report cards (the phone would have to run the whole report), cards with dynamic
  filters (Desk JavaScript), and Custom cards whose method the admin has not listed in Cockpit Settings: a Dashboard
  Manager may edit Number Cards, so the phone never calls a method only because a card names it. All are listed with
  their reason. A default card is made once and remembered, so one the admin deletes stays deleted.
- **Why:** without crash reports, failures are invisible once the app is out (#212, A12). The Cockpit figures must be
  the ones each person already sees in the Desk, under the same permissions.
- **Where:** `erpnext_drive_integrations/phone_app/` (its README lists every setting), the contract
  (`custom_hr/contract.py`), `custom_hr/API.md`, `tests/test_phone_app_crash.py`, `tests/test_phone_app_cockpit.py`.
  The crash library inside the app is the app developer's choice, through "Choosing a tool". AI-assisted by Claude
  Code.
- **Where (SOP, guide):** `docs/sop/phone-app-settings.md` step 5 (the admin's crash and Cockpit settings), `docs/guides/phone-app.md`.

### MiniFASNet LiteRT files built by us, and the build tools behind them (P135)

- **Decision (owner, 1 December 2026, decision 14, "as recommended"):** the phone app's two live-check files
  (MiniFASNet V2 and V1SE as float32 LiteRT) are **built by us** and shipped with **our** checksums, in
  `deployment/face-models/minifasnet-litert/`: V2 `a249a01fb3897efa914ebfe2ddd092f8a72d84bf330d5e64d881c171758c7952`
  (1,751,068 bytes), V1SE `b0ddde56117bf7aa4514cd601642122b31d2f1f99630ad0536d0e5ceb36e2ef3` (1,749,752 bytes). They
  are built from the pinned ONNX files with the conversion script and pinned tools of the phone app's developer
  (public pull request #229).
- **Why:** the owner's earlier rule (S2) was "we rebuild them ourselves; the checksums must match". Our rebuild, on
  Windows x86-64 with Python 3.11.3 and the same pins, was deterministic here (two clean runs, the same bytes) but
  differed from the developer's files: one folded weight buffer per model (the `MatMul` with its `BatchNormalization`
  folded in) differs by one or two units in the last place of a float32 (at most 3.7e-9 in V2, 1.9e-9 in V1SE);
  everything else in the files is identical. The likely cause is the processor's floating-point path (ours: AVX2, no
  AVX-512; not proven). The answers are the same: on 500 seeded inputs in LiteRT 2.4.1, the largest difference is
  4.77e-7 in the raw outputs and 1.19e-7 in the live score, far below the developer's tolerance (about 3e-6). So
  byte-identical rebuilds across machines cannot be required, and we ship what we built and can always rebuild.
- **Taken from #229, credited:** `convert.py`, `requirements.txt`, the README's method and the developer's
  equivalence evidence, as our own commit with credit to the author (`bala11836`), because #229 itself is not
  accepted. **Changed by us:** the expected checksums and messages in `convert.py`, and one pin:
  `backports-strenum` 1.3.1 declares `Requires-Python <3.11` and cannot install on 3.11, so 1.2.8 with its PyPI
  hashes. The developer was told on #229.
- **Choosing a tool, for the five build-only tools** (checked 1 December 2026; they run by hand, offline, once per
  rebuild, and nothing of them ships):

  | Tool | Version | Licence (read from the installed package) | Maintained (GitHub, 1 December 2026) | Advisories at our version | Watch |
  |:--|:--|:--|:--|:--|:--|
  | onnx2tf | 1.28.8 | MIT (includes onnx-tensorflow code, Apache-2.0) | not archived; latest release 2.6.9, 14 September 2026 | none (GitHub, OSV) | `onnx2tf` |
  | TensorFlow | 2.19.0 | Apache-2.0 | not archived; latest release 2.22.0, 30 November 2026 | none (GitHub, OSV) | `tensorflow` |
  | LiteRT (`ai-edge-litert`) | 2.4.1 | Apache-2.0 | not archived; latest release 2.4.1, 28 November 2026 | none (GitHub, OSV) | `ai-edge-litert` |
  | ONNX | 1.17.0 | Apache-2.0 | not archived; latest release 1.23.2, 6 October 2026 | 13 on GitHub (4 high, 8 medium, 1 low), fixed in 1.21.0 and 1.22.0; plus PYSEC-2025-148 | `onnx` |
  | ONNX Runtime | 1.18.1 | MIT | **its GitHub repository did not answer** at `github.com/microsoft/onnxruntime` (404) on 1 December 2026; releases continue on PyPI (1.32.0, 13 November 2026) | none (GitHub, OSV) | `onnxruntime` (OSV only) |

  Already covered: no tool we run converts ONNX to LiteRT. Single sign-on, images and monitoring do not apply to
  build tools. Alternative on record: building on Linux in a disposable container (not tried), or converting with
  Google's `ai-edge-torch` from the original PyTorch weights (not evaluated; it would need the training repository's
  code).
- **Advisories checked** (GitHub Advisory Database `ecosystem=pip&affects=<name>@<version>` and OSV.dev `querybatch`
  for all 55 pins of `requirements.txt`, 1 December 2026):
  - **onnx 1.17.0:** GHSA-3r9x-f23j-gc73, GHSA-538c-55jv-c5g9, GHSA-hqmj-h5c6-369m and GHSA-q56x-g2fj-4rj6 (high);
    GHSA-486p-g8x4-77mg, GHSA-48m4-24cq-37qf, GHSA-6pwm-x34p-fvj2, GHSA-cmw6-hcpp-c6jp, GHSA-hwpq-hmq9-wj77,
    GHSA-m4pr-6v3c-6fgr, GHSA-p433-9wv8-28xj and GHSA-q69g-f4f5-v8m7 (medium); GHSA-p893-rvq9-2xf9 (low);
    PYSEC-2025-148 (CVE-2024-5187). All are about loading an untrusted model or its external data (path traversal,
    symlinks, hard links, out-of-bounds reads in shape inference and the version converter), `onnx.hub`, or
    saving external data.
  - **protobuf 3.20.3:** GHSA-7gcm-g887-7qv7 and GHSA-8qvm-5x2c-j2w7 (high): a denial of service on untrusted
    input (JSON recursion depth, nested messages).
  - **No advisories** for the other 53 pins, onnx2tf, TensorFlow, LiteRT and ONNX Runtime included.
  - **Disposition: accepted for this build, not for anything that runs.** The input is the two pinned ONNX files,
    hash-checked before use; they carry no external data; the hub is not used; the network is blocked; nothing of
    these tools ships to a server or a phone (only the two `.tflite` files do). A newer onnx needs an onnx2tf that
    supports it and a rebuild through a pull request (the files would change). This is not "a flaw in what we
    ship" under the release rule; it is recorded so the next rebuild re-checks it.
  - **Accepted in writing by the owner (1 December 2026, "all as recommended", decision 18):** the published
    advisories on onnx 1.17.0 (13, 4 of them high) and protobuf 3.20.3 (2, high) are accepted **for the offline
    MiniFASNet LiteRT build only**: trusted, hash-checked input, network blocked, and nothing from these tools ships
    to a server or a phone. Any other use of these versions needs a new check. The acceptance is recorded in
    `docs/upstream-findings.json` (disposition `accepted`, by the owner, until 2027-03-01, the next quarterly
    recovery check), and every rebuild re-checks the advisories first.
  - **Where:** `docs/sop/face-model-files-built-by-us.md` (step 1, the advisories before a rebuild),
    `docs/upstream-findings.json`, `deployment/face-models/minifasnet-litert/requirements.txt`.
- **Watched from now on:** the five tools are in `deployment/upstream-watch.json` with exposure `build`, their
  versions read from `requirements.txt` (a new `requirements` field the watch reads), so their releases, advisories
  and licences are reported like every other component. This replaces the `not_watched` reasons of #229. The onnx
  advisories are decided in `docs/upstream-findings.json` (accepted by the owner, decision 18, as below).
- **ONNX Runtime's repository is gone from GitHub (finding, 1 December 2026):** `github.com/microsoft/onnxruntime`
  answers 404 on the web and through the API, while PyPI still lists 1.32.0 (13 November 2026) and points its
  download link there. Our exposure: build-only, pinned 1.18.1, and we hold our own copy of the exact wheel. Decision
  in `docs/upstream-findings.json` (`moved:onnxruntime@1.18.1`): watch for its new home; no action while we hold our
  copy; re-checked at the quarterly recovery check. The watch follows it through OSV (PyPI) meanwhile.
- **Our own copy of the build:** every package file the build installed (55, from PyPI) and the NuGet Python 3.11.3
  package it ran on are listed with their publisher URL and SHA-256 in
  `deployment/face-models/minifasnet-litert/build-files.json`; `tools/upstream_copies.py` keeps them like the other
  release files (P124: the copy store and its protected RustFS bucket, and GitHub's registry when main runs the job),
  so a rebuild never depends on PyPI or NuGet still serving them.
- **Where:** `deployment/face-models/minifasnet-litert/` (the files, `SHA256SUMS`, `convert.py`,
  `requirements.txt`, `README.md` with the build record and the comparison), `docs/sop/face-model-files-built-by-us.md`
  (C16: rebuild, compare answers, replace only by pull request), `docs/open-source.json`,
  `deployment/upstream-watch.json`, `tools/upstream_watch.py`. The add-on manifest entries (`built_by_us` in
  `deployment/face-models.json`) are on #218's line, where the add-on lives. AI-assisted by Claude Code.

### The live-check files built by us join the phone add-on (P135)

- **Decision (owner, 1 December 2026, decision 14):** `MiniFASNetV2_float32.tflite` and
  `MiniFASNetV1SE_float32.tflite`, built by us (entry "MiniFASNet LiteRT files built by us" on
  `p135/minifasnet-ours`), are listed in the phone add-on as required face files under `built_by_us` in
  `deployment/face-models.json`, with our SHA-256 and sizes. Since they live in this repository, each entry names its
  `repository_copy`, and `tools/fetch_face_addon.py` takes them from there when no `--local` copy has them; the same
  checksum decides, and a missing file is left out of the manifest rather than invented.
- **Why:** phones download them on the first day (the developer's point 5.1), and nothing else publishes them.
- **Where:** `deployment/face-models.json`, `tools/fetch_face_addon.py`, `tests/test_custom_hr_face_addon.py`, the
  custom_hr README. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/face-model-files-built-by-us.md`, `docs/guides/field-attendance.md` (rules).
- **Changed on 2 December 2026 (owner, "all as recommended", decision 18: ship our own build):** the phone list
  holds only these two files of MiniFASNet; the pinned `MiniFASNetV2.onnx` and `MiniFASNetV1SE.onnx` lose their
  `phone` flag and stay the server's (its live check, `face_auraface.LIVENESS`, runs them; they are also the input of
  our build). `LICENSE.minifasnet` stays a phone notice. Until then the manifest listed both pairs as required phone
  files (6.5 on #225). *Where:* `deployment/face-models.json`, `tests/test_custom_hr_face_addon.py`,
  `custom_hr/API.md` (`face_addon_manifest`).

### Gotenberg is reachable by Paperless only (P164, 2 December 2026)

- **Found:** GHSA-3v3v-7mvv-p8cw (critical, published 1 December 2026): when Gotenberg's LibreOffice validates a
  signed document, it fetches the certificate issuer's address outside every deny list, and lines can be injected
  into that request. An unauthenticated service that speaks a line protocol can then be given commands. Gotenberg
  8.x gets no fix. 9.11.1 has one, but **Gotenberg 9 breaks Paperless**: tested 2 December 2026 in a throwaway
  container, `/forms/pdfengines/merge` answers 404 and the `pdfa` field 400 (Paperless #14839, closed without
  support; gotenberg-client 1.2.0 still uses the 8.x routes). Documents reach Gotenberg through Paperless uploads
  and mail, and Gotenberg shared the workspace network with every app (21 containers on the test site, including
  the mail server's SMTP).
- **Decision (owner: "go ahead with P164"):** the advisory's own workaround.
  - Gotenberg leaves the workspace network. It stays on its own stack's internal network and joins `documents`, an
    internal network shared with Paperless only. DMS creates it (`internal: true`) and processing joins it as
    external, because DMS is deployed first everywhere.
  - Its name is the workspace network's plus `-documents`, or `documents_network` in the profile.
  - `prepare_runtime.py` refuses a render where anything else joins `documents`, or where Gotenberg is on any
    other network, including the legacy networks a profile adds (P37).
  - The Chromium allow list is anchored (`^file:///tmp/.*`).
- **What Gotenberg can still reach:** Paperless's web port (it needs a signed-in session for anything that changes
  data), Tika and the document worker on the processing network. It cannot reach the mail server, the ERP, Drive or
  the identity service, and it has no way out.
- **Later:** move to Gotenberg 9.11.1 or later once Paperless supports it. Then the isolation stays as defence in
  depth.
- **Where:** `deployment/stacks/processing.compose.json`, `deployment/stacks/dms.compose.json`,
  `tools/prepare_runtime.py`, `tests/test_gotenberg_isolation.py`, register GOTENBERG-1 and -2. AI-assisted by
  Claude Code.
- **Where (SOP, guide):** `docs/guides/documents-dms.md`; no manual step: the render refuses any other network.

### Stalwart 1.2.2, with the Exchange protocols kept off (P163, reopens P75's question)

- **Decision (owner, 2 December 2026: "stalwart go"):** move the mail server from Stalwart 1.1.1 to 1.2.2 by digest,
  with three upgrade steps:
  - **Exchange stays off.** 1.2 adds Exchange Web Services, MAPI over HTTP, ActiveSync and Autodiscover (off by
    default). The mail set-up (`stalwart_bootstrap.py`, `exchange_off`) sets `x:Exchange` `enable` to false on every
    run, so a changed default or a hand-made switch cannot open them. They are other mail apps (P18), and mail
    retention (P69) has not been proved on them.
  - **The permission step:** one start with `STALWART_UPDATE_ROLE_PERMISSIONS=true`, then a start without it.
    Upstream then adds to the built-in roles only the permissions that came after its first stable release (mail
    rules, junk-mail lists, calendar settings, the administrators' Exchange settings). A permission in a role's
    `disabledPermissions` is never added, so the denials of P18 and P69 stay.
  - **The spam-rule update** (`SpamFilterMaintenance`, `updateRules`) after the upgrade, so 1.2.2's new QR-code tags
    are scored.
- **Why:** 1.2.1 hardens app passwords (an app password can no longer change the account password or remove its
  two-factor login), which concerns our sender accounts (MAIL-2); 1.2.0 to 1.2.2 also fix IMAP and JMAP permission
  checks, stop logging presented credentials on failed sign-ins, and refuse control characters in mailbox names. No
  advisory is open for 1.1.1 or 1.2.2. P75 set 1.2.0 aside for the permission step and the Exchange protocols; both
  are handled above.
- **Image provenance:** `stalwartlabs/stalwart:v1.2.2` = `sha256:7e81ee9912eb3b45eee2e5b75c3c85b316162fdb88257c22a891506d19e4ffa2`,
  verified with `gh attestation verify`: built by upstream's `.github/workflows/ci.yml` at tag `v1.2.2`. Licence
  files unchanged from 1.1.1 (AGPL-3.0 or the commercial SEL).
- **Set aside:** turning Exchange on for Outlook or phone mail apps. That would need the owner's decision against
  P18 and a retention proof on each Exchange protocol.
- **Where:** `deployment/stacks/mail.compose.json`, `deployment/upstream-watch.json`,
  `integrations/mail/stalwart_bootstrap.py`, `tests/test_mail_clients_only.py`, register MAIL-1, MAIL-6 and MAIL-7.
  Release notes: [1.2.0](https://github.com/stalwartlabs/stalwart/releases/tag/v1.2.0),
  [1.2.1](https://github.com/stalwartlabs/stalwart/releases/tag/v1.2.1),
  [1.2.2](https://github.com/stalwartlabs/stalwart/releases/tag/v1.2.2). AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the upgrade steps are the release's own (P162).

### A team mark with a made-up location is refused like the own check-in (P136)

- **Decision (owner, 30 November 2026; security fix):** a supervisor's or engineer's team mark (`save_capture`, and
  a team photograph sent to the face capture queue, `face_capture`) whose phone marks the location as made up
  (`mock_location`) is refused with the same sentence and code (`mock_location`) as the own check-in, correction
  and check-out, and the site's approvers and the attendance managers get the note "Team attendance refused: the
  phone of <the capturing person> reported a made-up location while marking <the worker>". The note is written by
  the same background job, queued at once, so it survives the refusal; the call itself is undone like any refusal.
  The person whose phone it was never gets the note. The face queue's own recording of a stored capture is not
  checked again: its place was validated when the capture arrived.
- **Why:** only `self_capture`, `self_correct` and `self_checkout` read the flag. The native app sends it on a team
  mark too and tells the supervisor that the server refuses it, so a faked place on a team mark was kept as if it
  were real and nobody learnt of the attempt.
- **Where:** `custom_hr/service.py` (`capture`, `made_up_location`, `note_made_up_location`), `custom_hr/face_queue.py`
  (`add`), `custom_hr/integration_tests.py`, `tests/test_own_check_in.py`, `custom_hr/API.md`, the module README,
  `docs/sop/attendance-approval.md`. No new library. AI-assisted by Claude Code.

### Traefik 3.8.0 for Coolify's proxy: 3.7 reached end of life (P163, 2 December 2026)

- **Found:** Traefik's 3.7 line reached end of life on 23 November 2026 (endoflife.date), and gets no more security
  fixes. We run 3.7.20 (P90 pin) on the test VM and in production. 3.7.20 has the fixes for GHSA-3rh5-223h-cpwr
  (high), GHSA-42x2-976f-ph52 and GHSA-9657-c2gv-wjpj (both medium): patched in 3.7.20 and 3.8.0, published
  24 November. No advisory is open for 3.8.0 (GitHub advisories for traefik/traefik, checked 2 December 2026).
- **Decision:** pin `traefik:v3.8.0@sha256:00c97349…2d17` (the release of 23 November 2026, the newest; index
  digest read from Docker Hub).
- **Migration notes read** (docs/content/migrate/v3.md at v3.8.0): the changes are for the Kubernetes providers
  (Gateway API, CRDs, Ingress-NGINX TLS options), the new `**.` wildcard, BasicAuth passwords over 1024 bytes refused,
  and dot-segments with path parameters resolved. We use the Docker and file providers only, no BasicAuth and no
  `**.` rule, so nothing in our configuration changes.
- **Register re-check:**
  - PROXY-6 relies on `getUncheckedDomains`, which is byte-identical in 3.7.20 and 3.8.0 (pkg/provider/acme).
  - PROXY-1 to -5 and -7 are checked on the test site after the restart: every app opens in the Desk, the sign-in gate
    and its bypass routes, HTTP/3 off for the relayed host, the forwarded headers, the alert route.
- **Where:** `deployment/coolify-proxy.json`, `docs/upstream-customizations.md` (PROXY-6). Applied with
  `tools/coolify_proxy_image.py --restart` on each host. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/operations-release-and-promotion.md`; no manual step: the promotion plan names the step.

### The website's nginx moves to 1.30.8 (P163, 2 December 2026)

- **Found:** the public website ran `nginx:1.28.3-alpine`. The 1.28 line reached end of life on 14 April 2026, and
  1.28.3 is in the vulnerable range of nginx's six newest advisories (CVE-2026-132779, -123634, -123007, -121810,
  -123633, -118899; nginx.org security advisories, checked 2 December 2026). "Not vulnerable" for all six is 1.30.8 and
  later. Behind Traefik the website speaks plain HTTP/1.1, so the TLS 1.3, HTTP/2 and HTTP/3 flaws do not reach it.
  The resolver flaw and the end of life still do.
- **Decision:** `nginx:1.30.8-alpine`, pinned by its index digest (`sha256:8eb04fe3…c0d3`). It is the same Alpine
  variant the website already used, in the supported 1.30 line. `default.conf` is unchanged (register NGINX-1
  re-checked on the test site). (Version replaced: the website moved to 1.30.9-alpine on 10 December 2026, P202; see
  "nginx 1.30.9 for the sign-in services, the settings server and the website".)
- **Where:** `deployment/stacks/website.compose.json`, `deployment/upstream-watch.json`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/insights-and-website.md`; no manual step: the stack carries the pin.

### Grafana 13.3.2 and Loki 3.7.11 for monitoring (P163, 2 December 2026)

- **Why:** Grafana 13.3.2 fixes CVE-2026-107561 and CVE-2026-88960 (release notes). Loki 3.7.11 updates containerd in
  its build (high). Both are within the lines we run.
- **Advisories checked (2 December 2026):**
  - GitHub's advisory database: the Grafana advisories of 2026 (GHSA-3w66-95m3-8jxg, -9493-h4f5-633x,
    -9g84-39mm-q4p3, -f74p-cwhp-x2wx, -3q27-7qjq-p9c5) are all fixed by 13.0.2 or earlier, so none is open for 13.3.2.
    OSV lists them against 13.x only because its 13.x ranges have no fixed version.
  - Loki 3.7.11: none (OSV, GitHub).
- **No test copy:** monitoring runs only on the production VPS (central stack). The test VM gets a start-up check of
  the new images with our own `loki.yml`, provisioning and dashboards on a throwaway network: Loki's
  `-verify-config` and `/ready`; Grafana's health, provisioned data sources, dashboards and its Loki data source
  health. Production gets a dashboard check right after promotion.
- **Where:** `integrations/monitoring/observability/compose.yml`, `deployment/upstream-watch.json`, the About list
  (`components.json`). Register MONITORING-1 re-checked. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/operations-monitoring-and-alerts.md`; no manual step: the compose file carries the pins.

### Bulwark Webmail 1.22.1 (P163, 2 December 2026)

- **Why:** 1.22.0 moves to Next.js 16.4.6, which fixes seven moderate advisories (GHSA-pc58-hwjq-p385 among them).
  1.22.1 refuses every password sign-in when `OAUTH_ONLY` is on, checks links in Safari like in other browsers, and
  isolates plugin frames. The webmail is public, so these count.
- **Advisories checked (2 December 2026):** bulwarkmail/webmail on GitHub, none open for 1.22.1.
- **Overlay re-applied** (WEBMAIL-1): three-way merges of the five upstream files we replace that changed. Two
  conflicts:
  - **login page:** upstream now does what our P139 loop-guard change did (#1819), so ours is retired. Our Desk rule
    also covers upstream's new Lite sign-in path.
  - **auth store:** our workspace sign-out hook is kept before upstream's new `markSignedOut()`.
  Every other change of ours carried over unchanged: Desk sign-in, session guard, test marker, mail policy, Drive
  attach button, coordinated sign-out and the build arguments.
- **Compatibility:** 1.22 works with Stalwart 1.1.1, which we keep (its 1.2 note only adds app passwords on 1.2).
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the build carries the overlay. Code: `integrations/mail/overlay/`, `integrations/mail/upstream.json`,
  `tests/test_webmail_signin_after_signout.py`, register WEBMAIL-1. AI-assisted by Claude Code.

### The private network's control server is Headscale, not NetBird (P29, P191)

- **Owner (6 December 2026):** "its settled. lets go with headscale", after a comparison of the two. Placement:
  the production VPS; the trial runs on the test VM first (release rule). Replaces the earlier note "Headscale
  (planned)": it is now chosen.
- **Why:** it is already planned (P29), one program with a small admin screen, BSD-3-Clause, and it works with the
  official Tailscale clients and libraries that the phone app and the thin-client image will embed (P191). NetBird is
  the alternative on record.
- **The comparison (checked 6 December 2026; web research and the vendors' documents, not run):**

  | Point | Headscale | NetBird |
  |:--|:--|:--|
  | Licence | BSD-3-Clause | clients BSD-3-Clause; management, signal, relay and dashboard AGPL from v0.53.0 ([notice](https://netbird.io/knowledge-hub/netbird-agpl-announcement)) |
  | Parts to run | one program | management, signal, relay, TURN, dashboard, an identity layer |
  | Release | v0.29.8, 26 November 2026; v0.29.7 was a security release ([notes](https://github.com/juanfont/headscale/releases)) | v0.84.0 ([notes](https://github.com/netbirdio/netbird/releases)) |
  | Sign-in through authentik | OIDC; to confirm on the pinned version | documented ([guide](https://docs.netbird.io/selfhosted/identity-providers/authentik)), but its docs contradict each other on whether an external sign-in provider is free in the community edition |
  | Embedding in an Android app | Tailscale's `tsnet` and `libtailscale`; Android use described unevenly | an official Go `embed` package; Android embedding not documented |
  | A browser reaching a private web page | not by itself (our gateway, P191 option C) | Reverse Proxy, beta |
  | Browser remote sessions | third-party `headscale-console` (SSH, VNC, RDP; one maintainer) | Browser Client: SSH, RDP, VNC only; needs a dashboard administrator ([docs](https://docs.netbird.io/manage/peers/browser-client)) |
  | Built-in VNC | none (a VNC server in our image does it) | v0.84.0, opt-in, only its own viewer, not on Android ([docs](https://docs.netbird.io/manage/peers/vnc)) |

  **Tried 7 December 2026:** Headscale's sign-in with authentik works on the pinned version (details in the module
  README). **Not checked:** the number of active Headscale
  maintainers; whether either tool embeds in an Android app (the test is still to run, P191); NetBird's current
  community-edition limits. **Advisories checked 6 December 2026:** none published on the repository's advisory
  list; v0.29.7's release notes list a security release (denial of service and SSH-forwarding findings) that v0.29.8
  contains.
- **What is built (trial module `integrations/headscale`):** the image pinned by version and digest
  (`headscale/headscale:v0.29.8@sha256:f549a444…`), bound to one address only; a config template with no secret; a
  deny-by-default access policy with four tags (admin, phone, thin client, server); the address range
  `100.100.0.0/16`, apart from the company's existing private network so nodes of the two never clash. Nothing is
  on production.
- **Not decided:** the public HTTPS name and proxy route for phones outside the private network; the sign-in
  through authentik; an own relay (the trial uses the public relay list); whether Tailscale's diagnostics are
  switched off in the embedded node.
- **Where:** `docs/guides/private-network.md`, `integrations/headscale/README.md`, `tests/test_headscale_module.py`,
  `docs/open-source.json`, `deployment/upstream-watch.json`. AI-assisted by Claude Code.

### The upstream watch finishes with a warning, not a failure; the daily check reads it (P62, 2 December 2026)

- **Found (1 December 2026):** the watch ran every morning from 29 November and listed the Frappe, ERPNext, HR,
  Insights and India Compliance updates and Traefik 3.7's end of life. Every run ended with exit 1 because one
  source (our upstream-posts search) failed, so systemd marked every run "failed". The reports stayed on the test VM,
  and no one read them for five days.
- **Decision:**
  - exit 3 now means the run finished with warnings (a failed source, an overdue decision), 2 an urgent finding, and
    1 is left to a run that broke;
  - the unit counts 2 and 3 as a finished run (`SuccessExitStatus`), so "failed" in systemd means the watch did not
    run, and the alert sender opens a warning for 3 and a critical alert for 1 and 2;
  - `status.json` records `finished_at` and `exit`;
  - the failing source was the posts search, which GitHub refused with 422. Main fixed that first by searching issues
    and pull requests separately (P35, "names the kind"); that fix is kept, and this branch's retry without the token
    was dropped when main was merged in (6 December 2026).
- **Why:** a watch that always "fails" teaches everyone to ignore the failure. The owner's rule (1 December 2026):
  until mail from the servers is proven to arrive, an agent's daily check reads every alert source and gives the
  owner a highlight. A missing or failed source is itself in the highlight. Where it runs and where the highlight
  goes is in the private runbook.
- **Where:** `tools/upstream_watch.py`, `deployment/upstream-watch.service.example`, `deployment/README.md`, the
  alerts README, and tests. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/operations-upstream-watch-and-copies.md`; no manual step: the unit and the
  alert sender read the exit code.

### Thin client: a start screen with a logo from the settings, Wi-Fi in every image, sign-out back to sign-in (P194, 7 December 2026)

- **Found (7 December 2026, first production sticks):** a PC on Wi-Fi showed a blank screen. The production image was
  built without Wi-Fi (it was off by default), so it had no Wi-Fi drivers and no password page. Sign-out showed "This
  page is blocked": every sign-out ends on the company website, which the thin client may not open. The website was
  added to the allowed hosts in production settings as a stopgap (a recorded exception).
- **Decision (owner, 7 December 2026: "go"):**
  - **Wi-Fi is on by default** in every image (stick and desktop). `wifi: false` leaves it out.
  - **Every start opens a local start page:** the logo comes together from small square tiles (12 per side, over
    4 seconds; owner: "make the tiles smaller and animation a bit slow"), then the Desk, the Wi-Fi page or the approval
    page follows. The page waits until the Desk answers and says why it waits (no settings yet, no network), so the
    screen is never blank.
  - **The logo comes with the signed settings, not in the image** (owner: "build it with an option to add logo later
    as we supply other parameters ... can avoid multiple builds for silly reasons"). `sign_settings.py` publishes
    `logo.svg` or `logo.png` next to `settings.json` and signs its SHA-256 into the file; the thin client fetches it,
    checks it, keeps it with the last good settings, and refuses a logo that does not match. Without one, our built-in
    Unformat logo shows. `start_screen.grid` and `start_screen.seconds` are settings in the file. The settings server
    serves the logo file too.
  - **A page the thin client may not open sends the browser back to the Desk** (the kiosk extension), so a sign-out
    reaches the sign-in page and the website comes off the allowed hosts again once the new image is in use.
  - No boot splash in the earliest seconds: it could only show a logo built into the image, which is what the owner
    wanted to avoid.
- **Compatibility:** images built before this refuse a settings file with a key they do not know. The signing tool
  leaves `start_screen` out while it holds only defaults, so such a file still reaches them; a file with a logo needs
  every thin client on the new image first.
- **Where:** `integrations/thinclient/rootfs/usr/share/thinclient/pages/start.html`, `tcsettings.py`,
  `thinclient-settings`, `sign_settings.py`, `thinclient.py`, `templates/thinclient-browser.template`, the consent
  extension, `integrations/headscale/settings-nginx.conf`, the module README, and
  `tests/test_thinclient_start_screen.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/thin-client-image.md`, "The signed settings file", steps 7 to 9.

### Thin client: the Wi-Fi page on Debian 13, and a faster start (P194, 7 December 2026)

- **Found (owner's trial on an office PC, 7 December 2026):** "didn't get wifi selection page" (the screen said
  "127.0.0.1 refused to connect"), "booting took very long time. feels much slower than pxe boot", and "splash screen is
  loading much later ... almost at the finish stage".
- **Causes:**
  - The Wi-Fi page's service started only if `/usr/sbin/iwd` existed. Debian 13 keeps iwd in `/usr/libexec`, so the
    page never started; a virtual PC has no Wi-Fi card, so the test did not show it.
  - The stick copied its whole system (about 590 MB) into memory before starting, and unpacked xz.
  - The kiosk waited for the network, the clock (up to 15 seconds) and a settings fetch, and on a PC without a cable
    for 20 more seconds of the Wi-Fi check, before it showed anything.
- **Decision (owner: "go"):**
  - the page's service looks for `/usr/libexec/iwd`; the Wi-Fi program decides after it listens and then sends the
    kiosk to its page, so the page is never opened before it answers;
  - the kiosk starts at once with the start page; the settings at start apply only the last good copy, and the first
    fetch is the watcher's first round, which restarts what changed;
  - the stick reads its system as it runs (no `toram`); the desktop keeps `toram`, because its system sits on TC_DATA;
  - zstd instead of xz; the clock wait is 5 seconds.
- **Trade-off:** pulling the stick out while the thin client runs stops it (the stick holds TC_DATA, so it stays in
  anyway). The image is about 15 percent larger.
- **Where:** `thinclient-wifi`, `thinclient-wifi.service`, `thinclient-kiosk.service`, `thinclient-settings` and its
  two services, `thinclient.py`, `templates/desktop-grub.cfg`, the module README, `tests/test_thinclient_wifi.py`.
  AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/thin-client-image.md`, "The signed settings file", step 9; no other manual step.

### A build VM on the private network, reached only by a developer PC on SSH (P29, 8 December 2026)

- **Why:** a developer's agent needs a VM for app test builds, reachable from outside the office. The VM is fully under
  that agent's control, so it must not reach anything of ours.
- **Decision (owner: "go headscale"):** the VM and the developer's PC join our own Headscale, not hosted Tailscale (the
  PC uses nothing else on hosted Tailscale). Two tags: `tag:buildvm` for the VM, `tag:builddev` for the PC. One rule:
  `tag:builddev` reaches `tag:buildvm` on port 22. The VM reaches nothing; the PC reaches nothing else. Administrators
  keep their reach to every node, as before. Tags come from the key or the approval, never from the node.
- **Alternative set aside:** hosted Tailscale with a tag (needs the hosted console; its default allows everything);
  a tunnel through the production server (puts a production login on the VM).
- **Where:** `integrations/headscale/policy.hujson`, the module README, `tests/test_headscale_module.py`.
  AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/private-network-devices.md`, "A build VM or a developer PC joins";
  `docs/guides/private-network.md`, section 4.

### Production keeps applications inside the Desk too (P112, 8 December 2026)

- **Why:** on production an office file opened in Drive showed Drive on its own page (its own blue band, no Desk bar).
  The rule that sends a page visit back into the Desk was built in the test route builder only; production's routes
  are separate files, and no check compared the two.
- **Decision (owner: "find the gap and fill it first", "test, then release today"):** the rule's page lists live in
  one place (`DESK_ONLY` in `tools/prepare_ingress.py`); production's Drive, DMS and Mail route files carry the same
  routers, and a test fails when they differ. The release map and SOP name production's route files (correcting
  #292, which spoke of rendering the builder with a production profile; production has none).
- **Not yet covered:** the business system's own pages opened on their own on production (its route is not a
  repository file), and the chat screen (chat is not on production).
- **Where:** `tools/prepare_ingress.py`, `deployment/production/drive.traefik.yaml`, `dms.traefik.yaml`,
  `mail.traefik.yaml`, `deployment/promotion-map.json`, `tests/test_rebuild_templates.py`,
  `docs/upstream-customizations.md` (PROXY-7, P112). AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/production-release.md` step 7; `docs/guides/desk-portal.md` step 5;
  `docs/guides/operations-release-and-promotion.md` section 4.

### Production chat routes are a route file of their own, kept equal to the test routes (P73, 8 December 2026)

- **Why:** chat goes to production (owner: "release with chat", the server name `chat.unformat.in`). Its routes
  existed only in the test route builder, the same gap that kept Drive outside the Desk on production.
- **Decision:** `deployment/production/chat.traefik.yaml` carries the chat routes (Synapse, the delegated sign-in
  paths, MAS with its registration closed, the chat screen and its stay-inside-the-Desk rule), the certificate
  challenge and the port-80 redirect; a test fails when its routes, middlewares or upstream addresses differ from
  the builder's. Calls are not routed on production yet: chat starts without calls.
- **Where:** `deployment/production/chat.traefik.yaml`, `tests/test_rebuild_templates.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/chat.md`, section 2, step 4; no new manual step.

### Thin client: Wi-Fi chosen from a list and kept in the stick's vault (P194, 8 December 2026)

- **Why (owner):** people had to type the network name and password at every start; the page was plain; one laptop
  that dual-boots Windows would not connect.
- **Decision (owner: "go with A and fallback to B for the PCs with no tpm", "the card should be in working state",
  "ok, go"):**
  - the page switches the Wi-Fi card on (soft block lifted, iwd's adapter and device powered), names a card that
    cannot be used (no driver, a hardware switch, Fast startup), and lists the networks in range, strongest first;
  - the person picks one and types the password once; iwd's answer decides; a refused password is not kept;
  - an accepted network is kept in the stick's vault (TPM 2.0 seal; on a PC without one, the hardware-ID key), at most
    five, and put back at every start; a stick moved to another PC asks once more; without a vault, memory only;
  - every network name works: files follow iwd's own naming (names with spaces or dots were written under the wrong
    file name before, a likely cause of the laptop's failure);
  - the vault opens early (`thinclient-vault.service`), waiting up to 30 seconds for a TPM the firmware lists, so a
    slow TPM never makes the vault anew;
  - the Windows installer turns off Fast startup (recorded, set back by the uninstaller); Broadcom firmware
    (`firmware-brcm80211`) joins the image; `install.cmd` runs the installer as administrator with the build's
    fingerprint, which the build prints for the release record.
- **Trade-off accepted:** on a PC without a TPM, the stick together with that PC (or its serial numbers) opens the
  vault. A stick alone opens nowhere.
- **Replaces:** "the Wi-Fi password is typed at each start, kept in memory only" (6 December 2026).
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-wifi`, `thinclient-tailnet`,
  `rootfs/etc/systemd/system/thinclient-vault.service`, `thinclient-wifi.service`, `customize.sh`, `thinclient.py`,
  `build_desktop.sh`, `windows/install-thinclient.ps1`, `uninstall-thinclient.ps1`, `install.cmd`, `README.txt`, the
  module README, `tests/test_thinclient_wifi.py`, `tests/test_thinclient_desktop.py`, `tests/test_thinclient.py`.
  AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/thin-client-image.md` steps 9 and 10; `docs/guides/thin-clients.md` sections 4 and 5.

### Thin client: a saved Wi-Fi network is used at the next start without asking (P194, 9 December 2026)

- **Why (owner's HP, 9 December 2026):** the new image saved the network ("Connected. This PC will connect by itself
  next time."), but the page asked for the password again at every later start. The vault itself survived (the stick
  rejoined the private network with the same identity, without a new approval), so the saved network was there; it
  went back to iwd only after iwd had started, the page gave up after 20 seconds, and it did not move on when the
  network came up later.
- **Decision (owner: "go"):**
  - saved networks go back to iwd before iwd starts (`thinclient-wifi-restore.service`, after
    `thinclient-vault.service`);
  - a stick with a saved network waits up to 45 seconds (was 20) before it shows the page; the start page says
    "Connecting to <network>" meanwhile; with a cable, or once the network is up, nothing waits;
  - the Wi-Fi page moves on by itself as soon as any network is up;
  - a saved network is written to the stick at once (file and folder synced), so a PC switched off right after
    connecting keeps it;
  - each start leaves a short note on the stick's data partition (`wifi-start.log`, last 200 lines: vault open or not,
    networks put back, network up or page shown; never a password), because the stick's own log was out of reach.
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-wifi`,
  `rootfs/etc/systemd/system/thinclient-wifi-restore.service`, `thinclient-vault.service`, `customize.sh`,
  `rootfs/usr/share/thinclient/pages/start.html` and `wifi.js`, the module README, `tests/test_thinclient_wifi.py`,
  `tests/test_thinclient_start_screen.py`; SOP `docs/sop/thin-client-image.md` step 9; guide
  `docs/guides/thin-clients.md` section 4. AI-assisted by Claude Code.

### Thin client: production sticks update themselves (P194, 9 December 2026)

- **Why (owner):** a fix for the Wi-Fi (9 December 2026) meant writing every stick again, because production images had
  no update address. The owner: "i need this built into the image now regardless".
- **Decision (owner: "go"):**
  - every production image carries `update_url` (`https://<vpn host>/thinclient/updates`) and `update_keyring_b64`;
  - the updates are signed by their own key (`/root/thinclient-update-gnupg` on the production host, ed25519, no
    passphrase, separate from the settings key; the owner keeps a copy as for the settings key);
  - the existing settings server serves them (`settings-nginx.conf`, a read-only folder `thinclient-updates/` in
    `settings.compose.yml`), and the existing route also sends `/thinclient/updates/` there: only `latest.json`, its
    signature and per version the three system files are served, everything else is 404;
  - the stick side is unchanged (P166): signature and checksums checked, the idle slot written, a trial of two starts,
    and a fall back to the good slot by itself.
- **Trade-off:** the system files can be downloaded by anyone who knows the address. They hold no secret (no device
  key; the settings and update keys are public halves), only our host names, which are public anyway.
- **Where:** `integrations/headscale/settings-nginx.conf`, `settings.compose.yml`, `README.md`,
  `deployment/config/proxy/cloud-headscale.yaml`, `tests/test_headscale_module.py`; SOP
  `docs/sop/thin-client-image.md` section 3; guide `docs/guides/thin-clients.md` section 4. AI-assisted by Claude
  Code.

### The "thin client only" group signs in only through our thin clients (P193, 9 December 2026)

- **Why (owner, 6 December 2026):** staff whose work does not need a full OS are put in a "thin client" group, so
  their data and the app are used only on machines we built. On 9 December 2026: "can we enforce that now and place
  few people in that group?", then "go".
- **Decision:**
  - a thin client, once joined to the private network, sends the sign-in host to the **sign-in gate**, a private-
    network node (`tag:signin-gate`) that only thin clients may reach; the gate passes the connection unchanged to
    the proxy from one fixed internal address;
  - the sign-in service refuses a member of the group, just before the sign-in would complete, unless the request
    came from that address; nobody else is affected;
  - thin clients are not tied to people (owner: "thinclient images are user agnostic");
  - nobody is locked out by surprise (owner, 9 December 2026, "when they have a thin client"): the first member, who has a thin client, joins now,
    two more on the day a thin client is on their desk; administrators are never in the group;
  - the group is managed in the sign-in service's own screen and the tool for now; a Desk page for it comes later
    (owner: "lock first, page later").
- **Alternatives considered:** company certificates (P82) are not set up yet and can be added on top; a header from
  the kiosk would be in a public image and could be copied; the office's public address would admit every PC in
  the office; authentik's paid device features are not free.
- **Tested (test site, 9 December 2026):** a thin-client node reaches the sign-in host through the gate with its own
  certificate, a server-tagged node does not; authentik records the gate's address for a request through the gate
  and the real address for an outside request carrying a forged `X-Forwarded-For`; `test_native.py`: 22 checks on
  authentik 2026.8.7, rolled back; applied to the test sign-in service (7 flows).
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-tailnet`, `tcsettings.py`, `thinclient.py`,
  the module README; `integrations/headscale/policy.hujson`, `signin-gate.compose.yml`, `signin-gate-nginx.conf`,
  README; `integrations/authentik/thinclient-only/`, README; `tests/test_thinclient_tailnet.py`,
  `tests/test_headscale_module.py`; register AUTHENTIK-18. Guide `docs/guides/thin-client-only.md`; SOP
  `docs/sop/thin-client-only-group.md`. AI-assisted by Claude Code.

### Thin client: office desktops take the same updates, upgrade in place and find their own partition (P195, 10 December 2026)

- **Why (owner):** a Windows laptop with an earlier desktop install refused the new bundle ("may be you need to change
  the script to allow upgrading ... alternatively, try to send an OTA upgrade"), then "capability for admin to push
  live upgrades for windows efi image too". A Windows PC also stopped at "error: file `/live/vmlinuz` not found": its
  menu found TC_DATA by the label, which a plugged-in stick also has.
- **Decision (owner: "go"):**
  - a desktop's TC_DATA holds two slots, `\live` (A) and `\live-b` (B), and grub's state file `TC_DATA\grubenv`,
    with the stick's rule: a new version is a trial of two starts, then the good slot again by itself;
  - `thinclient-stick update` serves desktops too: the same signed list and files, only the idle slot's folder is
    written, never the vault, settings or notes; publishing the update is the administrator's push for both;
  - the Windows installer upgrades a PC already set up instead of refusing: new system into the idle slot, new boot
    files and menu, the trial written last; the vault, so the approval, is kept; a part-way setup is still undone
    first;
  - the menu and the system find the desktop's partition by its own ID (`search --fs-uuid`, `tc_data=`), never by
    the label; on a desktop a plugged-in stick's TC_VAULT and TC_DATA are never used.
- **Alternatives:** uninstall and install again (works today, but costs the PC its approval and takes C: space twice);
  an update only through new bundles (no push).
- **Where:** `integrations/thinclient/templates/desktop-grub.cfg`, `build_desktop.sh`, `windows/install-thinclient.ps1`,
  `linux/install-thinclient.sh`, `rootfs/usr/local/sbin/thinclient-stick`, `thinclient-tailnet`, `thinclient-settings`,
  `thinclient-wifi`, the module README; tests `test_thinclient_desktop.py`, `test_thinclient_stick.py`,
  `test_thinclient_tailnet.py`; register THINCLIENT-6; guide `docs/guides/thin-clients.md`; SOP
  `docs/sop/thin-client-image.md` ("Upgrade a desktop set up before"). AI-assisted by Claude Code.

### Thin client: older thin clients take newer settings files; spare signing keys in the image (P222, 11 December 2026)

- **Why (owner, 11 December 2026):** "we built so many iterations literally we're stuck in this eternal build loop …
  do you think this could be our last build". Two things could only be changed by writing every stick again:
  - a thin client refused the whole signed settings file when it held a name the thin client did not know, so a new
    setting (the Web app's sites) could only go out after every thin client had updated;
  - each keyring held one public key: if the update or settings key were lost or leaked, every stick would need a new
    image.
- **Decision (owner: "yes add all four, go"):**
  - on the thin client, names it does not know (at the top, inside a group, in a printer) are left out and listed in
    the log and so in the support report; every known value keeps its checks, and a known group of the wrong type is
    still refused; `sign_settings.py` and the profile check stay strict;
  - the profile takes `update_spare_keyring_b64` and `settings.spare_keyring_b64`, built into the same keyrings as the
    keys in use; the spares' private halves stay offline with the owner.
- **Alternatives:** a version number in the settings file with per-version parts (more to keep in step, same effect);
  the spare key only in the owner's safe with no public half in the image (useless: a stick could not check it).
- **Replaces:** "unknown settings" refusals on the thin client (from "The image holds no operational values; they come
  from a signed settings file", 7 December 2026), which stay for the signing tool and the profile.
- **Where:** `tcsettings.merged`, `check`, `load_signed`; `rootfs/usr/local/sbin/thinclient-settings` (`load`);
  `thinclient.py` (`keyring_with_spare`, `build_env`, the profile checks); `tests/test_thinclient_settings.py`; module
  README (settings table); guide `docs/guides/thin-clients.md` section 4. AI-assisted by Claude Code.

### Thin client: our own sites may call the sign-in gate's private address (P193, 10 December 2026)

- **Why:** the owner's HP, on the first image with the sign-in gate, showed the Drive's "We're having trouble
  connecting to the login service". The sign-in service logs showed sign-ins through the gate working and the Drive's
  background call never arriving: Chromium's Local Network Access blocks a public page's call to a private address.
- **Decision (owner: "go"):** the kiosk's managed policy `LocalNetworkAccessAllowedForUrls` lists exactly the allowed
  hosts; no other site may call a private address.
- **Where:** `tcsettings.chromium_policy`; `tests/test_thinclient.py`; register THINCLIENT-5; guide
  `docs/guides/thin-clients.md` section 4; SOP `docs/sop/thin-client-image.md` (the failure table). AI-assisted by Claude
  Code.

### Thin client: the Desk's frames may call the sign-in gate's private address too (P193, 11 December 2026)

- **Why:** on the owner's laptop, inside the Desk, the Drive showed "We're having trouble connecting to the login
  service" and the DMS "The connection is blocked because it was initiated by a public page to connect to devices or
  servers on your local network". Both run in frames of the Desk. Chromium 156 lets a frame use the Local Network
  Access allowance only when its parent page delegates it (an `allow` attribute the Desk does not set), so the
  10 December policy covered pages shown on their own only. Reproduced on the test VM in a container with the image's
  Chromium 156.0.8078.129 and the kiosk's policy shape: the frame's fetch and its navigation to a 100.64 address were
  both blocked; a top-level page passed. The released image of 10 December has the same Chromium and policy, so it
  fails the same way; it is not caused by sway or the extensions.
- **Decision (owner: "go", 11 December 2026):** the kiosk policy adds
  `LocalNetworkAccessPermissionsPolicyDefaultEnabled: true`. In the same container it let both the fetch and the
  navigation through with no prompt, and only together with `LocalNetworkAccessAllowedForUrls`: on its own it allowed
  nothing, so a site not on the list stays blocked.
- **Alternatives:** the Desk's frames delegate the permission (`allow="local-network"`; also works, but needs an ERP
  release and still needs the policy); `LocalNetworkAccessRestrictionsTemporaryOptOut` (works, but turns the check off
  for every site, and Chromium will remove it). Neither is used.
- **Replaces:** nothing; it completes "Thin client: our own sites may call the sign-in gate's private address
  (10 December 2026)", which stays.
- **Where:** `tcsettings.chromium_policy`; `tests/test_thinclient.py`; register THINCLIENT-5; guide
  `docs/guides/thin-clients.md` section 4; SOP `docs/sop/thin-client-image.md` ("Try it" and the failure table);
  module README. AI-assisted by Claude Code.

### Thin client: a support report through the sign-in gate, and the deployment's logo built in (P194, 10 December 2026)

- **Why (owner):** the HP's Wi-Fi was not used at its second start, and the note that would say why (`wifi-start.log`)
  was on its stick, out of reach. And: "replace the initial unformat splash image" with the client's logo.
- **Decision (owner: "go"):**
  - each thin client sends a short text report (node, slot and version, uptime, the Wi-Fi note, its own services' log
    since the start; never iwd's log or a password) to the settings server through the sign-in gate, four minutes after
    the start and every `support.report_minutes` (60, 0 to 1440, 0 = never; left out of the signed file at the default
    so older images still take it);
  - the server takes it by PUT only, at most 256 KB, one file per node, never serves it back, and the proxy admits the
    path only from the gate's address (`reports_from`), so only an approved thin client can send one;
  - the profile's `start_screen.logo_file` is also built into the image (`builtin-logo.svg` or `.png`), so a new or
    rewritten stick shows the deployment's logo from the first second; ours stays the default without one, and the
    client's logo stays in the private profile.
- **Trade-off:** a report holds our own service logs on our own server; a thin client could fill its own file only.
- **Where:** `rootfs/usr/local/sbin/thinclient-support-report` (+ service, timer), `tcsettings.py`, `thinclient.py`,
  `thinclient-settings`, `customize.sh`; `integrations/headscale/settings-nginx.conf`, `settings.compose.yml`,
  `render.py`, `deployment/config/proxy/cloud-headscale.yaml`; tests `test_thinclient_report.py`,
  `test_thinclient_start_screen.py`, `test_headscale_module.py`; guide `docs/guides/thin-clients.md` sections 4 and 5;
  SOP `docs/sop/thin-client-image.md` ("The support report", the built-in logo step). AI-assisted by Claude Code.

### nginx 1.30.9 for the sign-in services, the settings server and the website (P202, 10 December 2026)

- **Found:** nginx 1.30.9 (9 December 2026) fixes six advisories whose vulnerable range includes 1.30.8:
  CVE-2026-137663 (use-after-free when discarding a request body), CVE-2026-141128 (TLS 1.3 keepalive crash),
  CVE-2026-141132 (`underscores_in_headers` overflow), CVE-2026-141133 (memory disclosure via `$document_root`),
  CVE-2026-141135 (HTTP/3 with OCSP) and CVE-2026-141138 (mp4 module); "not vulnerable" is 1.30.9 and later
  (nginx.org security advisories, checked 10 December 2026; no advisory lists 1.30.9 as vulnerable). The first one is
  reached by any client that sends a request body, so the settings server (which now takes support reports) and the
  identity gateway are exposed to it.
- **Decision:** the settings server, the sign-in gate, the identity gateway, the invitation page and the public
  website move to `nginx:1.30.9-alpine`, pinned by its index digest (`sha256:f4d899d8…82d5`). It is the same Alpine variant as the
  1.30.8 image they ran: the Debian image of 1.30.9 has no `wget` or `nc`, and the invitation page's health check uses
  `wget` (found on the test site, where the Debian image made it unhealthy). The configurations are unchanged
  (register NGINX-1 re-checked on the test site). The website joined on the owner's second go the same day; with it
  every nginx we run is on one image, so `deployment/upstream-watch.json` lists one nginx digest.
- **Where:** `integrations/headscale/settings.compose.yml`, `integrations/headscale/signin-gate.compose.yml`,
  `deployment/stacks/website.compose.json`,
  `integrations/authentik/identity-support/compose.yaml`, `deployment/stacks/identity-support.compose.json`,
  `integrations/authentik/invite-recovery/compose.yml`, `deployment/upstream-watch.json`,
  `erpnext_drive_integrations/portal/components.json`; register NGINX-1; SOP `docs/sop/upgrade-checklist.md` (an
  image pin is an upgrade). AI-assisted by Claude Code.

### One line on the sign-in screen, and the deployment's name on the boot menu and the tab (P206, 10 December 2026)

- **Why (owner):** "change the word unformat to <the client's name> ... make it change automatically everywhere when
  we're building to 'xyz' client, it should read as 'xyz'"; "when windows start, name of the boot shows 'thinclient'";
  and for the sign-in screen: "keep a single line as 'Log in to continue'", because "tomorrow we're not sure what will
  be hosted in the apps, lets keep it generic".
- **Decision (owner: "go"):**
  - one setting, `brand_name`, our "Unformat" by default (`branding/unformat/brand.json` "name"); a client's name is
    only ever in its private profile, so the public code holds none;
  - thin client: the build profile's `brand_name` names the stick's and the desktop's boot menu entry, the Windows
    firmware boot entry (`bcdedit /d`; an upgrade renames an existing entry) and the Linux one (`efibootmgr -L`);
    one rule for the name everywhere it goes (a letter or digit, then letters, digits, space, `. _ ( ) + -`, up to
    32), so it is safe in the menu's quotes, sed and bcdedit;
  - sign-in service: the sign-in screen's heading is "Log in to continue", the passkey screens "Set up your passkey"
    and "Replace your passkeys", the browser tab the deployment's `brand_name`; authentik's own line "Log in to
    continue to <app>." is hidden by a marked style block, since authentik has no setting for it (register
    AUTHENTIK-19, re-checked at every upgrade). Set by `integrations/authentik/signin-text/signin_text.py` from the
    private profile, with a receipt and a rollback.
- **Replaces:** "Sign in to <our name>" with "Log in to continue to <app>." under it, the boot entry "Thin client", and
  the tab title "authentik".
- **Limits:** a PC's firmware boot entry is renamed when its installer is run again (an update over the network
  changes the image, not the firmware's list); the boot menu inside the image changes with the next stick or bundle.
- *Replaced 15 December 2026 for the thin client's boot entries:* they are always "Thin Client" (entry "The thin
  client's boot entries are named 'Thin Client'", below). The sign-in parts stay.
- **Where:** `integrations/thinclient/thinclient.py` (`brand_name`, `boot-name.txt`), `build.sh`, `build_desktop.sh`,
  `build_stick.sh`, `templates/*-grub.cfg`, `windows/install-thinclient.ps1`, `linux/install-thinclient.sh`;
  `integrations/authentik/signin-text/`, `configuration.json`, `invite-recovery/install_native.py`; tests
  `test_thinclient_desktop.py`, `test_signin_text.py`; guides `docs/guides/sign-in.md`,
  `docs/guides/operations-branding-and-client-identity.md`, the thin-client README. AI-assisted by Claude Code.

### Thin client: one browser through the start, and a start screen that stays (P207, 10 December 2026)

- **Why (owner):** "after the wifi key is entered, the screen flickers"; "now the splash screen comes and goes 2-3
  times. pl make it stay always but reverse the animation 2nd time, that is 1st time its left to right, 2nd time its
  right to left, 3rd time its again left to right". Cause: the browser was restarted to show the Wi-Fi page and again
  after an approval, and each restart blanked the screen and played the start again.
- **Decision (owner: "go"):** the start page stays until the next page opens, and after the logo has come together
  its lines turn over it again, the other way each time (`start_screen.repeat`: `alternate` by default, or `once`;
  left out of the signed file at its default, so the images in use still take the file). The Wi-Fi program writes a
  sign next to the start page instead of restarting the browser, and the start page opens the Wi-Fi page itself; the
  approval page opens the Desk itself once approved. The browser is still restarted once for a new PC's approval
  page and when new settings change what it shows.
- **Checked:** in Chromium on the test VM (the sweeps alternate, the Wi-Fi page opens within 2 seconds of the sign,
  the Desk as soon as it answers); on a real PC with the next image.
- **Where:** `rootfs/usr/share/thinclient/pages/start.html`, `rootfs/usr/local/sbin/thinclient-wifi`,
  `thinclient-tailnet`, `tcsettings.py`, `thinclient.py` (`leave_out_defaults`), `sign_settings.py`; tests
  `test_thinclient_start_screen.py`; guide `docs/guides/thin-clients.md`, the module README. AI-assisted by Claude Code.

### Phone key for every decision, one fingerprint for a kept save, a new phone at once, the capture photo (P217, S10, 11 December 2026)

- **Why (owner, P217; the developer's S10 design on #225):** a decision proven only by the session can be replayed by
  whoever holds the session; a save kept without signal needed two fingerprints; a person on a new phone waited for
  the project manager even with a fresh passkey sign-in and a matching face; the project manager approved a capture
  from a file address any approver could open.
- **Decision (owner's agent on #225, principle agreed: one signature scheme, the phone key already enrolled, a new kind
  per use):**
  - every verify, approve and pay from the key phone's app carries `X-Signed-Decision`, kind `decision`, over the
    person, the call, the request ID, the body's SHA-256 and the time, used once within `decision_signature_seconds`
    (120, owner only, 30 to 600); `decision_signature` = no only on a test site (O1; **replaced 14 December 2026** by the
    owner's exception below, "Phone-key signatures off on production until the app that signs ships"); **the owner's answers (11
    December 2026 on #225):** O2, an Apple-exception sign-in's verify, approve or pay may go unsigned only while the
    owner's `apple_signin_approvals` is on, each recorded for the owner's daily summary as before (no setting of its
    own; `decision_apple_unsigned` is gone); O3, web pages on the phone stay refused (`decision_web_view_unsigned` =
    no): signed approvals are on in production only when no decision is made from a web view, so every decision
    screen is native before production;
  - a late save's own signature (`late-<call>`) is its proof, from the send-only token or the open app (BG-S11, O4);
    with the open app's session and the call's own signature, late fields are ignored (BG-S12); the owner switches
    each kind off (`late_signature_kinds`: correction, check_out, tasks; refused `late_signature_off`);
  - `rekey_start` from a fresh passkey sign-in on the new phone (`rekey_signin_minutes`, 10), the server's own cue and
    face match, accepted at once at `rekey_auto_match_percent` (`rekey_match_percent` + 5 by default, never below it,
    at most 100; O6) with a sign-in that counts under `rekey_auto_passkey` (O5, the owner's answer: both, 2 by default: a
    synced passkey on the new phone or a QR sign-in through the old phone, `amr` `hybrid`; 1: the QR sign-in only;
    synced only when the `amr` shows a passkey (`hwk`, `swk`, `webauthn`, `passkey`) and no `pwd` or `otp`; any other
    or no `amr` goes to the project manager, the stricter choice; the way used is kept in `rekey_signin_way`; the owner's side checks what
    the sign-in service passes as `amr`);
    otherwise the project manager confirms as before; `rekey_undo` within `rekey_undo_hours` (72, 1 to 168; O6)
    removes the new key and ends the sessions and the send-only token, HR is told and decides on any suspension (O7);
    the old key goes at enrolment (O8); the straight photo is kept privately for the Undo window, then deleted (O9);
    `rekey_auto` switches the whole path off; after the second review (B1, M4, S7, S8): the Undo removes every key
    not there at the approval, also one enrolled while the request still said Approved, and ends the person's
    sessions at the sign-in service too; the bell notice names nobody; within `rekey_auto_cooldown_days` (30, owner
    only) of an Undo the next new phone waits for the project manager;
  - `face_queue_photo` streams a waiting capture's photo to its project manager on the key phone (no file address, no
    signed link, `no-store`; O11), each view in the Access Log and on the capture, rate limited
    (`queue_photo_per_hour`, 120); `face_queue_resolve` refuses `photo_not_seen` before a view (O10), while
    approving on the phone is on (M3); after the recheck (B2) the photo is no Frappe File at all: it lies in the
    site's private folder `face-queue/` under a random name (`fq-<32 hex>`), which `photo` keeps hidden at a level no
    role reads; no route serves the folder, so neither a file's owner nor a reader of the capture opens it (Frappe's
    `File.is_downloadable` lets both); the patch `face_queue_photos_private` moves earlier capture photos the same way
    and deletes their File records and Attachment comments; a photo no capture names (a worker stopped before its
    commit) is deleted by the daily purge once a day old (`remove_orphans`); the hook rule on File (False for a queue photo, True for every other file, since Frappe 16 takes None as a refusal) stays as an extra
    layer; the photo
    goes with its own type, JPEG, PNG or WebP only (S9);
  - a signature's one-use mark lasts twice `decision_signature_seconds`, the resend time and a minute (M5), and is
    released when the decision is refused and rolled back (Frappe's commit empties `after_rollback`; checked on the
    test ERPNext by `signed_decision_integration_tests`), so the app's automatic resend needs no second fingerprint
    (S10);
  - **MD's decision (11 December 2026, money):** a verify, approve or pay approved with the fingerprint that failed
    on the network or the like is sent again by the app by itself, with no second fingerprint. The same request ID
    with the same signed body is accepted up to `decision_resend_hours` (24, owner only, 1 to 72) after the
    fingerprint, once: a carried-out request gets its first answer (`request_log`), another request ID is
    `signature_mismatch` (the request ID is signed), and a second use is `signature_used`. After the third review: a
    resend older than `decision_signature_seconds` must name the revision of what it decides (`version` or `revision`,
    compared with the document's `revision` field, or its `modified` when it has none), still current, else
    `stale_decision` (never over newer server data); after the fourth review a late resend of a call that names no
    document is refused `decision_too_old` ("Open it again and decide again"), never accepted on any string; the
    calls that decide one document name it (`presence.decides`, the table in API.md, which a test reads); after the
    fifth review the value is compared as a moment (the lists' `rules.stamp` form and Frappe's alike; a revision number as plain text) and a face
    decision against what its list handed out (`face_queue_pending` `version`, `registrations_to_confirm` `version`); the payment apps'
    paying calls run under `request_log.once`, so a pay carried out whose answer was lost gets its first answer; a pay
    without an outside payout is released after a rollback; one with a RazorpayX payout keeps its mark (the app does
    not pay yet, the payment apps are not cleared, PAYMENT-2) unless the owner's `pay_resend_after_rollback` (no) is
    yes and RazorpayX still keys the payout by the Payment Entry's name (`X-Payout-Idempotency`, checked in its source
    at run time, PAYMENT-3); a Payment Entry made in the same request (inserted, or inserted then submitted) always
    keeps it (`keep_mark_for`), since a rollback gives its name back to the naming series;
  - after the fourth and fifth reviews: the watch of an undone new phone never ends early. While it is open, a new
    phone of the person is enrolled only with the key it proved (`prove_key`: `status` with `key_pk` and
    `key_proof`, a signature by that key over its `signup_id` and the key's pk, kind `new-phone-key`, checked against
    the public key the sign-in service keeps), so a late key of the undone phone is never taken for it; any other new
    key is removed at that enrolment, or by the watch: at once when no confirmed phone waits or the key was first seen
    before the waiting phone's link, else after `rekey_prove_minutes` (15, owner only, 5 to 60) unproven, when the
    waiting request closes as expired (sixth review). Meanwhile such a key signs nothing (`key_on_hold`, read by the
    phone key check), and every removal forgets the cached phone key and ends the person's sessions everywhere
    (`end_access`, as the Undo; the cached key is forgotten again after the commit, and a held key counts as no
    enrolled key for the last-admin check, seventh review). A key the sign-in service does not list yet is answered `key_proof_wait`, which the
    app resends by itself. Spared are only the proven keys of a later new phone
    that a person confirmed after the Undo (never the automatic accept, never one still waiting or approved before
    it), and the watch goes on past its hours while such a phone, confirmed inside it, has not enrolled or expired.
    An Undo is never stale: a late automatic resend of it goes through (fifth review, Q);
  - from the app side (b95): every Field Attendance Entry, Field Team Request and Field Attendance Exception carries a
    revision (patch `revision_never_empty` gives the empty ones 1); the site walk's close is not a decision (it
    carries its own boundary signature) and is never asked for `X-Signed-Decision`; `decision_resend_hours` and
    `decision_signature_seconds` are sent in the app's `settings`, so the app never assumes 24 hours;
  - after the recheck (M2): the sweep keeps checking an undone new phone until its invitation's end and
    `rekey_undo_watch_hours` (24, owner only, 1 to 72), removes any key enrolled meanwhile and alerts the admin; the
    Undo's alert says so instead of "removed" (Q2): when the sign-in service lists no session to end, the Undo answers
    `signin_sessions_ended: false` and alerts the admin.
- **Replaces:** decisions proven by the session alone; the check-in signature next to a late correction's; "every new
  phone waits for the project manager"; the photo address in `face_queue_pending`.
- **Limits:** the `amr` mark `hybrid` is reported by the browser to the sign-in service and is not signed by the
  passkey, so it says how the sign-in was made, not that the old phone was there (the server's live face match is
  what proves the person); ending the sign-in service's
  sessions needs the ERP token's permission to view and delete authenticated sessions there; older apps send no
  `X-Signed-Decision`: the minimum app version is raised when this is released; until
  the sign-in service sends an `amr` that shows a passkey, every new phone goes to the project manager (O5); approving a capture
  also needs S1's `face_approve_on_phone` (absent, it stays off); the capture photos are not in `bench backup
  --with-files` (they live for the queue only); the provider's idempotency key's lifetime is not documented by
  RazorpayX; the vendor's own two-factor `auth_id` lasts 25 minutes, so a payout resent later is refused by the vendor
  and done again by the person; a payout that went out before a rollback that is never resent leaves the Payment
  Entry unpaid in the ERP until the provider's webhook or the person.
- **Where:** `custom_hr/presence.py` (`require_signed_decision`, `once_only`, `check_in_proof`),
  `custom_hr/presence_rules.py` (`decision_problem`, `body_digest`), `custom_hr/app_settings.py`,
  `custom_hr/send_token.py` (`late_document`, `late_kind`), `custom_hr/api.py` (`self_correct`, `face_queue_photo`),
  `custom_hr/service.py`, `custom_hr/face_queue.py` (`photo`, `photo_seen`, `record_photo_view`),
  `custom_hr/face_settings.py`, `custom_hr/patches/face_queue_photos_private.py`, `custom_hr/face_sync.py`,
  `custom_hr/signin_service.py` (`end_all_signin_sessions`), `presence.keep_mark_for`,
  `phone_app/signup.py` (`rekey_start`, `rekey_undo`, `_accept_at_once`, `watch_undone`),
  `phone_app/signup_rules.py`, `phone_app/mobile_signup.py`, `portal/sso.py` (`claim_amr`), `custom_hr/contract.py`;
  tests `test_presence_gates.py`, `test_late_saves.py`, `test_team_tasks.py`, `test_phone_signup.py`,
  `test_face_queue_photo.py`, `test_custom_hr_app_settings.py`, `custom_hr/signed_decision_integration_tests.py`
  (on a site); guides `docs/guides/device-and-presence.md`,
  `docs/guides/sign-in.md`, `docs/guides/field-attendance.md`; SOPs `docs/sop/app-key-enrolment-and-rekey.md`
  (re-keying: accepted at once, Undo, the watch) and `docs/sop/attendance-approval.md` step 7 (open the photo first;
  decisions only on the app's own screens) and `docs/sop/field-phones.md` step A.4 (O3); `custom_hr/API.md`. AI-assisted by Claude Code.

### Thin client: Bluetooth switched on at start (P205, 10 December 2026)

- **Why (owner):** on the Windows laptop phone sign-in showed "Turn on Bluetooth?" with "Turn on" greyed out. The
  support report (P205's first part) showed the cause: the adapter, its driver and firmware were fine, but both
  Bluetooth radio switches were switched off by software, as the laptop's Windows had left them (the firmware keeps
  the state), so BlueZ could not power the adapter ("Blocked through rfkill"). The image already lifted the same block
  for Wi-Fi, never for Bluetooth.
- **Decision (owner: "go"; the fix stays in P205 under the rule "one item per piece of work, not per change"):** in
  images with `bluetooth` on, udev starts `thinclient-bluetooth-on@rfkillN.service` for each Bluetooth radio switch as
  it appears (the adapter's own switch appears only after its firmware loads), which lifts the software block and asks
  BlueZ to power the adapter. A hardware block is left and reported. The report's Bluetooth section starts with a
  one-line `state:` and carries the step's log lines.
- **Limits:** on a laptop this also leaves Bluetooth on for its other system. A hardware block (key, switch, firmware
  setup) needs a person at the PC (SOP triage "Phone sign-in finds no Bluetooth").
- **Checked:** unit tests (the laptop's switches, a named switch, a hardware block, BlueZ running or not, the udev rule
  and unit, the image keeps it only with Bluetooth on); the image in the virtual PC (no Bluetooth there: the step must
  stay quiet); on the laptop after the over-the-air update.
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-bluetooth-on`,
  `rootfs/etc/udev/rules.d/71-thinclient-bluetooth-on.rules`, `rootfs/etc/systemd/system/thinclient-bluetooth-on@.service`,
  `customize.sh`, `thinclient-support-report`; tests `test_thinclient_bluetooth.py`, `test_thinclient_report.py`; guide
  `docs/guides/thin-clients.md`, SOP `docs/sop/thin-client-image.md`, the module README. AI-assisted by Claude Code.

### Thin client: the stick is the one download and installs on any PC (P218, 10 December 2026)

- **Owner (10 December 2026):** "take out any working usb.key and use it to install efi image on any new pc ... even
  when a pc has an installed windows or a Linux os"; "make this stick accessible from inside the windows and linux and
  install efi boot image by using script"; "we'll not have a separate efi folder for download now. i'll get just a usb
  stick image and thats it"; "go".
- **Decision:**
  - **TC_INSTALL:** every stick gets a sixth partition after TC_VAULT: FAT32, GPT type basic data (0700), GPT
    attribute 60 (read-only for Windows), sized from the bundle (bundle plus a quarter plus 64 MB, rounded to 64 MB;
    256 to 4096 MB; about 0.9 GB today; `--install-mb`). It holds the install bundle (`install.cmd`, `windows/`,
    `linux/`, `efi/`, `live/`, `SHA256SUMS`, `README.txt`). The thin client never starts from it and never reads it at
    a normal start; no vault, node state, Wi-Fi name or settings are on it.
  - **The update keeps it current:** the signed list gains an optional `install` entry naming `install.tar` (the bundle
    without its `live/` folder; name, size, SHA-256). A stick downloads it into the slot it writes; once that version
    has started well, `thinclient-stick install` (a timer, five minutes after a start, only from the good slot with no
    trial) writes the bundle and the slot's system files onto TC_INSTALL. `install.cmd` and `SHA256SUMS` are removed
    first and written last, after every file is checked against the list, so a half-written drive is refused by the
    installers. Attribute 60 is lifted only while it writes (replaced 12 December 2026 by the P221 fix: the drive is
    written with the attribute set, which Linux ignores, so no start writes the partition table; `sgdisk -A` at every
    start had given sticks larger than their image a new protective MBR, which an old BIOS PC refused). A stick from
    before P218 gets partition 6 only in the
    unallocated room after its last partition (`sgdisk -e`, then `sgdisk -n` with exact sectors); with no room it logs
    "install drive skipped" and goes on. Nothing here can change how a stick starts. Images before P218 ignore the new
    entry; a desktop does not fetch it.
  - **The stick's install mode:** the stick's menu is hidden (a one-second wait; Shift or Esc shows it; since P249,
    14 December 2026, Space too). It offers
    "Install on this PC" and "Remove from this PC" after the thin client, never as the default. They start the good
    slot's signed system with `tc_mode=install|remove` and `systemd.unit=thinclient-install.target`: only the basic
    system and `thinclient-install` run on the text screen; the vault, the private network, the support screen and
    report stay off (`ConditionKernelCommandLine=!tc_mode=...`). It lists the PC's disks (never the stick it runs from
    or another thin-client stick), works only on a blank disk (a new GPT, a 512 MB EFI partition, then TC_DATA) or on a
    GPT disk with an EFI partition and 2 GB unallocated, and never shrinks, resizes or moves a partition. A disk with no
    room, an old BIOS layout, or BitLocker on any disk of the PC is listed with the reason and left alone: the installer
    inside the PC's own system handles those (Windows takes the room from C: and suspends BitLocker for one restart).
    The disk is confirmed by typing INSTALL or REMOVE. It runs the bundle's `linux/install-thinclient.sh --from-stick`,
    which keeps its record in memory and on the PC's EFI partition (`\EFI\thinclient-record\install.json`), so
    "Remove from this PC" finds it and runs `linux/uninstall-thinclient.sh --record`. A setup made from inside Windows or
    Linux is removed there. The new PC is approved like any new PC; nothing of the stick's identity is copied.
  - **Remove wipes TC_DATA** (decided 11 December 2026 within P218 by the owner's coordinator, after the virtual PC
    showed the removed TC_DATA's file system, vault file included, still on the disk): every remove path wipes TC_DATA
    before deleting it and says how much it wiped; the REMOVE confirmation is unchanged. Replaces: deleting the
    partition only.
    - **Linux** (`uninstall-thinclient.sh`, also the stick's "Remove"): the partition's own sectors overwritten with
      zeros, all of them up to 8 GB (2 GB by default), else each file overwritten and deleted and its first and last
      64 MB zeroed.
    - **Windows** (`uninstall-thinclient.ps1`), inside the TC_DATA volume only: a drive letter for a moment, each file
      overwritten with zeros and deleted, Windows' own `cipher /w` over all of its free space (zeros, ones, random), the
      letter removed; then the partition is deleted and C: grows back. Not by raw writes to the disk: a first version
      wrote zeros to `\\.\PhysicalDriveN` after deleting the partition, and was replaced the same day (a wrong offset
      on the disk that holds C: would destroy Windows, and it was untested there). If any step fails it stops before
      deleting the partition, says so, and leaves TC_DATA as it was, so it can be run again (as on Linux).
  - **The installed PC's menu finds every system at each start:** it searches every partition with an `\EFI` folder
    for Windows Boot Manager and other loaders (`shimx64.efi`, else `grubx64.efi`, else `systemd-bootx64.efi` in
    `\EFI\<name>\`), leaving out our own boot files, the fallback `\EFI\BOOT` copy and a stick's partitions. Debian's
    Microsoft-signed shim and grub stay the loader. The wait and the default line are new signed settings,
    ~~`boot_menu.seconds` (5, 1 to 30)~~ and `boot_menu.default` (`thinclient` or `other`), written by the thin client into
    its `grubenv`; while an update's trial is pending the thin client stays the default. Left out of the signed file at
    their defaults, so older images still take the file. **Replaced on 14 December 2026 by P249** (the menu shown for 5
    seconds at each start, tried in the virtual PC on 11 December 2026): `boot_menu.seconds` is 0 to 30 with 0, hidden
    until Space is held, as its default; see "Space opens the menu on every PC" below.
  - **One download:** `desktop_in_container.sh` is removed; `build_stick.sh` runs `build_desktop.sh` itself and prints
    the bundle's fingerprint for the release record. `build_desktop.sh` stays as the internal step.
- **Why:** one thing to build, publish, carry and keep current; any stick at hand sets up a PC, with or without a system
  on it. The install mode only uses space nobody uses, so it cannot damage a system, and the cases that need a shrink or
  BitLocker go to the installer that knows how. Limine and rEFInd were set aside as the menu: they are not
  Microsoft-signed, so Secure Boot would have to be off or keys enrolled.
- **Replaces:** the separate desktop bundle download (P195, 7 December 2026) and the menu's fixed Windows line (and the
  Linux script's own line for the PC's Linux).
- **Also fixed:** the Linux installer padded the desktop's `grubenv` with zero bytes instead of `#` (a NUL byte in
  the script), so grub could not save the trial state until the first update rewrote the file.
- **Costs and limits:**
  - The stick image is about 0.9 GB larger, and each stick start waits one second more for the hidden menu.
  - The settings server serves `install.tar` too (`integrations/headscale/settings-nginx.conf`): the server's
    configuration changes at the release.
  - The image adds Debian's `gdisk`, `efibootmgr` and `dosfstools` (advisories to check before the release).
  - Setting `boot_menu` in the signed file makes images before P218 refuse the file: set it only once all run P218.
  - The `other` default needs the menu to have found another system; if none, the thin client starts.
- **Tried in the virtual PC** (11 December 2026, an early test image, OVMF with Secure Boot on and Microsoft's keys):
  the stick built with partition 6 (attribute 60 set); the hidden menu opened with F4 and "Install on this PC" on a
  blank disk and on a disk with an EFI partition, a stand-in Windows and free space; the installed disk started alone
  with Secure Boot on and reached the kiosk; its menu listed the thin client, "Windows" and "ubuntu" (grub 2.12's
  wildcards, `probe` and `regexp` work); the "Windows" line chainloaded a Microsoft-signed stand-in under Secure Boot;
  the refusals for no room and for BitLocker; "Remove from this PC" (boot entry removed, old order back, other systems
  untouched); the signed menu settings written into the desktop's `grubenv`. Two defects found and fixed: the search
  loop reused the thin client's variable `tcdir`, so an installed PC restarted for ever; and the printers' timer
  brought the network up in install mode. **Not tried yet:** a real Windows Boot Manager, partition 6 added to a stick
  in use, Windows showing TC_INSTALL read-only, and real PCs.
- **Where:** `integrations/thinclient/build_stick.sh`, `build_desktop.sh`, `stick_in_container.sh`, `stick_manifest.py`,
  `templates/stick-grub.cfg`, `templates/desktop-grub.cfg`, `rootfs/usr/local/sbin/thinclient-install`,
  `thinclient-stick` (`install`, `menu`), the `thinclient-install` and `thinclient-stick-install` units,
  `linux/install-thinclient.sh` (`--from-stick`), `linux/uninstall-thinclient.sh` (`--record`), `tcsettings.py`,
  `thinclient.py`, `thinclient-settings`; `integrations/headscale/settings-nginx.conf`; SOP
  `docs/sop/thin-client-image.md` ("Set a PC up from a stick"), guide `docs/guides/thin-clients.md`, the module README,
  register THINCLIENT-7 and THINCLIENT-8; tests `tests/test_thinclient_install.py`, `test_thinclient_desktop.py`.
  AI-assisted by Claude Code.

### Thin client: the "Web" app, thin-client side, without the compositor (P219, 10 December 2026)

- **Why (owner):** some work is done on outside sites (the income tax, GST and e-way bill portals) that must not run
  in the Desk's browser; the thin client should open them in a separate, locked-down browser from the Desk bar, with
  files passing to and from Drive. Owner's "go" for the build on 10 December 2026.
- **Decision (owner: "go"):**
  - a second Chromium as its own user (`tcweb`) in a systemd sandbox, with its own policy folder (the sites' hosts
    only), its profile and a handover folder in memory, and a firewall rule for its user: name lookups and the outside
    world on `web.ports`, never this machine, the office networks or the private network;
  - a root service (`thinclient-web-ctl`) owns the session, the files, the firewall rule, the browser's unit and the
    wipe; the Desk calls a helper on 127.0.0.1:8768 (the kiosk user), which answers only the Desk's origin, the
    kiosk user's sockets, the right Host and a token made at every kiosk start that the kiosk's own extension gives to
    the Desk's page; the Desk's start address carries `thinclient=1`;
  - operational choices are signed settings with defaults and ranges: `web.sites` (empty: off; never the Desk's own
    domains), `web.idle_minutes` 15 (5 to 240), `web.save_seconds` 60 (10 to 300), `web.handover_mb` 256 (32 to 1024),
    `web.memory_max_mb` 1200 (400 to 3000), `web.ports` 80 and 443, `web.pdf_download` true; the `web` group is left
    out of the signed file at its defaults, so older images still take it;
  - every user of a thin client; idle means no input in the Web window; saved downloads stay until Close or the wipe;
    PDFs are downloaded; one second window only to an allowed address, never a tab; no extra shortcut; copy and paste
    both ways; the security-context launcher in the first version (with the compositor);
  - the window side is behind one small interface (`tcwindow.py`); with cage the Web app is unavailable. The
    compositor that replaces cage waits for the owner's written choice (recommended: sway; alternative: labwc).
    **Replaced 11 December 2026:** the owner chose sway (next entry).
- **Replaces:** nothing (new). The kiosk's extension now also passes the token; the extension's way back to the Desk
  carries `thinclient=1`.
- **Not yet:** the compositor, the Web bar and the security-context launcher (built with sway, next entry); testing on
  the test VM's virtual PC. Other addresses the three sites need (their login, captcha and payment pages) are added
  with the owner's approval, by an over-the-air settings update.
- **Where:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcsettings.py`, `tcweb.py`, `tcwindow.py`,
  `rootfs/usr/local/sbin/thinclient-web-ctl`, `thinclient-web-helper`, `thinclient-consent-host`,
  `rootfs/etc/systemd/system/thinclient-web*.service`, `thinclient-kiosk.service`, `rootfs/usr/local/bin/thinclient-web-browser`,
  `rootfs/usr/share/thinclient/web/`, `web-extension/`, `consent-extension/`, `templates/thinclient-browser.template`,
  `thinclient.py`, `customize.sh`; tests `test_thinclient_web.py`; guide `docs/guides/thin-clients.md` (section 7),
  SOP `docs/sop/thin-client-image.md` ("The Web app's sites"), the module README; register THINCLIENT-9. AI-assisted
  by Claude Code.


### Thin client: sway replaces cage; the Web app's workspaces, bar and security context (P219, 11 December 2026)

- **Why (owner):** the Web app needs a second window beside the Desk, and cage shows one window only. The owner chose
  sway on 11 December 2026 ("go 1"), after being told that sway's last release (1.12, 25 May 2026) is older than the
  three months the tool rules ask for; that point is accepted by the owner and recorded in the private records with
  its correction. labwc stays the alternative on record: its Debian 13 package (0.8.3-1) depends on Xwayland, and it
  needs waybar and wlrctl for the bar and the switching. cage is retired.
- **Licence:** sway, swayidle and swaybg are MIT (their LICENSE files, sway's at tag 1.10.1, read 11 December 2026):
  commercial use and our branding allowed; the notices stay in the image (`/usr/share/doc/*/copyright`).
- **Pinned:** the Debian 13 packages from the image's snapshot `20261201T000000Z` (trixie main; trixie-security at
  that snapshot has none of them): sway 1.10.1-2 (with swaybar), swayidle 1.8.0-1, swaybg 1.2.1-1 (pulled in by
  sway), libwlroots-0.18 0.18.2-3. Nothing is pulled in from Xwayland any more (cage's package depended on it).
- **Advisories checked (11 December 2026):** security-tracker.debian.org (source packages sway, swayidle, swaybg,
  wlroots), OSV (`Debian:13`) and GitHub's advisories for swaywm/sway: none open for sway 1.10.1-2, swayidle 1.8.0-1
  or swaybg 1.2.1-1. wlroots 0.18.2-3: **CVE-2026-121604** open (an out-of-bounds read in `xwayland/xwm.c`, fixed in
  0.20.2; Debian lists trixie as vulnerable, no severity given). It needs X11 clients through Xwayland: the image has
  no Xwayland and sway runs with `xwayland disable`, and the build stops if the package is installed. Disposition: not
  reachable in our image; re-checked at every snapshot move (SOP).
- **Decision:**
  - sway runs the kiosk (`thinclient-kiosk.service`, user `kiosk`, the same PAM session and console settings) with our
    configuration only: no key bindings at all (no workspace switch, reload or exit by key), `srvrkeys:none`
    (Ctrl+Alt+F1 to F12 never switch consoles), no Xwayland, no sway messages; the Desk's workspace first. Without Web
    sites the screen is as before: the Desk alone, no bar;
  - the Desk and the Web app are two workspaces; the bar "web" ("← Desk", "Close", from `thinclient-web-bar`) is
    invisible except on the Web workspace; `thinclient-web-ctl` switches over sway's IPC socket at
    `/run/thinclient-sway/ipc.sock` (**replaced 12 December 2026** by P231: the Web window below the Desk bar, no bar
    of its own; see "Thin client: the Web window opens below the Desk bar (P231)");
  - every new window is placed by the user its program runs as (the Web user's to the Web workspace and never full
    screen, the kiosk's to the Desk, anything else closed), because sway 1.10.1 has no criteria for the security
    context; `FullscreenAllowed: false` in the Web policy as well;
  - the Web browser connects through its own Wayland socket registered with `wp_security_context_manager_v1` (no
    screen capture, fake input, background clipboard or window list), written against the Wayland wire protocol with
    Python's standard library (`tcwayland.py`), so no package is added; the socket accepts only while the session
    lives;
  - swayidle tells `thinclient-web-ctl` after 30 seconds without input and when someone is back; the idle time counts
    from the last input;
  - with sites, the kiosk browser is never slowed while hidden (`--disable-backgrounding-occluded-windows`,
    `--disable-renderer-backgrounding`, `--disable-background-timer-throttling`), so the Desk keeps saving downloads;
  - a support request brings the Desk to the front before the consent prompt;
  - the virtual PC has no GPU: the test profile sets `boot.software_render` (`WLR_RENDERER=pixman`), which the check
    refuses without `boot.serial_log`. Real thin clients get no renderer setting: wlroots picks one itself and falls
    back to the processor on a PC without a working graphics driver.
- **Also decided by the owner (11 December 2026):** digital signature (DSC) filing stays on a normal PC (a USB token
  and its signer program cannot work on a thin client); thin clients file with Aadhaar OTP or EVC. Thin clients never
  reach SMB shares or the office network; files reach them through Drive (people already have their department's
  space).
- **Replaces:** cage as the kiosk compositor (P166, 2 December 2026) and the "compositor waits for the owner" line of
  the previous entry.
- **Not yet:** testing on the test VM's virtual PC (the list is in the thin-client guide, section 7), then on a real
  thin client (its graphics with sway, two screens).
- **Where:** `integrations/thinclient/rootfs/usr/share/thinclient/sway/config`, `thinclient-kiosk.service`,
  `thinclient-web.service`, `rootfs/usr/local/lib/thinclient/tcwindow.py`, `tcwayland.py`, `tcsettings.py`,
  `rootfs/usr/local/sbin/thinclient-web-ctl`, `thinclient-web-bar`, `thinclient-vnc-gate`, `thinclient-vnc`,
  `thinclient.py`, `customize.sh`; tests `test_thinclient_sway.py`, `test_thinclient_web.py`, `test_thinclient.py`,
  `test_thinclient_consent.py`; `docs/open-source.json` (sway adopted, labwc considered, cage retired); guide
  `docs/guides/thin-clients.md` (section 7), SOP `docs/sop/thin-client-image.md`, the module README; register
  THINCLIENT-10 (THINCLIENT-1's cage part replaced). AI-assisted by Claude Code.

### Thin client: the browser's own pages are blocked, and the print preview shows again (P194, 11 December 2026)

- **Why:** since Chromium 147 the kiosk policy's `URLBlocklist ["*"]` no longer covers the browser's own pages. On the
  kiosk's Chromium 156 (156.0.8078.129, Debian 13), with the kiosk's own policy and flags, Ctrl+H, Ctrl+J,
  Ctrl+Shift+Delete and Ctrl+Shift+O opened history, downloads, "clear browsing data" and bookmarks, and
  `chrome://settings`, `policy`, `flags`, `extensions`, `inspect`, `version`, `gpu`, `management`, `password-manager`
  and the other `chrome://` pages loaded (checked on the test VM). `chrome-untrusted://`, `devtools://` and
  `view-source:` were already refused, and developer tools were already off (`DeveloperToolsAvailability` 2). The same
  check showed that `*` refused print preview's own pane (`chrome-untrusted://print`): the preview stayed on
  "Loading preview".
- **Decision (owner: "4 yes", go of 11 December 2026):** block each internal scheme (`chrome://*`,
  `chrome-untrusted://*`, `devtools://*`, `view-source:*`), and list the pages the shortcuts and the menu open by name
  as well, in case a later Chromium narrows the scheme entries as it narrowed `*` (names alone were tried: they block
  only the pages named). The kiosk keeps only what it needs, allowed by exact name (the more specific entry wins):
  `chrome://print` and `chrome-untrusted://print` (print preview and its pane) and the PDF viewer. Our consent
  extension has no pages of its own to keep.
- **Left as they are (not pages):** Shift+Esc shows the browser's task manager (a list; "End task" is already off by
  policy). ~~Ctrl+N opens a second browser window with an address bar, where only the allowed hosts open.~~ Replaced
  the same day: see "Thin client: no second ordinary browser window".
- **Where:** `tcsettings.py` (`INTERNAL_SCHEMES`, `INTERNAL_PAGES`, `KIOSK_BROWSER_PAGES`, `chromium_policy`);
  `tests/test_thinclient.py`; register THINCLIENT-1; guide `docs/guides/thin-clients.md` section 4; SOP
  `docs/sop/thin-client-image.md` (the try step, the failure table); the module README. AI-assisted by Claude Code.

### Thin client: the Web browser loads its own extension; no "block every extension" entry (P219, 11 December 2026)

- **Why (owner, 11 December 2026: "go, remove the no-extn rule"):** on the test VM's virtual PC neither the Web
  browser's extension nor the kiosk's consent extension loaded: Chromium 156 refuses every unpacked extension while
  `ExtensionInstallBlocklist` holds `*`, whatever the allowlist says. The main entry for this decision, with the kiosk
  side, is P194's (pull request #325); this entry covers the Web browser.
- **Decision:** the Web policy has no `ExtensionInstallBlocklist`; it has `BlockExternalExtensions` (no extension from
  outside the image) and keeps `ExtensionInstallAllowlist` with our extension's identity. The extensions page and the
  Web Store stay behind the URL filter (`*`, `chrome://*`), developer tools stay off, and `DownloadRestrictions` 1 stays.
- **Checked on the virtual PC (11 December 2026, Chromium 156):** under the new Web policy our extension starts (its
  service worker runs); `chrome://extensions` stays blocked; a CRX offered by a site is not installed (no download at
  all under the Web policy; "Blocked, unknown source" even with downloads and install sources allowed).
- **Replaces:** the `ExtensionInstallBlocklist ["*"]` line of the Web policy (P219, 10 December 2026).
- **Where:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcsettings.py` (`web_policy`, and the kiosk's
  `chromium_policy` line as in #325); tests `test_thinclient_web.py`, `test_thinclient.py`; guide
  `docs/guides/thin-clients.md` (section 7); register THINCLIENT-9. AI-assisted by Claude Code.

### Thin client: no second ordinary browser window (P194, 11 December 2026)

- **Why:** Ctrl+N opened a second, ordinary browser window with an address bar (only the allowed hosts opened in it).
  Owner, told that the consent extension can close such windows while keeping the Desk's own: "block it".
- **Decision (owner: "block it", go of 11 December 2026):** the kiosk's consent extension closes a new "normal" window
  none of whose tabs a page opened (no opener tab), unless it is the only normal window. The Desk's own windows stay.
  No new permission (the windows API needs none; the extension already has "tabs").
- **Checked on the test VM:**
  - What Chromium 156 reports:
    - Ctrl+N: a "normal" window whose tab has no opener;
    - `window.open` with a size (print view, sign-in): a "popup" window opened by the page;
    - a `target=_blank` link, or `window.open` without a size: a tab in the same window, opened by the page;
    - Ctrl+Shift+N: nothing (private windows are off).
  - With the rule: Ctrl+N leaves no window; the Desk's pop-ups and links behave as before.
- **Found at the same check (not changed here):** under the kiosk policy's `ExtensionInstallBlocklist ["*"]`,
  Chromium 156 refuses to load the consent extension from the command line. Its log says "Loading of unpacked
  extensions is disabled by the administrator". `ExtensionSettings` with "*" blocked and `ExtensionAllowedTypes` gave
  the same refusal; the extension loaded only without the "*" entry. Settled the same day: see "Our own extensions
  load again" below. The rule above was checked with the extension loading.
- **Where:** `rootfs/usr/share/thinclient/consent-extension/background.js`; tests `tests/test_thinclient_consent.py`
  (`KeyboardWindows`); register THINCLIENT-1; guide `docs/guides/thin-clients.md` section 4; SOP
  `docs/sop/thin-client-image.md` (the try step); the module README. AI-assisted by Claude Code.

### Our own extensions load again: the "no extensions" rule is replaced by BlockExternalExtensions (P194, 11 December 2026)

- **Why:** with the kiosk policy's `ExtensionInstallBlocklist ["*"]`, Chromium 156 refuses every `--load-extension`,
  our consent extension included ("Loading of unpacked extensions is disabled by the administrator"). So on thin clients
  built until now, three things could not run: the support consent prompt (the gate failed closed: support was
  refused, never shown without consent), the return to the Desk from a refused page, and the Ctrl+N rule. The same
  refusal came with `ExtensionSettings` ("*" blocked, ours allowed) and with `ExtensionAllowedTypes`.
- **Decision (owner: "go, remove the no-extn rule", 11 December 2026):** the kiosk's policy drops
  `ExtensionInstallBlocklist ["*"]` and gets `BlockExternalExtensions`. No other extension can arrive:
  - there is no store (every address outside the allowed hosts is blocked);
  - the extensions page is blocked (`chrome://*` and `chrome://extensions` by name);
  - Chromium refuses extension files from websites;
  - the profile is empty at every start;
  - extensions placed by other programs are refused (`BlockExternalExtensions`).
  `DeveloperToolsAvailability` stays 2. Neither `ExtensionAllowedTypes` nor `ExtensionDeveloperModeSettings` is needed.
- **Replaces:** the "no extensions" line of the kiosk's policy (P166, 2 December 2026; `ExtensionInstallBlocklist
  ["*"]` with our consent extension allowed by identity, P194, 7 December 2026).
- **Checked on the test VM** (container, Chromium 156.0.8078.129, the kiosk's rendered policy and flags):
  - our consent extension's worker runs;
  - a CRX file served by a page on an allowed address was fetched and left unconfirmed, and nothing was installed;
  - an external-extension file in `/usr/share/chromium/extensions` was refused; without `BlockExternalExtensions` the
    same file installed its extension (the control);
  - the extensions page shows "This page is blocked".
  - Under sway (the P219 compositor), the Desk's Ctrl+N had made a hidden 0x0 second window: once the extension loads,
    the Ctrl+N rule closes it. Chromium reports it as a "normal" window whose tab is not listed yet, and the rule looks
    again. The Desk's popups (print view, sign-in), links and `window.open` without a size stay (checked on X11).
- **Where:** `tcsettings.chromium_policy`; tests `tests/test_thinclient.py`, `tests/test_thinclient_consent.py`;
  register THINCLIENT-1 and THINCLIENT-3; guide `docs/guides/thin-clients.md` sections 4 and 5; SOP
  `docs/sop/thin-client-image.md` (the try step); the module README. AI-assisted by Claude Code.

### Face captures approved only on the key phone and only when the admin allows it (MDD-3, MDD-3b, 10 December 2026)

- **Why:** the phone app hides the approve button of a matched team capture until the project manager may see the
  capture's photo in the app; a changed phone could still send the approval. The server now holds the same line.
- **Decision:**
  - two admin settings in Phone App Settings, both yes/no and `no` by default, sent to the app in `bootstrap`'s
    `settings`: `face_approve_on_phone` (the project manager may approve a face capture on the key phone; while no, a face
    capture can only be rejected) and
    `signout_on_unauthorized_client` (a sign-in renewal answered `unauthorized_client` ends the sign-in on the phone,
    as an expired one does; the app applies it);
  - whoever may change Phone App Settings may change them (the admin); no new role;
  - while `face_approve_on_phone` is no, a face capture can only be rejected (approvals happen only on the key
    phone): `face_queue_resolve` is refused `approve_off` from every device (a phone, a tablet, the Apple sign-in
    route, a computer, a QR sign-in), checked before the verify guard so a computer opens no phone request (owner's
    review of #311), and before the capture is read (nothing kept, so a resend after the switch is carried out);
    `face_queue_reject` always works. With the setting yes, the verify rule keeps approvals on the key phone as
    before.
- **Where:** `custom_hr/app_settings.py`, the Phone App Settings doctype, `custom_hr/face_queue.py` (`resolve`),
  `custom_hr/face_offline.py` (`CODES`), API.md, the module README, `docs/guides/field-attendance.md`,
  `docs/guides/device-and-presence.md`; tests in `tests/test_custom_hr_app_settings.py` and
  `tests/test_custom_hr_roles_and_moves.py`. AI-assisted by Claude Code.

### Honest answers after a lost call, and the account code in a header (RS-1, DA-2, 10 December 2026)

- **Why:** a call that wrote down its request ID and then ended without its answer left a row that `request_status`
  answered `in_progress` until the 90-day purge, so the phone could not tell "still running" from "dropped". And a
  POST's 401 may reach the phone app without its body, so the code `account_disabled` (DA-1) could be lost.
- **Decision:**
  - `request_status`: a row without its answer older than `ABANDONED_AFTER` (10 minutes, as `once` already uses)
    answers `not_received`, `received: false`; the app sends the call again with the same ID, and `once` removes the
    row and carries the call out once. `request_status` is a GET and writes nothing. A younger row still answers
    `in_progress`. `ABANDONED_AFTER` must stay above the web server's and the workers' timeouts.
  - `require_user`: a disabled user's 401 also carries the header `X-Unformat-Code: account_disabled` (the app
    headers' prefix, as `X-Unformat-Send-Token`), through Frappe's `frappe.local.response_headers`, which Frappe v16
    adds to every answer, an error's too. Not signed in: still no code and no header.
- **Not decided here:** whether a disabled user's sign-in can still be renewed (the second half of DA-2).
- **Where:** `custom_hr/request_log.py` (`status`), `custom_hr/access.py` (`require_user`, `CODE_HEADER`), API.md,
  the module README, `docs/guides/phone-app.md`; tests `tests/test_request_ids.py`,
  `tests/test_custom_hr_account_disabled.py`. AI-assisted by Claude Code.

### Three small additions for the phone app: chat name, mail read alert, automatic check-out time (CH-T2, ML-A1, AT-1, 10 December 2026)

- **Why:** the app keeps Chat closed without the person's chat name; a mail read on the web never cleared the
  phone's mail alert, because the `read` alert did not say what was read; My attendance could not show when the
  automatic check-out is due.
- **Decision (all additive):**
  - `bootstrap` answers `chat_name`: the User's `custom_chat_name` (the chat module's field), or null; read only
    when the site has the field, so a site without chat still starts;
  - the mail `read` alert carries `what: "mail"`; `what` joins the push message's allowed extra fields;
  - `my_attendance` answers `auto_checkout_at` (already on Field Attendance Entry).
  - Contract fingerprint renewed (`my_attendance` changed); older apps ignore the new fields; no minimum raised.
- **Where:** `custom_hr/app_start.py`, `notifications/mail.py`, `mobile_push/rules.py` (`EXTRA`), `custom_hr/api.py`,
  `custom_hr/contract.py`; API.md, the custom-hr, notifications and mobile-push READMEs,
  `docs/guides/notifications-and-phone-alerts.md`; tests `tests/test_custom_hr_app_settings_site.py`,
  `tests/test_mail_alerts.py`, `tests/test_mobile_push.py`, `tests/test_native_bootstrap.py`. AI-assisted by Claude Code.

### Thin client: a PC that already has it gets one choice, Upgrade, Remove or Cancel, from the stick, Windows and Linux (P218, 11 December 2026)

- **Owner (11 December 2026):** "if i boot pc with this key and if that pc happens to have thinclient already, it can
  compare the two and give a choice if the use wants to upgrade or remove the installed image and bring the
  bootloader back to bootable state"; "when usb.key is run within windows or linux, it gives the same functionality";
  "yes add it to the list", then "yes add all four, go" for the single-shot build.
- **Decision:**
  - **One screen in three places.** Started from the stick (both hidden-menu lines list a PC's existing setup), in
    Windows (`install.cmd`) and in Linux (`linux/install-thinclient.sh`): "Installed: X · This stick (bundle): Y",
    1 Upgrade, 2 Remove, 3 Cancel. Upgrade needs only the number (it keeps everything and falls back by itself); Remove
    needs REMOVE typed; INSTALL stays typed for a new setup. `-Action Upgrade|Remove` (Windows) and `--upgrade` /
    `--remove` (Linux) choose without asking; the stick passes its choice that way.
  - **Upgrade** is the one already used by `install.cmd` (10 December 2026), now also in Linux and from the stick: the
    new system into the slot not in use, each file checked, the boot files and the menu replaced, the boot entry put
    first (made again if it was lost), the trial written last. The vault stays, so the PC's approval and saved Wi-Fi.
    A setup that stopped part-way can only be removed; the same version offers nothing to upgrade.
  - **Finding a setup from the stick:** every installer keeps a copy of its record on the PC's EFI partition
    (`\EFI\thinclient-record\install.json`, with `origin`: stick, linux or windows); before this only setups from the
    stick did. For setups made before: our boot files plus the TC_DATA ID in our menu, and for one made inside Windows,
    Windows' own record read read-only (ntfs3) when C: is not BitLocker-locked. The disk and partition are the ones the
    stick sees now; firmware entry numbers are taken only from Linux and stick records (Windows names its entries
    otherwise; the scripts then find ours by its loader, `\EFI\thinclient\shimx64.efi`).
  - **BitLocker:** the stick changes nothing on such a PC and sends the person to `install.cmd`, which suspends
    BitLocker for one restart, as for a new setup.
  - **A Windows setup removed from the stick** cannot grow C: or set Fast startup back (Windows is not running): its
    space stays unallocated, and Windows' record is renamed `install.json.removed-from-stick` when the volume can be
    written (ntfs3 refuses a hibernated or unclean one). `uninstall-thinclient.ps1` in Windows, or `install.cmd`
    before anything else, then finishes: the task and Windows' copy of the entry removed, C: grown back to its old
    size, Fast startup as it was.
  - **TC_DATA is 4096 MB on a new desktop setup** (P222: room for two versions as the system grows; before 2048 MB).
    Without a size given by hand, a disk or C: without room for it gets 2048 MB with a note. An upgrade makes a smaller
    TC_DATA 4096 MB where that is safe: in Windows when it sits right after C: and C: can give the room, through C:
    (its files copied and checked, TC_DATA deleted and made again larger, the files back and checked, the menu
    naming the new partition at once; stages `regrow-copied`, `regrow-deleted`, `regrow-made` in the record, so a
    stop part-way is picked up by running `install.cmd` again, and the uninstaller wipes a copy left on C:); in Linux
    and from the stick only an ext4 TC_DATA into unallocated space right after it, at the same start and partition ID.
    Otherwise it keeps its size and says so.
- **Why:** one tool, wherever the person stands, for the three things that happen to a PC that already has the thin
  client; the stick could already remove only its own setups, and Linux refused a second run. Upgrading keeps the
  approval, so no administrator is needed for a new version.
- **Replaces:** the stick's "Remove" for stick setups only and its refusal "the thin client is already on this disk";
  `install.cmd` upgrading without asking; the Linux installer's refusal "already set up ... Run uninstall first"; the
  2048 MB TC_DATA default on desktops.
- **Costs and limits:**
  - Growing TC_DATA in Windows moves its files through C: for a moment (C: needs that much free); a power cut between
    the stages leaves the PC starting Windows only until `install.cmd` is run again (the files wait on C:).
  - A Windows setup removed from the stick needs Windows afterwards to get C:'s space back.
  - Not tried on a real Windows PC: the PowerShell is parse-checked and its logic test-read; the Linux and stick paths
    are tried in the virtual PC (see the pull request).
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-install`, `linux/install-thinclient.sh`
  (`--upgrade`, `--remove`, `--record`), `linux/uninstall-thinclient.sh`, `windows/install-thinclient.ps1` (`-Action`),
  `windows/uninstall-thinclient.ps1`, the Windows and Linux READMEs, the module README; SOP
  `docs/sop/thin-client-image.md` ("Set a PC up from a stick", "Upgrade a PC that already has the thin client", "A
  Linux PC"), guide `docs/guides/thin-clients.md`; tests `tests/test_thinclient_install.py` (`AlreadyOnThePC`,
  `RecordHelpers`), `tests/test_thinclient_desktop.py`. AI-assisted by Claude Code.

### Thin client: the stick also starts old BIOS PCs, and the system image is checked at every start (P221, 11 December 2026)

- **Owner (11 December 2026):** an old office PC (Windows 7 on an MBR disk, 8 GB, Core 2 Duo E7500, TPM 1.2 switched
  off) did not start from the stick: "its decent enough to run our kiosk so i want to take advantage of it". Offered
  network boot again or a stick that also starts the BIOS way: "i like your idea". On the stick's protection: "can you
  chk signatures when our thinclients start regardless its on bios or efi". The list with both: "yes add all four, go".
- **Decision:** every stick carries GRUB's BIOS loader as well (partition 7 `TC_BIOS`, in the gap before partition 1,
  so partitions 1 to 6 keep their numbers), reading the same menu and boot state; one image for every PC. A BIOS PC
  runs from the stick; the stick does not install onto MBR disks (**replaced in part 13 December 2026** by P233: "Erase this
  PC and install the thin client only" erases such a disk and writes the stick's layout onto it). Every start, UEFI and BIOS, checks the slot's system
  against the signed list the slot keeps (written by every update, and by `build_stick.sh --signed-list` into a new
  stick's first slot) with the update keys built into the image; a slot that fails is not started (a trial gives way
  at once, a good slot to the other one when it checks out, else the PC turns off).
- **Why:** old PCs that run the kiosk well are kept in use without a boot server (network boot stays retired: it needs
  a server on every branch's network and an approval at every start). Secure Boot checks the boot loader and the
  kernel only, so before this nothing checked the start-up image or the system image at start, on any PC.
- **Accepted by the owner (a known exception):** BIOS PCs start without Secure Boot, and on a PC without a TPM 2.0 the
  stick's saved state is bound to the PC's hardware IDs, which is weaker than a TPM seal. The image check is the
  partial cover; its checker is on the stick too, so a determined attacker with the stick in hand can replace both.
  A seal that records what started (TPM 2.0 measured boot) is a later item.
- **How:** GRUB's BIOS loader is written into the image by hand, as `grub-bios-setup` does on a real disk (the start
  code's pointer to core.img at 0x5c, "the drive the BIOS started" at 0x64, the floppy check at 0x66; diskboot's list
  of sectors), so the stick is still made without loop devices. The protective MBR's entry stays inactive, as the UEFI
  specification wants; `--pmbr-active` makes a stick for an old BIOS that needs it. The check replaces live-boot's own
  media check (`Verify_checksums`, which restarts the PC when it passes and is never used here).
- **Alternatives:** network boot (retired 7 December 2026; see that entry); `grub-bios-setup` with a loop device
  (needs a privileged container); dm-verity over the system image (no start-up cost, checked as it is read; needs a
  hash tree in every update and a change to how live-boot mounts the image; a later option if the start-up cost
  matters); a second stick image for BIOS PCs (two downloads, against "one stick image").
- **Where (SOP, guide):** `docs/sop/thin-client-image.md` ("An old BIOS PC", the checks), `docs/guides/thin-clients.md`
  (section 4, section 5), register THINCLIENT-11, `integrations/thinclient/README.md`.
- **Wired into P222's boot sets (12 December 2026, owner's go of 11 December 2026):** the BIOS loader (core.img,
  already carrying the list of its own sectors: start 35, loaded at segment 0x820) and grub's BIOS modules ride in
  every update's `boot.tar` (`i386-pc/`), so an update that brings a newer GRUB refreshes the BIOS way too. At the
  promotion of a boot set that started well, the modules go into `EFI/debian/i386-pc` (core.img's prefix, the one
  place both sides now use), then core.img into partition 7, written whole and read back; the MBR's start code never
  changes, since partition 7 always starts at sector 34. The first menu file finds TC_EFI on a BIOS start through
  `$prefix` (GRUB's BIOS loader sets `$cmdpath` to the whole disk), then `$root`. On every start, BIOS and Secure Boot
  off included, a new grub or MokManager must be signed by the new shim's own key before it goes in, since the same
  stick may later start a UEFI PC; the firmware's db and dbx are checked only where Secure Boot is on.

### Thin client: the vault is sealed to what started the PC (P224, 12 December 2026)

- **Owner (12 December 2026):** after the open GRUB advisories and the gap that the start-up image's own check sits on
  the stick, offered "accept and wait" or "systemd-boot and the TPM seal now": "If you want them addressed now, do B
  and C together ... do this".
- **Decision:** on a PC with a TPM 2.0 started by systemd-boot (P223), the stick's vault is sealed to PCRs 4, 7 and 9
  (SHA-256): the boot programs and kernel, the Secure Boot state, and the start-up files with the command line. Before
  every restart into something new (an update's trial, new boot files) and at every good start, the stick predicts the
  coming start's values from the PC's own TPM event log and adds a seal for it; seals no start can use are removed.
  A failed unlock starts the PC as a new one with an approval code, as before, and the support report names the PCRs
  that changed.
- **Why:** Secure Boot checks the boot programs and the kernel, not the start-up files that hold the system image's
  check (P221). With the seal, a stick whose start-up files, kernel or boot programs were changed outside an update
  does not open its saved state, so it cannot join as one of ours; it can only ask for an approval nobody expects.
- **PCR choice:** 4 (shim, systemd-boot and the kernel, each by Authenticode hash), 7 (Secure Boot state and the
  authorities that approved each program), 9 (the kernel's EFI stub measures the command line and the initrd there,
  and nothing else on these PCs). Left out: 0 to 3 (the PC's firmware: a BIOS update would lock the PC out) and 5
  (the partition table and loader.conf, rewritten at every trial; systemd-boot 257 measures loader.conf there). 12
  holds the same command line as 9. Measured on the test VM (OVMF with Secure Boot, swtpm, Debian's signed shim 16.1,
  systemd-boot 257.13 and kernel 6.12): replaying the event log gives every PCR; the command line is measured in
  UTF-16 with its closing NUL.
- **How:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcseal.py` (parse and replay the event log,
  predict, enroll with `systemd-cryptenroll --tpm2-pcrs=4:sha256=…+7:sha256=…+9:sha256=…`, keep a record of what each
  seal is for on TC_DATA); `thinclient-tailnet` seals a new vault this way; `thinclient-stick` re-seals after `update`
  and `boot` (holding them when the seal cannot be made) and at `good`, and has a `seal` command. A new shim's seal
  leaves PCR 7 out (a new shim may be approved by another key and brings its own SBAT level), and the next good start
  seals with PCR 7 again. Debian 13 does not ship `systemd-pcrlock`, so the prediction is ours (about 150 lines).
  A wrong prediction must not lock thin clients out: when the vault does not open on a trial start, the trial gives
  way as a failed one (`thinclient-stick giveup`) and the PC restarts into the good start, whose seal is always kept
  until the next good start; only a start that is not a trial makes a new vault and asks for an approval.
  P224 also fixed P222's Authenticode hash (the certificate table entry was 32 bytes off, so its dbx check never
  matched).
- **Accepted with it (owner, 12 December 2026: "yes, accept one approval after manual upgrade"):** an upgrade made by
  an installer (Windows, Linux, the stick's own Upgrade) changes the boot files without re-sealing, so it costs one
  approval on PCs sealed this way; the administrator approves it (SOP step 14). Alternative set aside: installers
  that only stage the upgrade, which the running thin client then switches to and re-seals (about half a day of
  work). A Secure Boot database update costs one approval, as before. The BIOS exception is unchanged (no TPM 2.0: the hardware fingerprint). GRUB keeps the PCR 7 seal.
- **Alternatives:** `systemd-pcrlock` (not in Debian 13); a signed PCR policy (`--tpm2-public-key`, for unified
  kernel images, which we do not build); sealing PCR 0 to 7 (locks a PC out at every firmware update); keeping PCR 7
  alone (a changed stick still joins).
- **Where (SOP, guide):** `docs/sop/thin-client-image.md` step 14, `docs/guides/thin-clients.md` section 4,
  `integrations/thinclient/README.md`.
### Thin client: only the listed system layers start, and a release stick refuses a slot without its list (P221, 12 December 2026)

- **Owner (12 December 2026):** "go 1", on the two gaps the combined build's virtual-PC tests found in the image
  check: an extra `zz-*.squashfs` beside a verified system was still started, and deleting a slot's `latest.json` and
  its signature made the slot start "unverified" instead of refused. Asked for: the check loads only the layers the
  signed list names; a stick made at release refuses a slot whose list is missing; test sticks keep starting
  "unverified".
- **Decision:** (1) the check refuses any file live-boot would take as a system layer besides the checked image (its
  own patterns, in the image's folder and per-PC subfolder, and `*.module` files), on every stick; start options that
  make live-boot take a system from elsewhere stop the start. (2) `build_stick.sh --signed-list` marks the stick a
  release stick in three places (TC_EFI, slot A, slot B; an office desktop installed from it on TC_DATA, `live/`,
  `live-b/`); any one mark, or `tc_release=1` on the start line, makes a missing list or update key a refusal. An
  update of a release stick marks the slot it writes; the install drive and both installers carry the list and mark.
- **Why refuse rather than leave out:** the start-up image could drop unlisted layers from what live-boot mounts, but
  an unlisted layer on our stick has no honest source (no update or tool writes one), so it is treated as a changed
  stick and reported, as a changed file is. Refusing also covers what a `*.module` file or a start option would
  select, which leaving files out would not.
- **Why three marks and not one place:** nowhere on the stick can a mark be kept from someone who can write to it; the
  start line is in the boot menu, which is not signed either. Three marks on three partitions turn "delete two files"
  into a deliberate change of the stick, while a test stick made without a list keeps working. **Honest limit:**
  whoever can write the stick can remove every mark, as they can replace the start-up image that holds the check
  (Secure Boot checks only the boot loader and the kernel). The marks and the layer check stop accidents and the easy
  ways; the TPM seal (P224) is what keeps a changed stick out of our network: it seals the stick's saved state to the
  measured start chain (kernel and start-up image), so a changed one asks for approval instead of joining as ours.
  P224 may also seal to the check's own result, which would make a deleted list count there too.
- **Alternatives:** leave unlisted layers out instead of refusing (above); a mark inside the start-up image or the
  system image (the same image is used for test sticks before the list is signed at release, so it cannot say which
  kind of stick it is on); a mark only on the start line (one line in an unsigned menu file); dm-verity (checks as it
  reads, but changes nothing about who can rewrite the stick).
- **Where (guide, SOP):** `docs/guides/thin-clients.md` (section 4, section 5), `integrations/thinclient/README.md`,
  `docs/sop/thin-client-image.md` (the release stick is made with `--signed-list`).

### Thin client: updates bring the boot files too, and new sticks have 2.5 GiB slots (P222, 11 December 2026)

- **Owner (11 December 2026):** "we built so many iterations literally we're stuck in this eternal build loop. now that
  you're keeping everything OTA compatible. do you think this could be our last build or you want to add something to
  this build", then "yes add all four, go" (boot files by update, larger slots, spare signing keys, settings older thin
  clients accept; the last two are separate parts of P222).
- **Why:** shim, grub and the menu sit outside the slots, so before this they never changed after a stick was written
  or a desktop installed. They will have to: Microsoft's 2011 UEFI CA, which signed the shim in use, expired in 2026 and
  new PCs may trust only its 2023 CA; Debian revokes grub versions after flaws (SBAT); and a menu change meant writing
  every stick again. And each 1.5 GiB slot already held about 1.4 GB (the system and the install bundle).
- **Decision:**
  - **The boot files are a set in each update:** `boot.tar` (Debian's signed `shimx64.efi`, `grubx64.efi` and
    `mmx64.efi`, the stick's menu, the desktop's menu with its `@DATA_UUID@`, the stick's and the desktop's small first
    menu file, a version and `SHA256SUMS`), named under "boot" in the signed list and kept in the slot the update
    writes, like `install.tar`. The settings server serves it.
  - **The menu is tried as a slot is:** the first menu file (the loader; `EFI/debian/grub.cfg` and `EFI/BOOT/grub.cfg`
    on a stick, our `\EFI\debian\grub.cfg` on a desktop, still starting with the installers' mark) reads the menu from
    `EFI/thinclient/boot/current/menu.cfg`. Once a version has started well, `thinclient-stick boot` (a timer seven
    minutes after a start, only from the good slot with no trial) writes its menu to `next/` and sets `boot_trial` and
    `boot_tries` (2). The loader counts the tries down and uses `next/`; the menu passes `tc_boot=next`; the good mark
    then makes `next/` the `current/` and the set before `prev/`. Two starts without the good mark drop the trial,
    `current/` is used again by itself, and the version is recorded in `boot_failed` and not tried again. No system
    update starts while boot files are tried, and boot files are not staged while a slot trial runs.
  - **shim, grub and MokManager only when this PC would start them:** no program older than the PC's SBAT level
    (`SbatLevelRT`); with Secure Boot on, the new shim's Authenticode hash not in the PC's `dbx` and its signature from a
    key in the PC's `db` (`sbverify`), grub and MokManager signed by the new shim's own Debian key (`.vendor_cert`).
    Else they stay as they are, the menu still moves on, and the journal says why. After the good mark they are
    swapped one by one (a new copy beside the old one, synced, renamed over it; shim last), the old ones kept in
    `prev/`. The image adds Debian's `sbsigntool` for `sbverify` (advisories checked 11 December 2026: none in OSV for
    Debian 13).
  - **A stick or desktop from before P222:** its menu is its `grub.cfg`; the first run moves it to `current/` (version
    `before-P222`) and writes the loader in its place, one small file at a time.
  - **P221's BIOS loader:** a set that carries `i386-pc/core.img` writes it into the stick's BIOS boot partition and
    grub's BIOS modules into `TC_EFI/boot/grub/i386-pc` at the same good mark (the hook in `thinclient-stick`).
  - **Slots of 2.5 GiB on new sticks** (`--slot-mb`, 2560 by default, 1024 to 3072); the build refuses an image over
    7300 MiB, so it fits an 8 GB stick.
- **Costs and limits:**
  - A stick has one first-stage file that firmware starts (`\EFI\BOOT\BOOTX64.EFI`): a new shim cannot be tried before
    it is put in. A shim that passed the checks and still does not start on a PC can only be put right by writing the
    stick again. On a desktop the firmware falls back to its next boot entry (Windows) and `install.cmd` repairs it.
  - Sticks already written keep 1.5 GiB slots; when an update no longer fits they say "the idle slot is too small" and
    are written again from a current image.
  - The settings server's configuration changes at the release (`boot.tar` is served).
- **Tried in the virtual PC** (11 December 2026, the test VM, OVMF with Secure Boot on and Microsoft's keys, an
  image with 2.5 GiB slots): the stick starts and reaches the kiosk. A stick in the layout before P222 had its menu
  moved to `current/` and the loader written; the new menu was staged, the next start came from it (`tc_boot=next`)
  and made it current, and the start after that came from the new current set. A broken menu was tried twice, the
  stick fell back by itself and logged "did not start on this PC: kept the boot files before them". **Defect found
  and fixed:** shim names its `.vendor_cert` section through the COFF string table; the first version read no Debian
  key and so kept every new grub (valid or not). **Run again with the fix** (12 December 2026, image 8d2676d): the
  update changed grub to another Debian-signed build (2.12-9, SBAT grub 5) and the menu; the PC's own `db` and SBAT
  level accepted it, it was staged with the menu, made current at the good mark (the old grub kept in `prev/`), and
  the next start came from it with Secure Boot on. A changed grub was refused ("not signed by the new shim's key"),
  the menu went on alone, failed twice, fell back, and was not tried again.
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-stick` (`boot`, the move to current in `good`,
  `update`), `templates/stick-loader.cfg`, `templates/desktop-loader.cfg`, `templates/stick-grub.cfg` and
  `templates/desktop-grub.cfg` (`tc_boot=`), `build_stick.sh`, `stick_manifest.py`, `customize.sh`, `thinclient.py`
  (`sbsigntool`), the `thinclient-stick-boot` units; `integrations/headscale/settings-nginx.conf`; SOP
  `docs/sop/thin-client-image.md` (roll out), guide `docs/guides/thin-clients.md`, the module README, register
  THINCLIENT-12, `docs/open-source.json`; tests `tests/test_thinclient_boot_files.py`. AI-assisted by Claude Code.

### Thin client: UEFI PCs start systemd-boot instead of GRUB (P223, 12 December 2026)

- **Owner (12 December 2026):** offered, for the four high GRUB advisories open that month, accepting them for the
  release or replacing GRUB with Debian's signed systemd-boot on UEFI PCs together with a TPM seal (P224), the owner
  chose both now: "do this". Before: Debian's signed GRUB was the loader on every PC since the first image.
- **Decided:** shim starts Debian's signed systemd-boot (systemd-boot-efi-amd64-signed 257.13-1~deb13u1, put where shim
  looks for its second stage) on every UEFI PC; GRUB stays only for old BIOS PCs (P221), where there is no Secure Boot.
  One stick carries both. systemd-boot's menu is written by the thin client from the boot state it already keeps, and
  its own boot counting gives the trial and the fall-back. Sticks and desktops on GRUB move by an update, with GRUB
  kept as one more line until systemd-boot has started the PC once; a PC where systemd-boot does not start goes back
  to GRUB by itself and keeps it. A desktop's `TC_DATA` is FAT32 with the XBOOTLDR type (the Linux installer made ext4
  before; such a desktop keeps GRUB). The stick's hidden menu opens with Space instead of Shift.
- **Why:** systemd-boot reads only FAT and its own small files: no other file systems, fonts, themes or network, which
  is where the December 2026 GRUB flaws are. It is signed by Debian with the same key shim trusts, so Secure Boot stays
  on and nothing new needs Microsoft's signature.
- **Alternative on record:** GRUB on UEFI PCs, accepting its advisories until Debian's fix (the recommendation before
  the owner's choice); our own patched GRUB is impossible without our key on every PC.
- **What it does not cover:** systemd-boot itself failing to run after it is put in (the trial covers its menu and the
  kernel's start, not a systemd-boot that shim refuses); a signed but older GRUB put back on a stick by someone with it
  in hand (only SBAT revocation stops that); other systems on another disk are no longer in the menu (the PC's own
  boot menu still reaches them).
- **Where:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcsdboot.py`, `thinclient-stick` (`sd_*`), both
  GRUB menus (`tc_loader=`), `build_stick.sh`, `build_desktop.sh`, `stick_in_container.sh`, the Windows and Linux
  installers and uninstallers, `thinclient-install`; guide `docs/guides/thin-clients.md` ("UEFI PCs start
  systemd-boot"), SOP `docs/sop/thin-client-image.md`, register THINCLIENT-13, `docs/open-source.json`; tests
  `tests/test_thinclient_sdboot.py`. AI-assisted by Claude Code.

### Thin client: "Make a new stick" from a thin client (P226, 12 December 2026)

- **Owner (12 December 2026):** asked how to make new sticks if the downloaded image is lost. Offered (i) keeping each
  release's image for download (P225), (ii) copying an existing stick, (iii) a "Make a new stick" line on any thin
  client; the owner chose (iii): "go for it", and asked about (ii): "dont you want to stop ii from happening?" (taken up
  with P225). Before: a stick came only
  from the image a build makes.
- **Decided:** a line in the stick's hidden menu and in the office desktop's menu, never the default, starts the good
  slot's signed system in its own mode (`tc_mode=makestick`, with the install mode's target: no vault, network or
  private network). `thinclient-make-stick` writes a fresh stick of that version onto a second, removable disk, laid
  out as `build_stick.sh` makes one, from the slot's own files: the system and its signed list, `boot.tar`,
  `install.tar`. Nothing of the thin client's identity is copied; the new stick asks for its own approval code. The
  source is checked first (the image check, the boot set's and bundle's checksums, both against the signed list); the
  disk it started from, fixed, read-only, mounted and too small disks are refused, and a thin-client stick that was in
  when the screen started must be plugged in again; ERASE is typed; the new stick is read back. Each run is noted in
  `make-stick.log` on TC_DATA, which the support report sends. The boot set now carries the protective MBR's start
  code (`i386-pc/boot.img`), so the BIOS way is written from the version itself.
- **Why:** project sites have poor internet and a stick may be needed at once; every thin client already holds what a
  stick needs, checked by the same signed list. Writing a fresh layout rather than copying the disk keeps each stick's
  identity its own (a copy would make two devices with one identity).
- **Alternative on record:** a copy of a stick never started (safe, but nobody can tell a used stick from an unused
  one); downloading the image (P225, kept as well).
- **What it does not cover:** a thin client whose own system was changed by someone with the stick in hand writes
  that system too, but the new stick's image check then refuses it at its start unless its signed list was replaced
  as well (the same limit as the stick's start-time check, P221 and P224); an office desktop's slot has no install
  bundle, so its new stick's TC_INSTALL fills at the new stick's first update.
- **The restart afterwards (fixed 13 December 2026, single update):** P233's test found that `systemctl reboot` hangs
  once the stick the PC started from is taken out (systemd reads its restart units from the stick's system image).
  "Make a new stick" asks for that stick to be taken out and then used `systemctl reboot` too. Now, with that stick
  gone, the kernel restarts the PC (sync, read-only, restart through `/proc/sysrq-trigger`, as P233 does); with the
  medium still there (an office desktop, or the stick left in) systemd restarts it, and the kernel does if systemd
  refuses or has not restarted the PC within 90 seconds. Replaces: `systemctl reboot` alone. Install, Remove and a
  stopped "Erase this PC" (P233), which end with the same request to take the stick out, restart the same way.
  The screens of "Make a new stick" and "Erase this PC" now say what comes first at the new stick's or disk's first
  start: a Universal Client its enrolment page, then its approval code; an image built for one company its approval
  code (they said "approval code" for both; single update, 13 December 2026).
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-make-stick`, `thinclient-install`,
  `tcsdboot.py` (`tc-m0-makestick`), `templates/stick-grub.cfg`, `templates/desktop-grub.cfg`, `build_stick.sh`
  (`i386-pc/boot.img`), the units that stay off in install mode, `thinclient-support-report`; guide
  `docs/guides/thin-clients.md`, SOP `docs/sop/thin-client-image.md` ("Make a new stick"); tests
  `tests/test_thinclient_make_stick.py`. AI-assisted by Claude Code.

### Thin client: "Erase this PC and install the thin client only" (P233, 13 December 2026)

- **Owner (13 December 2026):** "yes build it and push this along with other updates waiting", for a line in the
  stick's hidden menu that erases an old PC's disk and installs the thin client only. Before: an old BIOS PC with an MBR
  disk (Windows 7) could only run from a stick left plugged in (P221: "the stick does not install onto MBR disks"), and
  "Install on this PC" never repartitions, so a PC whose disk is full or MBR could not have the thin client on its own
  disk.
- **Decided:** a fourth tool line in the stick's hidden menu, never the default (`tc_mode=erase`; systemd-boot
  `tc-m3-erase`, first of the tool lines, and GRUB's menu in the same order). `thinclient-erase-install`:
  - lists the PC's internal disks only (never the disk it started from, never a removable or USB disk), each with its
    model, size, serial, partition table, partitions (label, file system, size) and the systems found by a read-only
    look (Windows, a Linux by its `os-release` name, BitLocker, the thin client); refuses read-only, mounted, held,
    4K-sector and too-small disks with the reason on the screen;
  - asks for the disk, quick erase (the default) or full erase, and `ERASE` typed exactly; anything else changes
    nothing;
  - quick erase: `wipefs` on every partition and the disk, the first and last MiB zeroed, a discard where supported, a
    new partition table; full erase: the disk's own secure discard where it has one, else zeros over every block with
    the progress and an estimate;
  - writes a fresh, unapproved thin client with "Make a new stick"'s writer (P226): the stick's own layout (GPT, TC_EFI,
    TC_A, TC_B, TC_DATA, TC_VAULT, TC_INSTALL, TC_BIOS and the start code), the source checks, the release-stick marks
    and the read-back; nothing of the stick's identity or saved state;
  - on a UEFI start adds a firmware boot entry for the disk (`\EFI\BOOT\BOOTX64.EFI`, shim), first in the boot order,
    and removes the entries of the erased partitions; asks for the stick to be taken out before the restart;
  - notes each run in the stick's `make-stick.log` (sent by its support report);
  - restarts the PC through the kernel once the stick is out (`/proc/sysrq-trigger`), since `systemctl reboot` reads
    units from the stick's system image and failed with input/output errors on a virtual PC.
  The start-up image carries the drivers of a PC's own disk (`ata_piix`, `ata_generic`, common IDE/SATA controllers,
  eMMC, virtio; `STICK_MODULES`): an old PC's disk in IDE mode was not found by live-boot without them.
  `thinclient-stick install` adds TC_INSTALL only to a removable or USB disk (`fixed_disk`), so nothing at a start
  rewrites an installed disk's first sector or GPT (the P221 fix's rule, #347).
- **Why the stick's whole layout, TC_INSTALL included:** the disk is then a stick in every respect the thin client
  looks at, so the update with two slots and fall-back, the resumed download (P225), the boot files (P222),
  systemd-boot on UEFI and GRUB on BIOS (P223, P221) and the seal (P224) run unchanged and were not rewritten for a
  second layout; and the TC_INSTALL refresh never needs to add a partition on such a disk. Cost: about 1 GB of the
  disk holds an install bundle nobody runs from it. **Why reuse P226's writer:** one writer, already read back and
  tested; a second one would drift.
- **Why ask for the stick out:** the thin client finds its partitions by name, which the disk and the stick share; with
  both in, a start may mix them. **Honest limit:** a stick started on a PC set up this way may take the PC's disk's
  system for its own (as two sticks in one PC may); the screen then says so and does not offer that disk, so such a PC
  is wiped with another tool before it is set up again. Making the thin client find its partitions on the disk it
  started from (rather than by name) would remove this and the two-stick case; it touches every helper and the start-up
  image, and is a later item if the case comes up.
- **Alternatives:** "Install on this PC" growing an MBR-to-GPT conversion or a shrink (risky on a disk that holds a
  system, and it keeps a system nobody uses); a copy of the stick onto the disk with `dd` (carries the stick's identity
  and saved state, a second device with one identity); leaving old PCs on a stick (works, but a stick can be pulled or
  lost).
- **Accepted, as before (P221):** BIOS PCs start without Secure Boot; a PC with a TPM 1.2 or none locks its saved state
  with its hardware IDs, which is weaker than a TPM 2.0 seal (SOP note). The installed disk's own serial is not one of
  those IDs.
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-erase-install`, `thinclient-install`
  (`tc_mode=erase`), `thinclient-stick` (`fixed_disk`), `tcsdboot.py` (`tc-m3-erase`), `templates/stick-grub.cfg`,
  `thinclient.py` (`STICK_MODULES`), `rootfs/etc/initramfs-tools/conf.d/thinclient`, the
  units that stay off in the tool modes, `customize.sh`; guide `docs/guides/thin-clients.md`, SOP
  `docs/sop/thin-client-erase-and-install.md`, the module README; tests `tests/test_thinclient_erase.py`. AI-assisted
  by Claude Code.

### The Web app on thin clients, the Desk's side (P219, 10 December 2026)

- **Why (owner):** thin clients need a few government sites beside the Desk. "Web" app on the Desk bar, like Mail and
  Drive, opening a separate sandboxed browser window with tiles of the allowed sites, no address bar, no tabs, staying
  open beside the Desk; files from Drive usable on the sites; downloads saved to the person's Drive; "at the logoff,
  let the user get a notice saying his files in memory need to be stored"; "go, save straight away".
- **Decision (owner: "go", 10 December 2026):** the thin client builds the window, its helper (`127.0.0.1:8768`) and
  the switching; the Desk builds, against the agreed calls:
  - a **Web** button at the end of the bar, only in a browser the thin client marked (`?thinclient=1`), only for people
    Desk App Access allows (new application `Web`), and only while the helper answers (**replaced in part
    12 December 2026** by P231: the button itself shows the web window below the Desk bar, and opens the menu when
    pressed again; the menu item "open the web window" is gone). Its menu: open the web window,
    one row per site, "Add a file from Drive…", and whether downloads wait to be saved;
  - **"Add a file from Drive"**: a Desk dialog lists the person's spaces and folders and copies one file (at most
    `handover_max_mb`) into the web browser's handover folder;
  - **downloads saved straight away** into Drive, Personal, folder Downloads (never overwriting), on a timer
    (`downloads_check_seconds`) and again each time the Desk comes to the front, because a browser slows the timers of a
    page behind another window; a failed save stays unsaved and is tried again, waiting longer each time;
  - **at sign-out, before anything else,** one more try to save what waits (at most 15 seconds), then the downloads
    still not saved: "Save to my Drive → Downloads" (preselected),
    "Delete them" (asked twice), "Stay signed in" (also Escape); then the web session ends as the sign-out goes ahead,
    and also when the session ends elsewhere;
  - every call to the helper carries the start's token (`X-Thinclient-Web-Token`, from `window.thinclientWebToken`
    when the thin client set it) and no cookies.
- **Choices made in building it:**
  - **Drive through the Drive page, not a server method.** The server holds no person's Drive sign-in; the only server
    credential (the photo store's account) cannot and must not reach personal spaces. The Drive page in the Desk
    already acts with the person's own sign-in (P190's `save-download`), so it lists and reads files too. No new
    server call reaches Drive; the permission check is Drive's own, for that person.
  - **The mark is also a cookie.** Every sign-out sends `Clear-Site-Data: "storage"`, which empties localStorage, so
    the agreed `localStorage['thinclient']` alone would be gone at the next sign-in from the website; the cookie
    `cloud_thinclient` keeps it. The mark is kept through the sign-in redirect, and `?thinclient=0` removes it.
  - **A menu under the button** rather than opening the window at once: the sites and "Add a file from Drive" need a
    place, and the person's menu already works this way.
  - **No idle sign-out:** the Desk has none, and downloads are saved as they come.
- **Settings** (Desk Web Settings, System Manager): `downloads_check_seconds` 4 (2 to 60); `handover_max_mb` 100
  (1 to 100, the thin client's own limit). Defaults: P190 looks every 4 seconds; 100 MB is what the thin client takes.
- **Where:** guide `docs/guides/thin-client-web.md` (no manual step: the admin's choices are settings), the Desk guide
  `docs/guides/desk-portal.md`; `erpnext_drive_integrations/www/place_holder.html` and `.py`,
  `erpnext_drive_integrations/portal/web_app.py`, `cloud_integrations/doctype/desk_web_settings/`,
  `desk_app_access_rule.json`, `portal/app_access.py`, `integrations/drive/workspace.js`; register DRIVE-7d; tests
  `tests/test_desk_web_app.py`. AI-assisted by Claude Code.

### Copied sticks: weak PCs keep no vault, and one node on two machines is an alert (P227, 12 December 2026)

- **Correction:** we said on 12 December that on a PC without a TPM 2.0 a copied stick "could even join as the
  original". It cannot on another PC: the vault's key is made from the PC's own hardware IDs (7 December 2026), so in
  another PC it does not open and the copy waits for an administrator's approval like a new stick. A copy joins as the
  original only where someone read that PC's IDs and fakes them, and on a weak PC that is easy.
- **Decision (owner, 12 December 2026: "go, narrow P227 to a and b"):**
  - **(a)** the production control server alerts the administrator, through the one alert inbox, when one node is
    connected from two machines at once. Headscale v0.29.8 keeps both connections and shows "connected (2
    connections)" on its own debug page; a job reads it every minute and alerts after `HEADSCALE_DUPLICATE_MINUTES`
    (5, 2 to 60) so a reconnecting PC is not caught. It names the node and changes nothing; the administrator removes
    it (SOP).
  - **(b)** a weak PC (fewer than two IDs that tell it from another of its model; the CPU's identifier no longer
    counts) keeps no vault: approval at every start, logged in the support report. Replaces "a weak PC still binds,
    flagged `-weak`" (7 December 2026).
- **Set aside:** the settings server refusing requests whose hardware fingerprint differs from the one recorded at
  approval (the design first proposed). The settings and updates are public signed files on the internet route and
  reports arrive through the sign-in gate's pass-through, so the server cannot tell which node asks; and a fingerprint
  header can be faked exactly as the vault key can. It would only repeat the vault's protection.
- **Limit:** with the original switched off, a perfect copy cannot be told apart by any network check. On PCs with a
  TPM 2.0 the seal (P224) stops it; on PCs without one, (b) means a weak PC has nothing to copy, and the vault of a
  normal PC opens only with its own IDs.
- **Where:** `integrations/headscale/duplicate_nodes.py`, `systemd/headscale-duplicate-nodes.*`;
  `integrations/thinclient/rootfs/usr/local/sbin/thinclient-tailnet` (`DISTINCT_IDS`, `weak_ids`,
  `no_vault_on_weak_pc`), `thinclient-support-report`; `qemu_stick_test.sh --pc-ids`; guide
  `docs/guides/thin-clients.md`, SOP `docs/sop/thin-client-image.md`, register HEADSCALE-2; tests
  `tests/test_headscale_duplicates.py`, `tests/test_thinclient_tailnet.py`. AI-assisted by Claude Code.

### The Desk calls the thin client's download helper only on thin clients (P190, 11 December 2026)

- **Why:** the Desk's P190 block asked `127.0.0.1:8765` for downloads on every computer. On an office PC there is no
  helper, and Chrome's local network protection asks the person whether the site may reach devices on their local
  network: a confusing question with no right answer for them.
- **Decision (owner, 11 December 2026):** the call is made only in a browser the thin client marked (`?thinclient=1`,
  P219's mark, kept in `localStorage['thinclient']` and the cookie `cloud_thinclient`). Replaces "the helper does not
  answer on other computers and nothing runs" (P190, 5 December 2026).
- **Depends on** P219's mark (the Desk's side, pull request "P219: Web app on thin clients, the Desk's side"); released
  with it.
- **Where:** `erpnext_drive_integrations/www/place_holder.html` (block "P190"), guide `docs/guides/desk-portal.md`;
  test `tests/test_desk_web_app.py` (`DownloadHelperOnlyOnThinClients`). AI-assisted by Claude Code.

### The phone app's release key is the owner's (P228, 12 December 2026)

- **Why:** Android installs an update only when it is signed with the same key as the installed app, so whoever holds
  the key decides who can update the app on every phone. A key held by a developer means the app cannot be updated
  without them, and a lost key means every phone reinstalls. Signing does not change who owns the code (that is the
  licence and the agreement between the owner and the developer); it decides who controls the installed app.
- **Decision (owner, 12 December 2026: "yes, lets keep it organized in one place"; "go, set up app signing"):**
  - The release key is the owner's: RSA 4096, 30 years, made once on the owner's computer and kept only in the
    owner's password manager, with one offline backup. It never reaches a developer's computer, a build machine, a
    server or GitHub.
  - **Release builds come from the private repository's automatic build**, from a commit on the public `main`, with
    the production values from that repository's secret; never from a person's computer. Developers' computers make
    test builds only.
  - **The owner signs on their own computer** with `tools/sign_app_release.sh`: it checks the build's SHA-256 and that
    its commit is on `main`, takes the key from the password manager for that run only (a private temporary folder,
    deleted on every exit; the password goes to `apksigner` through the environment, never on the command line or
    the screen), signs (APK signature scheme v3 for Android 9 and later, the app's minimum) and checks the result has exactly
    one signer.
  - The key's SHA-256 fingerprint (public) goes into the app link (`assetlinks.json`), production's attestation
    setting and the app's `checkSignedApk`.
- **Replaces** "The release key: the colleague's side signs the app" (1 December 2026). The first recommendation on
  12 December, that the developer signs on their own machine and we check the signature, was corrected the same day
  for the reason above.
- **Consequence:** test builds on phones today are signed with the developer's key; the first release cannot update
  them, so each phone removes the test app and installs the release once.
- **Alternatives:** the developer keeps the key (set aside: control of the app with one person outside); Google Play
  App Signing (Google holds the app signing key, we hold an upload key; not chosen: the app is given out from our own
  server, not the Play Store, P143); a signing service in CI with the key as a GitHub secret (set aside: the key would
  sit on a platform and in every runner that builds).
- **Where:** SOP [app signing](sop/app-signing.md), [app release](sop/app-release.md); guide
  [the phone app](guides/phone-app.md); `tools/sign_app_release.sh`, `tests/test_sign_app_release.py`; the private
  repository's workflow "App release build (P228)". AI-assisted by Claude Code.

### Thin client: downloads that continue after a break, and every release's stick image kept (P225, 12 December 2026)

- **Owner (12 December 2026):** asked how to get a stick image again after losing the local copy; on the
  recommendation to keep each release's stick image on the production update server and in the TrueNAS backups:
  "project sites has flaky internet. make the download resumable".
- **Decision:**
  - **Updates continue after a break.** `thinclient-stick update` keeps what arrived in the idle slot (`<name>.part`,
    with `.download.json` naming the version and the signed checksums), asks the server for the rest with an HTTP
    range, and renames a file only once its signed size and SHA-256 match. A run tries five times in a row, then
    exits 5; the service restarts 15 minutes later (not after a refusal, 3, or a slot too small, 4). Partials stay in
    the idle slot rather than on TC_DATA: a stick's TC_DATA is far too small for a system image, and a desktop's
    slots already are folders on TC_DATA.
  - **The release's stick image is kept and downloadable.** The release step builds the stick image from the released
    version with its signed list, puts it on the settings server in `thinclient-sticks/<version>/` (`stick.img`,
    `stick.img.sha256`, `version.txt`), moves `latest` to it, and copies it to the protected backup bucket. The
    settings server serves `/thinclient/sticks/` with range support only on the private network (the public route
    does not send that path there).
- **Alternatives:** a download manager on the thin client (more to carry); keeping partials on TC_DATA (does not fit on
  a stick); a public download (a stick image is ours to hand out, not the internet's).
- **Limits:** the download address is the settings server's private-network address, so the administrator's computer
  must be on the private network; the stick image is about 6.7 GB. *Replaced in part by P239 (13 December 2026): the
  store serves the image compressed, `stick.img.xz` (about 1.5 GB), with `stick.img.xz.sha256` beside
  `stick.img.sha256` and `version.txt`; see that entry.*
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-stick` (`download`, `update`),
  `rootfs/etc/systemd/system/thinclient-stick-update.service`, `integrations/headscale/settings-nginx.conf`,
  `settings.compose.yml`; tests `tests/test_thinclient_stick.py` (`Resume`); guide `docs/guides/thin-clients.md`, SOP
  `docs/sop/thin-client-image.md` (3.1 and "Download a stick image"). AI-assisted by Claude Code.

### Thin client: delta updates, only the changed pieces of the system are fetched (P240, 13 December 2026)

- **Owner (13 December 2026):** "yes", to "Should I build delta updates as a new item, with full downloads kept as the
  fall-back?" Before: every update fetched the whole system again (`filesystem.squashfs` 646 MB, zstd level 19, 1 MiB
  blocks, plus the 40 MB start-up image, the 12 MB kernel and the two bundles), even when little had changed; the
  13 December update changed mostly Chromium, and at the 512 kbit/s limit a PC took hours.
- **Decision:**
  - **The image is cut into pieces at its compressed blocks.** Squashfs compresses each block of each file on its own,
    so an unchanged file gives the same compressed bytes, only at another place. A piece starts where the compressor's
    frame marker starts (zstd `28 b5 2f fd`; xz `fd 37 7a 58 5a 00`; read from the superblock), at least 64 KiB and at
    most 4 MiB long. This is content-defined chunking with the block start as the cut point; Python's own search finds
    the markers, so the thin client needs no new program (`lib/thinclient/tcchunks.py`, about 10 s for the whole
    image on the test VM, most of it the SHA-256).
  - **The release publishes the index, not a chunk store.** `stick_manifest.py` writes
    `<version>/filesystem.squashfs.chunks` (one line per piece: length and SHA-256; the whole image's size and SHA-256
    in the header) and names it in the signed list under `chunks` (name, size, SHA-256; no `version` key, because the
    start-up check reads the list's last `version`). A thin client fetches the missing pieces as byte ranges of the full
    image that is published anyway, so the server holds nothing twice, the full-file paths stay for older thin
    clients, and nginx's immutable caching of the version folder covers the ranges.
  - **The update.** `thinclient-stick update` cuts the running slot's image the same way, writes the new image in order
    (pieces it has copied from the running image, the others fetched, each checked against its SHA-256 before it is
    written, neighbouring missing pieces in one range), and checks the whole image against the signed SHA-256 before
    it is used, as for a full download. The kernel, the start-up image and the bundles are copied from the running
    slot when their SHA-256 matches the list. What is written is always a checked start of the new image, so a break
    is continued at the next try (the start is re-checked piece by piece and cut back to the last good one), and a
    fall-back continues from there too. Same rate limit (`update_max_kbps`) and timeouts as before.
  - **Full download as the fall-back.** No index in the list, an index entry or index that does not match, the
    running image unreadable, a piece that arrives changed, a server without byte ranges, or an assembled image that
    does not match: the full download takes over from the checked start already written. A line that breaks off is
    not a reason to fall back; the delta way continues at the next try.
  - **Bytes for the support report.** The slot keeps `update-fetched.json` (version, full size, bytes fetched, bytes
    copied from the running slot, and per file `kept`, `delta`, `delta, then full` or `full`); `thinclient-stick status`,
    which the support report includes, prints "this slot's update: fetched N MB of M MB".
- **Measured** (test VM, 13 December 2026, `tcchunks.py measure`, the real production images):

  | Update | Image fetched | Pieces kept | Ranges |
  |---|---|---|---|
  | 20261212-a6cc331 to 20261213-88445c3 (Chromium 156.0.8078.129 to .149, `libzxing3` and `zxing-cpp-tools` added, our changes) | 134 MB of 646 MB (20.7%) | 1312 of 1668 | 16 |
  | 20261210-9fc05e7 to 20261212-a6cc331 | 40 MB of 645 MB (6.2%) | 1573 of 1662 | 30 |
  | 20261212-92a5eca to 20261212-a6cc331 (two builds of nearly the same code) | 1 MB of 645 MB (0.1%) | 1653 of 1662 | 2 |

  For the 13 December update: the kernel was unchanged (copied), the start-up image (40 MB) and the bundles (7 MB)
  changed, so about 180 MB instead of 704 MB. The same two images packed with `-no-fragments` (option c below):
  132 MB of 667 MB, so a fragment-free layout saves 1.4 MB per update and costs 21 MB (3.2%) on every full download
  and stick; the layout stays as it is.
- **Tried in the virtual PC** (test VM, 13 December 2026, TEST-profile images built from this branch, the second with
  one package more, `fonts-noto-color-emoji`): the update fetched 59 MB of 715 MB (image 11.9 MB of 657 MB in 5
  ranges; start-up image 40 MB and bundles 6.6 MB in full; kernel copied) and came up `verified` and good on UEFI with
  a TPM (systemd-boot) and on BIOS (grub). A piece changed in a signed index fell back to the full download and
  finished; connections cut for 45 s during the piece fetch were continued the delta way. The start-up image differed
  between two builds of the same commit, so it is fetched whole at every update for now (replaced 14 December 2026, see
  the next point).
- **The start-up image is the same for the same packages** (14 December 2026, the update round with P239, branch
  `test/update-20261214`): mkinitramfs sets every file time newer than `SOURCE_DATE_EPOCH` to it, and the build's
  epoch is the commit time (the build time when the source has no git history), so `initrd.img` changed at every
  release even when nothing in it did, and every update fetched its 40 MB. On the test VM, the published 88445c3
  system made its start-up image twice with the same epoch (the same bytes) and once with another (other bytes).
  `customize.sh` now makes it with the kernel package's own file time, which changes only with the kernel; the start-up
  image still changes when a file in it changes. Two TEST builds of the branch head made 25 minutes apart (the second
  with `fonts-noto-color-emoji` more) now have the same `initrd.img` and `vmlinuz`; the image differs by 11.9 MB of
  657 MB in 5 ranges, and only the two bundles (6.6 MB) change in full.
  In the virtual PC (test VM, 14 December 2026) the update between them fetched 19 MB of 715 MB instead of 59 MB
  (`vmlinuz` and `initrd.img` kept, the image the delta way, the bundles in full) and came up `verified` and good on
  UEFI with a TPM and on BIOS (Penryn).
- **The candidates** (checked 13 December 2026; "Choosing a tool"):

  | | (a1) casync | (a2) desync | (b) zsync | (c) a reproducible layout only | (d) our own index (chosen) |
  |---|---|---|---|---|---|
  | Already covered | no | no | no | partly: builds are already reproducible (0.1% between two builds above) | uses only Python's standard library, already in the image |
  | Licence | LGPL-2.1 | BSD-3-Clause | Artistic 2.0 beta4 | n/a | ours, AGPL-3.0-or-later |
  | Maintained | no: last release v2, 26 July 2017, last commit 22 September 2025; removed from Debian testing 30 December 2025 and back 30 August 2026 ([tracker](https://tracker.debian.org/pkg/casync)) | yes: v1.2.1, 7 December 2026, several contributors ([GitHub](https://github.com/folbricht/desync)) | no: upstream 0.6.2 from 2010 in trixie; 0.8.0 newer upstream, not packaged ([tracker](https://tracker.debian.org/pkg/zsync)) | n/a | ours |
  | In Debian 13 | 2+20201210-2 | no (1.1.5 in testing and unstable only, [tracker](https://tracker.debian.org/pkg/desync)) | 0.6.2-8 | n/a | nothing to add |
  | Fits | a chunk store of many small files to serve and back up; its chunks are compressed again (no gain on squashfs) | a Go binary to carry and pin ourselves; chunk store as casync | a `.zsync` file and ranges of the full file, like ours; rolling checksums over the whole image on the thin client | not enough alone: something still has to find the unchanged blocks | the index beside the full file, ranges of the full file |

  Not checked: casync's and desync's own numbers on our images (their buzhash chunking would find the same unchanged
  blocks; the difference is what they add to carry, not what they save).
- **Alternative on record:** desync (BSD-3-Clause, maintained), if our own index ever falls short; it would bring a
  chunk store and a binary we would have to pin and copy ourselves until it reaches a Debian stable release.
- **Limits:** the start-up image (40 MB, one zstd stream) is fetched whole when it changed; a gzip, lzo or lz4 image
  gets no index (full downloads, as before); the delta way reads the running image once (about 650 MB from the stick)
  before it fetches anything.
- **Where:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcchunks.py`, `stick_manifest.py`,
  `rootfs/usr/local/sbin/thinclient-stick` (`fetch_file`, `delta_download`, `fetch_pieces`, `copy_unchanged`,
  `fetched_line`), `integrations/headscale/settings-nginx.conf`; tests `tests/test_thinclient_delta.py`; guide
  `docs/guides/thin-clients.md`, SOP `docs/sop/thin-client-image.md` (3.1). AI-assisted by Claude Code.

### Thin client: the Web window opens below the Desk bar (P231, 12 December 2026)

- **Why (owner, 12 December 2026):** "the browser should be opened as any other app below the desk bar without needing
  close or back buttons", then "yes, do it / give all the changes in a single update".
- **Decision:**
  - one sway workspace. The Desk's window fills it; the Web browser's window floats above it at x 0, y the Desk bar's
    height, the screen's width and the rest of its height, with no bar or buttons of its own. The Web swaybar
    ("← Desk", "Close") and `thinclient-web-bar` are removed;
  - "Web" on the Desk bar shows the Web window and marks Web as the app in front; any other app or Home hides it in
    sway's scratchpad with its pages kept; "Web" shows it again as it was. Pressed while the Web window is in front,
    "Web" opens its menu (the sites, "Add a file from Drive"); the menu item "Open the web browser" is gone (design:
    the menu needs a place, and the button already shows the window);
  - the Desk measures its bar (CSS pixels times `devicePixelRatio`, rounded up, so the display scale is included) and
    sends it with every "Web": `POST /web/show {"top"}`, a whole number from 24 to 400 screen pixels, refused
    otherwise; tcwindow divides it by sway's output scale and uses 44 until the Desk reports (design, as the work item
    asks: the bar as rendered, never a fixed number);
  - the Web window is hidden (`POST /web/hide`) while a Desk menu or dialog is open, which it would otherwise cover,
    and shown again when it closes;
  - a Web session ends at sign-out, idle or when the Web browser ends by itself (its last window closed); there is no
    Close; downloads are saved to Drive first, as before. The root service's `close` call is removed;
  - **the Desk as an app window when there are sites:** sway never draws a floating window over a full-screen one (and
    ignores a move onto such a workspace), and a kiosk window out of full screen shows Chromium's tabs, address bar
    and window buttons (both seen in the virtual PC, 12 December 2026). An app window (`--app`) out of full screen
    shows none of them. So with `web.sites` the settings write `/etc/thinclient/desk-window` = `app`, the kiosk
    launcher adds `--app` to the unchanged kiosk flags, and the watch keeps the Desk's window (the kiosk user's first)
    out of full screen. A link the Desk opens in a new window then opens a normal browser window: the watch makes any
    other kiosk window full screen, so it shows no browser bars, as a new tab of the full-screen kiosk did. The kiosk
    extension's Ctrl+N rule now keeps a normal window only when it is the only window of any type. Without sites the
    kiosk is unchanged (one full-screen kiosk window). Alternatives tried and set aside: the Desk out of full screen
    with its bars pushed above the screen (sway refuses negative gaps; a floating Desk would be raised over the Web
    window at every click); the Desk resized to its bar while the Web window shows (the Desk's apps would be resized
    and lose their scroll positions).
- **Unchanged:** the sandbox, the Web browser's security-context socket (no screenshots, no fake input), the firewall,
  the allowed sites, the Web extension's one-window rules, downloads and the handover folder, idle, the wipe.
- **Replaces:** the two-workspace design of "Thin client: sway replaces cage; the Web app's workspaces, bar and security
  context (P219, 11 December 2026)" and, on the Desk, the menu item "Open the web browser" of "The Web app on thin
  clients, the Desk's side (P219, 10 December 2026)".
- **Where:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcwindow.py`, `tcsettings.py`
  (`desk-window`), `rootfs/usr/local/sbin/thinclient-web-ctl`, `thinclient-web-helper`,
  `rootfs/usr/share/thinclient/sway/config`, `consent-extension/background.js`, `templates/thinclient-browser.template`,
  `customize.sh`; `erpnext_drive_integrations/www/place_holder.html`; tests `test_thinclient_sway.py`,
  `test_thinclient_web.py`, `test_desk_web_app.py`; guides `docs/guides/thin-clients.md` (section 7),
  `thin-client-web.md`, `desk-portal.md`; the module README; register THINCLIENT-10. AI-assisted by Claude Code.

### Thin client: the Universal Client, one image for every company, enrolled at first start (P235, 13 December 2026)

- **Decided (owner, 13 December 2026):** one thin-client image for every company, built now as part of the single
  update ("not after. along with it"; "1 and 2 ok"), named **Universal Client** ("no, lets call it Universal Client").
  The image carries no company. At its first start a PC asks for its company's server address and an enrolment code
  (or reads a QR code); the system and its updates are signed by us, the same for every company; the settings by the
  company's own key, learned at enrolment; branding is neutral until enrolment; a PC belongs to one company (moving
  means erasing it, P233); existing sticks move over by update without being asked.
- **The trust design (built here):**
  - **The code proves the key, the key proves the bundle.** The enrolment code is the fingerprint of the company's
    settings keyring (the key in use and its P222 spare): `SHA-256("universal-client enrolment v1\n" + keyring)`,
    its first 115 bits as 23 Crockford base32 characters, and one check character (odd weights, so any single wrong
    character is caught before anything is fetched); 24 characters, shown as six groups of four. The company's bundle
    (`enrol.json`: settings address, keyring, private-network server, update address, name, logo's SHA-256) is signed
    with that key. A PC accepts it only when its keyring has the code's fingerprint and gpgv accepts its signature with
    that keyring. A wrong server, a server that is not the company's, a tampered bundle and another company's bundle
    are refused; nothing in the bundle is trusted on its own. 115 bits keep a second keyring with the same fingerprint
    out of reach; fewer characters would be quicker to type but weaker.
  - **The code is not a secret**: it names the key to trust; joining still needs an administrator's approval.
  - **Kept as the rest of the saved state:** in the vault (TPM seal, P224; hardware fingerprint without a TPM), checked
    again at every start; on a stick made before the vault, on TC_DATA; on a weak PC (P227), in memory only, so it
    enrols again at every start, as it is approved at every start. To read it before the settings, the vault now
    opens at the very start (`thinclient-enrol.service`, before the settings and the kiosk), through
    thinclient-tailnet's own step, so its rules (seal, weak PC, a trial giving way) stay in one place. The kiosk waits
    for the vault as it waits for the settings.
  - **The trust split:** the system and updates against our keys in the image; the settings against the company's key
    from the enrolment (`/etc/thinclient/settings-keyring.gpg`, written at start, in memory). The bundle's
    private-network server and update address stand in only while the signed settings leave them empty.
  - **Migration:** the new version's first start reads the other slot (the company-built system it updated from), and
    takes its settings address, key and built-in logo only when that slot passes `tc-verify-slot` (`verified`, our
    signed list). The old system is not changed. "Written by the update from what it already trusts": the old system's
    own update code cannot write it, so the new system reads what the old one trusted.
  - **Alternatives set aside:** a code that names only the server (whoever answers there would choose the key); our
    signature on every company's bundle (every enrolment would wait for us, and the company's settings key already
    exists); a short PIN checked by the server (it proves nothing about the bundle to the PC); the bundle kept on
    TC_DATA without the vault (anyone who can write the stick could swap the company's key).
- **Where the company's side lives (recommendation, built):** in the signing tool the company already runs
  (`sign_settings.py`), not the ERP admin panel. It holds the company's key and profile, publishes beside the
  settings, and needs no new server or screen. It writes and signs the bundle, checks the signature with the keyring,
  prints the code and writes the sheet (`enrolment.txt`, `enrol-qr.svg`). The settings server serves `enrol.json` and
  its signature on the route the settings already have (no proxy change). An ERP admin page that shows the code and the
  QR code can follow (P234 brings an ERP approval path), reading the published bundle.
- **The image:** the profile's `universal: true` refuses every company value (Desk, hosts, printers, settings address
  and key, private network, update address, logo), writes the settings' own defaults so the browser is locked down
  before enrolment, names the boot entry "Universal Client", and marks `build.json` (`universal`). An image built for
  one company (`universal: false`) stays possible and never enrols.
- **Choosing a tool, the QR reader and writer:** zxing-cpp (Debian 13's `zxing-cpp-tools` 2.3.0; upstream
  `zxing-cpp/zxing-cpp`) is the default, ZBar the alternative. Checked 13 December 2026:

  | | Already covered? | Licence (file read) | Commercial use | Single sign-on | Maintained | Platform | Advisories (OSV, Debian 13) | Fits | Size |
  |:--|:--|:--|:--|:--|:--|:--|:--|:--|:--|
  | **zxing-cpp** (chosen) | no | Apache-2.0 | yes, notice kept | n/a (a library) | releases v3.2.0, v3.2.1, v3.2.2 (24 Nov to 10 Dec 2026); 4+ contributors | C++, in Debian 13 | none | reads a frame file (`ZXingReader`) and writes the sheet's QR code (`ZXingWriter`): one tool for both ends | 1.6 MB, no new libraries |
  | ZBar | no | LGPL-2.1 | yes | n/a | 0.23.95 (11 Oct 2026); one main maintainer | C, in Debian 13 | 5 Debian entries (CVE-2023-40889, -40890 and three of 2026) | reads the camera itself, but `zbar-tools` pulls in ImageMagick | small library, ImageMagick large |

  The camera itself is Chromium's (`getUserMedia` on the enrolment page, allowed by policy for that page only), so no
  video code is added. Not checked: zxing-cpp on real USB cameras and real sheets (tried with a generated QR code in the
  virtual PC). `qrencode` and `segno` (writers only) were looked at and not taken: no release in the last three months.
- **Known limits:** a weak PC enrols at every start; ~~a slot not verified (a stick written before P221 that never
  fetched its list) does not migrate and asks to enrol once~~ (replaced 14 December 2026: "Universal Client: migration
  from a system without a signed list", below); the boot menu says "Universal Client", not the company's
  name; the QR camera path is untested on real cameras.
- **The enrolment page's port (single update, 13 December 2026):** 127.0.0.1:8769, its own. It was first on 8768,
  the Web app helper's port (P219), which always runs: the two raced for the port, and allowing the page's origin
  (and the camera) in the kiosk also opened the helper's whole origin, which P236 keeps to `/choose`. Found when P235
  and P236 were merged; replaces 8768.
- **Where:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcenrol.py`, `rootfs/usr/local/sbin/thinclient-enrol`,
  `thinclient-enrol.service`, `thinclient-enrol-page.service`, `thinclient-settings`, `thinclient-wifi`,
  `tcsettings.py` (the enrolment page and the camera in the kiosk policy), `pages/start.html`, `thinclient.py`
  (`universal`), `customize.sh`, `sign_settings.py`; `integrations/headscale/settings-nginx.conf`; tests
  `tests/test_thinclient_enrol.py`; guide `docs/guides/thin-clients.md` (section 8); SOP
  `docs/sop/thin-client-enrolment.md`; the module README ("The Universal Client"), `branding/README.md`. AI-assisted by
  Claude Code.

### Thin clients: Work and Personal, who may use Personal and when, and the session log (P236, 13 December 2026)

- **Why (owner, 13 December 2026):** a personal profile on the thin client, "a full, sealed, ephemeral Chromium" next
  to the Work kiosk, built now in the single update; then "admin should be able to know whos on private profile. a log
  should be kept how lona a user spent on private and work profiles"; then the final design of who and when, "ya go" (13 December 2026).
- **Decision:**
  - **The start screen** shows Work and Personal only when the ERP says Personal is offered at this thin client now;
    otherwise it goes straight to the Desk, as before. Work is unchanged.
  - **Who and when (final design, owner, 13 December 2026, "ya go"):**
    - a role, **Personal profile on thin clients**, that everyone has by default: given to each new user as they are
      created, and once to every existing user at the first migrate (a flag in the settings keeps a later migrate from
      giving it back to someone the admin took it from). The admin removes it from a person to keep them out;
    - a per-site switch, on by default (a site with a weak connection is switched off);
    - restricted hours per company or site, several windows and days, none by default; a site with its own rows follows
      only those, else its company's; the thin client's local time from its settings; overnight allowed. During them
      Personal is not offered, except:
    - short sessions during restricted hours: on, 5 minutes (1 to 30), at most 3 a day per person (1 to 20), at least
      30 minutes between them (0 to 240); a one-minute warning, then wiped, end reason `short-session` ("short session
      ended");
    - a normal session when restricted hours begin: a five-minute warning, then wiped at their start, end reason
      `restricted-hours`. Design: the warning comes before they begin so Personal never runs inside them; hours added
      while a session runs give it five minutes from then (stored once, so beats do not push it later);
    - every value an admin setting (Thin Client Profile Settings) with its default in one place (`rules.py`), checked on
      save with refusal codes, every change in Frappe's version history. Idle minutes (10, 2 to 60), extension allow
      and block lists (empty: every Web Store extension), retention (90 days, 30 to 365) and log readers there too.
    - **Replaced the same day:** the first version of this entry's rules (a company switch off by default, per-person and
      per-role allow rules, a general time window and the end reason `time-window`), built on the branch but never
      deployed.
  - **The ERP decides, the thin client carries out:** the role, sites and hours can only be decided where the people
    are; the thin client's signed settings carry only machine values (`personal.*`: memory, the session's memory folder,
    ports, extra extension sources).
  - **A company sign-in first, only to record who and when:** the Desk, signed in, gets a ticket the ERP signs
    (HMAC-SHA256, a key derived from the site's encryption key) for the session id the thin client made, and hands it
    over; the thin client sends start, beat (every five minutes) and end with that ticket. For Personal the Desk then
    signs itself out, and the personal browser runs as another Linux user (`tcpersonal`) with an empty profile: no
    cookies or tokens of the sign-in reach it.
  - **Sealed:** its own nftables table: DNS goes to a local filter; only `personal.ports` (80, 443) to the internet;
    never this machine, RFC 1918, link-local, CGNAT and the tailnet range, nor the company's own addresses (the Desk,
    sign-in, settings, updates, private network's hosts, resolved at the start). The company's names are also refused
    by the DNS filter and in Chromium's `URLBlocklist`. `DnsOverHttpsMode` off so the filter cannot be bypassed. The
    Web browser's (P219) rule was reused as the model, with its own table, since the two must never share a uid.
  - **Ephemeral:** a tmpfs per session for the profile, extensions, cache and downloads; wiped (processes killed,
    unmounted, removed) at End Personal or its last window closed, idle, restricted hours beginning, a short session's
    end, the site switched off or the role taken away (next beat), every kiosk restart and shutdown.
  - **The block list as a DNS filter, not `URLBlocklist`:** Chromium's `URLBlocklist` is limited to 1000 entries;
    the list has about 150,000 names, and a filter by suffix covers subdomains. Chosen source (tool rules):

    | Candidate | Licence | Maintained | Categories | Result |
    |:--|:--|:--|:--|:--|
    | StevenBlack/hosts | MIT (the tool); each source's own licence, recorded per file | releases weekly, many maintainers and contributors (checked 13 December 2026) | adult, gambling, malware, by source | **chosen**, only sources under MIT, CC BY 4.0 or CC BY-SA 4.0; non-commercial or unlicensed sources left out |
    | hagezi/dns-blocklists | GPL-3.0 | one maintainer | gambling, malware, adult (nsfw) | set aside: "more than one maintainer" fails |
    | blocklistproject/Lists | Unlicense | archived | many | out: archived |
    | UT1 blacklists (olbat mirror) | CC BY-SA 4.0 on the original site; no licence file in the mirror | maintained | many, very large adult list | set aside: licence not in the repository read; size |

    Pinned in `integrations/thinclient/blocklist-lock.json` (release, commit, each file's SHA-256 and licence);
    fetched and checked at the build, so a changed file fails the build. Refreshed by moving the lock with an image
    update.
  - **The session log for both profiles:** one row per session (person, thin client, site, profile, start, end,
    duration, end reason `sign-out`, `idle`, `restart`, `short-session`, `restricted-hours` or `unknown`). Written by the thin client from a
    queue on its data partition that survives a lost network and a restart; idempotent by session id. Sessions left
    open are closed as `unknown` at the thin client's next start, and by an hourly ERP job after 30 minutes unheard.
    A daily job deletes rows older than the retention. The admin page `/thin-client-sessions` shows who is on Personal
    now and time per person per day and week; only System Manager and the named roles may read it.
  - **Never logged:** the sites visited, page titles, searches, downloads or anything typed. Both start screens say
    "Your time here is recorded under your name."; Personal adds "Nothing is saved".
  - **A slow offer answer** (single update, 13 December 2026; a defect in the agreed design: the start page looked
    for the offer once, when the Desk first answered, so a slow ERP answer sent everyone to Work): the start page now
    waits for the ERP's answer, showing "Getting your options", at most `personal.offer_wait_seconds` (a machine setting,
    20 s by default, 0 to 60). Without it, it goes on to Work and the thin client keeps asking every five seconds; an
    offer that arrives before anyone signs in to Work brings the start screen back with the choice, and a Work session
    that has begun is never interrupted. An HTTP error from the ERP counts as an answer ("not offered"), so an ERP
    without the call never makes the start page wait. Replaces: one look at the offer sign.
  - **After an approval** (found in the single update's test, 13 December 2026): the approval page (P207) opens the
    Desk itself, so a stick just approved went to Work without the choice. When Personal is offered, the kiosk is
    now restarted once after the approval so the start page offers the choice; without the offer nothing changes.
- **Alternatives set aside:** the setting in the thin clients' signed settings (cannot follow a person's role); the
  person's own Desk session kept in Personal (would carry the company's cookies); a URL policy for the block list (the
  1000-entry limit); a second sway output (one screen per PC; a workspace and its own bar suffice).
- **Where:** guide `docs/guides/thin-client-personal.md`; SOP `docs/sop/thin-client-personal.md`;
  `erpnext_drive_integrations/thinclient_sessions/`, its doctypes, `www/thin-client-sessions.html`, the Desk page's
  "P236" block in `www/place_holder.html`; `integrations/thinclient/` (`thinclient-profile-ctl`, `tcsession.py`,
  `tcpersonal.py`, `thinclient-personal-dns`, `tcpersonal-bar`, the units, `start.html`, `blocklist.py`,
  `blocklist-lock.json`, `tcsettings.py`, `tcwindow.py`, `thinclient-web-helper`, `sway/config`); tests
  `test_thinclient_personal.py`, `test_thinclient_sessions.py`; `docs/open-source.json`. AI-assisted by Claude Code.

### Thin client: the stick image is shipped compressed (P239, 13 December 2026)

- **Owner (13 December 2026):** on the 6.7 GB stick image download: "stop the download and do it now / should've done
  it long ago".
- **Why:** `stick.img` is a raw 6.7 GB disk, but only about 1.5 GB of it is data; the rest is zeros (the empty second
  slot of 2.5 GB and the partitions' free space). The full layout stays on purpose: since #347 a stick never
  repartitions itself, so its slots must have their final size from the start.
- **Decision:**
  - **The release build also writes `stick.img.xz`** (`integrations/thinclient/stick_xz.py compress`, run by
    `build_stick.sh` for every stick made with `--signed-list`, and for any stick with `--xz`): xz preset 6,
    multi-threaded, 64 MiB blocks, at most a quarter of the host's memory (xz uses fewer threads on a small host). The
    `.xz` is kept only when it unpacks to the image's own checksum. Two checksums: `stick.img.xz.sha256` for the
    download, `stick.img.sha256` (as before) for the image it unpacks to and for a written stick. `version.txt` stays
    one line, the version.
  - **The stick store serves the `.xz`** (P225's `/thinclient/sticks/<version>/` and `latest/`, private network only,
    range requests so a broken download continues): `stick.img.xz`, `stick.img.xz.sha256`, `stick.img.sha256`,
    `version.txt`; `stick.img` is still served where a version's folder has one (versions published before P239).
    The release step publishes and backs up the `.xz`, not the raw image.
  - **Writing a stick takes the `.xz` directly:** balenaEtcher and Rufus on Windows (both accept xz); on Linux
    `stick_xz.py write`, which checks the download, refuses a disk that is not removable (USB), mounted, read-only or
    too small, asks for the disk's path to be typed, unpacks onto the stick as it streams and reads the stick back
    against `stick.img.sha256`. `qemu_stick_test.sh --image <...>/stick.img.xz` starts a virtual stick written the
    same way.
  - **Unchanged:** thin clients never fetch from the stick store (they fetch `/thinclient/updates/`), so sticks and
    desktops in use, including 20261213-88445c3, are not affected. "Make a new stick" (P226) writes from the running
    thin client's own files, not from the image, so it needs no change.
- **Alternatives:** zstd (faster to make; xz was chosen because both Rufus and balenaEtcher write it directly); a sparse download format such as bmap (needs its own tool on Windows); a smaller
  image that grows at the first start (set aside: a stick never repartitions itself, #347).
- **Where:** `integrations/thinclient/stick_xz.py`, `build_stick.sh` (`--xz`), `stick_in_container.sh` (xz-utils),
  `qemu_stick_test.sh`, `integrations/headscale/settings-nginx.conf`; tests `tests/test_thinclient_stick_xz.py`,
  `tests/test_headscale_module.py`; guide `docs/guides/thin-clients.md`, SOP `docs/sop/thin-client-image.md`
  (1, "Download a stick image and write a stick"). AI-assisted by Claude Code.

### Universal Client: migration from a system without a signed list, and the enrolment page's address (P235, 14 December 2026)

- **Why (14 December 2026):** the owner's two thin clients ran the 12 December single-shot image (real settings, no
  signed list in its slot). After the update to the Universal Client (20261213-88445c3, then 20261214-701852f) the
  desktop showed "Set up this Universal Client" instead of taking its company. Root cause: migration took the earlier
  system only when `tc-verify-slot` answered `verified`; a slot without a signed list answers `unverified` (exit 10),
  so the company was not taken. Reproduced on the test VM with the real single-shot stick's slot A and main's code (the
  page shown, as a stick and as a desktop) and with this fix (migrated, the same settings server and key). Two more
  faults made it worse: the new version was marked good 90 seconds after the kiosk started, on the enrolment page, so
  the PC would not go back to the version before; and the ERP's address typed on the page was followed through its
  redirect to the sign-in page and refused as "an enrolment this device cannot read (not JSON)".
- **Decision (proposed in the pull request; the owner decides):**
  - **The earlier system is taken when this PC's own start would start it:** `verified` on a release stick or a desktop
    installed from one; `verified` or `unverified` on any other stick or desktop; `refused` never. *Replaces* "only
    `verified`" (13 December 2026). Not weaker: such a PC already starts that unverified system as its good slot, with
    its vault open. The answer is kept with the enrolment (`checked`) and shown in `thinclient-enrol status` and the
    support report, which now also carries the enrolment services' log.
  - **A trial whose earlier system's company was not taken is not marked good while the enrolment page is shown**; it
    goes back to the version before after its two starts, unless someone enrols it, which marks it good at once. A PC
    with no company to take (new stick, weak PC, Universal to Universal) is marked good as before.
  - **The page fetches the bundle without following redirects**; a redirect or a web page in its place is refused as
    `not-settings-server`, with a plain text that names the settings server. When the earlier system's company was not
    taken, the page fills in that system's settings server.
- **Alternatives set aside:** a built-in list of known images without a signed list (their SHA-256): narrower, but
  only for images we list, and a release for every image we forget; a signed list published for the single-shot
  version so that slot could fetch it (it was never a published release, and its list would have to be made now);
  following the redirect and guessing the settings host from the ERP's (no reliable mapping).
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-enrol` (`migrate`, `release_device`,
  `TAKEN_CHECKS`, `fetch`, `hint`, `after_enrolment`), `rootfs/usr/local/lib/thinclient/tcenrol.py` (`REFUSALS`,
  `store`, `install`), `rootfs/usr/local/sbin/thinclient-stick` (`good`), `thinclient-support-report`; tests
  `tests/test_thinclient_enrol.py`, `tests/test_thinclient_stick.py`; guide `docs/guides/thin-clients.md` (section 8),
  SOP `docs/sop/thin-client-enrolment.md` (C, "When it goes wrong"); the module README. AI-assisted by Claude Code.

### Thin client: Space opens the menu on every PC, the installed menu is hidden, no extra systemd-boot lines (P249, 14 December 2026)

- **Owner (14 December 2026):** "yes", for the next update, to: Space opens the boot menu on every PC; the installed
  (office desktop) menu hidden by default; systemd-boot's "EFI Default Loader" and "Reboot Into Firmware Interface"
  lines removed while Windows stays listed.
- **Replaces:** the installed menu shown for 5 seconds at each start (P218, entry of 10 December 2026, tried in the
  virtual PC on 11 December 2026: `boot_menu.seconds` 5, 1 to 30), and on BIOS PCs Shift or Esc as the only keys.
- **Decision:**
  - **Space on every PC.** systemd-boot (UEFI) already showed its hidden menu on any key. GRUB (an old BIOS PC's stick,
    a desktop that stayed on GRUB) shows its hidden menu only on Esc, F4 or Shift; any other key starts the line whose
    hotkey it is. So GRUB's first line, the default, is now a submenu with Space as its hotkey that holds the whole
    menu: started by the wait, GRUB gives it a wait of 0 and it starts its own first line, the thin client, with no
    message; Space opens it; Shift and Esc still show the top menu, which has the same lines (its first opens the
    submenu). A submenu sees only exported variables, so the menu exports what its lines read. `sleep --interruptible`
    and `keystatus` were set aside: both see only Esc, F4 and the Shift, Ctrl and Alt keys.
  - **The installed menu is hidden by default.** `boot_menu.seconds` is 0 to 30 and its default is 0; the build's
    `--menu-seconds` too. At 0 systemd-boot waits 0 seconds and GRUB a hidden second (as the stick); 1 to 30 show the
    menu as before. The default line stays the thin client.
  - **Older images still take the signed file.** Images before P249 check `boot_menu.seconds` from 1 to 30, and one
    value out of range refuses the whole file. The signing tool now leaves each `boot_menu` key out of the file while
    it holds its default (only the non-default keys are written; older images fill the rest from their own
    defaults), so 0 never reaches them and they keep their 5 seconds until they are updated. The desktop's `grubenv`
    gets `menu_wait` (0 to 30, read by the new GRUB menu) and `menu_seconds` written as at least 1, for a GRUB menu
    from before P249 still kept as a boot-file set's way back: it reads only `menu_seconds` and at 0 would start at
    once with no key that shows it.
  - **No "EFI Default Loader", no "Reboot Into Firmware Interface".** `loader.conf` says `auto-entries no` and
    `auto-firmware no`. systemd-boot 257 (Debian 13) has no switch for its Windows line alone: `auto-entries` turns
    Windows, the EFI shell and the fallback copy (`\EFI\BOOT\BOOTX64.EFI`, on a desktop Windows' own copy) on or off
    together. So Windows is our own line, `tc-ow-windows` ("Windows", `efi /EFI/Microsoft/Boot/bootmgfw.efi`, the
    Boot Manager systemd-boot's own line started, without BitLocker's reboot path, which was off). The thin client
    writes it with the other systems' lines when the EFI partition holds Windows Boot Manager; the installers write
    it from the bundle (`efi/esp-entries/`), so a PC shows it before the thin client's first start; systemd-boot
    leaves out a line whose program is not there. With `boot_menu.default` `other` systemd-boot's default is `tc-o*`,
    our other systems' lines, Windows first (it was `auto-windows`).
- **Costs and limits:** a GRUB desktop now waits a hidden second at each start. On GRUB, Shift or Esc show a top menu
  whose first line opens the submenu: one more Enter for the thin client from there. Windows' line is titled
  "Windows", not the name in Windows' boot data that systemd-boot read. A desktop's menu shows its new defaults only
  after its first start of a P249 version (the update's boot files and settings).
- **Where:** `integrations/thinclient/templates/stick-grub.cfg`, `templates/desktop-grub.cfg`,
  `rootfs/usr/local/lib/thinclient/tcsdboot.py`, `rootfs/usr/local/sbin/thinclient-stick` (`menu_settings`,
  `menu_state`, `sd_conf`), `rootfs/usr/local/lib/thinclient/tcsettings.py`, `thinclient.py`, `build_desktop.sh`,
  `build_stick.sh`, `windows/install-thinclient.ps1`, `linux/install-thinclient.sh`; tests
  `tests/test_thinclient_install.py`, `tests/test_thinclient_sdboot.py`, `tests/test_thinclient_desktop.py`; guide
  `docs/guides/thin-clients.md`, the module README, SOPs `docs/sop/thin-client-image.md` and
  `docs/sop/thin-client-erase-and-install.md`. AI-assisted by Claude Code.

### Thin client: two leftovers of the 14 December release, the stick build and `status` (P250, 14 December 2026)

- **Owner (14 December 2026):** "yes", for the next update.
- **Decision:**
  - **A release stick carries exactly what the signed list names.** `build_stick.sh --signed-list` writes
    `install.tar` and `boot.tar` again; it now compares them, and the three system files, with the list
    (`stick_manifest.py --check`: the version, size and SHA-256 of each; the list must name `install.tar` and
    `boot.tar`, and the piece index when it names one) and stops before anything is written to the stick when one
    differs ("SIGNED LIST MISMATCH: ..."). The release of 14 December 2026 checked this with a separate script.
  - **`thinclient-stick status` never stops with a traceback.** It stopped when TC_EFI could not be mounted read-only:
    a partition mounted already (an update or a menu refresh writing to it at that moment) cannot be mounted a second
    time with other read-only flags. A read-only look now uses the partition where it is mounted already, and a boot
    state that still cannot be read is one line ("boot state: not read (TC_EFI: ...)") while the rest is printed.
- **Where:** `integrations/thinclient/stick_manifest.py`, `build_stick.sh`, `rootfs/usr/local/sbin/thinclient-stick`
  (`status`, `mounted`, `mount_point`); tests `tests/test_thinclient_install.py`; guide `docs/guides/thin-clients.md`
  (the code table), SOP `docs/sop/thin-client-image.md` (the release's stick image). AI-assisted by Claude Code.

### Thin client: the monitor goes off, and the PC powers off at the sign-in page, when nobody uses it — P251 (owner, 14 December 2026)

- **Owner (14 December 2026):** "let the thinclient switchoff the monitor and also power down if the wait is longer";
  for the next image.
- **Decision:**
  - **Two signed settings** (`tcsettings.DEFAULTS['power']`, the one place for the defaults; ranges checked by
    `tcsettings.check`, the build profile check and `sign_settings.py`): `power.screen_off_minutes`, default 10, 0 to
    120, and `power.poweroff_minutes`, default 60, 0 to 1440; 0 = never. Minutes with no key, mouse or touchpad input.
    Both stay out of the signed file at their defaults, so images built before P251 take the file; images since P222
    leave out a group they do not know.
  - **Monitor off on the sign-in page and in a session alike** (DPMS, sway's `output * power off`). Any input turns it on
    at once (swayidle's resume hook runs `swaymsg "output * power on"` first) and the page or session carries on.
  - **Power-off at the sign-in page only** (`systemctl poweroff`): never while a Work or Personal session is open in
    the session log (P236), never after the Desk reported in until its sign-out or the next kiosk start (a signed-in
    Desk whose session ticket failed still counts), never while an update, an install or a new stick is being written.
    The last 60 seconds show "This PC turns off in 60 s — move the mouse to keep it on" over the page; input cancels
    it. When anything is in doubt (the session service does not answer), the PC stays on.
  - **Live:** a new signed file applies within seconds; the kiosk is not restarted.
- **Why this way:** the idle time already reaches `thinclient-profile-ctl` through swayidle (P219, P236), and that
  service already knows who is signed in, so one small root service (`thinclient-power`) asks it and acts; no second
  idle counter and no logind idle action (which could not tell the sign-in page from a session, and needs a restart of
  logind to change).
- **Alternatives:** logind's `IdleAction=poweroff` with swayidle's idle hint (set aside: no sign-in check, no notice,
  no live change); a separate swayidle per setting restarted on each change (set aside: the root service applies a
  change without restarting anything in the kiosk).
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-power`, `rootfs/usr/local/lib/thinclient/tcpower.py`,
  `tcpower-bar`, `tcsettings.py`, `thinclient-profile-ctl` (`presence`), `thinclient-web-helper`, the sway configuration,
  `thinclient-power.service`, `customize.sh`, `thinclient.py`; tests `tests/test_thinclient_power.py`,
  `tests/test_thinclient_personal.py`, `tests/test_thinclient_sway.py`; guide `docs/guides/thin-clients.md` (section 9).
  AI-assisted by Claude Code.

### Thin client: "An update is ready. Restart to finish it." — P258 (owner, 15 December 2026)

- **Owner (15 December 2026):** "when a delta is installed, can we give a small popup asking them to reboot to get new
  updates?", then "go, include it into this delta".
- **Decision:**
  - **When an update is written into the spare slot** (a stick or an office desktop: both use `thinclient-stick
    update`), the kiosk shows a small notice in the bottom-left corner of its page (the Desk, the sign-in page, the
    enrolment page): "An update is ready. Restart to finish it.", with **Restart now** and **Later**. It never takes
    the keyboard focus and covers only its corner.
  - **Restart now** on the Desk runs the Desk's own sign-out first (its notice for Web downloads not saved yet and its
    "Unsaved work" question are not bypassed); the PC restarts a few seconds after the person has signed out. "Stay
    signed in" restarts nothing; the request lapses after five minutes and the notice comes back. With nobody signed
    in, the PC restarts at once. Never while an update or an install is being written.
  - **Later** hides the notice for `update.remind_hours`, a new signed setting: default 4, 1 to 24. It stays out of the
    signed file at its default, so images built before P258 (and before P222, which refuse names they do not know)
    take the file.
  - **The PC never restarts by itself.**
  - **Only the thin client changes;** the Desk's page is not changed: the notice presses the Desk's own sign-out
    button.
- **Why this way:** the kiosk's own extension already draws the support banner over every page and talks to the
  thin client through its helper; the Desk's sign-out already tells the thin client when it goes ahead
  (`/session/end`), and `thinclient-profile-ctl` already knows who is signed in. A sway bar was set aside: in its
  "overlay" mode it takes no clicks, and docked it is a strip across the whole screen.
- **Alternatives:** a sway bar with buttons (set aside, above); restarting at the next idle power-off (P251) instead of
  asking (set aside: the owner asked for a notice the person answers).
- **Where:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcupdate.py`, `thinclient-stick` (the marker
  `/run/thinclient/update-ready.json`), `thinclient-profile-ctl` (`update`, `update-later`, `update-restart`, the
  restart), `thinclient-consent-host`, the consent extension (`background.js`, `update-notice.js`, `manifest.json`),
  `tcsettings.py`, `thinclient.py`; tests `tests/test_thinclient_update_notice.py`, `tests/test_thinclient_consent.py`;
  guide `docs/guides/thin-clients.md` (section 10). AI-assisted by Claude Code.

### Phone-key signatures off on production until the app that signs ships (P217, the owner's exception, 14 December 2026)

- **Owner (14 December 2026):** asked "release the ERP side today with S10's signature check off until the app is
  out?", answered "ok". Recorded in the private records as the owner's exception.
- **Why:** the thin clients got P231 (the Web window below the Desk bar) on 13 December without its Desk side, which is
  on main together with S10 (P217). S10 refuses every verify, approve and pay that does not carry the phone key's
  signature, and the phone app that signs them is not released yet; releasing main as it was would stop every phone
  approval.
- **Decision (replaces O1, "`decision_signature` = no only on a test site", 10 December 2026, for the time of the
  exception):**
  - the owner may switch `decision_signature` to no on any site, production included; it stays an owner-only security
    setting (an admin can neither switch it off nor back on), every change is a numbered settings version and in the
    page's version history, and a no written around the page (a script, a database write) is not obeyed (held at the
    newest version and alerted hourly as before);
  - while it is no, the admin alert inbox shows a standing notice, "Phone-key signatures are switched off" (key
    `decision-signature-off`, warning): raised at once when the owner saves no, kept by the hourly settings check, and
    closed when it is yes again;
  - while it is no, phone decisions are proven by the session only, as on production before S10: no weaker than
    production before this release. The refusal `test_site_only` is retired;
  - **correction:** the owner switches it back to yes in the release that ships the app that signs, and the
    production allowance is removed then (O1 or a stricter rule comes back).
- **Alternatives:** release the Desk side of P231 alone without S10 (a separate branch off the released revision: more
  to test and a second line of code to carry); keep the Web sites out of the thin clients' settings until the app ships
  (the thin clients' Web app would wait for days).
- **Where:** `custom_hr/app_settings.py` (`validate`, `signature_notice`, `check_settings`), `custom_hr/presence.py`
  (`signed_decisions_on`), `custom_hr/doctype/phone_app_settings/` (the field's description, the notice at save);
  tests `tests/test_custom_hr_app_settings.py`, `tests/test_custom_hr_app_settings_site.py` (`SignatureException`),
  `tests/test_presence_gates.py`; guide `docs/guides/device-and-presence.md`, `custom_hr/README.md`, `custom_hr/API.md`.
  AI-assisted by Claude Code.

### Spreadsheets: Alt+; selects the visible cells, paste and fill go only into visible rows (P253, 14 December 2026)

- **Owner (14 December 2026):** "i need the same key combination like how microsoft works. Alt+;", "its a deal
  breaker"; "yes, build it = build it fast". And: "when you succeed, share it on onlyoffice git".
- **Why:** with an AutoFilter on, ONLYOFFICE's paste writes into the hidden rows too, so pasted figures land on rows
  nobody sees (a payments list, for example). ONLYOFFICE has no "select visible cells only"; the requests on its forum
  are open. Checked on our pinned 10.0.0 build 169 (14 December 2026, a separate copy of the pinned image with
  made-up data): copy, Delete, Ctrl+D and the fill handle already skip rows hidden by a filter, and copy of a
  selection of several areas copies only those areas; paste does not skip them, neither into one cell nor into a
  selection of several areas (it repeats the block at every area).
- **Decision:**
  - **Our own ONLYOFFICE plugin "Visible cells"** (`integrations/onlyoffice/plugins/visiblecells`), started with
    every spreadsheet. **Alt+;**, Excel's key, selects the visible cells of the selection (hidden rows and columns
    left out, whole columns limited to the used rows). On such a selection, **Ctrl+V** pastes the clipboard's rows
    into the visible rows one after another (one copied row goes into every visible row) and **Ctrl+D** copies the
    first visible row into the others with relative references adjusted. Each is one undo step. Copy and Delete stay
    ONLYOFFICE's own, which already act on the visible cells.
  - **The cell menu** has the same three actions, with a small paste window, for use without the keyboard and where
    the plugin cannot see the keys (installed from the marketplace, another origin).
  - **Installed with the editor stack:** mounted read-only as `sdkjs-plugins/visiblecells` (mount
    `editor_onlyoffice_3`); ONLYOFFICE lists the folder by itself, nothing of its own is changed. Register entry
    OFFICE-9 lists the two undocumented things it relies on (making a selection of several areas; the editor's keys),
    re-checked at every editor upgrade with the guide's checklist.
  - **Offered upstream** to ONLYOFFICE's plugin marketplace as a general plugin (no names or hosts of ours).
- **Alternatives:** a change in our start page `editor-wopi.ejs` (set aside: a plugin is the supported way to add
  commands, can be offered upstream and switched off per person); a patch of ONLYOFFICE's paste code like OFFICE-8
  (set aside: minified code, changes with every build); waiting for upstream (the owner called it a deal breaker).
- **Where:** `integrations/onlyoffice/plugins/visiblecells/` (README), `deployment/stacks/editor-onlyoffice.compose.json`,
  `deployment/stacks/mounts.json`, `tools/runtime_mounts.py`, `tools/prepare_runtime.py`; register OFFICE-9; tests
  `tests/test_onlyoffice_visiblecells.py`, `tests/onlyoffice_visiblecells.test.js`; guide `docs/guides/visible-cells.md`
  (linked from `docs/guides/office-editor.md`). AI-assisted by Claude Code.

### Universal Client: one code (the server address, then the approval) and "Reset this thin client" (P235 follow-up, 15 December 2026)

- **Why (owner, 15 December 2026, go):** a freshly written Universal Client showed two codes: "Set up this Universal
  Client" asked for the company server's address and a 24-character enrolment code (or its QR code), and then the PC
  showed a private-network approval code for the administrator. The owner wants **one code**: the first-start page
  asks for the server address only (no enrolment code, no QR code, no list of companies), the PC shows its one
  approval code, and the approval also gives the PC the company's settings key to trust. And a **"Reset this thin
  client"** line in the start menu that removes the company and nothing else.
- **Replaces** (from this update on): "The code proves the key, the key proves the bundle" and "The code is not a
  secret" in "Thin client: the Universal Client, one image for every company, enrolled at first start (P235,
  13 December 2026)" above, for the first start of images from this update on, and the QR reader on the page. Kept:
  the bundle's format and signature, `sign_settings.py`'s code and sheet (sticks written from the 20261214 image still
  ask for the code until they take the update), every kept enrolment and migration.
- **Decision (design, built here):**
  - **Trust comes from the approval.** The PC fetches `enrol.json` at the address typed (https, the system's
    certificate check), checks that it is signed by the key in it, and that its private-network server is the address
    typed itself (same host and port; `other-login-server` otherwise). It keeps that only in memory, joins that
    server and shows its approval code. Once it has joined that server's private network (only after an
    administrator's approval), it fetches the bundle again, checks that the key is the one it saw before
    (`key-changed` otherwise: nothing kept, it leaves that network) and pins it as before (source `approved`).
  - **Why the address must be the private-network server:** the server that approves the PC and the server that gives
    it the key are then one. Otherwise a server could hand the PC its own key while sending it to a real company's
    administrator for the approval.
  - **Trade-off, accepted with the one code:** the enrolment code bound the PC to the key on the company's sheet; the
    address alone binds it to whoever runs that address with a valid certificate. A mistyped address that is another
    real company's server waits for an approval that company's administrator does not give; an address that is not a
    company's server is refused; a server without a valid certificate for the name is never asked. A PC set up with an
    address an attacker controls, whose administrator approves it, would trust that attacker: the person setting up
    the PC must type the address the company gave.
  - **Alternatives set aside:** fetching the key over the private network after joining (the owner's suggestion, one
    possible way): it comes from the same server, behind the same certificate (the private network's control channel
    is reached at that address over https), so it adds no trust, and it needs a new route and access rule on every
    company's server; a list of companies in the image (the owner: no list); keeping the code as an optional field
    (two codes again).
  - **Before the approval** the PC may read the company's signed settings, checked with the bundle's key, for the
    Desk's address only, to tell the ERP that it waits (P234's page); nothing else of them is used.
  - **Reset this thin client:** the last line of the start menu (systemd-boot `tc-l0-reset`, GRUB on the stick and the
    desktop), never the default, `tc_mode=reset`. It asks for `RESET` typed and leaves a mark on TC_DATA; the next
    normal start (the only one that opens the vault, sealed to it, P224) removes the enrolment and pinned key, the
    private-network node state, the kept settings and logo, the address hint and a single-use key, and shows the
    first-start page. Kept: slots, updates, our update keys, saved Wi-Fi networks, the vault, the support log. After a
    reset the earlier system's company is never migrated again. The reset is its own program (`thinclient-reset`), so
    the install program still never touches TC_DATA.
  - **No page gets the camera** any more (the QR reader is gone; `zxing-cpp-tools` stays in the image until the next
    package review, as the sheet still has a QR code for older sticks).
- **Server side:** no change. The settings server serves `enrol.json` and its signature as before; the proxy route,
  the settings service and Headscale are unchanged. The device side ships as a delta update.
- **Where:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcenrol.py`, `rootfs/usr/local/sbin/thinclient-enrol`
  (`begin`, `complete`, `reset_if_asked`), `thinclient-tailnet` (`first_approval`, the approval page, the ERP
  message), `thinclient-reset` (new), `thinclient-install`, `tcsdboot.py`, `templates/stick-grub.cfg`,
  `templates/desktop-grub.cfg`, `tcsettings.py` (camera), the units (`thinclient-tailnet.service` `ExecStartPost`,
  `tc_mode=reset`), `customize.sh`; tests `tests/test_thinclient_enrol.py` (`OneCode`, `FirstStart`, `Reset`,
  `OneCodeSigned`) and the menu tests; guide `docs/guides/thin-clients.md` (section 8, "One code"); SOP
  `docs/sop/thin-client-enrolment.md` (B, D); the module README. AI-assisted by Claude Code.

### The thin client's boot entries are named "Thin Client", whatever the company (15 December 2026)

- **Why (owner, 15 December 2026):** an office desktop installed on 12 December still showed the company's name as its
  boot entry; "its not <company> until its enrolled". Wanted: a generic name, in the same delta update as P235's one
  code.
- **Replaces:** P206's brand-named boot entries ("One line on the sign-in screen, and the deployment's name on the boot
  menu and the tab", 10 December 2026) for the thin client: the stick's GRUB and systemd-boot lines, the desktop
  bundle's `boot-name`, and the firmware boot entries the Linux (`efibootmgr -L`) and Windows (`bcdedit /d`)
  installers make. `brand_name` stays for the rest (the Universal profile's product name, the enrolment bundle's
  name); the company's branding after enrolment (logo, Desk) is unchanged.
- **Decision (built here):**
  - **One name, "Thin Client"** (`thinclient.BOOT_NAME`, `tcsdboot.BOOT_NAME`), written by the build
    (`boot-name.txt`, `build_stick.sh`, `build_desktop.sh`), the installers, "Make a new stick", "Erase this PC", and
    by every update that rewrites systemd-boot's lines (a slot's old boot set that names the brand is ignored).
  - **An existing firmware entry is renamed once by the update**, after its first good start: efibootmgr cannot
    rename, so a new entry with the same loader and partition goes into the old one's BootOrder place, then the old
    one is deleted. Only entries that start `\EFI\thinclient\shimx64.efi`, or `\EFI\BOOT\BOOTX64.EFI` on an internal
    disk's `TC_EFI` partition (an erased PC). A Linux installer's record copy on the EFI partition follows the new
    number; the Linux uninstaller also finds the entry by its loader when the recorded number is gone.
  - **Entries Windows manages are not touched** (their data names a BCD object): Windows keeps its own copy and the
    Windows uninstaller removes the entry by its BCD identifier, so a rename underneath could leave that record
    pointing at nothing. The Windows installer already renames its entry on an upgrade (`bcdedit /set ...
    description`), so running `install.cmd` again names it "Thin Client".
- **Alternatives set aside:** renaming with a firmware variable edit in place (no tool for it; writing `Boot####`
  directly risks a malformed entry); leaving existing entries until the next install (the owner wanted it in the
  update); also renaming Windows-managed entries with efibootmgr (unsafe for Windows' record, above).
- **Where:** `integrations/thinclient/thinclient.py`, `build_stick.sh`, `build_desktop.sh`,
  `rootfs/usr/local/lib/thinclient/tcsdboot.py`, `rootfs/usr/local/lib/thinclient/tcfwentry.py` (new),
  `rootfs/usr/local/sbin/thinclient-stick` (`firmware_name`, `slot_info`, `sd_wanted`), `thinclient-make-stick`,
  `thinclient-erase-install`, `linux/install-thinclient.sh`, `linux/uninstall-thinclient.sh`,
  `windows/install-thinclient.ps1`, `linux/README.txt`, `windows/README.txt`; tests `tests/test_thinclient_fwentry.py`,
  `tests/test_thinclient_desktop.py`; guide `docs/guides/thin-clients.md` ("The boot entries say 'Thin Client'"); the
  module README (`brand_name`). AI-assisted by Claude Code.

### Thin client: a PC that systemd-boot started notes `sdboot=on` when its boot state says nothing (15 December 2026)

- **Why:** the combined test of the one-code update (P235 follow-up) on the test VM: an installed desktop whose boot
  state (`grubenv` on TC_DATA) had no `sdboot` value took the update, wrote slot B and its trial into `grubenv`, and
  started the version before again: `sd_sync()` wrote systemd-boot's lines only when the boot state said `on` or
  `trial`, so systemd-boot never saw a trial line. The test's hand-made desktop disk had no `grubenv` (the installers
  all write `sdboot=on`), so no installed PC is known to be affected; the failure was safe (the PC kept starting).
- **Decision (built here):** `sd_in_use()` in `thinclient-stick`: a boot state with no `sdboot` value on a PC started
  by systemd-boot (`tc_loader=sdboot`) is noted as `sdboot=on` and the lines are written. `failed` and `unsupported`
  stay as they are. The test harness's desktop disk now carries the boot state the Linux installer writes.
- **Alternatives set aside:** trusting only `grubenv` (leaves such a PC unable to take any update, silently).
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-stick` (`sd_in_use`, `sd_sync`); tests
  `tests/test_thinclient_sdboot.py`; guide `docs/guides/thin-clients.md` (systemd-boot, "A boot state with no `sdboot`
  value"). AI-assisted by Claude Code.

### Spreadsheets: the filter window with the keyboard, and frozen panes that hide row 1 (P272, 16 December 2026)

- **Why:** the owner (15 December 2026): "lets make filter keyboard friendly" (Tab into the values, Tab to the
  menu, arrows, C clears like Excel, Enter closes, Tab cycles back); and with the first two rows frozen, row 1 was
  hidden and did not obey "Unhide". On 10.0.0 build 169, Tab cannot reach the filter window's menu and there is no
  key that clears a column's filter; a file saved with its view scrolled to row 2 and panes frozen opens with the
  frozen area starting at row 2, so row 1 cannot be reached. The owner rejected the manual workaround (unfreeze, go
  to the top, freeze again): "you can do better than this".
- **Decision (owner, 16 December 2026: "2 B and C"; frozen panes added the same day):** both in our "Visible cells"
  plugin (version 1.1.0), as option B; option C is a feature request and a pull request to ONLYOFFICE, after which
  our filter keys are dropped. The keys are in the guide's table, to be agreed by the owner before merging (what a
  person sees and does is agreed before it ships). Frozen panes: when a sheet opens or is chosen with panes frozen
  and its view starting below row 1 (or right of column A), and the rows (columns) before it are not hidden, the
  same number of rows and columns is frozen again from the top; the selection stays. A view change only, saved with
  the file like a freeze made by hand.
- **Also (owner, 16 December 2026):** an empty pasted value clears only the cell's contents (`ClearContents()`), as
  ONLYOFFICE's review of the marketplace copy pointed out; plugin 1.0.1, its own pull request.
- **Alternatives set aside:** patching ONLYOFFICE's own `AutoFilterDialog.js` in our image (a patch to carry at every
  upgrade, and a new image; the plugin needs neither); a key in the search box for Clear (C is typed there);
  re-freezing every frozen sheet at every opening (would move every sheet's view to the top).
- **Where:** `integrations/onlyoffice/plugins/visiblecells/scripts/filterkeys.js` (new), `scripts/frozenview.js`
  (new), `scripts/code.js`, `index.html`, `config.json`, `CHANGELOG.md`, `README.md`; tests
  `tests/onlyoffice_visiblecells.test.js`, `tests/test_onlyoffice_visiblecells.py`; guide
  `docs/guides/visible-cells.md`; register entry OFFICE-9. AI-assisted by Claude Code.

### Desk: the Web button is there at sign-in, not only after a click (P263, 15 December 2026)

- **Why:** on thin clients the Web (globe) button was missing after sign-in and appeared only after clicking some
  icons (owner, 15 December 2026, with photos). Cause found in the Desk page: the first question to the thin client
  ("is the Web app available?", `/web/status`) went out before the thin client's browser extension had handed the
  page its token; the thin client's helper refuses a call without it, the button stayed hidden, and the next question
  came only 30 seconds later or when the Desk window got the focus back (a click on the bar after an app had it).
- **Decision (built here):** the first question waits for the token (at most five seconds, as the session ticket's
  call already did); the token's arrival asks at once; until the first answer the Desk asks every five seconds for a
  minute, then every 30 seconds as before. The bar's arrows are worked out again whenever a button in it appears or
  disappears, so a button that appears past the right edge of a full bar gets its arrow.
- **Alternatives set aside:** drawing the button always and hiding it on a refusal (a button that may vanish under
  the person's finger, and shown on thin clients without the Web app); asking the helper without the token (the
  helper's rule, P219).
- **Where:** `erpnext_drive_integrations/www/place_holder.html` (block "P219": `tokenReady`, `tick`; the strip's
  `edges`); tests `tests/test_desk_web_app.py` (`WebButtonAtSignIn`); guide `docs/guides/desk-portal.md` ("The Web
  app on thin clients"). AI-assisted by Claude Code.

### Drive: spaces open in table view (P267, 15 December 2026)

- **Why:** owner, 15 December 2026, with a photo from a thin client: "need the spaces to start in table view in
  default. this setting sticks in normal PC but thinclient defaults to tile. chnge this to table". A thin client
  starts every session with a clean browser, so Drive's remembered view is gone and it falls back to tiles.
- **Decision (built here):** inside the Desk, Drive's spaces page is switched to the table whenever the person has
  not chosen a view since signing in. A person who presses the tiles button keeps tiles until sign-out: the choice is
  kept in the browser tab with the sign-in's sign-out mark, so the next sign-in starts with the table again. A narrow
  screen always shows the table (P111) and gives the person's choice back when it is wide again. The view buttons are
  found by Drive's own classes and their pressed state (labels only as a fallback). No setting: the owner chose the
  default.
- **Alternatives set aside:** writing Drive's own stored view before it starts (Drive reads it before our script
  runs, and its storage name follows its route names); keeping the person's choice across sign-outs (a thin client
  forgets it anyway, and the owner asked for table at each start).
- **Where:** `integrations/drive/workspace.js` ("Spaces open in Drive's table view", `viewChosen`); test
  `tests/test_desk_top_bar.py`; register DRIVE entry ("The owner's look, 29 November 2026"); guide
  `docs/guides/drive-and-work-photos.md`. AI-assisted by Claude Code.

### Desk: the chat address is taken with or without its last slash (15 December 2026)

- **Why:** the Desk showed Chat only when `cloud_chat_web_url` was exactly `https://<host>/`; the same address
  without the slash at the end hid the application without any message (discussed with the owner,
  15 December 2026).
- **Decision (built here):** `chat_address()` in the Desk page's code takes `https://` and a host name, with or
  without the slash, in any letter case and with spaces around, and gives the address with the slash; anything else
  (another scheme, a path, a port) still gives no entry.
- **Where:** `erpnext_drive_integrations/www/place_holder.py` (`chat_address`); test `tests/test_chat_stack.py`;
  guide `docs/guides/chat.md` (set-up step 7, settings). AI-assisted by Claude Code.

### The ERP's mail check sees mail that silently stops, and reports to the alert inbox (P261, 15 December 2026)

- **Why:** production sent no mail for about a month and nobody acted. Two causes together: the ERP containers had
  no route to the mail server's private port (the mail server's name led to its public address, where that port is
  closed; no ERP compose ever carried the host entry), and Frappe's "Suspend Sending" had been switched on, reason
  not on record. The hourly check saw the first, but told only the System Managers' bell, which went unanswered; it
  did not look at the second at all, nor at mail that stays queued.
- **Decision (built here):**
  - The hourly check (production only) also reports sending suspended (Frappe's `suspend_email_queue`) or muted
    (`mute_emails`), and mail still "Not Sent" after `stuck_after_minutes` (mail waiting for a later send time does
    not count).
  - It keeps one critical alert `erp-mail:outgoing` in the admin alert inbox, open while anything is wrong and
    resolved when mail works again, besides the bell. A broken inbox never stops the bell.
  - Two settings on the new screen **Mail Check Settings** (System Manager, changes tracked): `stuck_after_minutes`
    60 (15 to 1440: an hour is the owner's "after an hour"; under 15 minutes ordinary queue delays would alert) and
    `bell_repeat_hours` 6 (1 to 24; the earlier fixed six hours). Refusals `mail_check_setting_out_of_range`,
    `mail_check_setting_not_a_number`.
  - **After every ERP release** `tools/check_erp_mail.py` runs the sender check (`release_checks.outgoing_mail`: TLS
    session and NOOP, no message) in every role that sends mail; one failing or missing role fails the step.
- **Alternatives set aside:** a test message to a mailbox (a real send every hour, and a mailbox to watch); checking
  only the backend container (the workers send the queued mail; a route can be missing in one role only).
- **Where:** `erpnext_drive_integrations/onboarding/monitor.py`, `onboarding/doctype/mail_check_settings/`,
  `operations/release_checks.py`, `tools/check_erp_mail.py`; tests `tests/onboarding/test_monitor.py`,
  `tests/test_check_erp_mail.py`; register FRAPPE-21; SOP `docs/sop/production-release.md` (step 8); guides
  `docs/guides/operations-monitoring-and-alerts.md`, `docs/guides/operations-release-and-promotion.md`; module README.
  AI-assisted by Claude Code.

### Thin client: an update started in the first 90 seconds is no longer dropped — P259 (owner, 15 December 2026)

- **Why:** the virtual-PC test of the 20261215 update: an update started by hand before the good mark (90 seconds after
  a start) wrote the spare slot and made it the next start's trial; the good mark then cleared that trial, and the PC
  never tried that version again ("already on it"). The owner: "record this exception and remember to include this in
  next update".
- **Decision (built here):** the good mark leaves the other slot's trial alone while it has not been started (GRUB: its
  tries are still 2; systemd-boot: its line is still `+2-0`). A trial that was started and came back to this slot, or
  one that cannot be told, is cleared as before. A version whose trial was cleared before it ever started (the vault
  could not be sealed for it, "update held") is marked `untried` in the boot state and tried again at the next update
  check, without fetching it again when the slot still holds it whole; a version whose trial failed is never retried.
- **Alternatives set aside:** making the update wait until the good mark is done (a hand-started update would then
  silently do nothing for up to 90 seconds).
- **Where:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-stick` (`good`, `trial_pending`, `update`,
  `UNTRIED`); tests `tests/test_thinclient_stick.py`; guide `docs/guides/thin-clients.md` §11. AI-assisted by Claude Code.

### Thin client: the start menu by how the PC started — P265 (owner, 15 December 2026)

- **Why:** an old PC installed on its own disk with "Erase this PC and install" showed the stick's menu: install,
  erase, remove and "This PC's own system" make no sense there, and Remove could leave a PC that starts nothing.
- **Decision (agreed table, owner: "ok, agreed. add it to next update"):** a stick: Thin Client · Install on this PC
  (keep Windows) · Erase this PC and install the thin client only · Remove the thin client from this PC (only if it is
  installed on this PC) · Make a new stick · Reset this thin client · This PC's own system (only if this PC has one).
  The PC's disk next to Windows or Linux: Thin Client · the other systems · Make a new stick · Reset this thin client ·
  Remove the thin client from this PC · Remove Windows from this PC (P266's table, the more detailed of the two). The
  PC's disk, thin client only: Thin Client · Make a new stick · Reset this thin client. The running system writes the
  menu for its case at every good start, so an update moves an erase-installed disk to the third menu (`tc_case=disk`
  in its grubenv; systemd-boot's lines per case). "Only if it is installed on this PC" on a stick: systemd-boot cannot
  look at other disks, so the stick notes it from the firmware entries of the PC it last ran on (an entry starting
  `\EFI\thinclient\shimx64.efi` on the PC's own disk); GRUB searches for that file itself. "This PC's own system" stays
  GRUB's (old BIOS PCs), shown when the second disk has a partition table. Install, erase and remove refuse the disk
  the PC started from, whatever the menu shows; an office desktop's own "Remove the thin client from this PC" is the
  one exception and needs another system on the PC (it uses the uninstaller now carried in the image).
- **Alternatives set aside:** one menu for every case with refusals on the screens (the confusion the owner reported).
- **Where:** `rootfs/usr/local/lib/thinclient/tcsdboot.py`, `rootfs/usr/local/sbin/thinclient-stick`
  (`boot_case`, `installed_here`, `grub_menu_files`, `sd_wanted`), `templates/stick-grub.cfg`,
  `templates/desktop-grub.cfg`, `rootfs/usr/local/sbin/thinclient-install` (`do_remove_self`), `thinclient.py`
  (`SELF_UNINSTALL`), `customize.sh`; tests `tests/test_thinclient_start_menu.py`; guide `docs/guides/thin-clients.md`
  §11. AI-assisted by Claude Code.

### Thin client next to Windows: a quiet menu named "Thin Client", and "Remove Windows from this PC" — P266 (owner, 15 December 2026)

- **Why:** an all-in-one next to Windows showed its menu at every start (an older installer's 1-second wait), with
  "<brand> (new version)" and "<brand>"; the owner wants only the new version, generic names, Reset and Remove in the
  menu, and a way to remove the host system.
- **Decision (agreed tables, owner: "agreed. add it to next update"; "keep 'Thin Client'"):** no menu unless a key is
  held; every thin-client line is called "Thin Client" ("(new version)", "(new boot files)", "(GRUB)" and the brand
  gone); after an update the new version starts with no menu, the previous one is the automatic way back and its line
  goes once the new one is marked good; a failed start falls back silently. The Shift menu: Thin Client · Windows ·
  Make a new stick · Reset this thin client · Remove the thin client from this PC · Remove Windows from this PC, with one
  line per other system found (named Windows, Linux, the Windows version when there are two, "the other system on this
  PC" when it cannot be told). "Remove Windows from this PC": two warnings, ERASE typed twice, "This cannot be undone."
  on both, the agreed texts word for word; only that system's partitions (signatures wiped, entries deleted, space
  left unused), and with the last Windows its reserved and recovery partitions, `\EFI\Microsoft` and its firmware
  entries; then the thin-client-only menu. systemd-boot has no hidden lines: during the one start of a trial its Shift
  menu lists both "Thin Client" lines with their versions (GRUB shows one).
- **Alternatives set aside:** a "remove all" line (owner: no); keeping folder names ("ubuntu") as line names (the owner
  asked for "Windows" or "Linux"); deleting a Windows data partition (D:) with it (not asked; kept).
- **Where:** `rootfs/usr/local/lib/thinclient/tcothers.py` (new), `rootfs/usr/local/sbin/thinclient-remove-system`
  (new), `tcsdboot.py`, `thinclient-stick`, `thinclient-install`, `templates/desktop-grub.cfg`; tests
  `tests/test_thinclient_start_menu.py`; SOP `docs/sop/thin-client-remove-other-system.md`; guide
  `docs/guides/thin-clients.md` §11. AI-assisted by Claude Code.

### Thin client: the vmd driver for disks behind Intel VMD — P270 (owner, 15 December 2026)

- **Why:** a PC with an "Intel(R) Chipset SATA/PCIe RST Premium Controller" showed no disk in the installers ("No disk
  here can take the thin client"): disks behind Intel VMD need the `vmd` driver, which the image did not load.
- **Decision (owner: "add vmd driver to next update"):** `vmd` in the start-up image's module list and in
  `/etc/modules-load.d/thinclient-disks.conf`; a profile can no longer drop `kernel/drivers/pci/controller`. Older RST
  "remapping" (2017 to 2020) has no Linux driver: those PCs still need AHCI in the BIOS (a clearer message is proposed
  separately).
- **Where:** `integrations/thinclient/thinclient.py`, `rootfs/etc/modules-load.d/thinclient-disks.conf`; tests
  `tests/test_thinclient_stick.py`; guide `docs/guides/thin-clients.md` §11. AI-assisted by Claude Code.

### Editor: a large Open dialog with Esc and files changed recently; sheet keys the same on every PC — P275 (owner, 16 December 2026)

- **Why:** the owner's screenshot of the editor's Open dialog (Drive's ⋮ → Open) at about two thirds of the screen,
  closed only by its Cancel bar; and one set of keys for sheets and open files on PCs and thin clients.
- **Decision (owner, "agreed, go"):**
  1. The Open dialog covers about 75% of the screen (87% of its width and height); Esc closes it like Cancel; Cancel
     stays.
  2. Its left pane shows "Files changed recently": the person's last ten changed files, newest first; hidden when
     there are none (first version of P268). Drive records no opens, and its search has no "changed by", so the list
     holds the files the person can reach that changed last (by anyone), of the kinds the editor opens, without the
     file already open; read from Drive's own search; a click opens Drive's own link `/f/<file id>` in a new tab, as a
     pick in the dialog does.
  3. Alt+Home / Alt+End: previous / next sheet (hidden sheets skipped). Alt+↑ / Alt+↓ stay ONLYOFFICE's own (drop-down
     lists, pick from list, a column's filter). ~~Alt+↑ / Alt+↓ for sheets, except Alt+↓ on a filter heading~~ (agreed
     first, replaced the same day by the owner's go on #404: "we can't lose that feature"; Alt+Home / Alt+End checked
     first in real Chromium: the page receives them and stopping them keeps Chrome's home page away). Alt+PageUp /
     Alt+PageDown no longer switch sheets: the editor only posts `{source: 'cloud-editor-keys', type: 'file-tab', step}`
     to the top page, for P277's file tabs. Ctrl+PageUp / Ctrl+PageDown unchanged. The release of Alt after these keys,
     Alt+; and Alt+↑ / Alt+↓ is kept from the editor, so its key tips do not take the next letter. Done in our "Visible
     cells" plugin (1.2.0), not in ONLYOFFICE.
  4. The extra views in a production workbook ("Temporary View 1–4", "View1–5"): checked on the test site whether
     views still multiply (two test people, several openings each, together and apart, across an editor restart):
     they do not; one "Private - <name>" per person and sheet, also in the saved file. The live file's extra views are
     leftovers from before the fixes of 21 and 28 November; removing them needs the owner's word
     (`sheetview_sanitize.py`).
- **Alternatives set aside:** patching ONLYOFFICE's key handling (an upgrade would drop it); a record of opens of our
  own (not asked; "changed" agreed); changing ownCloud Web's code (our overlay script instead, register DRIVE-1).
- **Where:** `integrations/drive/workspace.js` (last block), `integrations/onlyoffice/plugins/visiblecells/scripts/
  sheetkeys.js`; tests `tests/test_drive_open_dialog.py`, `tests/onlyoffice_visiblecells.test.js`; guides
  `docs/guides/office-editor.md`, `docs/guides/visible-cells.md`; register DRIVE-1, OFFICE-9. AI-assisted by Claude Code.

### Thin client: each start uses only the partitions of the device it started from — P274 (owner, 16 December 2026)

- **Why:** the virtual-PC round of 16 December 2026 (case c3) found a stick started on an erase-installed PC running the
  stick's kernel with the PC disk's system, and the stick's data and vault: sticks and the disks "Erase this PC and
  install the thin client only" writes carry the same partition names, and the menus named the system by name
  (`live-media=/dev/disk/by-label/TC_A`; the start-up image mounted `TC_EFI` by name too). Two sticks in at one start
  could mix the same way; the published version does too. Owner: "Into this update" (fixed before the release).
- **Decision:** the loader says which EFI partition it started from (systemd-boot: `LoaderDevicePartUUID`; GRUB:
  `tc_esp=`, read on its own disk, and the kernel from its own disk's slot; the BIOS loader reads the menu of the disk
  the BIOS started); the start-up image takes the slot of that disk (`0032-thinclient-own-device`), the image check
  its `TC_EFI` and other slot there; the running system finds every partition on the disk of the slot it runs from
  (`tcown.py`), never a namesake. Sticks written from the image share partition IDs, so a stick's first good start
  gives its disk new GPT IDs once (removable or USB disks only; a PC's own disk keeps its IDs, which its firmware entry
  uses). The IDs are read at every start, so no menu is rewritten for them; the vault's seal does not use the
  partition table, so PCs stay enrolled. Without the loader's word (a menu from before) the slot is found by name, as
  before. No new screen text.
- **Alternatives set aside:** the partition IDs written into the systemd-boot entries (an entry naming an ID that a
  power cut left unchanged would not start); a per-device ID file read by the start-up image (it would have to mount
  every namesake to read it); renaming the partitions per device (every older start-up image and installer finds them
  by these names).
- **Where:** `integrations/thinclient/rootfs/usr/lib/live/boot/0032-thinclient-own-device` (new),
  `rootfs/usr/lib/live/boot/0031-thinclient-verify`, `rootfs/etc/initramfs-tools/hooks/thinclient-verify`,
  `templates/stick-grub.cfg`, `build_stick.sh`, `rootfs/usr/local/lib/thinclient/tcown.py` (new), `tcsdboot.py`,
  `thinclient-stick`, `thinclient-tailnet`, `thinclient-wifi`, `thinclient-settings`, `thinclient-reset`,
  `thinclient-enrol`; tests `tests/test_thinclient_own_device.py`; guide `docs/guides/thin-clients.md` §12; register
  THINCLIENT-17. AI-assisted by Claude Code.

### Thin client: the two "Remove" lines move from the PC's own menu to the stick's (owner, 16 December 2026)

- **Why:** removing Windows, or the thin client, from the PC's own menu changes the disk the PC is running from; from a
  stick, which with P274 uses only its own partitions, the PC's disk is changed only by these two removals.
- **Decision (agreed table, owner: "agreed. add it to this update"):** a PC with Windows (or Linux) and the thin client,
  started from its own disk: Thin Client · Windows · Make a new stick · Reset this thin client (no "Remove" line). The
  same PC started from a thin-client stick: the stick's usual menu plus "Remove the thin client from this PC" and
  "Remove Windows from this PC" (Linux named as found; one line per system found). A PC without another system next to
  the thin client, or with nothing installed, started from a stick: the stick's usual menu without them. The remove
  screens keep their agreed texts (P266's two warnings and ERASE twice; the desktop's remove screen of #397 for the
  thin client, now from the stick acting on the PC's disk); "Reset this thin client" stays on the PC's own menu; the
  thin-client-only menu is unchanged. Existing installs get the shorter menu when their entries are rewritten at the
  update's first good start. **Replaces** the P265/P266 decisions above on these lines: the PC's own "Remove" lines,
  and the stick's "Remove the thin client from this PC" whenever the thin client was installed on the PC. The GRUB
  stick menu (old BIOS PCs, and the way back on UEFI) has no "Remove" line any more (the thin client is installed next
  to another system on UEFI PCs only).
- **Where:** `rootfs/usr/local/lib/thinclient/tcsdboot.py` (`stick_entries`, `desktop_entries`),
  `rootfs/usr/local/sbin/thinclient-stick` (`sd_wanted`, `grub_extra`), `thinclient-install` (`do_remove`),
  `templates/stick-grub.cfg`, `templates/desktop-grub.cfg`; tests `tests/test_thinclient_start_menu.py`,
  `tests/test_thinclient_install.py`; SOP `docs/sop/thin-client-remove-other-system.md`; guide
  `docs/guides/thin-clients.md` §11. AI-assisted by Claude Code.

### Thin client: nothing beside the Desk; links to the Desk open in the Desk; Alt+PageUp/PageDown between Web tabs — P276 (owner, 16 December 2026)

- **Why:** the owner's photos of a thin client on the published 20261215 version: the Desk bar shrank to the left half
  of the screen while the browser was open, and an ordinary browser window (its own tabs and address bar) showing the
  Desk's Drive was tiled beside the Desk. The support report had no window or link log to say what opened it.
- **Cause (from the code, checked on the virtual PC; see the pull request):** a Desk application opened a place in a new
  window. Chromium opens a page's link to a new window from an app window (the Desk runs as one with the Web app) as an
  ordinary browser window. tcwindow made it full screen; sway ends a full screen as soon as another window gets the
  keyboard (the Web window shown), and the window fell back to sway's default: tiled beside the Desk, which shrank. The
  Web browser could not have loaded the Desk (its sites can never be our domains), so the window was the kiosk's own.
- **Decision (owner's "agreed, go", 16 December 2026):**
  1. The Desk bar always keeps its full width: the Desk is the only window ever tiled. A kiosk window other than the
     Desk floats under the Desk bar before it is made full screen and goes back there when its full screen ends; after
     every window event any window found tiled beside the Desk is placed again (a Web window as the Web app is).
  2. Any window the Web browser opens stays under the Desk bar in our tab strip, never tiled; a site's second window
     opened as an ordinary window is moved into one without tabs or an address bar.
  3. Links to our own ERP open in the Desk: the kiosk's extension loads an address of the Desk (the Desk page or a page
     of the business system) that opened in an ordinary new window in the Desk's own window through its deep links, and
     closes that window; the Web browser's policy refuses the Desk's host, and the Web extension hands such an address
     to the Desk (strip title, thinclient-web-ctl, the kiosk browser).
  4. Alt+PageUp / Alt+PageDown move to the previous / next tab of the Web browser's strip (the tiles, then the sites,
     round), as the Web extension's own keys: sway still has no key binding. Replaces "no extra keyboard shortcut"
     (10 December 2026) for these two keys.
  5. The support report includes the Web app's window and link log: who opened each window and its host, every window
     placed again, every address handed to the Desk; never a title, a path or a page's contents.
- **Alternatives set aside:** a sway rule floating every new window (it would float the Desk too, and sway has no
  criteria for who a window belongs to); a sway key binding for Alt+PageUp/PageDown (it would take the keys from the
  Desk, whose editor uses them for its file tabs, P275/P277); opening a Desk address in place without reloading the
  Desk (needs a change on the Desk page, an ERP release; the Desk reloads to the place for now); keeping the second
  window as an ordinary window (the photos' look).
- **Where:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcwindow.py` (`keep_desk_alone`, `_under_bar`,
  `refuse_fullscreen`, `label`, `desk_path`, `STRIP_TITLE`), `rootfs/usr/local/sbin/thinclient-web-ctl`
  (`open_in_desk`), `rootfs/usr/share/thinclient/web-extension/` (`manifest.json` `commands`, `background.js`,
  `tabs.js`), `rootfs/usr/share/thinclient/consent-extension/background.js` (`deskTarget`, `toDesk`),
  `rootfs/usr/local/sbin/thinclient-consent-host` (`link_line`), `rootfs/usr/local/lib/thinclient/tcsettings.py`
  (`web_policy`, `desk_host`, `desk_origin`), `rootfs/usr/local/sbin/thinclient-support-report`; register
  THINCLIENT-10; tests `tests/test_thinclient_windows.py`; guide `docs/guides/thin-clients.md` (the Web app). No
  manual step: no SOP. AI-assisted by Claude Code.

### Staff faces are registered like workers' faces — P285 (owner, 16 December 2026)

- **Why:** face check-in is for everyone (K6/D3, 2 December 2026), but the phone's people list (`face_people`) showed
  only the workers deployed on a site, from their Field Worker Assignment. A supervisor, an engineer, an HR Exec or a
  project manager is a site member, never assigned as a worker, so nobody could ever register their face. Found on the
  test site on 16 December 2026, when the test HR could not find the test supervisor to register him. Assigning staff
  as workers was set aside: it makes them field-managed (their supervisor marks their attendance), which changes the
  very check-in being tested.
- **Decision (owner's "go", 16 December 2026):** the registrars see the project's staff members in the same list,
  marked `staff`, never themselves; a staff member's face belongs to the site where they serve (the first by name
  when several), so that site's HR Exec registers it and its project manager confirms it, as for a worker. Who may
  register is unchanged (HR Exec of the site, HR Head, admin; an HR person's face by the HR Head or the admin; nobody
  their own; no project manager). The list's `may_enrol` and `face_enrol` share one rule (`registrar_gap`).
- **Not changed:** the phone contract (the change is in `face_service`, not in a call's signature); older apps show
  staff members as workers.

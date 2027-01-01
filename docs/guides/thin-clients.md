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

**The Universal Client** (P235, owner, 13 December 2026): one image for every company. It carries no company; each PC
asks for its company's server address at its first start and shows one approval code; once the company's
administrator approves it, it keeps the company (one code, 15 December 2026; before, it also asked for an enrolment
code or its QR code), then works as below. Section 8 has its workflow, rules and code.

*Status: the stick and the desktop option are built and tried in a virtual PC on the test VM; no real office PC runs
them yet. **Network boot was built and tried out, then retired on 7 December 2026** (section 4).*

## 2. Setting it up from scratch

*With the Universal Client (P235) the image profile is ours and the same for every company (`"universal": true`); the
company's values below go into the company's settings profile only, which `sign_settings.py` signs together with the
enrolment bundle. Section 8 and the SOP "Enrolling a company's thin clients" have the steps.*

1. **Private profile:** copy `integrations/thinclient/profile.example.json` into the operations repository's
   deployment profiles and fill in:
   - `desk_url` (the Desk's own page: https address with `/place_holder`) and, if sign-in, mail, Drive or chat are on another domain, `allowed_hosts`;
     with only the front of the site, signing still works, but the signing tool warns and the business system writes
     `desk_url_front_page` to its Error Log: a static front page can lose the thin client's mark, and the Desk then shows no Browser;
   - `printers` (name, address, model, place for each; give each printer a DHCP reservation first) and
     `default_printer`;
   - `settings.url` and `settings.keyring_b64` (the signed settings file and the public key that signs it), the
     private network's `tailnet.login_server`, and `update_url` (the stick's update address); the guide for the
     private network and the SOP say where each comes from.
2. **Build** on a Linux host with Docker: `sudo integrations/thinclient/build_in_container.sh --profile <profile>
   --out <folder> --cache <cache folder>` (P303: about 5 to 7 minutes when the Debian base is cached; the first build
   of a Debian snapshot makes the base, 10 to 20 minutes; see section 16).
3. **Try** the same commit with the test profile in a virtual PC with Secure Boot on (`qemu_stick_test.sh`), as in
   the SOP.
4. **Make the stick:** `stick_in_container.sh` writes the stick image (with a single-use private-network key per
   stick). It is the one download (P218): it carries the install bundle for office Windows and Linux desktops on its
   TC_INSTALL drive, and its own menu can install the thin client on a PC; the steps are in the SOP.
5. **The PC:** Secure Boot on, a way to start from the USB stick first (the desktop option adds its own boot entry); a
   wired cable or Wi-Fi; a Bluetooth adapter (built in or USB) for the phone sign-in.
6. **Check:** the PC shows the Desk full-screen, a passkey sign-in from a phone works, a test page prints on each
   printer, and after a restart the browser is empty again.
7. **An office PC set up next to Windows** (P305): nothing to set, also on a PC whose Windows encrypts every drive.
   After `install.cmd`, `C:\ProgramData\ThinClient\install-checks.txt` ends with "guard: ok"; a line from
   `boot-guard` in `install-errors.log` means the thin client's data cannot start (the PC then starts Windows by itself):
   run `install.cmd`, Remove, then `install.cmd` again.

## 3. The workflow

- **The first start of a Universal Client** (P235): the PC asks for the company's server address only and shows one
  approval code; the company's administrator approves it (section 8, "One code"; until 15 December 2026 also an
  enrolment code or its QR code, still asked by sticks written from the 20261214 image).
- **Reset this thin client** (15 December 2026): Space (or Shift) at the start, the last menu line, `RESET` typed: the
  company is removed and the first-start page follows (section 8).
- **Every morning:** a person switches the PC on. In under a minute the Desk is on the screen. They sign in with the
  passkey on their phone: the PC shows a QR code, the phone scans it and must be near (Bluetooth).
- **During the day:** only the browser exists. Pages outside the allowed hosts show "blocked by administrator".
  Closing it with Alt+F4 opened a fresh, empty one until 25 December 2026; since then Alt+F4 does nothing (P198, the
  keys of 25 December 2026, section 18.12.6).
- **A sign-in left waiting** (P252, owner 14 December 2026): when the passkey prompt waited longer than the sign-in
  gateway's cookie lives (5 minutes), the gateway's return address answered with an empty 400 and the screen showed
  "HTTP ERROR 400". The thin client's own extension now sends that tab back to the Desk, which starts the sign-in
  again; the sign-in service still has the passkey just used, so the person lands in the Desk without a second prompt.
  At most three times a minute per tab: a sign-in that keeps failing stays on its page, and Alt+Home returns to the
  Desk. The ERP does the same for every browser with its own restart page (see [sign-in](sign-in.md)); this covers
  an ERP that does not carry that page yet.
- **Printing:** the browser's print dialog lists the office printers. A printer that was asleep when the PC
  started is listed but refuses jobs with "The printer has not answered yet"; the PC tries again every
  `printer_retry_seconds` (60) and the printer works as soon as it answers.
- **Leaving:** switching off or restarting the PC ends every session on it and forgets everything.
- **A new image** (security fix, changed printer): the operator builds, tries, and with the owner's go publishes the
  update; a stick installs it into its idle slot and falls back to the good slot if the new one does not start. The
  way back is publishing the previous version again (the SOP).
- **Approving a waiting thin client** (P234): the person at the PC phones the admin and reads the code; the admin
  finds it on the page "Thin clients waiting", types its last six characters and approves (section 4); or the
  administrator types the code on the control server.
- **A PC that does not start:** the table in the SOP, by what the screen shows.
- **Setting a PC up** (P218): plug any current stick into the running PC and run the installer from its TC_INSTALL
  drive (Windows: `install.cmd`; Linux: `linux/install-thinclient.sh`), or start the PC from the stick, hold Space
  (every PC since P249; Shift or Esc also work on an old BIOS PC), and choose "Install on this PC (keep Windows)" (a blank disk, or unallocated space next to an EFI partition). The new PC shows a
  code; an administrator approves it. The installed PC's menu lists every system it has.
- **A new stick from a thin client** (P226): when the downloaded image is lost or a stick is needed in a hurry, an
  administrator starts any thin client's stick holding Space, or holds Space while an office desktop starts (its menu
  is hidden too since P249) and picks "Make a new stick". The screen asks to plug in a USB stick of at least 8 GB,
  shows only the sticks it can write (maker, model, size) and writes the chosen one after YES is typed; it ends on
  "Done. Remove the new stick and press Enter to restart the PC." (P264: the agreed texts, in the module README); the
  PC restarts only once the new stick is out (Enter with it still in shows Done again). At
  its first start the new stick shows its own approval code; a Universal Client shows its enrolment page first (SOP
  "Make a new stick").
- **A stick plugged in before "Make a new stick" asked for it** (P293, owner 17 December 2026, the old PC) is offered
  like any other once the start knows which stick it came from (P274); before, a thin-client stick in at the start was
  always left out and "Enter: look again" only repeated.
- **Checking a PC before installing** (P293, owner 17 December 2026): an IT person starts the PC from a stick holding
  Space, picks "Check PC compatibility to install Thin Client alongside your OS" and reads the result (section 14; SOP [Checking a PC before installing the thin
  client](../sop/thin-client-check-pc.md)). On "All fine" the same session goes on to the install.
- **An old PC turned into a thin client only** (P233, owner 13 December 2026): an operator backs up what the PC's last
  user still needs, starts the PC from a stick holding Space (on every PC since P249) and picks "Erase this PC and
  install the thin client only". The screen lists the PC's internal disks only (model, size, partition table, the
  systems and partitions on each), asks for the disk, quick or full erase and ERASE typed; it erases that disk and
  writes the thin client onto it; on a UEFI PC it puts the disk's boot entry first. The stick is taken out before the
  restart, and the PC then starts from its own disk and shows its own approval code, a Universal Client its enrolment
  page first (SOP
  [Turning an old PC into a thin client](../sop/thin-client-erase-and-install.md)).
- **A PC that already has the thin client** (P218, owner 11 December 2026): the same three ways (the stick started
  with Space held, `install.cmd` in Windows, `linux/install-thinclient.sh` in Linux) show one screen, "Installed: <version> ·
  This stick (or bundle): <version>", with 1 Upgrade (keeps the PC's approval and saved Wi-Fi), 2 Remove (REMOVE typed;
  the PC's own system starts first again) and 3 Cancel. On a PC with BitLocker the stick changes nothing and sends the
  person to `install.cmd` in Windows. A Windows setup removed from the stick leaves its space unallocated: running
  `uninstall-thinclient.ps1` (or `install.cmd`) in Windows afterwards gives it back to C: and puts Fast startup back.

## 4. The rules (logic)

- Thin clients run **Debian 13**, cut down and built by us (owner, 2 December 2026, "debian as recommended";
  decision log). Alpine is the alternative on record.
- **Kiosk only**, "browser in kiosk mode, nothing else" (owner, 2 December 2026): no shell, no console, no login
  prompt, an unprivileged user without a password, the browser's profile wiped at every start.
- **The browser's own pages are blocked too** (P194, owner's go of 11 December 2026). Since Chromium 147 the
  policy's `*` no longer covers them, and on the kiosk's Chromium 156 Ctrl+H, Ctrl+J, Ctrl+Shift+Delete and
  Ctrl+Shift+O opened history, downloads, "clear browsing data" and bookmarks; `chrome://settings`, `policy` and
  `flags` opened too. Each internal scheme is now blocked (`chrome://*`, `chrome-untrusted://*`, `devtools://*`,
  `view-source:*`) and the pages the shortcuts and the menu open are also listed by name, in case a later Chromium
  narrows the scheme entries. Only print preview, its preview pane and the PDF viewer stay open (printing needs them).
  The preview pane (`chrome-untrusted://print`) is now allowed by name: before, `*` refused it and print preview
  stayed on "Loading preview" (seen on the test VM).
  Developer tools stay off (`DeveloperToolsAvailability` 2). Not a page, and still there: Shift+Esc shows the
  browser's task manager (a list only; "End task" is off by policy).
- **No second ordinary browser window** (P194, owner, 11 December 2026: "block it"). Ctrl+N opened a normal window
  with an address bar. The consent extension now closes a new normal window that no page opened (Chromium 156
  reports Ctrl+N's window as "normal" with no opener tab). The Desk's own windows stay: `window.open` with a size
  (print view, sign-in) opens a "popup" window that its page opened, and a link or `window.open` without a size
  opens in the same window. Ctrl+Shift+N opens nothing (private windows are off by policy). Under sway the Ctrl+N
  window is a hidden one (0x0, behind the Desk); the rule closes it too (checked in the test container). Since
  25 December 2026 (P198, section 18.12.6) sway takes Ctrl+N and does nothing, so no window opens at all; the rule stays
  for any other way a normal window could open.
- **Our own extensions load again** (P194, owner's go of 11 December 2026: "go, remove the no-extn rule"). The
  kiosk's policy had `ExtensionInstallBlocklist ["*"]`, and Chromium 156 then refuses every `--load-extension`, our
  consent extension included ("Loading of unpacked extensions is disabled by the administrator"): the consent prompt,
  the return to the Desk from a refused page and the Ctrl+N rule could not run. That entry is replaced by
  `BlockExternalExtensions`. No other extension can arrive: there is no store, the extensions page is blocked,
  Chromium refuses extension files from websites, the profile is empty at every start, and extensions placed by
  other programs are refused. Replaces the "no extensions" rule of 2 December 2026.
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
  Note (P422, 1 January 2027): the code way ("Signing in with a code from the phone", below) skips Chromium's QR step
  for people of our own, as the owner accepted on 1 January 2027 ("yes, the browser's check can go away for code
  sign-ins"). The passkey stays on the phone: the phone app asks for it with the person's finger before it sends
  anything, so this is still a sign-in by the person's phone only. "Show QR" keeps today's step for everybody.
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
  after the person at the thin client allows it, ~~"Support wants to see your screen: Allow / Decline"~~ (the button said
  "Accept" and the text "unless you accept" until the owner's words of 24 and 25 December 2026, P198; the question and the
  banner's texts were replaced on 26 December 2026 by "Get help", section 33); a banner with **End
  now** shows while it runs; declined or unanswered is refused; every request and answer is logged (who, device, when,
  the answer). ~~The tag (`tag:admin` only) and the private network stay the outer gates.~~ (replaced 21 December
  2026, below: the administrator's own sign-in and the private network are the outer gates). Why: the person is the
  lock and it protects their privacy; a password in a disk image would be copied everywhere. Accepted trade-off: nobody
  can look at a thin client nobody is sitting at; for those the answer is a reload of the image.
- **Who looks: a helper, inside their own Desk, through our relay** (owner, 26 December 2026; contract section 17;
  section 34): the person asks for help in the Desk; a manager above them, or an administrator, takes it in the ERP and
  sees the screen in their own Desk; only our relay (`tag:support-relay`) connects to the thin client, for a view the ERP
  allowed, and a page the helper may not open is grey. View only stays the baseline (wayvnc's input disabled, and the
  gate drops keys, clicks and clipboard). UltraVNC Viewer and every other direct viewer are retired. Replaced:
- ~~**Who looks, with what, and view-only**~~ (replaced on 26 December 2026 by the bullet above; owner, 21 December 2026,
  P348; decision log "the support screen is viewed with UltraVNC's viewer"): a signed-in administrator looks, on whatever computer they use; what they reach comes from
  their own sign-in to the private network through the sign-in service (`group:admins`), not from the computer, which
  carries no tag ("dont go by devices. its always the logged user and his previleges"). Administrators view for now; a
  support role with a narrower privilege comes later. The viewer is the UltraVNC Viewer (Windows, "Viewer Only"),
  started with `/viewonly`; TigerVNC's viewer is the alternative. View-only is the baseline ("only the screen is
  shared. remote admin can't operate or execute any commands in the remote session. thats the baseline"); the thin
  client itself refuses keys and clicks (wayvnc with its input disabled) from the next thin-client update, so the
  baseline does not rest on the viewer's switch. Steps: SOP `thin-client-image.md`, "Support with the person's
  consent". **Replaced** 26 December 2026: the helper sees it inside the Desk, no viewer program ([guide](support-help.md)).
- **A support session is view-only** (owner, 21 December 2026: "only the screen is shared. remote admin can't operate
  or execute any commands in the remote session. thats the baseline"). The thin client itself refuses the viewer's
  keys, clicks and pasted text (wayvnc `--disable-input`), so it does not depend on the viewer. See section 20.
- **Who may view: the owner's list in the ERP** (P198; owner, 25 December 2026): from the next thin-client update only
  a person on the list "Who may view screens for support" can view, empty until the owner fills it; a computer joined
  with a tag (`tag:admin` included) can no longer view by its tag alone. The person still allows or declines. This
  replaces "a signed-in administrator looks" (above) for thin clients with that update. See section 32.
- **The image holds no operational values; they come from a signed settings file** (owner, 7 December 2026): the image
  carries only the file's address and the public key that signs it. The Desk, hosts, printers, control server, consent
  rules and update address are in the file, fetched at every start and every few minutes, applied only with a good
  signature, the last good copy kept; a rebuild is needed only for software, the settings address or the signing key.
  The per-device network key is never in the file or the image. A stick keeps its node's state, so the key is used once and removed; a lost or retired
  stick's node is removed by an administrator.
- **A thin client takes a settings file written for a newer version** (P222, owner, 11 December 2026: "we're stuck in
  this eternal build loop"; before: a name the thin client did not know made it refuse the whole file, so new settings
  such as the Web app's sites waited until every thin client had updated). Names it does not know, at the top, inside a
  group or in a printer, are left out and listed in its log line "left out settings this version does not know: …",
  which the support report carries. Every value it does know is checked as before, and a known group of the wrong type
  is still refused. The signing tool (`sign_settings.py`) and the profile check stay strict, so a typing mistake is
  still caught before signing.
- **A spare key for the updates and one for the settings** (P222, owner, 11 December 2026). The image's two keyrings
  hold the key in use and a spare (`update_spare_keyring_b64`, `settings.spare_keyring_b64`); the spares' private
  halves are kept offline by the owner (password manager), never on a server. A file signed by either is accepted. If
  a key in use is lost or leaks, the spare signs the update that puts new keys in the image, and no stick is
  rewritten; that update also takes the old key out.
- **Wi-Fi is chosen from a list and typed once** (owner, 8 December 2026; replaces "typed at every start, kept in
  memory only", 6 December 2026). The page lists the networks in range after switching the card on, and names a card
  that cannot be used instead of an empty list. An accepted network is kept in the stick's vault: sealed to the PC's
  TPM 2.0, or on a PC without one bound to a key made from its hardware IDs. A stick found alone reveals nothing; on a
  PC without a TPM, someone with both the stick and that PC could open it (accepted). The vault now opens early in the
  start (`thinclient-vault.service`), waiting for a TPM the firmware lists. The desktop installer turns off Windows'
  Fast startup, which leaves the Wi-Fi card unusable, and the uninstaller puts it back. Broadcom Wi-Fi firmware is in
  every image.
- **A USB Wi-Fi adapter is switched out of its "driver CD" mode, and named when it has no working driver** (P248,
  owner, 14 December 2026: "yes", for the next update; before: an old office PC with a TP-Link USB Wi-Fi and Bluetooth
  dongle showed no Wi-Fi page, and the enrolment page said "The server could not be reached ... (URLError)"). Many USB
  Wi-Fi adapters first show themselves as a small disk holding their Windows driver; Realtek's is USB ID `0bda:1a2b`.
  The kernel ignores that disk on purpose (its usb-storage list says so, "otherwise usb_modeswitch may fail to switch
  the device into Wi-Fi mode"), so without `usb_modeswitch` the adapter stays a disk without a driver and no Wi-Fi
  card appears. Every image with Wi-Fi now has Debian 13's `usb-modeswitch` and `usb-modeswitch-data`, whose rule for
  `0bda:1a2b` sends the standard eject that switches it; the adapter then comes back as its Wi-Fi self (the TP-Link:
  `0bda:c820`, driver `rtw88_8821cu`, in the image since before). An adapter that still has no working driver (still
  in that mode, or a Wi-Fi driver made for it did not take it) counts as an adapter: the Wi-Fi page shows and says "A
  USB Wi-Fi adapter was found but has no working driver: <USB ID>", the start note (`wifi-start.log`) and the support
  report name it. An adapter for which this system has no driver at all cannot be told from any other USB device and is
  not named (the page then says the PC has no Wi-Fi card).
  Follow-up, same day (the owner's real-dongle test): the Wi-Fi page scans again by itself when it finds no networks (4
  times, 3 s apart, "Looking for Wi-Fi networks…", and "No networks found" only after that); it waits up to 60 s for an
  adapter still being switched or whose driver is starting before it names it; the end of the 20 s start wait looks 5 s
  longer so an adapter re-appearing after its switch is not taken for "no Wi-Fi card"; and the padlock beside a
  network is drawn (the image's fonts have no padlock character). Fixed timings (`SCAN_RETRIES`, `SCAN_RETRY_SECONDS`,
  `ADAPTER_WAIT_SECONDS`, `SWITCH_GAP_SECONDS` in `thinclient-wifi`), not admin settings.
- **No network is said plainly at enrolment** (P248, owner, 14 December 2026). Before it asks the company's server, the
  enrolment page checks that the PC has a way out (a default route). Without one it says "No network. Connect a network
  cable, or choose a Wi-Fi network" with a button to the Wi-Fi page when the PC has a Wi-Fi card it can use; names the
  adapter without a working driver; or says the PC has no Wi-Fi card. It checks again every few seconds, so the
  message goes as soon as a cable is plugged in. "The server could not be reached" (`unreachable`) is kept for a server
  that does not answer while the PC has a network.
- **A saved network is used at the next start without asking** (owner's HP, 9 December 2026: the password was
  saved, but the page asked again at every start). Saved networks go back to iwd before iwd starts
  (`thinclient-wifi-restore.service`, after the vault). A stick with a saved network waits up to 45 seconds instead
  of 20 before it shows the page, and the start page says "Connecting to <network>". The page moves on by itself
  as soon as any network is up. A saved network is written to the stick at once (synced), and each start leaves a
  short note (`wifi-start.log` on the stick's data partition) to find the cause next time.
- **"Connect" is taken once until the answer comes** (1 January 2027, found in the code, never seen on a PC; noted on
  30 December 2026). Before, a double click on "Connect" (or a second press, or Enter, while the first connect was
  still running) sent the password a second time and started a second connect beside the first; when iwd refused that
  second one, the program deleted the network's file while the first was still joining, so the first could fail to
  keep the network. Now the page sends nothing more until the answer comes; a refusal, or "gives no way out", frees
  the button again, and after "Connected" it stays taken while the page moves on. The Wi-Fi program also runs one
  connect at a time (`CONNECTING` in `thinclient-wifi`): a connect that comes while another runs (another copy of the
  page) gets the existing "Already connecting. Wait a moment." at once and changes nothing (no file written or
  removed, nothing sent to iwd). No text was added or changed.
- **The vault opens after the settings, before the Wi-Fi** (P203, 10 December 2026, from the owner's laptop's first
  support report). With a settings address, the private-network settings (`tailnet.json`) are written at start by
  `thinclient-settings.service`, not built into the image. The vault's start checked for that file before it was
  written, so it was skipped at every start; the vault opened only later with the node, after the Wi-Fi had looked
  for saved networks, and the page showed although the network was saved. `thinclient-vault.service` now starts after
  `thinclient-settings.service` (which reads only the last good copy on the disk, no network), so saved networks are
  back before iwd starts.
- **A desktop whose vault file is missing makes it again** (P203 follow-up; owner, 22 December 2026: "read and build in
  this"). Found on a laptop with the thin client next to Windows: its `vault.img` had been moved off TC_DATA by hand
  (20 December 2026), and nothing made it again, so every start ran without a vault: `wifi-start.log` said "vault not
  open, 0 saved network(s) put back", no network was kept, and the node state and the enrolment lay on TC_DATA in the
  clear. Both installers write the file; the start now writes it again when it is missing (`thinclient-tailnet`
  `vault_file_wanted`, `make_vault_file`), and then makes the vault in it as at a first start (sealed to the TPM 2.0,
  or bound to the hardware fingerprint without one). Only when all of these hold, else the start runs as before and
  logs why:
  - an office desktop (`tc_route=desktop`); a stick or a whole-disk PC keeps its vault partition (TC_VAULT);
  - the data folder is mounted from the desktop's own TC_DATA, the partition its start menu names by ID (`tc_data=`);
    never a plugged-in stick's TC_DATA, never any other partition of the PC (Windows' included);
  - no file named `vault.img` is there, whatever its size: an existing file is never replaced;
  - not a weak PC without a TPM 2.0 (P227): such a PC keeps no vault, unchanged;
  - not a trial start (or a start that cannot tell): a vault sealed to a trial that falls back would not open at the
    good start; it is made at the next start that is not a trial;
  - TC_DATA keeps 64 MB free after the 64 MB file (the installers' size), so an update still has room.

  The file is written under a temporary name and renamed when complete, so a stop part-way never leaves a short
  `vault.img`. Once the vault is open, a node state and an enrolment the desktop kept on TC_DATA without a vault
  (`tailscale`, `enrolment`, `enrolment-node.json`) move into it, before the enrolment is read, so the PC keeps its
  approval and its company; the copies on TC_DATA are overwritten with zeros and removed. All or nothing: if the copy
  fails, everything stays on TC_DATA as it was; a vault that already holds any of them is never overwritten. No
  screen text changes: the Wi-Fi page and the approval page are the ones of every PC.
- **Production sticks update themselves** (owner, 9 December 2026: "i need this built into the image now
  regardless"; before: production images had no update address, so every fix meant writing each stick again). Every
  production image carries `update_url` (`https://<vpn host>/thinclient/updates`) and the public key of a key used only
  for updates. A stick fetches the signed list about 10 minutes after a start and every 6 hours, writes a new version
  into its idle slot only when the signature and every checksum match, and falls back to the good slot by itself if
  the new one does not start twice. The settings server serves the updates; nothing else is added. The first image
  with the address still has to be written onto each stick once.
- **Updates continue after a break** (P225; owner, 12 December 2026: "project sites has flaky internet. make the
  download resumable"; before: a broken-off download of about 1.4 GB started again from zero at the next try, so a
  site with a flaky line might never finish one). The idle slot keeps what arrived (`<name>.part`, with
  `.download.json` naming the version and checksums), the next try asks only for the rest (an HTTP range), and a file
  gets its own name only once its signed checksum matches. A run tries five times in a row; then the update service
  exits 5 and systemd continues 15 minutes later. Another version or other checksums clear the idle slot first, as
  before; a server that ignores the range makes the file start over; more bytes than the signed size are refused.
- **Updates fetch only what changed** (P240; owner, 13 December 2026: "yes", to "Should I build delta updates as a
  new item, with full downloads kept as the fall-back?"; before: every update fetched the whole system again, about
  700 MB, even when little had changed, which takes hours at the 512 kbit/s limit). The release also publishes a list
  of the system image's pieces (`filesystem.squashfs.chunks`), and the signed list names it under `chunks` with its
  size and SHA-256. A thin client from P240 on cuts its running image the same way, keeps every piece the new image
  shares with it, and fetches only the others, as byte ranges of the full image already published. The kernel, the
  start-up image and the two bundles are copied from the running slot when they did not change. The whole new image is
  then checked against its signed SHA-256, exactly as after a full download; signature, slots, trial start and fall-back
  are unchanged. Anything that stops the delta way (no list of pieces, one that does not match, a piece that arrives
  changed, a server that does not answer byte ranges) hands over to the full download, which continues from the checked
  start already written, so nothing is fetched twice. A break is continued the delta way at the next try; the same
  rate limit and timeouts apply. Measured on the real releases: the update of 12 to 13 December 2026 (Chromium
  156.0.8078.129 to .149, two packages added, our own changes) fetches 134 MB of the 646 MB image, plus the 40 MB
  start-up image and 7 MB of bundles: about 180 MB instead of 704 MB. From 14 December 2026 the start-up image is
  made with the kernel package's file time, so it is the same while its packages are, and is copied too (a one-package
  update measured 19 MB instead of 59 MB). Each slot keeps how it was fetched
  (`update-fetched.json`), and `thinclient-stick status`, so the support report, shows it: "fetched N MB of M MB".
  Thin clients from before P240 ignore the new entry and fetch the full files from the same paths as before.
- **Every release's stick image can be downloaded again** (P225; owner, 12 December 2026, on keeping each release's
  stick image on the production update server and in the TrueNAS backups; before: the only copies were the build
  folders on the test VM and the owner's own download). With every thin-client release the stick image is built again
  from the released version with its signed list and kept on the settings server (`thinclient-sticks/<version>/` and
  a `latest` link to the newest) and in the protected backup bucket. The settings server serves it at
  `/thinclient/sticks/` only on the private network; the download continues after a break (SOP "Download a stick
  image"). Older versions stay. Copying a used stick is not a way to make a new one: it carries that PC's identity.
- **The stick image is downloaded compressed** (P239; owner, 13 December 2026: "stop the download and do it now /
  should've done it long ago"; before: the raw 6.7 GB `stick.img`, of which about 1.5 GB is data). The release build
  also writes `stick.img.xz` (`stick_xz.py compress`: xz preset 6, multi-threaded, 64 MiB blocks, at most a quarter of
  the host's memory) and keeps it only when it unpacks to `stick.img.sha256`; every stick made with `--signed-list`
  is compressed, any other with `--xz`. The store serves `stick.img.xz`, `stick.img.xz.sha256` (the download),
  `stick.img.sha256` (the unpacked image and a written stick) and `version.txt` (unchanged, one line); a version
  published before P239 keeps its raw `stick.img`. The layout stays full size on purpose (a stick never repartitions
  itself, #347). balenaEtcher and Rufus write the `.xz` directly; on Linux `stick_xz.py write` streams it onto the
  stick and reads the stick back (SOP "Download a stick image and write a stick"). Thin clients never fetch from the
  store, so sticks and desktops in use are not affected; "Make a new stick" writes from the thin client's own files
  and is unchanged.
- **Office desktops update themselves too** (owner, 10 December 2026: "capability for admin to push live upgrades for
  windows efi image too"; before: a desktop was updated only by running a new bundle). A desktop's partition holds two
  slots, `\live` and `\live-b`, with the stick's boot state and fall-back rule, and takes the same published update.
  Publishing the update is the administrator's push for sticks and desktops alike. Why: one way to roll out a fix to
  every thin client, with the version before kept as the way back.
- **The boot files update too** (P222, owner, 11 December 2026: "do you think this could be our last build", then
  "yes add all four, go"; before: shim, grub and the menu were written once with the stick or the install and never
  changed). Each update carries the boot files as a set (`boot.tar`: Debian's signed shim, grub and MokManager, the
  stick's menu, the desktop's menu and the small first menu file, the loader), kept in the slot like `install.tar`.
  Why: Microsoft's 2011 UEFI CA, which signed the shim in use, expired in 2026 and new PCs may trust only its 2023 CA;
  Debian revokes grub versions after flaws (SBAT); and a menu change should not mean writing every stick again.
  - **When:** only after the new version has started well, from the good slot (a timer 7 minutes after a start, after
    the install drive), never while a trial of a slot or of boot files is running; no system update starts while new
    boot files are being tried.
  - **The menu is tried first, as a slot is:** the loader (`EFI/debian/grub.cfg`, rarely changed) reads the menu from
    `EFI/thinclient/boot/current/` and tries a new one from `next/` for two starts (`boot_trial`, `boot_tries` in the
    boot state). A start that worked (the kernel line says `tc_boot=next`) makes it current and keeps the set before in
    `prev/`; two starts without the good mark drop it, `current/` is used again by itself, and that version is not tried
    again (`boot_failed`).
  - **shim and grub only when this PC would start them:** with Secure Boot on, the new shim must be signed by a key in
    the PC's own `db`, must not be in its `dbx`, and grub and MokManager must be signed by the new shim's Debian key; no
    program may be older than the PC's SBAT level. Else they are kept as they are and only the menu moves on (the
    journal says why). They are swapped one by one after the good mark: a new copy beside the old one, synced, then
    renamed over it, shim last; the old ones are kept in `prev/`. A stick has one first-stage file that firmware starts,
    so a shim that passed these checks and still does not start can only be put right by writing the stick again; the
    checks are there so that does not happen.
  - **A stick or desktop from before:** its menu is its `grub.cfg`; the first run moves it to `current/` and puts the
    loader in its place. On a desktop only our files on the PC's EFI partition are touched (`\EFI\thinclient` and our
    `\EFI\debian\grub.cfg`, its first line still the installers' mark), never Windows' or another system's.
- **Larger slots on new sticks** (P222, owner, 11 December 2026): each slot is 2.5 GiB (1.5 GiB before: a slot holds the
  system and the install bundle, about 1.4 GB in December 2026, and Chromium grows each year). The whole image stays
  within an 8 GB stick (the build refuses an image over 7300 MiB). Sticks already written keep 1.5 GiB slots: an update
  that no longer fits says "the idle slot is too small" and such a stick is written again from a current image.
- **The Windows installer upgrades a PC already set up** (owner, 10 December 2026: "allow upgrading to the new image
  if it already has earlier efi image"; before: it refused and asked for an uninstall first, which also cost the PC
  its approval). It writes the new system into the idle slot, replaces the boot files and the menu, and makes the new
  version a trial; the vault (approval, saved Wi-Fi) stays. The installed version it compares with the bundle is the
  one the PC really starts, the good slot in `TC_DATA\grubenv`, not the record (P296 follow-up, owner, 18 December
  2026: a laptop was told "nothing to do" while it started the version before; the bundle's version sat in the other
  slot, its trial fallen back). It is written into the slot not in use again, and the record is put right.
  **A setup that stopped part-way** (P296, owner, 18 December 2026; see "Installer texts and failures" below) can only
  be removed.
  **An empty or damaged note from an earlier try** (P271, owner, 15 December 2026: "you include this in next build",
  after `install.cmd` stopped with "ConvertFrom-Json : Invalid JSON primitive" on a PC whose first try had failed):
  the note (`C:\ProgramData\ThinClient\install.json`) is read safely in both scripts (`Read-Record`). An empty, cut
  or unreadable one is an earlier setup that stopped part-way: the uninstaller's `-Survey` (`Find-Leftovers`) looks
  at the disk for what is certainly ours (a partition labelled TC_DATA or of systemd-boot's type after C:, room taken
  from C: of a setup's size, 1 to 8 GB, our marked boot files, a firmware entry starting `\EFI\thinclient\shimx64.efi`),
  and it is a setup that stopped part-way: since P296 the same one screen as below, Remove or Cancel (P271's "1. Clean
  up and start again" and its list of what was found are replaced). Remove runs the uninstaller, which writes what it
  found as a new note (the damaged one kept as `install.json.damaged`) and undoes it as usual; C: grows back only over
  that TC_DATA or that room; Fast startup is left as it is (how it was is lost with the note). Nothing left: the note
  is set aside and the setup starts again. Run directly with a damaged note, the uninstaller removes what it finds the
  same way.
  **Installer texts and failures** (P296, owner, 18 December 2026, agreed texts; replaces the PowerShell errors and
  the P271 texts above):

  | Situation | On the screen | Next step |
  |---|---|---|
  | A setup stopped part-way (record stage not `done`, or a damaged record with leftovers); Windows, Linux and the stick | "The thin client's setup on this PC stopped part-way. It has to be removed before it can be set up again." then "1. Remove (the PC starts Windows as before)" (Linux and the stick: "...its own system as before") and "2. Cancel"; "Type 1 or 2" | 1 removes it; 2 or anything else: "Stopped. Nothing was changed." Never Upgrade. |
  | A failure before anything changed, or a setup that failed and was undone | "It did not work. Nothing was changed." | Windows: "Run install.cmd again, or tell IT."; Linux: "Run the installer again, or tell IT." |
  | An upgrade that failed | "The update did not finish. The thin client still starts its previous version." | Windows: "Run install.cmd again, or tell IT."; Linux: "Run the installer again, or tell IT." |
  | An upgrade that failed while a larger TC_DATA was being made, after the old one was deleted (P222, Windows only: Linux grows it in place; the version before does not start until it is run again) | "The update did not finish. Run install.cmd again, or tell IT." (owner's text, 18 December 2026) | (in the text) |
  | A removal that stopped part-way, finishing in Windows a removal started from the stick, or the undo of a failed setup | "The removal did not finish. Run it again to complete it." | (in the text) |
  | The stick's "Install on this PC": a disk in the list (P296, owner, 19 December 2026) | "1. QEMU NVMe Ctrl, 43 GB (has Windows)": the model and size, then "(has Windows)", "(has Linux)" or "(has Windows and Linux)" as the start menu finds them (tcothers), "(blank)" for a blank disk; a disk with data but neither system recognised has no bracket yet (its text is not agreed) | its number |
  | The same, the plan line for a disk with free space | "adds the thin client's data (4096 MB) in the free space and uses the PC's start-up partition; nothing else on the disk changes" | |
  | "Erase this PC and install the thin client only": a disk in the list and the last line before erasing | the disk by its model and size ("WDC WD2500, 250.0 GB"), with "partition table:" and "systems:"; no partition lines | |
  | The same, after "EVERYTHING ON THIS DISK IS ERASED, FOR GOOD." and the first ERASE | Remove Windows' second warning (P266), word for word, with the disk's name: "Last check. <disk> and all its files will be erased now. This cannot be undone." "Make sure nothing on <disk> is still needed." "type ERASE again: go ahead · Enter: stop" | ERASE again goes ahead; anything else: "Stopped. Nothing was changed." |

  | "Erase this PC and install the thin client only" fails before anything was written to the disk | "It did not work. Nothing was changed." | |
  | The same fails after the disk was erased (owner, 19 December 2026; `FAILED_AFTER_ERASE`; replaces the placeholder of the same day), also when the PC's firmware does not keep the thin client first in its boot order | "It did not work. The disk has already been erased. Start the PC from the stick again and choose the same line once more." | (in the text) |
  | The same, finished, on a PC started the UEFI way (owner, 19 December 2026; `STARTS_FIRST`; replaces "Boot: firmware boot entry Boot0003 "Thin Client", first in the boot order.") | "The PC now starts the thin client first." The entry's number and name, and how many entries of the erased systems were removed, go to the journal. | take the stick out, Enter |
  | The same, finished, on an old BIOS PC (owner, 19 December 2026: "go, both"; `BIOS_START`; replaces "Boot: started the BIOS way: no firmware boot entry is needed (the BIOS starts the disk from its first sector).") | "Done. If the PC doesn't start the thin client, choose its disk in the BIOS start order." | take the stick out, Enter |
  | The stick's "Install the thin client on this PC": the plan before INSTALL, a disk with free space (owner, 19 December 2026; replaces "in the unallocated space; the EFI partition is used as it is" and "the signed boot files in \EFI\thinclient (systemd-boot), its settings in \loader\loader.conf") | "the thin client's data (4096 MB) in the free space; the PC's start-up partition is used as it is" and "the start-up files on the PC's start-up partition" | INSTALL |
  | The same, while it sets up (owner, 19 December 2026) | the installer's own progress lines only. Not shown, in the log (`install-errors.log` beside the record): the partition tool's and every other tool's own output ("Warning: The kernel is still using the old partition table…", "The operation has completed successfully."), and the line "SHA-256 of SHA256SUMS: …" | |
  | The Linux installer run in the PC's own system, and Windows' `install.cmd` | they keep their fingerprint line ("SHA-256 of SHA256SUMS: … Compare it with the release record, or run again with --sums-sha256 <fingerprint>."); the Linux installer's tools write to its log as from the stick | |

  On both stick screens no device path, serial or partition label is shown: they go to the journal
  (`thinclient-install:` and `thinclient-erase-install:` lines).

  Every on-screen "TC_DATA" says "the thin client's data", and "TC_INSTALL" "the installer stick" (owner, 18 December
  2026), the stick's install screen (its choice of a disk, its install summary and the part-way screen) and the Linux
  dry run's own lines included; the stick keeps "TC_INSTALL drive" where it names the drive a person sees in Windows (a dry run shows its log lines with
  those words; its "would run" lines print the commands as they are); progress lines name no device, drive or folder.
  The logs keep the technical names. What failed, the
  script's line and the record's stage go to `C:\ProgramData\ThinClient\install-errors.log` (Linux: the same name
  beside the record, `/var/lib/thinclient`, or `/run/thinclient-install` from the stick), with the undo's lines and
  the tools' own error output; `install.cmd` sends PowerShell's error stream there too and shows the general text if
  PowerShell stops outside the script. A Linux dry run still shows every detail on the screen. Code: the trap and
  `Show-Failure`/`$phase` in `install-thinclient.ps1`, the trap and `Changing` in `uninstall-thinclient.ps1`
  (`-FromInstaller` hands a failure back), `fail`/`$phase` and `existing_setup` in `install-thinclient.sh`,
  `die`/`finish` in `uninstall-thinclient.sh`, `choose()` in `thinclient-install`.
  **TC_DATA never keeps a drive letter, and BitLocker on it** (P296, owner, 18 December 2026, after a laptop whose
  setup stopped at stage `partition` with TC_DATA still a visible drive: Windows' automatic device encryption began
  BitLocker on it, and every removal then stopped on BitLocker's own locked file in `System Volume Information`):
  the Windows installer makes TC_DATA without a drive letter (`-NoDefaultDriveLetter` before the format), hides it
  right after the format, and mounts it for a step only (`Mount-TcData`, hidden again in `finally` by
  `Hide-TcData`), also when making it larger (P222). The uninstaller reads `Get-BitLockerVolume` on TC_DATA: when
  BitLocker has started there (encrypting, encrypted, paused, decrypting, or locked) it does not wipe it, it deletes
  it as it is (a conversion in progress is paused first) and grows C: back; C:'s own BitLocker is never touched beyond
  the one-restart suspend. Without BitLocker the wipe skips Windows' own folders (`System Volume Information`,
  `$RECYCLE.BIN`) and a file Windows holds open (named in the log).
  **TC_DATA is never a Windows volume; the PC always reaches Windows** (P305, owner, 20 December 2026: "you find the
  fix and include the fix in next build", after a Lenovo IdeaPad Slim 3 whose Windows encrypts every fixed drive
  encrypted TC_DATA with BitLocker; systemd-boot then showed "No loader found" and, with the thin client first in the
  start order, the PC did not reach Windows by itself). *Replaces* the P296 protection above for the setup and the
  upgrade (hidden, no letter, mounted for a step): it left TC_DATA a basic data partition with a drive letter for the
  minutes of the copy, and again at every upgrade and every look at its version.
  - *Why it works:* BitLocker (device encryption, an "encrypt all fixed drives" policy, a person) encrypts volumes
    Windows' mount manager knows, and only a basic data partition becomes one (Microsoft, `PARTITION_INFORMATION_GPT`:
    "Only partitions of this type can be assigned drive letters, receive volume GUID paths ... and be enumerated by
    FindFirstVolume"). A partition of systemd-boot's XBOOTLDR type has no volume: on the Windows 11 24H2 virtual PC it
    is in neither `Get-Volume`, `mountvol` nor BitLocker's `Win32_EncryptableVolume` list, while its partition device
    (`\Device\HarddiskN\PartitionM`) still exists and Windows' FAT driver reads and writes files on it.
  - *The setup:* TC_DATA is made with the XBOOTLDR type (`New-Partition -GptType`), the disk checked after as before;
    `windows/tcdisk.cs` writes its FAT32 file system (Windows' own format refuses such a partition; Microsoft's FAT
    layout, label TC_DATA, a random volume ID; the virtual PC's copy passed Linux's `fsck.fat`), and the files go in
    through `\\?\GLOBALROOT\Device\HarddiskN\PartitionM`, the device found by TC_DATA's byte offset. No drive letter, no
    `Format-Volume`, no type change, at any moment. The upgrade, the look at the running version and making TC_DATA
    larger (P222) work the same way; a TC_DATA set up before P223 (a basic data partition) becomes XBOOTLDR once, at
    its upgrade.
  - *If it happens anyway* (a TC_DATA encrypted before this fix, or anything else that makes it unusable): the
    scheduled task `ThinClientBootOrder` runs the start-order guard (`windows/boot-guard.ps1`, copied to
    `Program Files\ThinClient`, run as SYSTEM at every Windows start, every 15 minutes and whenever BitLocker logs an
    event). It puts the thin client first only while TC_DATA is at its place, XBOOTLDR, not BitLocker (its first
    sector does not read `-FVE-FS-`) and readable as TC_DATA. Otherwise Windows Boot Manager goes first, systemd-boot's
    Windows line (`tc-ow-windows`, the "Windows" line P249 agreed) is written on the EFI partition so systemd-boot
    starts Windows by itself when someone picks "Thin Client" in the firmware's menu, and the finding goes to
    `install-errors.log` once per change. Nothing new is shown on the screen by the guard. Remove (P296) deletes an
    encrypted TC_DATA without a wipe, and a new setup makes it afresh.
  - *The guard reaches PCs set up before P305* (follow-up, 20 December 2026): every run of `install.cmd` on a PC with
    the thin client puts the guard in place and runs it once at once (`Run-Guard`): at the start of an upgrade (before
    anything on the disk changes, so a step that stops still leaves the start order guarded), on "This PC already has
    version ...: nothing to do" (a PC brought to the version by the thin client's own update), and when TC_DATA is
    found encrypted. Before P305 the task put the thin client first whatever it found, which is what kept the laptop
    from Windows.
  - *`install.cmd` on a PC whose TC_DATA Windows encrypted* (follow-up, 20 December 2026; it replaces "an upgrade of an
    encrypted TC_DATA stops with the agreed text", whose words "still starts its previous version" were not true there).
    Found before the choice (`Test-TcEncrypted`: the first sector reads `-FVE-FS-`); the guard runs (Windows first);
    the texts below are agreed by the owner (20 December 2026: "yes"; see section 18.9):

    | Situation | Text shown | What the person can do next |
    |---|---|---|
    | `install.cmd` finds TC_DATA encrypted (before the usual choice) | Windows BitLocker has locked the thin client's data, so the thin client cannot start. This PC now starts Windows. | The usual choice: 1 Upgrade, 2 Remove, 3 Cancel |
    | Upgrade chosen on encrypted TC_DATA | The update cannot go on locked data. To use the thin client again: run install.cmd, choose 2 (Remove), then run install.cmd again. | Remove, then a new setup |

    Upgrade changes nothing more on the disk; Remove and Cancel work as before.
  **Partitions by place, never by number** (P296, 19 December 2026, after a Windows 11 virtual PC lost C: when
  TC_DATA's type was set by its number): both Windows scripts find a partition by its offset, check the whole disk
  before and after every change, and change its type only with diskpart at a number confirmed by its offset; a disk that
  does not look as expected stops the script (the agreed failure text; `LAYOUT:` and both layouts in the log).
  A TC_DATA that Windows or a person gave a drive letter, or that BitLocker protects, is removed too: every letter goes
  first, and when Windows refuses to delete it, diskpart deletes it (`delete partition override`, at the number confirmed
  by the offset), the reason in `install-errors.log`. Its label is read once it is mounted (hidden, Windows names no
  volume for it). `install.cmd` no longer holds `install-errors.log` open while the scripts write to it.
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
  - **The stick's install mode:** "Install on this PC" and "Remove from this PC" in the stick's hidden menu (Space on every PC, P249; Shift or Esc too on BIOS PCs), never
    the default. They start the same signed system with only the install program running: no vault, no network, no
    private network. It works only on a blank disk (a new GPT, an EFI partition, TC_DATA) or on unallocated space next
    to an EFI partition, and never shrinks, resizes or moves a partition; a PC with no room or with BitLocker is sent to
    the installer inside its own system (Windows shrinks C: and suspends BitLocker for one restart). It reuses the Linux
    installer (`--from-stick`), which keeps the record on the PC's EFI partition for the stick's "Remove".
  - **"Make a new stick"** (P226, owner 12 December 2026: "go for it", asked how to make new sticks if the downloaded
    image is lost; offered beside keeping each release's image for download, P225, and set against copying a used
    stick, which would copy its identity). A third line in the stick's hidden menu, and a line in the office desktop's
    menu, never the default. It starts the good slot's signed system with `tc_mode=makestick` (no `tc_slot`): only
    `thinclient-make-stick` runs, on the text screen; the vault, the network, the private network, the support screen
    and report and the kiosk stay off (each of their units says `!tc_mode=makestick`). Its rules:
    - **The new stick is a fresh stick of this version, laid out as `build_stick.sh` makes one** (TC_EFI, TC_A with the
      system, TC_B empty, TC_DATA with an empty Wi-Fi name, TC_VAULT zeroed, TC_INSTALL, TC_BIOS and the start code in
      the protective MBR; 2560 MB slots): the system and its signed list from the running slot, the boot files from
      the slot's `boot.tar`, the install drive from its `install.tar`. Never copied: the vault, TC_DATA, saved Wi-Fi,
      the private-network key, settings, the enrolment. So it starts "verified" and shows its own approval code (a
      Universal Client its enrolment page first), like a stick written
      from the image. Why not a copy of the disk: a used stick carries its identity, and a copy would be a second
      device with the same one (on a PC without TPM 2.0, it could join as the original).
    - **A release stick makes a release stick** (P221 with P226, found when both were tested as one update,
      13 December 2026): when the source slot passed the image check with its signed list and the source is a release
      stick (the slot's `release-stick` mark, or the start-up check found one), the new stick gets the same three marks
      `build_stick.sh --signed-list` writes (TC_EFI's `EFI/thinclient/`, slot A, slot B) and its install drive's
      `live/` gets one, so a slot without its list is refused on the copy as on the original. A test stick makes a
      test stick.
    - **The source is checked first:** the slot's signed list (the start-time image check, `tc-verify-slot`), the boot
      set's and the bundle's checksums, both of the same version as the system, and `boot.tar` and `install.tar` as
      the signed list names them. A slot refused by the check, or damaged boot files, stop it; a slot without a signed
      list (or a system without the key) makes a stick that starts "unverified" until its first update, and the screen
      says so. A version without a boot-file set (before 11 December 2026) cannot make a stick.
    - **Only a removable disk, never the one it started from:** the screen lists every disk; refused, each with its
      reason: the disk this thin client runs from (and the one systemd-boot says it started from), a disk that is not
      removable or USB, read-only, mounted, with sectors other than 512 bytes, smaller than the stick needs, and a
      thin-client stick that was already in when the screen started (two sticks at start share their partition names,
      so the system may have started from either: take it out and plug it in again). The chosen disk is shown with its
      model, size, serial and what it holds; ERASE typed; it is looked up again before writing (same size and serial).
      **Replaced on 15 December 2026 by P264** (the agreed screen, owner: "ok, agreed. add it to next update", after a
      PC started from its own disk was told to take out "a thin-client stick that was in when this screen started", the
      floppy and the PC's own disk were listed, and on another PC the stick it started from, taken out and plugged back
      in, was offered as choice 1, the write failed and the restart crashed): only the sticks that can be written are
      listed (maker, model, size); the stick the PC started from is never listed, counted, written or asked to be
      removed, and is known again by its serial (or its table's ID and size) if it is plugged back in; the PC's own
      disks, the floppy and CD drives are never shown; a stick too small is the only refusal shown ("This stick is too
      small"); the other reasons go to the support report. A thin-client stick that was in at the start is still not
      offered on a PC started from a stick, now without a word. YES typed on "Found: <maker model>, N GB." replaces
      ERASE. Every failure ends on the agreed "Failed" text, never a traceback. The texts are the table in
      `integrations/thinclient/README.md` ("Make a new stick": what the screen says).
    - **Read back:** the boot files, the BIOS loader, the system files and the image check are read again from the new
      stick before it is called ready.
    - **The restart after it** (fixed 13 December 2026, with P233's finding): the screen asked to take out the stick or
      disk the PC started from, then Enter. Since P264 nothing asks for that: "Done" asks to remove the new stick, and
      the PC restarts after Enter (or straight away after Q on the Start screen); the restart below still covers a
      stick taken out anyway. With that stick gone, the kernel restarts the PC (`/proc/sysrq-trigger`:
      sync, read-only, restart), as in P233: `systemctl reboot` hangs once the stick is out, because systemd reads its
      restart units from the stick's system image. With the medium still there (an office desktop, or the stick left
      in), systemd restarts it as before, and the kernel does if systemd refuses or has not restarted the PC within
      90 seconds (`thinclient-install`'s `restart_after`; test `test_thinclient_make_stick.TheRestart`). Install,
      Remove and a stopped "Erase this PC" end with the same request and restart the same way. P264: the kernel
      restart writes bytes with `os.write` only; with the stick gone Python could not load a text codec, and the
      restart stopped with "LookupError: unknown encoding: ascii" (test `TheKernelRestartNeedsNoCodec`).
    - **Noted for the support report:** each run adds a line to `make-stick.log` on this thin client's TC_DATA (time,
      version, the disk's model, size and serial, written or failed and why; the last 200 lines kept); the support
      report sends the last 10 at the next normal start. P296 (18 December 2026): it also notes the start's facts (the
      loader, the start-up image's own-device note, the disk the system runs from with how it is connected, the disks
      in at the start) and, at each look, every disk with how it is connected and why it was or was not offered (a
      look that found the same as the one before adds no lines). Never on the screen.
    - **An office desktop** offers it too; it has no install bundle in its slot, so the new stick's TC_INSTALL stays
      empty until the new stick's first update (it starts, updates and works; Install and Remove need that update).
    - **The start code in the protective MBR** now rides in the boot set (`i386-pc/boot.img`, already set to load
      core.img from sector 34), so a thin client writes it from its own version; a set without it takes it from the
      stick the program runs from, and failing that the new stick starts UEFI PCs only (said on the screen).
  - **"Erase this PC and install the thin client only"** (P233, owner 13 December 2026: "yes build it", after asking for
    a way to give an old PC to the thin client for good; before: an old BIOS PC with an MBR disk could only run from a
    stick left in it, since "Install on this PC" never repartitions and does not install onto MBR disks). A line in
    the stick's hidden menu, never the default, first of the tool lines (systemd-boot `tc-m3-erase`, which sorts above
    "Install on this PC"; GRUB's menu in the same order). It starts the good slot's signed system with `tc_mode=erase`
    (no `tc_slot`); only `thinclient-erase-install` runs, and every unit that stays off for the other tool lines stays
    off (`!tc_mode=erase`). Its rules:
    - **Only an internal disk, never the stick:** the disk this started from (and the one systemd-boot says it
      started from) and every removable or USB disk are not listed at all; loop, optical, RAM and eMMC boot areas are
      not disks. A listed disk that is read-only, mounted (swap included), held by a volume manager or an open
      encryption, has sectors other than 512 bytes, or is smaller than the thin client needs (the same size as a
      stick of this version, about 7 GB) is shown with its reason and has no number.
    - **What is on each disk, looked at read-only:** model, size, serial, partition table (GPT or "MBR (old BIOS
      layout)"), each partition's label, file system and size, and the systems found: Windows (its `Windows\System32`),
      a Linux by the name in its `os-release` (also in a btrfs subvolume `@`), "Windows (BitLocker)" and "the thin
      client" by type; a partition's type alone ("Linux (ext4)", "Windows or Windows files (NTFS)") when nothing more
      is found. The look sets the partition read-only in the kernel first and mounts it without replaying a journal
      (`noload`, `norecovery`, `rescue=nologreplay`), so a stop at any question leaves the disk exactly as it was.
      Encrypted and swap partitions are never opened. Why: the person erasing must see what they erase.
    - **The words:** the disk's number; 1 quick erase (Enter, the default) or 2 full erase; then `ERASE` exactly.
      Any other answer stops with "Nothing was changed". The disk is looked up again before anything is written (same
      size and serial, still allowed).
    - **Quick erase:** `wipefs -a` on every partition and on the disk, zeros over the first and last MiB, a discard of
      the whole disk where it supports one (`discard_max_bytes` above 0), and a new partition table. **Full erase:**
      the disk's own secure discard (`blkdiscard --secure`) where it has one, else zeros over every block (4 MiB at a
      time, the progress, speed and time left on the screen every 5 seconds), then a new partition table. Why both:
      quick is enough for a PC whose disk held nothing confidential and takes minutes; full is for disks that held
      personal or confidential data and takes hours.
    - **The thin client is written by "Make a new stick"'s writer** (`write_stick`, P226): the same source checks,
      the same layout (TC_EFI, TC_A with the system and its signed list, TC_B, TC_DATA with an empty Wi-Fi name,
      TC_VAULT zeroed, TC_INSTALL with the install bundle, TC_BIOS with GRUB's BIOS loader, the start code in the
      protective MBR), the release-stick marks when the stick is a release stick, and the read-back. Nothing of the
      stick's identity or saved state is written: the PC shows its own approval code at its first start (a Universal
      Client its enrolment page first; the screen says which, from `build.json`). TC_INSTALL is
      kept (it is not needed on a PC's own disk) so that the disk is laid out exactly as a stick: every update path
      (the slots, the fall-back, the resumed download, the boot files, systemd-boot on UEFI and GRUB on BIOS, the seal)
      runs unchanged, and the TC_INSTALL refresh never has to add a partition.
    - **A PC's own disk is never repartitioned at a start:** `thinclient-stick install` adds TC_INSTALL to an old
      stick only when the disk is removable or USB (`fixed_disk`), so the first sector and the GPT of an installed
      disk stay as written (the P221 fix's rule, from #347: an old BIOS refused a stick whose protective MBR an
      `sgdisk` at a start had rewritten).
    - **Boot:** on a PC started the UEFI way, `efibootmgr` makes an entry for the disk's `\EFI\BOOT\BOOTX64.EFI`
      (shim, which starts systemd-boot beside it) named after the boot name, puts it first in the boot order, and
      removes the entries that pointed at the erased partitions (Windows Boot Manager on that disk). On a BIOS start
      nothing is needed: the BIOS starts the disk from its first sector.
    - **The stick is taken out before the restart:** the screen waits for the stick to be gone. The thin client finds
      its partitions by their names (`TC_A`, `TC_EFI`, ...), which the disk and the stick share. It then restarts the
      PC through the kernel (`/proc/sysrq-trigger`: sync, read-only, restart): `systemctl reboot` cannot once the stick
      is out, because systemd reads its restart units from the stick's system image (found on a virtual PC: input/output
      errors, and the PC hung).
    - **The start-up image drives a PC's own disk** (found on a virtual PC: live-boot saw no medium on an IDE disk):
      besides the stick's USB, `ahci` and `nvme` drivers it now carries `ata_piix`, `ata_generic` and the common
      IDE/SATA controller drivers of old office PCs (a SATA disk in IDE or legacy mode), eMMC (`mmc_block`, `sdhci`)
      and virtio (`STICK_MODULES` in `thinclient.py`).
    - **Noted:** each run adds a line to `make-stick.log` on the stick's TC_DATA ("erase and install (quick|full):
      version -> disk model, size, serial: written" or "failed" and why), which the stick's support report sends.
    - **Limits:** with a thin-client stick plugged into a PC set up this way, the stick's start may use the PC's
      disk's system (the names are shared, as with two sticks in one PC); the screen then says so and does not offer
      that disk, so such a PC is wiped with another tool before it is set up again. The disk's own serial does not
      count among the PC's hardware IDs (it is the thin client's disk), so a PC with few IDs may be "weak" (P227). A
      PC with only a TPM 1.2, or none, locks its saved state with its hardware IDs, not a TPM seal (P221's accepted
      exception).
  - **One screen for a PC that already has the thin client** (owner, 11 December 2026: "if i boot pc with this key and
    if that pc happens to have thinclient already, it can compare the two and give a choice if the use wants to upgrade
    or remove the installed image and bring the bootloader back to bootable state" and "when usb.key is run within
    windows or linux, it gives the same functionality"; before: the stick removed only setups made from a stick, the
    Linux installer refused a second run, and `install.cmd` upgraded without asking). Started from the stick, inside
    Windows or inside Linux: "Installed: X · This stick: Y", 1 Upgrade, 2 Remove, 3 Cancel. Upgrade writes the new
    system into the slot not in use, checks it, replaces the boot files and the menu, puts the boot entry first (makes
    it again if it was lost) and writes the trial last, so until then the PC starts the version it had; the vault stays,
    so no new approval. Remove asks for REMOVE typed and runs the uninstaller. A setup that stopped part-way gets only
    "it has to be removed", 1 Remove or 2 Cancel (P296, the table above); the same version offers nothing to upgrade.
  - **Every installer keeps a copy of its record on the PC's EFI partition** (`\EFI\thinclient-record\install.json`,
    with where it came from: stick, linux, windows), and the stick finds every setup by it. A setup made before has no
    copy: the stick finds it by our boot files and the TC_DATA ID in our menu, and for one made inside Windows reads
    Windows' own record read-only when C: is not BitLocker-locked (to find the version, and to mark it). Firmware entry
    numbers are taken only from Linux and stick records; for a Windows setup the entry is found by its loader.
  - **A Windows setup removed from the stick** (no Windows running, so no C: to grow): its boot entry, boot files, menu
    and TC_DATA (wiped) go; the space stays unallocated and Fast startup as it is; Windows' record is renamed
    `install.json.removed-from-stick` when the volume can be written (not hibernated, not BitLocker-locked). In
    Windows, `uninstall-thinclient.ps1` (or `install.cmd`, before anything else) then finishes: the task and Windows'
    copy of the entry removed, C: grown back to its old size, Fast startup as it was.
  - **TC_DATA is 4096 MB on a new desktop setup** (P222, owner 11 December 2026: room for two versions as the system
    grows; before: 2048 MB). A disk or C: without room for it, with the size not given by hand, gets 2048 MB, and the
    installer says so. An upgrade makes a smaller TC_DATA 4096 MB where it can: in Windows when it sits right after C:
    and C: can give the room (its files are copied to C: and checked, TC_DATA is deleted, C: shrinks, TC_DATA is made
    again larger, the files go back and are checked, and the menu names the new partition at once; each stage is in the
    record, so running `install.cmd` again picks up a stop part-way, and the uninstaller wipes a copy left on C:); in
    Linux and from the stick only an ext4 TC_DATA with unallocated space right after it, at the same start and ID.
    Otherwise it keeps its size and the installer says so.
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
    Secure Boot stays on (since P223 shim starts systemd-boot instead of grub on these PCs; see "UEFI PCs start
    systemd-boot"); Limine and rEFInd were set aside because they are not Microsoft-signed. The wait and the
    default line are signed settings (`boot_menu.seconds`, 0 to 30, default 0 since P249: hidden until Space is held;
    `boot_menu.default`, `thinclient` or `other`), written into the desktop's boot state; while an update's trial is
    pending the thin client stays the default. ~~The menu shown for 5 seconds at each start~~ (P218, 11 December 2026):
    replaced on 14 December 2026 by P249's hidden menu (below).
- **A desktop finds its own partition by its ID, never by its label** (owner, 10 December 2026, a Windows PC stopped with
  "file /live/vmlinuz not found"). A thin-client stick plugged into the PC has partitions labelled TC_DATA and TC_VAULT
  too; the menu and the system use only the desktop's own, named by its ID on the kernel command line (`tc_data=`).
- **Our own sites may call the sign-in gate's private address** (owner's HP, 10 December 2026: the Drive showed
  "We're having trouble connecting to the login service"). With the sign-in gate (P193) the sign-in host has a
  private-network address on a thin client, and Chromium blocks a public page's call to a private address unless a
  policy allows that page. The browser policy allows exactly the allowed hosts; no other site.
- **The Desk's frames may use that allowance too** (owner's laptop, 11 December 2026: in the Desk, the Drive showed
  "We're having trouble connecting to the login service" and the DMS "The connection is blocked because it was
  initiated by a public page…"; before: only a page shown on its own could call the gate). The Drive and the DMS run
  in frames of the Desk, and Chromium 156 lets a frame use the allowance only when its parent passes it on. The policy
  `LocalNetworkAccessPermissionsPolicyDefaultEnabled` makes frames of the listed sites count as allowed; a site not on
  the list stays blocked, in a frame or not. Chromium's switch that turns the check off for every site
  (`LocalNetworkAccessRestrictionsTemporaryOptOut`) is not used.
- **A support report reaches the server, through the gate only** (owner, 10 December 2026: "the Wi-Fi start log sent to
  the settings server", because the HP's note was on its stick, out of reach). It holds the thin client's own state
  and log lines, never a password or a Wi-Fi network name; the server takes it only from the gate's address and never
  serves it back. Interval: `support.report_minutes` (60, 0 to 1440, 0 = never).
- **The first report comes four minutes after every start, on every image** (14 December 2026: a Universal Client
  never sent one after its update). The interval reaches the timer as a drop-in (`thinclient-support-report.timer.d/
  interval.conf`, from the settings). The drop-in clears the timer's interval with an empty `OnUnitActiveSec=`, and in
  systemd an empty assignment clears every trigger of a timer, its `OnBootSec=` too. A Universal Client carries the
  drop-in in its image, so its timer was left with only "an hour after the last run" and never ran; a company-built
  image wrote the drop-in at start without reloading systemd, so its first run still came. Each drop-in now states the
  start delay again (`REPORT_FIRST_SECONDS` 240 and `PRINTERS_FIRST_SECONDS` 90 in `tcsettings.py`, the same as the
  timers in the image; `tests/test_thinclient_report.py` reads unit and drop-in as systemd does). These delays are
  fixed, not settings. A settings change cannot start a report on an image without this fix: changing
  `support.report_minutes` writes the same kind of drop-in.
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
- **Bluetooth switched off during use comes back by itself** (owner, 1 January 2027: "yes, turn Bluetooth back on by
  itself"; before, only at start). A flight-mode key or anything else that switches a Bluetooth radio switch off by
  software is undone at once: udev starts the same step at every change of the switch
  (`71-thinclient-bluetooth-on.rules`, `ACTION=="change"`).
  - **No fight:** one lift per change. A switch blocked again within 10 seconds of a lift (`AGAIN_SECONDS`; a key held
    down, or the PC's firmware) is left blocked and said once in the journal ("blocked again ... left blocked"); the
    next block after that is lifted again. The change that our own lift makes starts the step too, which then does
    nothing.
  - **A hardware block** (a key or switch the firmware handles, or the firmware setup) cannot be lifted: the journal
    says it once per block, and "hardware block gone" when it ends, then BlueZ is asked to power the adapter.
  - **What a person sees:** nothing new. The line "Bluetooth is off on this PC. Turn it on with its key or switch." is
    proposed for a hardware block, not agreed and not built: the browser's own "Turn on Bluetooth?" prompt is
    Chromium's and has no room for our text, and our one place, the bottom bar of a passkey step
    (`consent-extension/bluetooth.js`, `web-extension/bluetooth.js`), shows only inside a desk of a PC with several
    desks today (`thinclient-consent-host` answers "none" elsewhere).
  - Wi-Fi is not switched back on during use (not decided); it is still switched on at start (`thinclient-wifi`).
  - The step's request to BlueZ to power the adapter takes at most 20 seconds in all from its first call
    (`POWER_LIMIT`), then one more look of 5 seconds (`LAST_LOOK`), inside its unit's 30; a block that comes
    meanwhile is said at its end ("blocked again right after lifting it; left blocked"). Each line goes to the
    journal at once.
  - What the step did per switch is kept in memory for this start (`/run/thinclient-bluetooth-on`). The support
    report's `state:` line says "blocked by software: not lifted, or blocked again right after a lift".
- **The pairing window closes by itself** (owner, 1 January 2027: "a": it closes after 1 second; a try with a slow
  phone follows). BlueZ 5.82 has no `Pairable` setting in `/etc/bluetooth/main.conf`, only `AlwaysPairable` and
  `PairableTimeout`. The image adds `PairableTimeout = 1` under `[General]` of the package's own file (customize.sh,
  images with `bluetooth` on; the rest of the file stays as Debian ships it, and the build stops when the line is not
  there exactly once). Pairing that is turned on normally closes again by itself after about a second. The image also
  turns pairing off once after every start of BlueZ (`thinclient-bluetooth-pairable.service`, pulled in by
  `bluetooth.service` at each of its starts, after a crash too; a oneshot that ends after each run, so the next start
  runs it again; `thinclient-bluetooth-on pairable-off`, which looks for adapters for up to 10 seconds and ends with
  an error when it could not turn pairing off). Phone sign-in does not pair
  (the phone is found over Bluetooth, the rest goes over the internet), so it is not affected. The Bluetooth test run
  checks it: `btpc.sh pairtimeout` turns Pairable on over D-Bus and fails unless it reads off again within 3 seconds,
  and `btpc.sh restartpairing` starts BlueZ again while pairing is on (`btpc.sh killpairing`: BlueZ killed as in a
  crash, then started), after which the step must have run and ended and Pairable must read off
  (`btpc.sh check restart`; in case r with a passkey prompt open); the phone choice
  is still checked by its QR sheet and `getClientCapabilities()`. Finishing a sign-in with a real, slow phone is a
  separate try. PCs that update get it too: the setting and the unit are in the system image, which every update,
  delta or full, replaces whole and checks against its signed SHA-256.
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
- **Every stick also starts old BIOS (MBR) PCs** (P221, owner, 11 December 2026: an old office PC with Windows 7 on an
  MBR disk, 8 GB and a Core 2 Duo did not start from the stick; "its decent enough to run our kiosk so i want to take
  advantage of it", and, offered network boot or a stick that also starts the BIOS way, "i like your idea"). GRUB's
  BIOS loader sits in the gap before the first partition (partition 7, `TC_BIOS`) and reads the same menu and boot
  state as the UEFI way, so there is still one stick image for every PC and updates, trials and the fall-back work
  the same. Such a PC runs from the stick (USB first in its BIOS setup); the stick is not installed onto an MBR disk.
  The hidden menu (Space, Shift or Esc) has one more line there, "This PC's own system", which starts the PC's own disk. Before: the stick
  started only UEFI PCs.
  **BIOS PCs start without Secure Boot:** the PC does not check the stick's start files, so someone with the stick in
  hand could change them unnoticed. On a PC without a TPM 2.0 (most BIOS PCs) the stick's saved state is bound to the
  PC's hardware IDs instead of a TPM seal, which is weaker. The owner accepted both for BIOS PCs (11 December 2026,
  "yes add all four, go"); a seal that records what started, on PCs with a TPM 2.0, is a later item. The support
  report says how each PC started (`start:`) and what holds its vault (`vault lock:`).
- **The vault is sealed to what started the PC** (P224, owner, 12 December 2026, on the remaining start-up gaps: "If
  you want them addressed now, do B and C together ... do this"). Before, the vault was sealed to the TPM's PCR 7 (the
  Secure Boot state) only, so a stick whose start-up files had been changed still opened its saved state and joined as
  ours. Now, on a PC with a TPM 2.0 that systemd-boot starts (P223), it is sealed to PCRs 4, 7 and 9: the boot programs
  and the kernel (shim, systemd-boot, the kernel, each by its signed-file hash), the Secure Boot state, and the
  start-up files with the kernel's command line (measured by the kernel itself). A changed stick then does not open
  its saved state: it starts as a new PC and shows an approval code, which nobody approves (see the SOP, step 14).
  - **What is not in the seal:** the firmware's own PCRs 0 to 3, so a BIOS update of the PC costs nothing; and PCR 5
    (the partition table and systemd-boot's loader.conf, which change at every trial). A Secure Boot database update
    still costs one approval, as before (SOP step 13).
  - **Updates keep the approval:** before the PC restarts into anything new, the stick predicts what that start will
    measure (from the PC's own TPM event log, with the new files' hashes) and adds a seal for it: after an update
    writes its slot (the trial and the fall-back both open), after new boot files are staged (a seal without PCR 7
    when shim itself changes, since a new shim brings its own Secure Boot entries), and at every good start, which
    also drops the seals no start can use any more. When a seal cannot be made, the update or the boot files are held
    and tried again later, so an update never forces an approval.
  - **A safety net for a wrong seal:** if the vault does not open on a trial start (a new version, or new boot
    files), the trial gives way as a failed one and the PC restarts into the good start, whose seal is kept until the
    next good start; the vault is not touched and nobody is asked for an approval (`thinclient-stick giveup`, called
    by the vault helper). The version stays recorded, so the same update is not tried again on that PC; it shows in
    the support report, and a later version is tried as usual. Only a start that is not a trial makes a new vault.
  - **Installers do not re-seal** (owner, 12 December 2026: "yes, accept one approval after manual upgrade"): an
    upgrade made with `install.cmd`, the Linux installer or the stick's own Upgrade replaces the boot files from
    outside the running thin client, so its first start after the upgrade shows one approval code on a PC sealed this
    way; the administrator approves it (SOP step 14). Set aside: installers that only stage the upgrade and let the
    running thin client switch to it and re-seal (about half a day of work). Updates over the network are not
    affected: they re-seal themselves.
  - **When the vault does not open,** the PC never stops on a blank screen: as before, it makes a new vault, starts as
    a new PC and shows the approval page. Saved Wi-Fi networks were in the vault and are chosen again (they stay
    secrets, so they are not kept outside it). The support report's `vault lock:` line names what changed.
  - **Unchanged:** a PC that GRUB starts (BIOS, or a stick not yet moved to systemd-boot) keeps the PCR 7 seal, and a PC
    without a TPM 2.0 the hardware fingerprint (the BIOS exception above). A vault sealed before P224 moves to the new
    seal at its first good start under systemd-boot.
- **A weak PC keeps no vault; a node connected from two machines is an alert** (P227; owner, 12 December 2026: "go,
  narrow P227 to a and b").
  - **A copied stick on another PC already gets nothing:** without a TPM 2.0 the vault's key is made from the PC's own
    IDs, so in another PC it does not open and the copy waits for approval like a new stick. A copy opens only where
    those IDs are read and faked.
  - **Weak PCs:** a PC with fewer than two IDs that tell it from another PC of its model (product UUID, board serial,
    internal disk serial, wired card address; the CPU's identifier no longer counts, every PC of a model shares it)
    keeps no vault. Its node stays in memory, so **every start shows the approval code**, and a Wi-Fi network is not
    saved (a cable is the easier way for such a PC). Its node name ends in `-weak`; the support report says
    `vault lock: none kept`. A vault it had is wiped once the new version is marked good (below). Replaces "a weak PC
    still binds, flagged `-weak`" (7 December 2026): its one or two IDs were too easy to fake.
  - **No wipe on a trial start** (P227 follow-up; owner, 14 December 2026). A weak PC's vault made by an older version
    (which still counted the CPU) is not wiped while the new version is only on trial: the vault is neither opened nor
    touched, and the trial runs as weak, its node in memory (so it shows the approval code). If the trial falls back,
    the old version opens its vault as before and needs no approval. The wipe comes when the new version is marked
    good (`thinclient-stick good` calls `thinclient-tailnet weak-wipe`), or at a start that is not a trial. A start
    that cannot tell whether it is a trial (`thinclient-stick trial` exits 3) wipes nothing. Replaces "a vault it had
    is wiped at its next start" (12 December 2026): a fallback then cost an approval too.
  - **A stick's own serial counts on a stick PC short of IDs** (P227 follow-up; owner, 14 December 2026: "ok, build
    this in the image coming up"; changes (b) above for those PCs). On a PC started from a stick that has fewer than
    two of the four IDs, the USB serial number (iSerial) of the stick it started from is added as `stick_serial`, with
    the same placeholder rules (an all-zero or generic serial does not count). Such a PC is no longer weak: it keeps a
    vault, bound to its IDs and to that stick, so a copy written to another stick (another serial) does not open it and
    waits for approval. It is added only when the PC would otherwise be weak, so a PC that is not weak keeps its
    fingerprint and its vault. Not on a desktop (installed on the PC's own disk) and not on a PC with a TPM 2.0.
    - **A PC that was weak (no vault)** makes a vault bound to the new set at its next start (an approval, once).
    - **A vault an older version bound without the stick's serial** does not open with the new set. During the trial
      of the new version it is kept untouched and the node stays in memory (the trial does not give way, or the new
      version could never take); once the new version is marked good it is wiped (`weak-wipe`), and the next start
      binds a new vault to the new set (one approval). A start that is not a trial makes the new vault at once.
  - **The IDs found are named, never their values** (P227 follow-up, 14 December 2026). Every start logs, and the
    support report shows, one line such as `hardware IDs found: cpu, nic_mac (weak: fewer than two of product_uuid,
    board_serial, disk_serial, nic_mac)`, or `(not weak: 3 of ...)`; on a stick PC the list adds `stick_serial`. Labels only: the report shows a line only when it
    is made of labels, so a serial, UUID or card address never reaches it. It tells an administrator at once which ID
    a weak PC is missing.
  - **The control server alerts on one node connected from two machines at once** (a copy whose IDs were faked, used
    while the original is on): `headscale-duplicate-nodes` reads Headscale's own connection page every minute and,
    when one node has held two or more connections for `HEADSCALE_DUPLICATE_MINUTES` (default 5, 2 to 60; the
    shortest that does not catch a PC whose network dropped and came back), raises a critical alert in the admin's
    inbox naming the node. It removes nothing: the administrator checks and removes the node (SOP).
  - **Set aside:** the settings server checking a fingerprint the thin client would send. Settings and updates are
    public signed files reached over the internet, so the server cannot tell which node asks, and a copier who can
    fake the IDs to open the vault fakes them in a header too. When the original is off, nothing on the network can
    tell a perfect copy from it: the TPM seal (P224) is the protection there, on PCs with a TPM 2.0.
- **The system image is checked at every start, on UEFI and BIOS** (P221, owner, 11 December 2026: "can you chk
  signatures when our thinclients start regardless its on bios or efi"). Secure Boot checks only the boot loader and
  the kernel; nothing checked the start-up image or the system image at start. Now each slot keeps the signed list of
  files its update was checked against (`latest.json` and its signature; a new stick's first slot gets the release's
  own list), and before the system is used the start-up image checks the slot's system, kernel and start-up image
  against it with the update keys built into the image. A slot that does not match is not started: an update's trial
  gives way to the version before at once; a good slot gives way to the other slot when that one checks out; else
  the start is refused and the PC turns off (no shell; see "A refused start" below). A slot without a list (a stick
  written before, or a slot an older system updated) starts "unverified", and its first good start fetches the
  published list and keeps it when it is for that very version and the slot's files match. The check costs a read of the system image (about 650 MB)
  at each start. **Its limit:** the checker is on the stick too, in the start-up image, which Secure Boot does not
  check (on UEFI or BIOS); someone who can write to the stick could replace both. It stops damage and casual changes,
  not a determined attacker with the stick in hand; the TPM seal (P224) is what keeps such a stick out of our network.
- **A refused start** (owner, 31 December 2026: "build the thin client start text and note into the current build";
  **replaces** the screen of the refusal, which showed the technical reason and "This PC is not started from it.
  Write the stick again from the current download, or ask IT."). Whenever the start-up image refuses a start (neither
  slot passes its check, an unsafe start option, the stick's boot partition not found):
  - **The screen** is cleared and shows only: "This PC did not start and will switch off. Turn it on again. If it
    happens again, ask your administrator." The PC switches itself off after two minutes, as before. The checks are
    as strict as before. The sentence comes first; the log line and the note are written after it, on their own, so a
    stick that does not answer while they are written never keeps the screen blank or the PC on. The switch-off
    itself (`poweroff -n -f`) does not wait to write the disks out, because the note syncs its own line.
  - **The reason** goes to the kernel log (and a serial console named on the start line) and into a note for the
    administrator: one line beside the boot state, `EFI/debian/start-refused.txt` on the stick's TC_EFI (an office
    desktop: `TC_DATA/start-refused.txt`), overwritten each time. The start-up image cleans the line itself: tabs and
    line ends become spaces, anything that is not printable ASCII is dropped, and it is cut at 512 characters. Its
    first word is a fixed code: `refused_start_line` (an unsafe start option) or `refused_check` (neither version
    passed its check); a refusal without one (the boot partition not found, when a second try mounts it after all)
    writes the reason alone. Only a plain file is written: a link, a folder or anything else of that name is left
    as it is, and no note is written.
  - **At the next good start** `thinclient-stick good` logs the line ("a start before this one was refused: ...") and,
    when its first word is exactly one of the two codes, asks `thinclient-faults` (root only, on its socket) for one
    fault report to the ERP: `start_failed`, part `start`, mode `none`, and the code alone in its log (at 0 seconds).
    Its time is the note's own (the file's time) when that is not ahead of the PC's clock and not older than 7 days
    (the ERP refuses an older report), else the time of this good start. The service answers only once the report is
    in its queue on TC_DATA, written and synced; only then is the note deleted, so a power cut in between loses
    nothing. A report that is not taken (the service not running, or its queue in memory only on a PC without
    TC_DATA) leaves the note for the next good start. One such report a start, however many good marks run. The
    report goes by itself like every fault report: signed with this start's session key when the ERP counts it (a TPM
    proof, or an approval), so with nobody signed in; without such a key it waits for a Work session's ticket; on
    `403 not_known` it stays queued. A note without a code, or one that is not read, is logged (or not) and deleted,
    and nothing is sent; an empty folder of its name is removed, a folder that is not empty stays (the log says so at
    each good start) until an administrator removes it. A report that cannot be written to the queue (a full
    TC_DATA) is not kept in memory either: the note stays for the next good start. An administrator can also read the
    note with the stick plugged into another PC.
  - **Under which PC, and when:** the report is made by the PC where the stick next starts well, under that PC's name:
    a stick refused on one PC and then started on another is reported by the second. Its time comes from the stick
    and from that PC's clock: when the note's time is later than that clock, or more than 7 days before it, the
    report carries the good start's time instead; a good start whose clock is far off can so send a time the ERP
    finds older than 7 days, and that report is refused (`too_old`) and dropped.
  - **The note is foreign text:** anybody with the stick can write its boot partition. So only `thinclient-stick
    good` reads it, nothing in the start does; a note that is not one line of 1 to 512 printable ASCII characters, or
    is a link or not a plain file, is not read (a line in the log says so) and is deleted all the same; it is never run
    and never shown on the screen. No word, number or length of it reaches the report or the service: only one of the
    two fixed codes, found by an exact match of its first word. Somebody who writes a note can so make one report "did
    not start" with one of those two codes, at most once a start, under the PC's own name.
  - **Not covered:** a stick whose TC_EFI cannot be mounted gets no note (the screen is the same); a start that hangs
    completely, or a stick whose start part is not found, never reaches the check.
  - The fall-back screens before a restart into the other slot ("Going back to the version before.", "Starting the
    other version on this stick (...)") are not changed.
- **Only the listed system starts, and a release stick needs its list** (P221, owner, 12 December 2026: "go 1", after
  the combined build's tests found both gaps). live-boot starts every system layer it finds beside the system image
  (any `*.squashfs`, `*.ext2/3/4`, `*.xfs`, `*.jffs2` or `*.dir`, also in a per-PC subfolder, or what a `*.module`
  file names): now any such file other than the checked image is refused, on every stick, with or without a list.
  Start options that would take a system from elsewhere (`module=`, `plainroot`, `toram=NAME`, `persistence`,
  `fetch=`, `findiso=`, `httpfs=`, `ftpfs=`, `iscsi=`, `netboot=`) stop the start; none of our menus uses them.
  A stick made at release with `build_stick.sh --signed-list` is marked a **release stick** (a file `release-stick` in
  TC_EFI's `EFI/thinclient/`, slot A and slot B; an office desktop installed from it gets the same on TC_DATA,
  `live/` and `live-b/`; an update of a release stick marks the slot it writes). On a release stick a slot without its
  signed list, or a system without our update key, is refused instead of started "unverified"; any one of the marks
  is enough, so deleting a slot's list (and its own mark) no longer gets a changed system started. Test sticks (made
  without a signed list) still start "unverified". **The marks are no lock:** whoever can write the stick can remove
  all of them, as they can change the start-up image itself; they stop the easy way and an accident.
- **UEFI PCs start systemd-boot, not GRUB** (P223, owner, 12 December 2026: "do this", after the GRUB advisories of
  December 2026; **replaces** GRUB as the UEFI loader, which it was from the first image to P222). Debian's
  Microsoft-signed shim now starts Debian's signed systemd-boot (put where shim looks for its second stage,
  `grubx64.efi`), and systemd-boot starts the thin client's kernel, which shim checks. Why: four high GRUB advisories
  were open in December 2026 (its file systems, fonts and network code); systemd-boot reads only FAT and its own small
  files, so they do not apply. Old BIOS PCs keep GRUB (P221), where there is no Secure Boot to protect anyway; the stick
  carries both. The alternative on record is GRUB itself (kept, with SBAT revocations, for BIOS PCs).
  - **systemd-boot's menu is made from the boot state the stick already keeps** (grubenv: the good slot, a trial, a
    boot-file trial): one small file per line in `loader/entries/`, made again whenever that state changes, and
    `loader/loader.conf` (the wait and the default; the editor is off, so nobody changes the kernel line at the PC).
    Lines: `tc-z3-boot-<slot>` new boot files on trial, `tc-z2-trial-<slot>` an update's trial, `tc-z1-good-<slot>` the
    good slot, `tc-z0-grub` GRUB while a PC moves (below), on a stick `tc-m3-erase` "Erase this PC and install the
    thin client only" (P233), "Install on this PC" and "Remove from this PC", and on a stick and a desktop
    `tc-m0-makestick` "Make a new stick" (P226), never the default. The default is the first line whose name matches `tc-z*`.
  - **Trial and fall-back by systemd-boot's own count:** a trial's line is counted (`+2-0` in its name); each start
    spends one try, and a line with none left is never picked by default again, so a version that does not start
    twice falls back to the good slot without anyone at the PC, as GRUB's tries did. The good mark then writes the
    lines again from the new state. A boot-file trial whose line has no tries left is over (`boot_trial` cleared).
  - **Where the files are:** a stick keeps systemd-boot's files on TC_EFI, with each slot's kernel and start-up image
    copied to `EFI/thinclient/slots/<slot>/` (systemd-boot reads only its own partition). An office desktop keeps
    `\loader\loader.conf` on the PC's EFI partition and its lines and slots on TC_DATA, which is FAT32 with systemd-boot's
    XBOOTLDR partition type (Windows mounts it only for as long as the installer writes to it).
  - **The menu:** a stick's stays hidden and the thin client starts at once; **hold Space** while the stick starts to
    see it (before: Shift, which systemd-boot cannot see). Since P249 an office desktop's menu is hidden too (below).
    Windows is listed when it is on the same EFI partition (since P249 as our own line, "Windows"; before, systemd-boot
    listed it itself as "Windows Boot Manager"), and on a desktop every other system's loader there gets a line.
    A system on another disk is not listed (systemd-boot starts only from its own disk; GRUB listed those too); the
    PC's own boot menu (F12 or similar) still reaches it.
- **Space opens the menu on every PC, and the installed menu is hidden** (P249; owner, 14 December 2026: yes, for the
  next update). Replaces P218's installed menu shown for 5 seconds (11 December 2026).
  - **One key everywhere:** hold **Space** while the PC starts, whether it starts from a stick or an office desktop,
    through systemd-boot (UEFI) or GRUB (an old BIOS PC, or a desktop that stayed on GRUB). Shift and Esc still work
    where GRUB is the menu. systemd-boot shows its hidden menu on any key; GRUB's hidden wait shows it only on Esc, F4
    or Shift and otherwise starts the line whose hotkey the key is, so GRUB's first line, the default, is a submenu
    on Space that holds the whole menu: started by the wait it starts the thin client at once, Space opens it, and
    Shift or Esc show the top menu with the same lines (its first line opens the submenu).
  - **The installed menu is hidden by default:** `boot_menu.seconds` is 0 to 30 and its default is 0. At 0
    systemd-boot waits 0 seconds and GRUB a hidden second; the thin client stays the default line. 1 to 30 show the
    menu for that long, as before. A wait of 0 never reaches images from before P249, which allowed 1 to 30 and
    would refuse the whole signed file: the signing tool leaves a value at its default out of the file, so those
    images keep their own 5 seconds until they are updated. A GRUB menu from before P249 (still kept as a boot-file
    set's way back) reads only `menu_seconds`, which is written as at least 1; the new menu reads `menu_wait`.
  - **No "EFI Default Loader" and no "Reboot Into Firmware Interface":** systemd-boot's own lines are off
    (`auto-entries no`, `auto-firmware no`). systemd-boot 257 has no switch for its Windows line alone, so Windows is
    our own line (`tc-ow-windows`, `\EFI\Microsoft\Boot\bootmgfw.efi`, title "Windows"), written by the thin client
    when the EFI partition holds Windows Boot Manager and by the installers from the bundle (`efi/esp-entries/`);
    systemd-boot leaves out a line whose program is not there. With `boot_menu.default` `other` systemd-boot's
    default is `tc-o*`, our other systems' lines, Windows first. A stick never listed Windows (it is not on the
    stick's EFI partition).
  - **A stick or desktop on GRUB moves by an update:** when an update's boot files carry systemd-boot and the PC still
    starts GRUB, the good mark of the start from those boot files writes systemd-boot's menu first, keeps the GRUB in
    use as one more line (`tc-z0-grub`, from `EFI/thinclient/grub/`), makes the first start through systemd-boot a
    trial too, and only then puts systemd-boot in. When a start through systemd-boot reaches the good mark, GRUB's copy
    goes (`sdboot=on` in the boot state). When GRUB is what started instead, systemd-boot did not work on this PC: GRUB
    goes back in as shim's second stage, systemd-boot's files go, and it is not tried again there (`sdboot=failed`).
    Boot files that carry GRUB never replace a systemd-boot in use. A desktop set up inside Linux before P223 (TC_DATA
    in ext4, which systemd-boot cannot read) keeps GRUB (`sdboot=unsupported`). The Windows and Linux installers'
    upgrade moves a GRUB setup the same way.
  - **A boot state with no `sdboot` value** (15 December 2026): when systemd-boot started the PC (`tc_loader=sdboot`)
    but the boot state names no `sdboot` value at all, the PC notes `sdboot=on` and writes systemd-boot's lines, so an
    update's trial line reaches the menu. Before, such a PC kept its update in grubenv only and went on starting the
    version before (safe, but never updated). `failed` and `unsupported` are never overridden. Every installer writes
    `sdboot=on` (or `trial`), so this covers only a boot state written by hand or by a tool outside ours.
  - **Its limit:** the trial covers systemd-boot's menu and the start of the kernel, not systemd-boot itself failing to
    run: a systemd-boot that shim refuses or that stops at once leaves the stick unable to start, as a bad shim would.
    The boot-file checks (Debian's key, SBAT, and on Secure Boot PCs the firmware's db and dbx) run before it goes in,
    and the move was tried in a virtual PC with Secure Boot and Microsoft's keys before release.
- **In-memory boot with Debian's live-boot**, not mkosi: the system stays compressed in memory (decision log,
  "Thin clients: the first image").

### Touchpads behave as on Windows (P247; owner, 14 December 2026)

**Workflow.** Nothing to do on day one: every thin client's touchpad clicks on a tap, scrolls the "natural" way with
two fingers, treats a two-finger tap as a right click and ignores the touchpad while someone types. A company that
wants it otherwise sets `touchpad.tap` or `touchpad.scroll` in its settings profile, the administrator signs a new
settings file (`sign_settings.py`, SOP "The signed settings file") and publishes it; each running thin client takes it
at its next fetch (`settings_interval_minutes`) and the touchpad changes at once, without a restart and without
closing anyone's pages. Mice behave as before whatever is set.

**Logic.**
- *Why:* on a Lenovo laptop a tap did not click and scrolling felt reversed. sway leaves libinput's own defaults in
  place (no tap to click, "traditional" scrolling), and they had never been set. The owner's answer on 14 December
  2026: yes, make touchpads behave as on Windows, with tap and scroll as admin settings.
- *Settings, not fixed:* tap and scroll direction are operational choices (some people prefer them off), so they are
  in the signed settings with Windows' behaviour as the default. Ignoring the touchpad while typing and the two-finger
  right click are fixed: nobody is helped by a palm moving the cursor.
- *Touchpads only:* every command names sway's `input type:touchpad`; mice and other pointers are never set, so a USB
  mouse keeps its scroll direction. (The pointer speed is set for both, fixed in the image: section 20.)
- *Applied live:* a change is sent to the running sway (`swaymsg input type:touchpad ...`) instead of restarting the
  kiosk, which would end the person's session. sway keeps the values for a touchpad plugged in later.
- *Older images:* the signing tool leaves the `touchpad` group out of the file while it holds its defaults. A file that
  carries it is applied by every image with P222 (unknown parts are left out and logged); an image older than P222
  refuses such a file and keeps its last good copy, so set a non-default value only once every thin client runs P222
  or later.

**Code.**
- Defaults (`DEFAULTS['touchpad']`) and the checks (`touchpad_errors`) are in `lib/thinclient/tcsettings.py`; the
  build profile (`thinclient.py`) and the signing tool use the same ones. Refusals: "touchpad.tap must be true or
  false", "touchpad.scroll: "natural" or "traditional"", "unknown touchpad settings: ..." (signing tool and profile).
- `tcsettings.touchpad_commands` makes the sway commands; `files()` writes `/etc/thinclient/touchpad.json` (group
  `touchpad`).
- `lib/thinclient/tctouchpad` reads that file (the defaults when it is missing or refused) and sends one
  `swaymsg -s /run/thinclient-sway/ipc.sock -- input type:touchpad ...` per command. sway runs it at every start
  (`exec` in `sway/config`, as the kiosk user); `thinclient-settings` runs it (as root) when the group changes.
- Tests: `tests/test_thinclient_touchpad.py`.

| Setting | Default | Range | Who changes it |
|:--|:--|:--|:--|
| `touchpad.tap` | `true` | `true` (a tap clicks) or `false` (only a press of the pad clicks) | the company's administrator, in the signed settings |
| `touchpad.scroll` | `natural` | `natural` (as on Windows) or `traditional` (reversed) | the company's administrator, in the signed settings |
| ignored while typing, two-finger tap = right click | on | fixed | nobody (code) |

**Setup checklist.** Nothing for a new company (the defaults are Windows' behaviour). To change it: set the value in
the private settings profile, sign and publish (SOP), then check on one laptop thin client after the next fetch.

### The admin approves a waiting thin client on the page "Thin clients waiting" (P234; owner, 13 December 2026)

**Workflow.** A thin client that waits for an approval shows its code as before, and tells the ERP once a minute that
it is waiting. The person at the PC phones the admin and reads the code on the screen. The admin opens **Thin clients
waiting** (`/thinclient-approvals`; since P369 step 1 under Admin, tab **Thin clients**, section **Thin clients**, where
a waiting one shows "Waiting for approval" with **Approve**; see desk-portal.md, "The Desk's tab row for every
application"), finds the entry with the same code, types the
code's last six characters as the person spells them, and presses **Approve**; the thin client joins within seconds.
An entry nobody expected is **Refused**, and the admin checks for a lost stick. The administrator's typed-code command
(`approve-thinclient.sh` on the control server's host) stays as the fallback. SOP: [Approving a thin
client](../sop/thin-client-approval.md).

**Logic.**
- **Only the admin approves** (owner, 13 December 2026: "mobile phones are personal but thinclients are shared ...
  adding a usb.key to a pc is a one time process ... giving QR is a bad idea. lets just keep this to admin only. is
  sending code necessary? can the admin see code on his panel? user spells out over phone to confirm"). The admin is
  the System Manager role; the built-in Administrator account is refused, as on the Devices page. This replaced the
  first design of the same day (a QR code scanned and signed in the phone app by a role "Approves Thin Clients"),
  which was dropped before it was merged.
- **The typed match decides.** Anyone can plug in a stick and make an entry appear, so the page never approves
  without the last six characters of the entry's code, typed by the admin while the person reads them out. Letters are
  compared without case (spelled over the phone, "capital L" is easily lost; the match picks one of a few waiting
  entries, it is not a password).
- **Where the list comes from:** Headscale 0.29.8 cannot list waiting requests and does not log their codes, so the
  thin client itself sends the ERP its code, node name and the first 32 hexadecimal digits of its private-network
  machine key (public half; the node key is not known before approval) to
  `erpnext_drive_integrations.private_network.waiting.announce` (open to anyone, 300 per address per hour, at most 50
  entries at once). An entry is listed while the PC keeps saying so (it goes once it is silent for three minutes) and
  for `thinclient_waiting_minutes` from its first message; after that it has expired and is not listed again with the
  same code (the person restarts the PC for a new code). Entries are kept in the cache, not the database.
- **What is approved is checked by the control server's answer:** the approval service registers the waiting request
  and checks the device it got: the machine key must start with the announced one (else the device is deleted,
  `key_mismatch`), its name must be the announced name and a thin client's, and it may carry no tag but
  `tag:thinclient` (else undone, `not_a_thin_client`). Only then does it get `tag:thinclient` and an expiry of
  `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (30). Refuse turns the waiting request down on the control server
  (`auth/reject`).
- **The ERP never holds the control server's admin key.** Headscale 0.29.8 has no scoped API keys (every key may do
  everything), so the key stays on the control server's host, in a small service that only approves a waiting thin
  client with `tag:thinclient` or turns a request down. It takes only the ERP's secret (it keeps its SHA-256), only
  from the ERP's addresses over the private network, has its own daily ceiling (`APPROVALS_PER_DAY_MAX`, 100) and
  registers under its own Headscale user (`thinclient-approvals`), which the access policy gives no rights.
- **Approve and Refuse need the admin's key phone** (owner, 13 December 2026: "yes, all approvals need key phone").
  They are private-network changes, held to the presence rule of P196 (owner, 7 December 2026):
  `presence.guard('approve')`, so the key phone and a check-in today, as the Devices page's approve.
- **Every approval and refusal is logged**, and every refused attempt: an Activity Log row "Thin client approval:
  approved: <name>", "... refused: <name>" or "... <code>: <name>", with the person and the time; approvals and
  refusals also go to the admin inbox. The code, the key and the secret are never logged.

**Code.**
- `erpnext_drive_integrations/private_network/waiting.py`: `announce` (guest, POST: `code`, `machine_key`, `name`),
  `waiting_list` (GET), `approve` (POST: `entry`, `last6`), `refuse` (POST: `entry`). Rules without Frappe:
  `private_network/thinclient_approval.py`. The page: `www/thinclient-approvals.html`, `www/thinclient_approvals.py`,
  `public/private_network/waiting.js`.
- `integrations/headscale/thinclient_approval.py` and `systemd/headscale-thinclient-approval.service`: the approval
  service (Headscale README, "The thin-client approval service").
- The thin client's message: `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcwaiting.py` (the thin-client
  pull request of P234).
- Refusal codes: `not_allowed` (not the admin, or the built-in Administrator), `not_available` (not set up),
  `not_a_thin_client`, `too_many_waiting` (the message), `not_waiting`, `entry_expired`, `code_mismatch`, `busy`,
  the presence codes (`phone_only`, `no_check_in`, `signature_needed`, ...), and the service's `unknown_code`,
  `key_mismatch`, `daily_limit`, `approval_service_error`.
- Setting (Phone App Settings, "Thin clients waiting for approval"; the admin changes it):

| Setting | Default | Allowed | What it does |
|:--|:--|:--|:--|
| `thinclient_waiting_minutes` | 30 | 5 to 120 | how long a waiting thin client stays on the page from its first message |

  Site config (deployment profile, not an admin setting): `cloud_thinclient_approval` with `url` (the service, https
  or http on a private address) and `token` (the ERP's secret). The service's own settings are in the Headscale README.
  Fixed in code: six typed characters, three minutes of silence, 50 entries, 300 messages per address per hour.

**Setup checklist.**
1. Install the approval service on the control server's host (SOP, section C): its user, files, key, secret, settings
   and firewall drop-in.
2. Put `cloud_thinclient_approval` in the site's deployment profile and deploy; check that Admin has the tab "Thin clients"
   for the admin (P369 step 1; before, "Thin clients waiting" in the application menu).
3. Check the thin clients' signed settings name the Desk (`desk_url`): they send their message there.
4. Try it: approve a waiting thin client on the page, refuse one, and approve one with the typed code.

- **A sign-in that came back to an empty 400 goes back to the Desk** (P252; owner, 14 December 2026: "build everything
  in one image"). Only a top-level load of `/outpost.goauthentik.io/callback` on https that ended in 400, at most three
  times a minute per tab, like the return from a refused page. The extension's `webRequest` permission may watch that
  one address only (`host_permissions`). Decision log: "A sign-in that waited too long starts again instead of an
  empty 400 (P252, owner, 14 December 2026)" (with the server-side part).

## 5. In the code

`integrations/thinclient/` (README: every setting with its default and range):

| File | What it does |
|:--|:--|
| `rootfs/usr/local/sbin/thinclient-erase-install` | "Erase this PC and install the thin client only" (P233): the disk list (`listed`, `refusal`, `held`), what is on each disk read-only (`systems`, `look_inside`, `found_in`), the words (`choose_kind`, `confirmed`), the erase (`quick_erase`, `full_erase`, `overwrite`), the boot entry (`firmware_entry`), the stick taken out (`wait_for_stick_out`); writes with `thinclient-make-stick`'s `write_stick`; started by `thinclient-install` for `tc_mode=erase`; `thinclient-stick`'s `fixed_disk` keeps an installed disk's partition table as written; tests `tests/test_thinclient_erase.py` |
| `rootfs/usr/local/sbin/thinclient-check-pc` | "Check PC compatibility to install Thin Client alongside your OS" (P293): the facts (`firmware`, `storage`, `disks`, `virtualization`, `memory_mb`, `graphics`, `network`), the result (`decide`, `desk_count`, `screen_lines`), `check-pc.txt` on TC_DATA (`keep`); started by `thinclient-install` for `tc_mode=check`, exit 10 hands over to the install screens; tests `tests/test_thinclient_check_pc.py` (section 14) |
| `rootfs/usr/local/sbin/thinclient-journal`, `rootfs/etc/systemd/system/thinclient-journal.service`, `rootfs/etc/systemd/journald.conf.d/thinclient.conf` | The log kept across restarts on TC_DATA (P296, section 15.1); tests `tests/test_thinclient_journal.py` |
| `rootfs/usr/local/sbin/thinclient-menu`, `rootfs/usr/lib/systemd/system-generators/thinclient-menu-generator`, `thinclient-stick` (`staged`) | The start menu (P296, section 15.2): the one line on the loader's screen, our menu's lines, the tools in the same start, the update from a stick; tests `tests/test_thinclient_menu.py` |
| `rootfs/usr/local/sbin/thinclient-make-stick` | "Make a new stick" (P226): the source check (`check_source`), the refusals (`refusal`), the layout (`write_stick`, `efi_files`, `fresh_state`, `start_code`), the read-back and `make-stick.log` (`note`); started by `thinclient-install` for `tc_mode=makestick`; tests `tests/test_thinclient_make_stick.py` |
| `rootfs/usr/local/lib/thinclient/tcsdboot.py`, `thinclient-stick` (`sd_*`) | systemd-boot on UEFI PCs (P223): its lines from the boot state, boot counting, the move from GRUB with GRUB kept until systemd-boot has started the PC (`sd_move`, `sd_good`), `tc_loader=` on every kernel line (`sdboot`, `grub-efi`, `grub-pc`) |
| `rootfs/usr/local/lib/thinclient/tcwinjob.py`, `rootfs/usr/local/sbin/thinclient-winjob` (+ timer), `windows/boot-guard.ps1` (`Run-Job`) | Windows jobs (owner, 21 December 2026, section 26): a job only Windows can do, by a restart into Windows and back; tests `tests/test_thinclient_winjob.py` |
| `thinclient.py` | Checks the profile (defaults in `DEFAULTS`, ranges in `check_profile`) and renders the files below |
| `build_stick.sh` (P221 part), `templates/stick-grub.cfg` | Partition 7 `TC_BIOS` and GRUB's BIOS loader (core.img in the gap, the start code in the protective MBR, written by hand: no loop device); GRUB's BIOS modules in `EFI/debian/i386-pc`; `--signed-list` puts the release's signed list into slot A; `--pmbr-active` for a BIOS that wants an active entry; the BIOS-only menu line for the PC's own disk |
| `rootfs/usr/local/lib/thinclient/tc-verify-slot`, `rootfs/usr/lib/live/boot/0031-thinclient-verify`, `rootfs/etc/initramfs-tools/hooks/thinclient-verify` | The image check at every start (P221): results `verified`, `unverified` (no list; exit 10, or no key; 11) and `refused` (signature 2, a file 3, the version 4, no list or key on a release stick 5, a system layer the list does not name 6); unsafe start options stop the start; written to `/run/thinclient-verify` (with `release=1` on a release stick) and the log. A refused start (`Tc_stop`, 31 December 2026) shows one plain text and writes its reason into `start-refused.txt` beside the boot state (`Tc_note`); `thinclient-stick good` logs and deletes it (`refused_note`, `refused_read`). Release marks: `build_stick.sh --signed-list`, `thinclient-stick` (update, install drive), both installers |
| `build.sh`, `customize-base.sh`, `customize.sh`, `tcbase.py`, `build_in_container.sh`, `tctools.sh` | The build (P303, section 16): the cached Debian base (mmdebstrap from a pinned Debian snapshot and stage 1, the package-only work), then stage 2 on a copy (our files, kiosk user, masks, initramfs), then the squashfs |
| `rootfs/etc/systemd/system/thinclient-kiosk.service` | sway (P219, in place of cage) and the browser for the user `kiosk`, restarted when it ends |
| `templates/thinclient-browser.template` | The browser's flags; the profile wiped at every start |
| `rootfs/usr/local/sbin/thinclient-printers` (+ timer) | The printer queues from the profile; placeholders that refuse jobs until a printer answers |
| `rootfs/usr/local/sbin/thinclient-wifi` (+ `thinclient-wifi.service`, `thinclient-wifi-restore.service`) | The Wi-Fi page: the card switched on, the list of networks from iwd over D-Bus, one password, the network kept in the vault and put back at the next start; reasons for a card that cannot be used (`REASONS`: `no-card`, `no-driver`, `switched-off`, `not-ready`, and P248's `usb-no-driver` with the USB ID) |
| `rootfs/usr/local/lib/thinclient/tcnet.py` | P248: whether the PC has a network (`default_route`), its Wi-Fi interfaces (`wifi_devices`), a PCI card without a driver (`pci_wifi_without_driver`), a USB Wi-Fi adapter without a working driver by its USB ID (`usb_wifi_without_driver`: `driver-cd` for the IDs in `DRIVER_CD`, the Wi-Fi entries of Debian 13's usb-modeswitch-data; `no-driver` for an interface a Wi-Fi driver of this kernel is made for, by `modules.alias`, that no driver took), one word for the pages (`wifi_state`) and the support report's lines (`adapters_text`; also `thinclient-wifi adapters`) |
| `thinclient.py` (`WIFI_PACKAGES`) | P248: `usb-modeswitch` and `usb-modeswitch-data` in every image with Wi-Fi |
| `rootfs/etc/systemd/system/thinclient-vault.service` | Opens the stick's vault at the start, before Wi-Fi and the node |
| `windows/install.cmd` | One click: the Windows installer as administrator with the build's fingerprint |
| `windows/tcdisk.cs` (`Find`, `Info`, `Volume`, `BitLocker`, `FormatFat32`), `windows/install-thinclient.ps1` (`TcData-Path`, `TcData-Volume`, `New-TcData`, `Format-TcData`, `Copy-Tree`, `Install-Guard`, `Guard-Check`, `Run-Guard`, `Test-TcEncrypted`, `$lockedText`, `$lockedUpgradeText`), `windows/boot-guard.ps1` | P305: TC_DATA made, formatted and written as systemd-boot's XBOOTLDR partition through its partition device, never a Windows volume BitLocker could encrypt; the start-order guard (the task `ThinClientBootOrder`) puts Windows first when TC_DATA cannot start; refusals `LAYOUT:` (no device at TC_DATA's place, another type, a format that would change the disk) and `BITLOCKER:` in `install-errors.log` |
| `rootfs/usr/local/sbin/thinclient-tailnet` (+ `thinclient-tailscaled`, `thinclient-tailnet` services) | The private-network node: state in the stick's vault sealed to the PC's TPM 2.0, join with the single-use key once, the approval page for a moved or expired stick, the VNC firewall rule (P194) |
| `build_desktop.sh`, `templates/desktop-grub.cfg`, `windows/`, `linux/` | An office desktop without a stick: the bundle (built by `build_stick.sh` onto the stick's TC_INSTALL since P218), the menu that finds every system, and the Windows and Linux install and uninstall scripts (P195; SOP "Office desktop without a stick", and its part "A Linux PC": TC_DATA only in unallocated space, never a shrink; `--from-stick` and `--record` for the stick's install mode) |
| `build_stick.sh`, `stick_in_container.sh`, `stick_manifest.py`, `templates/stick-grub.cfg` | The stick image, the one download (P218): partition 6 TC_INSTALL with the bundle, `install.tar` for the update list, the hidden menu with "Install on this PC" and "Remove from this PC" |
| `rootfs/usr/local/lib/thinclient/tcchunks.py`, `stick_manifest.py` (`--no-chunks`), `thinclient-stick` (`fetch_file`, `delta_download`) | Delta updates (P240): the piece index (`filesystem.squashfs.chunks`: pieces start at the compressor's frame marker, at least 64 KiB and at most 4 MiB long), written and signed with the release; the update keeps the running image's pieces, fetches the others as byte ranges, copies unchanged files, checks the whole image, and falls back to the full download (`ways` in `update-fetched.json`: `kept`, `delta`, `delta, then full`, `full`). `python3 tcchunks.py measure OLD NEW` says what an update between two images fetches |
| `rootfs/usr/local/sbin/thinclient-install` (+ `thinclient-install.target`, `.service`) | The stick's install mode on a text screen (P218): lists the disks and what it would do, asks for the disk and the word INSTALL or REMOVE, runs the bundle's Linux scripts; the vault and private-network services carry `ConditionKernelCommandLine=!tc_mode=...` |
| `integrations/headscale/approve-thinclient.sh`, `expire_thinclients.py` | On the control server: approve a waiting stick by its code; thin-client nodes expire after `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (30, 1 to 365) (P194) |
| `rootfs/usr/local/sbin/thinclient-tailnet` (`on_trial`, `cmd_weak_wipe`, `ids_line`, `note_ids`, `STICK_ID`, `stick_serial`, `fingerprint`), `thinclient-stick` (`trial`, `trial_kind`, the end of `good`), `thinclient-support-report` (`hardware_ids`) | P227 follow-up (14 December 2026): a weak PC's old vault is kept untouched during a trial (`/run/thinclient/weak-vault-kept`) and wiped once the start is marked good; `thinclient-stick trial` exits 0 (a trial), 1 (not one) or 3 (cannot tell: nothing is wiped); the IDs found, by label, in the start log and `/run/thinclient/hardware-ids`; the stick's USB serial (`stick_serial`) on a stick PC short of two IDs; tests `tests/test_thinclient_tailnet.py`, `tests/test_thinclient_seal.py`, `tests/test_thinclient_report.py` |
| `integrations/headscale/duplicate_nodes.py` (+ `systemd/headscale-duplicate-nodes.*`) | On the control server, every minute: a critical alert when one node holds two or more connections for `HEADSCALE_DUPLICATE_MINUTES` (5, 2 to 60), naming the node; changes nothing (P227) |
| `rootfs/usr/local/sbin/thinclient-vnc-gate` (+ `thinclient-vnc.service`) | The consent gate on the private-network address only: asks the person, logs, then joins the connection to wayvnc (P194); since 26 December 2026 the "Get help" gate: the ERP's view, the person's click, the relay only (section 34) |
| `rootfs/usr/local/lib/thinclient/tcsupport.py` | P198: ~~who may view, asked of the ERP (CONTRACT.md section 15; guide section 32)~~; since 26 December 2026 the ERP's `view` and `answer` of "Get help" (CONTRACT.md section 17; guide section 34) |
| `rootfs/usr/local/lib/thinclient/tcrfb.py`, `tccover.py` | "Get help": the RFB proxy between wayvnc and the relay (input dropped, Raw only, grey boxes painted in) and what is covered (the Desk's boxes, sway's focus) (section 34) |
| `rootfs/usr/local/sbin/thinclient-vnc` | wayvnc as the kiosk user on a private socket, started by the gate only after consent |
| `rootfs/usr/share/thinclient/consent-extension/`, `thinclient-consent-host` | The prompt and banner over the page, the return to the Desk from a refused page and from the sign-in gateway's empty 400 (P252), and the Ctrl+N rule (our extension, loaded from the image; no other can arrive), and its native-messaging link to the gate |
| `rootfs/usr/local/lib/thinclient/tcsettings.py`, `rootfs/usr/local/sbin/thinclient-settings` (+ two services) | The signed settings file: checks, signature (gpgv), last good copy, serial, what each setting becomes on the PC |
| `sign_settings.py` | Makes and signs the settings file from the profile |
| `rootfs/usr/local/lib/thinclient/tctouchpad`, `sway/config` (`exec`) | P247: the touchpad's tap and scroll direction from the signed settings, sent to sway at every start and when they change |
| `rootfs/usr/local/sbin/thinclient-stick` (+ `thinclient-stick-update`, `thinclient-stick-good`, `thinclient-stick-install`, `thinclient-stick-boot` timers), `templates/stick-loader.cfg`, `templates/desktop-loader.cfg` | The update for sticks and, since 10 December 2026, desktops: fetch the signed list, write the idle slot (a stick's partition, a desktop's `\live` or `\live-b` folder), trial, mark good; `install`: TC_INSTALL from the good slot, partition 6 added to an older stick (P218); `menu`: the desktop menu's wait and default line into its `grubenv` (P218) |
| `stick_xz.py`, `build_stick.sh` (`--xz`), `stick_in_container.sh`, `qemu_stick_test.sh` | P239: the release stick compressed (`compress`), a download checked (`verify`), a stick or a virtual stick written from the `.xz` and read back (`write`). Refusals: "does not match stick.img.xz.sha256: download it again", "unpacks to an image that does not match stick.img.sha256", "cut short", "not a removable (USB) disk", "in use (mounted)", "read-only", "too small", "not a whole disk", "not confirmed: nothing written", and after writing "what was read back does not match" |
| `templates/stick-grub.cfg`, `templates/desktop-grub.cfg` (the submenu on Space), `tcsdboot.py` (`loader_conf`, `other_entries`, `windows_entry`), `thinclient-stick` (`menu_settings`, `menu_state`, `sd_conf`), `tcsettings.py` (`boot_menu.seconds` 0 to 30, default 0), `thinclient.py` (`leave_out_defaults`), `build_desktop.sh` (`efi/esp-entries/`), `windows/install-thinclient.ps1` (`Write-EspEntries`), `linux/install-thinclient.sh` | P249: Space opens the menu on every PC; the installed menu hidden by default (`menu_wait` in the desktop's `grubenv`, `menu_seconds` at least 1 for older menus); systemd-boot's own lines off and Windows our own line |
| `stick_manifest.py` (`--check`, `differences`), `build_stick.sh` (`--signed-list`), `thinclient-stick` (`status`, `mount_point`, `mounted`) | P250: a release stick stops building when install.tar, boot.tar or a system file is not the file the signed list names ("SIGNED LIST MISMATCH: ..."); `status` reads a partition mounted already where it is and reports a boot state it cannot read ("boot state: not read (...)") instead of stopping |
| `rootfs/usr/local/sbin/thinclient-support-report` (+ timer) | The support report, sent through the sign-in gate to the settings server (`/thinclient/reports/<node>/report.txt`); P248: its "Wi-Fi adapters" section (`wifi_adapters`) |
| `integrations/headscale/settings-nginx.conf`, `render.py` (`reports_from`) | The server takes reports by PUT only, from the gate's address only (the proxy's `ipAllowList`), at most 256 KB, never served back |

Settings (all in the private profile; defaults and ranges in the module README): `desk_url`, `allowed_hosts`,
`locale` (section 24), `language`, `timezone`, `keyboard_layout`, `ntp_servers`, `display_scale`, `silent_printing`, `bluetooth`,
`printers`, `default_printer`, `printer_retry_seconds` (60, 15 to 3600), `time_wait_seconds` (15, 0 to 120),
`debian.*`, `firmware_packages`, `extra_packages`, `compression`, `drop_module_dirs`, `boot.*`, `tailnet.login_server`
("" = never joins), `tailnet.hostname_prefix` (`thinclient`), `tailnet.vnc_port` (5900; fixed at 5900 since the "Get help" image, section 34). The operator
changes them through the private profile and a new image; the owner decides on printers, hosts and packages.
**With `settings.url` (P194)** the operational ones (`desk_url`, `allowed_hosts`, `locale`, `language`, `timezone`,
`keyboard_layout`,
`display_scale`, `silent_printing`, `printers`, `default_printer`, `printer_retry_seconds`, `update_url`,
`update_max_kbps`, `tailnet.*`, and the new `support.consent_timeout_seconds` (30, 10 to 120),
`support.max_session_minutes` (60, 5 to 480), `support.report_minutes` (60, 0 to 1440; 0 = no report),
`settings_interval_minutes` (5, 1 to 60), P218's `boot_menu.seconds` (0 to 30, default 0 since P249) and `boot_menu.default`
(`thinclient` or `other`), and P247's `touchpad.tap` (`true` or `false`) and `touchpad.scroll` (`natural` or
`traditional`)) go into the signed file
instead (`sign_settings.py`); a change needs a new signed file, not a new image (SOP, "The signed settings file").
Refusals logged by the thin client: a bad signature, a value out of range, an older serial; the last good copy stays.

A stick moved to another PC, or whose node expired, shows "This stick needs an administrator's approval" and a code;
the administrator approves it with one command (SOP `thin-client-image.md`, steps 8 and 9; owner, 7 December 2026;
an admin screen for it comes with P196).
**P234 (owner, 13 December 2026: "mobile phones are personal but thinclients are shared ... giving QR is a bad idea.
lets just keep this to admin only. is sending code necessary? can the admin see code on his panel? user spells out over
phone to confirm"):** the page is unchanged (the typed code). While it waits, the PC tells the ERP once a minute that it
is waiting (`lib/thinclient/tcwaiting.py`, a form POST to the Desk's address,
`/api/method/erpnext_drive_integrations.private_network.waiting.announce`): its code, its node name and the first 32
hexadecimal digits of its private-network machine key (public half, read from tailscaled's state; the node key is not
known before the approval). The admin's page "Thin clients waiting" lists it; the person at the PC phones the admin and
reads the code; the admin types its last six characters and approves (the ERP's side, the approval service and the SOP
"Approving a thin client" come with their own pull request). The message is not trusted: anyone can send one, and the
admin's typed match decides. It never holds up the page; without a Desk address nothing is sent. The administrator's
command stays as the fallback. A weak PC's node state (P227) is now a file in a root-only folder under `/run` rather
than tailscaled's `mem:`: still memory, still gone at the next start, but readable for the machine key. Tests:
`tests/test_thinclient_waiting.py`.

Tests: `tests/test_thinclient.py`, `tests/test_thinclient_tailnet.py`, `tests/test_headscale_expiry.py`,
`tests/test_thinclient_consent.py`, `tests/test_thinclient_support_help.py` and `tests/test_thinclient_support_rfb.py` ("Get help", section 34; they replace `tests/test_thinclient_support_viewers.py`, P198's owner's list), `tests/test_thinclient_settings.py` (P194), `tests/test_thinclient_stick.py` (updates,
sticks and desktops), `tests/test_thinclient_desktop.py` (the desktop menu and installers), `tests/test_thinclient_report.py`
(the support report), `tests/test_thinclient_touchpad.py` (P247: the touchpad), `tests/test_thinclient_start_screen.py` (the built-in logo), `tests/test_thinclient_install.py`
(P218: TC_INSTALL, its refresh, the install mode, the menu settings; P249: the hidden menus and Space; P250: the signed-list check and `status`), `tests/test_thinclient_sdboot.py` (P223, P249: systemd-boot's lines), `tests/test_thinclient_stick_xz.py` (P239: the
compressed stick image).

**Refusals of the stick's install mode** (each changes nothing): "This stick has no TC_INSTALL partition" (write it
again from a new image); "The stick's TC_INSTALL drive is incomplete" (it is being refreshed: start the stick, wait);
a disk listed with "this PC uses BitLocker", "only N MB unallocated", "not GPT-partitioned", "no EFI partition on this
disk" or "the thin client is already on this disk"; "is no longer blank: not touched"; "The thin client was not found on this
PC". For a PC that already has it: "This PC uses BitLocker: nothing is changed from the stick" (use `install.cmd` in
Windows); "Its TC_DATA partition was not found" (remove it inside its own system); "Nothing to upgrade" (the same
version); a setup that stopped part-way gets only Remove or Cancel (P296). The Linux script's own refusals follow, in its log since P296 (the screen shows the agreed text) ("--from-stick needs
--disk", "is the stick this runs from", "already has a partition labelled TC_DATA", "--upgrade: no thin client set up on
this PC", "--upgrade: the setup on this PC stopped part-way", "does not start at the recorded sector: not touched", "The
partition at the recorded place is '...', not TC_DATA", "TC_DATA has no room for a second version" (remove it and set
it up again: a new setup gets 4096 MB), "The copy of ... on TC_DATA does not match the bundle" (the PC still starts
the version it had)).

**Refusals the Windows installer gives** (each changes nothing; since P296 they are written to `install-errors.log` and the
screen shows "It did not work. Nothing was changed." with "Run install.cmd again, or tell IT."): "-Action Upgrade: the
setup on this PC stopped part-way"; "The record does not say where TC_DATA is" (a record from before partition offsets: same);
"The TC_DATA partition is not at the place the record names" and "The partition at the recorded place is '...', not
TC_DATA" (not ours: nothing is touched); "TC_DATA has no room for a second version"; "The bundle's menu has no place for
the partition's ID: an old bundle?"; "-Action ...: the thin client is not set up on this PC". While making TC_DATA larger
at an upgrade: "The copy of ... on C: does not match: TC_DATA is left as it was"; "The copy of ... on TC_DATA does not
match: run install.cmd again (the files stay on C: until it does)"; "The new TC_DATA partition is not where the record
names it: run install.cmd again". When it cannot grow, it says why and keeps the size ("does not sit right after C:",
"C: cannot give ... MB more", "C: has too little free space to hold its files for a moment").

**Downloads and the way home (P190, 5 December 2026):** a person's downloads are saved into their Drive folder
`Downloads` (see the Desk guide); the browser shows no login box; **Alt+Home** returns to the Desk from any page (the
browser's home page is the Desk). If a page ever fills the screen with no way back, tell the person to press Alt+Home.

## 6. SOPs and related guides

- SOP: [thin-client image](../sop/thin-client-image.md) (build, try, roll out, roll back, a PC that will not start);
  [Turning an old PC into a thin client](../sop/thin-client-erase-and-install.md) (P233).
- SOP: [Enrolling a company's thin clients](../sop/thin-client-enrolment.md) (P235: the company's enrolment, a PC's
  first start with the address and one approval code, the reset, the refusals).
- SOP: [Approving a thin client](../sop/thin-client-approval.md) (on the page, over the phone, or with the typed code; P234).
- SOP: [A thin client's TPM](../sop/thin-client-tpm.md) (P366: reading a PC's TPM, taking its trust away, registering a
  release's starts).
- SOP: [Removing Windows or Linux from a thin-client PC](../sop/thin-client-remove-other-system.md) (P266).
- SOP: [Looking inside a thin client](../sop/thin-client-look-inside.md) (P287: the admins' SSH on the private network,
  by key, and `tc-diag`).
- SOP: [Checking a PC before installing the thin client](../sop/thin-client-check-pc.md) (P293: "Check PC compatibility to install Thin Client alongside your OS" from
  the stick, the result and its reasons, the install in the same session).
- Guides: [Sign-in](sign-in.md) (passkeys), [The Desk](desk-portal.md).
- Work items: P166 (thin clients), P167 (the phone system's server), P48 (branch routers), P195 (office desktops),
  P218 (the stick as the one download and installer), P226 (a new stick from a thin client), P233 (erase an old PC and
  install the thin client only), P235 (the Universal Client), P247 (touchpads as on Windows).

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
- **Daily use:** anyone signed in on a thin client presses "Web" on the Desk bar. The Web window opens below the Desk
  bar, like any other app; it has no bar or buttons of its own. The
  Desk bar stays visible and clickable: another app hides the Web window, which keeps its pages, and "Web" shows it
  again as it was.
- **Its name, "Browser" (owner, 28 December 2026: "lets call this browser app, not web app"; "remove 'Web' above the
  tiles"):** wherever a person reads the app's name on the thin client it says "Browser": the messages the helper
  gives the Desk to show (`thinclient-web-ctl`, `thinclient-web-helper`, `tcweb.py`: "the Browser did not start", "files
  over 100 MB cannot be handed to the Browser", ...) and the extension's name. The tiles have no heading above them.
  Code names, file names, settings keys and log lines keep "web" (`tcweb`, `web.sites`, "the Web app is ready" in
  the log); this guide keeps calling it the Web app. The Desk's own button and menus are the Desk's texts.
- **The name and the time over it, picture B (owner, 28 December 2026: "build all of it, with picture B"):** drawn by
  `tcmark.py` and `thinclient-web-mark` in a layer of our own above the Browser, as fewer, fainter lines: a tile of
  `ceil(width) + 260` by `max(360, ceil(width x 0.342) + 170)` pixels, strength 1 unless the ERP sends another, the
  name as the ERP sends it (with the mail address in brackets for an account without an Employee record: owner,
  28 December 2026, "email is real. why not keep that way?"); the same numbers as the Desk and the Windows client. On a narrow
  Browser one whole name is always to be read (shifted to the middle, then in two lines, then smaller; the Desk's
  rule of 28 December 2026), drawn anew when the area changes. Everything else about it: [The Web app](thin-client-web.md),
  section 7.
- **Tabs (P257):** the top of the Web window is a row of tabs, like the Desk bar: the grid icon (no word since 15 December
  2026, owner: drop "Sites", keep the icon; the name stays as the tooltip) for the tiles of every allowed
  site), then one tab per open site with its icon and name and an ×. A tile, or a site in the Desk's Web menu, opens
  the site as a new tab, or brings its tab to the front when it is already open. A click on a tab switches to it; every
  open site keeps running with its page as it was (a half-filled form, a signed-in page), with no reload. The × (or a
  middle click on the tab) closes that site; the next tab comes to the front. Signing out closes every tab, as before. "Web" pressed while the Web window is in front opens the Desk's Web menu (the sites, "Add a file
  from Drive"); while a Desk menu or dialog is open the Web window is hidden. A file from Drive ("Use in the web
  browser") lands in the Web app's folder, where the site's upload dialog finds it; a download from a site is saved to
  the person's Drive (Personal, Downloads) by the Desk.
- **Back, Forward and Reload in each tab (owner, 28 December 2026: "in each tab, left: back, forward, reload (half
  circle), built like the x"; then "build all of it"):** on the left of every site's tab and every + tab, three small
  pictures: an arrow back, an arrow forward, and a circle with an arrow. Their names (tooltip and screen reader) are
  exactly "Back", "Forward", "Reload"; no other word. They are greyed out when there is nowhere to go (nothing behind,
  nothing ahead, or a + tab without a window of its own yet; opacity 0.35); a click on a greyed one is a click on the
  tab. While the page loads, the Reload picture turns, once a second (still when the person asked for less motion,
  `prefers-reduced-motion`), and a click stops the page; its name stays "Reload". Drawn exactly as the Windows client's
  tabs: one path each (Back `M12 4 6 10l6 6`, Forward `m8 4 6 6-6 6`, Reload
  `M4 10a6 6 0 0 1 10.6-3.9L16 8M16 3.5V8h-4.5`) in a 20 by 20 box, 16 by 16 pixels in a 24 by 24 button with rounded
  corners (6), lines 1.8 wide with round ends, no fill, the row's muted colour. On a tab narrower than 180 pixels only
  the tab in front shows them (without its icon, never narrower than 150 pixels); the x stays on the right. A click on
  them in a tab that is not in front also brings that tab to the front. They act on the window the person sees in that
  tab: the site's second window (a payment or sign-in page) while it is open, else the site's own. On our page for a
  refused address, Back is that page's own Back (the website the tab showed before), greyed out when there is none.
  The page's own keys (Alt+Left, Alt+Right, F5) keep working. In the theme's own colours (`colours.css`), so they fit
  all six colours, light and dark.
  - **How (the code):** Chromium tells an extension nothing of a tab's history, so `web-extension/background.js` keeps
    its own picture of it from the top frame's navigations (`navNote`: a new page drops what was ahead and adds
    itself; a reload, a client redirect and the same address again take the place of the one shown; a back or forward
    step, which Chromium marks `forward_back`, moves to the nearest matching address, else by the step our button
    asked for), kept in session storage as `st.hist` (at most 50 addresses for each of at most 40 tabs, in memory, never
    logged), and the loading state from each tab's status as `st.load`. `tabs.js` draws the buttons from them
    (`navState`, `navButtons`) and asks the worker `{cmd: 'nav', site, act}` with `act` back, forward, reload or stop;
    only our own pages may ask. Back and Forward: `chrome.tabs.goBack` / `goForward` (when Chromium finds nothing, the
    picture is put right); Reload: `chrome.tabs.reload` with `bypassCache: false`, the normal reload, so a page that
    answered a form is never sent again without Chromium's own question; Stop: the worker asks `keys.js` in the
    page's top frame, which calls `window.stop()` (a page still waiting for its first answer from the server may not
    stop). `tabs.css`: the three on the left, a container query for narrow tabs.
  - **Not checked:** on a real thin client and a real Chromium (the history picture, the form question on Reload,
    Stop before the first answer); the picture can be wrong for a page that replaces its address with
    `history.replaceState` (Back then counts one page too many; the page Chromium shows next puts the picture right,
    and a step that finds nothing at all puts it right too).
    Tests: `tests/test_thinclient_web_browser.py`.
- **Keys and windows (P276):** Ctrl+Tab / Ctrl+Shift+Tab (since 25 December 2026, section 18.12.6; Ctrl+PageDown /
  Ctrl+PageUp from 20 December 2026, section 18.12.3; Alt+PageDown / Alt+PageUp before) move to the next / previous tab
  of the strip (the tiles, then the open sites in their order, round). The Desk bar always keeps the screen's full width: nothing is ever placed
  beside the Desk. A window a site opens (a payment or sign-in page) shows under the strip, in its site's tab, without
  tabs or an address bar of Chromium's own. A link to our own ERP, from a site or from a Desk application's "open in
  new tab", opens in the Desk (the Desk loads that place; any app open there starts again), never in a second window
  and never in the Web browser.
- **A + tab for an address (owner, 27 December 2026: "yes, build the + tab and ask admin button"):** a + at the end of
  the tab row opens a tab with a box to type or paste an address; an allowed address opens in that tab, a refused one
  (typed, or reached by a link inside an allowed site) shows our page with "Ask admin to allow". Section 23d. This
  changes "no address bar" below: the person types in our own tab, never in an address bar of Chromium's.
- **Passkeys by phone on a site (owner, 20 December 2026):** when a site in the Web app (or a page in the Desk) asks
  for a passkey, Chromium's own prompt offers "Use a phone or tablet": it shows a QR code, the person scans it with the
  phone that holds the passkey, the phone must be near (Bluetooth), and the site goes on. A site that does not ask for
  a passkey shows nothing new.
- **Ending:** there is no Close. Signing out of the Desk asks about unsaved downloads, then wipes. If the Web browser
  ends by itself (its last window closed, Ctrl+W), the session is wiped once every download is saved, and the next
  "Web" starts a new one. No input in the Web window for `web.idle_minutes`: the Desk gets
  `web.save_seconds` to save, then everything is wiped. A browser restart without the sign-out button deletes unsaved
  downloads at the next start.

**Logic** (each line says who decided it and when; "design" means the P219 design, not an owner decision)

- Who: every user of a thin client (owner, 10 December 2026; a role setting may come later, not in P219).
- Off by default: no sites in the signed settings means no "Web" button, and the kiosk is exactly as before: the Desk
  alone, one full-screen kiosk window (design). An image built before P219 (cage) has no Web app either.
- The Web window opens below the Desk bar like any other app, with no Close or back button; another app hides it (its
  pages kept) and "Web" shows it again (owner, 12 December 2026, P231: "the browser should be opened as any other app
  below the desk bar without needing close or back buttons"). **Replaces** the 11 December 2026 design: two
  workspaces, the Web window on the second with sway's bar holding "← Desk" and "Close".
- The Web window floats above the Desk's window at x 0, y the Desk bar's height, the screen's width and the rest of its
  height; the Desk measures its bar (CSS pixels times `devicePixelRatio`, so the display scale is included) and sends
  it with every "Web" (design, P231). Hidden, it waits in sway's scratchpad.
- With the Web app the Desk runs as an app window (`--app`, the kiosk flags unchanged), out of full screen: sway never
  draws a window over a full-screen one, and a kiosk window out of full screen shows Chromium's tabs and address bar
  (seen in the virtual PC, 12 December 2026); an app window shows neither. Any other kiosk window (a page the Desk
  opened in a new window) is made full screen, so it shows no browser bars, as a new tab of the full-screen kiosk did
  before (design, P231). Without sites the kiosk is unchanged.
- The compositor is sway, in place of cage (owner, 11 December 2026; labwc was the alternative). cage shows one window
  only, so it could not show the Desk and the Web app side by side.
- The Web browser never carries the Desk's session: its sites can never be the Desk's own domains, its allowed hosts
  or the sign-in hosts (refused by the settings check), and it runs as its own user with its own policy and profile
  (design).
- It reaches the internet only: name lookups through the local resolver and `web.ports`; never this machine, the
  office networks or the private network (its firewall rule; the sandbox's address filter is a second layer) (design).
- Thin clients never reach SMB shares or the office network: files reach them through Drive, where people already have
  their department's space (owner, 11 December 2026).
- One window per open site, switched with our own tab strip; never a tab of Chromium's own (no address bar, no
  Chromium tab bar); a site may open one second window, only to an allowed address (payment pages); it shows over its
  site's window, in the same place, belongs to that site's tab, and closing it goes back to the site (owner,
  10 December 2026; tabs: owner, 15 December 2026, P257: "can you keep the tabbed view so a user can switch tabs?").
  **Replaces** "one window; the Desk's Web menu opens a site in it" (P219, 10 December 2026), where switching sites
  reloaded the one window. A page cannot go full screen, so the Desk bar stays reachable (design).
- Switching tabs never reloads: each site is its own window, and the ones behind wait in sway's scratchpad with their
  pages, as the whole Web app does behind another Desk app (design, P257). The strip shows the sites' names and icons
  from the signed settings; the × closes the site's window and its second window (design, P257: the owner asked for an
  × on each tab).
- The tabs need no change on the Desk: its Web menu still lists the sites, and asking for an open site brings its tab
  to the front (design, P257: the change ships in a thin-client update alone, and works with the Desk as it is).
- Any other new window or tab is closed at once: one that no page opened (Ctrl+N, Ctrl+Shift+N, Ctrl+T), from whichever
  window is in front, the site's second window included; only the windows a site opens itself stay, within the rule
  above (owner, 11 December 2026: "block it"). A site the Desk asks for from outside opens as its tab (P257; until
  P257 it loaded in the first window).
- Our own extensions (the Web browser's window rules, the kiosk's consent prompt and the Desk's token) load from the
  image's folders; no extension comes from outside the image (`BlockExternalExtensions`), and the Web Store and the
  extensions page are behind the URL filter. There is no "block every extension" entry, because Chromium then refuses
  our own extensions too (owner, 11 December 2026; with P194's pull request #325).
- PDFs are downloaded (and saved to Drive), not opened (owner, 10 December 2026; `web.pdf_download`).
- The sites' hosts are allowed over secure WebSockets too (`wss://<host>`, each with its subdomains, as the https ones;
  owner, 19 December 2026, for WhatsApp Web, which keeps its session over `wss://web.whatsapp.com/ws/chat`). No
  `ws://`, no other scheme, no other host. `blob:` addresses need no entry: Chromium's URL filter never blocks them.
- Saved downloads stay in the folder until Close or the wipe, so a site can take a file back (owner, 10 December 2026).
- Unsaved downloads are deleted at the next start after a browser restart without the sign-out button (owner,
  10 December 2026).
- Idle: no key or mouse in the Web window for `web.idle_minutes` ends the Web session after the Desk has saved
  the downloads (owner, 10 December 2026). The time counts from the last input. 15 minutes until the session lock,
  60 since (owner, 21 December 2026: "15min is too short. when we're planning a locked session, make it something
  bigger, say 1hr?"; replaced value kept here for the record); see "The session lock".
- No extra keyboard shortcut: the Desk bar switches (owner, 10 December 2026; the Web bar's "← Desk" is gone since
  P231). sway has no key bindings at all: no key switches workspaces, reloads sway, ends it or switches to another
  console (design). **Changed** by P276 (owner, 16 December 2026, "agreed, go"): Alt+PageUp / Alt+PageDown move
  between the Web browser's tabs, the same keys the Desk's editor uses for its file tabs (P275, P277). They are the Web
  extension's own keys (Chromium `commands`), so sway still has no binding and the Desk keeps the keys for itself.
  **Changed** again on 20 December 2026 (owner: "keep Ctrl+Pg.up/down on image to change between tabs of one app"):
  Ctrl+PageUp / Ctrl+PageDown, read by the Web extension's `keys.js` (section 18.12.3); sway still has no binding.
  **Changed** again on 25 December 2026 (P198, the keys of 25 December 2026, section 18.12.6): Ctrl+Tab /
  Ctrl+Shift+Tab, read by the same `keys.js`; Ctrl+\` switches apps. sway's only bindings do nothing (Alt+F4, Ctrl+N).
- The Desk bar always keeps its full width, whatever app runs; any window the Web browser opens stays under the Desk
  bar in our tab strip, never tiled beside the Desk; the kiosk's own windows never tile either (owner, 16 December
  2026, P276, after photos of a thin client on 20261215: the Desk bar on the left half, and an ordinary browser window
  with tabs, an address bar and the Desk's Drive tiled on the right). **Cause found:** a Desk application opened a
  place in a new window; Chromium opens a new window from the Desk's app window as an ordinary browser window; tcwindow
  made it full screen, and sway ends a full screen as soon as another window gets the keyboard (the Web window shown):
  the window then fell back to sway's default, tiled beside the Desk. Now it floats under the Desk bar before it goes
  full screen, and any window found tiled beside the Desk is placed again after every window event (design, P276).
- Links to our own ERP open in the Desk, never in the Web browser (owner, 16 December 2026, P276). The kiosk's
  extension loads an address of the Desk (the Desk page or a page of the business system) that opened in an ordinary
  new window in the Desk's own window, through the Desk's deep links, and closes that window; pop-ups (print view,
  sign-in) and other addresses keep their own window (design: they are not places in the Desk). The Web browser's
  policy refuses the Desk's host; the Web extension hands such an address to the Desk (through the strip's title,
  thinclient-web-ctl, and the kiosk browser) and the Web window is hidden. The Desk reloads to show the place (design:
  the Desk opens deep links only as it loads; opening them in place needs a change on the Desk, left for later).
  **Changed** by P198 (owner, 25 December 2026, "one window, no reload", below): a Desk that announces "open-link"
  opens a page of the business system, or what a link to its own address names, in place, without a reload; the
  reload stays only as the fallback.
- **Links open in the running Desk** (P198; owner, 25 December 2026: links to our own pages open in the running Desk,
  without a reload and without a question; nothing unsaved is replaced). The Desk page and the kiosk extension greet
  each other on the Desk page's own window: the Desk posts `{source: "desk", type: "hello", can: [...]}` at load and in
  answer to the extension's `{source: "thinclient", type: "hello"}` (posted once, only in the Desk's own page), so the
  order they load in does not matter. A message counts only from that window and the Desk's origin. When `can` has
  `"open-link"`, a page of the business system (`/desk/...`, `/insights...`) that opened in a new window is sent as
  `{source: "thinclient", type: "open-link", path: "/desk/..."}`; the Desk answers `{source: "desk", type:
  "open-link", ok: true|false}` and keeps anything unsaved. `ok: false`, no answer within 2 seconds, or no
  `"open-link"` in `can` (a Desk from before): the old way, a reload through the deep link. The extra window closes
  as before. A link to the Desk's own address goes the same way, with its query and fragment (the Desk's team, 25
  December 2026): the Desk only comes to the front and opens what the address names; an older Desk keeps the reload.
  **Links to our other sites** (CONTRACT section 10, the Desk's team, 25 December 2026; for example Mail to a Drive
  file, Chat to the Drive): an https address whose host is one of our own (`own_hosts` in the extension's
  `desk.json`, from `tcsettings.own_hosts`: the Desk's host and `allowed_hosts` without "*.", each with its
  subdomains, as in the Desk window's allow list, then `media.hosts`) is sent as `{source: "thinclient", type:
  "open-link", site: "https://files.example.com", path: "/f/123"}` (`site` the exact origin, a port only when the
  address has one; `path` with its query and fragment). `ok: true`: the window closes. An answered `ok: false` means
  no app of this person shows it: the window closes and the Desk is not reloaded (the Desk will say so once its text
  is agreed). No answer within 2 seconds, or no `"open-link"`: the window stays, as before, and is not asked again.
  Pop-ups (print view, sign-in) are never sent.
- **Reload keys do nothing in the Desk window** (P198, the keys of 25 December 2026): F5, Ctrl+R, Ctrl+F5 and
  Ctrl+Shift+R (and F5 with any other modifier, which reloads too) are cancelled in every frame of every page of the
  kiosk browser, frames without an address of their own included. The Web window keeps them (other sites).
- **A page the thin client may not open: the window closes, the Desk says so** (P198; owner, 25 December 2026: the
  way out now that Alt+F4 does nothing; the text "That page is not allowed on this thin client.", owner: "yes, use
  that text"). Only a refusal of a window's top frame counts (Chromium's `net::ERR_BLOCKED_BY_ADMINISTRATOR`); a
  refused frame inside a page closes nothing.
  - Kiosk browser: a window or tab the Desk opened that never showed an allowed page closes; one that already showed
    a page goes back (at most three times a minute, then it closes). The Desk's own window never closes: a refused
    page there goes back to the Desk's address, as before. Replaces sending every refused tab to the Desk's address,
    which made a second Desk in the extra window.
  - Web window: a site's tab (opened from the Desk's menu) that never showed an allowed page closes with its site; a
    tab that already showed a page goes back (the site's second window too, which closed before); a second window
    that never showed a page closes without a text (a site opened it, not the Desk). The strip never closes.
  - The Desk is told `{source: "thinclient", type: "blocked"}` (no address) when its `can` has `"blocked"`; it shows
    "That page is not allowed on this thin client.". A Desk that does not announce it gets nothing: the window closes
    without a text. From the Web window the message travels the way any address of the Desk does (the strip's title,
    `thinclient-web-ctl`, which brings the Desk to the front, and the kiosk browser) as the mark
    `/.thinclient/blocked`, which the kiosk extension never loads: it closes that window and tells the Desk.
  - Chromium's own print preview (Cancel, Esc) is unchanged: it is not a page, no script of ours runs in it, and the
    print view's window has shown an allowed page, so a refusal inside it never closes it.
  - Each closed window is logged as `thinclient-links` (a fixed text and the Desk's host only).
  - Checked with the extensions' tests in Node against a fake browser only. Not checked yet on a real thin client:
    that Chromium 156 does not reload on the cancelled keys in every kind of frame (the PDF viewer is Chromium's own
    and runs no script of ours), that a refused page is never reported as a commit, that the print preview keeps
    working, and the Desk page's side of the messages.
- A site's second window is never an ordinary browser window: a link to a new window from a site's app window opens
  one with tabs and an address bar, and its tab is moved into a window without them (design, P276).
- The support report has the Web app's window and link log: each new and closed window with who opened it (the Desk,
  a page the Desk opened, the strip, a site's window) and its host, every window placed again, every address handed to
  the Desk; never a window's title, an address's path or a page's contents (owner, 16 December 2026, P276).
- Passkeys by phone work on the sites too (owner, 20 December 2026: "pl make sure the user gets passkey prompt on the
  Bluetooth if the website supports"). Chromium on Linux has no setting or flag for it: it offers the phone whenever it
  finds a Bluetooth adapter (Chromium's `device/fido/fido_request_handler_base.cc`: without an adapter the phone option
  is dropped). The Web browser's sandbox hid the system bus (`/run/dbus`), where Chromium asks BlueZ for the adapter, so
  its prompt had no phone option; it now sees the system bus (Debian's BlueZ answers any user there; nothing else
  changes). Tried with Chromium 156 in a Debian 13 container with a virtual Bluetooth adapter (20 December 2026): with
  the bus hidden the prompt went to "no way to sign in" (`kErrorNoAvailableTransports`); with it, the QR code step
  (`kCableV2QRCode`) and the Bluetooth scan started. Finishing it needs a real phone, on a thin client. No flag or
  policy of either window turns passkeys off (tested). The
  phone and the PC meet through the phone maker's tunnel server over `wss` on 443, one of the Web app's ports. On a PC
  shared by several desks (P281) the desk has the PC's Bluetooth only while its own sign-in page borrows it; a site in
  the Web app borrows it the same way since P328 (owner, 20 December 2026; see "The PC's Bluetooth, lent to one desk at
  a time"). Bitwarden is not in the image (P306's Bitwarden branch is not used).
- Copy and paste works both ways (owner, 10 December 2026).
- The Web browser connects through its own Wayland socket with a security context, so it cannot take screenshots, type
  into the Desk or read the clipboard in the background; part of the first version (owner, 10 December 2026).
- Digital signature (DSC) filing stays on a normal PC: a USB token and its signer program cannot work on a thin client
  (no programs are installed, and the Web browser cannot reach this machine). Thin clients file with Aadhaar OTP or EVC
  (owner, 11 December 2026).
- The initial sites are the income tax, GST and e-way bill portals with their subdomains (owner, 10 December 2026).
  Other addresses the three sites need (their login, captcha and payment pages) are added with the owner's approval,
  by an over-the-air settings update.

**Code**

| Where | What it enforces |
|:--|:--|
| `rootfs/usr/local/lib/thinclient/tcsettings.py` (`web`, `web_errors`, `web_policy`, `web_flags`, `desk_start_url`) | The settings and their ranges; the Web browser's policy and flags; the `thinclient=1` mark on the Desk's start address |
| `rootfs/usr/local/sbin/thinclient-web-ctl` (+ `thinclient-web-ctl.service`, root) | The session in memory, the handover folder (no links followed, never overwritten, 100 MB per file), the firewall rule, starting and stopping the Web browser, showing and hiding its window (`show` with the bar's height, `desk`), idle, a browser that ended by itself, the wipe at every kiosk start, the token; `status` says whether the window is shown |
| `rootfs/usr/local/sbin/thinclient-web-helper` (+ `thinclient-web-helper.service`, user kiosk) | The Desk's calls on 127.0.0.1:8768: Host, Origin, the caller's user, the token; `POST /web/show` `{"site", "top"}` (top: a whole number from 24 to 400, else `bad-request`), `POST /web/hide` |
| `rootfs/usr/local/lib/thinclient/tcweb.py` | File names, the nftables rule, the caller lookup in `/proc/net/tcp`, the control socket |
| `rootfs/usr/local/lib/thinclient/tcwindow.py` | The window interface (`show_desk`, `show_web(top)`, `web_running`, `web_shown`, `web_focused`, `users`, `sandbox_socket`, `watch`): sway over its IPC socket; every new window placed by the user its program runs as (the Web user's floating under the Desk bar, shown or in the scratchpad, never full screen; the kiosk's Desk window out of full screen when it is an app window; other kiosk windows beside it full screen; anything else closed); the bar's height (`TOP_DEFAULT` 44, `TOP_MIN` 24, `TOP_MAX` 400 screen pixels, divided by sway's output scale); cage (older images): not available |
| `rootfs/usr/local/lib/thinclient/tcwayland.py` | The Web browser's own Wayland socket, registered with sway's security context (`wp_security_context_manager_v1`), accepting only while the session lives |
| `rootfs/usr/share/thinclient/sway/config`, `thinclient-kiosk.service` | sway: no key bindings, no console switch (`srvrkeys:none`), no Xwayland, no sway messages; one workspace, no bar; no borders on floating windows; swayidle's hooks |
| `templates/thinclient-browser.template`, `tcsettings.py` (`/etc/thinclient/desk-window`) | With sites, the Desk starts as an app window (`--app`); without, as before |
| `rootfs/usr/share/thinclient/consent-extension/background.js` | A keyboard window (Ctrl+N) beside the Desk is closed whatever the Desk window's type |
| `rootfs/usr/local/sbin/thinclient-vnc-gate` | A support request brings the Desk to the front first, so the consent prompt is seen |
| `rootfs/etc/systemd/system/thinclient-web.service`, `rootfs/usr/local/bin/thinclient-web-browser` | The sandbox (user `tcweb`, its own policy folder, only the session's folders, no home, no printers, no settings) |
| `rootfs/etc/systemd/system/thinclient-web.service` (`InaccessiblePaths` without `/run/dbus`) | Passkeys by phone on the Web app's sites (20 December 2026): Chromium finds the Bluetooth adapter through BlueZ; tests `test_no_flag_or_policy_turns_off_passkeys_by_phone`, `test_the_web_browser_finds_the_bluetooth_adapter_for_passkeys_by_phone` |
| `rootfs/usr/share/thinclient/web-extension/` (`background.js`, `tabs.html`, `tabs.js`, `tabs.css`) | P257: the tab strip (the Web browser's first window: Sites and one tab per open site, its title `tcweb-tabs ACTIVE HEIGHT OPEN` for tcwindow); one app window per open site, one second window to an allowed address per site, any other window closed, blocked pages go back; closing the strip ends the Web browser |
| `rootfs/usr/local/lib/thinclient/tcwindow.py` (P257: `activate`, `expect`, `is_open`, `reset_tabs`, `on_open`, `STRIP_APP`, `STRIP_TITLE`, `STRIP_MIN` 24 and `STRIP_MAX` 200 screen pixels) | The strip under the Desk bar (its row high while a site is in front), the site in front under the row, the other sites in the scratchpad; the strip believed only from its own window (its app id); a new site window belongs to the site just opened, or to the site with the same app id, or to the site in front |
| `rootfs/usr/local/sbin/thinclient-web-ctl` (P257: `open_site`, `open_from_strip`), `rootfs/usr/local/bin/thinclient-web-browser` | The Web browser starts on the strip (`#open=SITE` for the Desk's site); a site's window is `chromium --app=<its address>`; an open site comes to the front instead of opening again |
| `rootfs/usr/local/lib/thinclient/tcwindow.py` (P276: `keep_desk_alone`, `_under_bar`, `refuse_fullscreen`, `label`, `app_host`, `desk_path`, `take_desk_link`, `on_desk`, `DESK_PATH_MAX` 2000) | The Desk is the only tiled window; a kiosk window other than the Desk floats under the Desk bar before its full screen and when it leaves it; a Web window found tiled is placed again; "window: ..." log lines (who, host only); the strip title's fifth word `SEQ:PATH` (base64url) hands an address of the Desk over once |
| `rootfs/usr/local/sbin/thinclient-web-ctl` (P276: `open_in_desk`, `System.open_in_desk`, `desk_origin`) | An address of the Desk from the Web browser: only a path on the Desk's origin (`/etc/thinclient/desk-origin`); the Web window hidden; the kiosk browser (as the kiosk user, without `--kiosk`) hands it to the running Desk browser; "link: ..." log lines |
| `rootfs/usr/share/thinclient/web-extension/` (P276: `keys.js` (was `manifest.json` `commands`), `background.js` `step`, `toDesk`, `deskPath`; `tabs.js` the title's fifth word) | Ctrl+Tab / Ctrl+Shift+Tab between the strip's tabs (since 25 December 2026; Ctrl+PageUp / Ctrl+PageDown from 20 December 2026, Alt before); a site's second window moved out of an ordinary window; an address of the Desk handed over (`sites.json` `desk`), at most once per address in 5 seconds |
| `rootfs/usr/share/thinclient/consent-extension/background.js` (P276: `deskTarget`, `toDesk`), `thinclient-consent-host` (`link_line`) | An address of the Desk in an ordinary new kiosk window loads in the Desk's own window (`?thinclient=1`, `#open:` for a page of the business system) and the window closes; the event goes to the system log as `thinclient-links` (a fixed text and the Desk's host only) |
| `rootfs/usr/share/thinclient/consent-extension/` (P198: `desk-link.js`, `no-reload.js`; `background.js` `linkPath`, `askDesk`, `kioskWindow`, `closeOpened`, `tellDeskBlocked`, `handedBlocked`, `BLOCKED_PATH`, `DESK_ANSWER_MS` 3 s; `desk-link.js` `OPEN_LINK_MS` 2 s), `thinclient-consent-host` (`LINK_EVENTS`) | Hello both ways with the Desk page; `open-link` when the Desk can, else the old reload; the reload keys cancelled in every frame; a window the Desk opened closes on a refused top-level page when it never showed an allowed page (else goes back, three times a minute), and `blocked` goes to the Desk when it can; the Web window's mark `/.thinclient/blocked` is never loaded |
| `rootfs/usr/share/thinclient/web-extension/background.js` (P198: `st.shown`, `SHOWN_MAX` 100, `withinThree`, `tellDeskBlocked`, `BLOCKED_PATH`) | A refused top-level page: a site's tab that never showed an allowed page closes with its site and the Desk is told (through the strip's title, as a Desk address); a tab that showed a page goes back |
| `rootfs/usr/local/lib/thinclient/tcsettings.py` (P276: `desk_host`, `desk_origin`, `web_policy`) | The Desk's host in the Web browser's `URLBlocklist`; the Desk's origin in the Web extension's `sites.json` |
| `rootfs/usr/local/sbin/thinclient-support-report` (P276) | The section "The Web app's windows and links": the last 150 `window:`/`link:` lines of thinclient-web-ctl and the last 50 `thinclient-links` lines |
| `rootfs/usr/share/thinclient/consent-extension/` (`web-token.js`), `thinclient-consent-host` | The token to the Desk's page only |
| `templates/thinclient-browser.template`, `thinclient-kiosk.service` (`kiosk-start`) | The Desk's start address with `thinclient=1`; the wipe at every kiosk start |

Refusal codes of the helper: `not-allowed` (403: wrong host, origin, user or token), `not-available` (409),
`unknown-site`, `no-such-file`, `unknown` (404), `bad-name`, `bad-request` (400), `too-large` (413, over 100 MB),
`no-room` (507, the folder is full), `not-running` (503), `failed` (500).

Settings (in the signed file; who changes them: the operator, with the owner's approval for sites):
`web.sites` (`[]`, 0 to 100 sites, 1 to 20 hosts each, 400 in all; 20 and 100 until P374, section 23c), `web.media_sites`,
`web.upload_sites` and `web.download_sites` (0 to 100 ids each; section 23c), `web.idle_minutes` (60, 5 to 240; 15 until the session lock),
`web.save_seconds` (60, 10 to 300), `web.handover_mb` (256, 32 to 1024), `web.memory_max_mb` (1200, 400 to 3000),
`web.ports` (`[80, 443]`, 1 to 10 ports), `web.pdf_download` (`true`).

**Setup checklist**

1. An image with P219 and P231 on every thin client (check the versions).
2. The owner's written approval of each domain.
3. `web.sites` in the private profile, `thinclient.py check`, sign and publish (SOP).
4. On one thin client: the "Web" button, each tile, a blocked page, a download saved to Drive, a file from Drive in an
   upload dialog, another app and "Web" again (the page kept), sign-out with an unsaved download.
5. P257: three sites open as tabs, switched with the tabs (a typed text stays), one closed with its × and opened again
   from the Desk's menu, sign-out (every tab gone).
6. P276: Ctrl+Tab / Ctrl+Shift+Tab switch the tabs (Ctrl+PageUp / Ctrl+PageDown until 25 December 2026); a Desk
   application's "open in new tab", then "Web": the Desk bar
   keeps the full width and the place opens in the Desk; the support report shows the window and link lines.

**Tried in the virtual PC for P231 (12 December 2026):** see the pull request and the private release record.
**Tried in the virtual PC for P276 (16 December 2026):** the owner's photos reproduced on the published version (the
Desk 640 pixels wide on the left, the ordinary window tiled on the right) and not on the update; the cases and their
results are in the pull request.

**What needs testing on the test VM (the virtual PC; not covered by the unit tests):** sway under the kiosk unit
(logind seat, `XDG_RUNTIME_DIR`, the IPC socket at `/run/thinclient-sway/ipc.sock`), and with
`boot.software_render` in the virtual PC; Ctrl+Alt+F1 to F12 doing nothing; the Web window below the Desk bar, hidden
and shown again with its page (P231); the Web window placed and kept out of full screen; the
security-context socket (in the Web browser no screenshot, no fake input; the support screen's wayvnc still works);
a second window over the first; swayidle's hooks; a support request while the Web window shows; that systemd builds the sandbox as written (bind mounts into `/home/tcweb`, the hidden
paths, `DeviceAllow`, `IPAddressDeny` with the nftables rule); the firewall in practice (`sudo -u tcweb curl` to this
machine, the office network, the private network, and public HTTPS); Chromium 156's behaviour (its own policy folder
only, `--app` without a title bar, `--class` as the window name, `LoopbackNetworkBlockedForUrls` with `*`, blob and
data downloads under the block list, the file dialog showing only `Files`, the extension's window rules,
`nsenter` handing a site to the running browser); downloads saved while the Desk window is hidden (timer throttling);
memory on a 4 GB PC for `web.memory_max_mb`; the sites themselves with real logins (owner's go). On real thin
clients: sway's renderer on their graphics (the virtual PC uses the processor), and two screens.

Tests: `tests/test_thinclient_web.py`, `tests/test_thinclient_sway.py`; the Desk's side `tests/test_desk_web_app.py`.

### A Desk popup over the Web window, without the flip (28 December 2026)

The owner's points of 28 December 2026 ("whatever we agree here also goes to tc"; "build all of it, with picture B"):
Alt+Space (the Desk's command box), the app popup (Ctrl+`), the Desk's tabs popup (Ctrl+Tab) and the menu under the
person's name show over the Web window without the screen flipping to the Desk (one box at a time; the Desk bar stays
visible and clickable above the Web window). The website stays drawn in place below, gets no key and no click meanwhile, a
click outside the popup closes it, and the thin client goes back by itself when the Desk does not finish it. The
Windows client does it in one window (its interface line 3, `over-web`); the thin client has two Chromium windows under
sway, so it does it this way:

**Workflow.**
1. The Desk (its hello names `over-1228`, and the thin client's `can` has `over-1228`) asks before it shows a popup
   while the Web window is in front: `window.postMessage({type: 'thinclient-over-ask', id, on: true, box: {x, y, width,
   height}}, location.origin)`, the popup's box in CSS pixels of its page.
2. The answer comes back as `{type: 'thinclient-over', id, ok: true}`, or `{..., ok: false, code: 'not_now'}` (no Web
   window in front, the screen locked, no Web app, the layer could not be put up). On `not_now` the Desk does what it did
   before: it hides the Web window (`POST /web/hide`) and shows the popup in its own page.
3. After `ok`, within 3 seconds, the Desk opens one same-origin window, `window.open('', name, 'popup,width=W,height=H')`
   (about:blank), and draws only the popup into it, with its keys. The thin client floats it at the box above the Web
   window and gives it the keyboard.
4. The popup ends: the Desk closes its window (Esc, a choice) and posts `{type: 'thinclient-over-ask', id, on: false}`;
   or the thin client ends it by itself (a click or touch outside the popup, another window takes the keyboard such as
   the Desk bar clicked or the lock, the Web window hidden or ended, the Desk's page loading again, no window within 3
   seconds) and closes the popup's window: the Desk sees its window close and treats it as a cancel (no switch). No other
   message comes back.
5. With `over-1228` in the Desk's hello, Ctrl+` in the Web window no longer hides it: the Desk is told (`app-next`) and
   decides (a popup over the Web window, or another app, which hides it as before). A Desk without it keeps the old way.

**Logic.**
- Chromium on Wayland draws a page's transparent background on the window's own white, so the Desk's whole window cannot
  lie over the Web window (checked: no supported way found). A still picture of the Web window was set aside: the Web
  window's security context forbids screen capture, the image has no capture tool, and a picture of an outside site
  inside the ERP's page would hand that site's contents to the ERP's page. Moving or resizing the Desk's own window was
  set aside: its frames reflow and the Desk bar goes.
- So the popup has a window of its own, the first new kiosk window after the ask (never the Desk's window, never a window
  found when the watch reconnects), floating at the box: sway draws a focused floating window above the other floating
  windows, so it lies above the Web window, which keeps its place and its pages but loses the keyboard.
- The clicks: a layer of our own on sway's "top" layer over the Web window's area (below the Desk bar), drawn all
  see-through, whose input region is that area less the popup's box. A click or touch on it reaches no website and ends
  the popup; inside the box the clicks fall through to the popup's window. It never takes the keyboard. It binds no
  screen capture and holds nothing of any page. With sway 1.9 or later it asks for the ordinary arrow as the pointer's
  picture over it (cursor-shape protocol), else the pointer may show no picture there.
- The Desk opens that window after a key pressed in the Web window, which Chromium's pop-up blocker would refuse (no
  click or key in the Desk's own page): the kiosk policy `PopupsAllowedForUrls` lists the Desk's own origin, only when
  the Web app has sites. Every other page keeps the blocker.
- No new text a person reads: the layer draws nothing; the popup is the Desk's.

**Code.** `tcabove.py` (the capability `over-1228`, the box's check, thinclient-web-ctl's side of the layer:
`READY_SECONDS` 1.0, `RESPAWN_SECONDS` 10); `thinclient-web-over` (the layer, as the kiosk user, on sway's main socket;
it uses thinclient-web-mark's Wayland connection); `tcwindow.py` (`over_begin`, `over_claim`, `over_event`, `over_end`;
`OVER_WAIT_SECONDS` 3, `OVER_MIN` 20 of sway's pixels); `thinclient-web-ctl` (requests `over` {on, box} answered
{over: true|false}, and `desk-over` {on}); `thinclient-consent-host` (`over` answered {type: 'over', ok, code?};
`desk-over`; `can`); the consent extension's `content.js` (the page's asks; the box times devicePixelRatio),
`background.js` (the Desk's top frame only; a new document in its tab ends it) and `desk-link.js` (the hello's
`over-1228`); `tcsettings.chromium_policy` (`PopupsAllowedForUrls`). No setting. Tests:
`tests/test_thinclient_web_over.py`.

**What needs a real screen (the virtual PC or a PC; not covered by the unit tests):** with the Web window in front and a
Desk that names `over-1228`: (1) the popup's window appears at its box above the website with no browser bar, title bar
or border, and the website stays drawn; (2) typing and the arrows go to the popup, nothing to the website; (3) a click on
the website closes the popup and the website gets no click; a click in the popup works; a click on the Desk bar closes
it and works on the bar; (4) Ctrl+` held then let go: the Desk hears the release in the popup's window (the
consent extension's `ctrl-words.js` there, or the Desk's own keyup); (5) the pointer keeps its arrow over the website
meanwhile; (6) Esc closes it and the website has the keyboard again; (7) the journal shows "over: ..." lines only, with no
address.

**Between the key and the box.** After Alt+Space, Alt+\`, Alt+Home or Ctrl+\` in the Web window, `keys.js` keeps every
further key from the website until its page loses the keyboard (the Desk's box has it), 4 seconds at most (`HOLD_MS`;
the Desk waits 2.5 seconds for the answer to its ask, and the keyboard takes about 1 second more to reach its box), as
the Windows client (its CONTRACT section 9, "Between the key and the box"): "drive" typed quickly after Alt+Space never
lands in a form of the website. The Desk's own keys (Ctrl+\`, Ctrl+Tab, the Alt words) still work meanwhile. After
Alt+Space the letters typed meanwhile are not lost: they go to the Desk's command box in the order typed, up to 100,
when the page loses the keyboard (Shift counts; Enter, Tab, Esc and keys with Ctrl, Alt or the Windows key are dropped).
The Desk is told exactly once for each Alt+Space, also when nothing was typed (an empty text), so it can let Enter wait
for it (up to 0.5 seconds). A second Alt+Space before the page loses the keyboard starts again: the letters before it
are dropped. After Alt+\`, Alt+Home, Ctrl+\` and Ctrl+Tab they are dropped. When the 4 seconds end before the page
loses the keyboard, nothing is sent. Nothing typed is kept across a sign-out. The letters are never written to a log or
the journal (only how many there were).

**Timing.** The Desk waits 1.5 seconds for the answer to its ask; without one it takes today's way (`POST /web/hide`, the
box in its own page) and posts `on: false`, which takes a late layer down again. The thin client waits 3 seconds for the
popup window after the ask (`OVER_WAIT_SECONDS`) and up to 1 second for the click layer (`READY_SECONDS`). When the Desk's
popup window has no focus about 1 second after it opened, the Desk closes it and takes today's way.

**Setup checklist.** Nothing to set.

### A message box of the Desk is never left behind the Web window (28 December 2026)

**Why.** A JavaScript box (alert, confirm, prompt, or the browser's "Leave site?" question) is drawn inside the window
of the page that asked for it, never as a window of its own, and it stops that page until it is answered. When the Desk
raised one while the Web window was in front, the box sat behind the Web window (a virtual PC, 28 December 2026: only its
top edge showed above the Web window): the Desk stood still and nobody could see why. This is one of the likely causes
of the freezes of 28 December 2026; it is repaired, and the hang recorder is on board to tell the others apart.

**Workflow.** Nothing for the person to do. When any page of the Desk's window (the Desk itself, any frame, also a
sandboxed frame from another site, and also the start page or another page of ours that the window shows) opens a box
while the Web window is in front:

| Situation | What happens |
|:--|:--|
| The Web window in front, nothing else in the way | The Desk comes to the front at once (the Web windows go to sway's scratchpad, as with Ctrl+\`). For about 1 second Enter, Space, Esc and Tab (also with Shift, Ctrl or Alt) do nothing, so a key meant for the website cannot answer a box nobody read. When the box is answered, the Web window comes back. |
| The screen is locked, Guest is in front, or a support question or view is on the Desk's page | Nothing moves at first. The box is looked at again every few seconds: it comes forward after the unlock, when Guest is left, and when the question or view ended. |
| A page opens box after box | After 3 raises within a minute, boxes are only noted for 5 minutes; then an open box comes forward again. Meanwhile the Web window stays in front and works. |
| Any box open in the Desk while the Web window is in front | Ctrl+\` and Alt+Space always hide the Web window and show the Desk with its box (also when the Desk does its popups over the Web window): the Desk's own page stands still while a box is open, so it could not do it itself. The Web window then stays hidden after the box is answered (the person went to the Desk). |
| The Desk is already in front | Nothing moves (the box is already in sight). |
| A page of the Desk's window does not answer for about 6 seconds while the Web window is in front (a box the marks missed, or a page only busy that long: a long save, a heavy document opening) | Until the owner says yes (`tcbox.NET_RAISE`, off): nothing moves, it is only logged. Once on: the Desk comes forward as for a box (the same rules: not over the lock, Guest or a support question; the keys off for about 2.5 seconds), once for each time it stops answering, never again while it stays silent. When the page answers again, the Web window comes back. |
| The Desk does not answer and is in front, the Web window open (only with `tcbox.NET_RAISE` on) | Ctrl+\` brings the Web window back (sway takes the key, since the Desk's page cannot). Going to the Desk again (Ctrl+\` in the Web window) does not bring it forward a second time. |

**Logic.**
- Agreed on 28 December 2026 between the thin-client and Windows-client windows, as the conditions for the repair: no key
  meant for the Web window answers the box (none for about the first second, none held down); never over the lock,
  Guest or a support question; the window in front before comes back; a page that opens box after box does not take
  the Web window away for good.
- A key already held down when the Desk gets the keyboard reaches no page: Wayland hands the new window only the list
  of keys that are down, and Chromium makes no key press of them (tried in a virtual PC: Enter held across the raise).
- After the first second, and with the mouse at any time, a person can still answer a box by accident: the mouse is
  not blocked.
- The key block always ends: its timer is set before the Desk gets the keyboard, "mode default" is tried again when sway
  does not answer, a newer box's timer replaces an older one's, and thinclient-web-ctl's window watch sets the default
  mode whenever it (re)connects (a restart within that second). Never while locked; a lock that comes between the check
  and the command gets its own mode back.
- Every page of the Desk's window counts, whatever its address (review of 28 December 2026). The virtual PC showed why:
  after a restart of the kiosk the window stayed on the start page's Work or Personal choice, a prompt opened there
  stayed behind the Web window, and the letters typed went to the website. The consent extension runs in that window
  only, so Guest and the Browser never mark a box.
- Only the box's kind and its place are passed on and logged: "Desk" (the Desk's own address), "embedded page" (a frame
  of another address than its page) or "local page" (any other page of the window). Never its text, an address or a
  title, so the place is no new way out of the window.
- Boxes of embedded pages are marked as all others: Chromium 156 shows a box from a frame of another site (a virtual PC,
  28 December 2026: "An embedded page at … says", over the Desk's window). Skipping them was considered and dropped.
- A second line: no page of ours calls `alert`, `confirm` or `prompt` (a test reads them all).
- The net under the marks (review of 29 December 2026). A page can take box-main.js's watch away: `document.open()`
  removes the window's listeners, ours with them; `document.write()` on a finished page opens it again inside the
  browser, past anything a script could wrap; a function kept from a fresh `about:blank` frame is not ours. sway does
  not see a box (it is drawn inside the Desk's window), and DevTools stay closed by our policy. What works whatever
  the page does is whether it still answers: a page that shows a box, or stands still, cannot. So the extension's
  background asks every frame of the Desk's window every 2 seconds, and a frame that answered before and has been
  silent for 6 seconds counts as an open box of no known kind ("other"), whether the page is hidden or not. The cost: a Desk that is only busy that long
  while the Web window is in front comes forward too (in the table above). A box the marks see still comes forward
  at once. Agreed by the review of 29 December 2026; the wrapper of `document.open()` was considered and dropped
  (`document.write()` goes past it).
- The raise for a Desk that does not answer and sway's way back come together or not at all: one switch,
  `tcbox.NET_RAISE`, a constant (an owner's decision about behaviour, not a setting), off until the owner says yes
  (review of 29 December 2026). While off, the net still tells web-ctl, which logs "the Desk does not answer: only
  noted (not brought forward)" and keeps the record for the status; boxes the marks see come forward as before.
  sway's mode for the way back is not in the shipped sway config either (the key list of 25 December 2026: sway never
  binds Ctrl+\`): it waits, ready, in `sway/deaf-mode.conf`, which nothing includes. The owner's yes is two lines in
  one change: `NET_RAISE = True` in `tcbox.py` and `include /usr/share/thinclient/sway/deaf-mode.conf` in the sway
  config before the kiosk browser's `exec` (and `tests/test_thinclient_sway.py` then lets that one `include` pass).
  A test builds the config with the include and runs the raise, the deaf mode and the way back on it, so the "on"
  state stays covered while it ships off; another fails if the shipped config binds Ctrl+\` while the switch is off.
- A Desk that really hangs must not take the Web window away for good (review of 29 December 2026): it comes forward
  once for each silent spell, never again from the rounds of `tick`, and the way back does not run through its page:
  sway takes Ctrl+\` while it is in front. Every other key of sway's default mode works there as in the default mode
  (today Alt+F4 and Ctrl+N, both doing nothing; a test compares the two modes, with an explicit list of the keys that
  need the Desk's page, empty today). The keys the Desk's page itself handles (the rotation, Alt+Home, the command box,
  Lock in the person's menu) cannot work while it does not answer; the idle lock still does (thinclient-lock, outside
  the page). Win+L does nothing in either mode (owner, 25 December 2026).
  Not as agreed: on 25 December 2026 the key list says Ctrl+\` is never sway's ("sway never binds it"). The deaf mode
  binds it while the Desk does not answer (review of 29 December 2026), for the owner to accept or change.

**Code.**
- `consent-extension/box-main.js` (the page's own world, every frame, before the page's scripts) wraps `alert`,
  `confirm` and `prompt`, and sees "Leave site?" as Chromium decides it: a trusted `beforeunload` cancelled
  (`preventDefault` or a non-empty `returnValue`), or the window's event handler (`window.onbeforeunload`,
  `document.body.onbeforeunload`, `<body onbeforeunload>`) returning anything but null or undefined, in a frame the
  person touched. It marks "open" with the kind and "closed". Every browser function it uses is kept before the page's
  scripts run and called through the kept `Reflect.apply`, so a page cannot reach the private element.
  "Trusted" is read with `isTrusted`'s own getter, taken once from an event made before the page's scripts:
  Chromium puts `isTrusted` on each event (it is "unforgeable"), not on `Event.prototype`. Until 29 December 2026 the
  lookup went to the prototype, found nothing, and so every "Leave site?" was missed (found in the virtual PC: the
  Desk's own question stayed behind the Web window and the Desk answered nothing for about three minutes). The getter
  refuses anything that is not a real event (a plain object, `Object.create(Event.prototype)`, a Proxy) and answers
  false for an event a page made; `tests/test_thinclient_box.py` runs `box-main.js` in a made-up browser that keeps
  `isTrusted` on each event, as Chromium does.
- `box.js` (the extension's world) hands the marks to `background.js` over one line per frame (opened at its first box;
  the browser closes it when the frame goes). The background keeps one entry per frame, passes on every "open" with its
  place (`boxPlace`: `desk`, `embedded` or `local`), with `support: true` while a support question or view is on, and
  "closed" when the last entry went; it tells an open box again when the helper reconnects and when the question or
  view ended.
- `thinclient-consent-host` (`box_tell`) passes `{open, kind, support, place}` to thinclient-web-ctl's request `box`;
  a place it does not know becomes `desk`.
- `thinclient-web-ctl` (`box`, and again at every round of `tick`) decides; Ctrl+\` (`switch_to_desk`) and Alt+Space
  or Alt+Home (`desk_word`) hide the Web window whenever a box is open. `tcwindow.Sway.box_front` puts sway in the mode
  `thinclient-box` (sway config: its keys bound to `nop`), sets the timer, moves the Web windows away, and returns to
  the default mode after `keys_off_seconds(kind)`; never while locked. `status` names the open box's kind (for the hang
  recorder).
- `tcbox.py`: the kinds, the places (`PLACES`) and the numbers: `KEYS_OFF_SECONDS` 1, `LEAVE_KEYS_OFF_SECONDS` 2.5
  for "Leave site?" (its Enter leaves the page and what was not saved), `RAISES_MAX` 3 within `RAISES_WINDOW_SECONDS`
  60, then `QUIET_SECONDS` 300, in which a box still open after `STAYS_SECONDS` 5 comes forward all the same (a page
  that asks "Leave site?" again after each "Stay" would otherwise keep its box hidden for five minutes). Fixed in code
  (no setting). Review of 29 December 2026, also: `box-main.js` listens as a capture listener, so a page's own capture
  listener that calls `stopImmediatePropagation()` does not silence it, and if `isTrusted`'s getter cannot be taken,
  every `beforeunload` counts (a mark too many costs a raise, a mark missed hides the box). The wrapped
  `preventDefault` and `returnValue` look at the event itself (its own `type` getter and `isTrusted`, both kept before
  the page's scripts), so a page whose `document.open()` removed our listener is still seen when it cancels
  "Leave site?" that way; a `window.onbeforeunload` set after it is left to the net. Only an event being sent counts
  (its kept `eventPhase` getter not 0): a real `beforeunload` the page kept and cancels later asks nothing.
- The net: `alive.js` (every frame, the extension's world; the same file as the fault reports' heartbeat) answers
  `tc-alive` at once. `background.js` (`netRound`, every `NET_EVERY` 2 s) asks every frame of every tab of the
  window by its `documentId`, one question at a time per frame; a frame that answered before and has a question out
  for `NET_DEAF` 6 s is told as `box` `{open: true, kind: 'other', place}`, once for each silent spell, and
  `{open: false}` when it answers again or its page went (not while a marked box is still open). A round that came more
  than three rounds late (the worker or the computer stood still) counts the silence from then on. A kind
  thinclient-web-ctl does not know is `other` (`tcbox.kind_of`); its keys stay off for `LEAVE_KEYS_OFF_SECONDS`, as
  for "Leave site?". This round is the one heartbeat: the fault reports' `hung` joins it. With two silent frames,
  "closed" goes only when none is left; a top frame that refuses the question three times in a row is said once
  (`box-note`, the helper's line "box: no script in the Desk's page").
- `thinclient-web-ctl`: every box told is logged with whether the Browser was in front ("box: alert box told (Desk);
  the Browser in front: no"). A box of kind `other` is raised once (`once` in its record; "brought forward once
  already" afterwards). `_deaf_sync` puts sway in the mode `thinclient-deaf` (`tcbox.DEAF_MODE`;
  `sway/deaf-mode.conf`: Ctrl+\` bound, as `nop thinclient-web-back`, plus Alt+F4 and Ctrl+N as everywhere) while
  such a Desk is in front and the Web window is open (only with `tcbox.NET_RAISE` on), and back to the default mode otherwise; `tcwindow.Sway.deaf` sends only a change, and only
  notes it while a box's keys are off (the timer sets it). The window watch subscribes to sway's `binding` events too
  and calls `web_back`, which shows the Web window (only while the Desk is in front: never over Guest). The deaf mode
  never stays on over a healthy Desk (review of 29 December 2026): `deaf` notes a mode only after sway accepted it and
  compares sway's own mode (`GET_BINDING_STATE`) before sending, under the same lock as the key timer; `tick` calls
  `_deaf_sync` at every round (so a refused "off", or a lock that came and went between two rounds, is put right),
  as do `wipe` and `show`; sway's mode is asked with a 1 s limit (`connect_quick`: a hanging sway never holds
  web-ctl's lock long); after the key timer's last failed try the keys count as on again; while locked nothing is sent and the mode counts as not known.
  With `tcbox.NET_RAISE` off there is no deaf mode, but `_deaf_sync` still asks `deaf(False)` at a round when the
  mode sway last accepted is not known (`box_mode_now` None: every try to leave a box's mode failed), so sway's default
  mode comes back and Enter, Space, Esc and Tab never stay dead in the Desk until the next box. The extension tells
  "closed" again when its helper comes back and nothing is open (one sent while it was away was lost).
- Tests: `tests/test_thinclient_box.py`.

**Not covered.** A box from a sandboxed frame without `allow-modals` is not shown by Chromium; the Desk comes forward
and the Web window comes back at once (counted as a raise).

**Setup checklist.** Nothing to set.

### A Desk that does not answer Ctrl+\` (1 January 2027)

**Why.** On a Desk page that stands still or has crashed, Ctrl+\`, Alt+Home and Alt+Space reached nobody: the keys are
the Desk page's own, and a page that does not run cannot take them. The person saw a screen that did nothing. Owner,
1 January 2027: "yes, show the frozen-Desk box after 6 seconds", then "build numbers 16 to 20 into the current build".
**Changes** the key list of 25 December 2026 (section 18.12.6), where Ctrl+\` was the Desk page's only, for this one
case. The Desk's side is CONTRACT section 9, "A Desk that does not answer".

**Workflow.** The person presses Ctrl+\` as always. The Desk answers each press; a Desk that works changes nothing for
the person.

| Situation | What the person sees | What they can do next |
|:--|:--|:--|
| The Desk answers within 6 seconds | Nothing new: the Desk switches apps as before | Go on |
| No answer to Ctrl+\` for 6 seconds | The Browser comes to the front (when it is open), and over it the thin client's own box: "The Desk isn't answering." with **Wait** and **Load again**, under them "What isn't saved will be lost." | Wait, or Load again |
| The Desk answers while the box is shown | The box goes by itself | Go on |
| Wait (also Esc, or Enter or Space while Wait is marked; Wait has the keyboard first) | The box goes; the person goes on in the Browser | A later Ctrl+\` starts a new 6 seconds |
| Load again | The box goes; the Desk loads again in its own tab. The Browser, its sites, the windows the Desk opened and the thin client stay open | Sign in again if the Desk asks |
| Load again did not work | The box comes again | Wait, or Load again |
| More Ctrl+\` presses during the 6 seconds or while the box is shown | No second box and no new count | — |
| The screen is locked, Guest is in front, the Desk's sign-in, a Get help question or view, or the page has gone | No box (a shown box goes at the lock, and does not come back by itself) | — |

Nothing loads again by itself. Alt+Home and Alt+Space stay as they are (the Desk page's keys).

**Logic.**
- The thin client takes Ctrl+\` itself only while the Desk's page says it answers (`key-taken` in its hello's `can`),
  and only while the Desk's window has the keyboard: then sway's mode `thinclient-keys` binds Ctrl+\` and
  Ctrl+Shift+\` (`nop thinclient-app-next`, `nop thinclient-app-previous`), so the key is taken before any page sees
  it, also on a page that stands still. The Desk gets it as `app-next` / `app-previous` with an `id` (a new one for
  each press and each repeat of a held key) and `front` `desk`. In the Browser, Ctrl+\` goes as before (the Web
  extension's `keys.js`), now with an `id` and `front` `browser`; Ctrl+Shift+\` there too (CONTRACT section 9: the key
  with and without Shift, in every frame), only while the Desk answers `key-taken`: thinclient-web-ctl writes that
  into the Web session's `desk.json` (`"taken": true`, tclook.py) at each change (a new Desk page, the sign-in, a
  reconnect), the Web window's helper gives it with the look, and the Web extension reads it again when `keys.js` asks
  at a page's load or focus (at most every 5 seconds). `keys.js` then asks for the word `app-previous` (the strip
  title's ninth word, as Alt+Space), and thinclient-web-ctl hides the Web window and hands it to the Desk as
  `app-previous` with an `id` and `front` `browser` (`switched` does not rise: it rises only for `app-next`). A Desk
  without `key-taken` gets the key as before: no `id`, no box, and Ctrl+Shift+\` in the Browser stays the site's.
- The box comes 6 seconds (`desk_answer_seconds`) after the first `app-next` that has no answer, also after a single
  press. An answer to that press, or to any press or repeat after it, ends the wait or takes the box away (a key held
  down sends many ids, and the extension keeps only the newest 64; CONTRACT section 9, 1 January 2027). Time in which
  the PC slept, or in which a message box of the Desk held the page, does not count (a steady clock; the wait is held
  while a box is open).
- For its first second the box takes no key, Esc too, and "Load again" takes no click or touch either, also not one
  whose button went down before (the box can come up while the person types or clicks on a Desk that stands still, and
  one stray click on "Load again" would lose unsaved work); such a click does nothing and goes nowhere else. "Wait"
  takes the mouse and touch at once (CONTRACT section 9, "The box"). The second starts when the box's first drawing is
  on the screen (drawing takes up to about half a second on a large scaled screen), not at later redraws; until that
  drawing, the time the box was asked for counts.
- The box is the thin client's own (`thinclient-desk-box`, on sway's "top" layer): the Desk's page cannot draw it, and
  it never covers the lock, whose window is full screen above that layer. It is not shown while locked, and
  thinclient-lock ends the program at the lock, as it ends Personal's End.
- On the thin client only (not the Windows client): the Browser comes forward with the box on top, so the person can go
  on there after Wait.
- "Load again" loads only the Desk again (the agreed way), in its own tab, without asking the page (a page that
  stands still cannot answer). The consent extension sends that tab to our small page `loading.html` (allowed in the
  kiosk's policy, `tcsettings.RELOAD_PAGE`), which gets a page process of its own, and once it has committed loads the
  Desk's start address there. No tab is opened or closed: the Desk's window may be an app window (with websites
  configured), which takes no second tab (review of 922bf69e9). Chromium runs the old page's "beforeunload" first; a
  page that stands still does not answer it and Chromium goes on after its own short time (my reading of Chromium, to
  be seen on the virtual PC). A page that woke meanwhile may ask "Leave site?": the person decides, and after "Stay" the
  Desk stays. Nothing else is ended: the Browser (another browser of another user), the windows the Desk opened (a
  print view, a popup) and the kiosk browser stay open. One small case: a window the Desk opened on the Desk's own site
  shares the Desk's page process (Chromium keeps a page and the pages it opened on the same site together), so that
  process and that window stay as they were until it is closed; the Desk loaded again gets a process of its own. When
  it does not work (no Desk tab, our page refused or not there within 10 seconds, the Desk's address refused), the
  extension says so: thinclient-web-ctl writes "Load again did not work" to its journal and shows the box again. While
  the consent helper is starting again (up to 5 seconds), the ask is kept for it for 10 seconds. A crashed Desk page
  gives no answer either, so the box comes for it the same way. The offline copy is not touched by our page. Our
  page never stays: whenever it comes in a tab (late, after "Leave site?" answered after 10 seconds; by going back in
  the tab's history; after the extension's worker started anew), the Desk's start address loads there, and a new
  worker does the same for a tab already on it. No web page can open it (the extension lists no page for the web).
- What the Desk's page answers (`desk-keys`) is told to thinclient-web-ctl again whenever the consent helper connects
  (also "not taken", so a word of an earlier extension worker does not stay on) and whenever the helper's `keys`
  connection to thinclient-web-ctl comes back (thinclient-web-ctl started again). A hello from the Desk's page counts
  only when the tab's present address is not the sign-in page either.
- `ctrl-up` follows once when Ctrl is let go, always after its press: the Desk's tab tells the extension when Ctrl
  goes down and up, so a release that came before the press had come round still gives `ctrl-up` once, after it. Such
  an early release counts once and only for 2 seconds, so a release from before (say after Ctrl+C) never brings one.
- The lock's keys are unchanged: the lock puts sway in its own mode, which has no Ctrl+\` binding, so Ctrl+\` reaches
  only the lock page. thinclient-web-ctl sends no mode while locked.

**Code.**
- `rootfs/usr/local/lib/thinclient/tcfrozen.py`: the rules (`Wait`: the first press, the answer, the hold, `due`;
  `Ids`; `Box`: web-ctl's side of the program) and the numbers (`ANSWER_SECONDS` 6, `ANSWER_RANGE` 3 to 30,
  `SENT_MAX` 64 ids waited for, `SINCE_MAX` 4096 ids kept since the first, `RELOAD_KEEP_SECONDS` 10,
  `RESPAWN_SECONDS` 10).
- `rootfs/usr/local/sbin/thinclient-desk-box`: the box (the three texts, Wait and Load again; keys by their place: Esc,
  Tab, Shift+Tab, the left and right arrows, Enter, Space, only after `KEYS_AFTER_SECONDS` 1; a click or a touch on
  "Wait" at once, on "Load again" only when it went down after that second: `click_counts`), as the kiosk user.
- `sway/config`: the mode `thinclient-keys` (Ctrl+\`, Ctrl+Shift+\`, plus Alt+F4 and Ctrl+N as everywhere).
  `tcwindow.Sway.keys(on)` sets it or the default mode (the deaf mode, when asked, wins), sends only a change and
  nothing while locked; the watch calls `on_app_key` for the two bindings and `on_focus` when the keyboard moves.
- `thinclient-web-ctl`: `app_key`, `switch_to_desk` (the ids; `back` for Ctrl+Shift+\` in the Browser, from
  `desk_word`), `wait_check` (the time is up), `key_taken` (request
  `key-taken` {id}), `desk_answers` (request `desk-keys` {taken, support}), `frozen_answer`, `frozen_round` (every half
  second, with the name's drawing: the lock, Guest), `keys_sync` (at each focus change, each `tick`, `show` and
  `desk-keys`). The keys stream carries `{"type": "key", "key", "id", "front"}` and `{"type": "desk-reload"}`. `status`
  has `frozen` {taken, waiting, shown}. `DeskKeys.tell_reload` keeps a "Load again" while no helper listens.
- Web extension: `keys.js` (Ctrl+Shift+\` as the word `app-previous`, only with `taken`), `background.js` (`deskTaken`,
  `DESK_FRESH_MS` 5000) and `tabs.js` (the ninth title word), `tcwindow.STRIP_TITLE` (`app-previous` there);
  `tclook.write_desk(..., taken)` and `read_desk_taken`, `thinclient-web-bt-host` (`taken` in the look's answer, only
  when true), thinclient-web-ctl's `_write_desk` at each change of `desk-keys`.
- `thinclient-consent-host`: passes `id` and `front` on (checked again), sends `key-taken` and `desk-keys` to
  thinclient-web-ctl at once, in their own queue, and the last `desk-keys` again each time its `keys` connection is
  taken (`keys_from_web`, `joined`); `desk-reload` goes to the extension unchanged, `desk-reload-failed` back to
  thinclient-web-ctl (`frozen_failed`).
- Consent extension: `desk-link.js` (the Desk's own page: `key-taken` in the hello, the ids sent, the answers for those
  ids only, from this window and the Desk's origin), `background.js` (`deskTaken`, `deskKeysGone` at each new document
  and when the tab closes, `deskKeysTell`, `deskReload` with `deskReloadCommitted`, `deskReloadAsked` and
  `deskReloadFailed`, the Ctrl edges), `loading.html`, `offline.js` (our page is no leaving), `ctrl-words.js` (Ctrl down
  and up while
  `taken`).
- `thinclient-lock`: `FROZEN_PROGRAM`, ended with End at the lock.
- Setting: `desk_answer_seconds` (README, settings table): default 6, 3 to 30, in the signed settings file, read by
  thinclient-web-ctl from `web.json`; left out of the file at its default.
- Tests: `tests/test_thinclient_frozen_desk.py`; `tests/test_thinclient_box.py` and `tests/test_thinclient_sway.py`
  (the config).

**Not tested yet** (for the virtual PC): that sway runs the binding again for each repeat of a held key; the
`--to-code` Shift form; that the box gets the keyboard on the top layer; that no box shows over the lock on a second
monitor; that a Desk tab that stands still goes to our page within Chromium's own time and the Desk loads there, in
an app window too; that a window the Desk opened stays open then; Ctrl+Shift+\` in the Browser, and the 1 second in the box.

**Setup checklist.** Nothing to set; `desk_answer_seconds` only when 6 seconds is not right.

## 8. The Universal Client: one image for every company (P235)

The owner, 13 December 2026: one thin-client image for every company, enrolled at its first start, built "along with"
the single update; its name is **Universal Client** ("no, lets call it Universal Client").

### Workflow

- **Our side, once per release:** the operator builds one image with the Universal profile (`"universal": true`,
  our update keys only) and publishes it as every company's update. Nothing in the image names a company.
- **The company's side, once:** the company's administrator signs the company's settings as before
  (`sign_settings.py`, SOP "The signed settings file"). The same run now also signs the company's **enrolment bundle**
  (`enrol.json`) and prints the company's **enrolment code**; both are published with the settings. The run writes the
  sheet (`enrolment.txt`, and `enrol-qr.svg` with zxing-cpp installed) that the person setting up PCs uses.
- ~~**A new PC (or a new stick):**~~ *Replaced 15 December 2026 by "One code" (below) for images from that update on;
  still what a stick written from the 20261214 image shows.* IT, or anyone at the PC, starts it. After the start screen (our neutral look) and, on
  a PC without a cable, the Wi-Fi page, it shows **"Set up this Universal Client"**. They type the company's server
  address and the enrolment code from the sheet, or hold the sheet's QR code in front of a USB camera. The PC checks
  the code, fetches the company's bundle, keeps it, shows "This PC now belongs to <company>", gets the company's
  settings and logo, and then shows the **approval code** as any new thin client does. An administrator approves it
  (unchanged). Steps: SOP [Enrolling a company's thin clients](../sop/thin-client-enrolment.md).
- **Every later start:** nothing to do. The PC reads its enrolment from its vault before its settings.
- **A PC already in use (built for its company) that updates to the Universal Client:** nothing to do. At the first
  start of the new version it takes its company from the system it updated from, and it never shows the enrolment.
  This includes a stick or desktop whose system has no signed list (the 12 December 2026 single-shot stick, a test
  stick, a desktop installed from one): it is taken when this PC's own start would start that system (fix of
  14 December 2026, below).
- **A PC that shows the enrolment page after such an update anyway** (an earlier system that failed its check, or a
  version from before the fix): type the company's **settings server** address and code from the sheet (not the
  ERP's address). It stays the same private-network node, with its approval. Until then the new version is not
  marked good, so if nobody enrols it the PC goes back to the version before after its two tries.
- **Moving a PC to another company:** erase it (P233, "Erase this PC and install the thin client only", or a new stick)
  and enrol it again. A PC that belongs to a company refuses another enrolment.
- **When it goes wrong:** the page names the reason (below); the SOP's table says what to do.
- **No network** (P248): before the server is asked, the page says "No network. Connect a network cable, or choose a
  Wi-Fi network", with a "Choose a Wi-Fi network" button to the Wi-Fi page when the PC has a Wi-Fi card it can use. When
  the PC has a Wi-Fi adapter without a working driver, it names it with its USB ID (tell the administrator); when it
  has no Wi-Fi card, it says so. After a Wi-Fi network is chosen, the Wi-Fi page comes back to the enrolment page.

### Logic

- **The image carries no company** (owner, 13 December 2026). No settings address or key, Desk, hosts, printers,
  private-network server, update address, logo or name; the Universal profile check refuses each of them. Our own keys
  (Unformat) sign the system and its updates, the same for every company. The neutral look is Unformat's public
  branding (`default-logo.svg`); the boot menu says "Universal Client" (since 15 December 2026 "Thin Client", below). *Replaces, for the Universal Client,* "The image
  holds no operational values" (P194), where the settings address and key were built in, and "The deployment's own
  logo is built into the image" (10 December 2026). An image built for one company (`"universal": false`) stays
  possible and never enrols.
- **The browser is locked down before enrolment:** the image carries the settings' own defaults (no Desk, every page
  blocked but the start, Wi-Fi, approval and enrolment pages), so an unenrolled PC opens nothing else. The settings
  service waits quietly until the enrolment, which restarts it.
- *Replaced 15 December 2026 by "Trust comes from the approval" (One code, below), for images from that update on;
  kept for sticks that still ask for the code.* **The code proves the company's key; the key proves the bundle**
  (design, P235). The enrolment code is the
  fingerprint of the company's settings keyring (the key in use and its P222 spare): 23 Crockford base32 characters of
  a SHA-256 (115 bits) and one check character, shown as six groups of four. The bundle is signed with that key. The
  PC accepts a bundle only when the keyring in it has the code's fingerprint and the signature checks with that
  keyring. So a wrong server, a server that is not the company's, a tampered bundle and another company's bundle are
  all refused, and nothing in the bundle has to be trusted on its own. The fetch is over https as well, but the code is
  the proof. *Why not a code that only names the server:* then whoever answers at that address (a wrong DNS answer, a
  hijacked server) would choose the PC's key. *Why not our signature on each company's bundle:* every company's
  enrolment would then wait for us; the company's own key is the one its settings already use.
- **The code is not a secret.** It says which key to trust, nothing more; joining the company's network still needs an
  administrator's approval. It may be printed and pinned up. It changes only when the company's settings key changes.
- **Kept like the rest of the saved state:** in the vault, sealed to the PC's TPM 2.0 and to what started it (P224), or
  bound to its hardware fingerprint without a TPM; checked again (code and signature) at every start. A bundle changed
  where it is kept is not used, and the PC asks to enrol again. On a stick made before the vault it is on TC_DATA, as
  that stick's node state is. A weak PC (P227) keeps no vault, so it keeps the enrolment in memory and asks again at
  every start, as it asks for an approval at every start; the page fills in the server address it last used.
- **The trust split** (owner's brief): the system and its updates are checked against our keys, as before; the
  settings against the company's key from the enrolment. The bundle's private-network server and update address stand
  in only while the signed settings leave them empty; the signed settings (signed by the same key) always win.
- **One company per device** (owner, 13 December 2026). A PC that holds an enrolment refuses another (`enrolled`);
  moving it means erasing it (P233) and enrolling again. A new vault (the stick moved to another PC, a changed Secure
  Boot state that the seal does not survive) starts empty, so that PC enrols again, as it is approved again. Enrolling
  removes the earlier company's last settings copy and logo from TC_DATA.
- **Existing sticks and PCs move over by update** (owner, 13 December 2026). The new version's first start reads the
  other slot (the company-built system it updated from), takes its settings address, key and built-in logo, and keeps
  them as the enrolment, only when that system passes the signed-list check every start makes (`tc-verify-slot`:
  `verified`). The old system is not changed. ~~A slot that is not verified (a stick written before P221 that never
  fetched its list) is not taken: such a PC asks to enrol once.~~ *Replaced 14 December 2026 (below).*
- **Taken when this PC would start it** (fix, 14 December 2026, after the owner's two PCs on the 12 December
  single-shot image showed the enrolment page). The earlier system is taken when the slot check gives the answer this
  PC's own start accepts for a slot it starts (`0031-thinclient-verify`): on a release stick, or a desktop installed
  from one, only `verified`; on any other stick or desktop also `unverified` (no signed list in that slot). Every
  `refused` (a changed file, a list that is not ours, a stray system layer) stays refused everywhere. Why this is no
  weaker: such a PC already starts that unverified system as its good slot, with its vault open, so whoever could
  plant a company in it could already run anything there; the release stick's stricter rule is kept. The check's
  answer is kept with the enrolment (`checked`) and shown by `thinclient-enrol status` and the support report.
- **A trial without its company is not marked good** (fix, 14 December 2026). When the earlier system named a company
  that was not taken, the new version shows the enrolment page and is not marked good while it does, so it goes back
  to the version before after its two starts (GRUB's tries, systemd-boot's boot counting) instead of staying on the
  page at every start. Enrolling there marks it good at once. A PC with no company to take (a new stick, a weak PC, an
  update from one Universal Client to the next) is marked good as before. *Replaces* "marked good 90 seconds after
  the kiosk starts" for that one case.
- **The address must be the settings server's** (fix, 14 December 2026). The page does not follow a redirect, and an
  address that redirects (an ERP behind its sign-in page) or answers with a web page is refused with
  `not-settings-server`, which says to type the settings server's address. When the earlier system's company was not
  taken, the page fills in that system's settings server.
- **Branding:** neutral (ours) until enrolment; then the company's logo from the bundle as the start screen's built-in
  logo, and the logo the signed settings name once they arrive (as before).
- **The QR code** is read by zxing-cpp (Debian 13's `zxing-cpp-tools`, Apache-2.0): Chromium shows the USB camera on
  the enrolment page (the only page allowed the camera without asking) and sends a frame a second to the page's own
  program, which runs `ZXingReader`. The same package's `ZXingWriter` draws the sheet's QR code. Without a camera the
  page is typing only.

### Code

| What | Where |
|:--|:--|
| The code, the server address, the QR text, the bundle's checks, keeping it, what it becomes on the PC, migration | `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcenrol.py` |
| At start (`start`), the page (`serve`, 127.0.0.1:8769), `status` | `rootfs/usr/local/sbin/thinclient-enrol`, `thinclient-enrol.service` (before the settings), `thinclient-enrol-page.service` |
| The start page and the Wi-Fi page lead to the enrolment page | `rootfs/usr/share/thinclient/pages/start.html` (`enrol-needed.js`), `thinclient-wifi` (`desk_url`) |
| P248: no network before the server is asked; the Wi-Fi button; the adapter without a driver | `thinclient-enrol` (`has_network`, `network`, `NO_NETWORK`, `GET /network`, the `no-network` answer of `POST /enrol`), `tcnet.py` |
| The kiosk may open the page; only it gets the camera | `tcsettings.chromium_policy` (`URLAllowlist`, `VideoCaptureAllowedUrls`) |
| The bundle's servers stand in for empty settings | `thinclient-settings` (`load`), `tcenrol.fill_settings` |
| The Universal profile; the image's defaults; `zxing-cpp-tools` | `thinclient.py` (`universal`, `universal_errors`, `rootfs_files`, `CORE_PACKAGES`) |
| The bundle and the code from the company's profile | `sign_settings.py` (`enrolment`, `write_sheet`, `check_bundle_signature`, `--show-enrolment`, `--enrol-server`) |
| The server serves `enrol.json` and its signature | `integrations/headscale/settings-nginx.conf` |

**Refusals** (`tcenrol.REFUSALS`; the page shows the text, the log names the code):

| Code | The person sees | What to do |
|:--|:--|:--|
| `code-format` | The enrolment code has 24 letters and digits. | Type the whole code (dashes and spaces may be left out). |
| `code-typo` | The enrolment code has a typing mistake. | Check each character against the sheet. Nothing was fetched. |
| `server` | The server address is not a plain address. | Type only the address (a host name, no `https://` and no path). |
| `unreachable` | The server could not be reached. | The PC has a network (P248 checks that first): check the address, and that the company's server is up and reachable from this network. |
| `not-found` | This server has no enrolment for thin clients. | The address is wrong, or the company has not published `enrol.json` (SOP, step 1). |
| `not-settings-server` | This address is not the company's settings server. | Type the settings server's address from the sheet (often the private-network server), not the ERP's, or scan the QR code. |
| `too-large`, `bad-bundle` | The server sent an enrolment this device cannot read. | The company's administrator signs and publishes it again with the current tool. |
| `code-mismatch` | The code does not belong to this server's company. | The code or the address is wrong (or the server is not the company's). |
| `bad-signature` | The server's enrolment is not signed by the company's key. | Tell the company's administrator: the published bundle was changed or signed with another key. |
| `bad-logo` | The company's logo does not match its enrolment. | The company's administrator publishes the bundle and the logo together again. |
| `enrolled` | This device already belongs to a company. | Erase it first (P233) to move it to another company. |
| `no-place` | This device has nowhere to keep its enrolment. | Report it (support report): the vault could not be opened. |
| `no-network` (P248) | No network. Connect a network cable, or choose a Wi-Fi network. (With a Wi-Fi card: the "Choose a Wi-Fi network" button. With an adapter without a working driver: "A USB Wi-Fi adapter was found but has no working driver: <USB ID>". Without a Wi-Fi card: "This PC has no Wi-Fi card.") | Plug in a cable, or choose a Wi-Fi network. An adapter without a working driver: tell the administrator its USB ID (the support report has it too). Nothing was fetched. |

**Settings:** `universal` in the image profile (`false`; README). No new setting in the signed file: the code length,
the address of the bundle (`/thinclient/settings/enrol.json`), the page's port (8769; 8768 is the Web app's helper, P219) and the limits (bundle 96 KB,
logo 2 MB, camera frame 3 MB, fetch 20 seconds) are fixed in `tcenrol.py` and `thinclient-enrol`, because a company
changing them would break its own enrolment.

**Tests:** `tests/test_thinclient_enrol.py` (P248: `NoNetwork`); `tests/test_thinclient_wifi.py` (P248: `UsbWifi`).

### Setup checklist

1. The Universal image built and tried (SOP thin-client image), published as the update for every company.
2. For each company: its settings profile with `settings.url`, `settings.keyring_b64` (and spare) and
   `tailnet.login_server`; `sign_settings.py` run with the current tool; `enrol.json` and `enrol.json.sig` published
   beside `settings.json`; the settings server's configuration with the `enrol.json` route (this pull request).
3. The sheet printed for whoever sets up PCs (server address, code, QR code); the code checked once on one PC.
4. One PC enrolled and approved end to end before the rest.

### Tried in the virtual PC (13 December 2026)

See the pull request and the private release record.

### The boot entries say "Thin Client" (owner, 15 December 2026)

The owner saw the company's name as a boot entry on an installed PC: "its not <company> until its enrolled". Every
boot menu line and the PC's firmware boot entry are now named **"Thin Client"**, the same on every image and every
company. *Replaces* P206's brand-named boot entries (10 December 2026, "the deployment's name on the boot menu"). The
company's branding after enrolment (its logo on the start screen, the Desk) is unchanged.

- **Workflow:** nothing to do. A stick or desktop that takes the update shows "Thin Client" in its systemd-boot menu
  at once, in its GRUB menu once the new boot files are taken, and, after its first good start on the new version,
  its firmware boot entry is renamed (an office desktop's, or an erased PC's). A Windows-installed desktop whose
  entry Windows manages keeps its old name until `install.cmd` (TC_INSTALL drive) is run again, which renames it.
- **Logic:** efibootmgr cannot rename an entry, so the update makes a new one with the same loader on the same
  partition, puts it in the old entry's place in BootOrder and then deletes the old one (a stop half-way leaves one
  entry too many, never none). Only our entries: `\EFI\thinclient\shimx64.efi`, and `\EFI\BOOT\BOOTX64.EFI` only on
  an internal (not removable, not USB) disk's `TC_EFI` partition. Entries Windows manages (their data names a BCD
  object) are left alone: Windows keeps its own copy and its record names it, so changing it underneath could leave
  that record pointing at nothing. It runs once (`fw_name` in the boot state); a failure is tried again at the next
  good start. A Linux installer's record copy on the EFI partition follows the new entry number, and "Remove from
  this PC" also finds the entry by its loader when the recorded number is gone. The firmware's entries are not part
  of the vault's seal (P224 seals to PCRs 4, 7 and 9), so the rename costs no approval.
- **Code:** `tcsdboot.BOOT_NAME`, `thinclient.BOOT_NAME` (`boot-name.txt`), `build_stick.sh`, `build_desktop.sh`,
  `thinclient-stick` (`slot_info`, `sd_wanted`, `firmware_name`, `record_follows`, `partuuid_label`),
  `rootfs/usr/local/lib/thinclient/tcfwentry.py`, `thinclient-make-stick`, `thinclient-erase-install`,
  `linux/install-thinclient.sh`, `linux/uninstall-thinclient.sh`, `windows/install-thinclient.ps1`; tests
  `tests/test_thinclient_fwentry.py`, `tests/test_thinclient_desktop.py`. No setting: the name is the same everywhere.

### One code: the server address, then the approval (P235 follow-up, owner, 15 December 2026)

The owner, 15 December 2026: a new PC showed two codes (the 24-character enrolment code, or its QR code, and then the
approval code); now there is **one code**. The first-start page asks for the company's server address only, and the
approval gives the PC the company's settings key to trust. *Replaces, from this update on,* the enrolment code and its
QR code on the page ("A new PC" in the workflow above, and "The code proves the company's key" in the logic).

**Workflow**

- **A new PC (or one that was reset):** after the start screen (and, without a cable, the Wi-Fi page) it shows **"Set
  up this Universal Client"** with one field, **Company server address** (the company's private-network server). The
  empty field shows the organization's own address greyed when the PC knows it, else nothing (section 18.11; before,
  the sample `vpn.example.com`). The person types it and presses "Set up". The PC then shows **"This PC needs your company
  administrator's approval"**, the address typed and **one approval code**. The company's administrator approves that
  code (page "Thin clients waiting", or `approve-thinclient.sh` on the control server; SOP "Approving a thin client").
  The PC joins, keeps its company, gets its settings and logo, and the Desk opens.
- **The address already known** (P235 follow-up, owner, 17 December 2026: "yes add it to next update"): while the PC
  waits for that server's approval code, the page shows only "Asking <address> for this PC's approval code…" and
  "Type another address", without the sentence "Type your company's server address, as your administrator gave it."
  (also when the page is opened afresh: `page_html` in `thinclient-enrol`). "Type another address" brings the sentence
  and the field back. With no address known the page is as before.
- **Wrong address typed:** "Type another address" on the page, or restart the PC: before the approval nothing is kept,
  so it asks again. After the approval the PC belongs to that company; to move it, reset it (below) or erase it.
- **A PC enrolled before** (with a code, or taken from the system it updated from): nothing to do. It keeps its
  company and its key and is never asked again.
- **New sticks written from the 20261214 image** still show the page with the code (their system is from before this
  update) until they take the update, which needs their company first. So the company's sheet with the code stays
  in use for them; "Make a new stick" from a PC that has this update writes a stick that asks for the address only.
- **Reset this thin client:** hold Space (or Shift) while the PC starts, choose **"Reset this thin client"** (the last
  line), type `RESET`. The PC restarts, removes its company and shows the first-start page. Then the address, and
  the approval again, as a new PC. The administrator removes the PC's old node on the control server (SOP).

**Logic**

- **Trust comes from the approval** (owner, 15 December 2026: "a PC trusts a company only after that company's admin
  approves it"). Before the approval the PC keeps nothing and uses no settings: the bundle it read waits in memory
  (`/run/thinclient/enrol-pending.json`), and the browser stays locked down with the image's defaults. Only once the
  PC has joined the private network of the server typed, which the control server allows only after an
  administrator's approval, does it fetch the bundle again and pin the company's key, as an enrolled PC always did.
- **The server that approves is the server that gives the key.** The PC asks to join the address typed and no other:
  a bundle that names another private-network server is refused (`other-login-server`), so a server cannot send the
  PC to a real company's administrator while handing it its own key. After the approval the key must be the one the
  PC saw before it (`key-changed` otherwise: nothing is kept and the PC leaves that network), and the bundle must be
  signed by that key (`bad-signature`).
- **What protects a PC from a wrong or fake server:** the address must answer over https with a certificate valid for
  that name (the system's own certificate check), serve a signed bundle and run the private-network server named in
  it; a real company's server at a mistyped address never approves a PC its administrator did not expect; and nothing
  is trusted before an approval. *What it does not protect against, and the enrolment code did:* a person who types
  an address an attacker controls (with a valid certificate for it) and whose administrator then approves the PC. The
  code tied the PC to the key printed on the company's sheet; the address alone ties it to whoever runs that address.
  The owner chose one code with that trade-off (15 December 2026).
- **Why not fetch the key over the private network itself:** it would come from the same server, checked by the same
  certificate (the private network's own control channel is reached at that address over https), so it adds no
  trust, and it would need a new route and policy on every company's server.
- **Before the approval the PC may tell the ERP it waits** (P234): it reads the company's signed settings only for the
  Desk's address, checked with the key in the bundle, and uses it for that message only. Nothing else of them is used.
- **The address typed is the private-network server's name.** On the usual setup it is also where the settings and
  `enrol.json` are served (`/thinclient/settings/` on the same name). A company whose settings live elsewhere still
  publishes `enrol.json` on the private-network server's name.
- **Reset removes the company and nothing else** (owner, 15 December 2026). Removed: the enrolment and the pinned
  settings key, the private-network node state (the PC's identity there), the kept settings and logo (the company's
  branding), the address hint and a single-use key not used yet. Kept: the system slots and their updates, our update
  keys in the image, saved Wi-Fi networks, the vault itself and the support log. The menu line only leaves a mark on
  TC_DATA after `RESET` is typed; the removal happens at the next normal start, because only that start opens the
  vault (it is sealed to it, P224). A vault that does not open keeps the mark for the next start. After a reset, the
  company of a system the PC updated from is never taken again (migration). The desktop's boot-menu wait, written from
  the company's settings, stays until the next company's settings replace it.
- **A PC enrolled before keeps its company:** its kept enrolment (source `enrolled` or `migrated`) is read and checked
  exactly as before. The new source is `approved`; its code (shown in `thinclient-enrol status` and the support report)
  is still the keyring's fingerprint.

**Code**

| What | Where |
|:--|:--|
| The address only; the bundle checked before the approval; the server to join | `thinclient-enrol` (`begin`, `PAGE`, `POST /enrol`, `GET /status`), `tcenrol.verify_signed`, `tcenrol.login_server_for`, `tcenrol.pending_record` |
| After the approval: joined that server, the same key, kept | `thinclient-enrol complete` (`joined`, `finish`, `refuse_after_approval`), `tcenrol.check_after_approval`; `thinclient-tailnet.service` (`ExecStartPost`) |
| The approval page names the address; the ERP is told the PC waits | `thinclient-tailnet` (`first_approval`, `approval_page`, `announcer`) |
| A node of another address typed before is dropped | `thinclient-enrol` (`begin`, `enrolment-node.json` with the saved state) |
| Reset: the menu line, the word, the mark | `tcsdboot.py` (`tc-l0-reset`), `templates/stick-grub.cfg`, `templates/desktop-grub.cfg`, `thinclient-install` (`reset`), `thinclient-reset`, `thinclient-install.service` |
| Reset: what goes and what stays; no migration after it | `thinclient-enrol` (`reset_if_asked`, `reset_company`, `RESET_STATE`, `RESET_DATA`, `RESET_DONE`, `migrate`) |
| No page has the camera | `tcsettings.chromium_policy` (`VideoCaptureAllowedUrls` empty) |

**Refusals** (new; the table above has the rest):

| Code | The person sees | What to do |
|:--|:--|:--|
| `other-login-server` | This server sends its PCs to another private-network server, so it is not the company's server. | Type the address of the company's private-network server (from the administrator). The company's administrator checks that `tailnet.login_server` in its profile is that same name. |
| `key-changed` | The company's settings key changed while this PC waited for its approval. Nothing was kept. | Type the address again; a new approval follows. If it happens again, the company's administrator checks what is published (`enrol.json`). |

`code-format`, `code-typo` and `code-mismatch` appear only on images that still ask for a code (20261214 and earlier).

**Settings:** none new. Fixed in `thinclient-enrol`: after the approval the bundle is fetched up to 6 times, 10
seconds apart (`COMPLETE_TRIES`, `COMPLETE_WAIT`), then the join is tried again by systemd 30 seconds later; the page
says the server has given no code yet after 2 minutes.

**Setup checklist**

1. The company's `enrol.json` and its signature published beside `settings.json` on the private-network server's
   name, and `tailnet.login_server` in its profile is `https://` and that same name (`sign_settings.py` as before).
2. The address given to whoever sets up PCs: the private-network server's name. Keep the sheet with the code for
   sticks written from the 20261214 image.
3. One PC set up with the address and approved end to end; one PC reset from the start menu and set up again.
4. The administrator knows to remove a reset PC's old node on the control server.

**Tried in the virtual PC (15 December 2026):** see the pull request.

## 9. The monitor and the power-off when nobody uses the PC (P251)

The owner, 14 December 2026: "let the thinclient switchoff the monitor and also power down if the wait is longer", for
the next image.

### Workflow

- **Day one (the company's administrator):** nothing to do for the defaults: the monitor goes off after 10 minutes
  without input and the PC powers off after 60 minutes at the sign-in page. Other times go into the company's settings
  profile (`"power": {"screen_off_minutes": 15, "poweroff_minutes": 120}`, 0 = never) and are signed with
  `sign_settings.py` as any other setting (SOP [The thin-client image](../sop/thin-client-image.md), the signed
  settings file). Every thin client takes the new times within its settings interval (5 minutes) and applies them at
  once, without restarting the kiosk.
- **During the day (office staff):** a person who leaves their desk finds the monitor dark; moving the mouse or
  pressing a key brings it back at once, with the Desk exactly as they left it. Nobody is signed out by the monitor
  going off.
- **At the end of the day:** a person who signs out and walks away leaves the PC on the sign-in page. After
  `power.poweroff_minutes` without input it shows, for its last minute, "This PC turns off in 60 s — move the mouse to
  keep it on", then powers off cleanly. A person who forgets to sign out is not powered off: the monitor only goes
  dark, and the PC stays on until they come back (the Desk's own session time still applies).
- **The next morning:** the person presses the PC's power button, as with any PC (or the PC's firmware wakes it at a
  set time, where the PC has that setting; nothing on the thin client switches it on).
- **Exceptions:** while an update, an install or a new stick is being written the PC never powers off; it tries again
  once that has finished and the minutes have passed again from the last input.

### Logic

- **Two settings, minutes with no key, mouse or touchpad input** (owner, 14 December 2026):

  | Setting | Default | Range | Who may change it |
  |:--|:--|:--|:--|
  | `power.screen_off_minutes` | 10 | 0 to 120; 0 = never | the company's administrator, in the signed settings |
  | `power.poweroff_minutes` | 60 | 0 to 1440; 0 = never | the company's administrator, in the signed settings |

  10 minutes saves the monitor's power without darkening a screen someone is reading; 60 minutes at the sign-in page
  means the office is empty or the person forgot the PC, and a powered-off thin client loses nothing (it keeps nothing).
- **The monitor goes off on the sign-in page and in a session alike**; input brings it back at once and nothing ends.
- **The PC powers off at the sign-in page only, never in a session.** Someone counts as signed in while a Work or
  Personal session is open in the session log (P236), and from the moment a signed-in Desk reports in (it asks for
  the session status at every load) until its sign-out or the next kiosk start, so a Desk whose session ticket did
  not come through still counts. When the session service starts again under open sessions, they count as signed in
  until the next kiosk start. Any doubt, such as the session service not answering, keeps the PC on.
- **Never while an update or an install is being written** (the stick's update, boot files, install drive and good
  mark; the install or erase on this PC; a new stick).
- **A notice in the last minute**, with the monitor on, over the sign-in page; any input cancels it.
- **Older images:** both settings stay out of the signed file at their defaults, so an image built before P251 takes
  the file; an image since P222 leaves out the group it does not know. Older images simply have neither behaviour.
- **What it replaced:** before P251 the monitor stayed on and the PC stayed on until someone switched it off.

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/lib/thinclient/tcsettings.py` (`DEFAULTS['power']`, `LIMITS['power.*']`, `check`, `files`) | The defaults, the ranges, and `/etc/thinclient/power.json` (group `power`: nothing restarts) |
| `thinclient.py` (`DEFAULTS['power']`, `operational`, `leave_out_defaults`), `sign_settings.py` | The build profile and the signed file; the group left out at its defaults |
| `rootfs/usr/share/thinclient/sway/config` | swayidle's hooks (30 seconds idle; the resume turns every output on first) and the hidden `power` bar |
| `rootfs/usr/local/sbin/thinclient-profile-ctl` (`presence`, `desk_seen`) | Signed in or not, and how long the seat has been idle |
| `rootfs/usr/local/sbin/thinclient-web-helper` (`/session/status`) | Marks the Desk's status call (`desk: true`) |
| `rootfs/usr/local/lib/thinclient/tcpower.py` (`decide`, `busy`, `settings`) | The decision; the units and programs that write an update |
| `rootfs/usr/local/sbin/thinclient-power` (+ `thinclient-power.service`) | Every two seconds: the monitor off (`output * power off`), the notice (`bar power mode overlay`), the power-off (`systemctl poweroff`, checked once more just before); `thinclient-power status` prints what it would do |
| `rootfs/usr/local/lib/thinclient/tcpower-bar` (`run`) | The notice's text, from `/run/thinclient/power-notice.json`; it ends quietly (exit 0) when swaybar, which reads it, goes away |

When the kiosk restarts or sway reloads its bars, the old swaybar goes away and the bar's next line meets a closed pipe.
Until 24 December 2026 that ended in a traceback in the journal at the flush (found 23 December 2026 in a desk VM, at
the moment its kiosk started; the owner, 23 December 2026: "go" to putting it on the next thin-client update list). Now `tcpower-bar` stops quietly; nothing changes on the
screen (the new sway starts its own bar).

Its log lines ("no input for N min: monitor off", "monitor on again", "the PC turns off in N s ...", "nobody signed in
and no input for N min: powering off") are in the support report (`thinclient-power` is one of its units). Tests:
`tests/test_thinclient_power.py`, `tests/test_thinclient_personal.py` (`Presence`), `tests/test_thinclient_sway.py`.

### Setup checklist

1. Decide whether the defaults (10 and 60 minutes) suit the company; if not, put the `power` group in the company's
   settings profile.
2. `sign_settings.py` and publish (SOP [The thin-client image](../sop/thin-client-image.md)).
3. On one thin client: leave it at the sign-in page and check that the monitor goes dark, comes back with the mouse,
   and that the PC powers off after the notice; sign in and check that it does not.

## 10. The restart notice after an update (P258)

The owner, 15 December 2026: "when a delta is installed, can we give a small popup asking them to reboot to get new
updates?", then "go, include it into this delta".

### Workflow

- **Day one (the company's administrator):** nothing to do for the default (the notice comes back 4 hours after
  **Later**). Another time goes into the company's settings profile (`"update": {"remind_hours": 8}`, 1 to 24) and is
  signed with `sign_settings.py` as any other setting (SOP [The thin-client image](../sop/thin-client-image.md)).
- **When an update arrives (office staff):** the thin client fetches a new version in the background, as before, and
  writes it into its spare slot. From then on a small notice sits in the bottom-left corner of the screen, over the
  Desk or the sign-in page: "An update is ready. Restart to finish it.", with two buttons. Work goes on as usual: the
  notice never takes the keyboard (typing stays where it was) and covers only its corner.
  - **Restart now** on the Desk: the Desk's usual sign-out runs. Web downloads not saved yet are offered first (Save to
    my Drive, Delete them, Stay signed in), then unsaved work in the applications ("Sign out anyway" or "Stay signed
    in"). Once the person has signed out, the PC restarts a few seconds later and comes back on the new version. On the
    sign-in page or the enrolment page (nobody signed in) the PC restarts at once.
  - **Later:** the notice goes away and comes back after `update.remind_hours`.
- **Exceptions:**
  - **"Stay signed in"** in the sign-out: nothing restarts. The notice comes back after 5 minutes. (A sign-out within
    those 5 minutes still restarts, because the person asked for it.)
  - **Something is being written** (another update, an install, a new stick): "An update is being written. Try again in
    a minute."; nothing restarts.
  - **The Web window is in front:** it covers the Desk's corner, so the notice shows again when the Desk is in front.
    The personal profile (P236) shows no notice; it appears again on the Desk or the sign-in page.
  - **Nobody answers it:** the PC keeps running the old version until it is restarted in any way (switched off at the
    evening, the idle power-off of P251, a power cut). The PC never restarts by itself.

### Logic

- **A notice the person answers, never an automatic restart** (owner, 15 December 2026): a restart under someone's
  work loses it; a person who sees the notice chooses the moment.
- **Restart now goes through the Desk's own sign-out** (owner's go for P258, 15 December 2026): the sign-out's save
  step for Web downloads (P219, owner, 10 December 2026: "at the logoff, let the user get a notice saying his files in
  memory need to be stored") and its "Unsaved work" question are never bypassed. The thin client restarts only after
  the Desk told it the sign-out went ahead, and only once nobody has been signed in for 8 seconds, so the Desk's own
  sign-out requests (the sign-in service, the applications) go out first.
- **Never while something is being written** (as P251's power-off): the update, boot files, install drive, an install
  or erase, a new stick.
- **The setting:**

  | Setting | Default | Range | Who may change it |
  |:--|:--|:--|:--|
  | `update.remind_hours` | 4 | 1 to 24 | the company's administrator, in the signed settings |

  4 hours: about half a working day, so a person who chose Later in the morning sees it again after lunch.
- **Older images:** the setting stays out of the signed file at its default, so images built before P258 (and before
  P222, which refuse names they do not know) take the file; images since P222 leave out a group they do not know.
- **What it replaced:** before P258 nothing said an update was waiting; it started at the next restart, whenever that
  came.

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/sbin/thinclient-stick` (`update`) | After the new version is in the spare slot and marked for the next start: `/run/thinclient/update-ready.json` (version and slot) |
| `rootfs/usr/local/lib/thinclient/tcupdate.py` (`Notice`, `settings`, `read_ready`, `write_ready`) | The notice's logic: shown, Later, Restart now, the wait for the sign-out (5 minutes), the 8 seconds after it |
| `rootfs/usr/local/sbin/thinclient-profile-ctl` (`update`, `update-later`, `update-restart`, `update_tick`) | The kiosk user's requests; every 5 seconds, the restart (`systemctl reboot`) once due; a Work sign-out while a restart waits does not bring the start screen back first |
| `rootfs/usr/local/sbin/thinclient-consent-host` (`update_answer`) | The extension's helper: `update-status`, `update-later`, `update-restart` to the service, answers back |
| `rootfs/usr/share/thinclient/consent-extension/background.js`, `update-notice.js`, `manifest.json` | Asks every 30 seconds, sends the state to every page; draws the notice (closed shadow root, `tabIndex` -1, a press keeps the focus, `isTrusted` clicks only); on the Desk presses `#ph-signout` |
| `rootfs/usr/local/lib/thinclient/tcsettings.py` (`DEFAULTS['update']`, `LIMITS['update.remind_hours']`, `check`, `files`), `thinclient.py` (`leave_out_defaults`) | The setting, its range and `/etc/thinclient/update-notice.json` (group `update`: nothing restarts) |

Refusals of `update-restart` (HTTP 409 on the service's socket, shown on the notice): `no-update` (no update is
waiting), `busy` (something is being written), `signed-in` (someone is signed in and the page has no Desk sign-out).
Asked, but no answer in time (`tcweb.Unanswered`): `not-answered`, "No answer yet. The PC may still restart." (it
may: the service can still take it; 1 January 2027, our own words, on the text review list). The notice shows only
these fixed lines (`UPDATE_TEXTS` in `thinclient-consent-host`, the same list in `update-notice.js`), never a
service's own words; anything else, a service that is not running too: "The restart could not be started. Try again
in a minute." (`failed`).
Log lines of `thinclient-profile-ctl`: "restart asked for on the update notice: now | after-sign-out", "restarting
for the update (Restart now on the notice)". Tests: `tests/test_thinclient_update_notice.py`.
`THINCLIENT_UPDATE_REMIND_SECONDS` (in the service's environment) replaces the hours by seconds for a virtual PC's
test; it is never set on a thin client.

### Setup checklist

1. Decide whether 4 hours suits the company; if not, put the `update` group in the company's settings profile, sign
   and publish it.
2. Publish an update (SOP [The thin-client image](../sop/thin-client-image.md)).
3. On one thin client: wait for the notice (or run `thinclient-stick update` from support), press Later and check that
   it goes; then press Restart now on the Desk and check that the sign-out runs and the PC comes back on the new
   version (`thinclient-stick status`).

## 11. The start menu by how the PC started, and "Remove Windows from this PC" (P265, P266, P259, P270)

> **Replaced by P296 (owner, 18 December 2026), from the update that carries it:** the start menu is our own program
> and its lines and words are those of section 15 ("The start menu (P296)"). The tables below are kept as the record of
> what images before P296 show. "Remove Windows from this PC" and its two ERASE warnings stay; the line now reads
> "Remove Windows (keep the thin client)".

The owner, 15 December 2026, with photos of an old PC installed on its own disk (it showed the stick's menu) and of an
all-in-one next to Windows (its menu showed by itself at every start, with the old version and a company's name):
"ok, agreed. add it to next update" for both tables below; "keep 'Thin Client'"; and for removing Windows: "this is such
a dangerous task. pl add multiple warnings.. atleast make the user type ERASE two times. tell him this can't be undone".

### Workflow

- **Every start:** no menu; the thin client starts. Holding **Space** (every PC) or **Shift**/**Esc** (a PC that GRUB
  starts) shows the menu. The menu shows only what applies to how the PC started:

  | How the PC started | Menu (Shift) |
  |---|---|
  | From a USB stick, on a PC with the thin client next to Windows or Linux | Thin Client · Check PC compatibility to install Thin Client alongside your OS (P293) · Install on this PC (keep Windows) · Erase this PC and install the thin client only · Make a new stick · Reset this thin client · Remove the thin client from this PC · Remove Windows from this PC |
  | From a USB stick, on any other PC (no other system next to the thin client, or nothing installed) | Thin Client · Check PC compatibility to install Thin Client alongside your OS (P293) · Install on this PC (keep Windows) · Erase this PC and install the thin client only · Make a new stick · Reset this thin client · This PC's own system (only if this PC has one) |
  | From this PC's disk, next to Windows or Linux | Thin Client · Windows · Make a new stick · Reset this thin client |
  | From this PC's disk, thin client only | Thin Client · Make a new stick · Reset this thin client |

  The menu change of 16 December 2026 (owner: "agreed. add it to this update", with the P274 update): the two "Remove"
  lines moved from the PC's own menu to the stick's. **Replaced:** P265/P266 of 15 December 2026 had them on the PC's
  own menu ("... · Reset this thin client · Remove the thin client from this PC · Remove Windows from this PC"), and the
  stick showed "Remove the thin client from this PC" whenever the thin client was installed on the PC. On the stick,
  next to more than one system, each gets its own "Remove" line ("Remove Windows from this PC · Remove Linux from this
  PC"); two Windows get their versions ("Remove Windows 10 from this PC"). The stick's menu is written at its normal
  starts, so it shows what the PC it last started on has: start the stick normally once on the PC first.
- **After an update:** the first start runs the new version, with no menu. If it does not come up, the PC starts the
  previous version by itself at the next start (no menu either), and the next support report says so (`thinclient-stick
  status`). Once the new version is marked good (90 seconds after the kiosk is up), the previous version's line goes.
- **An update started by hand right after a start** (support, `thinclient-stick update` within 90 seconds): it is kept
  and starts at the next restart (P259).
- **Remove Windows from this PC** (an office's administrator or support, on the PC itself, from a thin-client stick; SOP
  [Removing Windows or Linux from a thin-client PC](../sop/thin-client-remove-other-system.md)):

  | Step | Text | Choices |
  |---|---|---|
  | Start | **Remove Windows from this PC.** WARNING: this erases Windows and everything stored in it: programs, files, documents. **This cannot be undone.** The thin client stays and keeps working. | type ERASE: next · Enter: stop |
  | Second warning | **Last check.** Windows and all its files will be erased now. **This cannot be undone.** Make sure nothing on Windows is still needed. | type ERASE again: go ahead · Enter: stop |
  | Working | Removing Windows… about 1 minute. Don't switch off the PC. | wait |
  | Done | **Done.** Windows is removed. Press Enter to restart the PC. | Enter: restart |
  | Failed | Windows could not be removed. The thin client still works. | Enter: back to the menu |

  The word "Windows" follows the system found ("Linux"; "the other system on this PC" when it cannot be told). Any
  other answer than ERASE at either step stops with nothing changed. Afterwards the PC restarts into the thin client,
  which then has the thin-client-only menu.
- **Remove the thin client from this PC** (from a stick, on a PC with the thin client next to another system): the
  desktop's remove screen ("This removes the thin client's boot entry ...", REMOVE typed), acting on the PC's disk; the
  PC then starts Windows (or Linux) again. The upgrade choice stays on "Install on this PC (keep Windows)".
- **A disk behind Intel VMD** (Windows shows "Intel(R) ... RST Premium Controller"): the installers list it (P270).
  Older RST "remapping" (PCs of 2017 to 2020) still needs the BIOS set to AHCI.

### Logic

- **The menu by how the PC started** (P265, owner, 15 December 2026): lines that make no sense on a PC were confusing,
  and "Remove" on a thin-client-only PC would leave a PC that starts nothing. A thin-client-only PC goes back to
  Windows only through Windows' own installer.
- **Install, erase and remove always refuse the disk the PC started from**, whatever the menu shows. The desktop's own
  removal (P265) was the one exception; since the 16 December menu change the removals run from a stick, so the stick
  never removes from itself and the PC's own disk is not running while it is changed. "Remove the thin client from this
  PC" still needs another system on the PC to start instead ("This PC has no other system to start: the thin client
  stays. Nothing was changed.").
- **"Thin Client" on every line** (owner: "keep 'Thin Client'"; before: the brand, "(new version)", "(new boot
  files)", "(GRUB)"). systemd-boot shows two lines of the same name with their versions. GRUB starts a trial from the
  one line; systemd-boot has no hidden lines, so while a new version is on trial its Shift menu also lists the previous
  one (the hidden menu starts the new one; the old line goes once the new one is marked good).
- **The update writes the menu for the case the PC is in** at every good start: a stick's or an erased PC's grubenv
  gets `tc_case=disk` on the PC's own disk; systemd-boot's lines are written for the case; a desktop's GRUB reads its
  "Remove" lines from `menu-extra.cfg` on TC_DATA. So an erase-installed disk gets the thin-client-only menu, and
  older installs lose the brand names. The wait comes from the signed settings (`boot_menu.seconds`, default 0:
  hidden; P249), so an older installer's 1-second wait goes with the update.
- **"Remove Windows" deletes only that system:** its partition (signatures wiped, then the entry deleted; the space
  stays unused); with the last Windows also the disk's Microsoft reserved and recovery partitions, `\EFI\Microsoft` and
  the firmware entries that start Windows Boot Manager (a second Windows keeps them: they start it too). Linux: its
  root and the Linux partitions its `/etc/fstab` names (never one under `/mnt`, `/media` or `/run`, never an EFI
  partition), its `\EFI\<id>` folder (never `debian`, ours) and the entries that start it. Never: TC_* partitions, an
  EFI partition, a mounted partition, a removable or USB disk, a disk without GPT. A partition that changed since it
  was found stops the removal before anything. Data partitions of Windows (a D: drive) are not removed.
- **Two warnings and ERASE twice** (owner), with "This cannot be undone." on both. No "remove all".
- **P259:** the good mark leaves the other slot's trial alone while it was not started (GRUB: its tries still 2;
  systemd-boot: its line still `+2-0`); a trial that was started and came back is cleared as before. A version whose
  trial was cleared before it ever started (the vault could not be sealed for it) is marked `untried` and tried again
  at the next update check, without fetching it again.
- **P270:** `vmd` is loaded in the start-up image and the running system; a profile cannot drop
  `kernel/drivers/pci/controller`.

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/lib/thinclient/tcsdboot.py` (`stick_entries` with `case`, `installed_here` and `others`, `desktop_entries`, `os_entry_id`, `other_entries`) | systemd-boot's lines per case; ids `tc-m4-install`, `tc-m3-erase`, `tc-m0-makestick`, `tc-l0-reset`, and on a stick on a PC with the thin client next to another system `tc-k1-removetc`, `tc-k0-os<n>-<id>` (sorted highest first; never the default). `tc-m1-remove` (P265) is gone |
| `rootfs/usr/local/lib/thinclient/tcothers.py` (`find`, `name_them`, `plan`, `windows_version`) | The other systems, looked at read-only; their names; what "Remove" deletes |
| `rootfs/usr/local/sbin/thinclient-stick` (`boot_case`, `installed_here`, `other_systems`, `grub_menu_files`, `sd_wanted`, `good`, `trial_pending`, `update`) | Writes the menu for the case at every good start; P259's kept trial and `untried` retry |
| `templates/stick-grub.cfg` (`tc_case`, `tcinst`, `tcown`), `templates/desktop-grub.cfg` (`tc_remove_tc`, `tc_remove_os`, `menu-extra.cfg`, `menu_once`) | GRUB's menus per case |
| `rootfs/usr/local/sbin/thinclient-remove-system` | The agreed screens; exit 0 removed, 1 stopped, 3 failed (the PC restarts into its menu: `systemctl reboot --boot-loader-menu=30`, or `menu_once` for GRUB); device names and errors go to `make-stick.log` on TC_DATA (sent by the support report), never on the screen |
| `rootfs/usr/local/sbin/thinclient-install` (`main`, `do_remove`, `do_remove_self`, `remove_setup`) | `tc_mode=remove` with `tc_os=` → `thinclient-remove-system`; from a stick (`do_remove`) → the PC's setup, the desktop's remove screen, refused when no other system is on the PC; on a desktop (menus written before the 16 December change) → its own removal with `/usr/local/share/thinclient/linux/uninstall-thinclient.sh` (`thinclient.SELF_UNINSTALL`) |
| `thinclient.py` (`STICK_MODULES`, `KEEP_MODULE_DIRS`), `rootfs/etc/modules-load.d/thinclient-disks.conf` | P270: `vmd` |

Tests: `tests/test_thinclient_start_menu.py`, `tests/test_thinclient_stick.py` (P259, P270), `tests/test_thinclient_install.py`,
`tests/test_thinclient_sdboot.py`.

### Setup checklist

1. Publish the update (SOP [The thin-client image](../sop/thin-client-image.md)); nothing to set.
2. On a PC next to Windows: hold Space at the start and compare the menu with the table (no "Remove" line); start a
   stick normally on it once, then hold Space at the stick's start: both "Remove" lines. On an erase-installed PC and
   a stick on it the same, without "Remove" lines.
3. Before removing Windows on a real PC: follow the SOP (its data saved, the person's agreement written down).

## 12. Each start uses only its own device's partitions (P274)

The virtual-PC round of 16 December 2026 found it (case c3): a stick started on a PC that "Erase this PC and install the
thin client only" had written ran the stick's kernel with the PC disk's system, while its data and vault came from the
stick. Sticks and such disks carry the same partition names (`TC_EFI`, `TC_A`, `TC_B`, `TC_DATA`, `TC_VAULT`,
`TC_INSTALL`), and the menus named the system by name (`live-media=/dev/disk/by-label/TC_A`); two sticks in at one start
could mix the same way. The published version does too. Owner, 16 December 2026: "Into this update".

### Workflow

Nothing changes for anyone: no new screen, no new text, no setting. A stick in a PC that has the thin client on its
own disk, two sticks in at once, or a stick left in while the PC starts from its disk, each start runs the kernel,
system, data, vault and menu of the device it started from. The other device is not written. Existing sticks and
disks get it with the update: no new approval code, no re-enrolment.

### Logic

- **The loader says which device it started from.** systemd-boot (UEFI) keeps the ID of the EFI partition it started
  from in its EFI variable `LoaderDevicePartUUID`; GRUB (old BIOS PCs, and the way back on UEFI) reads its EFI
  partition's ID on the disk it started from and passes it as `tc_esp=`. GRUB also loads the kernel from partition 2
  (slot A) or 3 (slot B) of that same disk when that partition has the slot's name, and the BIOS loader reads the menu
  of the disk the BIOS started. Every stick and erase-installed disk has the same partition numbers.
- **The start-up image takes the slot of that disk** (`0032-thinclient-own-device`): the partition with that ID, its
  disk, and on it the partition named as the menu says (`TC_A` or `TC_B`). It waits up to 20 seconds for the disk. The
  image check mounts `TC_EFI` and the other slot on the same disk. When the loader names no partition (a menu from
  before this update) or that disk is not found, it finds the slot by name, as before; the outcome is in
  `/run/thinclient-own-device` (`result=own` or `result=by-name`, with the reason), never on the screen.
- **The running system finds every other partition on the disk of the slot it runs from** (`tcown.py`): `TC_EFI`,
  `TC_DATA`, `TC_VAULT`, the other slot, `TC_INSTALL`. When that disk is known and lacks a partition, a namesake on
  another disk is never taken.
- **Sticks written from the downloaded image are copies of one image** and share their partition IDs. So a stick's
  first good start after the update gives its own disk new IDs (the GPT's disk and partition GUIDs, in both copies of
  the table; names, places, attributes and the start code stay), once (`tc_ids=own` in its state file). Only a disk the
  kernel calls removable or USB: a PC's own disk keeps its IDs (its firmware entry names its EFI partition by its ID).
  The loaders read the IDs at every start, so no menu needs rewriting, and the vault's seal does not use the partition
  table (PCR 5 is left out, P224): the PC stays enrolled.
- **Two fresh sticks from the image in at their very first start** still share IDs at that start: the start-up image
  takes the first it finds (both hold the same version and nothing of their own yet), and the stick it ran from then
  gets its own IDs.
- **An office desktop** (the thin client next to Windows) names its `TC_DATA` by its own ID since P195: not concerned.

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/lib/live/boot/0032-thinclient-own-device` | The start-up image's step: the loader's EFI partition (`tc_esp=` or `LoaderDevicePartUUID`), its disk, the slot partition on it (`LIVE_MEDIA`), `TC_OWN_DISK`; hooked in by defining live-boot's `Debug` again (register THINCLIENT-17) |
| `rootfs/usr/lib/live/boot/0031-thinclient-verify` (`Tc_own_or_label`) | The image check's `TC_EFI` and other slot on the same disk |
| `rootfs/etc/initramfs-tools/hooks/thinclient-verify` | `efivarfs` in the start-up image |
| `templates/stick-grub.cfg` (`tcdisk`, `tcespid`, `tcroot_A`, `tcroot_B`), `build_stick.sh` (the BIOS loader's first menu) | GRUB's own-disk slot and `tc_esp=` |
| `rootfs/usr/local/lib/thinclient/tcown.py` (`own_disk`, `own_partition`, `new_ids`, `read_ids`) | The running system's partitions; new GPT IDs |
| `rootfs/usr/local/sbin/thinclient-stick` (`mounted`, `data_device`, `stick_disk`, `VAULT_PART`, `own_ids`, `good`), `thinclient-tailnet`, `thinclient-wifi`, `thinclient-settings`, `thinclient-reset`, `thinclient-enrol` | Use `tcown` instead of names |
| `rootfs/usr/local/lib/thinclient/tcsdboot.py` (`OWN_KEYS`) | `tc_esp=` is never carried into another menu |

Tests: `tests/test_thinclient_own_device.py`.

### Setup checklist

1. Nothing to set: the update brings it.
2. After the update, a stick's support report (`thinclient-stick status`, the boot log) shows `partition IDs: this
   stick has its own now` once; `/run/thinclient-own-device` says `result=own`.

Written with AI assistance (Claude Code).

## 13. The support report always arrives, each PC has its own name, and the admins look inside over SSH (P287)

Owner, 17 December 2026: a second Lenovo did not install from Windows ("restarted abruptly saying some problem with
boot disk"). Started from a stick it was approved, but it joined as the bare name `thinclient` and sent no support
report. "Ya, fix it. More imp. you should be able to probe and see inside without waiting forever. Add this in fix
too." The PC's user gives no model numbers ("you should be able to pull whatever you need on the private network. the
best i can do is boot off usb.key and give you the code"). Then, on speed: "dont limit yourself. those are company
owned computers and we can do whatever is needed. internal policy is what should be the limit." The same day the HP
laptop's `install.cmd` stopped at once on a note without "version".

### Workflow

1. **Day one (operator):** put each admin's SSH public key in the deployment profile's `admin.ssh_keys`, then sign and
   publish the thin-client settings (SOP [thin-client image](../sop/thin-client-image.md)). The private network's
   policy carries `tag:admin -> tag:thinclient:22` (rendered from `integrations/headscale/policy.hujson`); the admin's
   machine is a `tag:admin` node (or its user is in `group:admins`).
2. **A PC that will not install or behaves oddly:** the person at the PC starts it from the stick and reads out the
   approval code (as for any new PC). Once it has joined and has its settings, the admin runs, from the admin machine,
   `ssh root@<its 100.x address> tc-diag > pc.txt` and reads it, or works in the shell as needed (SOP
   [Looking inside a thin client](../sop/thin-client-look-inside.md)). Nothing is asked of the person at the PC.
3. **Every PC** sends its support report within about a minute of each join, so also right after its enrolment, and
   then every `support.report_minutes` as before.

### Logic

- **The name (owner, 17 December 2026).** The name was the prefix and the end of the first wired card's address; a PC
  with no wired card (most laptops) got the bare prefix, so two such PCs would share one name and one report. Now:
  the wired card as before (so no PC with one is renamed); else the built-in Wi-Fi card's permanent address (a USB
  adapter moves between PCs and is left out; a made-up "locally administered" address too); else six hex digits of a
  hash of the PC's first strong ID (product UUID, board serial, internal disk serial, or on a stick PC its USB serial;
  never the ID itself); else a random end kept on `TC_DATA`. Never the bare prefix. The source is in the log and the
  report (`name from:`). A node already registered keeps its name on the control server until it is renamed there
  (`headscale nodes rename`); its reports use the new name at once.
- **The report (owner, 17 December 2026).** A Universal Client has no sign-in gate and no settings address until it is
  enrolled. The run four minutes after the start came before that, gave up at once, and the next run was an hour later,
  so a newly enrolled PC sent nothing for an hour (or, switched off before that, nothing at all). The run now waits up to
  10 minutes for the settings as it waits for the join, and every join starts a run (`thinclient-tailnet.service`).
- **SSH for the admins (owner, 17 December 2026: "internal policy is what should be the limit").** Full access for the
  admins, fast, with the company's own limits: the private network only (it listens on the node's private-network
  address, an nftables rule drops port 22 on every other interface, and the policy lets only `tag:admin` reach it), by
  key only (no passwords, no keyboard-interactive, root by key only, only root), the keys only from the signed
  settings (none: nothing listens), every session in the journal and the support report (who by key fingerprint, from
  where, when). Each PC has its own host keys (kept in its vault); the image ships none. This replaces the read-only,
  signed-request endpoint built first the same day ("dont have time buddy. need to do it earlier and faster").
- **tc-diag:** everything a support person needs in one command, read-only: the PC (dmidecode, no serials), a fresh
  report, the disk controllers and their mode (`lspci -nnk`, sysfs: AHCI, Intel RST RAID, VMD, NVMe), `lsblk`/`blkid`,
  `efibootmgr -v`, our services' and the SSH sessions' logs, the Windows installer's notes and the EFI boot record from
  partitions mounted read-only in a mount space of its own.
- **The Windows installer keeps its own notes.** `install-log.txt` (what it showed) and `install-checks.txt` (the PC,
  its disk controllers with their PCI IDs, class and driver, the disks and their bus, Secure Boot, BitLocker, and how
  the setup ended) in `C:\ProgramData\ThinClient`. No new screen text.
- **A note without "version" no longer stops the installer** (owner's HP laptop, 17 December 2026: `Exception setting
  "version": The property 'version' cannot be found on this object`). A note written by an older installer, or by the
  P271 clean-up, has no `version`; the installer set that field directly and PowerShell refuses to set a field an object
  lacks. Every field of a read note is now set through `Set-Field`; such a PC gets the existing "already on this PC"
  choices.

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/sbin/thinclient-tailnet` (`node_suffix`, `wired_suffix`, `wifi_suffix`, `ids_suffix`, `kept_suffix`, `hostname`) | The node's name and where it came from (`/run/thinclient/node-name-source`) |
| `rootfs/usr/local/sbin/thinclient-support-report` (`send`, `destination`, `name_source`) | Waits for the gate and the settings address; `name from:`; carries `thinclient-ssh`'s lines |
| `rootfs/etc/systemd/system/thinclient-tailnet.service` | After every join: a report, and SSH restarted on the new address |
| `rootfs/usr/local/sbin/thinclient-ssh`, `rootfs/etc/systemd/system/thinclient-ssh.service`, `rootfs/etc/ssh/sshd_config.d/thinclient.conf` | sshd on the private-network address only, the nftables rule `inet thinclient_ssh`, the PC's own host keys; key only, root only, `LogLevel VERBOSE` |
| `customize.sh` | `openssh-server`, `pciutils`, `dmidecode` in every image; `ssh.service`/`ssh.socket` masked; the build's host keys removed |
| `rootfs/usr/local/sbin/tc-diag` | The bundle; sections `hardware`, `report`, `storage`, `disks`, `boot`, `journal`, `windows`, `usb` (P309), `media` (the sound and camera devices, 24 December 2026). Every section has its title: `tc-diag` without sections stopped at `usb` with a `KeyError` on v1.13 and v1.14 (found 23 December 2026), fixed 24 December 2026 |
| `rootfs/usr/local/lib/thinclient/tcmedia.py` (`devices_text`, `KERNEL_LINES`) | Which sound and camera devices the PC has (PCI multimedia class, USB audio and video interfaces), the driver that took each or "(none)", and what the kernel made of them (ALSA cards, video4linux cameras); read from sysfs only, no serial number. In the support report ("Sound and camera devices") and `tc-diag media`. For support only: nothing is shown on the PC's screen |
| `rootfs/usr/local/lib/thinclient/tcsettings.py` (`admin`, `ADMIN_KEY`, `ADMIN_KEYS_FILE`, `admin_errors`), `thinclient.py`, `rootfs/usr/local/sbin/thinclient-settings` | The setting, its check, `/etc/thinclient/admin_authorized_keys`, a restart on change |
| `integrations/headscale/policy.hujson` | `tag:admin -> tag:thinclient:22` |
| `windows/install-thinclient.ps1` (`Note`, `Note-Pc`, `Set-Field`, `Start-Transcript`) | The installer's own notes; safe fields |

| Setting | Default | Range | Who changes it |
|:--|:--|:--|:--|
| `admin.ssh_keys` | `[]` (nothing listens) | 0 to 10 SSH public key lines (ed25519, ecdsa, sk-, rsa), each once; no options, never a private key | the operator, in the deployment profile, signed with the thin-client settings |

Tests: `tests/test_thinclient_admin_ssh.py`, `tests/test_thinclient_tailnet.py` (`NodeName`),
`tests/test_thinclient_report.py`, `tests/test_thinclient_desktop.py` (`RecordFields`).

### Setup checklist

1. Each admin has an SSH key on the machine they connect from (`ssh-keygen -t ed25519`); its `.pub` line goes in
   `admin.ssh_keys`; the thin-client settings are signed and published.
2. The control server's policy has the P287 line (render and apply as in the private-network SOP); the admin's machine
   is `tag:admin` or its user is in `group:admins`.
3. On one thin client: `ssh root@<address> tc-diag hardware` answers; with another key, or from a machine that is not
   an admin's, it is refused; `journalctl -u thinclient-ssh` on the thin client shows both.
4. A node registered before P287 under the bare prefix: rename it on the control server.

## 14. The build VM: thin clients as build machines, for the admin only (P279)

The build VM next to Windows (the installer's question, the mark `build-vm` on TC_DATA, below): **Replaced (owner, 23 December 2026; removed from the image in the update after v1.14):** see section 27, "A thin client alone, or Windows with our Windows client". This part is kept as the record of what was built; its code is at the tag `archive/tc-next-to-windows-20261223`. Since then the
build VM is never offered next to Windows; on a PC that runs the thin client alone nothing changed.

The owner, 16 December 2026: "i want the vm to run even in thinclient session ... this way the admin can make use of
total fleet of thinclients for build purposes when needed"; then "set switchon as default. admin is the only person
using this anyway. setup strict mechanism only admin can access it. also setup that if not under use, the vm will not
hold the resources. all of it goes to thinclient". 17 December 2026: built with P281 (desk-1, desk-2 and on, then the
build VM last) for one update.

### Workflow

- **The person at the PC:** nothing changes, nothing is shown. While a build runs the PC may be a little slower; the
  person always comes first: signing in takes the VM's memory back (or stops it, mid-build). A PC that offers the
  build VM never powers itself off (the monitor still goes dark).
- **The person setting up a PC next to Windows:** `install.cmd` asks, after the desks' question, **"This PC can also
  be a build machine for your organization when nobody is using it. It needs 60 GB on this disk. Take 60 GB from
  Windows (C:) for it? Type 1 for yes, 2 for no"** (agreed, 22 December 2026, Table 2), on desktops only and only on a
  PC that passes the desks' processor and memory checks (4 cores, virtualization on, 8 GB). Yes: C: gives `-BuildVmGB`
  (60 GB) more; No: the build VM stays off on this PC. C: cannot give it: **"Windows (C:) cannot give 60 GB for the
  build machine: it is not set up on this PC."** An upgrade of a PC that was not asked yet asks too, also at the same
  version: on yes only C: shrinks, then **"Done. Restart the PC: the build machine is set up at its next start."**
  A failed shrink: "It did not work. Nothing was changed." and "Run install.cmd again, or tell IT."
- **The thin client, by itself:** on a desktop PC (never a laptop) installed on its own disk, or next to Windows where
  the build VM was chosen, with virtualization, once an admin key is in the signed settings, at every start before
  anyone signs in, it makes `TC_BUILD` in the disk's free space (exactly `builds.disk_gb`, no other partition touched)
  and downloads the VM's own system once from the update server (signed like an update), at the lowest priority. Then
  only a socket waits.
- **The admin, once per fleet:** gives the admin's build machine a private-network key with `tag:admin-builder` and
  puts its SSH public key in `admin.ssh_keys` (the same list as P287's SSH; SOP `docs/sop/private-network-devices.md`);
  applies the private network's rules (`integrations/headscale/policy.hujson`) with the owner's word; publishes the VM's
  system (`integrations/thinclient/buildvm/`, signed with the update key) at `<update_url>/builder/`.
- **The admin, once per VM (optional):** to reach a VM directly as `builder-<6 hex>`, makes a single-use `tag:builder`
  key on Headscale and hands it over by SSH: `ssh root@<thin client> thinclient-buildvm join < keyfile`. Once inside a
  VM, runs `builder-android-sdk` once to fetch Google's Android SDK after accepting Google's licences there.
- **The admin, for a build:** connects from the build machine to `THIN-CLIENT:2222` over the private network (for
  example `ssh -p 2222 build@thinclient-1a2b3c`), or straight to `builder-<6 hex>` once that VM runs. The first
  connection starts the VM (up to four minutes); the build runs over SSH. When nothing is connected through port 2222
  and the VM does no work for `builds.idle_stop_minutes`, it shuts down by itself.
- **Switching it off:** `builds.enabled: false` (every thin client), or a thin client in `builds.skip_machines`, or a list
  in `builds.machines`; the next settings round stops a running VM. Without any `admin.ssh_keys` nothing is offered.
- **When it does not start:** the support report's "Build VM (P279)" section says why (the first condition that fails).

### Logic

- The build VM may run any time, at the lowest priority with a capped share (owner: "anytime with low priority"). No
  wake-on-LAN (owner: "lets drop WOL"). Below every desk (owner, 16 December 2026: "1st priority to desk-1, 2nd to
  desk-2 and build.vm gets least priority on resources"): its service and its download sit in `tcbuildvm.slice`, a
  top-level slice with the idle weight, last against the kiosk, the PC's services and P281's desks alike (18 December
  2026; it replaced `thinclient-host-build.slice` under P281's `thinclient-host.slice`, where the idle weight counted
  only against the desks).
- On by default (owner: "set switchon as default"), and still only where every condition holds, checked in this order:
  on for this thin client; not a laptop; next to Windows, chosen at the setup; started from this PC's own disk, never a
  stick or a USB disk; `/dev/kvm`; QEMU; `TC_BUILD` on
  the same disk and at least `builds.disk_gb`; at least one admin key (`admin.ssh_keys`); at least 1024 MB for the VM;
  the VM's system on `TC_BUILD`.
- `TC_BUILD` is made only when everything else but the VM's system holds (an admin key and enough memory included, so a PC nobody could use gives up no disk space; 18 December 2026), and only in free space: one GPT entry of exactly
  `builds.disk_gb` in the disk's largest free space; nothing else is moved, resized or written, and a partition with
  any filesystem is never formatted (17 December 2026; replaces "made later, by hand" of 16 December).
- The VM's system is fetched only when every other condition holds, so a PC that cannot run it never downloads it:
  the list signed by the thin client's own update key, every file by its SHA-256 (17 December 2026; replaces "the image
  comes later").
- **The rules of 21 December 2026** (owner: "i) buildvm not available on laptops / ii) on desktops, it gives us
  choice and if opted, it makes space / iii) its default on TC only systems subject to processor /memory compatibility
  ofcourse / iv) when enabled, buildvm should always be available even before anyone signsin / v) suspend is set to off
  on systems with buildvm enabled. only screen off."). This changes the agreement of 16 December 2026 (build VM only on
  thin clients on their own disk) to: also on desktops next to Windows by choice, never on laptops.
  - Laptops: the firmware's chassis type (DMI: portable, laptop, notebook, hand held, sub notebook, tablet, convertible,
    detachable) refuses it, on the thin client and in the Windows installer alike; unknown counts as a desktop.
  - Next to Windows: the installer (`install-thinclient.ps1`, at a setup and at an upgrade that was not asked yet,
    also at the same version since 22 December 2026; only where `Test-CanRunDesks` holds) asks; on yes C: gives `-BuildVmGB` (default 60, as `builds.disk_gb`) left unallocated next to the thin client's
    room, and the mark `build-vm` = `yes` goes on TC_DATA. The thin client makes `TC_BUILD` there as on any PC. The
    removal deletes `TC_BUILD` (a Linux data partition wholly inside the recorded room, counted together with the desks'
    room when the two touch) before C: grows back. The stick's own install and upgrade never shrink Windows, so they
    do not ask (a PC set up from the stick gets the question at its next `install.cmd` upgrade).
  - Thin-client-only PCs: on by default within the virtualization, processor (desks' minimums) and memory checks, as
    before.
  - Before sign-in: the check runs at every start (`multi-user.target`), not with the kiosk; still started on demand
    and stopped when idle (16 December agreement kept).
  - No power-off: P251's idle power-off is never applied on a PC that offers the build VM (`/run/thinclient/buildvm-on`,
    written by the check); the screen still goes off. No suspend exists on thin clients (the lid switch is ignored).
- **Memory follows sign-in** (owner, 21 December 2026: "At night, with nobody working, it isn't competing with anyone.
  / then it can get maximum, say 7gb", then "yes" to "the build VM's ceiling follows sign-in (about 6 GB on 8 GB,
  measured first), and is stopped if a person signs in mid-build"). Nobody signed in and no desks running: the ceiling
  is the PC's memory less `builds.host_reserve_mb`. Someone signs in: a VM that is working is stopped; otherwise the
  balloon gives memory back down to `builds.memory_percent` within `builds.give_back_minutes`, or it is stopped. With
  desks running (each desk has its own sign-in) or the sign-in state unknown, the day share stays. Never swap or zram
  (owner, 21 December 2026: "ok" to `MemorySwapMax=0`).
- One list of admin keys (17 December 2026, at the merge with P287): the build VM takes `admin.ssh_keys`; a leaver's key
  is removed once. `builds.admin_keys` (draft of 16 December) was never released and is gone.
- The VM's own private-network machine (17 December 2026): `tag:builder`, never the thin client's identity, from a
  single-use key the admin hands over by SSH. Not in the signed settings: that file is the same for every thin client
  and may travel over plain HTTP, and keys are never admin settings (the owner's rule). The key stays root-only on
  `TC_BUILD` until the VM's next start, goes to the VM once and is then deleted from the thin client. Only
  `tag:admin-builder` reaches `tag:builder:22`; a build VM reaches nothing.
- Nothing held while not in use (owner: "if not under use, the vm will not hold the resources"): only a socket waits;
  the VM starts with a connection and stops after `builds.idle_stop_minutes` without a connection through port 2222 or
  work (under 30 % of one processor thread); its memory and processor time go back to the thin client. Direct
  connections to `builder-<6 hex>` are not counted: they hold the VM only while it works.
- The admin only (owner: "setup strict mechanism only admin can access it"): the port listens on the private-network
  interface only (never the office network, never this machine's own addresses); the private network's rule lets only
  `tag:admin-builder` reach it (administrators reach every node already); SSH by key only, only the admin's keys, user
  `build` only, no root, no sudo; the kiosk's user and every other user cannot reach the VM's SSH forward, its control
  socket, its keys, its join key or its disk.
- The VM is a separate machine: no shared folder, outbound-only network, its traffic never reaches the thin client, the
  office networks or the private network through the thin client.
- Google's Android SDK is never in our image (its licence does not allow passing it on); the admin fetches it inside
  the VM and accepts its licences there.
- No screen text (owner's rule of 15 December 2026): reasons, starts, stops and connections' sources go to the journal
  and the support report only. Admin screens come later, each agreed as a table first.

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/lib/thinclient/tcbuildvm.py` | Settings in force (`settings`, `admin_keys`), `decide` (the order above), `qualifies`, `wants_partition`, `shares`, `largest_gap`/`largest_free` (GPT, read only), `plan_partition`, `partition_commands`, `partition_number`, `image_info`, `builder_list_ok`, `file_matches`, `stale_versions`, `data_bytes`, `qemu_command`, `join_record`, `firewall_rules`, `input_rules`, `idle_step`, `report` |
| `rootfs/usr/local/sbin/thinclient-buildvm` (`check`, `fetch`, `run`, `started`, `proxy`, `idle`, `stop`, `status`, `join`) | The check at start (and `TC_BUILD` made, the fetch started); the signed download; the VM's start (ceilings, firewall, keys, name, join, data disk, QEMU); the join copy deleted once QEMU runs; one proxy per connection; the idle stop; the clean shutdown (QMP); the report section; the admin's join key |
| `rootfs/etc/systemd/system/thinclient-buildvm-check.service` | Enabled: the check at every start (and on a settings change) |
| `thinclient-buildvm-fetch.service`, `thinclient-buildvm-fetch.timer` | The download, at the lowest priority; daily (timer enabled) |
| `thinclient-buildvm-proxy.socket`, `thinclient-buildvm-proxy@.service` | Port 2222 on `tailscale0` only (runtime-enabled by the check); a connection starts the VM |
| `thinclient-buildvm.service`, `thinclient-buildvm-idle.timer` | The VM at the lowest priority in `tcbuildvm.slice` (top level, idle weight); the idle check every minute while it runs |
| `tcsettings.py` (`DEFAULTS['builds']`, `LIMITS['builds.*']`, `builds_errors`, `BUILDS_FILE`; P287's `admin`, `ADMIN_KEY`, `ADMIN_KEYS_FILE`) | The settings, their defaults and ranges, `/etc/thinclient/builds.json`, the keys file |
| `tcpower.py` (`BUSY_UNITS`, `BUILDVM_ON_FILE`) | The idle power-off waits while the VM runs, and never happens on a PC that offers it |
| `tcbuildvm.py` (`LAPTOP_CHASSIS`, `chassis_type`, `desktop_chosen`, `wants_night`, `memory_step`, `working`) and `thinclient-buildvm` (`facts`, `mark_offered`, `signed_in`, `follow_signin`, `balloon`) | The rules of 21 December 2026: laptops, the choice next to Windows, the PC kept on, memory following sign-in |
| `windows/install-thinclient.ps1` (`-BuildVm`, `-BuildVmGB`, `Test-Laptop`, `Ask-BuildVm`, `Shrink-ForBuildVm`, `Write-BuildVmChoice`), `windows/uninstall-thinclient.ps1` | The question next to Windows, the room, the mark on TC_DATA; the removal of `TC_BUILD` |
| `thinclient-settings` (`RESTART['builds']`, `RESTART['admin']`) | A change of either group runs the check again |
| `thinclient-support-report` | "Build VM (P279)": on or not, `/dev/kvm`, disk space, system, keys, join key waiting, shares, waiting, running, why not; the units' log |
| `buildvm/build_builder.sh`, `build_builder_inside.sh`, `customize_builder.sh`, `fetch_pinned.py`, `builder-lock.json`, `builder_manifest.py`, `buildvm/rootfs/` | The VM's own system: built in the pinned container from the pinned Debian snapshot and downloads, its signed list, its own units (data disk, keys, join, SSH, Tailscale) and `builder-android-sdk` |
| `integrations/headscale/policy.hujson` | `tag:admin-builder` reaches `tag:thinclient:2222` and `tag:builder:22` only; `tag:builder` reaches nothing |

| Setting | Default | Range | Who changes it |
|:--|:--|:--|:--|
| `builds.enabled` | `true` | true/false | the administrator, in the signed settings (no admin screen yet) |
| `builds.machines`, `builds.skip_machines` | `[]` | 0 to 500 names each | the same |
| `builds.memory_percent` | 50 | 25 to 75 | the same |
| `builds.cpu_percent` | 50 | 10 to 90 | the same |
| `builds.disk_gb` | 60 | 30 to 200 (the size `TC_BUILD` is made at) | the same |
| `builds.idle_stop_minutes` | 10 | 5 to 120 | the same |
| `builds.host_reserve_mb` | 1792 (provisional: measured on a real 8 GB desktop first) | 1024 to 16384 | the same |
| `builds.give_back_minutes` | 3 | 1 to 15 | the same |
| `install-thinclient.ps1 -BuildVm` | Ask | Ask, Yes, No | whoever runs `install.cmd` |
| `install-thinclient.ps1 -BuildVmGB` | 60 | 30 to 200 (as `builds.disk_gb`) | the same |
| `admin.ssh_keys` (P287) | `[]` (nothing offered) | 0 to 10 SSH public keys | the operator, in the deployment profile |

Fixed in code (not settings): port 2222, the VM's SSH forward 22220, the laptop chassis types, 64 MB of slack for the
balloon's target, 30 % of a thread as "working" (an idle VM's own upkeep measured about 10 %), 4 minutes for the
VM to answer, 20 GB of `TC_BUILD` kept for two system versions (data disk at least 10 GB), the daily look for a newer
system.

Reasons (journal and report): `builds are switched off`, `not for this thin client`, `a laptop (chassis type N)`,
`next to Windows, and the build VM was not chosen`, `the device this thin client
started from is not known`, `started from a stick or USB disk`, `no virtualization on this PC (/dev/kvm is missing ...)`,
`QEMU is not in this image`, `no build VM disk (TC_BUILD) ... yet`, `... has no GPT to make one in`, `the build VM disk
... less than`, `no admin SSH key in the settings (admin.ssh_keys)`, `too little memory`, `the build VM's system is not
on TC_BUILD yet`. Fetch refusals: `the list is not signed by our update key`, `the list is not in the expected shape`,
`<file> does not match the signed list`, `not enough room on TC_BUILD`.

Tests: `tests/test_thinclient_buildvm.py`, `tests/test_thinclient_builder_image.py`.

### Not in this version (planned, each with the owner)

- ~~The installer's question and its "no room" line (`TEXT_PENDING_OWNER` in `install-thinclient.ps1`): agreed with
  the owner as a text table before the build that carries them.~~ (done: agreed 22 December 2026, Table 2; section
  20.6.)
- `builds.host_reserve_mb` measured on a real 8 GB desktop before its default is fixed.

- Admin screens (each agreed as a table first).
- Counting direct connections to `builder-<6 hex>` as use (today only connections through port 2222 count).

### Setup checklist

1. Nothing to set on the thin clients: the image brings it; a PC refuses cleanly until every condition holds.
2. To switch it off everywhere: `"builds": {"enabled": false}` in the signed settings.
3. Build and sign the VM's system on a build host (`integrations/thinclient/buildvm/build_builder.sh`, then
   `builder_manifest.py --gpg-key <the update key>`) and publish `builder/latest.json`, `.sig` and `builder/<version>/`
   next to the thin client's own `latest.json`.
4. Before the first build: the SOP's admin build machine (`tag:admin-builder`, its key in `admin.ssh_keys`), the private
   network's rules applied (owner's word).
5. Optional, per VM: the `tag:builder` key handed over (SOP); inside the VM, `builder-android-sdk` once.

Written with AI assistance (Claude Code).

## 14. Several desks on one PC: each desk its own thin client in a VM (P281)

Desks next to Windows (section 18.4, the stick's desk room in section 21.2, the desks' system in memory in section
14.1): **Replaced (owner, 23 December 2026; removed from the image in the update after v1.14):** see section 27, "A thin client alone, or Windows with our Windows client". This part is kept as the record of what was built; its code is at the tag `archive/tc-next-to-windows-20261223`. Since then a PC next to Windows runs one desk.

Owner, 16 December 2026: two people share one PC, each with their own monitor, keyboard and mouse; "can we run
thinclient over kvm?"; "i suggest you get everything into one build one default image"; "we'll always have 8gb min. so
give 2 desks and a builvm by default ... 1st priority to desk-1, 2nd to desk-2 and build.vm gets least priority on
resources"; "yes, capped by graphic ports" (up to 4 desks; the number an admin setting, default 2, range 1-4). 17
December 2026: "i need next thinclient build.. the one with multiple desks and build.vm"; the screen texts agreed as a
table ("agreed, go"); and "The PC joins too": the PC itself stays a thin client of its own on a host.

### Workflow

- **A new PC to share:** the admin installs the thin client on the PC's own disk ("Erase this PC and install the thin
  client only", from a stick). At its next start the PC checks itself (below). When every condition holds it becomes a
  host. First, monitor 1 shows the PC's own first-start page and then its approval code, labelled "This PC"; the admin
  approves it once in "Thin clients waiting". Then the host screen takes over: desk 1 appears on monitor 1 and desk 2 on
  monitor 2 as soon as it is plugged in. ~~Each desk is set up like any thin client: its company's server, its own
  approval code and approval, its own sign-in.~~ (replaced 18 December 2026 by P295, below; changed again on
  19 December 2026) Each desk takes the PC's company from the PC, so it shows no first-start page; it shows its own
  one-time approval code on its own monitor until the admin approves it in "Thin clients waiting"; each desk has its
  own sign-in.
- **A PC already installed on its disk** (enrolled and approved before P281): after the update it keeps its own
  enrolment, private-network node and vault as the host ("This PC"), with no new approval; ~~desk 1 and desk 2 are new
  thin clients, each with its own first-start page and approval~~ (replaced by P295, changed 19 December 2026) desk 1
  and desk 2 are new thin clients, each with its own approval code and no first-start page. A desk that was approved
  with its own code before keeps its node and starts with no code (named `<PC's node name>-d<N>` from this update on).
- **Each desk enrols with its own approval code; the desks' keys service is removed completely (owner, 19 December
  2026: "i wanted that undone completely at the server level and at the client level", then "go, remove it
  completely").** ~~The desks join without codes, with keys the PC gets from the desks' keys service through the sign-in
  gate (P295, 18 December 2026); from 19 December 2026 only with the signed setting `host.desk_keys: true`.~~ (replaced
  19 December 2026: the service, its unit, the gate's port 8088, the policy line, the setting `host.desk_keys` and every
  part of it on the thin client are gone. Why: the service could only make keys with a Headscale API key, which has
  full control of the private network and would have to be kept on the server; one-time approval per desk instead.)
  1. The PC is approved once, as before ("This PC" on monitor 1).
  2. Each desk is a thin client of its own. At its first start it takes the PC's enrolment (the company's server)
     from the PC over its channel, so it shows no first-start page (this part of P295 needs no service and stays).
  3. The desk then shows its own approval page on its own monitor, with its "D<N>" label (two or more desks), until
     the admin approves it
     in "Thin clients waiting" (SOP `docs/sop/thin-client-approval.md`, A or B). The page says "This desk needs an
     administrator's approval. Send this code to your administrator." with the code (owner, 19 December 2026: "texts
     fine"; before, a desk showed the stick's wording). While the desk still asks for its keyboard, the line "Then this
     desk shows its approval code." stands under "Desk N: press any key on the keyboard for this screen.", only until
     the desk has joined (below, the agreed table).
  4. One code per desk (19 December 2026: a desk showed two codes at its first start). The settings service restarts
     the join when its first fetch changes the private-network settings; the restarted join now waits on the approval
     already asked for (same server, same name) instead of asking again, so the code on the screen stays.
  5. Once approved, the desk keeps its node on its own disk: every later start reconnects with no code. A new code
     is needed only when its node expires or is deleted, or its disk is made anew.
  6. The desk's node is named after its PC: `<PC's node name>-d<N>`, for example `thinclient-71d070-d2` (owner,
     19 December 2026, "go A"). The desk asks its PC for the PC's node name over its channel; ~~with no answer within
     30 seconds it takes a name of its own (`<prefix>-<six characters>`)~~ (replaced 25 December 2026, P394, section
     30: with no answer within 30 seconds it does not join yet and asks again 30 seconds later; the PC now knows its
     name before it joins). No screen text.
  7. **The node of a desk that was removed** (fewer desks, the PC no longer a host, the PC retired) is not deleted by
     itself: the admin deletes it in the node list (SOP section C2).
- **Host settings while the PC runs one desk (P295 fix, owner, 18 December 2026):** the PC keeps its host settings on
  TC_DESKS every time its settings service applies them (`thinclient-host keep-settings`, also while it runs one
  desk). Before, only the host service kept them, so a PC that ran one desk because of `host.desks_max: 1` or
  `host.enabled: false` never saw them published back; now the next start decides with the newly published ones.
  The PC fetches its settings every `settings_interval_minutes` (5 by default) and at each start; a start decides
  its mode before that start's fetch. So after publishing the setting back, the desks return at the first restart
  after the PC has fetched it (within the interval); a restart sooner than that needs one more restart.
  Each time the kept copy changes, one line goes to the journal, in both modes: "new host settings kept (the number
  of desks and their memory apply at the next start)". When the settings service's `host` action wrote it (always so
  on a PC that runs one desk), the line is under `thinclient-settings-watch.service` (the service passes
  `thinclient-host`'s own lines on, `SAYS` in `thinclient-settings`; before 19 December 2026 it dropped them, so an
  admin saw nothing there); otherwise under `thinclient-host.service` or `thinclient-settings.service`.
- **A PC started from a stick that could run several desks** (virtualization, enough memory, two or more monitor
  ports) shows one extra line on its first-start page: "This PC can run more desks. Ask your administrator to install
  the thin client on it." Nothing else changes; it runs one desk directly, as before.
- **Phone sign-in on a shared PC** (owner, 18 December 2026): the PC has one Bluetooth adapter (built in, or the
  Wi-Fi + Bluetooth dongle). When a desk's sign-in page asks for the phone, the host lends that desk the PC's Bluetooth;
  the person scans the QR code with the phone as on any thin client. If another desk is signing in at that moment, the
  page says "Phone sign-in is in use on another desk. It will be free in a moment." and tries again by itself. The
  Bluetooth comes back to the PC when the sign-in finishes, or after 2 minutes (`host.bluetooth_hold_seconds`). If the
  PC has no Bluetooth that works, the page says "Phone sign-in is not available on this PC right now. Ask your
  administrator." (the support report's "Desks" section says why).
- **Daily use:** each person uses their own desk as a thin client. A desk that sits at its sign-in page long enough
  powers itself off (P251 inside the desk); a key on its keyboard starts it again ("Desk 2 is starting…"). When every
  desk is asleep and nothing is being written, the PC powers off.
- **A monitor plugged in later:** that desk starts by itself and shows its first-start page (or its sign-in page when
  it was set up before). Since 21 December 2026 on any free port, also when the PC started with one monitor
  (section 14.1). A monitor unplugged: its desk is paused (no processor time) and carries on where it was when
  the monitor comes back.
- **A desk that cannot start:** its monitor shows "Desk 2 could not start. The other desks keep working. Restart the
  PC, or tell IT."; the other desks are not affected. The reason is in the PC's own support report ("Desks (P281)").
- **The admin:** sets `host.*` in the thin-client settings (the PC's own settings); reads the "Desks (P281)" section of
  the PC's support report (mode and why, each desk's state, monitor and devices, the priorities as the kernel holds
  them); reaches the host itself over SSH and tc-diag (P287) on the PC's own private-network address; pins a keyboard,
  mouse or monitor to a desk with `host.seats` when the default order does not fit. If the PC's own approval runs out,
  monitor 1 shows its approval page again ("This PC") until it is approved; the desks stop meanwhile (their windows
  are on the host screen) and start again once it is approved.
- **Updates:** the host fetches each update itself (its own update address) into its spare slot, as one thin client
  does. The new version starts at the PC's next start, for every desk at once (they all run the host's slot). It is
  marked good only when desk 1 shows its first page.

### Logic

- **Host or one desk** (`tchost.decide`, at every start, before the kiosk): host when `host.enabled`; not a desk VM
  itself and not an install/erase/remove/reset/new-stick start; started from this PC's own disk (P274's own-device
  lookup; not a stick or USB disk), or next to Windows (since 20 December 2026, section 18.4: the desks then run from
  a copy of the system in memory, never from TC_DATA; replaces "not the office desktop option next to Windows");
  virtualization (`/dev/kvm`) and QEMU; memory at least
  `host.min_memory_gb` as sold (MemTotal at least 90 % of it); at least `host.min_cpu_cores` processor cores (4;
  cores, not threads) and at least `host.min_monitors` monitors connected at the start (~~2~~ 1 since 21 December
  2026, section 14.1) (owner, 19 December 2026,
  "go, iii and iv as proposed", after an old 2-core PC with 7.4 GB and one VGA monitor ran one desk as a virtual PC:
  about 75 s more at every start and a core kept busy); graphics that drive at least two monitors at once
  (per card the fewer of its ports and its CRTCs); and room for the desks' disks (TC_DESKS, 1 GiB, made once in free
  space on the same GPT disk, never another system's space). Otherwise one desk directly on the PC, as before P281,
  and the reason goes to the journal and the support report.
- **A host that no longer qualifies** (for example a monitor taken away, or the minimums raised) runs the thin client
  directly on the PC at its next start: no desk VMs and no build VM. Nothing is deleted: the PC keeps its own
  enrolment and node (its state is on TC_DATA, not TC_DESKS), TC_DESKS with the desks' disks and marks stays on the
  disk, and the desks' nodes on the server stay as they are (they simply stop coming online). When the PC qualifies
  again, the desks start from their kept disks.
- **The build VM only where desks could run** (owner, 19 December 2026): `thinclient-buildvm check` refuses, with the
  reason in the journal and the support report, on a PC under `host.min_cpu_cores` or `host.min_monitors`
  (`tcbuildvm.decide`'s `too_small`, from `tchost.minimums_met`); it runs after `thinclient-host-mode.service`.
- **Virtualization is given its chance before "no"** (found on the virtual PC, 19 December 2026; `tchost.kvm_present`,
  the one check for `thinclient-host mode` and `thinclient-check-pc`, so the two cannot disagree). The mode is decided
  early in the start, when the processor's kvm module may not have loaded yet: one start ran one desk ("no
  virtualization") and the same PC's next start ran two. Now: `/dev/kvm` is there: yes at once. The processor has
  neither `vmx` nor `svm` (`/proc/cpuinfo`): no at once. Otherwise the processor's module is loaded (`modprobe
  kvm_intel` or `kvm_amd`, at most `KVM_MODPROBE_SECONDS`, 20); when the kernel refuses it (switched off in the
  firmware) the answer is no at once; when it loaded, or modprobe did not end, udev is given `KVM_SETTLE_SECONDS`
  (10) and `/dev/kvm` is then looked for during `KVM_WAIT_SECONDS` (5). Fixed in code, not settings; at most about
  35 seconds, in practice none. The reason texts and the screens' texts are unchanged.
- **The PC joins too** (owner, 17 December 2026): on a host the PC is a thin client of its own: its own enrolment,
  approval, private-network node (admin SSH and tc-diag, P287; the build VM's port, P279), settings, updates and
  support report. Until it has joined its private network (or its settings give it none), monitor 1 is the kiosk's
  (the PC's own first-start or approval page, labelled "This PC") and no desk starts (`tchost.host_ready`). Once it has
  joined, it never waits for that again at a later start (TC_DESKS `host-joined`), unless it needs its enrolment or
  approval again. Nothing of the PC's identity goes into a desk.
- **Desks:** `host.desks_max` (default 2), capped by the monitors the graphics drive at once and by 4. Desk N's
  monitor is the N-th port in port order (a built-in panel first), unless `host.seats` pins a port. Desk 1 always
  starts; desk N starts when its monitor is connected ("a desk with nothing connected takes no resources").
- **Each desk is its own thin client:** the same system as the PC (the slot it runs, read-only: an update reaches
  every desk at once), its own disk (TC_DATA and TC_VAULT on TC_DESKS: its own enrolment (since P295 taken from the
  PC), private-network node and vault), its own hardware IDs (product UUID, serials, network address) derived from a secret kept on TC_DESKS
  (root only), so its vault (bound to its IDs: a VM has no TPM) and its private-network name are its own. Inside, the
  stick's update, good mark, boot files and install drive never run (the desk's kernel line has no `tc_slot`). The
  desk tells the host only its version, that its first page is up, and that it is shutting down by itself (then the
  host lets it sleep until a key on its seat); a desk that ends without saying so is started again at once. Since
  P295 it also asks for its key (`{"join": "want"}`) and the PC's enrolment (`{"enrol": "want"}`), and the host answers
  them on the same channel; nothing else crosses it.
- **Input:** each keyboard and mouse is passed whole to one desk's VM (QEMU input-linux: the VM grabs the device; the
  host screen ignores all input).
- **Keyboards are bound by a key press** (owner, 18 December 2026; replaces "a hub with a keyboard and a mouse takes a
  desk first, in port order; loose ones fill the desks in port order" of 17 December 2026, which bound the wrong
  keyboard to a screen whenever the ports' order did not match the desks'):
  - One desk asks at a time: the lowest-numbered desk that runs (or sleeps) and has no keyboard. Its monitor shows
    "Desk N: press any key on the keyboard for this screen." while a free keyboard is plugged in, else "Desk N: plug
    in a keyboard and mouse for this screen." The other desks show no question until their turn, so a key press binds
    to the screen that asked. An asleep desk that asks has its monitor switched on, and the key starts it.
  - Each of the host's texts on a desk's monitor fits that monitor's width (owner, 18 December 2026: the prompt was
    cut off on narrower screens): one line, centred, the bar's 28-point font on a wide monitor, smaller on a narrow one
    (never under 10 points; `tchost.bar_points`). The words are the agreed ones, unchanged.
  - A key on a free keyboard (one bound to no desk; the host reads only those, without taking them) binds it, and the
    mouse and the rest on the same hub or receiver, to the asking desk. A keyboard bound to another desk is its VM's
    alone and never read by the host: pressing it changes nothing, and the screen keeps asking.
  - Desk 1 binds by itself when it has no keyboard and exactly one keyboard group (a hub, a receiver or a loose
    keyboard) is plugged in, so a one-monitor host and a first start need no key press. Every other case asks.
  - A binding is kept while the device stays plugged in, and on TC_DESKS (`seats.json`) for the next start.
    Unplugging a keyboard frees it; plugged in again on a hub whose other devices are bound, it joins that hub's desk,
    else it is free until a key binds it. `host.seats` pins always win.
  - A loose mouse, Bluetooth-only adapter, sound device or USB camera (not beside a keyboard) goes to the first desk
    that has a keyboard and none of its kind (desk 1 counts as having the PC's own sound). A USB camera follows these
    rules like a headset since 27 December 2026 (section 14.3); the PC's own built-in USB camera is desk 1's. A laptop's own keyboard (not USB) is
    desk 1's; a desktop's PS/2 keyboard and mouse (often shown though nothing is plugged in) go to desk 1 but do not
    count as a keyboard. Touchpads and touch screens are not passed in this version.
  - The PC's shared Bluetooth follows the binding: the desk whose sign-in asks gets it (below).
- **Bluetooth and sound** (phone sign-in): a Wi-Fi + Bluetooth dongle (one TP-Link dongle per PC, such as 0bda:c820),
  any USB network adapter and the PC's own built-in Bluetooth stay with the PC and are never passed to a desk (passing
  the dongle would take the PC's Wi-Fi, and every desk's network goes through the PC; owner's PCs, 18 December 2026).
  A Bluetooth-only USB adapter on a desk's seat still goes to that desk whole. USB sound goes the same way, and so
  does a USB camera with its microphone since 27 December 2026 (section 14.3). The PC's own sound goes to desk 1 only
  where the image has sound drivers (the default profile drops them).
- **USB devices and the USB block (P327, section 19):** a desk is given a USB device whole (QEMU `usb-host`) only when
  every interface of it is sound (01), HID (03), smart card (0b), video (0e, a USB camera; since 27 December 2026,
  section 14.3) or Bluetooth (e0), or vendor-specific for a device in `usb.allow_ids`, and none of its interfaces was
  blocked on the PC (`tcusb.desk_may_take`): a stick, a disk, a phone, a still camera, or a headset, token or camera
  with a storage part or a blocked vendor-specific part never reaches a desk. ~~… a camera … never reaches a desk~~
  (replaced 27 December 2026: a USB camera goes to the desk of its seat, section 14.3). Signature tokens go to the desk of their seat
  like a headset (kind `token`): a smart-card (CCID) token, a vendor token in `usb.allow_ids`, and a HID-only token or
  FIDO key (HID raw devices and no keyboard or mouse part); a key with a typing part (a YubiKey's OTP keyboard) goes
  through its keyboard only, so its FIDO part stays with the PC in this version. Each desk VM runs the same image, so
  it applies the same USB rule inside too. Keyboards and mice go as before (their input devices).
- **The PC's Bluetooth, lent to one desk at a time** (owner, 18 December 2026: one network connection per PC;
  "password sign-in is NOT acceptable"; only one Bluetooth adapter per PC; "we need to find a way to switch BT to the
  desk that requires login"; back after the sign-in or after 2 minutes; `tcbt.py`). Replaces "desks need their own
  Bluetooth-only USB adapter" of 18 December 2026.
  - The host takes the PC's Bluetooth controller from the PC's own Bluetooth service the first time a desk asks (the
    kernel's HCI user channel on hciN: nothing else on the PC uses it while the host holds it) and keeps it while it
    runs. The Wi-Fi of a combo dongle is another USB interface with its own driver and network device: it keeps
    working (only the Bluetooth interface's controller is taken; tried on a real dongle still to do, see below).
  - Each desk VM has a second channel to the host (virtio-serial port `in.unformat.bt`). While a desk holds the
    Bluetooth, the host forwards the controller's packets (HCI, in the H4 framing of a serial Bluetooth chip) between
    the controller and that channel; inside the desk, `thinclient-desk bt` (`thinclient-desk-bt.service`) turns the
    channel into a Bluetooth controller of the desk's own (`/dev/vhci`), which the desk's Bluetooth service and
    Chromium use as they would a built-in one. When the host takes it back, the desk's controller goes away. Between
    two desks the host resets the controller (HCI_Reset), so nothing of one desk's connections reaches the next.
  - The trigger is the page itself: when a page asks for a passkey (`navigator.credentials.get` with `publicKey`; not
    the address bar's passkey suggestions), the consent extension's `bluetooth-main.js` first asks the desk for the
    Bluetooth (`bluetooth.js` -> the extension's helper -> `thinclient-desk run` on `/run/thinclient/desk-bt.sock` ->
    `{"bluetooth": "want"}` over the desk's channel). The browser's own passkey prompt opens once the desk's
    controller is on (usually within 2 seconds); when the prompt ends (signed in, cancelled or failed) the page says
    `{"bluetooth": "done"}` and the host takes it back. The host takes it back anyway after
    `host.bluetooth_hold_seconds` (120), and when the desk stops, sleeps or restarts.
  - **Also a website's passkey, in the Desk and in the Web app** (P328; owner, 20 December 2026, "all go": lend the
    PC's Bluetooth to the desk whose website asks for a passkey, the same way as for our own sign-in, and give it back
    after the passkey step or after 2 minutes). Chromium decides whether "Use a phone or tablet" is offered when the
    request starts, so the page's own call waits until the desk has the Bluetooth, as for our sign-in:
    - the same `bluetooth-main.js` wraps `navigator.credentials.get` and `navigator.credentials.create` (a site making
      a passkey), each with `publicKey`, never the passkey suggestions (`mediation: "conditional"`);
    - it runs in every frame (`all_frames`, `match_origin_as_fallback`): a site whose sign-in sits in another site's
      frame borrows it too; the agreed texts are drawn in the page's top frame (the background sends them there);
    - the Web app's extension carries the same two files (a test keeps them equal). Its browser's sandbox hides
      `/run/thinclient`, so it has its own route: the extension -> its one native helper `thinclient-web-bt-host` (the
      Web browser's policy allows this helper only; its folder `/etc/thinclient-web/native-messaging-hosts` is shown
      to the sandbox in place of the kiosk's) -> `thinclient-desk run` on `/run/thinclient-webbt/desk-bt.sock` (the
      `tcweb` group only) -> the host, as above;
    - the Desk's page and a Web app site of the same desk share one loan: the host hears "done" when both are done
      (or a page that went away without it has held it for `host.bluetooth_hold_seconds`).
  - **Only a real passkey call asks, and the desks take turns** (P328 review, 20 December 2026):
    - `bluetooth-main.js` (the page's world) and `bluetooth.js` (the extension's world) meet on a private element
      (`thinclient-bt-link`) before any script of the page runs, and talk only by events on it; the page's own
      messages and events are not listened to, and an element still on the page is never obeyed. The wrapper asks
      only for a request with a challenge (and, to make a passkey, the site and the person), never for the passkey
      suggestions.
    - `tcbt.Broker`: desks turned away wait in the order they were first turned away and keep their place while they
      ask again within `tcbt.WAIT_FRESH` (10 s); a desk whose hold ran out (`host.bluetooth_hold_seconds`) gives way
      to every desk that asked within `tcbt.COOLDOWN` (30 s). With no other desk asking it gets it again at once.
    - No page may use Web Bluetooth: `DefaultWebBluetoothGuardSetting` 2 in the Desk's and the Web app's policies
      (the system bus is visible to both). Passkeys by phone do not use it: Chromium's `device/fido` asks the adapter
      directly (`device::BluetoothAdapterFactory`, `fido_request_handler_base.cc`, read 20 December 2026).
  - One desk at a time: a second desk asking meanwhile gets "busy" and its page asks again every 3 seconds. A desk
    with its own Bluetooth-only USB adapter does not ask the host. On a PC with one desk (not a host) nothing changes:
    there is no desk socket, the answer is "none" and the prompt opens at once.
  - "Not available" when the PC has no controller it can share, the controller cannot be taken, or the desk's
    controller does not come up within 15 seconds after the host lent it; the prompt still opens (a security key
    still works).
  - A page in the kiosk could ask for the Bluetooth without a sign-in; it holds it at most `host.bluetooth_hold_seconds`
    and only allowed sites open in the kiosk.
  - Fallbacks the owner accepted if this route fails on a real PC (not built in this version): with a network cable,
    the whole dongle moves to the desk signing in (QMP `device_del`/`device_add usb-host`) and back; or separate
    Wi-Fi-only and Bluetooth-only dongles, the Bluetooth one moving the same way.
  - **Tried on the build VM (18 December 2026):** a virtual controller on the host (BlueZ `btvirt`), two Debian 13
    desk VMs (kernel 6.12, BlueZ 5.82) under QEMU 10.2: desk 1's page asked and had a powered controller with the
    host's controller address within 2 seconds (LE scan started); desk 2's page got "busy", then the controller 3 seconds
    after desk 1's page said done (one reset between them); with no "done", the host took it back when the hold time
    ran out and desk 2's controller went away. **Still to try on a real PC:** the TP-Link 0bda:c820 dongle (Realtek
    RTL8821CU: its Wi-Fi while the host holds its Bluetooth, and its firmware after a reset), and Chromium's phone
    sign-in with a real phone in a desk.
- **Priorities** (systemd slices under `thinclient-host.slice`): processor and disk weights desk 1 1000, desk 2 400,
  desk 3 200, desk 4 100; memory protection (MemoryLow) desk 1 whole, desk 2 half, desks 3 and 4 none. The build VM
  (P279) is not under `thinclient-host.slice`: it runs in its own top-level `tcbuildvm.slice` (CPUWeight=idle,
  shipped by P279), so it is last against the kiosk and every desk, and it has no memory protection; when memory runs out the build VM is ended first, then
  desk 4 … desk 1 last. Each desk's memory: `host.desk_memory_mb`, or the PC's memory less 1 GB shared out (1.5 to
  4 GB each); a desk gives unused memory back (balloon free page reporting).
- **Network:** each desk's VM is behind the PC (QEMU's user network, outbound only); a firewall rule keeps desks off the
  PC's own services and its private-network interface. A desk prints and reaches its company as a thin client does.
  One exception, for LocalSend (P326; owner, 21 December 2026: "i dont see v15 on my windows localsend. why?"): one port
  of the PC per desk (`host.localsend_port` + desk − 1) is forwarded to that desk's LocalSend port, and the PC announces
  the desk on the office network and opens that port to it only while someone is signed in on the desk (the
  [LocalSend guide](thin-client-localsend.md), "Desks").
- **Only what the desks use** (owner, 18 December 2026, the correction of an accepted exception): a desk's QEMU has only the
  devices named in `tchost.qemu_command` (`-nodefaults`: no 9p file sharing, SD card, smart card or QXL; no guest
  agent; VAPIC off), and the image carries none of QEMU's optional parts that no desk or build VM loads (the other
  audio outputs such as PipeWire, USB redirection, the smart-card reader, the other screens, the bridge helper;
  `customize.sh`). Kept because the desks use them: the user network (slirp: the desk's only network), virtio
  graphics with virgl (3D when the PC has a render node; a desk that fails with it starts without), USB host
  passthrough (each seat's Bluetooth, sound, signature tokens and, since 27 December 2026, cameras; keyboards and
  mice go by input-linux), ALSA sound (desk 1) and the GTK screen. The camera inside a desk (section 14.3) added no
  QEMU part.
- **The screens (agreed with the owner, 17 December 2026; no other text is shown):**

| Situation | Text | Choices |
|---|---|---|
| Started from a stick, on a PC that could run several desks (virtualization + enough memory) | one extra line on the first-start page: "This PC can run more desks. Ask your administrator to install the thin client on it." | none |
| A host's first start (or its approval ran out): monitor 1 before the desks start | the existing first-start and approval-code pages, with a small label "This PC" in the top corner | as today |
| Every desk's screens in host mode (sign-in, Desk, and a desk's own approval-code page until it is approved; since P295 no first-start page on a desk) | same as today, plus ~~a small label "Desk 1" / "Desk 2" (… "Desk 4") in the top corner~~ (replaced 19 December 2026, owner: "go, iii and iv as proposed": it covered the page's user icon) ~~a small label "D1" / "D2" (… "D4") at the top right, to the left of the page's user icon~~ (replaced 20 December 2026, owner: "pl move that to within user menu. Also add TS ver. in user menu": section 18.12.5) the desk's number in the Desk page's user menu, only when the PC runs two or more desks; with one desk, nothing | as today |
| ~~A desk waits for its key from the PC (P295, 18 December 2026; only with `host.desk_keys: true`)~~ (removed 19 December 2026 with the desks' keys service) | ~~nothing new~~ | |
| A desk that has not joined shows its approval page (owner, 19 December 2026, "texts fine"; replaces the stick's wording on a desk) | "This desk needs an administrator's approval." "Send this code to your administrator." and the code | the admin approves it once |
| A desk VM is starting | "Desk 2 is starting…" (with its number) | none |
| A desk VM could not start | "Desk 2 could not start. The other desks keep working. Restart the PC, or tell IT." (with its number) | none |
| A monitor for another desk is plugged in later | that desk starts by itself and shows its own approval code (the desk's approval page above) | the admin approves it once |
| A desk's monitor has no keyboard bound and a free keyboard is plugged in (owner, 18 December 2026) | "Desk 2: press any key on the keyboard for this screen." (with its number; one desk asks at a time) | press a key on the keyboard for that screen |
| The same, on a desk that has not joined its private network yet (owner, 19 December 2026, "texts fine": the desk's code was hidden behind the prompt until a key was pressed) | under the prompt, one line lower: "Then this desk shows its approval code." | press a key on the keyboard for that screen |
| A desk's monitor has no keyboard bound and no free keyboard is plugged in | "Desk 2: plug in a keyboard and mouse for this screen." | plug in a keyboard and mouse |
| A key on a keyboard already bound to another desk | nothing changes; the screen keeps asking | press a key on a free keyboard |
| A desk's sign-in asks for the phone and the PC's Bluetooth is free (owner, 18 December 2026) | nothing new: the browser's passkey prompt as on any thin client | as today |
| A desk's sign-in asks for the phone while another desk is signing in | "Phone sign-in is in use on another desk. It will be free in a moment." on the sign-in page; the page tries again by itself | wait |
| A desk's sign-in asks for the phone and the PC's Bluetooth is not working | "Phone sign-in is not available on this PC right now. Ask your administrator." on the sign-in page | ask the administrator |

- **Limits of this version (on record):** the office desktop option (next to Windows) runs one desk; touchpads and touch
  screens are not passed to desks; the host does not turn a monitor off for a desk that is only idle (the desk's own
  power setting powers the desk off after its wait); one desk's sound needs sound drivers in the image and a USB sound
  device for the other desks; a camera reaches a desk only when it is a USB camera (a built-in camera on the PC's own
  USB goes to desk 1; one on another bus, such as Intel's IPU, reaches no desk; section 14.3); the PC's Bluetooth serves one desk's phone sign-in at a time (the others wait);
  the restart notice after an update (P258) is not shown inside desks (the update starts at the PC's next start);
  3D graphics in a desk (virgl) is used only where the PC has a render node, and a desk that fails with it at once
  starts without it next time; when the host screen itself restarts (or gives way to the PC's own page), the desks
  restart too and their sessions end.

### Code

- `integrations/thinclient/rootfs/usr/local/lib/thinclient/tchost.py`: every rule and limit (`decide`, `host_ready`,
  `desk_count`, `desk_memory`, `desk_cpus`, `outputs`, `capacity`, `desk_outputs`, `input_devices`, `usb_devices`,
  `assign_seats`, `keyboard_desks`, `free_keyboards`, `asking_desk`, `prompt_for`, `shown`, `qemu_command`, `desk_cmdline`, `desk_ids`, `sway_config`, `bar_line`, `slice_properties`,
  `slices_text`, `firewall_rules`, `parse_agent_line`, `report`; the agreed texts `TEXT_STARTING`, `TEXT_FAILED`,
  `TEXT_LABEL`, `TEXT_THIS_PC`, `TEXT_SUGGEST`, `TEXT_PRESS_KEY`, `TEXT_PLUG_KEYBOARD`, `TEXT_PRESS_KEY_HINT`; the hint's
  bar `hint_bar_height`, `hint_line`, `hint_wanted`, `HINT_LINE_GAP` (1.5 lines), `HINT_AFTER_SECONDS` (1 s)). In
  `thinclient-host`: `prompts`, `bind`, `wake_fds` (free keyboards while a desk asks), `keep_seats` (TC_DESKS
  `seats.json`), `joined` with the TC_DESKS mark `desk<N>-joined` (removed when the desk's disk is made anew),
  `show_bar` and `hints_round` (the hint's bar shown 1 s after the prompt's, so it is drawn on top), `cmd_hint`.
- `rootfs/usr/local/lib/thinclient/tcbt.py`: the shared Bluetooth (`H4Reader`, `controllers`, `shared_controller`,
  `open_user_channel`, `Broker`: one desk at a time and the hold time, `Share`: the host's forwarding thread,
  `DeskRelay`: the desk's `/dev/vhci` controller; the agreed texts `TEXT_BUSY`, `TEXT_UNAVAILABLE`). In
  `thinclient-host`: `bt_ask`, `bt_round`, `bt_controller`, `bt_text` (the report's "Bluetooth" line).
- Consent extension: `bluetooth-main.js` (the page's world: waits for the Bluetooth before the passkey prompt),
  `bluetooth.js` (the agreed texts, in a line at the bottom of the page: the browser's passkey prompt opens at the
  top centre), `background.js` (type `bluetooth`; a frame's text to the top frame, `bluetooth-show`); its helper
  `thinclient-consent-host` (`bluetooth_answer`). P328: the Web app's extension (`web-extension/`) has the same
  `bluetooth-main.js` and `bluetooth.js`, its `background.js` (`askBluetooth`) and helper `thinclient-web-bt-host`
  (`answer`; `in.unformat.thinclient_webbt.json`, `tcsettings.WEB_BT_HOST`); `thinclient-desk`: `WEB_BT_SOCK`,
  `Bluetooth.ask(what, who)`; `thinclient-web.service` (`BindReadOnlyPaths` of the helpers' folder). Tests
  `tests/test_thinclient_bt_share.py` (`WebHelper`, `Page`, `DeskSide`).
- `rootfs/usr/local/sbin/thinclient-host`: `mode` (thinclient-host-mode.service), `kiosk-allowed` (the kiosk's
  condition), `screen-allowed` (the host screen's), `run` (thinclient-host.service: the PC's own page or the host
  screen, desks, seats over QMP, bars, the desks' channel, wake, power-off, the kept settings), `desk N`
  (thinclient-desk@N.service: the desk's disk, then QEMU), `bar`, `hint`, `wait-ready` (thinclient-stick-good's drop-in),
  `report` (the support report's "Desks" section; the host rewrites it at once when the PC's Bluetooth is taken, lent
  or taken back, a keyboard is bound or freed, or this PC is set up, else every 4 minutes).
- `rootfs/usr/local/sbin/thinclient-desk`: `env` (thinclient-desk-env.service, in a desk), `run`
  (thinclient-desk.service, in a desk; also the sign-in page's Bluetooth asks, class `Bluetooth`), `bt`
  (thinclient-desk-bt.service, in a desk, images with Bluetooth on), `label` and `show-label` (the kiosk's sway bar `desk`: "Desk N" in a desk,
  "This PC" on a host's own page).
- Units: `thinclient-host-mode.service`, `thinclient-host-screen.service` (sway as `tchost`; no [Install], started by the
  host service), `thinclient-host.service`, `thinclient-desk@.service`, `thinclient-host.slice`,
  `thinclient-host-desk1..4.slice`, `thinclient-desk-env.service`,
  `thinclient-desk.service`, `thinclient-stick-good.service.d/p281-host.conf`; the kiosk runs where
  `thinclient-host kiosk-allowed` says, thinclient-power only when the PC is not a host.
- First-start page: `thinclient-enrol` (`MORE_DESKS`, `/status` `more_desks`).
- Settings (signed; defaults and ranges in `tcsettings.py`; the module README lists them): `host.enabled` (true),
  `host.min_memory_gb` (8, 8-64), `host.second_desk_memory_gb` (16, 8-64, not under `host.min_memory_gb`; 21 December
  2026), `host.min_cpu_cores` (4, 2-64), `host.min_monitors` (1, 1-4; connected at the start; 2, 2-4 until
  21 December 2026), `host.zram_percent` (50, 0-100; 21 December 2026), `host.swap_gb` (32, 0-64; 21 December 2026),
  `host.desks_max` (2, 1-4), `host.desk_memory_mb` (0 = shared out, or 1024-16384),
  `host.seats` (pins, 0-32), `host.bluetooth_hold_seconds` (120, 30-600: the longest one desk holds the PC's
  Bluetooth for a phone sign-in), `host.localsend_port` (53318, 1025-65532: the PC's port for desk 1's LocalSend, desk N
  this + N − 1; applies at the next start); `host.desk_keys` was removed (19 December 2026): a file or kept copy that still
  carries it passes and the value is left out (`tcsettings.RETIRED`). The host keeps a copy of its own on TC_DESKS (`host-settings.json`) for the next start;
  the number of desks and memory apply at the next start, pins within seconds.
- Image: `qemu-system-x86` and `qemu-system-gui` (QEMU's GTK screen) in `thinclient.py` `CORE_PACKAGES`; users `tchost`
  and `tcdesk1..4` in `customize.sh`.
- Each desk with its own code: the desk goes the way of every thin client (`thinclient-tailnet` `wait_for_approval`,
  then its saved state). `approval_page(..., is_desk=True)` in a desk VM: the texts `TEXT_DESK_APPROVAL`,
  `TEXT_DESK_SEND_CODE`. One code per desk: `pending_code`, `note_pending` (`/run/thinclient/tailnet-pending.json`:
  the server and name of a join that waits for its approval; a restarted join to the same server under the same name
  waits on it, the browser is not restarted; the page leaves the code only after `APPROVAL_GONE_POLLS` (3) polls in a
  row find no program, so a restart in between does not take it away).
- The channel (`tcdesks.py`, `thinclient-desk`, `thinclient-host` `message`): `enrol` (P295: the PC's enrolment,
  `host_enrolment`; `thinclient-enrol` `from_host`), `pcname` (the PC's node name, written by its `thinclient-tailnet`
  `keep_node_name` to `tchost.PC_NAME_FILE` after each join; `tcdesks.pc_name`, `desk_name`, `pc_name_for_desk`,
  `PCNAME_WAIT` 30 s), `joined` (`thinclient-desk` `joined_state`: true once the desk has joined, false while it shows
  its approval page). `tchost.DESK_ASKS` (`enrol`, `pcname`); `keep_host_settings` and the command `keep-settings`
  (`thinclient-settings.service` `ExecStartPost` and the settings service's `host` action). `thinclient-desk.service`
  starts before `thinclient-enrol.service`.
- Removed with the desks' keys service (19 December 2026): `integrations/headscale/thinclient_desks.py`, its unit, the
  gate's port 8088 and the policy line; on the thin client `thinclient-desks-sync.service`, the command `desks-sync`,
  the desk's join with the PC's key and the setting `host.desk_keys`.
- Tests: `tests/test_thinclient_host.py`; `tests/test_thinclient_sway.py` (the label bar); `tests/test_thinclient_bt_share.py`
  (the shared Bluetooth: framing, rules, forwarding over socket pairs, the desk's answers, the page under node);
  `tests/test_thinclient_desk_screens.py` (the desk's approval page, the line under the prompt and its bar, the
  desk's name after its PC, one code per desk, the channel, nothing left of the desks' keys service).

### Setup checklist

1. Install the thin client on the PC's own disk from a stick ("Erase this PC and install the thin client only").
2. Check the firmware has virtualization on (VT-x / AMD-V); the PC has at least 8 GB (16 GB for a second desk, section
   14.1) and two monitor ports.
3. Start the PC; monitor 1 shows "This PC" with the first-start page: set up and approve the PC itself.
4. Desk 1 then starts and shows its own approval code: approve it in "Thin clients waiting". Plug in the second
   monitor, keyboard and mouse; desk 2 starts and shows its code: approve it too. Once per desk; later starts need no
   code. In the admin's node list each desk is `<PC's node name>-d<N>`.
5. ~~Set up each desk as a thin client (server address, approval in "Thin clients waiting").~~ (replaced by P295: no
   server address on a desk; one approval per desk, step 4.) When a desk is removed, the admin deletes its node (SOP
   C2). ~~The desks' keys service on the server~~ (removed 19 December 2026).
6. In the PC's own support report, "Desks (P281)" shows `mode: host`, each desk's monitor and devices, and the slices.
   If a keyboard is on the wrong desk, pin its port with `host.seats` and publish the settings.
7. To run one desk only on such a PC: `host.enabled: false` (applies at the next start; the PC is then the one desk).

### 14.1 Changes of 21 December 2026: memory, swap, faster desks, the touchpad, desk 2 plugged in later

Owner, 21 December 2026, after a day on an 8 GB laptop with two desks: "desk1 is starting / desk2 is starting / these
screens took a long time / anyway to decrease the time? ... like instantly"; "lets make 16gb min. criteria for having
multiple desks", then "if 8gb, one desk and one buildvm with the desk priority rule, if 16gb, second desk is
available"; "i dont want the need for configuration chnage when i add more ram"; "keep swap at 32gb"; "on lenovo v15
trackpad isn't working"; "i connected hdmi but it wouldn't show d1 / it needs to be connected at startup? if yes, its
not acceptable", then "yes" to a second desk started by plugging in a monitor and pressing a key, in place of a
user-menu button.

**Workflow**

- **8 GB PC:** it is a host with desk 1 alone (a desk VM), and the build VM has its place beside it (its own rules,
  section 17). Memory added later brings desk 2 at the next start, with no setting changed. A second monitor plugged
  in shows **"A second desk needs 16 GB of memory in this PC. Ask IT."** across that monitor (agreed, 22 December
  2026, Table 3 option B; `tchost.TEXT_NO_SECOND_DESK`, the number from `host.second_desk_memory_gb`). This replaces
  the 21 December line "a second monitor shows the same picture": the image has no mirroring tool.
- **A host that already runs all its desks** (`host.desks_max`, or as many monitors as its graphics drive): one more
  monitor shows **"This PC already runs all the desks it can."** (`tchost.TEXT_ALL_DESKS`).
- **A PC that runs one desk directly** (no virtualization, under 4 cores, under 8 GB, graphics for one monitor, a stick
  start, or `host.enabled: false`): a second monitor shows **"This PC can run one desk only."** (`tchost.TEXT_ONE_DESK`).
  The person does nothing (unplug the monitor, or ask IT). **Next to Windows** (the desktop option) the PC also runs
  one desk, but its other monitors show nothing (screens table of 24 December 2026: "runs one desk; ... nothing is
  shown"; `tchost.onedesk_wanted`). Memory added later and a restart: no text, desk 2 starts.
- **16 GB and up:** desk 2 as before. The PC may start with one monitor; desk 2 starts when a monitor is plugged into
  any free port, asks for its keyboard on its own monitor ("Desk 2: press any key on the keyboard for this screen.",
  the agreed text of 18 December 2026) and shows its own sign-in page; desk 1 is not touched.
- **Laptop:** the PC's own touchpad works on desk 1 (the desk with the PC's own keyboard), with the desk's own
  touchpad settings (tap, scroll).
- **Swap:** nothing to do. On a PC that runs desks the host sets up compressed memory and an encrypted swap file at
  every start; the support report's "Desks (P281)" section shows them (`swap (...)`).

**Logic**

- **Desk 2 from `host.second_desk_memory_gb` (16) as sold** (`tchost.desk_count`, `second_desk_floor_mb`): under it the
  host runs desk 1 alone (`decide`'s reason "desk 1 only: ... (host.second_desk_memory_gb)"); `host.min_memory_gb` (8)
  stays the host's own floor. This replaces "8 GB: two desks and a build VM" of 16 December 2026. `host.desks_max: 1`
  still means one desk directly on the PC, as before.
- **The memory split counts what the PC holds** (`desk_memory(..., used_mb)`): the PC's shared memory at the start
  (`tchost.shared_mb`, `Shmem`: chiefly the running system copied into memory next to Windows) and, next to Windows,
  the desks' system copy still to be made, come off before the rest is shared out. On the 8 GB laptop the host used
  about 2 GB, 1.7 GB of it shared, which the split did not count; desk 2 was ended three times by the out-of-memory
  killer.
- **Compressed memory and swap** (`thinclient-host` `memory_room`, once per start in the host service): zram of
  `host.zram_percent` of the memory (zstd, priority 100), then a swap file of `host.swap_gb` on TC_DESKS (priority
  10) on a loop device, opened with plain dm-crypt and a 512-bit key read from `/dev/urandom` at every start: the key
  is only in memory, so nothing in the swap is readable after power-off. TC_DESKS is made 1 GB + `host.swap_gb` when
  the disk's free space holds it (`desks_part_mb`), else 1 GB as before; an older 1 GB TC_DESKS has no room (zram
  only); with less room a smaller file, none under 1 GB (`swap_mb`). The build VM stays out of swap
  (`MemorySwapMax=0`).
- **Desks start faster:** the desk's kernel line no longer has `live-media-timeout=30`. Debian 13's live-boot does not
  look for its medium before that many seconds have passed (`find_livefs` in `9990-misc-helpers.sh`: "don't start
  autodetection before timeout has expired"), so every desk waited 30 s before its system ran: the 32 s measured on
  desk 1 before its own log began. Without it live-boot looks at once and again every second, up to 60 s. A host's
  own `live-media-timeout` is never passed to a desk (`HOST_ONLY_KEYS`).
- **The PC's own touchpad** (`tchost.builtin_touchpads`): a multi-touch pointer device (`INPUT_PROP_POINTER`, not a
  touch screen) that is not on USB. QEMU's `input-linux` passes only keys and relative motion, so the touchpad goes
  whole to the desk that has the PC's own keyboard (`touchpad_desk`, desk 1 by default) as a `virtio-input-host-pci`
  device on that desk's QEMU line, when the desk starts.
- **Desk 2 plugged in later** (`host.min_monitors` 1; this changes P281 iii/iv of 19 December 2026, "desks only with
  two monitors at the start"): at the start the ports with a monitor come first (`desk_outputs`), so the one
  connected monitor is desk 1's whichever port it is on. A monitor plugged into a port no desk has moves the lowest
  desk above 1 that is not running and has no monitor to that port (`follow_monitors`; pinned desks and ports never
  move): the host screen's configuration is written again and reloaded (`swaymsg reload`; the running desks' windows
  stay), then the desk starts as its monitor is connected.

**Code**

- `tchost.py`: `second_desk_floor_mb`, `shared_mb`, `desk_count(cfg, monitors, mem_mb, second_floor_mb)`,
  `desk_memory(..., used_mb)`, `decide`, `desks_part_mb`, `desks_partition_command(..., size_mb)`, `zram_mb`,
  `swap_mb`, `swap_file_command`, `swap_commands`, `zram_commands`, `swaps_active`, `SWAP_FILE`, `SWAP_NAME`,
  `SWAP_MIN_MB` (1024), `ZRAM_PRIORITY`/`SWAP_PRIORITY`, `desk_cmdline`, `HOST_ONLY_KEYS`, `builtin_touchpads`,
  `touchpad_desk`, `touchpad_args`, `qemu_command(..., touchpads)`, `desk_outputs`, `follow_monitors`,
  `TEXT_NO_SECOND_DESK`, `TEXT_ALL_DESKS`, `TEXT_ONE_DESK`, `SPARE_MEMORY`/`SPARE_FULL`, `sway_config(..., spare,
  spare_kind, second_gb)`, `spare_text`, `spare_line`, `centred_line`, `onedesk_wanted`, `onedesk_plan`,
  `onedesk_line`, `ONEDESK_BAR`, `report(..., swaps, touchpads)`.
- `thinclient-host`: `cmd_mode` (memory facts, `memory_held`), `make_desks_partition(f, cfg)`, `write_sway` (every
  port no desk has gets the spare bar; its text by `memory_held`), `memory_room`, `Host.follow_monitors`, `cmd_desk`
  (the touchpad), the commands `spare WIDTH KIND GB`, `onedesk-watch` and `onedesk`.
- The kiosk's `sway/config`: the bar `onedesk` (on no monitor at the start: `output thinclient-no-output`) and `exec
  thinclient-host onedesk-watch`. On a PC that runs one desk directly the watcher adds every active output but the
  one holding the Desk's workspace to that bar (`bar onedesk height H`, `bar onedesk output NAME`; sway 1.10 adds
  outputs to a bar at run time and swaybar re-reads them, but cannot take one off), then shows it (`mode overlay`).
  When the Desk itself lands on an output of the bar (its own monitor unplugged), the bar is hidden everywhere, so the
  text never covers the Desk. Not tried on a real PC yet (the image round).
- `thinclient-check-pc`: `SECOND_DESK_MEMORY_GB` (16) in `desk_count` (the full result only; no screen text).
- Settings: `host.second_desk_memory_gb` (16, 8-64), `host.zram_percent` (50, 0-100), `host.swap_gb` (32, 0-64),
  `host.min_monitors` (1, 1-4).
- Tests: `tests/test_thinclient_desks_1221.py`.
- Not checked on a real PC yet: the time saved per desk; the touchpad inside a desk (virtio-input-host); a monitor
  plugged into another port and the host screen's reload; swap and zram setup on the PC.
- Not in this change, waiting for the owner: the Windows installer's desks question for 33 GB (its agreed texts say
  1 GB; a new table first), the text for a second monitor under 16 GB, and the texts for "no keyboard", "could not
  start" and "PC cannot run desks" in the plug-in flow (the agreed texts of 17-18 December 2026 stay until then).

### 14.2 Changes of 22 December 2026: desks on screen sooner

Owner, 21 December 2026: "desk1 is starting / desk2 is starting / these screens took a long time / anyway to decrease
the time? ... like instantly"; 22 December 2026: "in this build. do it now". Measured on a laptop's desk: 32 s before
the desk's own system ran, 10 s more to its screen, and at a desk's first start 1 min 35 s between its enrolment and its
node name. Aim: each desk on its screen about 15 s after the PC's own start. Not wanted: keeping a desk's memory on disk.

**Workflow:** nothing to do. No screen and no text changes.

**Logic**

- **The 32 s** was `live-media-timeout=30` on the desk's kernel line (14.1, removed on 21 December 2026); this update
  carries that change to the PCs. Nothing else on a desk's own start waits by design: QEMU starts the desk's kernel
  itself (`-kernel`: no boot menu, no firmware looking for a disk), the line has `quiet`, the host's own start and
  console options are not passed on (`HOST_ONLY_KEYS`), and a desk has no serial port (`-serial none`).
- **The desks start as soon as the host screen is up.** QEMU's window cannot open before it (found on the virtual PC,
  18 December 2026), so that is the earliest point; the host service itself starts right after the start's mode is
  decided, not after any desktop. While the host screen starts, the host looks every 0.25 s (`SCREEN_TICK`) instead
  of every 2 s (`TICK`).
- **(Replaced 23 December 2026: desks next to Windows removed; see section 27.) Next to Windows, the desks' system is copied into memory from the host service's start**, in the background while
  the host screen starts (`Host.system_early`), instead of when desk 1 starts. Only on a PC that is set up (no page of
  its own to show first). A failure is logged and desk 1's start tries again, as before; the copy is checked the same.
- **A desk's first start, enrolment to node name.** A new desk gives itself a private network only when its first
  signed settings arrive. Applying them restarted the changed parts one after the other, in the order of their names,
  each waited for: the kiosk, then the printers (`thinclient-printers` gives each printer that does not answer 45 s),
  and only then the private network that names the node. Now the private network is restarted first, and the kiosk,
  the printers and the private network are restarted without waiting for them (`systemctl --no-block`; systemd still
  starts the support screen after the private network). A join that waits for its approval no longer holds the later
  parts (touchpad, USB block, Web) until an administrator approves either.
- **Measured and expected.** Measured (laptop, 21 December 2026, before these changes): 32 s, 10 s, 1 min 35 s.
  Expected, from the code, not measured: about 30 s less per desk start (the timeout); up to 1.75 s less waiting for
  the host screen; next to Windows, the copy's time overlapped with the host screen's start; at a desk's first start,
  the kiosk's stop and 45 s per printer that does not answer less (which of these made the 1 min 35 s was not checked:
  the desk's log was not read). Still in that window: the wait for the network (at most 30 s) and the settings fetch
  (at most 20 s, again after 30 s when it fails).

**Code**

- `thinclient-settings`: `RESTART` (`kiosk`, `printers`, `tailnet` with `--no-block`), `FIRST`, `restart_order`,
  `step`. The kiosk with `try-restart` since 24 December 2026 (below).
- `thinclient-host`: `SCREEN_TICK`, `Host.round` (`screen_wait`), `Host.loop`, `Host.system_early`.
- `tchost.py`: `desk_cmdline`, `HOST_ONLY_KEYS`, `qemu_command` (unchanged here).
- Tests: `tests/test_thinclient_settings.py` (`RestartOrder`), `tests/test_thinclient_host.py` (`DesksStartSooner`),
  `tests/test_thinclient_desks_1221.py` (`FasterStart`).

**A settings change no longer restarts the desks (24 December 2026).** Found 23 December 2026 on a PC with desks: a
signed settings change that touched the kiosk ("changed: kiosk") ended desk 1 (`thinclient-desk@1` exited with status
1 and started again), and the open work in it. Cause, from the code (not checked on the PC): on a PC with desks the
kiosk runs only until the desks are ready; then the host screen has `tty1` and the kiosk is stopped. The kiosk group's
`systemctl restart thinclient-kiosk.service` started it again; systemd runs its `ExecCondition`
(`thinclient-host kiosk-allowed`, which refuses on a host) with the kiosk's terminal settings (`TTYVHangup`,
`TTYVTDisallocate` on `tty1`), and that hung up the host screen, whose windows are the desks. Now the kiosk group uses
`systemctl --no-block try-restart thinclient-kiosk.service`: the kiosk restarts only while it runs (a PC without desks,
a desk VM, a host still showing its own page), and under the host screen nothing restarts. The owner: "go" to putting it on the next thin-client update
list (23 December 2026); the proposal there was "restart only the screen". Test: `tests/test_thinclient_settings.py`
(`RestartOrder`, the run loop). Not checked on a real PC.
- Not checked on a real PC yet: every time above. Found, not changed (it is the PC's own start, not the desks'): the
  kiosk waits for `thinclient-profile-ctl`, which waits for the network (`network-online.target`, at most 30 s), so a
  PC without a network shows its first page up to 30 s later.

Written with AI assistance (Claude Code).

### 14.3 Changes of 27 December 2026: the camera and the microphone inside a desk

**Decision.** The owner, 22 December 2026: "make sure cam, mic, speaker work. we might use matrix voice calls and video
conference in future"; 27 December 2026: everything open goes into this build, which for the thin client includes the
camera inside a second desk. Until now a camera on a PC with desks stayed with the PC itself, where nothing uses it (the
kiosk does not run under the desks), so no desk, not even desk 1 on a PC that runs only desk 1, had a camera.

This changes what the owner agreed on 22 December 2026 (decision log, "USB cameras on the PC itself"): "They still never
pass to desks" -> a USB camera goes to the desk of its seat, whole, with its microphone.

**What happens.** A USB camera is one more device of a desk's seat and follows the rules a USB headset already follows
(section 14, "Keyboards are bound by a key press"; `tchost.assign_seats`). No new setting, no new text, nothing on any
screen changes.

| Situation | Which desk gets the camera |
|---|---|
| A USB camera on a desk's seat: on the hub or receiver of that desk's keyboard (for example a monitor's USB hub with the keyboard on it) | that desk, with the camera's microphone |
| A loose USB camera plugged straight into the PC (not beside a keyboard) | the first desk that has a keyboard and no camera yet (usually desk 1); to give it to desk 2, plug it into desk 2's hub, or the administrator pins its port (`host.seats`) |
| The PC's own built-in camera on the PC's own USB (a laptop's, on a port the PC marks as fixed) | desk 1, like the PC's own keyboard, touchpad and sound; a `host.seats` pin of its port moves it |
| Two cameras: a built-in one and a loose USB one | the built-in one desk 1, the loose one the next desk with a keyboard and no camera |
| A camera already given to a desk | stays with it while it stays plugged in, as keyboards do; unplugged, it is free again |
| A camera with a part the USB block blocks (a vendor-specific part without a network driver, a storage part), or with `0e` taken out of `usb.allow_classes` | stays with the PC; no desk gets it (as a headset with a storage part) |
| A built-in camera that is not on USB (Intel's IPU and other MIPI cameras) | no desk; it cannot be passed whole (and the image may have no driver for it, section 23) |

- **Microphone.** Desk 1 keeps the PC's own microphone (QEMU's emulated sound card, `hda-duplex` on the ALSA backend,
  speaker and microphone; unchanged). Desk 2 and up get a microphone from their seat: the camera's own microphone, which
  comes with the camera, or a USB headset or USB microphone (as since P281). The PC's own microphone (built-in, or the
  PC's microphone jack) is desk 1's only.
- **Speaker.** Unchanged: desk 1 plays on the PC's own speaker; desk 2 and up on a USB headset or USB speaker on their
  seat.
- **Never open in two places.** On a PC with desks the kiosk runs only before the desks start (the PC's own first-start
  or approval page) and is stopped before any desk starts. QEMU's `usb-host` takes the whole device from the PC's own
  drivers (the camera driver and the sound driver of its microphone) while the desk has it, so the PC cannot open it
  then; when the desk stops or the camera is taken back, the PC's drivers take it again and nothing on the PC opens it.
- **One device, one desk.** A camera with a microphone is listed once, as a camera (`tchost.usb_devices`), so it is
  never passed twice and its microphone never goes to another desk than its picture.
- **Inside the desk** the camera is a USB camera as on any thin client: the desk's own USB block allows it (`0e` is in
  the default `usb.allow_classes`), its kernel's camera driver takes it, and the Desk's calls use it without Chromium's
  question on the hosts of section 23 (`VideoCaptureAllowedUrls`, `AudioCaptureAllowedUrls`).
- **QEMU parts (P281, "Only what the desks use").** Nothing added: QEMU's USB host passthrough (`hw-usb-host`) was
  already in the image and on each desk's command line through `qemu-xhci`, for the seat's Bluetooth, sound and
  tokens; the camera is passed the same way (QMP `device_add usb-host` while the desk runs). No new sound part either:
  desk 2's microphone is a USB device passed whole.
- **Support report.** The PC's "Desks (P281)" section names the camera among the desk's devices (`camera|<port>|`).
  The PC's own "Sound and camera devices" section shows a camera that a desk holds with the driver `usbfs` (QEMU) and
  no camera made for it; the desk's own report shows it with its camera driver (SOP
  [Thin-client image](../sop/thin-client-image.md), "Sound and camera devices in the support report").

**Code.**

- `tcusb.py`: `DESK_CLASSES` has `0e`; `desk_may_take` (unchanged rule: every interface in it, none blocked here).
- `tchost.py`: `usb_devices` (kind `camera`, one entry per camera, `fixed` for the PC's own), `assign_seats` (rule 3:
  the PC's own camera to desk 1; rule 6: a loose camera like a loose headset), `usb_device` (unchanged `usb-host`).
- `thinclient-host`: `Host.pass_devices`, `Host.hand_over` (unchanged: every device that is not a keyboard or mouse is
  passed with `device_add usb-host` after its USB node is given to the desk's QEMU user).
- Tests: `tests/test_thinclient_usb.py` (`test_usb_cameras_on_the_pc_and_on_their_desk`, `Desks`
  `test_a_usb_camera_is_one_device_for_one_desk`), `tests/test_thinclient_host.py` (`Seats`
  `test_cameras_follow_the_seat_rule`, `test_cameras_found_with_the_fixed_mark`).

**What the test round on a real PC must check** (a PC with two desks; not done):

1. A USB webcam with a built-in microphone on desk 2's keyboard hub: in desk 2, a call in the Desk's chat shows the
   picture and sends the voice; desk 1 does not see that camera; the PC's report lists `camera|<port>|` under desk 2.
2. The same webcam plugged straight into the PC, with desk 1 and desk 2 each having a keyboard: it goes to desk 1;
   pinned to desk 2 by `host.seats`, it goes to desk 2.
3. A USB headset on desk 2's hub (no camera): desk 2's call has its microphone and plays on it; desk 1 still plays on
   and records from the PC's own sound.
4. A laptop with two desks: its built-in camera (if it is on USB) works in desk 1; a USB webcam on desk 2's hub works
   in desk 2 at the same time.
5. Unplug the webcam during a call in desk 2 and plug it in again: the call loses and then finds the camera; nothing
   else of desk 2 or desk 1 stops.
6. Speaker: a sound in desk 1 plays on the PC's speaker, a sound in desk 2 on desk 2's USB headset or speaker.

**Not checked:**

- Nothing on a real PC: no camera, microphone or speaker in any desk has been tried. In particular, whether QEMU's
  `usb-host` on `qemu-xhci` carries a webcam's picture smoothly (a camera sends a steady stream, unlike a keyboard or
  a headset's small packets), and at which resolution; and whether QEMU, under its sandbox and as the desk's own user,
  can take the camera from the PC's driver (it does this for headsets today, also not checked on a real PC).
- Whether laptops mark their built-in camera's port as fixed; a port marked "unknown" makes the built-in camera a loose
  camera (the first desk with a keyboard and no camera, usually desk 1).
- Webcams whose extra parts the USB block blocks (some have a vendor-specific part for their own settings): such a
  camera stays with the PC and reaches no desk; how common that is was not checked.
- The test round itself (above); no image was built for this change.

Written with AI assistance (Claude Code).

## 14. "Check PC compatibility to install Thin Client alongside your OS" from the stick, with the install in the same session (P293)

Owner, 17 December 2026: on the old PC a stick plugged in before "Make a new stick" asked for it was not found ("Enter:
Look again" repeated): "address this on your next delta". And: "lets build a 'verify compatibility of this pc to run
thinclient as an installed beside your windows' ... this could avoid failed runs"; "include virtualization support and
multiple desks in the report also. if all goes nice, you let me install in the same session".

### Workflow

1. **IT, at the PC:** start it from any current thin-client stick holding Space (Shift or Esc on a PC that GRUB
   starts), pick **Check PC compatibility to install Thin Client alongside your OS**. "Checking this PC… about one minute." The PC is not changed.
2. **The result** is one of four, each ending "The full result goes to your administrator once this PC is approved.":
   - **All fine:** "This PC is ready. The thin client can be installed next to Windows."
     Press **I** for "Install next to Windows": the install screens of "Install on this PC (keep Windows)" follow at
     once (choose the disk, type INSTALL). Or Enter to restart.
   - **Stick only:** the PC runs the thin client from the stick but cannot have it installed next to Windows yet; the
     reasons say what to change (for example "switch the storage mode to AHCI in the BIOS"). Enter restarts.
   - **No disk** (owner, 18 December 2026): "No disk was found inside it. This PC can run the thin client from the stick however, installing on a hard disk will give you advantage of running multiple desks. Contact your Administrator." Enter restarts.
   - **Can't run:** no network the thin client can use; the reason says what to plug in. Enter restarts.
   - **Virtualization switched off** (owner, 18 December 2026): on any of them, "Virtualization is switched off in this PC's BIOS. Switch it on to run more than one desk." above the last line.
3. **The administrator** gets the full result in the PC's support report once it runs the thin client from that stick
   and is approved (`== Check PC compatibility to install Thin Client alongside your OS` in the report); the stick keeps the last one in `check-pc.txt` on its `TC_DATA`.
   Over SSH: `cat /run/thinclient-data/check-pc.txt` on the thin client started from that stick.
4. **"Make a new stick"** finds a stick already plugged in when its screen opens (not the stick the PC started from).

### Logic

- **Only the agreed texts** (owner, 17 December 2026; table in the module README, "Check PC compatibility to install Thin Client alongside your OS": what the screen
  says). The reasons for a BIOS start and for a Windows disk without the UEFI layout, and the virtualization line
  (below), were proposed on 17 and 18 December and agreed by the owner on 18 December 2026. **No disk** has its own
  agreed screen (owner, 18 December 2026), replacing the Stick only reason "no disk was found inside it" first proposed;
  with no disk, any other reason goes to the full result.
- **The check and the install use one rule.** What can be installed is `thinclient-install`'s own `classify` (a blank
  disk, or at least 2056 MB unallocated next to an EFI partition, no BitLocker, GPT), so "All fine" never leads to an
  install screen that refuses. The stick's install never shrinks Windows; "only N GB free next to Windows" means
  unallocated space (Windows' own installer, `install.cmd`, takes the room from C: instead).
- **Intel RST:** an Intel controller in RAID mode with NVMe disks "remapped" behind it (the kernel says so), Intel VMD
  without its driver, or RAID mode with no usable disk. VMD with its driver (P270) and RAID mode with a usable SATA disk
  are fine.
- **Network:** a Wi-Fi interface (a card with a working driver), or a cable in a wired card. A wired card that is off is
  switched on for up to 6 seconds to see the cable, then off again; no address is taken.
- **Desks:** P281's rules: virtualization on, at least 8 GB as sold, at least 4 processor cores (19 December 2026;
  the 2 monitors connected are checked at each start, not here), the monitors the graphics drive at once,
  `host.desks_max`'s default (2) and the cap of 4; else 1. Virtualization the processor has but the firmware switched
  off adds, on every result screen, "Virtualization is switched off in this PC's BIOS. Switch it on to run more than one
  desk." (owner, 18 December 2026: "the user should be guided to switch on virtualization in bios if its set to off";
  the line agreed the same day; replaces the informational reason "virtualization is switched off in the BIOS: it runs
  one desk only"). Nothing extra when the processor has none. The desk count is in the full result only: the line "It
  can run N desks." agreed on 17 December was **removed** on 18 December 2026 (owner: "not necessary. how many desks to run is dependent on the resources. its not a decision nor a commitment"). No screen, guide or SOP
  suggests another way of installing (owner, 18 December 2026).
- **The result is kept and sent, never shown in full.** Device paths, controllers, sizes, Secure Boot, TPM, Bluetooth,
  the graphics outputs and tc-diag's sections go to `check-pc.txt`; the support report sends them only once the PC is
  approved (the report goes only through the private network).
- **"Make a new stick" and a stick in at the start** (P293 fix): the old rule left out every thin-client stick in at the
  start, because two sticks with the same partition names could each have given the system. Since P274 the start-up
  image takes the system from the disk the loader started from and notes it (`result=own`); with that note for the
  stick this runs from, the other stick played no part and is offered. Without it (a menu from before P274) the old rule
  stays.

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/sbin/thinclient-check-pc` | the checks, `decide`, the screen, `keep` (TC_DATA) |
| `rootfs/usr/local/sbin/thinclient-install` (`main`, `CHECK_PC`, `CHECK_INSTALL`) | runs the check for `tc_mode=check`; exit 10 goes on to the install screens |
| `rootfs/usr/local/lib/thinclient/tcsdboot.py` (`stick_entries`, `tc-m5-check`), `templates/stick-grub.cfg` | the menu line, on a stick only |
| `rootfs/etc/systemd/system/*` | `tc_mode=check` starts only the install screen (as the other tools) |
| `rootfs/usr/local/sbin/thinclient-support-report` (`CHECK_PC`, `CHECK_PC_LOG`) | `== Check PC compatibility to install Thin Client alongside your OS` in the report |
| `rootfs/usr/local/sbin/thinclient-make-stick` (`own_device`, `start_known`) | the early-plugged stick |
| `rootfs/usr/local/sbin/tc-diag` (`pci_devices`, `storage_mode`, sections) | reused for the controllers and the full result |

No new setting: the desk rules read P281's defaults (`host.desks_max` 2, `host.min_memory_gb` 8,
`host.second_desk_memory_gb` 16 since 21 December 2026; tchost's monitor count when the image carries it).

Tests: `tests/test_thinclient_check_pc.py`, `tests/test_thinclient_make_stick.py` (the early-plugged stick).

### Setup checklist

1. The stick carries an update with P293 (its start menu shows "Check PC compatibility to install Thin Client alongside your OS" above "Install on this PC").
2. On a test PC: "Check PC compatibility to install Thin Client alongside your OS" ends on one of the four results; on
   "All fine", I leads to the install screens.


## 15. The log kept across restarts, and the start menu (P296)

### 15.1 The log kept across restarts

Owner, 18 December 2026 ("agreed, add it to next update"): the admin needs the logs of earlier starts. Before, the log
lived in memory only (P166) and every restart lost it, including the log of a menu tool run such as "Make a new stick".

### Workflow

- Nobody does anything. At each start (a normal one, and the menu's tool modes) the thin client keeps its log in a
  small file on its own TC_DATA when there is room; nothing is shown on the screen.
- The admin reads earlier starts over the private network (SOP [Looking inside a thin client](../sop/thin-client-look-inside.md)):
  `journalctl -D /var/log/journal --list-boots`, then `journalctl -D /var/log/journal -b -1`.

### Logic

- **Where:** `journal.img` on this device's TC_DATA (a stick's on the disk the start came from, P274; an office
  desktop's by the ID its menu passed), an ext4 file system mounted at `/var/log/journal`. Never a plugged-in stick's.
- **How large (at most 50 MB, the owner's cap):** 32 MB on a stick (its TC_DATA is 64 MB; 16 MB stay free beside
  it), 48 MB on an office desktop, where TC_DATA must still hold one more version of today's size plus 256 MB after
  it, so an update always fits. Without that room (at least 12 MB) nothing is made and the log stays in memory, as
  before. These are fixed in the code (`STICK_MB`, `STICK_RESERVE_MB`, `DESKTOP_MB`, `DESKTOP_MARGIN_MB`, `MIN_MB`),
  not settings: they follow the partition sizes.
- **This start and earlier ones:** journald keeps at most 16 MB for this start (`SystemMaxUse`). The live system gets
  a new machine ID at every start, so each start writes its own folder and journald trims only its own; the oldest
  earlier starts are removed by `thinclient-journal` until 18 MB is free for this one. That is why `-D` is used to
  read them.
- **Never stops a start:** a damaged file is repaired (`e2fsck -p`) or made again; any failure leaves the log in
  memory (`Storage=auto`: journald writes to `/var/log/journal` only when it exists, and the image has no such
  folder). At shutdown journald goes back to memory and the file is unmounted.
- **What it holds:** the same lines as the log in memory. TC_DATA is not encrypted: someone holding the stick can read
  the log of its earlier starts, as they can read `make-stick.log` and the update log there today.
- **No secret is ever logged** (checked 18 December 2026 over every thin-client unit and script): Wi-Fi passwords go
  to iwd's file only, the private network's join key to `tailscale up` as `--auth-key=file:`, the build VM's join key
  to QEMU as a file, the vault's key never leaves the TPM's unseal; the enrolment code that is logged is the settings
  key's fingerprint, which is public (it is on the setup sheet). A test fails when a script logs a value whose name says
  it is secret (`NoSecretsInTheLog`).

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/sbin/thinclient-journal` | `size_mb` (the room rules), `make_image`, `trim` (earlier starts), `start` and `stop` |
| `rootfs/etc/systemd/system/thinclient-journal.service` | runs it at a normal start and in `thinclient-install.target` |
| `rootfs/etc/systemd/journald.conf.d/thinclient.conf` | `Storage=auto`, `RuntimeMaxUse=32M`, `SystemMaxUse=16M`, `SystemMaxFileSize=4M`, `SystemKeepFree=1M` |
| `customize.sh` | enables the unit; removes `/var/log/journal` from the image |

Tests: `tests/test_thinclient_journal.py`.

### Setup checklist

1. The thin client carries an update with P296.
2. After two restarts, `journalctl -D /var/log/journal --list-boots` over SSH lists more than one start;
   `journalctl -u thinclient-journal` says "the log is kept on TC_DATA".

### 15.2 The start menu (P296)

**Replaced in part (P330, 20 December 2026):** systemd-boot's one line on the PC's own disk and on a stick, and
GRUB's on a stick, are gone; see section 18.12.7. The menu's lines below are unchanged.

Owner, 18 December 2026: "agreed, add it to next update" and "agreed, add both to next update", with the texts agreed
the same day (below, exact). It replaces the menus of section 11 (P265, P266, the P274 update) and P293's line name.
Before, the menu was systemd-boot's (or GRUB's) own list, written at the stick's normal starts: a stick showed what the
PC it last started on had, the words were long, and an old PC installed on its own disk showed the stick's menu.

### Workflow

- **Every start:** no key, and what started runs (the thin client, as before).
- **Space while the PC starts:** a UEFI PC shows systemd-boot's screen with ONE line saying where the PC started from:
  **"Started from: USB stick"** or **"Started from: this PC (installed thin client)"**. Enter on it opens our menu.
  An old BIOS PC (GRUB) goes straight to our menu on Space (Shift or Esc show GRUB's screen with the same one line;
  Enter on it opens our menu too). While a new version is on trial, a second line with the same words is the way back
  to the version before.
- **Our menu** has the same heading, and only the lines that apply. Arrows and Enter choose (or a line's number):

  | How the PC started | Lines |
  |---|---|
  | From this PC's disk (an office desktop next to Windows or Linux, or a disk written with the stick's layout) | Thin client · [Windows] · Reset this thin client · Make a new stick |
  | From a USB stick, nothing installed on this PC | Thin client (from this stick) · [Windows] · Check this PC · Install the thin client on this PC · Erase this PC and install the thin client only · Make a new stick |
  | From a USB stick, the thin client installed on this PC | Thin client (from this stick) · Thin client (installed on this PC) · [Windows] · Check this PC · Update the installed thin client from this stick · Reset the installed thin client · Remove the installed thin client · [Remove Windows (keep the thin client)] · Make a new stick (no "Erase this PC …" here: section 18.1) |

  [Windows] names what was found, "Windows" or "Linux", one line for each (two of a kind keep the names of section 11:
  "Windows 10", "Linux (Ubuntu 24.04 LTS)"), and shows only when there is one. "Remove Linux (keep the thin client)"
  when it is Linux. "Update the installed thin client from this stick" shows only when the stick's version is newer
  and the installed thin client can finish it (owner, 19 December 2026; see Logic): an install from before this update
  never shows the line.
  On an old BIOS PC "Install the thin client on this PC" shows only when a disk is blank. "Erase this PC and install
  the thin client only" (owner, 18 December 2026: back on the stick's menus) shows when a PC disk has something on it
  and no thin client is installed (section 18.1), never on a blank PC (the install takes the whole disk there) and never on a start from the PC's own disk; on an old
  BIOS PC with a used disk it is the way in. Started from the PC's disk
  with a thin-client stick plugged in when the menu opens, a line under the heading says: **"A thin-client stick is
  plugged in. To start from it, restart and choose the USB stick in the PC's start-up menu (usually F12)."**
- **What each line does:**
  - "Thin client" and "Thin client (from this stick)": the thin client starts in this same start.
  - "Thin client (installed on this PC)", "Windows", "Linux": the PC restarts and starts that system once (UEFI: the
    firmware's own boot entry for it, BootNext; an old BIOS PC: the stick's GRUB starts the PC's own disk once). When
    that cannot be set up: **"This could not be started. Nothing was changed. Press Enter to go back."**
  - Check this PC, Install, Reset, Remove, Make a new stick: their screens as before (sections 11 and 14, P226, P235),
    in this same start. "Reset the installed thin client" uses the reset screens, titled so; it resets the thin client
    installed on the PC, not the stick. "Erase this PC and install the thin client only" runs the erase-install
    screens (P233) unchanged, with their two ERASE confirmations, on UEFI and BIOS PCs. An old BIOS PC's install on a
    blank disk uses the same screens, titled "Install the thin client on this PC".
  - "Update the installed thin client from this stick": **"Updating the installed thin client from this stick… Don't
    remove the stick."**, then **"Done. The new version starts at the next restart. Press Enter to restart."** or **"The
    update did not work. The installed thin client was not changed. Press Enter to go back."** The PC restarts twice
    (the second time by itself, after the installed thin client has sealed its vault for the new version), which the
    owner accepted, with no extra text. No new approval: the installed thin client keeps its company and Wi-Fi.

### Logic

- **One line on systemd-boot's screen** (owner, 18 December 2026): systemd-boot cannot start a program on Space (only
  1 to 9 and an entry's own key do that), so Space shows its screen and Enter on the one line starts the thin client;
  systemd-boot notes that its menu was shown (`LoaderTimeMenuUSec`) and `thinclient-menu-generator` then starts
  `thinclient-install.target` instead of the kiosk, with the mark `/run/thinclient-menu`. GRUB passes `tc_menu=1`
  instead. A desktop whose admin set a wait (`boot_menu.seconds`) shows the screen at every start: its line carries
  `tc_wait=`, and a screen that was up for the whole wait (it timed out, nobody chose) opens no menu. Since 20 December
  2026 (section 18.8) a line with `tc_wait=` never opens our menu, Enter on it included; on GRUB, only the hidden
  screen sets `tc_menu=1`.
- **Known limit, virtual machines** (found on the virtual PC, 19 December 2026): systemd-boot reads no clock under a
  hypervisor (it does not trust a virtualised TSC), so it sets none of its `LoaderTime*` variables and Space then Enter
  cannot be told from no key there: the thin client starts. Real PCs are not affected. A virtual PC that tests the menu
  hides the hypervisor flag from its firmware (QEMU: `-cpu host,hypervisor=off`). The generator writes one line per
  start to the log saying what it decided and why ("the start menu opens", "systemd-boot set no times ...").
- **The same one line from the installer's first start** (the Windows 11 virtual PC, 19 December 2026, showed
  "Windows" as a second line until the thin client had started once): a new desktop bundle carries no Windows line
  for the EFI partition (`efi/esp-entries/` is empty), and the installers' upgrade lines keep the bundle's words (no
  "(new version)", no "(GRUB)"). The running thin client then writes the EFI partition's lines as before: none, or
  Windows' own line when the admin chose "start Windows by default".
- **"Start Windows by default"** (`boot_menu.default` "other"): the PC starts Windows when no key is pressed. systemd-boot
  needs Windows' own line to do that, so on such a PC Space shows two lines, "Started from: this PC (installed thin
  client)" and "Windows", with "Windows" highlighted (it is the default). Enter on "Windows" starts Windows; Enter on the
  first line opens our menu, as on every PC. Both texts are the agreed ones; the second line is the admin's choice.
- **A PC's own disk shows its own heading from its first start:** "Erase this PC and install the thin client only"
  (and "Make a new stick" onto a fixed disk) writes the disk's boot screen as "Started from: this PC (installed thin
  client)" and GRUB's `tc_case=disk` when it writes the disk (`thinclient-make-stick`'s `efi_files`, `fresh_state`,
  `target_case`). Before, the running system rewrote them only at its first good start, so the first start showed the
  stick's heading.
- **Nothing of the thin client runs while the menu shows:** no kiosk, no network, no vault, no private network (they
  are wanted by `graphical.target`; the timers and services that could start anyway have
  `ConditionPathExists=!/run/thinclient-menu`). "Thin client" removes the mark and starts `graphical.target`.
- **The menu looks at the PC when it opens** (read-only): where it started from (`tc_route=desktop`, or the running
  disk is not removable), the other systems (`tcothers`, as section 11), a thin client installed on one of the PC's own
  disks (a `TC_DATA` partition: an office desktop's, or the stick's layout), its version (its boot state), a
  plugged-in thin-client stick, a blank disk.
- **The tools run in the same start**, through `thinclient-install` with the tool's mode on a command line of their own
  (`THINCLIENT_CMDLINE`, the start's own words with `tc_mode=` added and `tc_menu`, `tc_wait` dropped), so they show
  the screens they showed from the old lines and restart the PC at their end, as before.
- **The update from a stick** writes the stick's running version (the kernel, start-up image, system image, signed
  list, boot files; on a stick-layout disk also the install bundle) into the installed thin client's idle slot, each
  file read back, then runs the image check (`tc-verify-slot`: verified, or unverified without a signed list), and
  only then leaves `update-staged.json` on its `TC_DATA`. Refused when the installed thin client is trying a version
  already (one trial at a time) or the stick is not newer. A stick cannot seal the PC's vault for the new version (only
  the PC's own start opens it), so the installed thin client's next start does it (`thinclient-stick staged`): the slot
  checked again, made the trial, the vault sealed, and a restart into it. Anything that does not fit leaves it on the
  version it runs, and the log says why. The menu then asks the firmware (or GRUB) to start the installed thin client
  at the next start, so the stick may stay in.
- **The update line only where the installed thin client can finish it** (owner, 19 December 2026). A version from
  before this update has no `thinclient-stick-staged.service`: the stick would write the version and the mark, and
  that PC would never take it. So every version from this one on notes in its boot state, at each good start,
  `staged_ok=1` (`thinclient-stick good`, `staged_note`: only while the unit is in the system, written only when it
  changes; the boot state is `grubenv`, on `TC_DATA` of a desktop and on `TC_EFI` of a stick-layout disk). The menu
  already reads that boot state through a read-only mount for the installed version; it reads the note there too
  (`can_finish`): nothing is mounted read-write and the vault is not opened. No note (an older install, or one that
  has not had a good start on this version yet): no update line, and `update_installed` refuses as well. Before: the
  line showed whenever the stick was newer. The rules that stay: the stick is newer, and no trial is running.
- **The desktop's GRUB menu** (a desktop that still starts GRUB: one that has not moved to systemd-boot, or cannot)
  matches: its thin client line reads "Started from: this PC (installed thin client)" and is a submenu on Space;
  started by the wait it starts the thin client, opened by a key it starts it with `tc_menu=1` (our menu). Its
  "Make a new stick" and "Reset this thin client" lines are gone (our menu has them); the other systems' lines stay,
  because the admin's `boot_menu.default` "other" needs them.
- **On an old BIOS PC, a menu opened by a key stays until a line is chosen** (P296 follow-up; owner, 19 December 2026:
  "go, add both fixes to this update", after an old BIOS PC with the thin client on its own disk "showed the menu for
  a split second and booted normally"). GRUB 2.12 ends the hidden wait on Shift, Esc or F4 and shows the menu with no
  countdown (`normal/menu.c` unsets `timeout`). But the BIOS loader's own first file (`core.img`'s early config, in
  `build_stick.sh`) read the menu with `configfile`, so that menu was a menu inside a menu: Esc on it ("ESC to return
  previous menu") left it, GRUB's normal mode then read the menu once more, hidden, and the thin client started a
  second later. Shown on a virtual BIOS PC (SeaBIOS) the same day, with the PC's old menu and with this menu, from a
  stick and from a disk. Now the early config only finds `TC_EFI` and sets `prefix`; normal mode reads the menu once,
  as GRUB's top menu, where Esc does nothing. Same texts; no new screen. The new `core.img` reaches a PC with the boot
  files: it is written into the BIOS boot partition when the boot files become current (P221's hook), so the first
  start that tries them still runs the old `core.img`.
- **The boot files follow the good mark at once** (same go). A new version's boot files (the menu among them) are
  written in its first good start and used from the start after (P222). They were written only by
  `thinclient-stick-boot.timer`, seven minutes into that start: on the old BIOS PC above, Shift was pressed in the
  first start of the new version, when only the old menu was there, and the new one was written seven minutes into
  that start (its log, 19 December 2026); a restart within those seven minutes keeps the old menu one start more. Now `thinclient-stick-good.service` starts `thinclient-stick-boot.service` as soon as the start is
  marked good (about 90 seconds in, or when desk 1 is ready on a host); the timer stays as a second try. The rule of
  P222 is unchanged: no boot files from a start that was not marked good, and new ones are tried before they count.
- **Replaced:** section 11's tables (P265, P266, the P274 update) and the line names "Install on this PC (keep
  Windows)", "Check PC compatibility to install Thin Client
  alongside your OS", "Remove the thin client from this PC", "Remove Windows from this PC", "This PC's own system"
  and "Thin Client" as the boot line's name.

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/sbin/thinclient-menu` | the menu: `facts` (what the PC has), `lines` (the agreed lines for it), `notice`, `choose` (arrows and Enter), `start_thin_client`, `run_tool` (`tool_cmdline`), `start_once` (`firmware_entry`, `start_once_bios`), `update_installed` (`write_slot`, `write_mark`), `do_update`; every text a constant at the top |
| `rootfs/usr/lib/systemd/system-generators/thinclient-menu-generator` | opens the menu in the same start (`LoaderTimeMenuUSec`, `tc_menu=1`, `tc_wait=`) |
| `rootfs/usr/local/lib/thinclient/tcsdboot.py` | `stick_entries`, `desktop_entries`: the one line (`HEADING_STICK`, `HEADING_DISK`) and the trial's way back; no tool lines |
| `templates/stick-grub.cfg` | GRUB: the one line (`$tctitle`), Space straight to our menu (`tc_menu=1`), `tc_once=own` |
| `build_stick.sh` (`early.cfg`), `rootfs/etc/systemd/system/thinclient-stick-good.service` | The BIOS loader reads the menu once, as the top menu, so a menu opened by a key stays; the boot files are written as soon as a start is marked good (`ExecStartPost`); tests `tests/test_thinclient_menu.py` (`test_on_an_old_bios_pc_a_menu_opened_by_a_key_stays_until_a_line_is_picked`), `tests/test_thinclient_boot_files.py` (`test_the_bios_loader_reads_the_menu_once`, `test_the_boot_files_follow_the_good_mark_at_once`) |
| `templates/desktop-grub.cfg` | a desktop's GRUB: hidden (wait 0), the one line (`$tcstarted`) as a submenu on Space, the other systems after it; shown for a wait (P330), "Thin client (v1.N)", the other systems, "Reset this thin client", "Make a new stick" (section 18.12.7) |
| `rootfs/usr/local/sbin/thinclient-install` | hands over to the menu when the mark is there and no `tc_mode`; `thinclient-install.service` starts on the mark too |
| `rootfs/usr/local/sbin/thinclient-stick` (`staged`), `thinclient-stick-staged.service` | the installed thin client takes a version written from a stick |
| `rootfs/usr/local/sbin/thinclient-stick` (`staged_note`, `STAGED_OK`, in `good`), `thinclient-menu` (`can_finish`, in `lines` and `update_installed`) | the boot state's `staged_ok=1`: the update line only where the installed thin client can finish it |
| `rootfs/usr/local/sbin/thinclient-reset`, `thinclient-erase-install` | their screen title from the menu (`THINCLIENT_SCREEN_TITLE`, only the agreed titles) |

Tests: `tests/test_thinclient_menu.py` (the lines, the texts, the tools, the one-time starts, the update, `staged`,
the generator, the GRUB menu); `tests/test_thinclient_sdboot.py`, `tests/test_thinclient_start_menu.py`,
`tests/test_thinclient_install.py` (the one line).

### Setup checklist

1. The thin client and the stick carry an update with P296 (a stick older than that shows its old menu).
2. On a UEFI PC: hold Space while the stick starts; the screen shows "Started from: USB stick" only. Enter: our menu
   with the lines of the table for this PC. "Thin client (from this stick)" starts the kiosk in that start.
3. On an office desktop: the same with "Started from: this PC (installed thin client)"; with a stick plugged in, the
   F12 line shows under the heading.
4. SOPs: [Thin-client image](../sop/thin-client-image.md) (Make a new stick, a PC that has the thin client),
   [Checking a PC](../sop/thin-client-check-pc.md), [Enrolment](../sop/thin-client-enrolment.md) (Reset),
   [Removing another system](../sop/thin-client-remove-other-system.md),
   [Turning an old PC into a thin client](../sop/thin-client-erase-and-install.md) (changed: see its note).

## 16. Fast builds and tests sized to the change (P303)

Owner, 19 December 2026 ("go, all six as recommended", then "go" to build it): a small thin-client change should go
from code to "ready to publish" in about 30 minutes instead of half a day. This section covers the first part of the
work (harness fixes, the cached Debian base, tests sized to the change); building once and releasing exactly the
tested files is the second part (its own pull request).

### Workflow

- **The builder** (whoever builds the image, on the build VM) runs
  `build_in_container.sh --profile P --out O --cache /srv/tc-cache` as before, with the cache folder. The first
  build of a Debian snapshot and package list makes the base and keeps it; every later build with the same key copies
  it, lays our files over the copy and packs it. Nothing else changes for the builder.
- **The tester** picks the test tier from the files the change touches (`testing/tiers.py --base main --head
  BRANCH`), builds once (`testing/tc-round.sh build REF`: the release files, then the test stick from a copy with the
  test add-on, section 17), then runs the quick check (about 10 minutes) or the full round on the test folder; the
  testing README has the commands.
- **Every night** (once the owner agrees the schedule; ready but not switched on): a full round on a base made again
  from scratch, so the cached base and the small-change tests are checked against the whole set at least daily.
- **Releasing** a small change on a quick check alone is allowed only when a full round passed on the same base within
  the last 7 days (owner's decision 5); otherwise the full round runs first.

### Logic

- **Two stages** (owner's decision, 19 December 2026; replaces the single customize step of P166):
  - *Stage 1, the base* (`customize-base.sh`, run in mmdebstrap's customize hook): only work whose result depends on
    the packages alone: QEMU's optional parts removed, the dropped kernel module folders (with the dependency check)
    and `depmod`, the Wi-Fi firmware, the xwayland and QEMU checks, Chromium's languages, apt's lists and caches,
    Debian's SSH host keys, the pinned Tailscale download, and our own builds of Debian packages (`OWN_DEBS` in
    `thinclient.py`, since 24 December 2026 tpm2-tss 4.1.7 from `packages/tpm2-tss/`): each .deb is checked against its
    pinned SHA-256 and replaces the installed package of the same name, and the build stops when any installed package
    of that source has another version. It reads only `base.env` (the keyed values) and the .debs `build.sh` copies
    beside it; our files are hidden behind an empty folder while it runs, and its environment holds nothing else.
  - *Stage 2, ours* (`customize.sh`, at every build on a copy of the base): our files, modes, users, services, the
    keyrings, time zone and hosts, the start-up image (initrd), the package list, the clean-up. It may not change what
    is installed: afterwards `/var/lib/dpkg/status` and the kernel modules must be the base's, or the build stops
    ("stage 2 changed packages; move that step to the base").
- **The start-up image is made again at every build** (it carries our image check, live-boot steps and the update
  keyring). The test tool's old "overlay" mode, which laid changed files into an earlier build and kept its old
  initrd, is removed: a cached build takes minutes, so there is no reason to patch an image.
- **The base's key** is the SHA-256 of one document holding: suite and sources (the snapshot is in the URLs), the
  package list in its order, mmdebstrap's options, the builder image's digest and its tools mirror, the content of
  `customize-base.sh`, the dropped module folders, the Wi-Fi firmware switch, the language, the Tailscale URL and
  SHA-256, our own .debs' SHA-256s and versions, and a format number. Anything else cannot reach stage 1. The base's own time (`SOURCE_DATE_EPOCH`) is the
  snapshot's, so the same snapshot gives the same base whatever the commit.
- **Trust:** each base has a record (`base.json`: the key document, a manifest hash over every path with its type,
  mode, owner, size, link target, content SHA-256 and extended attributes, no times). Before every use the base is
  checked against it; a mismatch marks it bad and stops the build (it is never repaired in place). The cache is
  root-only (700). A base is made again from scratch when it is older than 7 days, for every full round
  (`--rebuild-base`), and when its key changes; a rebuild with the same key reports whether the manifest came out the
  same.
- **Disk** (owner's decision 3): at most 6 GB under `/srv/tc-cache`, two bases kept (the one in use and the
  newest other one); the build removes older, unfinished and bad ones itself (`tcbase.py prune`).
- **What a build records:** `build-info.json` names the base's key, its manifest hash and whether it was cached or
  made; `base-key.json` holds the key document. Anyone can make the base again from the repository and the snapshot
  and compare the manifest hash.
- **The stick step:** its tools (gdisk, mtools, the signed shim and systemd-boot, GRUB's BIOS files, xz) are installed
  once into a local tools image named by its inputs (`tctools.sh`), not downloaded at every run; the same for the
  build container's tools. `--bundle-only` writes only `install.tar` and `boot.tar` (what a release needs before its
  list is signed). Partitions are copied in sparsely, so the empty slot B is a hole, not 2.5 GB of zeros; the image's
  bytes and checksum are unchanged. A test stick is used raw (`--no-xz`); a release stick keeps its `.xz`.
- **Tests sized to the change** (owner's decision 4): the tier table (`testing/tiers.json`) maps the files a change
  touches to the cases it needs; a file that matches no row takes the full round, as does a change of more than 10
  files or more than 3 rows. A unit test fails when a file under `integrations/thinclient/` matches no row.

### Measured (build VM, 19 December 2026, same commit, profile and Debian snapshot)

| Build | Time | What it did |
|:--|:--|:--|
| Before P303 (main, from scratch) | 999 s (16.7 min) | mmdebstrap and the one customize step 757 s, squashfs the rest |
| P303, base made from scratch | 1110 s (18.5 min) | base 15 min (downloads from the snapshot vary, 8 to 19 minutes on 19 December), assemble and pack; plus about 100 s once to make the local tools image |
| P303, base cached | **270 s (4.5 min)** | base check 11 s (24,344 paths), copy, stage 2 with the start-up image, squashfs |
| The test tool's build of this branch (cached base, through `testing/tc-round.sh build`) | 244 s (4 min) | including its wait for the build lock |
| Install bundle and boot set (`--bundle-only`) | about 2 min | including making the stick tools image the first time; before: a whole unsigned stick, 10 minutes |
| Quick check (Q1 to Q3, two virtual PCs at a time) | 279 s to 491 s (4.7 to 8.2 min) | on a TEST build of 19 December; the longer run on a busy build VM |

**The image from the cache is the image from scratch** (same commit, profile, version and `SOURCE_DATE_EPOCH`):
the squashfs files are byte for byte the same, and so are the kernel, the start-up image (`initrd.img`) and the
package list. Against the build before P303 (same profile and snapshot), the kernel, the start-up image, the package
list and every path, mode, owner and size are the same; the contents differ in two places only, both explained:
`/etc/shadow` (and `shadow-`): the "last changed" day of the 24 users Debian's packages make is the snapshot's day
in the base, the build's day before (no password or other field differs); and `ssl-cert`'s self-made certificate and
key, which are made new at every package install (they differed between any two builds before too). Checked with
`tcbase.py compare` over the unpacked squashfs and start-up images.

### Code

| Where | What |
|:--|:--|
| `build.sh` | base (key, check or make, prune), assemble (copy, stage 2 with `/proc`, `/sys`, `/dev`, the package check), pack; `--cache`, `--rebuild-base` |
| `customize-base.sh`, `customize.sh` | stage 1 and stage 2 |
| `tcbase.py` | `key`, `mmopts` (mmdebstrap's options, one place), `record`, `verify` (exit 3: not its record, marked bad; 4: older than 7 days), `same-packages` (exit 5: stage 2 changed packages), `prune` (`KEEP_BASES` 2, `BUDGET_GB` 6), `manifest`, `compare` |
| `tctools.sh` | the local tools images for the build and stick containers |
| `build_in_container.sh` | `--cache DIR` (mounted at `/cache`), `--rebuild-base`, the builder tools image |
| `stick_in_container.sh`, `build_stick.sh` | the stick tools image, `--bundle-only`, `--no-xz` (test sticks), sparse partitions |
| `testing/` | the test tool, the tier table, the quick check and the nightly runner (its README); since 20 December 2026 its `build` builds once and tests through the add-on (section 17) |

These are build-time constants, not settings: they follow the owner's decisions above. Tests:
`tests/test_thinclient_base.py`, and the testing tests listed in the testing README.

### Setup checklist

1. On the build VM, a root-only cache folder (here `/srv/tc-cache` as the example; the build VM's own folder is in the private records): `sudo mkdir -p /srv/tc-cache && sudo chmod 700 /srv/tc-cache` (the build makes it too).
2. Build with `--cache /srv/tc-cache`; the first build prints "base: made", later ones "base: cached, checked".
3. Set up the test tool's configuration as in `integrations/thinclient/testing/README.md`.
4. The nightly full round: install its timer as the testing README says; it stays off until the owner agrees the
   schedule.

### The full round keeps its promise (P306, step 1)

Owner, 20 December 2026 ("go, all three"): the build kept its promise (6 minutes) but the full round took 2 h 7 min
against about 50. The harness now runs the round on two runners, never skips silently, waits less in four cases, and
says at the end whether the round kept its promise.

**Workflow**

- **The tester** runs `testing/tc-round.sh full VERSION_DIR` as before. The cases go to `TC_RUNNERS` runners (default
  2), each with its own work folder, tools container and disks; the log names each runner's cases and its estimate.
- **At the end** the round prints its own counts, the cases that failed or were not run by name, and its time against
  `TC_TARGET_MIN` (default 50). Within the target with no FAIL and nothing not run it prints
  `Target met: P306 step 3 is due (working-agreements rule).`; the tester then raises step 3 with the owner.
- **A setting that is missing** makes its case FAIL, naming the setting. When the owner agrees a case is not run on
  this machine, its name goes in `TC_OPT_OUT` and the agreement in the private records.
- **Before deleting a folder** on the build machine, the operator runs `testing/tc-delete-check FOLDER`; it lists what
  still depends on the folder and deletes nothing.

**Logic**

- **No silent skips** (owner, 20 December 2026; replaces "a case without its setting is not run" of P303): three
  groups were "not run" for want of a setting and looked like passes in the totals. "Not run" now means only that a
  resource was not there in time (KVM, memory, disk, a place, the Windows PC), or an opt-out by name.
- **Parallel by default:** the units (the full round's groups, or the names given to `run`) are split over the
  runners by recorded time, longest first, each to the runner with the least so far. A group stays on one runner. The
  disk guard stays: a case waits for the disk to fall under its limit (another runner's disks go when its case ends),
  then is "not run".
- **Less waiting, the same checks:** a wait ends when a final state rules out what it waits for (no Linux start began;
  the firmware found nothing more to start; make-stick's "no stick found" or "could not be made"); the third-level
  try in `desk-windows` comes before the long wait for desks that cannot start in a virtual PC; a fixed sleep became
  the console line it stood for; a menu line is picked by its number and its screen checked. The testing README has
  the table, case by case.
- **The build lock is for builds only** (20 December 2026, after two rounds at once waited on each other there): the
  Windows case holds the one Windows PC's own lock; the desk cases and the multi-desk PC take a virtual-PC place with
  their memory (the memory holder grows the memory when it is short); the desk chroot works in the run's own folder.
- **The target line** counts an opt-out as not run: a round that left cases out has not shown the whole set.

**Code and settings**

| Where | What |
|:--|:--|
| `testing/tccases.py` | `Run.run_units` (runners), `split_units`, `recorded_secs`/`save_secs` (`TC_WORK/case-times.json`), `NEEDS` and `Run.missing` (FAIL naming the setting), `Run.opted_out`, `Run.wait_for_disk`, `round_verdict` and `summary_lines`, `started_then`, `third_level`, `EXTERNAL_LOCKS` |
| `testing/tcpc.py` | `PC.wait_screen_any`; a missing older version from the disk step is `tclib.Missing` |
| `testing/tclib.py` | `Missing`; the new settings' defaults |
| `testing/tc-delete-check` | what still depends on a folder (processes and mounts, git alternates, settings, scripts and links, the harness's records) |

| Setting | Default | Range and who sets it |
|:--|:--|:--|
| `TC_RUNNERS` | 2 | 1 and up; the tester, by the machine's processors and memory |
| `TC_TARGET_MIN` | 50 | the round's promise in minutes; changed only with the owner |
| `TC_DISK_WAIT` | 1800 | seconds; 0 = no wait |
| `TC_OPT_OUT` | empty | case or group names; only with the owner's agreement, recorded privately |
| `TC_RESOURCE_WAIT` | 3600 | seconds the Windows case waits for the Windows PC |
| `TC_DESK_MEMORY_MB` | 4096 | the desk cases' memory (plus `TC_MEM_MARGIN_MB`) |
| `TC_DELETE_CHECK_ROOTS` | empty | the machine's working folders for `tc-delete-check` (private records) |

Tests: `tests/test_thinclient_testing.py` (no silent skips and the opt-out, the split and the runners' own folders,
the disk guard, the end-of-round lines, the outside cases' locks, `tc-delete-check`).

**Setup checklist**

1. In the machine's settings: `TC_RUNNERS`, `TC_PLACES` at least as many, and the private case settings; any case
   the owner agreed to leave out in `TC_OPT_OUT`.
2. `TC_DELETE_CHECK_ROOTS`: the machine's working folders.
3. Not yet measured: a full round with these changes on the build machine (step 2 of P306).

## 17. Build once: the release is the files that were tested (P303)

Owner, 19 December 2026 ("go, all six as recommended", decisions 1 and 2 of the fast-builds design; built on the
owner's go the same evening). Before, each release was built twice: a TEST image (the throwaway test key, the test
shell laid into the system image, the software renderer) that the round tested, and then the production image,
built again from scratch, which nobody had started before it was signed. Now there is one build.

### Workflow

1. **Build once** (release operator, on the build VM): the pull request head is built with the **production
   profile** (its public update keys, no software renderer). The six release files (`vmlinuz`, `initrd.img`,
   `filesystem.squashfs`, `filesystem.squashfs.chunks`, `install.tar`, `boot.tar`) are written once, and their
   SHA-256 are recorded as **the tested set** (`release_scan.py sums`). The cleanliness scan runs on them at once.
   The version is named after the tested commit (decision 1), for example `20261220-3008c8b`.
2. **Test stick** (release operator): from a copy of the six files, a list signed with the throwaway test key and a
   test stick (`stick_in_container.sh --signed-list ... --no-xz`), then the **test add-on** laid on it:
   `test_addon.py build --test-keyring <test public key> --out tc-test-addon.img` and
   `test_addon.py apply stick.img --addon tc-test-addon.img`. The release folder itself is never written by a test;
   it is compared with the tested set afterwards. The test harness's `tc-round.sh build REF` does steps 1 and 2 in
   one go (release folder `TC_OUT/VERSION`, test folder `TC_WORK/test/VERSION`).
3. **The round** runs on the test stick (the harness's test folder). Before **every** power-on of a virtual PC the
   harness lays the add-on on again (`testing/tcpc.py`, through `test_addon.py apply`) on each of its disks that holds
   thin-client boot lines: the stick, the PC's own disk after an install, erase or update, a second stick (the thin
   client rewrites its boot lines: an update, a new boot set, the PC's own menu). Disks without such lines are left
   alone. The case `addon-off` starts the same stick with the add-on taken off: the test-signed list must be refused,
   the stick must stop, and no test shell may start. Each run ends with `release-unchanged`: the release folder is
   compared with the tested set.
4. **Merge** (owner). The release then checks that main's thin-client and headscale folders equal the tested head,
   compares the six files with the tested set again and scans them again.
5. **Stage** (VPS): the six files are compared with the tested set (any difference stops the release), the
   cleanliness scan runs before signing, `latest.json` is signed, and the files are compared once more.
6. **Release check** (build VM, after signing; about 5 minutes): the signed list is checked with the production
   public keys only (the test key must not verify it); the six files are served from the build VM on 127.0.0.1 and
   each is fetched against the list; the **release stick** is made from a copy with the signed list and started in a
   virtual PC (UEFI, Secure Boot, TPM) **without the add-on**: the console must say "verified <version>" and no test
   shell may start. That stick is the one published.
7. **Publish** on the owner's word, as before.

### Logic

- **One build, one set of bytes** (decision 1): what the round tested is what is signed. The squashfs is not
  byte-identical across rebuilds, so a second build could never be "the tested image".
- **Test parts only in the add-on** (decision 2): a second start-up image, `tc-test-addon.img`, that only a test
  stick's boot lines load next to the release start-up image: on systemd-boot's lines as the **first** initrd line,
  before `initrd.img` (23 December 2026), on GRUB's after it. Linux unpacks both into one start-up file system. First
  on systemd-boot's lines because systemd-boot pads every initrd but the last to 4 bytes when it joins them, while the
  vault seal's prediction of PCR 9 (`thinclient-stick` `seal_starts()`) joins them without padding; the add-on is
  padded to 512 bytes, so with it first the prediction holds whatever the size of `initrd.img` (20261222-b91c841's is
  2 bytes over a multiple of 4, and its TPM delta check failed with the add-on last). The add-on brings no file the
  release start-up image has (only the folders `etc`, `etc/thinclient` and `scripts`, with the same mode), so the
  order loses nothing. A release boot line has one initrd line and is not affected either way. It
  brings the test key's **public** part (`/etc/thinclient/update-keyring-test.gpg`, read by the start-time image
  check next to the production key) and a step that runs once the system is mounted (initramfs-tools' live-bottom
  folder, which the release start-up image does not have) and writes into the running system's **memory** only: the
  test shell on the second serial port (`singletest-shell.service`), the test key added to the running system's
  update keyring, `kiosk-test.env` with `WLR_RENDERER=pixman`, and a console line "TEST start: test add-on loaded".
  Nothing is written to a slot, the stick's system or a release file.
- **No switch in production:** the image, the stick builder and the update carry nothing that loads an add-on (a test
  fails if they name it). A second **system** layer is not possible: the image check refuses any layer its signed
  list does not name (exit 6); that check is unchanged.
- **The cleanliness scan stops a release** when: the release folder holds anything but the six files; the system
  image holds the test shell or any path the add-on brings; `kiosk-test.env` is not empty; any
  `update-keyring*.gpg` in the system image or the start-up image holds other keys than exactly the production keys
  (printed as "production keys: same" or "DIFFERENT", never a key); `install.tar` or `boot.tar` holds an add-on file.
- **Stage stops a release** when the six files' SHA-256 differ from the tested set, when the set does not name exactly
  the six files, or when the signed list does not name exactly the tested set.
- **A test stick is a test tool, not a protection boundary:** whoever can write a stick's EFI partition can already
  change its start-up image; Secure Boot checks the kernel, the image check the system, and the TPM seal keeps a
  changed stick out of our network. Test sticks are made only in the build VM's throwaway folders and never handed
  out; the add-on and the test key's private part stay on the build VM.
- **The office desktop through GRUB** (the harness's `desktop-grub` disks: TC_DATA and `\EFI\debian\grub.cfg`):
  the harness puts the add-on on TC_DATA (`tc-test-addon.img`, next to the slots) and adds it to the slot lines'
  `initrd` command before every power-on (owner's go, 20 December 2026). **The thin client next to Windows through
  systemd-boot** (TC_DATA as its extra boot partition, XBOOTLDR: our entries and the slots are there): the harness
  lays the add-on on TC_DATA itself (`EFI/thinclient/test/tc-test-addon.img`, the entry's own partition) and adds it
  to our entries there, with `test_addon.py`'s own entry edit; the case `desk-windows` installs next to Windows and
  starts from it (`test_addon.py apply` itself still covers only a stick's layout, TC_EFI). A change that must behave differently with the production key than with the test key is covered by the release
  check, not by the round.
- **Replaces:** the TEST image built with the test profile and the test shell laid into its squashfs (the round's
  "test addition", 15 to 19 December 2026), and the second, production build after the round
  (`build-prod-<date>.sh build`).

### Code

| What | Where |
|---|---|
| the add-on (build, lay on, take off, status) | `integrations/thinclient/test_addon.py` (`build_addon`, `step_text`, `apply`, `remove`, `status`, `ADDON_PATHS`) |
| the harness: build once, the test folder, `addon` by hand | `integrations/thinclient/testing/tc-round.sh` (`build`, `addon`) |
| the add-on before every power-on; qcow2 through a FUSE export; the GRUB office desktop | `integrations/thinclient/testing/tcpc.py` (`inner_addon`, `addon_disk`, `raw_view`, `desktop_with_addon`) |
| the release-state case and the end-of-run comparison | `integrations/thinclient/testing/tccases.py` (`addon_off`, `Run.release_unchanged`) |
| the tested set, the comparison, the scan | `integrations/thinclient/release_scan.py` (`sums`, `compare`, `scan`, `verify_record`); exit 1 on a finding, 2 when it cannot run |
| a test stick without xz | `build_stick.sh --no-xz`, `stick_in_container.sh --no-xz` (never with a release stick) |
| the image check that refuses extra layers | `rootfs/usr/local/lib/thinclient/tc-verify-slot` (exit 6), unchanged |
| tests | `tests/test_thinclient_build_once.py`; the harness's wiring in `tests/test_thinclient_testing.py` |

Refusal lines of the scan and the comparison: "not a release file: NAME", "NAME: SHA-256 differs from the tested
set (not the tested file)", "the tested set names [...], not the six release files", "system image: PATH (a test
part)", "system image: etc/thinclient/kiosk-test.env is not empty (a test setting)", "... does not hold exactly the
production keys", "start-up image: PATH (a test part)", "install.tar: NAME (a test part)". No settings: nothing here
is an operational choice.

### Setup checklist

- [ ] The production profile on the build VM (root-only): public update keys only, `boot.software_render` off.
- [ ] The throwaway test key on the build VM (root-only); its public part exported for the add-on.
- [ ] The release script built from the private template (build, teststick, release, releasecheck on the build VM;
      prepare and stage on the VPS), and the SOP [Building and rolling out the thin-client image](../sop/thin-client-image.md).
- [ ] The VPS has squashfs-tools and zstd for the scan at stage, or the build VM's scan record is sent with the six
      files (stage then checks that the record names exactly the tested set).

Written with AI assistance (Claude Code).

## 18. The next thin-client update after 20261219-635a278 (owner, 20 December 2026)

Points the owner added to the next thin-client update on 20 December 2026, each with the owner's words. Their
texts were agreed by the owner on 20 December 2026 and are listed in section 18.9.

### 18.1 The stick's menu with a thin client installed has no "Erase this PC and install the thin client only"

- **Workflow:** started from a stick on a PC with the thin client installed, the menu ends "… · Remove the installed
  thin client · [Remove Windows (keep the thin client)] · Make a new stick". With nothing installed the line stays
  (section 15.2's table).
- **Logic:** owner, 20 December 2026 ("2nd and 3rd from last both are same", then "just remove 2nd lane from
  bottom"): with a thin client installed next to Windows, "Remove Windows (keep the thin client)" and "Erase this PC
  and install the thin client only" both end with only the thin client. Replaces the 18 December line list for that
  case only. A PC that must be wiped and installed fresh is first cleared with "Remove the installed thin client".
- **Code:** `thinclient-menu` `lines`; tests `tests/test_thinclient_menu.py`
  (`test_a_stick_on_a_pc_with_the_thin_client_installed`), `tests/test_thinclient_erase.py` (`Wiring`).

### 18.2 The start menu is drawn in the middle of the screen

- **Workflow:** our start menu (section 15.2) and its short screens (updating, done, could not be started) show in the
  middle of the text screen, as the loader's own menu did before P296. Same texts.
- **Logic:** owner, 20 December 2026 ("stick boot menu is kept at top left corner. why did you move it from middle to
  corner?", then "yes, add it to next update"). Since P296 the menu is our own program on the text screen, which
  wrote from the top left; nobody had raised it. The whole block has one top and one left margin, so its lines stay
  aligned; a line wider than the screen starts at the left edge. The screen's size is read from the console; 80 x 25
  when it cannot be read.
- **Code:** `thinclient-menu` `screen_size`, `centred`, `draw`, `show`; tests `tests/test_thinclient_menu.py`
  (`InTheMiddle`).

### 18.3 No placeholder TLS key in the image

- **Workflow:** none for a person; the build refuses an image that has it.
- **Logic:** owner, 20 December 2026 ("go, all six as recommended", P303 finding): Debian's `ssl-cert` package makes a
  placeholder key ("snakeoil") when it is installed, so every PC of a build, and every build from the same cached base
  (up to 7 days), would share one private key. Nothing we run uses it (CUPS keeps its own, SSH and the desks' screens
  have their own keys). The package stays (other packages depend on it); its key and certificate are removed in the
  base stage, which changes the base's key (`tcbase.py key` covers the script's content), so the next build makes a
  new base. The release scan refuses an image that still has either file.
- **Code:** `customize-base.sh` (removes the two files, stops when the key is still there); `release_scan.py`
  (`SHARED_KEYS`; the line "system image: shared placeholder keys: none", the refusal "system image: PATH (a
  placeholder key shared by every PC)"); tests `tests/test_thinclient_build_once.py`
  (`test_the_ssl_cert_placeholder_key_is_refused`, `test_the_base_stage_removes_the_placeholder_key`).

### 18.4 Desks next to Windows

**Replaced (owner, 23 December 2026; removed from the image in the update after v1.14):** see section 27, "A thin client alone, or Windows with our Windows client". This part is kept as the record of what was built; its code is at the tag `archive/tc-next-to-windows-20261223`.

- **Workflow:**
  - *Setting it up on a new PC (Windows):* `install.cmd` from the stick's installer drive asks, only on a PC that can
    run desks (4 processor cores, virtualization on, 8 GB of memory as sold; `Test-CanRunDesks`) and when the disk
    has no 33 GB free: **"Desks need 33 GB on this disk. Take 33 GB from Windows (C:) for them? Type 1 for yes, 2 for
    no"** (agreed, 22 December 2026, Table 1; it replaces the 1 GB text agreed on 20 December 2026: the room now holds
    the desks' disks, 1 GB, and the disk memory, 32 GB: owner, 21 December 2026, "keep swap at 32gb"). Yes: C: gives
    33 GB more than the thin client's data needs, left free right after TC_DATA ("Shrinking C: by <n> MB", the total).
    No, or a C: that cannot give it (**"Windows (C:) cannot give 33 GB for desks: the thin client runs without
    desks."**): the setup goes on as before, and the PC runs one desk. A PC that cannot run desks is not asked and
    sees no text.
  - *A PC that has the thin client already (an upgrade from Windows):* the same question, before anything changes;
    C: gives the room at the end of the upgrade, once the new version is in place. **At the same version too** when
    the room is missing (before 22 December 2026 it said "nothing to do" and stopped): on 1 only C: shrinks, the
    system is not touched, then **"Done. Restart the PC: the desks are set up at its next start."**; on 2 "This PC
    already has version <v>: nothing to do." A failed shrink: "It did not work. Nothing was changed." and "Run
    install.cmd again, or tell IT." `-Desks Yes` or `-Desks No` answer it without asking. Not asked when the disk
    already has the room free, or when the room was given before (a PC given the 1 GB room of 20 December keeps it:
    its TC_DESKS has no room for the swap file and runs with compressed memory only).
  - *At the thin client's next start* on a PC that can run desks (section 14's conditions: 4 cores, 2 monitors
    connected, 8 GB, virtualization), it makes TC_DESKS (33 GB: 1 GB and `host.swap_gb`, `tchost.desks_part_mb`; its
    own file system) in that free space once, and the
    desks start as on a whole-disk PC, each with its own approval code.
  - *Removing the thin client* (from Windows or from the stick) deletes TC_DESKS too; from Windows, C: grows back
    over it.
- **Logic:**
  - Owner, 20 December 2026: "keep windows, add desks next to windows to next update ... add this in next build
    itself", and "shrink windows by 1 gb" (a laptop with Windows 470 GB, TC_DATA 4 GB and Recovery 2 GB has no free
    space).
  - **Never from TC_DATA.** Next to Windows the system lives on TC_DATA, which the PC itself keeps mounted
    read-write (its vault file, its boot state, its logs). A desk VM reading a file system another system writes can
    read it half-changed. So the desks get their own copy: when the first desk starts, the PC copies its running
    version's system image (from its slot folder on TC_DATA, read through its own mount) into a disk image in its
    memory, checks the copy against the version's signed list (size and SHA-256) and reads it back, and every desk
    starts from that image, read-only. The kernel and start-up image are copied beside it. A copy that does not match
    stops: the desk does not start and its monitor shows the agreed "Desk N could not start…" text.
  - **Memory:** the copy takes about 700 MiB (the system image's size); 900 MiB is taken off before the desks' memory
    is shared out (`tchost.DESK_SYSTEM_RESERVE_MB`). A whole-disk PC is unchanged (its slot partition, read-only).
  - **One copy per start, outside each desk's own mount namespace:** made by the host service itself
    (`thinclient-host run`, `Host.system_ready`) before it starts a desk's unit, under a lock, so the second desk uses
    the first one's copy. (First built as the desk unit's `ExecStartPre=+`; on the virtual PC, 20 December 2026, each
    desk then found the copy "not ready", made a new one at its next try and failed three times.) After an update the PC restarts into the new version, and the copy is
    made from it.
  - **Space for TC_DESKS from Windows' own shrink.** The thin client cannot shrink Windows from Linux safely: C: is
    NTFS and usually BitLocker-encrypted (`ntfsresize` cannot read an encrypted volume, and resizing NTFS from Linux
    under a live Windows is not safe). Windows' own `Resize-Partition`, the method the install already uses, shrinks
    it in Windows, with BitLocker on. The installer only leaves the space free: the thin client makes TC_DESKS itself
    (a Linux file system, no drive letter, so Windows does not mount it and BitLocker does not encrypt it; see P305
    for TC_DATA).
  - **Removal:** Windows' uninstaller deletes a Linux data partition only inside the room its record names
    (`desks_offset`, `desks_mb`); the stick's removal deletes the partition named TC_DESKS of the Linux type only.
- **Code:** `rootfs/usr/local/lib/thinclient/tchost.py` (`decide`, `desktop_disk`, `desktop_slot_dir`,
  `desk_system_mb`, `desk_system_commands`, `qemu_command`'s `system_cache`, `DESK_SYSTEM_*`);
  `rootfs/usr/local/sbin/thinclient-host` (`facts`, `cmd_mode`, `desk_system`, `Host.system_ready`, `cmd_desk_system`,
  `cmd_desk`);
  `rootfs/etc/systemd/system/thinclient-desk@.service` (no `ExecStartPre`; `TimeoutStartSec=300`);
  `windows/install-thinclient.ps1` (`-Desks`, `-SwapGB` (32, 0 to 64, as `host.swap_gb`), `$desksGB`, `$desksMB`,
  `$desksAskText`, `$desksNoRoomText`, `$desksDoneText`, `$deskCores` (4) and `$deskMemoryGB` (8) as
  `host.min_cpu_cores` and `host.min_memory_gb`, `$memorySoldShare` (90, as `tchost.MEMORY_SOLD_SHARE`),
  `Test-CanRunDesks`, `Ask-Desks`, `Shrink-ForDesks`, `Add-Room` (the same-version shrink)); `windows/uninstall-thinclient.ps1` (TC_DESKS by place and type);
  `linux/uninstall-thinclient.sh` (TC_DESKS by name and type). Tests `tests/test_thinclient_desks_windows.py`,
  `tests/test_thinclient_host.py`, `tests/test_thinclient_desktop.py`. The room follows TC_DESKS' size: the desks'
  disks (`tchost.DESKS_PART_MB`) and `-SwapGB` (`host.swap_gb`).
- **Setup checklist:** (1) the PC meets section 14's conditions; (2) run `install.cmd` (new setup or upgrade) in
  Windows and answer 1; (3) restart into the thin client: the log says "making TC_DESKS" and "the desks' system is
  ready in memory"; each desk shows its own approval code.

### 18.5 The Web browser's sites over secure WebSockets (P219 follow-up)

- Owner's go, 19 December 2026, brought into this update on 20 December 2026: the Web browser allows the sites' own
  hosts over `wss://` too (section 7). WhatsApp Web keeps its session over `wss://web.whatsapp.com/ws/chat`.
- **Not added:** hosts the owner has not agreed. WhatsApp Web also loads from `*.whatsapp.net` (its static files,
  media and profile pictures: `static.whatsapp.net`, `mmg.whatsapp.net`, `pps.whatsapp.net`, `media-*.cdn.whatsapp.net`)
  and `*.whatsapp.com`; a site set up with `web.whatsapp.com` alone covers `*.web.whatsapp.com` only. These are
  admin settings (the site's hosts), listed here for the administrator.

### 18.6 "Update the installed thin client from this stick" with an older installed version

- **Workflow:** the stick's menu now shows the line for every installed version older than the stick (before, only
  for one that carries the staged step, `staged_ok`). Not shown while the installed thin client is moving to
  systemd-boot (one change at a time). After the person presses Enter:
  - an installed version with the staged step: as before (section 15; one restart);
  - an older version that systemd-boot starts (for example 20261214-e36ef8f): the PC restarts into the version it
    has, once, then restarts into the new one at the restart after. The done screen says so (agreed, 20 December 2026:
    **"Done. The new version starts after the PC has restarted twice. Press Enter to restart."**);
  - an older version that GRUB starts: the new version is the next start's trial, as an update over the network.
- **Logic** (owner, 20 December 2026, "go"; replaces 19 December's "only where the installed version can finish
  it"):
  - The installed vault is sealed to the installed thin client's own start (PCRs 4, 7 and 9); the stick cannot open it
    and cannot seal it. An installed version from before the staged update cannot seal it for a version written by
    someone else. What every installed version does: at each good start it seals one token for **every** systemd-boot
    line named `tc-z*` (its `seal_starts`), and it never removes a line whose name it does not recognise (its pattern
    is lower case).
  - So the stick writes, besides the new version in the idle slot, a line of its own, `tc-z9-Stick-<slot>+3-0.conf`
    (`tc_boot=stick`; systemd-boot sorts lines by name, highest first, so it is the default), and sets systemd-boot's
    one-time start (`LoaderEntryOneShot`) to the good line, before anything else is written. The next start is the
    version the PC had; its good mark seals the vault for the new line too. The start after that is the new version:
    the vault opens, its good mark makes the slot the good one and removes the line (and, on a stick-layout disk, the
    line's kernel and start-up image copied onto TC_EFI, `EFI/thinclient/stick-<slot>/`, where an older version does
    not delete them).
  - A PC that GRUB starts seals its vault to Secure Boot only (PCR 7), which the new version does not change: grubenv's
    trial, as an update over the network writes it.
  - **A start that gives way** (the vault does not open for a new version, from the stick's line or a trial): the
    start gives way to the version before (`thinclient-stick giveup`; the stick's line is removed, so the good line is
    the default again) and leaves the marker `update-gave-way.json` beside the boot state (version, slot, when, why).
    The support report shows it (`thinclient-stick status`: "A NEW VERSION GAVE WAY: ..."); the stick's menu, on that
    PC, shows above its lines (agreed, 20 December 2026): **"The update could not start on this PC. It is still on the
    previous version; nothing was changed."** The marker goes when that version starts there later, or when the stick
    writes a new update.
  - If the line itself never starts (three starts that fail), systemd-boot's boot counting gives it up and the good
    line is the default again.
- **Code:** `rootfs/usr/local/sbin/thinclient-menu` (`update_way`, `update_installed`, `finish_way`,
  `write_stick_entry`, `stick_entry_text`, `one_shot`, `STICK_ENTRY`, `STICK_TRIES`, `STICK_FILES`, `STICK_BOOT`,
  `GAVE_WAY`, `UPDATED_TWICE`, `GAVE_WAY_TEXT`, `notice`); `rootfs/usr/local/sbin/thinclient-stick` (`trial_kind`'s
  `stick`, `stick_lines_remove`, `gave_way_note`, `gave_way_line`, `giveup`, `good`, `status`). Tests
  `tests/test_thinclient_menu.py` (`UpdateFromTheStick`), `tests/test_thinclient_seal.py`.
- **Not proven on a virtual PC yet** (the test machine's disk was above its 85 % guard): the key run is a PC installed
  with 20261214-e36ef8f and with 20261219-635a278, each updated from a stick with this code.

### 18.7 "Reset the installed thin client" with an older installed version

- **Workflow:** the stick's reset screen is unchanged up to RESET typed. Then, when the installed version does not know
  the reset mark (any version without the staged step; 20261214 does not know it), the screen shows the agreed
  "Updating the installed thin client from this stick… Don't remove the stick." while the stick writes its own
  version into the installed thin client (section 18.6), and that version does the reset at its first start. Done:
  the agreed done text, or, where the PC must restart twice (agreed, 20 December 2026): **"Done. The PC restarts now;
  the organization is removed after the PC has restarted twice, and the first-start page follows."** When it cannot be
  done, the mark is taken away again and the screen says (agreed, 20 December 2026): **"The reset could not be done
  on this PC. Nothing was changed."**
- **Logic** (owner, 20 December 2026, "go"): what the reset removes lives in the vault (the company's enrolment and
  its settings key, the private-network identity), which only the installed thin client's own start opens. So the
  stick cannot do the reset itself; the safe way is a version that knows the mark. Removed and kept as the agreed
  reset (section 15): saved Wi-Fi networks and the vault stay. **Taken for the owner's review:** the alternative, the
  stick wiping the vault, would also reset an older version, but loses saved Wi-Fi networks and the PC's own keys,
  which the agreed reset keeps.
- **Code:** `rootfs/usr/local/sbin/thinclient-reset` (`installed_takes_it`, `take_mark`, `MENU`, `UPDATING`,
  `DONE_TWICE`, `NOT_DONE`); `rootfs/usr/local/sbin/thinclient-menu` (`update_for_reset`, `start_installed_next`).
  Tests `tests/test_thinclient_enrol.py`.

### 18.8 The 5-second start screen next to another system

**Replaced in part (P330, 20 December 2026):** the list now shows on every PC's own disk, with or without another
system, and holds "Reset this thin client" and "Make a new stick"; see section 18.12.7.

- **Workflow:** a PC with the thin client next to Windows or Linux shows systemd-boot's screen for 5 seconds at every
  start: **"Thin client"** (first, highlighted, the default) and one line for each other system found, **"Windows"** or
  **"Linux"** (named as on the stick's menu). Nobody touches it: the thin client starts. Down and Enter on "Windows":
  Windows starts (its own line, `tc-ow-windows`, which starts Windows Boot Manager). Any key stops the countdown
  (systemd-boot's own behaviour). A PC with the thin client only shows no screen (nothing to choose); Space still
  shows the hidden screen and opens our start menu (P296). The admin's `boot_menu.seconds` wins where another system is
  found (0 hides the screen again).
- **Logic** (owner's agreed texts, 20 December 2026; the way to show them decided while the owner was away, for
  review):
  - systemd-boot cannot show our countdown text; **owner to review: the countdown wording is systemd-boot's** (for
    example "Boot in 5 s."), not "Starting the thin client in 5 seconds". The alternative is our own screen drawn after
    the start, which costs a start of the thin client before Windows.
  - The thin client's line is titled "Thin client" only on the screen shown for a wait; the hidden screen keeps P296's
    "Started from: this PC (installed thin client)".
  - The line carries `tc_wait=5`, and a line with `tc_wait` never opens our start menu (`thinclient-menu-generator`):
    nobody touches it, or Enter on "Thin client" to skip the wait, both start the thin client (the agreed table: "Thin
    client" highlighted is the normal start). Replaces P296's "Enter on a shown line opens our menu" for any admin-set
    wait. Our menu opens from the hidden screen (Space) only, on a PC whose wait is 0 (a PC with the thin client only,
    or an admin's 0). **For the owner's review:** on a PC with the 5-second screen, our start menu ("Reset this thin
    client", "Make a new stick") is not reachable at the PC itself; a stick's menu ("Reset the installed thin client")
    or the admin's 0 reach it.
  - The default of `boot_menu.seconds` is 5 again (replaces P249's 0), and the wait counts only where another system
    is found (`menu_wait`). An admin's 0 is now written into the signed file: images from 20261214 on take 0 to 30; an
    image from before P249 (1 to 30) would refuse the file.
  - GRUB: a PC with the thin client next to Windows that still starts GRUB (UEFI, before its move to systemd-boot)
    shows the same lines for the same wait (since P330 the whole list, section 18.12.7) (`menu_wait` in its `grubenv`; "Thin client" when shown). Old BIOS PCs never
    have the thin client next to another system (the BIOS install takes the whole disk). Enter on GRUB's shown "Thin
    client" line starts the thin client at once (`templates/desktop-grub.cfg`, the `thinclient` submenu sets a wait of
    0 when the screen was shown): GRUB drops its wait at a key press, and the hidden submenu then waited for a key for
    ever (found on the virtual PC, 20 December 2026).
- **Code:** `tcsettings.py` and `thinclient.py` (`boot_menu.seconds` default 5); `rootfs/usr/local/sbin/thinclient-stick`
  (`MENU_DEFAULTS`, `menu_wait`, `others_found`, `menu`, `sd_conf`, `sd_wanted`, `sd_write`: the other systems' lines
  on the EFI partition when the wait is above 0); `rootfs/usr/local/lib/thinclient/tcsdboot.py` (`TITLE_SHOWN`,
  `desktop_entries`); `templates/desktop-grub.cfg`. README settings row `boot_menu.seconds`. Tests
  `tests/test_thinclient_install.py` (`test_the_start_screen_waits_only_where_another_system_is_found`).

### 18.9 Texts agreed for this update

Agreed by the owner on 20 December 2026 ("3= go to all = 5th point change company to organization"); they replace
the placeholders of the same day.

| Where | Situation | Text |
|---|---|---|
| Windows installer | the disk has no 1 GB free for desks | ~~"Desks need 1 GB on this disk. Take 1 GB from Windows (C:) for them? Type 1 for yes, 2 for no"~~ (replaced 22 December 2026 by the 33 GB text, section 20.6) |
| Windows installer | C: cannot give 1 GB | ~~"Windows (C:) cannot give 1 GB for desks: the thin client runs without desks."~~ (replaced 22 December 2026, section 20.6) |
| Stick menu, update | an older installed version: two restarts | "Done. The new version starts after the PC has restarted twice. Press Enter to restart." |
| Stick menu | the installed thin client's last update gave way | "The update could not start on this PC. It is still on the previous version; nothing was changed." |
| Stick, reset | an older installed version: two restarts | "Done. The PC restarts now; the organization is removed after the PC has restarted twice, and the first-start page follows." |
| Stick, reset | the reset cannot be done | "The reset could not be done on this PC. Nothing was changed." |
| Windows installer (P305) | `install.cmd` finds the thin client's data locked by BitLocker | "Windows BitLocker has locked the thin client's data, so the thin client cannot start. This PC now starts Windows." (agreed by the owner, 20 December 2026: "yes") |
| Windows installer (P305) | Upgrade chosen on locked data | "The update cannot go on locked data. To use the thin client again: run install.cmd, choose 2 (Remove), then run install.cmd again." (agreed, 20 December 2026) |

Where the uninstaller skips the wipe of the thin client's data ("not wiped, deleted as it is"), the line now goes to
`install-checks.txt`, not `install-errors.log`: it is a routine detail, not a failure (owner, 20 December 2026: "yes").

### 18.10 Short version numbers and "Update this stick from the installed thin client" (P296 follow-up)

Owner, 20 December 2026: "the one menus change we saved for next build. include that as well. lets finish everything
in one". The lines below were agreed before and saved for the next build; this update carries them.

- **Workflow:**
  - Every published update gets the next short number, **v1.N** (N counts the published updates). A build that is not
    published (a test build) shows **"v1.N test"**, N the last published number plus one. The long build ID (for
    example 20261220-ff8daed) is in the support report only.
  - The start menu's heading carries the number of what runs: "Started from: this PC (installed thin client) (v1.11)",
    "Started from: USB stick (v1.12)".
  - A stick's menu with a thin client installed: "Thin client (from this stick) (v1.10)", "Thin client (installed on
    this PC) (v1.11)". At most one update line: **"Update the installed thin client from this stick (v1.10 → v1.12)"**
    when the stick is newer (as before, with the numbers), or **"Update this stick from the installed thin client
    (v1.10 → v1.11)"** when the stick is older. Neither when both have the same version. The other lines are
    unchanged (Check this PC, Reset the installed thin client, Remove the installed thin client, Remove Windows (keep
    the thin client), Make a new stick).
  - The 5-second screen next to Windows (18.8): **"Thin client (v1.11)"** and "Windows".
  - "Update this stick from the installed thin client": while copying "Updating this stick from the installed thin
    client… Don't remove the stick."; done "Done. This stick now has v1.11, the same as this PC. Press Enter to
    restart."; failed "The stick could not be updated. Nothing was changed. Press Enter to go back." After Enter the
    PC restarts from the stick (UEFI: BootNext to the stick's own firmware entry when it has one); the stick's start
    seals its vault for the new version and restarts into it, as the installed thin client does after an update from
    a stick (18.6).
- **Logic:**
  - **The list of published updates** is `integrations/thinclient/versions.txt`: one line per published update,
    "<build ID> v1.N", in the order they were published; the image carries a copy (`/usr/local/lib/thinclient/
    versions.txt`). It was seeded on 20 December 2026 from the release records with the twelve updates published up to
    then (20261209-f6000dd v1.1 to 20261219-635a278 v1.12); the update now being built is therefore "v1.13 test" until
    it is published as v1.13.
  - **The release step adds the line** (`python3 integrations/thinclient/rootfs/usr/local/lib/thinclient/tcshort.py add
    <build ID>`) before it signs the update's list, and commits it with the release record. From the update after
    20261220-02b4f65 this is enforced (section 20.5): the list is signed with `--release` and checked with
    `--check-short`. An image cannot carry its
    own line (its build ID names the commit it was built from), so the number reaches the PCs with the release:
    `stick_manifest.py` writes it into the signed list (`latest.json`, key `short`, covered by the signature; images
    from before ignore it), and `build_stick.sh` and `build_desktop.sh` write it beside the build ID (`short-version`).
  - **Where a slot's number comes from**, first that applies: its signed list, when it is for the slot's version; the
    running image's `versions.txt`; the slot's `short-version`; for the version that runs here only, "v1.N test". A
    number that cannot be told is left out (the line without its brackets). "Update this stick from the installed thin
    client" is offered only when the installed thin client's number is known (its "done" text names it).
  - **`short-version` is never required** (20 December 2026): an online update brings only what the signed list names,
    so a slot it wrote has no `short-version` (its number comes from that list). The install bundle's `SHA256SUMS`
    therefore does not list `live/short-version` (`build_desktop.sh`); `thinclient-stick` (`fill_install`, the stick's
    install drive) and `thinclient-make-stick` (`write_stick`, also used by Erase) copy the file when the slot has it.
    A bundle built earlier that day listed it, and the install drive was refused on every "Make a new stick", Erase
    and refresh.
  - **"Update this stick from the installed thin client"** is offered only when the installed version is newer than the
    stick's (the same comparison as the update the other way), this stick finishes a staged update itself (its boot
    state says `staged_ok=1`) and is not trying a version now. The installed thin client's good slot (its version file
    must match its boot state) is copied into the stick's idle slot, read back, checked (`tc-verify-slot`), and marked
    on the stick's TC_DATA (`update-staged.json`); the stick's next start (`thinclient-stick staged`) takes it. A
    release stick stays one (the new slot gets the mark), so a slot without its signed list is refused there.
  - Only sticks with this update show the new line: an older stick's menu does not have it.
- **Code:** `integrations/thinclient/versions.txt`; `rootfs/usr/local/lib/thinclient/tcshort.py` (`parse`, `for_build`,
  `of_folder`, `suffix`, `add`); `rootfs/usr/local/sbin/thinclient-menu` (`own_short`, `installed_short`, `lines`,
  `arrow`, `stick_takes`, `heading_of`, `update_stick`, `do_update_stick`); `rootfs/usr/local/lib/thinclient/tcsdboot.py`
  (`desktop_entries` with `shorts`, `shown_title`); `rootfs/usr/local/sbin/thinclient-stick` (`slot_short`,
  `short_note`: `short_a` and `short_b` in a GRUB desktop's `grubenv`); `templates/desktop-grub.cfg`;
  `stick_manifest.py` (`short`); `build_stick.sh`, `build_desktop.sh` (`short-version`); `thinclient.py` (the image's
  copy of the list); `linux/install-thinclient.sh` (copies `short-version`). Tests `tests/test_thinclient_menu.py`
  (`ShortNumbers`, `UpdateThisStick`), `tests/test_thinclient_sdboot.py`. The Windows installer copies the bundle's
  `live\*`, `short-version` with it.

### 18.11 Round findings on image 20261220-ff8daed (v1.13)

Owner, 20 December 2026: "go, 1 & 3 as proposed, v1.13. 2 is acceptable."

- **When one restart is enough after "Update the installed thin client from this stick"** (finding 1; the agreed
  text stays). The menu already picks the done text by how the installed thin client takes the new version
  (`update_way`, `do_update`); no change:
  - **staged** (the installed version had a good start with the staged step, `staged_ok=1`): the person's one restart
    starts the installed version, which seals its vault for the new one and restarts into it by itself. Text:
    "Done. The new version starts at the next restart. Press Enter to restart."
  - **trial** (an older version GRUB starts): the new version is the next start's trial. Same text.
  - **sealed** (an older version systemd-boot starts, without the staged step): the next start is the version the PC
    had, once (`LoaderEntryOneShot`), so its good mark seals the vault for the new line; nothing restarts it by
    itself, so the new version starts at the restart after. Text: "Done. The new version starts after the PC has
    restarted twice. Press Enter to restart." A vault that does not open for the new line gives way to the version
    before (section 18.6), so one restart is never enough here.
  - The test case `update-old` saw the new version at the first start because its disk was an older install that had
    never started (no vault, no firmware entry): the restart after "Done" went to the stick, whose systemd-boot took
    the one-time start, and the new version made the vault at its first start. A PC in use has started, so this does
    not happen there. The case `update` (an older install with a good start) shows the staged path: "first start
    20261219-635a278, then 20261220-ff8daed", after one restart.
- **The first-start page's sample address** (finding 3): the field **Company server address** showed the sample
  `vpn.example.com`. Now its greyed hint (placeholder) is the organization's own address when the PC knows it: from
  the signed settings it kept (thinclient-settings' last good copy on TC_DATA, `tailnet.login_server`), else the
  image's own private-network settings (`/etc/thinclient/tailnet.json`, from the profile). Otherwise the field is
  empty. A Universal Client image carries no organization, so a new PC shows an empty field. The hint is only shown,
  never used: the person types or confirms the address and the approval decides. The address typed before (or named
  by the earlier system) still fills the field itself, as before. After a reset the kept settings are gone, so no
  hint.
- **Code:** `rootfs/usr/local/sbin/thinclient-enrol` (`known_address`, `page_status`'s `address`, `page_html`,
  `PAGE`'s `placeholder=""`); `rootfs/usr/local/sbin/thinclient-menu` (`update_way`, `do_update`, unchanged). Tests
  `tests/test_thinclient_enrol.py` (`Device`: `test_the_field_shows_the_organizations_address_or_nothing`),
  `tests/test_thinclient_menu.py` (`UpdateFromTheStick`: `test_the_done_text_follows_the_way`).

### 18.12 Changes the owner ordered for this build (20 December 2026)

Owner, 20 December 2026: "ALL GOES INTO THIS BUILD ... FULL SPEED". Each change below names its code and tests.

#### 18.12.1 Num Lock is on when the session starts

- **Workflow:** the person can type numbers on the number pad at once, on the sign-in page and in the Desk.
- **Logic:** sway turns Num Lock on for every keyboard when the session starts (`xkb_numlock enabled`, sway-input(5),
  sway 1.10.1 in Debian 13). The person can still turn it off with the Num Lock key; a new session starts with it on.
- **Code:** `rootfs/usr/share/thinclient/sway/config` (`input type:keyboard xkb_numlock enabled`); test
  `tests/test_thinclient_sway.py` (`Config.test_locked_down`).

#### 18.12.2 The first-start page's error texts have no sample address

- **Logic** (texts decided by the coordinating agent for the owner, 20 December 2026; the owner can still object):
  the page shows no sample address (`vpn.example.com`) in its errors. "The server address is not a plain address.";
  "... from your administrator's sheet (often the private-network server), or hold the sheet's QR code in front of
  the camera."; "... Type the address of your organization's private-network server." The rest of each text is
  unchanged.
- **Code:** `rootfs/usr/local/lib/thinclient/tcenrol.py` (`REFUSALS`: `server`, `not-settings-server`,
  `other-login-server`); test `tests/test_thinclient_enrol.py` (`test_no_sample_address_on_the_page`).

#### 18.12.3 Ctrl+PageUp / Ctrl+PageDown switch the Web app's tabs

**Replaced on 25 December 2026** (P198, the keys of 25 December 2026, section 18.12.6): Ctrl+Tab / Ctrl+Shift+Tab
switch the Web app's tabs; Ctrl+PageUp / Ctrl+PageDown are no longer taken by us and are left to the pages (the editor's
previous / next sheet). The decision of 20 December 2026 below is kept for the record.

- **Logic** (owner, 20 December 2026: "keep Ctrl+Pg.up/down on image to change between tabs of one app"): in every
  window of the Web app (a site's page, in any frame, and the tab strip with the tiles), Ctrl+PageUp / Ctrl+PageDown
  move to the previous / next tab of the strip (the tiles, then the open sites, round). Replaces P276's Alt+PageUp /
  Alt+PageDown, which no longer do anything there.
- **Why a content script, not an extension command:** Chromium never assigns an extension command a key that is one of
  its own shortcuts (Ctrl+PageUp selects the previous tab), so the key is read in the page. In an app window
  (`--app`, every Web window) Chromium gives the page keys first; `keys.js` takes the key (only a real press,
  `isTrusted`) before the site's own script and asks the background for `step`.
- **Code:** `rootfs/usr/share/thinclient/web-extension/keys.js` (new), `manifest.json` (`content_scripts`, no
  `commands`), `background.js` (`step` message), `tabs.html`; tests `tests/test_thinclient_web.py` (`WebKeys`,
  `WebExtensionWindows` scenario `p276`).

#### 18.12.4 "Thin client menu" on the 5-second screen next to another system

**Replaced (P330, 20 December 2026):** the line is gone; the list holds the tools itself (section 18.12.7).

- **Workflow:** on a PC with the thin client next to Windows or Linux, systemd-boot's screen shown for the wait (section
  18.8) now has three kinds of line: "Thin client" (the default, as before), "Windows" or "Linux", and last "Thin
  client menu". Choosing "Thin client menu" opens our start menu (thinclient-menu) in that start, as Space on the
  hidden screen does on a PC with the thin client only. "Boot in 5 s." (systemd-boot's own countdown) stays.
- **Logic** (text decided by the coordinating agent for the owner, 20 December 2026; the owner can still object): the
  line starts the good slot with `tc_menu=1` and without `tc_wait=`; thinclient-menu-generator opens the menu for
  `tc_menu=1` whichever loader started it (it logs "the start menu opens (menu-line)"). The line has no version, so
  systemd-boot shows the words alone; its id `tc-n-menu` sorts after the thin client's (`tc-z*`) and the other
  systems' (`tc-o*`) lines, so it is the last one and never the default. "Thin client" chosen on the screen still never
  opens the menu (section 18.8). Not on a stick and not on a hidden screen (a wait of 0): there Space already opens it.
- **Code:** `rootfs/usr/local/lib/thinclient/tcsdboot.py` (`desktop_entries`, `TITLE_MENU`, `MENU_ID`),
  `rootfs/usr/lib/systemd/system-generators/thinclient-menu-generator`; tests `tests/test_thinclient_sdboot.py`
  (`test_the_screen_shown_for_a_wait_has_the_thin_client_menu_line`), `tests/test_thinclient_menu.py`
  (`test_the_thin_client_menu_line_opens_it_even_with_a_wait`).

#### 18.12.5 The desk's number and the thin client's version in the Desk page's user menu

- **Workflow:** the person opens the user menu (the user icon, top right of the Desk page) and sees which desk this is
  (on a PC running two or more desks) and the thin client's short version (for example "v1.13"). The "D1" / "D2" label
  over the page is gone. The host's own pages keep "This PC".
- **Logic** (owner, 20 December 2026: "pl move that to within user menu. Also add TS ver. in user menu"): two values
  reach the Desk page, `tc_desk` (the desk's number, "1" to "9", only when the PC runs two or more desks, else "") and
  `tc_version` (the short number as the start menu shows it: "v1.13", or "v1.14 test" for a build not published;
  "" when not known). The page decides the words and the place in its user menu (the Desk page's part, built in the
  ERP app).
- **How they reach the page** (the same way as P219's Web app token, through the kiosk's own extension; not the
  `?thinclient=1` mark in the address, which the sign-in drops and the page stores): the consent extension's content
  script asks its background for `tc-info`; the background answers only a page of the Desk's own origin (as for the
  token) and asks the helper `thinclient-consent-host` over native messaging; the helper reads `tc_desk` and `tc_desks`
  from the kernel line and the short number with `tcshort.running` (in a desk VM the host's, which the host puts on the
  desk's kernel line as `tc_short=`, for example `tc_short=v1.14-test`; on a PC the running slot's signed list, then
  versions.txt, then `short-version`). `web-token.js`, in the page's own world, sets
  `window.thinclientInfo = {tc_desk, tc_version}` (frozen) and fires the event `thinclient-info` on `window`. The page
  reads `window.thinclientInfo` if set, else waits for the event. The values are display text only, never a
  permission.
- **Asked again until answered (24 December 2026).** Found 23 December 2026 on a reinstalled laptop: desk 1's first
  start showed no calculator, clock or version on the Desk bar until the desk restarted. The content script asked once,
  when the page opened, and the background answered `null` while it had no helper port or did not know the Desk's
  address yet (cause: a guess, not checked). Now the background answers `{retry: true}` in that case (and to pages
  waiting when the helper's port closes), and `null` only to a page that is not the Desk; the content script asks again
  after 1 s, 2 s, 4 s, ... at most every 15 s, until it has an answer, also when no answer comes within 10 s. A page
  that is not the Desk stops after the first `null`. The page itself already shows the bar items whenever the event
  comes. Found and listed 23 December 2026 (the owner, 23 December 2026: "go" to putting it on the next thin-client update list). Test: `tests/test_thinclient_desk_info_retry.py` (both
  files run in node with a fake browser). Not checked on a real PC.
- **Code:** `rootfs/usr/local/sbin/thinclient-consent-host` (`tc_info`), `rootfs/usr/local/lib/thinclient/tcshort.py`
  (`running`, `kernel_form`), `tchost.py` (`desk_cmdline` `short`, `HOST_ONLY_KEYS`), `thinclient-host`,
  `thinclient-desk` (`label_text`), `rootfs/usr/share/thinclient/consent-extension/` (`background.js`, `content.js`,
  `web-token.js`), `sway/config`; tests `tests/test_thinclient_desk_screens.py` (`DeskLabel`),
  `tests/test_thinclient_host.py` (`Screen`).

#### 18.12.6 The keys: Ctrl+\` between the apps, Ctrl+Tab between the tabs (keys of 25 December 2026)

- **Workflow** (P198, the agreed list of 25 December 2026; the same keys as the Windows client):

  | Keys | On the thin client |
  |:--|:--|
  | Ctrl+\` (the key above Tab, by its place) | Switches the apps in rotation; the person's menu ("User") is one of the stops. The Desk page owns the rotation; in the Web window the key hands over to it |
  | Ctrl+Tab / Ctrl+Shift+Tab | The next / previous tab of the app in front, in rotation; in the Web window, its tab strip |
  | Ctrl+PageUp / Ctrl+PageDown | Not taken by us: left to the pages (the editor's previous / next sheet) |
  | Alt+PageUp / Alt+PageDown | No job from us; the editor's own stays |
  | Alt+F4, Ctrl+N | Nothing: sway takes them and does nothing |
  | Ctrl+\` on a Desk that does not answer (1 January 2027) | After 6 seconds the thin client's own box "The Desk isn't answering." with Wait and Load again (section 7, "A Desk that does not answer Ctrl+\`") |
  | Alt+Tab, Win+L | Nothing: not set by us (no sway binding, and Chromium gives them no job). The screen is locked with **Lock** in the person's menu, or by itself after the idle time (section 25) |
  | F5, Ctrl+R | Reload the page in the Web window (other sites). In the Desk window they do nothing (the consent extension, another part of this update) |

  The Desk page's own keys (the rotation's stops, Alt+Home, the command box) are in `docs/guides/desk-portal.md`. The
  Desk page keeps its older keys on an image that does not announce "keys-1225" (another part of this update).
- **Replaced** (each kept in its section for the record):
  - Ctrl+Tab between the apps (owner, 24 December 2026, P198: "yes, go"; Alt+Tab of 20 December 2026 before it) ->
    Ctrl+\`. Ctrl+Tab now switches tabs.
  - Ctrl+PageUp / Ctrl+PageDown between the Web window's tabs (owner, 20 December 2026: "keep Ctrl+Pg.up/down on image
    to change between tabs of one app", section 18.12.3) -> Ctrl+Tab / Ctrl+Shift+Tab. Ctrl+Shift+Tab, dropped on
    24 December 2026, is now the previous tab.
  - Win+L locks (owner, 21 December 2026: "setup win+L for locking", section 25) -> Win+L does nothing; **Lock** in the
    person's menu and the idle lock stay.
  - Alt+F4 closes a blocked page's window (P194, 11 December 2026, `docs/sop/thin-client-image.md`) and Alt+F4 opens a
    fresh browser (section 1) -> Alt+F4 does nothing ("we dont need this anywhere").
- **A blocked page closes by itself** (another part of this update, in the extensions): a "This page is blocked" window
  opened from the Desk closes, and the Desk says "That page is not allowed on this thin client." (owner, 25 December
  2026: "yes, use that text"); a Web-window tab that already showed a page goes back. No key is needed to leave it.
- **Logic:**
  - Ctrl+\` by the key's place, not its character: the page reads `KeyboardEvent.code` "Backquote", the key above Tab
    whatever the keyboard layout types there (on some layouts another character). sway never binds it in its default
    mode. **Changed** on 1 January 2027 (owner: "yes, show the frozen-Desk box after 6 seconds"): while the Desk's
    page answers `key-taken` and its window has the keyboard, sway takes it in the mode `thinclient-keys` and hands it
    to the Desk (section 7, "A Desk that does not answer Ctrl+\`").
  - Alt+F4 and Ctrl+N in sway: Chromium's own Alt+F4 closes the window in front and a page cannot cancel it; Ctrl+N
    would open a window that the extensions then close (P194). sway takes both in its default mode (`nop`) before any
    window sees them. The lock's own mode is unchanged (Win+L and the closing keys there do nothing, section 25).
  - Nothing relied on these keys any more (checked in this repository, 25 December 2026): Win+L was the one manual lock
    (now **Lock** in the menu); Alt+F4 was the way out of a blocked page (now it closes by itself) and the print view
    keeps Chromium's own Cancel and Esc; Ctrl+N was only ever blocked (P194); Alt+Tab did nothing since 24 December
    2026. The Web window's hand-over to the Desk ("to-desk") is the same as before, asked by Ctrl+\`.
- **How the windows are shown (sway):** one workspace, `desk`. The Desk (the kiosk browser) fills it; the Web app's
  windows (the tab strip and one app window per open site) float above it, under the Desk bar, and wait in sway's
  scratchpad while another app is in front. The Desk bar's "Web" button calls the thin client's helper
  (`POST http://127.0.0.1:8768/web/show {"top": px}`), which shows them; any other app on the Desk bar calls
  `POST /web/hide`. sway binds no key that does something, so Ctrl+\` reaches the window that has the keyboard: the
  Desk page
  when the Desk is in front, a Web window when the Web window is.
- **The bridge** (one switcher, the Desk page's; no second one in sway):
  - Desk to Web: the Desk page's switcher shows "Web" when `GET /web/status` says `open: true`; choosing it does what
    the "Web" button does (`POST /web/show` with `top`, and the page marks Web as the app in front).
  - Web to Desk: the Web extension's `keys.js` takes Ctrl+\` in every Web window (Ctrl+Shift+\` only for a Desk that
    answers `key-taken`, since 1 January 2027: section 7, "A Desk that does not answer Ctrl+\`") and asks its
    background for `to-desk`; the count goes into the strip's title (its sixth word); tcwindow sees the new number and
    thinclient-web-ctl hides the Web window (pages kept) and adds one to `switched` in `GET /web/status`. sway gives the
    keyboard to the Desk, Ctrl still held.
  - **What the Desk page must do:** keep the last `switched` it saw (the first answer after the page loads is only
    the start value). When a later `GET /web/status` (the page already asks again on `focus`, which the Desk window
    gets at that moment) answers a higher `switched`, the Web window was left by Ctrl+\`: mark Web as no longer in
    front (as `appShown` does), put "Web" first in the most-recent list and open the switcher with the next app
    selected, as if Ctrl+\` had been pressed in the Desk; the \` presses while Ctrl is still held and the Ctrl release
    then reach the Desk page as usual. If Ctrl is already up when the answer comes, switch straight to the selected app.
- **Code (image side):** `rootfs/usr/share/thinclient/web-extension/keys.js`, `background.js` (`to-desk`, `st.sw`),
  `tabs.js` (the title's sixth word), `rootfs/usr/local/lib/thinclient/tcwindow.py` (`STRIP_TITLE`, `take_switch`,
  `on_switch`), `rootfs/usr/local/sbin/thinclient-web-ctl` (`switch_to_desk`, `status` `switched`),
  `thinclient-web-helper` (`/web/status` `switched`); tests `tests/test_thinclient_web.py` (`WebKeys`,
  `test_ctrl_backquote_in_the_web_window_goes_to_the_desk`, `test_the_whole_contract`), `tests/test_thinclient_sway.py`
  (`Config`), `tests/test_thinclient_lock.py` (`SwayConfigTest`), `tests/test_thinclient_windows.py`; `sway/config`
  (`Mod1+F4`, `Ctrl+n` bound to `nop`).
- **Not tested:** a real keyboard on a real thin client (Ctrl+\` on other layouts, that sway's `nop` holds Alt+F4 and
  Ctrl+N before Chromium, that Chromium hands Ctrl+Tab to the page in the Web window).

#### 18.12.7 The start list on the PC's own disk, and "Press Space for the start menu" on a stick (P330)

Owner, 20 December 2026: "go, add it to this build" (the PC's own disk) and "go with B, add it to this build" (sticks).
**Replaces**, for the PC's own disk, P296's one line on systemd-boot's screen ("Started from: this PC (installed thin
client)", Enter opening our menu; section 15.2), section 18.8's "a PC with the thin client only shows no screen" and
section 18.12.4 ("Thin client menu"); for sticks, P296's one line on systemd-boot's and GRUB's screens (section 15.2).

- **Workflow, the PC's own disk** (an office desktop next to Windows or Linux, or the thin client only on the PC's
  disk, started through systemd-boot): every start shows the whole list at once, for 5 seconds, with no key needed:

  | Line | Shown | What it does |
  |---|---|---|
  | **Thin client (v1.13)** | always, first; chosen after the wait | starts the thin client |
  | **Windows** / **Linux** | one line for each other system found, named as found | starts that system |
  | **Reset this thin client** | always | starts the thin client straight into the reset screens (no second menu) |
  | **Make a new stick** | always | starts the thin client straight into the make-a-stick screens |

  Below the list systemd-boot's own countdown ("Boot in 5 s."). The arrow keys and Enter pick another line; any key
  stops the countdown (systemd-boot's own behaviour). During a trial the trial's line and the way back stay, as
  before (two "Thin client" lines with their numbers). The admin's `boot_menu.seconds` (default 5, 0 to 30) is the
  wait; with 0 the thin client starts at once and holding Space shows the same list. `boot_menu.default` "other"
  still starts Windows (or the first other system) after the wait.
- **Workflow, a stick** (UEFI and old BIOS PCs): the loader shows no screen. While the thin client starts, the console
  shows **"Starting the thin client… Press Space for the start menu"** for 3 seconds (`boot_menu.stick_seconds`,
  0 to 10). Space (or a Space held from before) opens our start menu (thinclient-menu) straight away, with only the
  lines that fit this PC, as it did after the one line. No key, or no keyboard: the start carries on to the sign-in
  page. A start straight into a tool (`tc_mode=`) and a desk VM on a multi-desk PC never show it. With 0 the screen is
  not shown (the start menu is then not reachable from that stick).
- **Logic:**
  - systemd-boot sorts lines by their file names, highest first, so the names give the order: `tc-z*` (the thin
    client's, the default `tc-z*`), `tc-ow-windows`, `tc-o-<folder>` (Linux), `tc-m1-reset`, `tc-m0-makestick`. Boot
    counting is unchanged: a trial line that has used its tries goes to the end and the good line is the default.
  - The thin client's lines on that list carry `tc_list=1` (and `tc_wait=` above 0): `thinclient-menu-generator` never
    opens our menu for them; the tools are lines of the list. The tool lines start the good slot with `tc_mode=reset`
    or `tc_mode=makestick` and `systemd.unit=thinclient-install.target` and no `tc_slot` (no slot helpers, no vault,
    no network), as the tool lines before P296 did. They carry `tc_check=<the good slot>` instead (20 December 2026):
    only the start-up image's check (`0031-thinclient-verify`) reads it, when there is no `tc_slot`, so a tool starts
    only a checked image and a refused one is handled as at a normal start (the other slot, else the PC turns off).
    Before this a tool line started its image unchecked; before P330 the tools ran from a checked start (our menu).
    The same holds for the BIOS list's tool lines (`templates/stick-grub.cfg`) and the desktop GRUB menu's "Remove"
    lines (`templates/desktop-grub.cfg`).
  - Windows' own line (`tc-ow-windows`) is written whenever `\EFI\Microsoft\Boot\bootmgfw.efi` is on the EFI
    partition (before: only with a wait or "start Windows by default"), and the install bundle carries it again
    (`efi/esp-entries/`), so the list shows "Windows" from the first start. The build's `--menu-seconds` default is 5.
  - Every good start, every update and every change of the settings rewrites the list for the case the PC is in
    (`thinclient-stick` `sd_sync`; `thinclient-stick menu` now also on a stick and the PC's own disk). A disk written
    by "Erase this PC and install the thin client only" or "Make a new stick" onto a fixed disk has the list from its
    first start (`thinclient-make-stick` `efi_files`).
  - **The installers write the whole list too** (follow-up of 21 December 2026, under the owner's go for P330; found by
    the test round on 20261220-dc49514: the first start after an install next to Windows showed only "Thin client"
    and "Windows"). Before, `linux/install-thinclient.sh` (also the stick's "Install on this PC") and
    `windows/install-thinclient.ps1` wrote only the thin client's line on TC_DATA, and an upgrade through them removed
    every `tc-*.conf` there first; "Reset this thin client" and "Make a new stick" came only when the running thin
    client rewrote the list (`sd_sync`, at its good mark, about a minute after the kiosk was up). Now both write, on a
    new setup and on an upgrade, the bundle's two tool lines (`efi/entries/tc-m1-reset.conf`,
    `tc-m0-makestick.conf`, made by `tcsdboot.main` with `desktop_entries`) with the PC's TC_DATA ID, pointed at the
    good slot (`/live` or `/live-b`, `tc_check=<the good slot>`, no `tc_slot`), and the thin client's lines read
    "Thin client (v1.N)" from the slot's `short-version` ("Thin client" without one). The names are `sd_sync`'s, so
    its later rewrite replaces the same files and never adds a second copy (the bundle's lines carry no `tc_wait`;
    with the admin's wait above 0 `sd_sync` adds it to the thin client's lines in place). Old BIOS PCs and desktops
    that still start through GRUB are not affected: their GRUB menus list the tools themselves. Functions:
    `sd_title`, `sd_tools` (Linux), `Sd-Title`, `Write-SdTools` (Windows).
  - A stick: `loader.conf` says `timeout menu-disabled`, so systemd-boot shows no screen even when a key is held;
    GRUB's stick menu (old BIOS PCs) starts at once (`timeout=0`, no Space line). The stick's lines carry
    `tc_keywait=N` (the admin's `boot_menu.stick_seconds`; GRUB reads it from the stick's `grubenv` `stick_wait`, 3
    without it). `thinclient-start-key.service` runs before `basic.target` (before the kiosk, the network and the
    vault): it opens the console itself (a console that cannot be opened is skipped), shows the line in the middle,
    reads keys one by one for the wait, and on Space writes `/run/thinclient-menu` and isolates
    `thinclient-install.target`, which hands over to thinclient-menu as before. The unit is bounded (20 s) whatever
    happens.
  - **An old BIOS PC with the thin client on its own disk** (coordinator for the owner, 20 December 2026: the go
    covers every PC with the thin client installed) shows the same list in GRUB (`templates/stick-grub.cfg`,
    `tc_case=disk`): "Thin client (v1.N)" (the default; `short_a`/`short_b` in its `grubenv`), "Windows" only when
    another disk holds Windows' Boot Manager (`/bootmgr` found on `hd1`; started through `drivemap`, as `tc_once`),
    "Reset this thin client", "Make a new stick", for `boot_menu.seconds` (`grubenv` `menu_wait`, 5 without it). A
    Linux on another disk is not listed (GRUB cannot tell it reliably on a BIOS PC). With a wait of 0 GRUB keeps the
    list hidden and shows it on Shift or Esc (GRUB's hidden wait answers no other key). Our start menu (section 15.2's
    first row) is therefore no longer reached from the PC's own disk; a stick reaches it.
  - **An office desktop next to Windows that still starts through GRUB** (UEFI, `templates/desktop-grub.cfg`; follow-up
    of 21 December 2026, found by the test round on 20261220-5fa348b: its 5-second screen showed only "Thin client" and
    "Windows") shows the same list on the screen shown for a wait: "Thin client (v1.N)" (the default; `short_a`/`short_b`
    in its `grubenv`), each other system found ("Windows", "Linux"), "Reset this thin client", "Make a new stick", the
    same words as systemd-boot's list (`tcsdboot.TITLE_RESET`, `TITLE_MAKESTICK`, `shown_title`). The thin client's line
    carries `tc_list=1`; the two tools start the good slot as systemd-boot's tool lines on a desktop do (`toram`,
    `live-media-path=/$tcgood`, `tc_mode=reset` or `tc_mode=makestick`, `tc_check=$tccheck`, no `tc_slot`). No line
    on that screen has a hotkey: Space starts nothing there (before, Space was the "Thin client" line's hotkey and
    started the thin client). The hidden screen (a wait of 0) is unchanged: Space opens our start menu
    (`tc_menu=1`), Shift or Esc show "Started from: this PC (installed thin client)" and the other systems.
- **Not proven on a real PC yet:** the timing of a held Space through the firmware and loader on real keyboards, and
  `menu-disabled` on every firmware.
- **Code:** `rootfs/usr/local/lib/thinclient/tcsdboot.py` (`desktop_entries`, `stick_entries`, `_tools`,
  `list_marks`, `RESET_ID`, `MAKESTICK_ID`, `LIST_MARK`, `STICK_SECONDS`, `loader_conf(menu=False)`, `main`),
  `rootfs/usr/local/sbin/thinclient-stick` (`list_wait`, `sd_wanted`, `sd_conf`, `sd_write`, `menu`,
  `stick_wait_state`, `menu_settings`), `thinclient-make-stick` (`efi_files`), `thinclient-start-key` (new),
  `rootfs/etc/systemd/system/thinclient-start-key.service` (new), `thinclient-menu-generator` (`tc_list`),
  `templates/stick-grub.cfg`, `tcsettings.py` and `thinclient.py` (`boot_menu.stick_seconds`, default 3, 0 to 10),
  `build_desktop.sh` and `build_stick.sh` (`--menu-seconds` 5), `customize.sh`, `templates/desktop-grub.cfg`
  (`tc_tools`, the shown screen's list); test tool `integrations/thinclient/testing/tccases.py` (`GRUB_LIST`: the
  cases grub-enter, grub-other and bootscreen-windows read the four lines; grub-space uses the hidden screen); tests
  `tests/test_thinclient_sdboot.py`, `tests/test_thinclient_start_menu.py`, `tests/test_thinclient_install.py`,
  `tests/test_thinclient_menu.py`, `tests/test_thinclient_make_stick.py`, `tests/test_thinclient_start_key.py`.
- **Replaced in part (owner, 21 December 2026, "ok"; screens agreed 22 December 2026, Table 5):** the line now shows
  from the start-up image's first step, through the image check, not only for the 3 seconds after it; see section
  21.1.

## 19. USB ports: keyboards, mice, printers, sound, network, Bluetooth and signature tokens only (P327)

The owner, 20 December 2026: "usb ports shouldn't work except printer, keyboard, mouse, wifi/bt dongle. usb.sticks are
specifically restricted", then "go, both into this build" for the agreed table; later the same day: "let digital
signature keys (usb) work".

| Device | Allowed |
|---|---|
| Keyboard, mouse | yes |
| Printer | yes |
| Wi-Fi / Bluetooth dongle, network adapter | yes |
| USB digital signature token (smart card / CCID, HID, or a vendor token listed by ID), FIDO security key | yes (its storage part, a driver CD, stays blocked); pcscd, libccid and OpenSC's PKCS#11 module are in the image for Chromium's certificate store |
| USB camera (webcam, video class 0e) | yes, on the PC itself (owner, 22 December 2026), and on a PC with desks on the desk of its seat (27 December 2026, section 14.3; until then never on a desk) |
| USB stick, USB disk, phone as storage, still camera, anything else | blocked, in the session and on every desk |

The camera line replaces "camera ... blocked" for webcams (video class 0e) of 20 December 2026 (owner, 22 December 2026,
"yes" to allowing USB cameras on the PC itself; they still never pass to desks). Still cameras and phones (class 06)
stay blocked.

Exceptions: (1) the stick the PC starts from keeps working (it is the system); (2) "Make a new stick" in the start
menu, before anyone signs in, can still use a new stick; (3) USB sound devices (headsets) are allowed. A blocked device
shows nothing to the person; it is noted in the PC's report for the administrator.

### Workflow

- **Person at the PC:** plugs in a keyboard, mouse, printer, headset, network or Wi-Fi/Bluetooth dongle or signature
  token: it works as before; a USB camera works on the PC itself (since 22 December 2026). A stick, disk, phone (as
  storage) or still camera does nothing; no message appears.
- **Making a new stick** (start menu, before sign-in): "Make a new stick" lists sticks as before; while its screen is
  open, sticks work; when it ends (done, back, failed), they are blocked again.
- **Administrator:** sees each blocked device in the support report and in `tc-diag` (section "USB devices (P309)",
  and `tc-diag usb` for every interface), by port, vendor:product, name and interface class, with the journal's lines
  (`journalctl -t thinclient-usb`). To allow more classes or a token by ID: the signed settings' `usb` group (below).

### Logic

- **By USB interface class**, per interface, so a keyboard with a card reader keeps its keys and loses the card reader:
  - allowed: 01 audio, 02 communications, 03 HID, 07 printer, 09 hub, 0a CDC data, 0b smart card (CCID), 0e video
    (USB cameras, on the PC itself; 22 December 2026), e0 wireless controller (Bluetooth, RNDIS): `usb.allow_classes`;
  - vendor-specific (ff): only when the kernel has a network or Bluetooth driver for that interface (its modalias
    matches a module under `drivers/net/` or `drivers/bluetooth/`: USB Wi-Fi such as the TP-Link 0bda:c820 (rtw88),
    USB Ethernet such as r8152 or ax88179), or when the device's ID is in `usb.allow_ids` (a signature token without a
    class of its own). Otherwise blocked (phones' MTP and ADB, card readers, fingerprint readers);
  - a Wi-Fi adapter in its "driver CD" mode (an ID that usb_modeswitch's own udev rules list, such as Realtek's
    0bda:1a2b): its storage interface is authorized without a driver, so usb_modeswitch can switch it (P248 keeps
    working); usb-storage is never bound by us;
  - blocked: mass storage 08 and still image 06 (still cameras, phones' PTP/MTP), which no class setting can allow;
    everything else not listed. (Video 0e was in this line until 22 December 2026.)
  - desks: a desk is given a USB device only whole, and only when every interface is sound, HID, smart card or
    Bluetooth (`tcusb.DESK_CLASSES`), so a USB camera stays with the PC itself and never reaches a desk. (Replaced 27
    December 2026: `DESK_CLASSES` also has video `0e`, so a USB camera goes to the desk of its seat; section 14.3.)
- **A storage driver bound by ID is taken off again** (review, 20 December 2026): usb-storage and uas (and their
  `ums-*` helpers) also bind by vendor and product ID, whatever class an interface declares (a device that says it is a
  smart card with a storage maker's ID), and a driver-CD interface authorized for usb_modeswitch must never become a
  disk. A udev rule on the driver's "bind" de-authorizes that interface (`thinclient-usb bound`, `tcusb.bound`) and
  notes it for the report, except on the system stick, while "Make a new stick" runs, or with `usb.block_storage` off.
- **Interfaces that arrive already authorized are decided too** (review, 20 December 2026): on a bus that appears
  after the start (a USB-C or Thunderbolt dock), devices can show before the bus is closed; the udev rule decides every
  new interface and de-authorizes a blocked one (the system stick kept).
- **The stick the system runs from** is never blocked: the USB device under live-boot's medium (`/run/live/medium`),
  P274's note of the start device, and any USB disk mounted or held at the time (only the system's can be). It is
  remembered by its port and device number, so another stick later put into the same port is blocked.
- **"Make a new stick"** opens a window (`thinclient-usb open <pid>`) that allows mass storage while that process runs;
  it is refused outside the start menu (`/run/thinclient-menu`) or a `tc_mode=makestick` start, and for any other
  program. It closes when "Make a new stick" ends, however it ends, and again before the session starts
  (`thinclient-usb-session.service` runs `apply --close`).
- **Desks:** a blocked class never reaches a desk (section 14, "USB devices and the USB block"); the desk VM applies
  the same rule inside.
- **Mechanism (chosen 20 December 2026):** the kernel's own USB interface authorization, not usbguard. Each USB bus is
  set to leave new interfaces unauthorized (`usbN/interface_authorized_default` = 0), so no driver binds; a udev rule
  authorizes each new interface the rule allows and gives it its driver (`/sys/bus/usb/drivers_probe`). Why: it works
  per interface (usbguard allows or blocks whole devices), needs no package (usbguard is a C++ daemon with its own
  policy language), and the exceptions (the system stick by its device, the new-stick window, network drivers by
  modalias, usb_modeswitch's devices) are ours, in Python, and tested. usbguard's "keep the devices present at start"
  would also have kept any stick plugged in at start.
- **The smart-card software** (owner, 20 December 2026: "all go"): the image carries pcscd (the smart-card service,
  started by its socket; polkit gives access to the active session only, which the kiosk's session is), libccid (its
  driver for CCID tokens and readers) and OpenSC's PKCS#11 module (`opensc-pkcs11`, not the OpenSC tools). At every
  kiosk start the launcher makes Chromium's certificate store fresh (`~/.pki/nssdb`, NSS) from
  `/usr/share/thinclient/nssdb/pkcs11.txt`, which lists the OpenSC module beside NSS's own; NSS makes its databases
  beside it (tried with Debian 13's NSS on the build VM: the module is listed and loaded). So a token's certificates
  are offered where a site uses the browser's own certificate store: client-certificate sign-in (TLS) and signing
  through it. A desk is a thin client of its own: the same software runs in the desk VM for a token passed to it.
- **Not covered:** tokens OpenSC has no driver for (they need the maker's own middleware, a separate question), and
  sites that sign through their own local signing program rather than the browser's store. **Signing on a real
  government site is not checked.**
- **Known limits:** a token or headset with a storage part works on the PC but is not passed to a desk: QEMU (10.2,
  `usb_host_claim_interfaces`) must claim every interface of a device, and the kernel refuses a claim on an
  unauthorized one, so such a device would fail to start in the desk (read from QEMU's source, not tried). A device
  that pretends to be a switch-mode adapter (one of usb_modeswitch's IDs) has its storage interface authorized,
  though never given a driver by us.

### Code

- `rootfs/usr/local/lib/thinclient/tcusb.py` (`decide`, `net_driver`, `switch_ids`, `system_sticks`, `apply`, `udev`,
  `open_window`, `desk_may_take`, `report`); `rootfs/usr/local/sbin/thinclient-usb` (`apply [--close]`, `udev`,
  `open`, `close`, `report`; never fails a start); `rootfs/etc/udev/rules.d/70-thinclient-usb.rules`;
  `thinclient-usb.service` (early in every start, the menu and tool modes included, before `sysinit.target`, the
  install screens, the kiosk and the host) and `thinclient-usb-session.service` (before the session); enabled in
  `customize.sh`. Smart cards: `CORE_PACKAGES` in `thinclient.py` (`pcscd`, `libccid`, `opensc-pkcs11`),
  `pcscd.socket` enabled in `customize.sh`, `rootfs/usr/share/thinclient/nssdb/pkcs11.txt` and the kiosk launcher
  (`templates/thinclient-browser.template`).
- `thinclient-make-stick` (`usb_window`), `tchost.usb_devices` (kind `token`, `tcusb.desk_may_take`),
  `thinclient-support-report` (section "USB devices (P309)"), `tc-diag` (section `usb`), `thinclient-settings`
  (`usb` group: `thinclient-usb apply`, nothing restarts).
- **Settings** (signed file, `usb` group; `tcsettings.usb_errors`; left out of the signed file at its defaults, so
  images built before P327 take it):

  | Setting | Default | Range | Who |
  |---|---|---|---|
  | `usb.block_storage` | `true` | true or false; false = every USB device works, as before P327 | owner only |
  | `usb.allow_classes` | `["01", "02", "03", "07", "09", "0a", "0b", "0e", "e0"]` | 2 to 16 classes, two lower-case hex digits; must keep 03 and 09; never 00, 06, 08 or ff | admin |
  | `usb.allow_ids` | `[]` | 0 to 32 IDs `vvvv:pppp` (lower-case hex): their vendor-specific interfaces are allowed (storage stays blocked) | admin |

- Tests: `tests/test_thinclient_usb.py` (the rule, the kernel's lists, the system stick, the new-stick window, udev,
  the desks, the settings, the report, the units); the virtual-PC case `usb-block` (an extra USB stick is no disk in
  the session, the system stick works).

### Setup checklist

1. Nothing to set: the block is on by default in every image from P327.
2. A company that needs another class adds it to `usb.allow_classes` in the signed settings (webcams, 0e, are in the
   default since 22 December 2026; a company that does not want them leaves 0e out of its list);
   a signature token that is vendor-specific gets its ID in `usb.allow_ids` (read it from the report's blocked list).
3. After a new image: plug a stick into a test PC and check that it does not show, and that the report lists it.

## 20. Start, pointer speed, view-only support, sign-in reload and the version name (update after 20261220-02b4f65)

Lines of the next-build list for the thin-client update after 20261220-02b4f65 (owner, 21 December 2026). None of
them adds a text a person sees. None adds a setting: the owner asked for the pointer speed fixed in the image, and the
others have no number to set.

### 20.1 The start no longer waits for the logo

- **Workflow:** at every start the logo still comes together (`start_screen.seconds`, default 4, range 1 to 10,
  unchanged), but the thin client looks for the page it is to open (the Desk, the Wi-Fi page or the approval page)
  from the first moment and opens it as soon as it is ready, even before the logo is complete. On a slow network the
  logo keeps playing as before, with the same messages at the same moments.
- **Logic:** owner, 21 December 2026: "are you holding up booting to let user see the logo animation?", then "yes" to
  putting the change on the list. Before, `go()` ran only after the animation (about 4.9 s every start). This changes
  the agreement of 7 December 2026 ("the logo comes together ..., then the page the kiosk is to open follows"): the
  logo no longer has to finish first. The messages under the logo ("Starting", "Waiting for the network",
  "Getting your options") still wait until the logo is complete, and "Waiting for the network" still shows 8 seconds
  after that, so a start that is not ready looks as it did.
- **Code:** `rootfs/usr/share/thinclient/pages/start.html` (`go()` at load; `say` holds a message until `logoDone`).
  Test: `tests/test_thinclient_start_screen.py`.

### 20.2 Pointer speed a quarter step up, mice and touchpads

- **Workflow:** nothing to set. Every mouse and touchpad moves the pointer faster than libinput's default.
- **Logic:** owner, 21 December 2026: "the mouse is bit slow. its too much to build a setting in TC what we do instead
  is increase the mouse speed by lets say 25%", and touchpads too ("both"). Fixed in the image, no setting, as the
  owner asked. libinput's speed runs from -1 to 1 and is not a percentage; 0.25 is a quarter step up from its default
  0, with its adaptive acceleration kept (a flat profile would give exactly 1.25 times but no acceleration). Before,
  mice kept libinput's defaults ("Mice are never set here") and touchpads set only tap and scroll (P247).
- **Code:** `rootfs/usr/share/thinclient/sway/config` (`input type:pointer pointer_accel 0.25`,
  `input type:touchpad pointer_accel 0.25`); `tctouchpad` never sends `pointer_accel`. Test:
  `tests/test_thinclient_sway.py`. Whether 0.25 feels right is checked on a real PC.

### 20.3 Support sessions are view-only

- **Who may view** is the owner's list in the business system from the next image on: sections 32 and 33.

- **Workflow:** unchanged for the person (Allow or Decline, the banner, End now). The administrator sees the screen
  and cannot type, click or paste into it, whatever viewer is used.
- **Logic:** owner, 21 December 2026: "only the screen is shared. remote admin can't operate or execute any commands
  in the remote session. thats the baseline", then "yes. add this item to next build". Before, sway gave wayvnc
  screen capture and input, so an accepted session let the viewer type and click. Enforced on the thin client, so it
  does not rest on the viewer's own view-only switch.
- **Code:** `rootfs/usr/local/sbin/thinclient-vnc` starts `wayvnc --disable-input` ("Disable all remote input",
  wayvnc `src/main.c`; present in 0.9.1, the version in Debian 13, checked 21 December 2026 against
  packages.debian.org and the upstream tag): wayvnc binds no seat, virtual pointer, virtual keyboard or clipboard.
  Test: `tests/test_thinclient_consent.py` (`ViewOnly`). The image test: an accepted session where the viewer types
  and clicks and nothing reaches the thin client.

### 20.4 The sign-in page reloads itself once when a part fails to load

- **Workflow:** nothing to do the first time. If the sign-in page stops because one of its parts did not load (seen
  on a laptop whose network came up late), it loads again by itself, once, with no text. If it fails again, the page
  shows **"The sign-in page did not load. Check the network, then press Try again."** with a **"Try again"** button
  (agreed, 22 December 2026, Table 8): the person checks the network and presses it; the page loads again, and shows
  the same text if it fails once more. A page that loads shows the sign-in page as before.
- **Logic:** owner, 21 December 2026: "yes" to putting it on the list. Seen on the second start of v1.13:
  "Failed to fetch dynamically imported module: .../flow/stages/identification/chunks/....js"; the file loaded a
  moment later. Once per sign-in: a mark in the tab's session storage, cleared when the page is opened afresh and kept
  across the reload it makes, so a part that fails again shows the agreed text instead of reloading (no loop); "Try
  again" reloads with the mark kept. The text covers the whole page (the page itself is broken), its styles inline. Only the sign-in
  service's flow pages (`/if/flow/...`), top frame, and only the page's own parts (same origin).
- **Code:** `rootfs/usr/share/thinclient/consent-extension/signin-reload.js` (page world, document start) and its
  entry in `manifest.json`; no new permission. Test: `tests/test_thinclient_consent.py` (`SignInReload`).

### 20.5 The version name: "v1.13", not "v1.13 test"

- **Workflow (release step):** before signing the update's list, the release script adds the new build to a copy of
  `versions.txt` (`tcshort.py add <build ID> --list <copy>`), signs with `stick_manifest.py ... --release --versions
  <copy>`, and checks the signed list with `stick_manifest.py --out <dir> --version <build ID> --check-short <list
  folder>` after signing, on the release stick's list and before publishing. After the release the line is committed
  to `integrations/thinclient/versions.txt` with the release record.
- **Logic:** owner, 21 December 2026: "the version-name fix: in next build". The release of 20261220-02b4f65 signed
  its list before its line was in `versions.txt`, so every PC showed "v1.13 test". Its line is now in the list
  (`20261220-02b4f65 v1.13`), so images from this update name it v1.13. `--release` refuses (writes nothing) a
  version that is not in the list; `--check-short` refuses a list without `short`, with "v1.N test", for another
  version, or (with `--versions`) with another number than the list gives. Whether PCs already on 20261220-02b4f65
  correct their name without a new update: not checked.
- **Code:** `integrations/thinclient/versions.txt`; `stick_manifest.py` (`release_short`, `short_problems`,
  `check_short`, `--release`, `--check-short`). Test: `tests/test_thinclient_menu.py` (`ShortNumbers`).

### 20.6 Texts agreed for this update (owner, 22 December 2026)

Agreed by the owner on 22 December 2026 ("agree all eight screens and option a"); Table 3 is option B (a short text,
no mirrored picture); Decision 3 option a: only `install.cmd` takes the 33 GB and the 60 GB from Windows. They replace
the `TEXT_PENDING_OWNER` markers of 21 December 2026 (none is left).

| Where | Situation | Text | What the person can do |
|---|---|---|---|
| Windows installer (Table 1) | the PC can run desks, no room yet, C: can give 33 GB (setup, upgrade, or the same version) | "Desks need 33 GB on this disk. Take 33 GB from Windows (C:) for them? Type 1 for yes, 2 for no" | 1 or 2 |
| Windows installer (Table 1) | C: cannot give 33 GB | "Windows (C:) cannot give 33 GB for desks: the thin client runs without desks." | none; setup carries on |
| Windows installer (Table 1) | the PC cannot run desks | no question, no text | none |
| Windows installer (Table 1) | same version, answer 1 | "Shrinking C: by <n> MB", then "Done. Restart the PC: the desks are set up at its next start." | restart |
| Windows installer (Table 1) | same version, answer 2 | "This PC already has version <v>: nothing to do." | none |
| Windows installer (Table 2) | a desktop that passes the checks, no build room, C: can give 60 GB | "This PC can also be a build machine for your organization when nobody is using it. It needs 60 GB on this disk. Take 60 GB from Windows (C:) for it? Type 1 for yes, 2 for no" | 1 or 2 |
| Windows installer (Table 2) | C: cannot give 60 GB (after the desks' 33 GB, if taken) | "Windows (C:) cannot give 60 GB for the build machine: it is not set up on this PC." | none |
| Windows installer (Table 2) | a laptop, or the checks fail | no question, no text | none |
| Windows installer (Table 2) | same version, answer 1 | "Done. Restart the PC: the build machine is set up at its next start." | restart |
| Windows installer (Tables 1, 2) | shrinking fails | "It did not work. Nothing was changed." + "Run install.cmd again, or tell IT." | run again, or tell IT |
| Second monitor (Table 3) | 8 to 15 GB, the PC otherwise runs desks | "A second desk needs 16 GB of memory in this PC. Ask IT." | unplug the monitor, or ask IT |
| Second monitor (Table 3) | the PC cannot run desks at all | "This PC can run one desk only." | nothing |
| Second monitor (Table 3) | next to Windows (24 December 2026) | no text | nothing |
| Second monitor (Table 3) | the PC already runs its most desks | "This PC already runs all the desks it can." | nothing |
| Second desk (Table 4) | unchanged, agreed 17 to 19 December 2026 | "Desk 2: press any key on the keyboard for this screen.", "Then this desk shows its approval code.", "Desk 2: plug in a keyboard and mouse for this screen.", "Desk 2 is starting…", "Desk 2 could not start. The other desks keep working. Restart the PC, or tell IT." | as before |
| Sign-in page (Table 8) | a part fails to load the first time | nothing: the page reloads itself once | wait |
| Sign-in page (Table 8) | it fails again | "The sign-in page did not load. Check the network, then press Try again." and a "Try again" button | press Try again |

The numbers in the installer's texts come from its parameters (`-SwapGB` 32 + 1, `-BuildVmGB` 60) and the second
monitor's from `host.second_desk_memory_gb` (16): with the defaults the screen shows exactly the agreed text.

**Memory compression without a new package (Decision 9).** zram is set up with `zramctl` (Debian 13: `/usr/sbin/zramctl`
in `util-linux`, an essential package in every image; checked 22 December 2026 on packages.debian.org), `mkswap`,
`swapon` and `losetup` (also `util-linux`) and `cryptsetup` (`cryptsetup-bin`, already in `CORE_PACKAGES` since
P194); the `zram` kernel module is in `drivers/block`, which `drop_module_dirs` does not drop. No package was added
(`thinclient.py` `CORE_PACKAGES` unchanged on this update).

## 21. The stick's start screen from power-on, and desk room made by the stick (update after 20261220-02b4f65)

The desk room made by the stick (section 21.2): **Replaced (owner, 23 December 2026; removed from the image in the update after v1.14):** see section 27, "A thin client alone, or Windows with our Windows client". This part is kept as the record of what was built; its code is at the tag `archive/tc-next-to-windows-20261223`. The line "Set up desks on this PC" and its texts are gone:
it was only ever offered on a PC installed next to another system.

Two lines of the next-build list (owner, 21 December 2026); their screens were agreed on 22 December 2026 ("agree all
eight screens and option a": Tables 5 and 7 and Decision 4).

### 21.1 "Press Space for the start menu" from the first second (P330 follow-up)

- **Workflow:** a stick's start shows **"Starting the thin client… Press Space for the start menu"** from the start-up
  image's first step, through the image check (about 25 s on the Lenovo V15 G4, where the screen was blank before),
  and for `boot_menu.stick_seconds` (default 3, 0 to 10) after it. A Space counts as soon as the PC's keyboard is
  ready (a Space held down counts once the keyboard is found): the start menu opens right after the check. Without a
  Space the screen then shows **"Starting the thin client…"** until the approval, Wi-Fi or sign-in page. No keyboard:
  as no Space. A check that refuses the system shows its texts as before ("The system in slot … was not started" and
  the stick lines), on a cleared screen.

  | Situation | Text shown | What the person can do |
  |---|---|---|
  | From the first second, through the image check | "Starting the thin client… Press Space for the start menu" | press Space |
  | Space before the keyboard is ready | the same line; a Space counts once the keyboard is ready | wait |
  | Space pressed | the start menu | pick a line |
  | No Space, 3 s after the check | "Starting the thin client…" until the next page | wait |
  | No keyboard | as no Space | wait |
  | The image check refuses the system | unchanged texts | as before |
- **Logic:** owner, 21 December 2026 ("ok"), replacing the 3-second window agreed on 20 December 2026 (P330): the
  Lenovo's stick journal showed ~25 s of blank screen during the image check, the prompt for 3 s, then ~26 s blank,
  and "no Space within 3 s" on both tries. The image check's own line ("Image check, slot A: …", an internal name) is
  no longer written to the screen: it goes to the kernel log (the journal kept on TC_DATA) and to a serial console
  when the start line names one (the virtual PC's test rounds read it there). The screen is shown only where the
  running system's screen is: a line with `tc_slot=` and `tc_keywait=` above 0, never with `tc_mode=`, `tc_menu=`,
  `tc_desk` or `tc_route=desktop`.
- **Code:** `rootfs/etc/initramfs-tools/scripts/init-top/thinclient-start-key` (new: draws the line, a background
  helper reads the keyboard with busybox's `read -s -n 1 -t 1`, redraws every second, and on Space writes
  `/run/thinclient-start-key.space`, kept into the running system), `init-bottom/thinclient-start-key` (new: ends the
  helper before the running system starts), `rootfs/usr/lib/live/boot/0031-thinclient-verify` (`Tc_log`,
  `Tc_screen_free`), `rootfs/usr/local/sbin/thinclient-start-key` (`EARLY`, `WAITING`, `draw`, `space_within(tick=)`),
  `customize.sh` (the two steps executable). Tests: `tests/test_thinclient_start_key.py` (`FromTheFirstSecond`,
  `WhenItShows`), `tests/test_thinclient_verify.py`.
- **Not proven on a real PC yet:** how soon a laptop's own keyboard and a USB keyboard answer in the start-up image,
  and whether the console font draws "…" (the start-up image has no font of its own; the running system's line had
  the same character).

### 21.2 Desk room made by the stick on PCs installed before v1.13 (P281 extension)

- **Workflow:** an admin starts the PC from a stick and picks **"Update the installed thin client from this stick"**.
  On a PC installed next to Windows that can run desks (processor cores, memory, virtualization, graphics for two
  monitors; the monitors connected are not counted) but has no desk room (no `TC_DESKS`) and no 1 GB free on its
  disk, the update is followed by **"Making room for desks…"**: the thin client's own data partition (TC_DATA,
  4 GB) gives its last 1 GB to `TC_DESKS`; Windows is not touched. Done: the usual end text ("Done. The new version
  starts at the next restart. Press Enter to restart.", or the "restarted twice" one). Not done: **"The thin client is
  updated. Desks could not be set up on this PC; it runs one desk. Press Enter to restart."** When the stick and the
  installed thin client have the same version, the stick's menu offers **"Set up desks on this PC"** instead (after
  "Check this PC"), which does only the room and ends with its own texts (owner, 22 December 2026, "yes, agree all four
  texts"): **"Done. The desks are set up at the next restart. Press Enter to restart."** or **"Desks could not be set up
  on this PC; it runs one desk. Press Enter to restart."** Elsewhere nothing extra is shown.

  | Situation | Text shown | What the person can do |
  |---|---|---|
  | Desks possible, no room, no free space: after the copy | "Making room for desks…" | wait |
  | Room made | the usual end text | Enter |
  | Room not made, update done | "The thin client is updated. Desks could not be set up on this PC; it runs one desk. Press Enter to restart." | Enter |
  | The PC cannot run desks, or has the room | nothing extra | as before |
  | The update itself fails | "The update did not work. The installed thin client was not changed. Press Enter to go back." | Enter |
  | "Set up desks on this PC": room made | "Done. The desks are set up at the next restart. Press Enter to restart." | Enter |
  | "Set up desks on this PC": room not made | "Desks could not be set up on this PC; it runs one desk. Press Enter to restart." | Enter |
- **Logic:** owner, 21 December 2026: "no. add this functionality to stick updates instead", then "A it is" (the room
  from TC_DATA, 4 GB -> 3 GB, when the disk has no free space; this changes the agreement of 20 December 2026, where
  the 1 GB came from free space or from shrinking Windows). Decision 4 (22 December 2026): PCs next to Windows normally
  update over the network and a stick of the same version showed no update line, so the room has its own line at the
  same version. Facts of 21 December 2026 (Lenovo V15 G4): TC_DATA 4083 MB, 1527 MB in use (two versions 710 + 704 MB,
  journal 48 MB, an older copy 65 MB). The steps (`tcdeskroom`):
  1. **Looked at, nothing changed if any fails:** both copies of the partition table whole and the same; the TC_DATA
     partition is the one the menu found (its name and where it starts; a start the kernel does not tell is refused),
     not mounted and held open by the stick alone (`O_EXCL`, until the partition table is written, so nothing can mount
     it meanwhile), of the type the installer gives it (systemd-boot's XBOOTLDR since P305, or a basic data partition
     with P296's hidden and no-letter attributes: Windows mounts neither, so a Windows resumed from Fast Startup cannot
     write an old copy of it back), FAT32 by its own boot sector (and `vfat` by lsblk), its backup boot sector in the
     reserved sectors, its two FATs the same, passes `fsck.fat -n` (a dirty bit from a PC switched off, and a
     free-cluster count, are accepted); no `TC_DESKS` and no 1 GB free; the clusters in use plus
     `host.desk_room_margin_mb` fit in what TC_DATA keeps; no cluster beyond the new end is in use by no file. Every
     file's SHA-256 is taken.
  2. **TC_DATA made smaller in place:** each cluster in use beyond the new end is copied to a free one before it and
     read back from the disk itself (the kernel's cached copy dropped first, `BLKFLSBUF`, so a failing or fake-capacity
     disk is caught); then the files, folders and the first folder are pointed at the copies; the old clusters are
     freed last. At every moment every file reads the same. A stop part-way leaves clusters in use by no file (the
     copies, or the old clusters), whose chain may end in a cluster of a live file; `fsck.fat` frees them one by one,
     and so does the next run of this step: when `fsck.fat -n`'s only finding is such clusters ("Reclaimed ... unused
     clusters") and the stick's own walk finds them too, they are freed and logged, then the step runs again. (A stop
     between the two FATs' copies of one sector, or between the boot sector and its backup, is refused at the next
     run, nothing changed; a disk check repairs it.) Then every file's SHA-256 is compared, read again from the disk,
     and `fsck.fat -n` runs again, and only then is the file system's size lowered. Its ID (`tc_data=` on the start
     lines), label and files do not change. A refusal after anything was changed counts as a failure, never as
     "nothing was changed".
  3. **The partition table:** TC_DATA's entry ends 1 GB earlier (type, ID, name, attributes unchanged), `TC_DESKS` (a
     Linux data partition, whole MiB) takes the room; both copies, the backup first. The kernel is told (`partx`) and
     `TC_DESKS` gets ext4; if that last part does not work, the PC makes the file system at its next start
     (thinclient-host does so for a `TC_DESKS` without one).
  A failure in steps 2 or 3 leaves the files as they were (checked) and shows the "could not be set up" text. Only
  PCs next to Windows (TC_DATA with the slots as folders) are concerned; a PC with the stick's layout on its disk has
  its free space after its partitions.
- **Setting:** `host.desk_room_margin_mb`, default 512, 256 to 2048: how much more than TC_DATA's files must still fit
  in what TC_DATA keeps (room for the next versions' growth). The stick reads it from its own applied settings, else
  the default.
- **Code:** `rootfs/usr/local/lib/thinclient/tcdeskroom.py` (new: `Fat32` with `walk`, `hashes`, `relocate`,
  `shrink`, `drop_cache`, `lost`, `free`; `read_table`, `write_table`, `plan`, `needed`, `windows_leaves_alone`,
  `make_room`, `fsck_fine`, `fsck_state`), `rootfs/usr/local/sbin/thinclient-menu`
  (`SETUP_DESKS`, `MAKING_ROOM`, `ROOM_FAILED`, `DESKS_DONE`, `DESKS_FAILED`, `can_run_desks`, `room_wanted`, `make_desk_room`, `do_update`,
  `do_desks`, `lines`, `facts`), `tchost.DESKS_PART_MB` (1024), `tcsettings.py` (`host.desk_room_margin_mb`). Tests:
  `tests/test_thinclient_deskroom.py` (real FAT32 images from mkfs.vfat checked by fsck.fat, real tables from sgdisk;
  one and eight sectors per cluster, 512-byte and 4K sectors, long names, a stop part-way and the run after it),
  `tests/test_thinclient_menu.py`.
- **Not proven on a real PC yet:** the whole step on a PC next to Windows (the Lenovo V15 G4 is the first), and how
  long the move takes there. A later Windows `install.cmd` Upgrade still makes a TC_DATA under 4 GB that sits right
  after C: 4 GB again by taking about 1 GB more from C: (its P222 step; `TC_DESKS` is not touched by it).

## 22. The PC's clock next to Windows, and the time from our server

Found 21 December 2026 on a laptop with the thin client installed next to Windows: its report lines were stamped about
5.5 hours ahead (IST is UTC+5:30). The owner, 21 December 2026: "detect and correct time to local in next update"; the
approach was agreed with the owner on 22 December 2026 (below). No screen and no text: nothing a person sees changes,
except that the time is right.

### Workflow

- **Day one (the company's administrator):** nothing to do. The default wait for the internet time (30 seconds) suits
  an office whose network lets the internet time through. Where it is blocked, a shorter wait can go into the company's
  settings profile (`"clock": {"server_wait_seconds": 10}`, 5 to 600) and be signed with `sign_settings.py` as any
  other setting.
- **Every start (nobody does anything):** before the network comes up, the thin client looks at the PC's own disks.
  With Windows on them it reads the PC's hardware clock as local time, as Windows keeps it; without Windows it reads it
  as UTC, as before. Once the network is up, the usual internet time corrects the clock; if it has not arrived within
  `clock.server_wait_seconds`, the clock is taken from our own server.
- **Back in Windows:** Windows finds its clock as it left it. The thin client never writes the hardware clock on a PC
  with Windows.
- **Exceptions:** no internet time and no answer from our servers for about five minutes: the clock stays as the
  hardware clock gave it, and the support report says so.

### Logic

- **Windows present: the hardware clock is local time, read and never written** (agreed 22 December 2026). Windows
  keeps the hardware clock in local time and changes it at its own time sync; a thin client that wrote UTC into it
  (the kernel's 11-minute copy, which systemd-timesyncd turns on when it is in UTC mode) would leave Windows' clock off
  by the zone's offset. "Windows present" means a partition on one of the PC's own disks (not removable, not USB) that
  is a Microsoft reserved or Windows recovery partition, or holds NTFS or BitLocker. It is checked at every start,
  so a stick started on a Windows PC is covered as well as an install next to Windows.
- **The thin client only: UTC, as before** (agreed 22 December 2026). Such a PC keeps the hardware clock in UTC, and
  the internet time keeps it right as before.
- **The local zone is the image's time zone** (the build profile's `timezone`). A Windows set to another zone, or a
  Windows told to keep the hardware clock in UTC, starts the thin client off by the difference until the network
  corrects it.
- **Then the network at every start** (agreed 22 December 2026): the usual internet time (systemd-timesyncd, Debian's
  pool or the profile's `ntp_servers`); when it is blocked, the time our own server gives over its normal secure
  connection: the Date of an HTTPS answer from the settings file's address, the Desk's or the updates' (https only, the
  certificate checked as for any request). The clock is moved only when it is off by more than 3 seconds. A PC whose
  clock is so far off that our server's certificate is not yet or no longer valid cannot use this step; the internet
  time still corrects it.
- **One setting:**

  | Setting | Default | Range | Who may change it |
  |:--|:--|:--|:--|
  | `clock.server_wait_seconds` | 30 | 5 to 600 | the company's administrator, in the signed settings |

  Thirty seconds lets the internet time arrive on a slow start (Wi-Fi, DHCP) before our server is asked.
- **Older images:** the setting stays out of the signed file at its default, so images built before it take the file.
- **What it replaced:** before, every PC read the hardware clock as UTC (no `/etc/adjtime`), and when the internet time
  was blocked nothing corrected it.

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/lib/thinclient/tcclock.py` | Windows present or not (`windows_present`, `is_windows_part`), the hardware clock read as local time (`rtc_as_local`), `/etc/adjtime`'s two texts, our server's Date (`http_date`, `server_time`, `needs_step`, `server_urls`) |
| `rootfs/usr/local/sbin/thinclient-clock` (`rtc`, `net`, `status`) | The two start steps; `status` prints Windows found or not, the mode and whether the internet time is in use |
| `rootfs/etc/systemd/system/thinclient-clock-rtc.service` | Early in every start, before `systemd-timesyncd.service` and `time-set.target` |
| `rootfs/etc/systemd/system/thinclient-clock-net.service` | After the start; nothing waits for it |
| `rootfs/usr/local/lib/thinclient/tcsettings.py` (`DEFAULTS['clock']`, `LIMITS['clock.server_wait_seconds']`, `check`, `files`), `thinclient.py` (`DEFAULTS`, `operational`, `leave_out_defaults`), `thinclient-settings` (`RESTART['clock']`) | The setting, its range and `/etc/thinclient/clock.json` (group `clock`: nothing restarts) |
| `customize.sh` | Enables both units; the image has no `/etc/adjtime` of its own |
| `thinclient-support-report` | Carries both units' lines |

The log lines ("Windows found (...): the hardware clock is local time (...) and is never written; the clock moved by
... s", "no Windows on this PC: the hardware clock is read as UTC", "the internet time is in use", "no internet time:
the clock was set from our server (...), moved by ... s") are in the support report. What systemd must keep doing is in
the register, `docs/upstream-customizations.md`, THINCLIENT-18. Tests: `tests/test_thinclient_clock.py`.

### Setup checklist

1. Nothing for the defaults. Where the office network blocks the internet time, check that the thin client reaches
   the settings file's address over HTTPS (it must anyway).
2. **On a real PC next to Windows** (not covered by the tests): start the thin client, check `thinclient-clock status`
   (over the admins' SSH) shows `"mode": "LOCAL"` and the clock matches a phone; start Windows and check its clock is
   still right; back in the thin client after more than 11 minutes, check again.
3. **On a PC with the thin client only:** `"mode": "UTC"`, the clock right.
4. **With the internet time blocked** (a test network that drops port 123): the support report says "set from our
   server" and the clock is right.

Written with AI assistance (Claude Code).

## 23. Speaker, microphone and camera; the Desk bar's clock, volume and calculator (owner, 22 December 2026)

The owner's words, 22 December 2026: "1st line: Thu, 14:05 / 2nd line: 12-Dec-26 / clicking will open small calendar /
make sure cam, mic, speaker work. we might use matrix voice calls and video conference in future / give speaker icon to
left of time / with dropdown volume ctrl with zero as mute / give calculator to the left of speaker / bring it in
Alt+tab rotation along with other apps". The Desk page's half (the bar, the calendar, the calculator) is in
`docs/guides/desk-portal.md`, "The Desk bar's clock, volume and calculator"; this section is the thin client's half.

### Workflow

1. The PC starts. `thinclient-sound` sets the level kept for this PC (or 70 the first time) on its sound card, turns the
   other playback controls (PCM, Speaker, Headphone, Front) on at 0 dB and the microphone (Capture) on, and does it
   again whenever a sound card comes or goes (a USB headset plugged in, a USB sound device the PC lends a desk).
2. The person signs in. The Desk page shows the calculator, the speaker (only when the thin client says it has a sound
   card) and the date and time before the person's icon.
3. The person moves the volume slider. The page asks the consent extension, the extension its helper
   (`thinclient-consent-host`, `{"type": "volume", "level": N}`), the helper `thinclient-sound` over
   `/run/thinclient/sound.sock`. The level applies at once and is kept on `TC_DATA` (`sound.json`), so the PC starts
   with it next time. 0 switches the card's playback off (mute).
4. A call in the Desk's chat (Matrix, in a later version) uses the camera and the microphone without Chromium's question,
   because the Desk's host and the chat's host (`media.hosts`) are in `VideoCaptureAllowedUrls` and
   `AudioCaptureAllowedUrls`.
5. The call rings before anybody has clicked in the Desk: the same hosts are in `AutoplayAllowlist` (owner, 1 January
   2027: "yes, allow it for our own pages only, build"). Every other page, in the Desk window and the Web window, stays
   silent until a click.

### Logic

- **Where the sound goes.** No sound server runs: Chromium plays to and records from ALSA's "default" card itself, so
  the kiosk user is in the `audio` group (and, as before, `video` for `/dev/video*`).
- **One card for every program at once** (28 December 2026). The fault: on the owner's laptop the Desk's browser logged
  "PcmOpen: default, Device or resource busy" four times on 28 December (19:25, 20:29, 20:33, 21:14), once 4 s after a
  Ctrl+` switch. ALSA's "default" is the card's own definition when ALSA has one (HDA-Intel and USB-Audio: shared
  through dmix), and the bare device when it has none: the image has no definition for the SOF audio DSP of newer
  laptops (`sof-hda-dsp`; no `alsa-ucm-conf`, no `/etc/asound.conf`), so there one stream at a time could play, and a
  second sound, even from the same browser, failed. Now `/etc/alsa/conf.d/60-thinclient-shared.conf` makes "default"
  shared on every card: playing through dmix on card 0, device 0 (speaker and headphones; the codec switches between
  them itself), recording through dsnoop, and "plug" around both. Playing: its shared state belongs to the group
  `audio`, mode 0660; the kiosk user (the Desk, its lock window, a call in its chat) and the Web browser's user are in
  that group, so they play at once. Recording: each user has a microphone memory of their own (`ipc_key_add_uid`,
  mode 0600, no group; review of 28 December 2026): the Desk, its lock window and a call (one user) record at once,
  but while one user records, another user's recording is refused on a card with one recording stream.
  **Limit, the owner not yet asked** (review of 29 December 2026): on a PC with one microphone, a Desk call and a
  ticked website cannot record at the same time; the second is refused; playing together works. The Windows client is
  not exclusive there (the review's note, not checked here), so the two clients differ. Which devices each may
  open is still its unit's (`DeviceAllow`): the Web window only while a site has the "Camera and microphone" tick
  (P374, unchanged); Personal none, and its own shared memory (`PrivateIPC=yes`; below).
- **The microphone "default" records from.** On an SOF laptop the built-in microphones are a recording device of their
  own ("DMIC Raw", usually device 6; `alsa-ucm-conf` names it so in `ucm2/Intel/sof-hda-dsp/HiFi.conf`), which
  "default" (device 0) did not reach. `thinclient-sound` looks every 5 seconds: while card 0 has such a device and no
  microphone is in a jack (`Headset Mic Jack`, `Headphone Mic Jack`, `Mic Jack` and the front and rear ones), recording
  uses it; with a headset in, device 0. It writes the choice to `/run/thinclient-sound/asound.conf`
  (`/etc/asound.conf` links to it; every sandbox can read that folder), and each program reads it when it opens the
  microphone: a call already running keeps the microphone it opened. It also switches the built-in microphones on
  (`Dmic0`, or `PGA10.0 10 Master` with SOF's older firmware) with the other capture controls. Without a sound server
  there is no echo cancelling for the PC as a whole: Chromium cancels the echo of what it plays itself in a call, not
  the sound of another program (a video in the Web window) coming out of the speaker; a headset avoids it.
- **Personal (Guest) has no sound, as before.** Its unit opens no sound device (`DevicePolicy=closed`, the screen
  only) and its user is not in `audio`, so a video in Guest is silent and Guest has no microphone and no camera (the
  last two as decided on 22 December 2026, above). Whether Guest gets sound is the owner's choice, still open; until
  then it stays as it is (choice B of the review of 28 December 2026). A build of 28 December (bd3df34d4) that gave
  Guest playing was taken back the same day, before any image carried it.
- **Known limit of the shared sound** (review of 28 December 2026). dmix keeps the mix of everything being played in
  shared memory of the group `audio`, and the Web browser's user is always in that group (its unit), with a ticked site
  or without one; `DevicePolicy=closed` does not hide it, as it lies in that memory, not behind the device. A web page
  cannot reach it; a program that broke out of the Browser's sandbox could hear what the Desk plays, with or without a
  ticked site; never the microphone (each user has a microphone memory of their own, the repair of the second review,
  28 December 2026, and the recording device needs the tick). The group stays: taking it away would make a new tick
  work only after the Browser's next start (against "within a minute", P374). Personal shares no memory with anyone
  (`PrivateIPC=yes`).
- **Limit of the tick** (review of 29 December 2026):
  - While any site has the "Camera and microphone" tick, the whole Web browser can reach the sound cards and the
    cameras (`WEB_DEVICES_MEDIA`: `char-alsa` and `char-video4linux`, one device list for the browser's unit,
    `web_media_dropin`, P374). Chromium still refuses the microphone and the camera to every site that is not ticked
    (seen in the virtual PC, below).
  - An unticked site is silent only while no site at all is ticked: with another site ticked, its sound is heard (case
    4 in the virtual PC, below).
  - The tick covers every subdomain of the ticked site's addresses: each host becomes `https://[*.]host` in
    `AudioCaptureAllowedUrls` (`web_media_urls`).
  - The cameras follow the same rule: `VideoCaptureAllowedUrls` is the same list, with `VideoCaptureAllowed` false, as
    the microphone.
  - A ticked site can show another site inside its page and hand its microphone and camera on to it (Chromium asks
    for the top page's permission when the page lets a frame use them; Chromium's behaviour, not tried here).
- **Unused shared sound memory goes at every kiosk start** (review of 29 December 2026): `thinclient-sound clear`
  (`ExecStartPre` of `thinclient-kiosk.service`, as root, never blocking) removes the shared sound's memory and
  semaphores nobody is attached to (keys 5678293 and 5678294 for playing; 5678300 plus each user's number for the
  microphones; `tcsound.clear_ipc_orphans`). It clears what a program that ended badly left, and a microphone key
  taken by another program, which would otherwise hold the Desk's microphone until a restart. Memory a program is
  attached to stays; the Web unit has no `RemoveIPC=` (it shares the sound).
  - On a PC without desks: the PC's own card.
  - In a desk VM: the desk's own card. Desk 1 has the PC's own sound as an emulated Intel HD Audio card (QEMU's
    `-audiodev alsa` with `hda-duplex`: speaker and microphone); QEMU scales the desk's sound by the desk's own level
    before it reaches the PC's card (its mixing engine; its ALSA output has no volume of its own), so each desk sets its
    own level on its own card. Desks 2 and up have sound only from a USB headset or speaker on their seat, which the PC
    lends them whole (as before, P281); the level then applies on that device inside the desk.
  - The PC under its desks keeps its card at its own stored level (70 until set; nobody sets it from a page there).
- **The level is kept per PC**, across restarts. On `TC_DATA` when the data partition is mounted; otherwise in memory until the next start. A desk keeps its
  own on its own data disk.
- **Drivers.** Before 22 December 2026 the default profile left out all of `kernel/sound` and
  `kernel/drivers/media/usb`, so no PC and no desk had a speaker, a microphone or a webcam driver (and `thinclient-host`
  gave desk 1 no sound card at all: it does so only when `/dev/snd` exists). Now only the USB TV tuners are left out;
  the PCs' own sound (HDA), USB headsets (`sound/usb`) and USB webcams (`media/usb/uvc`, `gspca`) stay. A profile that
  sets `drop_module_dirs` itself must leave them out of its list too.
- **Laptop built-in microphones** (owner, 22 December 2026: "go as recommended"). Most Intel laptops from about 2020,
  and some AMD ones, record from their built-in microphones through the audio DSP (Intel's SOF, AMD's ACP), whose
  drivers are under `sound/soc` and which loads its firmware from Debian's `firmware-sof-signed`. Until this change
  `sound/soc` was left out and that firmware was not in the image, so such a microphone had no driver. Now
  `sound/soc` (with `sound/hda/ext` and the SoundWire bus in `drivers/soundwire`, never left out) stays and
  `firmware-sof-signed` is in the default `firmware_packages`. Size, measured from Debian's packages (not from a
  built image; Debian 13's kernel 6.12.117 and `firmware-sof-signed` 2025.01-1): the drivers under `sound/soc` are
  3.6 MB (181 modules, already compressed); the firmware is 35 MB as files, 290 different ones, about 9 MB compressed;
  so about 13 MB more in the image, estimated, not checked on a build.
- **USB cameras work on the PC itself** (owner, 22 December 2026, "yes"): video class `0e` is in the default
  `usb.allow_classes` (section 19), replacing the line of the USB table of 20 December 2026 that blocked them; the
  webcam's microphone (audio class `01`) works as before. ~~A desk never gets a webcam: a desk takes a USB device only
  whole and only when every interface is sound, HID, smart card or Bluetooth (`tcusb.DESK_CLASSES`), and a webcam has
  a video interface.~~ (Replaced 27 December 2026: a USB camera goes to the desk of its seat, whole, with its
  microphone; section 14.3.)
- **Chromium.** The Desk's browser: `VideoCaptureAllowedUrls` and `AudioCaptureAllowedUrls` list the Desk's host and
  the hosts in `media.hosts` (the chat's host), each exactly (`https://<host>`, no `[*.]`). Each host in `media.hosts`
  must be one of ours: the Desk's host or under one of `allowed_hosts` (else the signed file is refused). Review of
  22 December 2026 (within the owner's "our own sites"): before, every allowed host with its subdomains had them, which
  reached any site under our domains. Any other page that can open at all still asks the person (the kiosk may not
  show Chromium's question, so a chat on a host not listed has no camera). This changes P235's "ask first" ("no page gets the camera without the person's yes"; until
  15 December 2026 for the enrolment page's QR code), kept by the owner on 22 December 2026 ("yes"). The Web window (government sites) and Personal are unchanged: no camera, no
  microphone (`AudioCaptureAllowed`/`VideoCaptureAllowed` false in the Web window).
- **No package is added.** ALSA's library (`libasound.so.2`, already there for Chromium and QEMU) is called through
  `ctypes`; `alsa-utils` (amixer, alsactl) is not in the image.
  The shared sound adds none either: dmix and dsnoop are part of ALSA's library. A sound server (PipeWire with
  WirePlumber and `alsa-ucm-conf`) was compared and left for later, when screen sharing needs it (see the decision log,
  28 December 2026).

### Code

- `rootfs/usr/local/lib/thinclient/tcsound.py` (the level, the mixer, the store, the watch; since 28 December 2026
  `Share`: `dmic_device`, `mic_plugged` (`Jacks`), `mic_device`, `asound_conf`, `write_asound`),
  `rootfs/etc/alsa/conf.d/60-thinclient-shared.conf` (the shared "default"), the link `/etc/asound.conf` (made in
  `customize.sh`), `thinclient-sound.service` (`RuntimeDirectory=thinclient-sound`),
  `rootfs/usr/local/sbin/thinclient-sound` (`serve`, `apply`), `rootfs/etc/systemd/system/thinclient-sound.service`
  (enabled in `customize.sh`; the kiosk user joins `audio` there).
- `thinclient-consent-host` (`volume_answer`), the consent extension's `background.js` (`volumeWaiters`, the Desk's
  origin only) and `content.js` (`thinclient-volume-ask` / `thinclient-volume` with the page).
- `tcsettings.chromium_policy` (`VideoCaptureAllowedUrls`, `AudioCaptureAllowedUrls`); `thinclient.py`
  `DEFAULTS['drop_module_dirs']`, `MODULE_DIR` (a `kernel/sound/...` folder may be named).
- Settings: `media.hosts` (default `[]`: the Desk's host only; at most 10 host names, each exactly, each one of ours;
  in the signed file, set by the company's administrator; left out of the file while empty; a change rewrites the
  kiosk's policy, group `kiosk`, so the kiosk starts again) in `tcsettings` (`DEFAULTS['media']`, `media_errors`,
  `media_urls`) and `thinclient.py` (`DEFAULTS`, `operational`, `leave_out_defaults`). `DEFAULT_LEVEL` (70) and the
  microphone's level (80) are constants in `tcsound.py` for now.
- Tests: `tests/test_thinclient_sound.py` (levels, mute, the store, a card that comes later, the helper, the
  extension's check, the drivers and the laptop microphones' driver and firmware, the policy; `SharedSound`: the shared
  "default", the file every sandbox reads, the SOF microphones and the headset, Personal without any sound device);
  a trial in a throwaway virtual PC on the build machine (28 December 2026; the 20261224-39b87bb image's kernel,
  ALSA and Chromium 156, read-only, QEMU's Intel HD Audio with `hda-duplex`, the speaker recorded to a file): before the
  change the bare device took one stream and refused the second ("Device or resource busy"), and Personal's user
  opened no sound at all (as it still does); with it, four programs as three users (kiosk twice, the Web browser's
  user, and, for that trial only, the personal profile's user given the group `audio`) played at once for 8.2 s and
  all four tones were in the speaker's recording together, while the kiosk and the Web browser's user recorded at the
  same time (that first design shared the microphone through the group too; since the repair a second user's
  recording is refused); four headless
  Chromiums (the Desk with a call's microphone, a second kiosk window, the Web window with its microphone, a fourth
  user, as above) played together for 10.3 s, both microphones live, no "PcmOpen" error; the link to the missing
  file left "default" working; a microphone file naming device 6 was read (recording then failed on that card, as it has none). Not tried
  there: the units' device lists (no systemd in that trial), an SOF card, a jack;
  two more trials in the same kind of virtual PC (28 December 2026), now with systemd and the branch's real units
  (copies of the Web and Personal units that keep every sandbox line; Intel HD Audio, then a USB sound device plugged
  in and pulled through QEMU's monitor):
  - the Web window without a tick opens no sound ("Operation not permitted"); with the tick set while it is open, the
    next try plays and records; ticked at its start, it plays and records; with the tick taken away, the stream
    already open goes on and the next one is refused. The kiosk played for 30 s alongside;
  - Guest: playing and recording refused at once ("Permission denied"); its browser's tone page keeps running (no
    hang) and its microphone gives "Requested device not found" within about 35 ms; Guest sees none of the other
    users' shared memory (`PrivateIPC=yes`) and its browser still starts;
  - `thinclient-sound` restarted while two users play: both go on, no gap; the microphone file stays;
  - a USB headset put in, pulled and put back while two users play on the built-in card: both go on;
  - started without any card: playing fails at once (67 ms, no hang); a USB card plugged in plays for both users; pulled
    while playing, both streams end with "No such device" (no hang); put back, both play again;
  - recording, after the repair: one user (the Desk, a call, its lock window) records twice and plays at once; while
    the Desk records, a ticked site's recording is refused ("Device or resource busy") and its playing goes on; while
    a ticked site records, the Desk's recording is refused, and once the site stops, the Desk records again. The
    playing memory belongs to the group `audio` (mode 660), each microphone memory to its own user (mode 600).
  then the full virtual PC (29 December 2026; the test stick of 20261224-39b87bb with these files laid on, checked by
  their SHA-256 inside the running PC; the real kiosk and Web window with a stand-in Desk and two sites, the first
  ticked):
  - a Desk call (tone and microphone) while the ticked site plays in the Web window: both play, the call's microphone
    is live, the playing memory has both users and the Desk's microphone memory is its own, no "PcmOpen" error;
  - locked and unlocked during that call: the call's microphone stays live and both sounds go on, no "PcmOpen"
    error; a second microphone in the Desk after unlocking is live too;
  - the ticked site records alone; the Desk's microphone meanwhile is refused ("Could not start audio source", the
    limit above, the owner not yet asked); an unticked site's microphone is refused ("Permission denied"); once the site stops, the Desk
    records again;
  - the same PC with "default" as the bare device (as the SOF laptops had it before): the second sound fails with
    "PcmOpen: default, Device or resource busy", the owner's fault. A second microphone in the same browser works
    there too (the browser shares one recording): for case 2, not shown that it could fail on a virtual PC.
  and again in the full virtual PC with the cleanup at the kiosk's start (29 December 2026; the same stick, the gate
  on every laid-on file including `thinclient-profile-ctl`, the run `integrations/thinclient/testing/sound/sound-run.sh`):
  - cases 1 to 3 as above, the same results (case 3's refusal of the Desk is still the limit above, the owner not yet
    asked); the start page's pick is in the journal ("the start page chose work");
  - case 4, a video with sound on an unticked site: with no site ticked it is not heard (the Web window has no sound
    device; "PcmOpen: default,Operation not permitted"; the card plays nothing); with another site ticked it is heard
    (the card plays, owned by the Web browser's user). In both, the page itself reports the video as playing: the site
    cannot tell;
  - case 5, a stand-in for desk 1's QEMU (no desk runs: its users open ALSA's "default" as QEMU's ALSA sound does):
    desk 1's user plays and records at once while the Desk and the Web window play; desk 2's user (not in the group
    `audio`) is refused both ("Permission denied"); given the group for one command, it plays, so the group is what
    keeps desk 2 off the PC's card;
  - case 6, a microphone key of the kiosk's user left behind by another user (no one attached): the Desk's microphone
    is refused ("Permission denied"); after the kiosk starts again, `thinclient-sound clear` logs the unused memory and
    semaphores it removed and the Desk records again.
  Not tried there: real desks (a third level of virtualisation; sound inside desk 1 is for a real PC);
  `tests/test_thinclient.py` (the module check with the new default).

### What only a real PC shows (not checked)

- That the PC's own card plays and records at the levels set (the card's control names vary: the volume is the first of
  Master, PCM, Speaker, Headphone, Headset).
- Newer laptops whose sound goes through the audio DSP (`sound/soc`, `firmware-sof-signed`): that the driver loads,
  that the speaker plays and that the built-in microphone records. ~~Not checked whether the default then reaches the
  built-in microphone; if it does not, making it the default is a further change for the owner.~~ (28 December 2026:
  "default" now records from Intel's "DMIC" device while no headset is in; on the owner's laptop still to be tried:
  the speaker and the headphones, two sounds at once, a call while the Web window plays, the built-in microphones and a
  headset's microphone, and the microphone's level.) An AMD laptop whose microphones are a card of their own
  (`acp6x`, card 1) still records from card 0: not covered.
- A USB headset on a desk 2 seat: the level inside the desk, and the microphone.
- Desk 1: the PC's microphone through QEMU, and that QEMU's level follows the desk's.
- A USB webcam on a PC without desks, in a Desk call; ~~and on a PC with desks, that it stays with the PC~~ (replaced
  27 December 2026: on a PC with desks, that it works in the desk of its seat; section 14.3, its test round).
- Whether Chromium in the kiosk shows its own question for a page outside the list.

### Setup checklist

1. Nothing to set for the speaker and the microphone: every image from this change carries the drivers, the service and
   the policy.
2. Nothing to set for webcams: `0e` is in the default `usb.allow_classes` (section 19); a company without webcams may
   leave it out of its list.
3. After a new image, on a real PC: play a sound on the Desk, move the slider to 0 and back, restart and check that the
   level stayed; on a PC with desks, the same in desk 1 and with a USB headset on desk 2, and a USB webcam on desk 2's
   hub in a call in desk 2 (section 14.3).

Written with AI assistance (Claude).

## 23a. Web sites from the admin panel and LS_broadcast; camera and microphone per site; updates at once (P374; update after 20261222-b91c841)

**State:** code on branch `tc/next-1224-c` (24 December 2026), unit-tested; not yet on the test site, in an update or on
a PC. Decided by the owner, 23 December 2026: "make the allow-list in admin configuration. so they can hand managed. and
make the change quicker. like almost immediately", "yes" to the camera and microphone for Zoom; 24 December 2026: "yes to
13,14,16,17", "1-9, go as recommended", the additions on blocked addresses ("sites need to be added because of dependance
will be shown beneath the main site with an indent"; "if the site is blocked on user for want of dependent site, its
captured and shown on admin panel so admin can add it"), then "go", and "can you start building tc?". Screens agreed
24 December 2026. Written with AI assistance (Claude).

**Changed 26 December 2026:** one list for the thin client and the Windows client, with requests, three questions, file ticks per site and a never list:
[The Web app](thin-client-web.md), section 6. What follows is how the list reaches a thin client.

### Workflow

| Who | Does |
|:--|:--|
| Admin (System Manager) | opens **Websites** (until 26 December 2026 "Web sites on thin clients"), a tab of Admin (`/thin-client-web-sites`): adds a site (name, address), removes one, ticks **Camera and microphone**, adds the other addresses a site needs (**Add an address it needs**, shown indented beneath it, each with **Remove**), and presses **Save** |
| The ERP | checks the list (the same limits as the thin client), keeps it, and sends it to the settings publisher; answers "Saved. Thin clients use it within a minute." or, when the publisher did not take it, "Not saved. Nothing was changed. Try again." (nothing is kept then). An address that is not one: "This is not a web address: {text}." |
| Settings publisher (on the settings server, next to the signing key) | merges the list into the profile's settings, checks it as the thin client will, signs it with `sign_settings.py` (the key never leaves that host), publishes it with a new serial, then sends every online thin client a signed nudge |
| Thin client | on the nudge fetches the settings at once (as at start, and every `settings_interval_minutes`, 5; once nudges arrive, every `settings_safety_minutes`, 60, as a safety net), checks the signature as always, and applies it |
| Web window (the person) | nothing new on the screen. A ticked site gets the camera and microphone with no question; any other site is refused with no question, as before |
| Web window's own extension | counts the addresses a listed site's own page asked for and the policy refused: only the host name, the site, how many times and when |
| Admin | sees each such address beneath its site, indented and marked "blocked" ("↳ zoomcdn.com · blocked · needed by Zoom · 14 times, last today 10:42"), with **Add** (moves it to the site's addresses; it counts once **Save** is pressed) and **Ignore** (not shown again). The alert inbox gets one line per new address: "Zoom needed an address that is not allowed: zoomcdn.com.", linked to the page |

**Updates at once:** after an update is published (SOP [thin-client image](../sop/thin-client-image.md), step 3), the
operator runs `settings_publisher.py nudge update` on the settings server. Each PC that hears it downloads the update
straight away into its idle slot (`thinclient-stick-update`, the same checks as the daily run) and switches at its next
start. Nothing new is shown while it downloads; the existing notice "An update is ready. Restart to finish it." (Restart
now, Later; section 10) stays. With nobody signed in, the PC switches at its next start.

### Logic

| Rule | Who, when, why |
|:--|:--|
| The sites list is an admin setting on the ERP page, not a file edited by hand. Replaces editing `web.sites` in the private profile (SOP "The Web app's sites", still the way while the publisher is not installed). | Owner, 23 December 2026 (above). |
| A save is signed on the settings server by the same key and tool as every settings file; the ERP holds only the publisher's token and address (site config). | Design: the signing key never leaves the server that holds it; one signing path for everything the thin clients apply. |
| The server tells the PCs with a signed nudge (LS_broadcast) on LocalSend's UDP port of the private network. The nudge carries no settings: it only makes the PC fetch sooner. It is accepted only when its signature verifies with the settings keyring, from the private network, at most 10 minutes old, never twice, at most once every 20 s per kind. | Owner, 24 December 2026: "1-9, go as recommended" on the proposal (signed nudge on the existing port, then fetch). A forged or replayed nudge can at worst make a PC fetch what is already published. |
| Fetch at start, at once on the nudge, and every `settings_interval_minutes` (5) until the PC has heard a nudge since it started; from then on every `settings_safety_minutes` (60, 5 to 240). | P374: "Until LS_broadcast ships, the fetch stays every 5 minutes (settings_interval_minutes 5)"; the safety net covers a PC that missed a nudge. |
| Camera and microphone only for ticked sites, with no question; the rest refused with no question. The tick is a key of the `web` group (`web.media_sites`), not of each site, so an older image ignores it instead of refusing the file (P222's rule). | Owner, 23 and 24 December 2026; design for older images. |
| The Web browser's unit gets the sound and camera devices and the audio and video groups only while at least one site has the tick. | Design: no device for the sandbox that no site may use. |
| Blocked addresses: only what a listed site's own page asked for (a picture, a script, a frame, a call; never the page itself), and only a host under that site's addresses as the asker. Never an address the person typed or followed off the site; never a person's name; never a full address with its path. | Owner, 24 December 2026 (above). |
| How the counts reach the ERP: the Work session's ticket path the PC already uses for its session beats and LocalSend's transfer reports (`thinclient-profile-ctl` `work-ticket`, a POST to the Desk's address). A count is sent only while someone is signed in; it waits on the PC otherwise. | Asked to choose the existing status path (24 December 2026); this one already proves "one of our thin clients, in a Work session". |
| A 403 `tc_session_ended` (the ERP closed the session after 30 minutes without hearing from it, for example during a network cut) keeps the counts: they are sent again after the next beat (5 minutes, `tcblocked.ENDED_WAIT_SECONDS`), for at most 2 hours from the first such refusal (`ENDED_KEEP_SECONDS`: long enough for a cut and the beats that reopen the session, short enough not to carry counts of a session the ERP really ended), within the 200 addresses. Every other refusal drops them, as before. | The ERP side, 27 December 2026: its next beat with the session's own ticket reopens a session that only silence closed. |
| The Work session's beat (thinclient-profile-ctl, every 5 minutes for every open session) depends on no answer of the ERP: a refused beat (any 403, `tc_session_ended` included, or an answer it does not know, such as a new field) is dropped from the queue, the session stays open and the next beat comes as usual. Nothing of the asks, the name over the Web window or the blocked counts touches it. Checked 27 December 2026; nothing changed. | The ERP side, 27 December 2026: nothing may stop the beat while the person is signed in. |
| LocalSend announces and answers only on the private network. | Section "LocalSend" in [the LocalSend guide](thin-client-localsend.md). |

### Code

- ERP: `erpnext_drive_integrations/thinclient_sessions/web_sites.py` (the rules: addresses, ids, limits, the agreed
  texts, merging blocked counts, the alert line, the publisher's site config), `web_sites_api.py` (`get`, `save`,
  `ignore`; guest `blocked` with the Work session's ticket, at most 600 calls a minute), the page
  `www/thin-client-web-sites.html` with `public/thin_client_sessions/web_sites.js`, the tab of Admin in
  `admin_board/desk.py`; doctypes **Thin Client Web Sites** (single, changes logged), **Thin Client Web Site**,
  **Thin Client Web Address** (state Address, Blocked or Ignored). Site config `cloud_thinclient_settings_publisher`:
  `{"url": "http://<the settings server's private address>:<port>", "token": "<32 to 200 letters, digits, ._~->"}`;
  plain `http://` only to a private address (the private network's 100.64.0.0/10 included), else `https://`; no path. Without it the page shows the list but Save answers "Not saved".
  The first time the page opens it reads the list in force from the publisher (`GET /sites`).
- Settings server: `integrations/thinclient/settings_publisher.py` (`serve`: `POST /publish`, `GET /sites`,
  `GET /healthz`; `sign`; `nudge settings|update`), unit `integrations/headscale/systemd/thinclient-settings-publisher.service`
  (its own user, the token's SHA-256 as a systemd credential, private network only). Its settings, from the unit's
  environment: `PUBLISH_BIND` (a private-network address, required), `PUBLISH_PORT` (8088, 1024 to 65535),
  `PUBLISH_ALLOW_FROM` (the ERP's private address or addresses, required), `PUBLISH_PER_HOUR_MAX` (120, 1 to 600),
  `THINCLIENT_PROFILE`, `SETTINGS_FOLDER`, `SIGNING_KEY` (key id; the key stays in that host's `GNUPGHOME`),
  `TAILSCALE`. The private network's policy lets `tag:server` reach `tag:thinclient:53317` over UDP only, for the nudge.
  `POST /publish` takes `sites`, `media_sites` and, since section 23c, `upload_sites` and `download_sites`; its limits
  are the thin client's own (`tcsettings.LIMITS`: 100 sites, 20 hosts a site, 400 hosts together, 100 ids a list), and a
  body may be 512 KB (`BODY_MAX`; the largest valid list is about 216 KB, see section 23c).
- Thin client: `tclocalsend.py` (`make_nudge`, `nudge_datagram`, `nudge_parts`, `nudge_message`, `NudgeGate`,
  `touch_nudge`), `thinclient-localsend` (`on_nudge`, `nudge_signed`: gpgv with `/etc/thinclient/settings-keyring.gpg`),
  `thinclient-settings` (`wait`, `interval_seconds`), `thinclient-update-nudge.path`; `tcsettings.py`
  (`web.media_sites`, `web_media_urls`, `web_media_dropin`, `settings_safety_minutes`); the Web extension's
  `background.js` (`noteBlocked`; flushed every 30 s, at most 200 addresses) and `manifest.json` (`webRequest`,
  `host_permissions`), `thinclient-web-bt-host` (`blocked`), `tcblocked.py` (`post`: `ended` for 403
  `tc_session_ended`; `Reporter.send`: `held` until the next beat), `thinclient-web-ctl` (`blocked_reports`, every
  60 s). Tests for the kept counts and the beat: `tests/test_thinclient_web_mark.py` (`BlockedCountsAfterAnEndedSession`,
  `TheBeat`).
- **An open Web window takes a change within a minute, and is never closed for it** (the agreed "Saved. Thin clients
  use it within a minute."). New addresses and the capture lists: Chromium on Linux watches its managed policy folder
  and reads it again about 5 seconds after a change (`ConfigDirPolicyLoader`, and every 15 minutes in any case); the URL
  filter and both capture lists are policies Chromium applies while it runs (`dynamic_refresh`). The Web sandbox sees
  `/etc/thinclient-web/policy` as that folder (a folder bind, so the replaced file is seen). The sites themselves: the
  Web extension and the tab strip read `sites.json` again every 30 seconds and draw the tiles again (`reloadSites`,
  `tabs.js`); the Desk's Web menu reads `web.json` at each call. The camera and microphone: the unit always has the
  audio and video groups, which open nothing by themselves (`DevicePolicy=closed`); the settings round that changes the
  tick runs `systemctl set-property --runtime thinclient-web.service DeviceAllow=...`
  (`tcsettings.web_media_command`), which systemd applies to the running Web browser at once; `media.conf` decides at
  the next start. Checked by unit tests and in Chromium's source; on a PC still to check: an address added while a site
  is open, and a camera ticked while the Web window is open.
- **Until the settings server can reach the thin clients over the private network** (it is not a node there yet, 24
  December 2026), there is no nudge: a PC takes a saved list at its next start or its next fetch, every 5 minutes as
  today (`settings_interval_minutes`; the 60-minute `settings_safety_minutes` applies only once nudges arrive). How the server reaches them is the owner's decision.
- Tests: `tests/test_thinclient_web_sites.py`, `tests/test_thinclient_web.py` (`CameraAndMicrophone`, the blocked
  scenario), `tests/test_thinclient_localsend.py` (`Nudge`, the firewall rule).

**Setup checklist:** (1) the update with P374 on the PCs; (2) on the settings server, the publisher's user, unit,
token credential and `PUBLISH_*` settings (SOP [thin-client image](../sop/thin-client-image.md), "The web sites list
from the ERP"); (3) the private network's policy with the `tag:server` rule; (4) the ERP's site config
`cloud_thinclient_settings_publisher`; (5) open the page, check the list read from the publisher, Save once, and see a
thin client fetch within seconds.

## 23b. Calls in Chat over the private network only, and screen sharing in the Desk window (P140, 25 December 2026)

The owner's decision of 25 December 2026: calls in Chat go only over the private network, and the call server's
internet relay is switched off (this replaces "tailnet and relayed internet" of 1 December 2026, decision log P140).
Screen sharing is wanted in the Desk window. This section is the thin client's half; the call server is in the chat
stack (`integrations/chat/README.md`); the Windows client's line (`tag:desktopclient`) comes with the Windows client's work.

### Workflow

1. A person on a thin client starts or joins a call in the Desk's chat. Camera and microphone work as in section 23
   (no question for the Desk's host and `media.hosts`).
2. The thin client sends sound and pictures over the private network to the call server's UDP port 7882, on the ERP's
   node. The private network's policy lets a thin client reach that one port by UDP and nothing else of the ERP's node;
   the server only answers. Nothing goes through the internet relay.
3. Screen sharing: only a page from the Desk's host or `media.hosts` may ask for it; every other page is refused
   without a question. The person picks what to share in Chromium's own picker. The Web window never shares.

### Logic

- **The policy line** (`integrations/headscale/policy.hujson`): `{"action": "accept", "src": ["tag:thinclient"],
  "proto": "udp", "dst": ["tag:erp:7882"]}`, the same as the Windows client's line for `tag:desktopclient`, so a call
  between a thin client and a Windows client goes through the call server on the private network.
- **Screen sharing only from our own sites** (Chromium 95 and later on Linux): in the Desk window
  `ScreenCaptureAllowed` is false and `ScreenCaptureAllowedByOrigins` lists the same sites as the camera and the
  microphone (`media_urls`: the Desk's host and each host of `media.hosts`, exactly). No `WindowCaptureAllowedByOrigins`,
  `TabCaptureAllowedByOrigins` or `SameOriginTabCaptureAllowedByOrigins` is set, so nothing widens that list. The Web
  window keeps `ScreenCaptureAllowed` false with no exception.
- **Sharing the screen or a window needs more in the image, and waits.** Chromium on Wayland shares the screen or a
  window only through PipeWire and the desktop portal (`xdg-desktop-portal` with `xdg-desktop-portal-wlr` for sway,
  and WirePlumber to join the two). None of them is in the image. Their Debian 13 packages were checked on
  25 December 2026 (image snapshot 20261201T000000Z: pipewire 1.4.2-1, wireplumber 0.5.8-2, xdg-desktop-portal
  1.20.3+ds-1, xdg-desktop-portal-wlr 0.7.1-2; 55 new packages, about 47 MB installed, about 11 MB compressed,
  measured from Debian's packages, not from a built image) and have open advisories rated high or critical by CVSS,
  with no fixed trixie build: in PipeWire itself (CVE-2026-5674, 8.8, fixed in 1.6.6), in xdg-desktop-portal
  (CVE-2026-55888, CVE-2026-55889, fixed in 1.22.1) and in what xdg-desktop-portal pulls in (GStreamer's base and
  good plugins, libsoup 3, glib-networking). Under our security rule they are not added until the owner decides.
  Until then, sharing a browser tab may work in Chromium's picker without them (not checked on a thin client).
- **Sound stays as it is.** When the packages are added, PipeWire is to carry the screen's picture only: WirePlumber
  with its ALSA, Bluetooth, V4L2 and libcamera parts off, no `pipewire-pulse` and no `pipewire-alsa`, so Chromium keeps
  playing and recording through ALSA itself (section 23) and the camera stays Chromium's own.

### Code

- `integrations/headscale/policy.hujson` (the line above); `tcsettings.chromium_policy` (`ScreenCaptureAllowed`,
  `ScreenCaptureAllowedByOrigins`, from `media_urls`); `tcsettings.web_policy` (`ScreenCaptureAllowed` false).
- Tests: `tests/test_headscale_module.py` (the thin clients' rules, the call server's port by UDP only, nothing from
  the ERP's node); `tests/test_thinclient_sound.py` (screen sharing from our own sites in the Desk window only).

### What only a real call shows (not checked)

- A call from a thin client to another thin client and to a Windows client with the internet relay off: sound,
  picture, and (once the packages are in) a shared screen.
- Whether Chromium's picker offers the Desk's own tab in the Desk window, and its texts (Chromium's, not agreed with
  the owner).

## 23c. Uploads and downloads per site, never-allowed hosts, longer lists (P374, P219; 26 December 2026)

**State:** code on branch `tc/next-1226-web` (26 December 2026), unit-tested; not yet in an image, on the test site or on
a PC. Decided by the owner, 26 December 2026 (CONTRACT section 16, "Outside websites and files"): the same rules on the
thin client and the Windows client; files of ours never land on the PC, and an outside website gets one only where an
administrator allowed it; "Upload files" and "Download files" ticks per site, off for a new site; the sites already
listed keep both on when the ticks are introduced. The texts the person sees were agreed the same day; the Desk draws
them (the thin client only tells the Desk what happened). Written with AI assistance (Claude).

### Workflow

| Who | Does |
|:--|:--|
| Admin (System Manager) | on the ERP page **Web sites on thin clients**, ticks **Upload files** and **Download files** per site, beside **Camera and microphone**; the ERP writes `web_never.json` (the hosts no site may have) |
| The ERP and the settings publisher | put the ticks into the signed settings as `web.upload_sites` and `web.download_sites` (ids of `web.sites`). The ERP always sends both lists, also empty; the publisher signs a list it is sent as sent (`[]` stays `[]`) and leaves out a list it is not sent (an ERP from before the ticks), also when the company's profile has one: never `[]` in its place |
| Thin client (`thinclient-settings`) | writes them into the Web browser's policy, the Web extension's `sites.json` and `thinclient-web-ctl`'s `web.json`, as for the other Web settings |
| The person, on a site that may | uploads (file chooser, drop, paste) and downloads as before; the Desk hears of each upload (`uploaded`: the site, the file's name and size) and of each finished download (`download`: the same; the Desk records it) |
| The person, on a site that may not | the file chooser does not open, a dropped or pasted file does nothing, a download is cancelled, Ctrl+S does nothing; the Desk shows the agreed text ("You cannot upload files to this site. Ask your administrator if your work needs it." or "You cannot download files from this site. Ask your administrator if your work needs it.") |
| The person, on a page that is not allowed | the page is refused as before (closed, or back); the Desk hears `blocked` with the host only (today's Desk only for a site's tab that closed, as before; see "Messages to the Desk") and decides, with the ERP's `ask`, whether the person may ask for it ("This site is not on our list. Why do you need it?") or reads "This site is not allowed." |

**The settings, absent and present.** `web.upload_sites` and `web.download_sites` are keys of the `web` group:
- **absent** (a settings file from an ERP that does not know them yet): every listed site keeps both on, as before;
- **present, `[]` included**: only the sites in the list may (`[]` = none).

The signing tool leaves a key out only while it is absent, so `[]` reaches the thin client as "none". An image older than
this one ignores both keys (P222) and keeps its former behaviour: every site may upload and download.

**The settings publisher** (`integrations/thinclient/settings_publisher.py`) keeps the same difference all the way:
`POST /publish` may leave `upload_sites` or `download_sites` out (an older ERP still works); a list left out is left
out of the merged profile, the signed settings file, the kept list (`web-sites.json`) and `GET /sites`; a list sent,
`[]` included, is kept and answered as sent. Before the ERP's first save, `GET /sites` answers the profile's own lists
only when the profile has them. The ERP reads that answer the same way (a list left out: every site has the tick).

**Deploy order: the settings publisher goes out before the ERP release.** The ERP with the ticks always sends
`upload_sites` and `download_sites`; a publisher from before them refuses a body with keys it does not know, so every
save on the Websites page would answer "Not saved. Nothing was changed. Try again." The new publisher takes the former
body too, so it can go out first at any time.

**Longer lists.** 100 sites, 400 host names together, 100 ids in each of `web.media_sites`, `web.upload_sites` and
`web.download_sites`, 20 host names per site (20 sites and 100 hosts before); the settings file may be 2 MB (256 KB
before). An older image refuses a whole settings file with a value out of its range, so the ERP keeps the former limits
until every thin client runs an image with these (its own setting, default the former).

**Never-allowed hosts.** `erpnext_drive_integrations/thinclient_sessions/web_never.json`,
`{"version": 1, "hosts": {"mail": [], "transfer": [], "storage": [], "social": []}}`, written by the ERP, copied into
the image at the build (`/usr/share/thinclient/web-never.json`). An entry covers the host and everything below it and
wins over every listed site: a listed `example.com` never opens a refused `mail.example.com`. A site whose own address
is under an entry is not offered at all. **No image goes out without the list:** a build whose file is missing, or
whose four lists are all empty, stops (`thinclient.py render` and `build_in_container.sh`). Only a test build may go
on, with `TC_WEB_NEVER_ALLOW_EMPTY=1`: it prints a loud warning ("TEST BUILD ... Never roll it out") and writes
`"web_never_empty": true` into the image's build info (`/etc/thinclient/build.json`), so such an image is recognisable.

**Messages to the Desk** (the existing blocked-message path, section 10 of the contract): the Web extension hands the
consent mark `/.thinclient/blocked` over as before, now with one message in its fragment (never sent to the Desk's
server): `type=blocked&host=...`, `type=upload-off&site=...`, `type=download-off&site=...`,
`type=uploaded&site=...&name=...&size=...`, `type=download&site=...&name=...&size=...` (a download a site may make, once
it has finished: the file's name only, never a path; none for a refused or unfinished one). The consent extension checks it and posts `{source: "thinclient", type, ...}`
to the Desk's page, each type only when the Desk announced it in its `hello` (`can`); the plain mark stays the
`blocked` of before. One message per 1.2 s, the same one again within 10 s once.

**Today's Desk sees what it saw before.** Before P374 the Desk was told `blocked` only when a site's tab that never
showed a page was closed. That case is sent as before. Every other refused page (a page that went back, a site's second
window, a page's new window) carries `extra=1` in the fragment; `desk-link.js` posts it (without the mark) only when the
Desk's `can` contains `upload-off`, that is, a Desk that knows the new types. A Desk that announces only `open-link`
and `blocked` (today's production Desk) gets nothing new until the ERP release.

### Logic

| Rule | Who, when, why |
|:--|:--|
| Upload and download are ticks per site; a new site has both off. | Owner, 26 December 2026 (CONTRACT section 16). |
| Absent keys keep both on for every listed site; a present list, `[]` included, allows only its sites. | Owner, 26 December 2026: "sites already on the list keep upload and download on"; the coordinator's precision the same day: `[]` means none, never absent. |
| Ticks are keys of the group, not of each site. | P222: an older image leaves an unknown key of a group out and takes the file; an unknown key inside a site refuses it. |
| A never-allowed entry wins over every listed site and covers everything below it. | Owner, 26 December 2026 (CONTRACT section 16). |
| The Desk is told the host only, never a path; for an upload only the file's name and size. | CONTRACT section 16. |
| An older Desk gets `blocked` only in the case it got before (a site's tab that closed); the other refused pages only reach a Desk whose `can` has `upload-off`. | The coordinator, 26 December 2026: what staff see on today's Desk does not change before the ERP release. |
| A missing or empty never-list stops the image build; only `TC_WEB_NEVER_ALLOW_EMPTY=1` (a test build) goes on, loudly, and says so in the build info. | The coordinator, 26 December 2026: no image goes out without the list. Replaces the warning-only build of the same day. |
| What the person reads is drawn by the Desk, not the thin client. | CONTRACT section 16 ("It tells the Desk, and the Desk shows the texts"). |
| Printing stays off for every site, so there is no print to PDF. | P219 (`PrintingEnabled` false), unchanged. |

### Code

- `rootfs/usr/local/lib/thinclient/tcsettings.py`: `DEFAULTS['web']` (`upload_sites`, `download_sites`: `None`),
  `LIMITS` (`web.sites` 100, `web.hosts_total` 400, `web.media_sites`, `web.upload_sites`, `web.download_sites` 100),
  `web_errors`, `SETTINGS_MAX_BYTES` (2 MB), `WEB_NEVER_FILE`, `web_never`, `never_hosts`, `never_covers`,
  `web_open_sites` (each site's `upload` and `download`), `web_hosts`, `web_file_blocks`; `web_policy`
  (`URLBlocklist` with the never-allowed hosts, `DownloadRestrictions` 3 while no site may download,
  `FileSystemReadBlockedForUrls`, `ClipboardBlockedForUrls`, `FileSystemWriteBlockedForUrls`), `web_settings` and
  `sites.json` (`upload`, `download`, `never`).
- `rootfs/usr/local/sbin/thinclient-settings` and `thinclient-enrol`: the 2 MB fetch.
- `rootfs/usr/share/thinclient/web-extension/files.js` (new; every frame, the extension's own world, from the document's
  start): the file chooser (click and the box's `input` and `change`), drag and drop, paste, Ctrl+S; `background.js`:
  `filesFor`, `fileMessage`, `checkDownload` (`chrome.downloads.onDeterminingFilename` and `onCreated`), `never`,
  `tellBlocked`, `deskMessage` (`DESK_GAP_MS` 1.2 s, `DESK_SAME_MS` 10 s, at most 20 waiting, names cut to 120
  characters); `manifest.json` (`downloads`, `files.js`).
- `rootfs/usr/share/thinclient/consent-extension/background.js` (`blockedMark`, `blockedInfo`, `handedBlocked`,
  `tellDeskBlocked`) and `desk-link.js` (`webInfo`).
- `rootfs/usr/local/sbin/thinclient-web-ctl`: `downloads_allowed`, and `scan` deletes a finished download while no site
  may download.
- `thinclient.py` (`WEB_NEVER_SOURCE`, `WEB_NEVER_ALLOW_EMPTY`, `web_never_text`, `render`: stops on a missing or
  empty list, or writes `web_never_empty` into `build.json` under the test switch), `build_in_container.sh` (mounts the
  file as `TC_WEB_NEVER`; stops without it unless `TC_WEB_NEVER_ALLOW_EMPTY=1`, which it passes on).
- `integrations/thinclient/settings_publisher.py`: `web_list` (takes `upload_sites` and `download_sites`, each optional;
  `SITES_MAX`, `SITE_HOSTS_MAX`, `HOSTS_TOTAL_MAX`, `LIST_MAX` read from `tcsettings.LIMITS`, and the refusals name
  them: "sites is a list of at most 100 sites", "a site has a list of at most 20 hosts", "at most 400 hosts together",
  "upload_sites is a list of at most 100 site ids"), `merged_profile` and `in_force` (a list left out stays left out),
  `BODY_MAX` 512 KB (128 KB before). The largest valid body: 100 sites, each with an id of 32, a name of 40 letters
  written as 12 bytes each by JSON, the ERP's longest address (`https://`, a host of 253, a path of 201: 462), 400
  hosts of 253 together, and the three lists with all 100 ids: 215 666 bytes, measured by
  `test_the_largest_valid_body_fits`; the ERP reads `GET /sites`, the same list, up to 256 KB.
- Tests that render an image use `tests/fixtures/thinclient_web_never.json` (example names only).
- Tests: `tests/test_thinclient_web_files.py`; `tests/test_thinclient_web.py` (the blocked scenarios now carry the host);
  `tests/test_thinclient_web_sites.py` (the publisher: both lists present, left out and `[]` through the merge, the
  signed file and `GET /sites`; 100 sites and 400 hosts taken, 101 and 401 refused; the largest valid body within
  `BODY_MAX`, through the real request handler).

**Not covered by the unit tests** (to try on a PC): a real file chooser, a file dragged from another window, a picture
pasted from the Desk, "save page" from the page's menu (whether Chromium makes it a download the extension sees), and a
download from a site with the tick off. A file box inside a closed shadow root is not seen by `files.js` (its events are
retargeted); the download check and the policy do not depend on it.

**Setup checklist:** (1) an image with this on every thin client before the ERP raises its limits; (2) `web_never.json`
in the repository at the build, with at least one host (else the build stops); (3) the ticks on the ERP page; (4) on one thin client: a site with
both ticks (an upload and a download as before, `uploaded` and `download` reach the Desk), a site with both off (chooser, drop, paste,
download, Ctrl+S refused, the Desk shows its texts), an unlisted link (`blocked` with its host), a never-allowed host
under a listed domain (refused).

## 23d. A + tab for an address, our page for a refused one, and "Ask admin to allow" (27 December 2026)

**State:** code on branch `tc/next-1226-plustab` (27 December 2026), unit-tested on a laptop; not yet on the test site,
in an update or on a PC. The ERP's call (`web_sites_api.ask_from_pc`) is being added on the ERP side at the same time;
until it is there the thin client gets a 404 and the page stays as it is. Decided by the owner, 27 December 2026: "can we
allow user to add another tab like a regular browser and type the url. he gets blocked msg and build a 'ask admin to
allow' button so that the address and any other info will be shared to admin", then "yes, build the + tab and ask admin
button"; the box's hint the same day: "yes, those words are fine". Written with AI assistance (Claude).

**This changes** the 10 December 2026 decision "no address bar" (section 7): the person may now type an address, in a
tab of our own strip, never in an address bar of Chromium's. It **replaces** the separate "Ask for a website" button on
the Desk, which was proposed and never built.

### Workflow

| Situation | What the person sees | Next step |
|:--|:--|:--|
| A + at the end of the Web app's tab row | A new tab named "New tab" (owner, 27 December 2026, "go") with a box to type or paste an address (hint: "Type or paste a website address") | Enter |
| Words that are not an address, e.g. "gst portal" (owner, 27 December 2026: "lets go with 'a'") | DuckDuckGo's light results page for those words, in that tab | Pick a result |
| A result on the list | The site opens in that tab | — |
| A result not on the list | Our page, as for any address: "This site is not on our list. Why do you need it?" | "Ask admin to allow" / "Cancel" |
| Neither an address nor words (another scheme such as `javascript:` or `file:`, name@host or a mail address, an IP address, localhost, one of our own names (a full address of the Desk opens in the Desk), a private network name, a path such as `C:\` or `/etc`; also any of these anywhere in words with something attached, such as "site:erp.example.com invoice" or "ip=192.168.1.20 down"; a Desk address with `cmd`), or words while DuckDuckGo is not on the list (the administrator removed it) | "This is not a website address. Check it and try again." under the box; the box keeps what was typed | Correct it, Enter |
| The address is allowed | The site opens in that tab | — |
| Not allowed, or a link inside an allowed site leads to one (the page itself, not a picture or a frame in it) | "This site is not on our list. Why do you need it?", the full address, a box for the reason (at most 300 characters) | "Ask admin to allow" (pressable once a reason is typed) / "Cancel"; "Back" when a website is behind the tab (owner, 27 December 2026, "go"): back to it |
| After Ask | "Sent to your administrator." | — |
| Refused by the admin, or never allowed (also when the ERP finds the address not usable, `not_address`) | "This site is not allowed." | — |
| Allowed meanwhile (the ERP answers `allowed`) | The site opens in that tab, no text | — |
| Too many asks today | "You have asked for many sites today. Try again tomorrow, or talk to your administrator." | — |
| Certain nothing was kept (see below) | "Could not send. Nothing was sent. Please try again." under the question; the reason stays | "Ask admin to allow" again |
| No answer within 20 seconds (it may have gone out; owner, 27 December 2026, "go") | "No answer yet. It may have been sent. Ask again only if nobody answers." under the question; the reason stays | "Ask admin to allow" again |

- **The + tab:** the + is the last thing in the strip's row. It opens a tab (a globe icon, no name yet) with the box;
  the tab has an × like any other and Ctrl+Tab / Ctrl+Shift+Tab step through it. What the person types is taken as an
  address: `https://` is put in front when there is no scheme; only http and https count; an address with a space, a
  user name or a password, or over 2,000 characters is not taken ("This is not a website address. Check it and try again." under the box, which keeps what was typed). An address of our own ERP
  opens in the Desk, as every link to it does (P276). Once its page is open, the tab's name is the page's host.
- **Our page:** in a + tab whose address is refused, the strip draws it below the row. When a link inside an allowed
  site (or inside a page a + tab opened) leads to a refused address, the tab shows our page in place of Chromium's error
  page: the site's own tab, its second window, and a new window a site's link opens (it becomes that site's second
  window). "Cancel" goes back to the page before (or to the box, in a + tab; a window with nothing to go back to
  closes). An address on the never-allowed list (section 23c) shows only "This site is not allowed.".
- **Ask admin to allow** sends the full address (without the part after "#"), the page the link came from (only when a
  link led there) and the reason. The page then shows the answer's sentence from the table. The Desk is not told of
  these refusals any more (the person asks on our page); a site's tab that never showed a page (a site from the Desk's
  menu that is refused) still closes and the Desk is told, as before.
- **Admin:** sees the request on the ERP's page **Web sites on thin clients** and decides there (ERP side, the shared
  contract section 16); an allowed site reaches the thin clients within a minute (section 23a).

**`not_address` and `allowed`** are handled as the Desk handles them (p198/v4, `askAnswer`; coordinator, 27 December 2026,
so both clients behave alike with no new text): `not_address` shows "This site is not allowed."; `allowed` opens the
site in that tab (in a site's window our page loads the address; in a + tab without a window, `open-allowed` asks
thinclient-web-ctl for its window). Until the thin client's list has the site, the browser's policy refuses it and our
page comes back.

**The ask did not get through** (owner, 27 December 2026: "yes, that text is fine"):
"Could not send. Nothing was sent. Please try again." (`TEXTS.failed`), under the question, which stays with the reason
kept, so "Ask admin to allow" can be pressed again. Only when it is **certain nothing was kept** (coordinator, 27
December 2026, as the Windows client and the Desk do): nobody signed in to Work (no ticket, nothing sent), no connection
at all (refused, a name not found, the network down, a connect that timed out, no secure connection), the ERP's 500
`failed`, 403 `tc_session_ended` (the session ended there, is somebody else's or not known), 429, 503 `ws_unavailable`.
When it is **not certain** (the ask went out and no usable answer came: no answer within the page's 20 seconds, a read
that timed out in `tcask.post`, a 502, 504 or other server error from a proxy, a 503 without `ws_unavailable`, an answer
that is not JSON, a round of asks that ran out of time): "No answer yet. It may have been sent. Ask again only if nobody
answers." (`TEXTS.unsure`; owner, 27 December 2026, "go", for both clients; before, no sentence) under the question,
which stands again with the reason kept, and "Ask admin to allow" can be pressed again (a second ask for the same site
does no harm: the server answers `waiting`). "Back" (`TEXTS.back`) shows on our page when a website is behind the tab
(the page a link came from): it loads the last allowed page that tab showed (`backBlocked`), else acts as Cancel. In the code: `tcask.py`
`{result: 'failed'}` and `{result: 'unsure'}` (`http_answer`), `background.js` `askAdmin` (`unsure` after
`ASK_WAIT_SECONDS`), `blocked.js` `textFor` and the note under the question.

**Safeguards** (a review of 27 December 2026):
- Invisible characters (Unicode's format characters, such as a zero-width space) are taken out of what was typed first
  (the joiners some scripts need, U+200C and U+200D, stay in the words searched for, never in what is checked; an IP
  address counts only with every part at most 255). Every check runs twice: on the text as typed and once with all
  quotes taken out (straight, curly, angle, apostrophes, backticks), so '"server"/share x' or 'erp."example".com' are
  refused as their plain forms are; a hit in either makes it neither.
- The private network's words (`PRIVATE_SUFFIXES`, the shared table's `private`: localhost, local, localdomain,
  internal, intranet, private, lan, home, corp, home.arpa, ts.net) make a private name only after a dot ("nas.lan",
  "pc.corp") or directly before a slash ("home/x", "lan/files"). Alone they are everyday words and are searched ("home
  loan rates", "internal audit", "local news", "LAN cable price"); localhost alone never is, and an entry with a dot
  (home.arpa, ts.net) is refused alone too. "home/office" is refused, "home / office" is searched.
- A path anywhere in the text makes it neither: a word that begins with "/" and goes on ("open /etc/hosts now",
  "//server2/share"), or a drive letter with ":/" ("open C:/Users/x now"). A machine's name with a number after it
  ("server1", "nas-2") counts as the name itself before a slash. A "/" alone ("home / office"), "and/or" and "km/h" stay
  words. The shared table (159 cases) is the test's `TYPED`.
  Then words are never searched when one of our names (the Desk's host, sites.json `own`), a private network name, an
  IP address (v4 or v6), localhost, or a machine's name or our names' first label followed by a slash appears
  **anywhere** in them, with anything attached ("site:erp.example.com invoice", "x=erp.example.com y",
  "erp.example.com's login", "ip=192.168.1.20 down", "files:server/share x"): `carriesOurs`; the not-an-address text.
- An address of the Desk's site with a `cmd` parameter (in any case, in its query or its fragment; Frappe runs a server
  method for it) opens nowhere: not in the Desk, not here, typed or reached by a link or a search result
  (`deskCommand`, `deskRefused`): a new window closes, a tab goes back (or closes), no page of ours and no ask.
- A site taken off the list while its page is open closes within 30 seconds (`closeGone`, when sites.json changes):
  every window of ours is judged by the address it shows now, so a + tab that began with a search and went on to that
  site closes too; a site's tab whose site is gone closes as well. Our page for a refused address stays.
- A + tab waiting for its window gets our page back when the window is refused (an `allowed` answer before this thin
  client's list has the site: `plusRefused` in `decide`) or has not come within 15 seconds (`PLUS_WAIT_MS`: the browser
  not running, `open_address` refused); never an empty tab.
- The strip's title asks for a Desk address and a + tab's window only for 5 seconds (`ADDR_KEEP_MS`; then "-"), and the
  two long words together stay under 3,000 characters (`TITLE_LONG_MAX` in `tabs.js`: a typed address waits while a
  long Desk address is asked for).
- The + tab's and the ask's messages (`ask`, `go`, `new`, `box`, `open-allowed`, `blocked-cancel`, `blocked-back`) are
  taken only from our own pages (`OWN_PAGE_CMDS`: the sender's address is the extension's), never from a script in a
  site's page.
- A search result that is an address of the Desk opens in the Desk (`followTarget`, `toDesk`).
- A round of asks takes `tcask.ROUND_SECONDS` (30) in all; each call runs in a thread of its own, so not even a name
  lookup holds it longer. The sign-out tells a round under way to stop (what it did not send is answered `failed`; what
  went out without an answer, `unsure`), then sends what waits in at most `ASK_END_TOTAL` (15) seconds in all, well
  inside the Desk's 60 seconds. The idle (or closed) end's wipe holds the ask lock too: a round under way is told to
  stop, and the wipe waits for the next tick when the lock is not free yet; no ask goes out after it.
- The asks file is moved to a name of its own before it is read and removed (`take_asks`), so one written meanwhile is
  never deleted.

**Words in the box: DuckDuckGo** (owner, 27 December 2026: "lets change. lets go with 'a' / when she type gst portal,
load the duckduckgo results automatically with gst portal as the string"; it replaced "go with c", no search, given a
few minutes before). What is typed is read in one place, `readTyped` in `background.js`, the same way as the Windows
client: **the shared table** of 27 December 2026 (every case, word for word, is `TYPED` in
`tests/test_thinclient_web_plustab.py`; a change to it is a change to both clients). It is an **address** (a host with a
dot, https:// assumed, http or https only, no user name or password; the part after # is dropped), **words** (anything
else that passes the rules below, for example "gst portal", "gst", "8471", "TDS/TCS", "24/7", "C# course"), or
**neither**. Words open `https://html.duckduckgo.com/html/?q=<words>` (`SEARCH_URL`, DuckDuckGo's light page; spaces
run together) in that tab, as the tab's own window, **only while the list this thin client receives has it** (`allowed`):
the ERP adds html.duckduckgo.com as a default entry (on, upload and download off), which the administrator can remove.
Results open in that tab through the list as any address: on the list, the site; not on it, our page with "Ask admin to
allow". Results link to DuckDuckGo's own redirect (`//duckduckgo.com/l/?uddg=<address>`): its address is opened itself
(`searchTarget`): only a link of the search page itself, only from that path on duckduckgo.com or
html.duckduckgo.com, exactly one `uddg`, only http and https, decoded once, no user name or password, so the redirect host
need not be on the list; a redirect without such an address is not followed (back to the results). The search's small
pictures (external-content.duckduckgo.com) and its counter (duckduckgo.com/t/) are not on the list and never count as
refused websites (no report to the Desk, no page of ours: `noteBlocked`).

**Neither an address nor words** (coordinator, 27 December 2026, as the Windows client; they would carry something of
ours outside), when the text or any word of it is: another scheme (`javascript:`, `file:`, `data:`, `mailto:`, `ftp:`,
`chrome:`, ..., also "javascript: alert(1)"), a user name or name@host (also with a full-width @), an IP address (v4,
v6, with or without a port), localhost, one of our own names with its subdomains (the Desk and every host the settings
name: sites.json `own`, from `tcsettings.company_hosts`: the Desk's hosts, the sign-in gate's, the update, settings and
private network control servers; full stops of other scripts count as dots), a path under the first label of one of our
names (`erp/app`, `desk/files`; "desk lamp" stays words), a private network name (`PRIVATE_SUFFIXES`: `.ts.net`,
`.local`, `.internal`, `.lan`, `.home.arpa` and the like), a path of this machine or the office network (`C:\`,
`\\server`, a text that starts with "/"), an address that does not read as one ("Rs.500"), one word with another scheme ("Meeting:agenda"), an office machine's
name before a slash ("server/share", "nas/files", "pc/files"; `MACHINE_WORDS`, the shared table's `machines`; alone or
beside other words, "server" or "printer price", it is words), or words over 200 characters (`SEARCH_WORDS_MAX`, as the
Windows client). **A full address of the Desk** (its host with a dot, with or without https:// and a
path) **opens in the Desk**, exactly as a link from a site does (P276; coordinator with the Windows client, 27 December
2026): never searched, no sentence. The thin client knows its one Desk origin (`https`, no other port; the shared
table's `ours` for the thin client); our other
names, and names alone ("erp", "Desk", "erp/app", "server/share", "nas/files"; `MACHINE_WORDS`), are neither. Then, and for words while DuckDuckGo is not on the list:
"This is not a website address. Check it and try again." (`TEXTS.notReadable`; owner, 27 December 2026, "go with c",
kept as the fallback) under the box, which keeps what was typed. **The words are never written to our logs**:
thinclient-web-ctl logs the host only (`html.duckduckgo.com`). **An ask never carries them**: a DuckDuckGo page as the
asked address or the page a link came from is sent as its host alone, `https://html.duckduckgo.com/` (`withoutWords` in
the extension, `tcask.without_words` again in thinclient-web-ctl). The name over the Web app covers the results page as
any tab. Every text on these screens is agreed; none waits for the owner.
Also not shown: the + button's tooltip (it has only the screen reader's name "New tab"), the page the link
came from (it is sent to the admin, not shown), and a name on a + tab whose box is still empty.

### Logic

| Rule | Who decided, when, why |
|:--|:--|
| A + at the end of the tab row opens a tab with a box for an address; an allowed address opens there. | Owner, 27 December 2026 ("yes, build the + tab and ask admin button"). Changes "no address bar" (10 December 2026). |
| A refused page (the top frame) shows our page with the full address, a reason and "Ask admin to allow", in place of Chromium's error page; the address and any other information go to the admin. | Owner, 27 December 2026 (same words). Replaces going back (P198, 25 December 2026) for a tab that showed a page and closing a site's second window. |
| The texts are the agreed table; the hint "Type or paste a website address". | Owner, 27 December 2026 ("yes, those words are fine"). |
| The address sent: http or https, at most 2,000 characters, no user name or password, without the part after "#"; the ERP takes the host from it. | Shared contract section 16 (27 December 2026). |
| Our logs hold the host only: never the address's path, its "?" or "#" part, or the reason. | Design, as P374's counts (no person's page in a log). |
| Nothing is sent before the person presses "Ask admin to allow" (no look-up of the address on its own). | Design: P374's rule "never a page the person typed or followed" holds until the person asks. |
| A 404 (the ERP has no such call yet), a 403 other than `tc_session_ended` (the ticket refused or the account switched off) or an answer we do not know keeps the page as it is. | Shared contract section 16. |
| The ERP's `failed` (500: it could not take the request, nothing kept) and 403 `tc_session_ended` count as no connection (`TEXTS.failed`). | The ERP side, 27 December 2026 (CONTRACT section 16, p198/v4). |
| An ask still waiting at the Desk's sign-out is sent first (at most 5 seconds each), then the session is wiped; no ask is sent after the sign-out has begun. | The ERP side, 27 December 2026: asks are sent before the session is ended, not after. |

### Code

- The Web extension: `background.js` (`newPlus`, `go`, `typedUrl`, `toBox`, `showBlocked`, `blockedUrl`, `fromFor`,
  `cancelBlocked`, `askAdmin`, `openAllowed`, `plusWaiting` in `adopt`; `st.pages` remembers each tab's last page in memory, for "the
  page it came from"); `blocked.html`, `blocked.js` (every text in `TEXTS`, the hint in one place; `draw`, `drawBox`,
  `textFor`), `blocked.css`; `tabs.js` (`plusTab`, `renderPage`, the + button) and `tabs.html`.
- The strip's title has a seventh word: `SEQ:+N:URL` (URL in base64url), the last allowed address typed in the + tab
  `+N`; ACTIVE may be `+N` (`tcwindow.STRIP_TITLE`, `typed_address`, `take_address`; its window is known by its host,
  `pending_address`, before an open site's window of the same app). thinclient-web-ctl `open_address` opens it as an app
  window (http and https only; the browser's policy stays the wall).
- The ask: the extension sends `{"type": "ask", id, url, from_url, reason}` to `thinclient-web-bt-host`, which adds it to
  `asks.json` in the Web browser's runtime folder (at most 5 waiting); thinclient-web-ctl (`asks`, every second;
  `answer_asks`) takes them, gets the Work session's ticket from thinclient-profile-ctl (`work-ticket`) and calls the
  ERP once per ask (`tcask.post`, the one place of the call): `web_sites_api.ask_from_pc`, POST, fields `ticket`, `url`,
  `from_url` (only when a link led there), `client` `"thin"`, `reason`. It writes the answer to `answers.json` (the
  newest 20, written under a new name and moved in place, never through a link); the extension asks
  `{"type": "ask-answer", id}` every second, for at most 30 seconds. Answers: `{state}` (`sent`, `waiting`, `allowed`,
  `never`), `{error}` (`no_reason`, `too_many`, `not_address`), `{result: "unknown"}` (404, a 403 other than
  `tc_session_ended`, an unknown answer: the page stays), `{result: "failed"}` (certain nothing was kept: no ticket,
  no connection, 429, 500, `failed`, `tc_session_ended`, 503 `ws_unavailable`; `tcask.FAILED_ERRORS`,
  `FAILED_STATUS`), `{result: "unsure"}` (the ask went out, no usable answer: a read that timed out, a cut connection,
  another server error, an answer that is not JSON; the extension's 30 seconds). In `tcask.py`. The refusal's `error` is read from the body of
  a 403 (Frappe's `{"message": {ok: false, error}}`).
- The sign-out: thinclient-web-ctl's `end` holds `ask_lock` (which every round of asks holds too), sends what still
  waits with the session's ticket (`ASK_END_SECONDS`, 5 s each), then wipes; after it, `answer_asks` finds no session
  and sends nothing. Whether the Work session's ticket is still valid at that moment depends on the Desk calling
  `/web/end` before it ends the session (the Desk's order, not checked here).
- Tests: `tests/test_thinclient_web_plustab.py`; the changed cases in `tests/test_thinclient_web.py` (refused pages,
  the strip's title) and `tests/test_thinclient_web_files.py`.
- **Not checked:** on a PC or the test site (how the + tab and our page look, the keyboard focus in the box, Chromium
  loading our page in a site's app window, the window of a typed address taking its place in the strip), and against
  the ERP's call (not on the ERP yet).

## 24. The locale: India by default; dates as dd-MMM-yy (owner, 22 December 2026)

The owner's words, 22 December 2026: "build 'locale' as configurable item with default set to india / force date format
in dd-mmm-yy format as far as possible".

### Workflow

1. Nothing to set for India: every image from this change starts in English (India) and the time zone Asia/Kolkata.
2. Another company sets `locale` in its profile (for the image) or in the signed settings (for PCs already out). The
   time zone changes at once; the browsers' language at the kiosk's next start.
3. Where one value must differ (a branch in another time zone), `timezone` or `language` is set and wins over the
   locale.

### Logic

- **Two locales for now, checked in code** (`tcsettings.LOCALES`): `india` = `en-IN` and `Asia/Kolkata` (the default);
  `uk` = `en-GB` and `Europe/London`. A new one is a line there and a test. Before 22 December 2026 the defaults were
  `en-US` and `UTC`.
- **What it sets:** Chromium's `--lang` for the Desk, the Web window and Personal (Chromium shows its own screens in
  British English for en-IN; its en-GB language pack is kept in every image); the PC's time zone (`/etc/localtime`,
  `/etc/timezone`), which the Desk bar's clock, the ERP's restricted hours (`tcsession.timezone`) and the logs use.
- **Not the system's own locale.** The system stays on `C.UTF-8`: the image has no locale data (Debian's `locales`
  package would be a new package, the owner's tool choice) and nothing on the thin client prints dates through it.
- **Dates as dd-MMM-yy, as far as possible.** Every date the thin client itself shows people is in that form: today
  only the Desk bar's second line ("22-Dec-26"). A search of the image found no other date shown to people; the logs,
  the support report and the file names keep ISO dates (2026-12-22) because they are for machines and sorting.
  Pages (the ERP, the Drive, government sites) format their own dates: Chromium's en-IN gives them 22/12/2026, and no
  browser setting forces dd-MMM-yy on a page. The ERP's own date format is the ERP's system setting, outside the thin
  client.
- **PCs with older images.** The signed file carries the language the locale gives (`en-IN`), and leaves out `locale`
  at its default and an empty `timezone` (`thinclient.leave_out_defaults`), so images built before this change still
  take it. A signed file made before this change carries `language: en-US`, which wins until the file is signed again.
- **The build cache.** `TC_LANGUAGE` is part of the base layer's key (it chooses the language packs), so the first
  image after this change builds the base again once; the packs it keeps are the same (en-US, en-GB).

### Code

- `rootfs/usr/local/lib/thinclient/tcsettings.py`: `LOCALES`, `DEFAULTS['locale']`, `language()`, `timezone()`,
  `point_localtime()`, `files()` (`etc/timezone`, group `locale`), the checks; `thinclient-settings` (`RESTART['locale']`:
  nothing restarts); `thinclient.py` (`DEFAULTS`, `check_profile`, `operational`, `build_env`); `thinclient-profile-ctl`
  (`kiosk_look`).
- Settings:

  | Setting | Default | Range | Who |
  |---|---|---|---|
  | `locale` | `india` | `india`, `uk` | admin |
  | `language` | `""` (the locale's) | `""` or a tag such as `en-IN` | admin |
  | `timezone` | `""` (the locale's) | `""`, `UTC` or `Area/City` | admin |

- Refusals: "locale must be one of india, uk", "language must look like en-IN, or be "" (the locale's)",
  "timezone must be UTC or Area/City, or "" (the locale's)".
- Tests: `tests/test_thinclient_locale.py`.

### What only a real PC shows (not checked)

- That Chromium already running follows a new time zone from the signed settings without a restart.
- Pointing `/etc/localtime` is tested only where the test machine makes symbolic links (Linux).

### Setup checklist

1. India: nothing to set.
2. Elsewhere: `locale` in the profile or the signed settings; `timezone` or `language` only for an exception.
3. After a new image: the Desk bar shows the local time, and Chromium's own screens are in English.

## 25. The session lock, unlocked with the person's passkey (owner, 21 December 2026; screens agreed 22 December 2026)

**In use from 23 December 2026 (P373, owner: "disable the lock until phone unlock comes through"):** the company's settings set `lock.idle_minutes` to 120, so the screen does not lock by itself (the session ends at 60 minutes first); Win+L still locked until 25 December 2026, and since then **Lock** in the person's menu does (P198, section 18.12.6). Until the phone-app unlock exists. The rest of this section describes the lock as built.

The owner, 21 December 2026: "we didn't build a session lock. we need it and unlocking by the passkey again"; "setup
win+L for locking / also, make 15min as autolock interval / this is not changing our already setup screen off time and
switch off timers"; "15min is too short. when we're planning a locked session, make it something bigger, say 1hr? if
someone want it desparately, they just can restart pc". Screens (Table 6) agreed 22 December 2026 ("agree all eight
screens and option a"), with the first name shown and no sign-out button. Decision 2 the same day: the phone-app unlock
"build but dont apply until mobile app is ready".

### Workflow

- **Locking.** A signed-in person chooses **Lock** in their menu (Win+L until 25 December 2026, P198), or nobody
  touches the keyboard, mouse or touchpad for 15 minutes
  (`lock.idle_minutes`). The screen shows the organization's logo, "Locked. <first name> is signed in." and **Unlock**.
  Nothing of the Desk or the Web window is visible, and no key does anything but type into the lock.
- **Unlocking.** The person presses **Unlock**: the sign-in service's passkey page opens, as at sign-in (phone or
  key). With their own passkey they are back exactly where they were; nothing was closed.
- **Someone else.** Another person's passkey: "Only <first name> can unlock this screen. To use this PC now, restart
  it." Restarting the PC ends the session; nothing of it is shown.
- **It did not work.** Cancelled, timed out or failed: "Unlock did not work. The screen is still locked." and
  **Unlock** again. On a PC with several desks where the phone cannot be used now: "Phone sign-in is not available on
  this PC right now. Ask your administrator." (agreed 18 December 2026, shown by the sign-in page as at sign-in).
- **An hour away.** One hour without input (`web.idle_minutes`, 60): the session ends. The Web window is saved and
  wiped (as before, now at 60 minutes), and the sign-in page shows, with no extra text.
- **Nobody signed in.** Nothing locks.
- **Several desks.** Each desk locks on its own; the others are not affected.
- The monitor still goes off after `power.screen_off_minutes` (10) and the PC powers off at the sign-in page after
  `power.poweroff_minutes` (60), as before.

| Situation | Text shown | What the person can do |
|---|---|---|
| Lock chosen, the lock page still starting (about 19 seconds on a slow PC; 1 January 2027) | every monitor: the organization's logo and "Locked. One moment.", a still picture on the lock page's white | wait |
| Signed in, Lock in the menu, or 15 min without input | the organization's logo, "Locked. <first name> is signed in." and "Unlock" | press Unlock |
| Unlock pressed | the sign-in service's passkey prompt, as at sign-in | use the phone or key |
| The same person's passkey | back exactly where they were | work |
| Locked, no name known (the Desk did not say, no e-mail) | the organization's logo, "Locked." and "Unlock" (owner, 22 December 2026) | press Unlock |
| Another person's passkey | "Only <first name> can unlock this screen. To use this PC now, restart it." | restart the PC |
| Another person's passkey, no name known | "Only the person who is signed in can unlock this screen. To use this PC now, restart it." (owner, 22 December 2026) | restart the PC |
| Passkey cancelled, timed out or failed | "Unlock did not work. The screen is still locked." and "Unlock" | press Unlock again |
| Phone sign-in not available (desks, Bluetooth) | "Phone sign-in is not available on this PC right now. Ask your administrator." | ask the administrator |
| 1 hour without input | the session ends; the sign-in page | sign in |
| Nobody signed in | no lock | none |

### Logic

- **Who may unlock** (owner, 21 December 2026: "unlocking by the passkey again"): only the person whose session is open.
  Checked by `thinclient-lock` itself, never by a page: after the passkey the lock window is on the sign-in service's
  "who am I" (`/api/v3/core/users/me/`); the service takes that browser's cookies and asks the sign-in service; the
  answer's e-mail must equal the session's user (the business system's user, which the business system makes from the
  sign-in service's e-mail at sign-in), compared without regard to case, and the answer must be from the same sign-in
  account: `thinclient-profile-ctl`'s session holds only the e-mail, so the account's number (authentik's `pk`) is noted
  at the session's first unlock and every later unlock must give the same one. An answer given while an administrator
  acts as someone else (authentik's `original`) never unlocks. No answer, an inactive user, no account number or any
  other e-mail or account keeps the screen locked. The lock browser's cookies (and with them any sign-in it got) are
  deleted after every answer and every time the lock page is shown again, whatever brought it back (review of
  22 December 2026). The lock browser starts without extensions (the kiosk's flags less `--load-extension`, plus
  `--disable-extensions`), so the consent extension cannot send its page to the Desk.
- **The lock never signs in to the business system.** A second sign-in of the same person from another browser on a
  second device ends the first (one second device at a time, P172, `portal/sso.py`), so the lock window talks only to
  the sign-in service. Its address is found by following the Desk's own redirects without cookies (the gateway sends a
  stranger to the sign-in service, which names its sign-in flow); the flow is the one the Desk's sign-in uses. The
  sign-in service's login stage does not end other sessions (`terminate_other_sessions: false` in the blueprint), so
  the passkey check leaves the Desk's sign-in as it was. The phone-key rules keep it so: a computer's sign-in takes the person's one place only when
  it opens an application, and the lock opens none (P173, 1 January 2027; on a real authentik in `app-keys/test_native.py`; live sign-in service: not checked).
- **Never unlocked by a failure** (owner's rule for this build): the lock browser ending, its window missing for 3
  seconds (or not there 90 seconds after the lock; 30 until 30 December 2026, our own number, raised because a slow PC
  needs part of it and the screens stay covered meanwhile; its browser is started once more after 45 seconds without
  its page), sway refusing the unlock for 10 seconds, the lock's cover stopping for 30 seconds, or the lock service
  starting while the screen was locked all end
  the session: the kiosk starts again on the sign-in page. Until then the empty lock workspace stays, with no binding,
  and every monitor stays covered until the kiosk (with its sway) has stopped, also when a restart of the kiosk asked
  for meanwhile cuts the stop short; then it starts again. Stopped means nothing of the old kiosk is left: its old
  program gone (also every thread of it), and nothing left in the kiosk's own group of processes (systemd may call the
  kiosk "failed" while some of it still runs: that is not stopped). Before the cover goes off, whatever else the ended
  session left (a browser that hangs, say) is ended too, within 5 seconds; what still remains is written to the log,
  and the end goes on. A session service that does not answer never keeps the kiosk from being stopped, and the lock
  waits at most 10 seconds for it when it asks who is signed in. A kiosk start that is refused is logged and asked once
  more; refused twice (and again at the last look), the old session is gone and the screen would stay empty, so it is
  reported (`kiosk_not_started`) and the PC restarts. While the PC is switching off, nothing is started again and
  no restart is asked; a kiosk that holds the switch-off up gets the power forced off after 3 minutes, never a
  restart (a restart only when the PC is restarting, or it is the lock's own restart). Nothing is forced while the
  stick's install drive or an install onto this PC's disk is being written (its service at work, also while it is
  still starting, or the program `thinclient-install`, `thinclient-erase-install` or `thinclient-stick install`
  running): that is waited for, at most 10 minutes. An update is not waited for: it goes into the idle slot.
  A failure in any step of the end or the restart is logged and the
  rest goes on. A kiosk
  that has not stopped after two minutes is killed;
  if it still does not end in 30 seconds, the screens stay covered and its end is still looked for, every 0.2 seconds,
  for `lock.stuck_restart_seconds` (5 minutes): one that ends meanwhile ends the session as usual (the cover off, the
  sign-in page). After that the PC restarts by itself and reports why (owner, 1 January 2027: "yes, restart it by
  itself and report why"; before, the screens stayed grey until somebody switched the PC off): first a fault report,
  `screen_frozen`, part `screen`, with the code `kiosk_not_ended` in its log, written and synced on TC_DATA (see "Fault
  reports to the ERP"); then one more look at the kiosk (ended by then: no restart, the session ends as usual); then
  `systemctl reboot`, forced if this service still runs 3 minutes later, and at once without systemd a minute after
  that. A failure in the session's end itself goes the same way. The report is best
  effort: without TC_DATA, or when it cannot be written, the PC restarts all the same (a restart is what the person
  would have to do) and the report goes out only if it could be sent before. The cover stays on until the restart;
  nothing of the session is shown. While the
  session ends, the lock still answers at once: asked whether it is locked, it says so and that the session is ending;
  Lock in the menu then answers "locked" and is kept for nothing, so the next person's session never starts locked. The
  lock is let go once the end is over and the session open then is not the one that ended. The lock service
  is last for the kernel's out-of-memory killer (its own browser is not). Known limit: if the lock service itself
  ends while the screen is locked, it is started again after about a second; in that second a monitor that is
  switched on again is not covered (other services still cannot bring a window forward), and from its start the
  monitors are covered again and the session ends.
  The same when `thinclient-profile-ctl` says the session is no longer open (or another one is). When it does not
  answer, nothing is known and the screen stays locked (review of 22 December 2026: before, no answer was read as "no
  session" and dropped the lock without ending the session). The lock is let go only by the unlock (sway's default
  mode and the person's workspace) or, after the session's end, once no session or a new one is open (sway's default
  mode; the workspace is left to the new kiosk, so the ended Desk never comes back).
- **Nothing else comes forward.** While locked, sway is in a binding mode without any acting binding (Win+L does
  nothing there), the lock covers every monitor (in one sway command, each monitor gets an empty workspace of the
  lock's own and the Desk's monitor the lock's workspace; Personal's red **End** is ended by the lock, checked
  gone and not started again until the unlock (review of the join, 31 December 2026), and refused while locked;
  a window that is not the lock's own never stays on the lock's workspaces: one opened while locked (it lands on the
  lock's workspace) or left there from an earlier lock is moved away at the lock and within a quarter of a second
  while locked, Personal's to Personal's workspace and any other to the Desk's (live, 31 December 2026: a Guest
  pop-up opened while locked stayed there and showed beside the lock window at the next lock);
  at each change sway reports and four times a second, on its own apart from the lock's
  network calls, the lock checks what each monitor shows and covers again one that shows anything else, such as a
  monitor switched on again, and one it cannot cover is switched off until the unlock, never the one with the lock
  window: windows that keep coming there are moved away each round; the unlock gives each monitor
  back what it showed, and the lock is let go only once sway has taken it), the lock window is full screen on the
  Desk's monitor with the keyboard and is put back in front at once if anything else gets it, and every other service's sway commands leave out focus, full screen and workspace
  switches. Ctrl+\`, Ctrl+Tab and Alt+Tab are not sway bindings: in the lock window they reach only the lock page. On
  the lock page only Enter and Space do something: on the Unlock button either presses it; Enter also presses it after a
  click beside the button; a key held down presses once. The keys that close a
  Chromium window or tab or quit it (Ctrl+W, Ctrl+Shift+W, Ctrl+F4, Ctrl+Q, Ctrl+Shift+Q, Alt+F4) are bound to "nop"
  in the lock's mode, so sway takes them and a passer-by cannot end someone's session from the lock screen (review of
  22 December 2026; before, Ctrl+W closed the lock browser and ended the session). A page cannot cancel these keys and
  Chromium has no policy for them. If the lock browser still ends, the session ends (as a restart would), never an
  unlock. Not checked on a real PC: that sway matches the Shift forms with `--to-code`.
- **While the lock page starts** (owner, 1 January 2027: "a", to "Should the screens show the logo with "Locked. One
  moment." while the lock page starts"; before, the covered monitors were plain grey for the 19 seconds or so a slow PC
  takes): right after the lock command, `thinclient-lock` starts `tclock-wait` as the kiosk user. It puts a still
  picture on every monitor, one that comes meanwhile too: the logo the start page and the lock page show (`logo.js`;
  ours without it), fitted as the lock page fits it, and "Locked. One moment." under it, on the lock page's white. No
  animation. It lies on sway's background layer, under every window, with no keyboard and no input, so it can cover or
  show nothing of the session: it stands where the lock's empty workspaces were grey. It is ended as soon as the lock
  window is there (the lock page takes its place on its monitor; the others are grey again, as before), when the
  session ends, at the unlock, and by itself once the screen is no longer locked. Not at the session's idle end (no
  lock). Drawn without a new package: the text with `tcmark`'s TrueType reader and fill (DejaVu Sans), the logo by a
  small SVG reader (paths, rectangles, circles, ellipses, polygons, groups, transforms, plain colours, a stroke of the
  fill's colour) or a PNG reader; a logo with anything else (text, images, gradients, masks, filters, style sheets or
  classes, far too many points) is left out and the line shows alone. If it cannot start, the monitors stay grey, as
  before, and the lock goes on.
- **The first name** is the first word of the full name the Desk shows on its user button (handed over by the kiosk's
  extension, for the Desk's own address only), else the part of the e-mail address before "@".
- **The session's end after an hour** replaces "the session never ends by idle on the thin client" (before this
  build only the Web window ended, after 15 minutes). `web.idle_minutes` 15 -> 60, range 5 to 240 kept.
- ~~**Phone-app unlock** (Decision 2): built switched off (`lock.phone_unlock`, default false). Table 9's texts are not
  agreed (`tclock.TEXT_PENDING_OWNER`); with the switch on, the lock page shows the pending line with two digits and
  nothing answers it yet.~~ (22 December 2026), **replaced on 1 January 2027 by P422:** the two digits are gone; with
  `phone_signin.unlock` on (and `phone_signin.sign_in`, and the server's `unlock`) the lock takes the two characters
  the company phone app shows, as the sign-in page does. `lock.phone_unlock` is retired: a file that still carries it
  passes, and its value is not used. Section "Signing in with a code from the phone (P422)".

### Code

| Where | What |
|---|---|
| `rootfs/usr/local/sbin/thinclient-lock`, `thinclient-lock.service` | The root service: `now` (lock at once; Win+L until 25 December 2026; the log says who asked: "lock: locked (Lock in the person's menu)" for the kiosk user, "(asked by root on the thin client)" for root, since 29 December 2026), `name`, `status` on `/run/thinclient/lock.sock` (kiosk user and root); the idle lock and the session's end; the lock window, its control pipe and the unlock check; the watchdog |
| `rootfs/usr/local/lib/thinclient/tclock.py` | The texts (`TEXTS`, `PHONE_TEXTS`), `same_person`, `account`, `signin_url`, `whoami`, `due`, the lock state for `tcwindow` (`locked_pid`, `while_locked`), `Cdp`; P422: `page_url`'s phone part, `code_chars`, `typed_in`, `code_unlock`, `end_signin` |
| `rootfs/usr/share/thinclient/pages/lock.html` | The lock page: logo, text, Unlock |
| `rootfs/usr/local/lib/thinclient/tclock-wait` | The still picture while the lock page starts (1 January 2027): `layout`, `logo_path`, `read_svg`, `read_png`, `picture`, `Screens` (one background-layer surface per monitor); started and ended by `thinclient-lock` (`System.start_picture`, `stop_picture`, `Locker._picture_on`, `_picture_off`); text `tclock.TEXTS['waiting']` |
| `rootfs/usr/share/thinclient/sway/config` | The mode `thinclient-lock` (Win+L and the closing keys bound to `nop`). Win+L's `exec /usr/local/sbin/thinclient-lock now` in the default mode is gone since 25 December 2026 (P198, section 18.12.6) |
| `rootfs/usr/local/lib/thinclient/tcwindow.py` | `Sway.locked`, `is_lock_window`; `command` filtered while locked |
| `consent-extension/content.js`, `background.js`, `sbin/thinclient-consent-host` | `tc-name`: the Desk's full name and user to the lock |
| `tcsettings.py` (`DEFAULTS['lock']`, `LIMITS`, `lock_settings`, `files`), `thinclient.py` (`leave_out_defaults`) | The settings and `/etc/thinclient/lock.json` (group `lock`: nothing restarts) |

Settings (in the signed file; who changes them: the company's administrator):

| Setting | Default | Range |
|---|---|---|
| `lock.idle_minutes` | 15 | 1 to 120 |
| `lock.unlock_seconds` | 120 | 30 to 600 |
| `lock.phone_unlock` | retired (P422) | accepted and not used; "unlocking by it" is `phone_signin.unlock` (section "Signing in with a code from the phone") |
| `lock.stuck_restart_seconds` | 300 | 60 to 3600: a kiosk that did not end at the session's end even when killed is waited for this long more, the screens covered; then a fault report and the PC restarts (owner, 1 January 2027; the numbers are ours) |
| `web.idle_minutes` (the session's end) | 60 | 5 to 240 |

Tests: `tests/test_thinclient_lock.py`; `tests/test_thinclient_sway.py` (the bindings); `tests/test_thinclient_web.py`.

### Setup checklist

1. Nothing to set: the lock is in the image and on by default (Lock in the menu and 15 minutes).
2. A different idle time: `"lock": {"idle_minutes": 10}` in the company's settings profile, then sign the file.
3. After the update, on a real PC (cannot be tested without one): sign in, choose Lock in the menu, unlock with the
   own passkey;
   try another person's passkey; cancel the passkey prompt; leave the lock for 2 minutes on the passkey page; wait 15
   minutes without input; on a PC with two desks, lock one desk and use the other.

### Lock and Switch off in the person's menu on the Desk (P198; owner, 25 December 2026)

The person's menu on the Desk gains **Lock** (just above Sign out) and, on a thin client only, **Switch off** (the
agreed list of 25 December 2026, section 2; the names of the calls were agreed with the Desk's team). The Desk shows
every text; the thin client shows none and only answers.

**Workflow.**
- **Lock:** the person picks Lock; the screen locks exactly as with Win+L (above). Nobody signed in: nothing locks.
- **Switch off:** the Desk first asks the open apps about unsaved work (its own question). Then it asks the thin
  client. When the thin client answers ok, the Desk runs its own sign-out, exactly as its Sign out item does (the Web
  window saved and wiped, the session's end in the log, the sign-in service's session ended). Once nobody has been
  signed in for 8 seconds and nothing is being written, the PC powers off cleanly (`systemctl poweroff`).
- **On a PC with several desks:** the desk asks its host first. The host answers ok only while no other desk has
  someone signed in. After the person's sign-out the desk tells the host and shuts itself down; once it has stopped,
  the host checks again and powers the whole PC off. If someone signed in on another desk meanwhile, only the asking
  desk sleeps (as when a desk powers itself off at its sign-in page) and the PC stays on for the other person.

**Logic.**
- Only the signed-in person's own Desk can ask: the consent extension passes `lock` and `switch-off` only for a page of
  the Desk's own origin (the same check as the Web app's token); any other page gets no answer and the PC is not asked.
  The helper reaches `thinclient-lock` and `thinclient-profile-ctl` over sockets only the kiosk user and root may open.
  Nothing on the network can ask: there is no network port for either call.
- On a PC with several desks, a desk reaches its host only over its own virtio-serial channel (the one it already uses
  for its version, the shared Bluetooth and the enrolment). The host knows which desk sent each message, so one desk can
  never ask for another, and a desk's `go` counts only after that same desk's `ask` was answered ok, within its time.
  Inside the desk, only root may open the socket on which `thinclient-profile-ctl` hands the ask to `thinclient-desk`.
- The host knows who is signed in on each desk because each desk tells it (`signed_in`, from
  `thinclient-profile-ctl`'s `presence`), at once when it changes and again every 30 seconds. A desk that has not said
  yet since its start is "not known", and the answer is then `failed` (try again), never ok.
- Any doubt keeps the PC on: no sign-out within 5 minutes after ok, someone else signing in after the sign-out, an
  update or install that begins meanwhile (it waits), a service or the host that does not answer.
- No late yes (the Desk's team, 25 December 2026: the Desk waits 20 seconds for the answer, then tells the person it did
  not work). An answer `thinclient-profile-ctl` could not give within 15 seconds (`SWITCH_OFF_ANSWER_SECONDS`), for
  example while a desk waits for its host, is `failed` and arms nothing; a desk stops waiting for its host after 5
  seconds, and a host's answer that comes later reaches nobody. A yes that still reaches the consent helper after 15
  seconds is answered `failed` and dropped again (verb `switch-off-cancel`). So the PC never switches off at a sign-out
  the person did not mean as Switch off.
- An ask is refused while nobody is signed in on this thin client (`not-signed-in`): the menu only exists in a signed-in
  Desk, so such an ask did not come from one.

**The calls (thinclient-consent-host, native messaging):**

| The Desk sends | The answer | When |
|---|---|---|
| `{"type":"lock"}` | `{"type":"lock","ok":true}` | the screen is locked (as Win+L) |
| | `{"type":"lock","ok":false,"error":"not-signed-in"}` | nobody is signed in |
| | `{"type":"lock","ok":false,"error":"failed"}` | not in the agreed list: the lock service did not answer, or could not tell whether anyone is signed in |
| `{"type":"switch-off"}` | `{"type":"switch-off","ok":true}` | the Desk now runs its own sign-out; the PC powers off after it |
| | `{"type":"switch-off","ok":false,"error":"other-desk-signed-in"}` | someone is signed in on another desk of the same PC |
| | `{"type":"switch-off","ok":false,"error":"busy"}` | an update or an install is being written |
| | `{"type":"switch-off","ok":false,"error":"not-signed-in"}` | not in the agreed list: nobody is signed in here |
| | `{"type":"switch-off","ok":false,"error":"kept-on"}` | not in the agreed list: this PC offers the build VM (P279), which keeps it on for the admin, or the build VM runs |
| | `{"type":"switch-off","ok":false,"error":"failed"}` | not in the agreed list: anything else (a service or the host did not answer, another desk's state not known yet) |
| `{"type":"tc-info"}` | as before, plus `"can":["lock","switch-off","keys-1225"]` | what this image's PC side can do; an older image sends no `can` |

The Desk's page reaches the extension with `window.postMessage({type: 'thinclient-lock-ask' | 'thinclient-switch-off-ask',
id})` and gets `{type: 'thinclient-lock' | 'thinclient-switch-off', id, ok, error?}` back; `window.thinclientInfo.can`
holds the list (empty from an older image). The Desk shows its agreed texts for each answer. The three answers not in
the agreed list have no agreed text yet; until the owner agrees one, the Desk's "It did not work" text is the nearest.

**Code.**

| Where | What |
|---|---|
| `sbin/thinclient-consent-host` | `lock_answer`, `switch_off_answer`, `tc_info` (`CAN`) |
| `consent-extension/background.js`, `content.js`, `web-token.js` | the Desk-origin check, the page's asks and answers, `can` |
| `sbin/thinclient-lock` | `now` answers `{"locked": false, "known": false}` when it cannot tell |
| `sbin/thinclient-profile-ctl` | the verb `switch-off`, `switch_off_tick` (every 5 seconds), `System.poweroff` |
| `lib/thinclient/tcpower.py` | `SwitchOff`, `busy_reason`, `ask_host`, `desk_number`, `SWITCH_OFF_ERRORS`, the times |
| `sbin/thinclient-desk` | `Presence` (`signed_in` to the host), `PowerAsks` (`/run/thinclient/desk-power.sock`, root only) |
| `lib/thinclient/tchost.py`, `sbin/thinclient-host` | the messages `signed_in` and `switch-off` (`ask`, `go`), `switch_off_answer`, `Host.switch_off`, `Host.switch_off_round` |

The times are fixed in code, not settings: 8 seconds after the sign-out (`SWITCH_OFF_SIGNOUT_SECONDS`), 5 minutes for
the sign-out to go ahead (`SWITCH_OFF_WAIT_SECONDS`), 5 seconds for the host's answer (`HOST_ANSWER_SECONDS`).

Tests: `tests/test_thinclient_power.py` (the state, the refusals, two desks through `thinclient-profile-ctl`, an update
written meanwhile, the helper's answers, the extension's origin check in node), `tests/test_thinclient_host.py` (the
channel, the host's answer for two desks, `go` only from the desk that asked, the desk's side),
`tests/test_thinclient_lock.py` (Lock through the helper, "not known").

**Setup checklist.** Nothing to set. After the update, on a real PC (cannot be tested without one): Lock from the menu;
Switch off with nothing open, and with unsaved work; Switch off while an update is being written; on a PC with two
desks, Switch off on desk 1 while desk 2 shows its sign-in page (the PC powers off), and while someone is signed in on
desk 2 (refused); a page that is not the Desk cannot do either.

### Signed in on another computer: one computer session per person (P172; owner, 24 December 2026)

The owner, 24 December 2026: "we dont want to keep people signedin in more than one sessions, not counting mobile
client"; the screens agreed the same day ("yes", then "go, record it and build the erp"). The business system's half
ships with the next ERP release ([sign-in](sign-in.md), "One computer session per person"); the thin client's half
below (the note for the next start) with the next thin-client update. With the ERP release alone, a thin client in use
shows the line and a locked one ends its lock, but after the kiosk's restart its sign-in page shows no line.

- **Workflow.** A person signed in on this thin client signs in on another computer (a thin client or a PC browser).
  This thin client is signed out:
  - **in use:** the Desk shows the sign-in page with **"You signed in on another computer, so you were signed out
    here."**; the Web window and the Work session end with it;
  - **locked:** the lock ends (the session is over, nothing of it is shown), the kiosk starts again and shows the same
    sign-in page and line;
  - the line stays until the next sign-in on this thin client; a sign-in here again is a normal sign-in;
  - downloads in the Web window were saved to Drive as they came; one in its first seconds may be lost. Files open in
    the editor: edits are sent as they are typed; the last few seconds are checked in the release test.
- **Logic.** The Desk notices the end within 5 seconds, also while the lock hides it (`public/session.js` checks a thin
  client's Desk while hidden). As it leaves it ends the Web window (as for any end it did not start; a reload ends
  nothing) and the Work session, with the note `other-computer` when the business system marked the end so (its cookie
  `cloud_signed_out_elsewhere`). The lock then sees the session gone and ends as before ("the session ended
  elsewhere"). The kiosk's browser profile is wiped at every start, so the note is kept by `thinclient-profile-ctl`
  in `/run/thinclient/signin-note` (cleared by a restart of the PC); the kiosk's browser opens the Desk with
  `signed_out=other-computer` while it is there, and the Desk then shows the sign-in page with the line. The next
  sign-in here removes the note.
- **Code.** `www/place_holder.html` (the pagehide ends, the note); `public/session.js` (`thinDesk`,
  `__cloudSessionEnded`); `www/place_holder.py` (the mark); `rootfs/usr/local/sbin/thinclient-web-helper`
  (`/session/end` passes only the note `other-computer`); `thinclient-profile-ctl` (`SIGNIN_NOTE`,
  `keep_signin_note` at `end`, `forget_signin_note` at a Work `begin`); `templates/thinclient-browser.template` (the
  mark on the Desk's address). No setting. Tests: `tests/test_one_computer_session.py`.
- **What only a real PC shows (not checked):** the Desk's checks while sway hides it behind the lock; the lock ending
  and the kiosk starting again on the sign-in page with the line; an editor's last seconds when the session ends.

Written with AI assistance (Claude).

## 26. Windows jobs: a restart into Windows for what only Windows can do, and back (owner, 21 December 2026)

**Replaced (owner, 23 December 2026; removed from the image in the update after v1.14):** see section 27, "A thin client alone, or Windows with our Windows client". This part is kept as the record of what was built; its code is at the tag `archive/tc-next-to-windows-20261223`. They were shipped off by default (v1.14) and never switched on.

The owner, 21 December 2026: "if you ever have to do install or something in booted os, can you automate the process
like booting into windows, doing what is necessary and rebooting back into TC?", then "yes" to adding it; 22 December
2026: "in this build. do it now". Only on a PC where the thin client is installed next to Windows (the office desktop
option, set up from Windows with `install.cmd`); not for desks, sticks, or a PC set up from Linux. No text of ours on
the screen: a person sees the PC restart, Windows' own start screen, Windows' own restart and the thin client again.

### Workflow

- **Day one (the company's administrator):** nothing to do while the jobs stay off. A PC set up with `install.cmd` from this bundle (or brought
  up to date by running `install.cmd` again, which renews Windows' task) can take jobs once they are switched on.
  **Shipped off** (owner, 22 December 2026: "go, ship windows jobs off by default"): the default is 0, so no PC restarts
  into Windows by itself. The administrator switches it on in the company's settings profile
  (`"update": {"windows_job_idle_minutes": 10}`, 1 to 240 minutes without input; 0 turns the restarts off again) and
  signs it with `sign_settings.py` as any other setting, only after one check on a real PC with Windows: the
  firmware's one-time start (BootNext) reaches Windows and comes back, and BitLocker does not ask for its recovery key
  on that restart.
- **When a job is needed (nobody does anything):** every 3 minutes the thin client looks whether the PC needs a job of
  a kind on its list (below) and whether Windows' task said it can do that kind. At a safe moment it writes the job
  note on TC_DATA (`windows-job.json`), sets the firmware's one-time start (BootNext) to Windows Boot Manager, and
  restarts. Windows starts; its task `ThinClientBootOrder` (SYSTEM, at every Windows start) does the job, writes the
  result into the note, sets Windows' one-time start to the thin client and restarts. The thin client starts again and
  writes the result to `windows-job.log` on TC_DATA, which the support report carries.
- **The jobs (the fixed list, `tcwinjob.KINDS`; what our code needs Windows for today):**
  - `entry-name`: the firmware boot entry made by Windows (`bcdedit`) still has an old name (the brand name of before
    15 December 2026). The thin client leaves entries that Windows manages alone, so until now it kept that name until
    `install.cmd` ran again. Windows renames it "Thin Client".
  - `boot-order`: the thin client's entry is not first in the firmware's start order. Windows' task puts it first (it
    does so at every Windows start anyway, P305); the job is a Windows start so that it runs.
  No other kind exists yet (no Secure Boot key, firmware or driver job is in our code); a new kind needs a new image and
  a new Windows task, both with it on their list.
- **Exceptions:**
  - **Someone signs in to Windows in the meantime** (or Windows signs someone in by itself): the job is done, the PC is
    not restarted, and the result says so. The thin client stays first in the start order, so the next restart reaches
    it.
  - **Windows' task does not answer** (an older task, a Windows that did not start, an update screen): the next thin
    client start counts it as a failed try and tries once more; after the second, the job is given up.
  - **A job given up:** its line goes to `windows-job.log` and the support report is sent at once. No job starts while it
    is given up and still needed; it is cleared by itself once it is no longer needed (for example after someone started
    Windows and its task did the job then). The admin reads the report and follows the SOP.
  - **A note that cannot be read:** no job starts; reported once each start; the admin removes the note (SOP).

### Logic

- **Windows does only kinds from its own list** (a rule of this build, 22 December 2026: no command ever comes from
  the note or the network). The note names a kind, never a command; the boot entry is the
  one in Windows' own record (`install.json`), never one from the note. A note with an unknown kind, a field too many or
  missing, or out of range is refused ("failed", "refused by Windows: ...") and nothing is run.
- **The thin client starts only kinds Windows says it can do** (`windows-jobs-ready.json`, written by the task at every
  run while TC_DATA is well). A PC whose task is older than this never gets a job, so it is never left in Windows.
- **No loop, ever:** one job at a time; at most 2 tries (2 restarts into Windows) per job; a try fails when Windows
  wrote no result, wrote "failed", or did the job and the need is still there; after the second the job is given up and
  reported; a new job starts only 7 days after the last one began. These numbers are rules, not settings.
- **A safe moment only:** nobody signed in (the profile service's presence, as for the power-off, P251), no key, mouse
  or touchpad input for `update.windows_job_idle_minutes`, nothing being written (an update, boot files, an install, a
  new stick, the build VM: `tcpower.busy`), not a version on trial (its two tries are its own), and the PC runs one desk
  (never a host for desk VMs: a restart would end every desk's session). Windows restarts only when nobody is signed in
  to Windows. Anything in doubt: no restart.
- **The setting:**

  | Setting | Default | Range | Who may change it |
  |:--|:--|:--|:--|
  | `update.windows_job_idle_minutes` | 0 (off) | 0 to 240 (0 = no job restarts) | the company's administrator, in the signed settings |

  Shipped off (owner, 22 December 2026: "go, ship windows jobs off by default"), switched on by the administrator's signed
  setting after one check on a real PC with Windows (the firmware's one-time start, BitLocker). 10 minutes is the
  suggested value when it is switched on: long enough that a person who just walked away or is about to sign in is not
  caught by the restart.
- **While the setting is 0 (the default), P258's "The PC never restarts by itself" holds unchanged.** Once the
  administrator switches it on, **this changes the restart notice's rule of 15 December 2026 (P258) for these jobs
  only:** "The PC never restarts by itself" stays true for updates; a Windows job restarts the PC by itself, at the sign-in page with nobody signed in
  and no input for the set time (owner's yes to the proposal, 21 December 2026).
- **Older images:** the setting stays out of the signed file at its default, so images built before it take the file.
- **What it replaced:** a job only Windows could do waited until someone started Windows (the boot order) or ran
  `install.cmd` again (the entry's name).

### Code

| Where | What it does |
|:--|:--|
| `rootfs/usr/local/lib/thinclient/tcwinjob.py` | The note (`new`, `parse`, `dump`, `FIELDS`, `KINDS`, `Refused`), the Windows side's list (`ready_kinds`), the rules (`step`, `MAX_TRIES`, `WINDOW_SECONDS`), what the PC needs (`needed`), Windows Boot Manager's entry (`windows_entry`), the safe moment (`safe`) |
| `rootfs/usr/local/sbin/thinclient-winjob` (`round`, `status`) | One look: the result logged, a job started (note, `efibootmgr -n`, `systemctl reboot`), a give-up sends the support report (`thinclient-support-report.service`) |
| `rootfs/etc/systemd/system/thinclient-winjob.service`, `.timer` | Five minutes after the start, then every 3 minutes; only with `tc_route=desktop`, never in a desk VM, a tool's start or the start menu, never on a host |
| `windows/boot-guard.ps1` (`Run-Job`, `Job-Refusal`, `Signed-In`, `$jobKinds`) | Windows' side, in the task `ThinClientBootOrder`: the ready note, the job, the result, `bcdedit /set {fwbootmgr} bootsequence` and `shutdown /r /t 0` when nobody is signed in |
| `rootfs/usr/local/sbin/thinclient-support-report` | The section "Windows jobs (windows-job.log and the job note)" and the unit's journal lines |
| `rootfs/usr/local/lib/thinclient/tcsettings.py` (`DEFAULTS['update']`, `LIMITS['update.windows_job_idle_minutes']`, `check`) | The setting (in `/etc/thinclient/update-notice.json`, group `update`: nothing restarts) |
| `customize.sh` | Enables the timer |

Files on TC_DATA: `windows-job.json` (the note: `format`, `id`, `kind`, `created`, `tries`, `state` waiting, done, failed
or gave-up, `result`, `finished`, `reported`), `windows-jobs-ready.json` (written by Windows: `format`, `kinds`),
`windows-job.log` (the thin client's lines). Log lines: "job ID (kind), try N of 2: restarting into Windows (firmware
entry NNNN) for it", "...: done: ...", "...: failed: ...", "...: given up: no more restarts into Windows for it", "the job
note cannot be read (...)"; Windows' side writes "boot-guard: Windows job ID (kind): done, ..." to
`C:\ProgramData\ThinClient\install-errors.log`. Tests: `tests/test_thinclient_winjob.py` (the note, the refusals, no
loop, the round), `tests/test_thinclient_desktop.py` (`WindowsFlows`: the task with its fakes).

### What only a real PC shows (not checked)

The tests fake the firmware, Windows' commands and the restarts. Not checked on a real PC: that the firmware honours
BootNext into Windows Boot Manager and Windows' `bootsequence` back; that the task's start trigger runs before anyone
signs in; that Windows' FAT driver writes the note on TC_DATA through its partition device from the task (the installer
does so today); that BitLocker on C: does not ask for its recovery key on such a start (the start menu's "Windows" line
uses the same BootNext); and how long the round trip takes.

### Setup checklist

1. Nothing for the defaults. PCs set up before this version: run `install.cmd` again (Upgrade, or "nothing to do" at the
   same version), so Windows' task can take jobs; until then no job starts on them.
2. **On a real PC next to Windows** (a test PC): put Windows Boot Manager first (`efibootmgr -o` over the admins' SSH)
   or leave an entry with an old name; sign out, leave it 10 minutes; check the PC goes to Windows and back, and that
   `thinclient-winjob status` and the support report show the job done.
3. With someone signed in to Windows by itself (auto sign-in): the result says "not restarted", the PC stays in Windows.

Written with AI assistance (Claude Code).

## 27. A thin client alone, or Windows with our Windows client (owner, 23 December 2026)

The owner, 23 December 2026: "our focus changed now. we focus on windows app rather than TC installed alongside windows.
so its either a lone_TC or a windows client (WC) / so we can safely drop (archive) / i) install scripts which involve
autobooting into windows and coming back to TC / ii) installing buildvm alongside windows / however, lets continue to
have what we built.. having TC alongside windows in less complicated way for the sake of it"; "ok" to dropping desks
next to Windows too; then "go". The screens were agreed on 24 December 2026 (the update's screens table, part 1:
"go"). Removed from the image in the update after v1.14; the code as it was is kept at the tag
`archive/tc-next-to-windows-20261223`. The decision log's entry: "Thin clients: Windows jobs, desks and the build VM
next to Windows removed from the image".

### Workflow

- **Setting up a PC with Windows (`install.cmd`):** the thin client next to Windows as before: one question less on a
  PC that could run desks (no "Desks need 33 GB ..." and no "This PC can also be a build machine ..."), C: gives the
  thin client's own room only (`-PartitionMB`, 4096 MB by default), and the same version says "This PC already has
  version X: nothing to do." without offering any room. Updates, the start list, the vault and the start-order guard
  (P305) are unchanged.
- **A PC next to Windows that already has desks or the build machine:** after the update it runs one desk, as a PC
  next to Windows did before 20 December 2026. The room taken from Windows (`TC_DESKS`, `TC_BUILD`, or the room left
  free for them) stays as it is; nothing is shown. Running `install.cmd` and choosing Remove still deletes them (by
  the record's `desks_offset` and `build_offset`, their place and type), and C: grows back over them.
- **Starting such a PC from a stick:** the stick menu no longer offers "Set up desks on this PC", and "Update the
  installed thin client from this stick" no longer makes room for desks ("Making room for desks…" is gone). Both were
  only ever offered on a PC installed next to another system; a PC that runs the thin client alone makes `TC_DESKS`
  itself in free space, as before.
- **Windows jobs:** gone. The thin client never restarts into Windows for a job; Windows' task (`boot-guard.ps1`)
  only keeps the start order as P305 made it. A job note an earlier version left on TC_DATA (`windows-job.json`) is not
  read. A PC whose Windows still has the older task (until `install.cmd` runs again) finds no job: nothing happens.
- **A PC that runs the thin client alone:** nothing changes (desks, the build VM, the stick's lines).

### Logic

- **Every change of a thin-client screen also names what happens in the Windows client** (owner, 24 December 2026, P198:
  "i want experience to be simiar on both platforms"). The Desk's tabs, Admin's tabs, the Ctrl+Tab strip, the session
  message and the update notice are the Desk's own and come to both by themselves; what only the thin client draws (start,
  approval, support question) has its own page in the Windows client ([guide](desktop-client.md)). The support question's
  button "Accept" becomes "Allow" on the thin client at its next update, as on the Windows client.
  ~~The Ctrl+Tab strip~~ has another key since 25 December 2026 ([the Desk](desk-portal.md)). **Updates approved on a phone:** the owner's "go, for TC too" of that day; the
  thin client keeps its present signing key until that is built for it ([guide](updates-approved-on-a-phone.md)).
- A PC is a thin client alone or a Windows PC with our Windows client (owner, 23 December 2026). The thin client next
  to Windows stays, kept simple: one desk, its updates, its start list and the vault.
- `tchost.decide`: next to Windows (`tc_route=desktop`) the mode is native, "next to Windows: one desk (desks run only
  on a PC that runs the thin client alone)", whatever is on the disk; checked before the disk is looked for. This is
  the rule of before 20 December 2026 ("the office desktop option: no desks"), back. A PC installed with the Windows
  installer whose Windows was removed later ("Remove Windows", P266) keeps that layout and so also runs one desk.
- `tcbuildvm.decide`: next to Windows the build VM is off, "next to Windows: the build VM runs only on a PC that runs
  the thin client alone"; its disk is not looked for, and an existing `TC_BUILD` is left as it is.
- Two signed settings are no longer read but still accepted within their old ranges, so signed settings that name them
  are not refused (an unknown key refuses the whole file): `update.windows_job_idle_minutes` and
  `host.desk_room_margin_mb`.
- The texts that were removed (agreed 22 December 2026, Tables 1, 2 and 7, Decision 4) are not shown anywhere any more.
  No new text.

### Code

| Where | What changed |
|:--|:--|
| `windows/install-thinclient.ps1` | No `-Desks`, `-SwapGB`, `-BuildVm`, `-BuildVmGB`; no `Test-CanRunDesks`, `Ask-Desks`, `Shrink-ForDesks`, `Test-Laptop`, `Ask-BuildVm`, `Shrink-ForBuildVm`, `Write-BuildVmChoice`, `Add-Room`; C: shrinks by `-PartitionMB` only |
| `windows/uninstall-thinclient.ps1` | Unchanged: still deletes `TC_DESKS` and `TC_BUILD` an earlier version left room for |
| `windows/boot-guard.ps1` | The P305 guard only (the Windows jobs' part removed) |
| `rootfs/usr/local/lib/thinclient/tchost.py` | `decide` refuses next to Windows; `desktop_disk`, `desktop_slot_dir`, `desk_system_mb`, `desk_system_commands`, `DESK_SYSTEM_*`, `qemu_command`'s `system_cache` removed |
| `rootfs/usr/local/sbin/thinclient-host` | `desk_system`, `desk-system`, `Host.system_ready`, `Host.system_early` removed; a desk always starts from the running slot |
| `rootfs/usr/local/lib/thinclient/tcbuildvm.py`, `rootfs/usr/local/sbin/thinclient-buildvm` | `DESKTOP_CHOICE`, `desktop_chosen` removed; off next to Windows |
| `rootfs/usr/local/sbin/thinclient-menu` | The desk room and "Set up desks on this PC" removed; `tcdeskroom.py` removed |
| `thinclient-winjob`, `thinclient-winjob.service`, `.timer`, `tcwinjob.py` | Removed; `customize.sh` no longer enables the timer; the support report has no "Windows jobs" part |
| `tcsettings.py` | `update.windows_job_idle_minutes` and `host.desk_room_margin_mb` kept, unused |
| `testing/tccases.py` | `desk-windows` now expects one desk next to Windows |

Tests: `tests/test_thinclient_desks_windows.py`, `tests/test_thinclient_desktop.py` (`WindowsFlows`: no room question
at a setup or the same version, rooms kept, a job note not read), `tests/test_thinclient_buildvm.py`
(`Rules21December`, `WindowsInstallerBuildVm`), `tests/test_thinclient_host.py`, `tests/test_thinclient_menu.py`.
Removed: `tests/test_thinclient_winjob.py`, `tests/test_thinclient_deskroom.py`.

### Setup checklist

1. Nothing to set. A PC next to Windows needs no step after the update.
2. To give Windows its room back on a PC next to Windows that had desks or the build machine: run `install.cmd`, choose
   Remove (SOP [thin-client image](../sop/thin-client-image.md), "Office desktop without a stick"); set it up again
   with `install.cmd` if the thin client should stay.
3. Not checked on a real PC: a PC next to Windows that ran desks, after the update (one desk, `TC_DESKS` kept).

## 28. The PC proves itself with its TPM: no repeat approvals, on the private network before sign-in (P366 steps 1-4)

The owner, 22 and 23 December 2026: "i) skip admin approve ii) login to vpn well before user signin"; "steps 3 and 4 on
from day 1 / we do this way". Condition (d), two weeks report-only first, was dropped by the owner; step 2's reports
still run, so every proof is recorded. A failed proof always means today's approval page, never a blocked PC.

### Workflow

- **A new PC, first approval (unchanged for people).** The PC asks the control server to join and shows today's
  approval page with the same texts. On a PC with a TPM 2.0 the code ends in six more characters, taken from the TPM's
  own endorsement key (condition a). The person reads the code out; the admin types its last six on "Thin clients
  waiting", as before (`docs/sop/thin-client-approval.md`). That approval also records ("pins") this exact TPM in the
  ERP (doctype Thin Client TPM): the TPM's identity, its six characters, the node's name, who approved and when, and the
  firmware's own start programs seen at that start.
- **An approved PC after an update, a reinstall, an expired or moved stick, a Secure Boot update, a vault that did not
  open (new).** The PC asks to join and, before the page shows, proves itself with its TPM. When the ERP knows this
  TPM for this name and the start is one of ours, the approval service approves it at once: no approval page, the PC
  goes straight to the start screen and the sign-in. If it has not joined within a minute after that, the approval page
  shows as today.
- **The proof fails** (another TPM, a TPM nobody approved, a start that is not ours, Secure Boot off, no ERP, no TPM):
  today's approval page, as for a first approval. The reason is in the Activity Log and the PC's own log.
- **Before sign-in (new).** A PC that joins with its saved node proves itself too, and the ERP moves its key's expiry
  on (the setting's days, as an approval does), so the person always meets the sign-in screen.
- **Step 1, reading the TPMs.** `thinclient-tpm report` (root, over SSH, P287) prints the TPM's maker, vendor strings,
  firmware version, firmware TPM or chip, its six characters, whether the maker's EK certificate is in it, and the start
  log's programs. Changes nothing.
- **Step 2, the reports.** Every proof writes an Activity Log row "Thin client TPM proof: <result>: <name>", and once a
  week the admins' alert inbox gets one line with the week's counts by result.

### Logic

- **What the proof is.** The ERP gives a one-time challenge: a secret only the TPM with that endorsement key can open,
  and only for an attestation key held in that same TPM (TPM2_MakeCredential / ActivateCredential, condition b). The PC
  answers with the secret and a TPM quote of PCRs 4, 7 and 9 over a value made of the secret, the control server's
  code, the machine key and the name, signed by the attestation key, together with its start log and command line.
  The ERP checks, in this order, and refuses with the first code that fails (table below): the challenge, the secret,
  the quote and its signer, the quoted value, the PCRs, the start log against the quote, Secure Boot on, and the start.
  A challenge lasts two minutes and is used once, also when two proofs of it arrive at the same moment.
- **What counts as our start (condition c).** Allowed without approval: a change of PCR 7 (a Secure Boot key or
  block-list update), any released version's programs, and the firmware's own start programs seen at the first
  approval. Not allowed: a shim, boot loader or kernel (the last three start programs in PCR 4), start-up files or a
  command line that no released version has (PCR 9), a tool's or the menu's start (a command line with a reset, a
  wipe, a shell or another target), and Secure Boot off. A vault that does not open never alone gets a new network
  key: only a passing proof does.
- **What the ERP knows.** A TPM is known only after an admin approved its PC with the TPM's six characters. A TPM
  approved under one name approves only that name; a PC removed or expired on the Devices page loses its pin, so it
  needs the admin again; a pin marked Blocked never approves itself. Removing or expiring a node directly on the
  control server (its command line) does not remove the pin: use the Devices page, or block the pin (SOP).
- **Makers' certificates (conditions b and e; owner's rule, 24 December 2026: "follow the agreed plan").** The
  credential ties the quote's key to the TPM's endorsement key; at the admin's first approval the ERP checks the
  endorsement key's certificate, which the PC reads from its TPM: it must be for that key, and its chain must end at
  one of the makers' roots we ship (AMD, Intel, Infineon, Nuvoton, STMicroelectronics; `private_network/tpm_roots/`,
  source and checksums in its `SOURCES.md`). An intermediate we do not ship is fetched by the address in the
  certificate, only from the makers' own hosts, without redirects, within 5 seconds. The record then says **Maker
  certificate** (with the maker). A TPM with no certificate, a maker we have no root for, an intermediate that could
  not be fetched (an address that answers 404) or a signature that does not verify is **Pinned by key** (with the
  reason). Both approve themselves the same way afterwards; the check never refuses a PC, and the weekly line counts
  both. Certificates are read leniently (the makers' own break strict rules) and their dates are not checked.
- **Released starts.** A version's starts are listed in the ERP (doctype Thin Client Released Start) when it is
  released: `integrations/thinclient/release_starts.py` writes them from the release folder, and the release
  registers them (`tpm.register_released_start`, System Manager). With no released start listed, every proof falls
  back to the approval page.
- **What it does not prove.** How the PC started and which TPM it is; not what runs an hour later, nor who sits at the
  PC. Anyone with the firmware setup can switch the TPM or Secure Boot off; that only loses the trust (today's
  approval), it cannot fake it.

### Code

| Where | What |
|---|---|
| `erpnext_drive_integrations/private_network/tpm_proof.py` | the checks, pure: keys (`check_ek`, `check_ak`, `tpm_code`), `make_credential`, `verify`, the start rules (`released_start`, `base_cmdline`), `released_entry` |
| `erpnext_drive_integrations/private_network/tpm_makers.py`, `tpm_roots/` | the makers' certificates: `check` ("maker" or "key" with its reason), the shipped roots and intermediates, the fetch of an intermediate |
| `erpnext_drive_integrations/private_network/tpm.py` | the ERP calls: `challenge`, `prove` (guests, rate-limited), `pin_after_approval`, `forget`, `register_released_start`, `weekly_line` (hooks, weekly) |
| `private_network/waiting.py`, `thinclient_approval.py`, `api.py`, `rules.py` | the six characters on the waiting page and in the typed code; the pin at the admin's approval; the pin dropped on remove and expire; a typed code with the six still approves |
| `integrations/headscale/thinclient_approval.py` | `/renew`: a thin-client node with this machine key and name gets its expiry moved on; its own daily limit (`renew_per_day`, 500, 1 to 2000) |
| `integrations/headscale/approve-thinclient.sh` | a code with the TPM's six is tried again without them |
| `integrations/thinclient/rootfs/usr/local/lib/thinclient/tctpm.py`, `sbin/thinclient-tpm`, `sbin/thinclient-tailnet` (`tpm_proof`, `shown_code`, `wait_for_approval`, `cmd_up`) | the PC's side, with tpm2-tools; never raises; not on a desk VM |
| `integrations/thinclient/release_starts.py` | a version's starts, for the ERP |
| tests | `tests/test_thinclient_tpm_proof.py` (the checks with a TPM made in software; on CI the whole proof with tpm2-tools on swtpm), `tests/test_thinclient_tpm_erp.py`, `tests/test_thinclient_tpm_makers.py` (on CI also an EK certificate from swtpm's test CA) |

Refusal codes (the PC's log and the Activity Log): `challenge_unknown`, `secret_mismatch`, `quote_malformed`,
`quote_signer`, `quote_signature`, `quote_nonce`, `quote_pcrs`, `log_malformed`, `log_mismatch`, `secure_boot_off`,
`start_programs`, `start_kernel`, `start_initrd`, `start_cmdline`; at the challenge `ek_malformed`, `ek_not_standard`,
`ak_malformed`, `ak_not_attestation`; and `tpm_blocked`, `tpm_other_name`, `renew_off`, the approval service's
`unknown_node` and `node_expired`. Results that are not refusals: `approved`, `renewed`, `recorded` (a TPM nobody
approved yet: the page shows).

| Setting | Default | Range | Who |
|---|---|---|---|
| `thinclient_tpm_self_approve` (Phone App Settings) | yes | yes or no | the owner; no: every PC waits for the admin |
| `thinclient_tpm_renew` (Phone App Settings) | yes | yes or no | the owner; no: keys run out after their days |
| `renew_per_day` (approval service) | 500 | 1 to 2000 | the operator |

### Setup checklist

1. The approval service is updated (its `/renew`), and the control server's approval command.
2. The ERP has the two doctypes (migrate) and the settings at their defaults.
3. Each released version's starts are registered (`release_starts.py`, then `tpm.register_released_start`).
4. Each PC is approved once by the admin with its TPM's six characters (`docs/sop/thin-client-approval.md`).
5. To take one PC's trust away: `docs/sop/thin-client-tpm.md`.

## 29. The update's seal before a slot switch, the seal's prediction, and the thin client first once (update after 20261224)

### The seal before a slot switch (owner, 23 December 2026)

- **Before:** the stick's update could switch slots although the step that seals the vault for the new slot had quietly
  done nothing: the switch went on with no seal, the new slot's vault did not open, and the start gave way.
- **Now:** `thinclient-stick` (`sealed_for_next`) lets the switch go only when the seal was made, or when this device's
  vault needs none (no vault, or a vault not sealed to what started). When the vault is sealed to what started and the
  seal step made nothing, or failed, the switch is held: the PC stays on the version it runs, and `thinclient-stick
  status` prints "A NEW VERSION WAITS FOR ITS SEAL: ... the PC stays on the version it runs" (support and SSH only; no
  new text on any screen). The next update tries again.
- **The prediction (owner, 22 December 2026):** systemd-boot joins several start-up files into one and pads each but
  the last to 4 bytes before the kernel measures them; the seal's prediction (`seal_starts`, `tcseal.initrd_digest`)
  now does the same, so an entry with two start-up files is sealed right.

### The thin client first, once, from the stick (owner, 23 December 2026)

- The stick's "Start installed thin client", and the restart after "Update the installed thin client from this
  stick", start the installed thin client once (a one-time entry for the next start), whatever the PC's list starts
  first; later starts follow the list as before.
- On a PC with Linux, not Windows, next to the thin client, `boot_menu.default` `other` keeps the thin client first:
  "Windows first" is only for Windows.
- **Code:** `thinclient-menu` (`installed_once`), `thinclient-stick` (`windows_found`, `menu`, `sd_conf`,
  `sealed_for_next`, `boot_sealed`), `tcseal.py` (`initrd_digest`); tests `tests/test_thinclient_menu.py`,
  `tests/test_thinclient_install.py`, `tests/test_thinclient_seal.py`.

## 30. Updates approved on an administrator's phone (owner, 25 December 2026: "7= go, for TC too"; built, switched off; switched on through the signed settings, one way)

An administrator approves each thin-client update on their phone with the fingerprint, once for all PCs; any one
administrator is enough, and no key of ours outside a phone signs updates any more. The thin client reads the same
update list v2 as the Windows client (`integrations/desktop-client/CONTRACT.md` section 11, fixed on 25 December 2026).
This build carries the checker, switched off. It is switched on through the signed settings, one way (owner,
25 December 2026, option B; see "The switch" below); dropping today's key is a separate step for the owner (see
"Moving over" below).

### What the thin client trusts today (looked up on 25 December 2026, branch `tc/next-1224`)

- **One update key of ours** (gpg), its public half and an offline spare (P222) built into every image as
  `/etc/thinclient/update-keyring.gpg` (`customize.sh`, from the profile's `update_keyring_b64` and
  `update_spare_keyring_b64`). It signs `latest.json`, which names the size and SHA-256 of every system file, the
  install bundle, the boot files and the piece index of delta updates. Everything else follows from that one signature.
- **Who trusts it:** `thinclient-stick update` (`verify_manifest`, gpgv over `latest.json.sig`); `thinclient-stick
  good` (`backfill_list`: a slot without a list fetches the published one); `tc-verify-slot`, the check at every start
  in the start-up image (`0031-thinclient-verify`; the initramfs hook copies gpgv and every `update-keyring*.gpg`);
  `thinclient-buildvm fetch` (the build VM's `builder/latest.json`, the same key); `release_scan.py` (which keys an
  image may carry); the test add-on (`test_addon.py`) adds a throw-away test key for test rounds only.
- **The settings are signed with another key,** the company's settings key: the settings file, the enrolment bundle
  (whose code is that key's fingerprint) and the LocalSend nudge. The settings carry the update address
  (`update_url`) and its speed, never an update key. They stay as they are.
- **The Windows installer** of the thin client checks its bundle against `SHA256SUMS` and, when given, that file's
  published fingerprint; it checks no signature.
- **A gap found on the way:** today's `latest.json` has no serial and no last day. A stick takes any list signed by
  the key whose version is in neither slot, so whoever controls the update address can offer an older signed release
  again. The phone's list closes this (a serial never below the highest taken, 60 days), once it is switched on.

### The checker (built; off)

- **`tcphoneupdate.py`** (`rootfs/usr/local/lib/thinclient/`), Python's standard library only (the image has no crypto
  package; the ECDSA P-256 check is written out, for verifying only). The form is kept in one block at its top, so a
  later change of the contract is made in one place.
- **The thin client's list:** product always `thinclient`; channel `stable` (`trial` for test builds); the package is
  `latest.json` itself (its size and SHA-256), so the stick's list of files, piece index and delta updates stay as
  they are; the version is the short number without the v (`1.14` for v1.14), which must equal `latest.json`'s
  `short`. A test build's "v1.N test" counts on the trial channel only.
- **Its own phones:** the thin client has its own lists of phones and its own chain. The first list is built into the
  image (the owner's phone counts from the start); a new administrator's phone counts after a phone that counts
  approved a list with it. A phone approved for the Windows client does not count for the thin client.
- **What the thin client cannot carry out is refused:** `paused`, `paused_below` and `too_old_after` (it has no pause
  and no last day). A list with any of them is refused (`list_invalid`), because the administrator approved it.
- **The switch:** off unless one of two files is there, both `{"mode", "channel", "trusted_phones"}`. Without either
  the mode is `off` and nothing is fetched. `key-and-phone`: after today's gpgv check held, `thinclient-stick update`
  also fetches `<update_url>/latest.list` and needs a phone's approval of this very `latest.json`; both must hold. A
  mode without the key is refused on purpose. A file that is there but damaged refuses updates (`config_damaged`,
  `config_phones`).
  - `/etc/thinclient/update-approval.json` in the image. When an image carries it, it wins and the settings' key is
    left out (journal line). No image carries it.
  - **From the signed settings, one way** (owner, 25 December 2026, option B). The image comes with the switch off.
    After the ERP release the administrator puts the thin client's first list of phones and the switch into the
    company's settings profile, and signs the settings as usual:
    `"update": {"phone_approval": {"mode": "key-and-phone", "trusted_phones": <list>}}`, where `<list>` is the
    `trusted_phones` the ERP's `desktop_updates` first list of phones answers for product `thinclient`, exactly as it
    gives it (`v` 1, `product` `thinclient`, `channel` `stable` or `trial`, `serial`, 1 to 20 `phones`; no `prev`).
    `{"mode": "off"}` and leaving the key out are off. Any other value refuses the whole settings file, as other bad
    settings do (`tcsettings.phone_approval_errors`). While off the key is left out of the signed file, so older
    images still take it.
  - The first applied settings file that switches it on writes `update-approval.json` on TC_DATA
    (`/run/thinclient-data/update-approval.json`, beside the kept links; also at the start from the last good copy),
    so it holds after a restart. **From then on it is one way:** a settings file that leaves the key out, switches it
    off or carries another first list changes nothing; that key is left out with one journal line ("update.phone_approval
    left out of settings serial N: phone approval of updates is on for good on this PC ...") and the rest of the file is
    applied. Later lists of phones come only through the phone-approved chain (CONTRACT.md section 11).
  - **Why one way:** the settings are signed with the company's settings key, not the update key. Without the latch,
    whoever held that key could switch the phone check off again, or put their own phone in as the first list.
  - **What it does not cover:** whoever can write TC_DATA can delete the kept switch (as they can drop kept links); the
    next settings file that carries the key switches it on again. A damaged kept switch refuses updates
    (`config_damaged`) until settings that switch it on write it again. A PC without TC_DATA keeps the switch in memory
    only, as its settings. The contract's "new beginning" (all phones lost: a first list with a higher serial) cannot
    reach a thin client through its settings once it is on: that PC needs its kept switch removed or a fresh stick.
    How to handle it is for the owner.
- **What the PC keeps:** the links of the chain it took and the highest serial, in
  `/run/thinclient-data/update-phones.json` (TC_DATA). They are checked again from the image's first list at every
  read: whoever can write the stick can drop links (go back to older phones), never add one.
- **Codes** (log only, never on a screen): `list_missing`, `list_too_large`, `list_damaged`, `list_invalid`,
  `list_product`, `list_channel`, `list_serial`, `list_expired`, `list_not_yet`, `approval_unknown`,
  `approval_other`, `approval_damaged`, `approval_clock`, `chain_broken`, `config_damaged`, `config_phones`,
  `package_other` (the approval is for another `latest.json` or version).
- **What the build hands the ERP's publishing side** (`desktop_updates`, getting a thin-client product): product
  `thinclient`; package name exactly `latest.json` (the contract's pattern with the ending `.json`); package size at
  most 65,536 bytes (a list is a few KB); its SHA-256; version = the short number without v. The published file lies
  at `<update_url>/latest.list`, beside `latest.json` and `latest.json.sig`, where the stick already fetches.

### Moving over from today's key (proposal, for the owner; nothing decided)

1. **The bridge update,** signed with today's key: images in the field (v1.13, v1.14) check gpgv only, so the first
   update that carries the phone check can reach them only with the key's signature. It carries the checker, switched
   off. After the ERP release the thin client's first list of phones (the owner's phone) and the switch at
   `key-and-phone` come in the signed settings, one way (owner, 25 December 2026, option B; see "The switch"). Before,
   this step had the bridge image carry the list and the switch.
2. **Both, for a while:** every later update is signed with the key and approved on a phone. A PC still on an older
   image takes it by the key alone, so no PC is stranded while some are behind. The support report shows which
   version each PC runs.
3. **Phone only,** once every PC reports the bridge or later: a later update (key and phone) changes the mode, after
   the owner decides it and the start-up check is solved (point 4). PCs that missed every update until then need the
   stick refreshed.
4. **The check at every start** reads gpgv and the key in the start-up image, which has no Python. Phone only needs a
   check there too (for example openssl, already in the image, with a small reader of the kept approval) or another
   way; to be designed before step 3.
5. **The old key afterwards:** the private halves (in use and spare) are destroyed, and an update removes
   `update-keyring*.gpg` from the images and from `release_scan.py`'s expectations. Until then the key alone is not
   enough in `key-and-phone`, but it still passes the start check of a slot written by hand. The build VM's
   images (`builder/latest.json`, the same key today) need their own approval (another product) or stay on a key:
   for the owner.

### If the ERP server is taken over

A change started on a computer reaches the phone through the server (P364), so a server that is taken over can put
another text, or the text of another list, before the administrator. (How the phone app shows the text is not
checked here: the app's side of P364 is not on this branch.) What still protects the thin clients:

- The thin client takes an approval only of the text it makes itself from the list it fetched: product, version,
  `Code` (80 bits of the SHA-256 of `latest.json`), channel, pause, and `List` (the full SHA-256 of the list). A text
  that differs by one byte is refused. So the server cannot get an approval of one list and use it for another,
  cannot change a list after the approval, cannot reuse a Windows client's approval, cannot replay an older list (the
  serial), and cannot stretch an approval past 60 days.
- It cannot add a phone without a phone that counts approving the new list of phones, whose text names every phone's
  code.
- **What it can do:** make an administrator approve the server's own list, by showing that list's text with a
  comforting reason. The text then shows the server's `Code`, not the build's. **The one protection left is the
  administrator comparing the `Code` on the phone with the code the build printed** (kept outside the ERP, in the
  release record), and, for a new phone, its code with the code shown on that phone. The request's `reason` is
  not checked by the thin client. In `key-and-phone` the key still stops such a list; in phone only, this
  comparison is the whole defence. An SOP for it is needed before phone only.
- It can also withhold updates or approvals: the PCs then stay on their version, and after 60 days without a new
  approval they take nothing until one comes.

### Code

- `rootfs/usr/local/lib/thinclient/tcphoneupdate.py`: the reader (`read_list`, `check_tc_update`), the switch
  (`approval_settings`: the image's file, else the kept one; `stick_gate`), the settings' value (`settings_switch`) and
  the one-way switch on TC_DATA (`settings_latch`, `APPROVAL_LATCH`), what the PC keeps (`kept`, `keep`).
- `rootfs/usr/local/lib/thinclient/tcsettings.py`: `DEFAULTS['update']['phone_approval']` (`None`, off),
  `LIMITS['update.phone_approval.phones']` (1 to 20), `phone_approval_errors`; left out of `update-notice.json`.
- `rootfs/usr/local/sbin/thinclient-settings`: `phone_approval`, after every applied file and at the start from the
  last good copy; its journal line once, not at every round.
- `rootfs/usr/local/sbin/thinclient-stick`: `update` calls `stick_gate` after `verify_manifest`.
- Tests: `tests/test_thinclient_phone_update.py` (also the settings' switch: off by default, on, after a restart, a
  switch-off and another first list left out, bad values refused, the image's file wins, a damaged kept switch), with
  the contract's 78 examples (a copy of the Windows client's
  `update/internal/wcu/testdata/list-v2.json` at commit 82adc9185, `tests/fixtures/tc_phone_update/list-v2.json`):
  all 78 read as for the Go reader, same code and same phones kept. A new copy of that file replaces ours.

### Setup checklist (when the owner turns it on)

1. The ERP's `desktop_updates` serves the `thinclient` product and publishes `latest.list` at the update address.
2. The owner makes the thin client's first list of phones on the ERP (`desktop_updates` first list of phones, product
   `thinclient`, on their own signed-in computer) and compares the phone's code it answers with the code on their
   phone.
3. The answer's `trusted_phones` goes, unchanged, into the company's settings profile as
   `"update": {"phone_approval": {"mode": "key-and-phone", "trusted_phones": ...}}`; the settings are signed and
   published as usual. **This cannot be undone through the settings:** check the list first. Each thin client's journal
   then says "phone approval of updates switched on for good".
4. Each release: the build prints the code of `latest.json`; the administrator compares it with the phone before
   approving.

## 31. The thin client proves itself for a session's ticket (P394; owner, 25 December 2026)

The owner, 25 December 2026: "the ERP gives a thin client session only to a TC that proves itself; with a security chip
(TPM) by the chip's proof, without a chip the approved private-network key counts". **The exchange itself is the
shared contract, `integrations/desktop-client/CONTRACT.md` section 14** (written with the ERP's side, final at commit
c8464c0c5; this section follows it and describes the thin client's part; where they differ, section 14 counts).

### Workflow

- **At each start** the thin client has an Ed25519 session key (`thinclient-tailnet`, `session_key`). With a TPM it is
  new at each start and stays in memory; the start's TPM proof (section 28) carries its public half (`session_key`),
  and the quote covers it, so the ERP keeps it for this thin client. The prove call also carries `key_signature`: the
  session key's own signature over six lines (`tc-start-v1`, the site, the challenge's `id`, the machine key, the name,
  the session key), which the ERP reads only when the proof fails, so a failed proof ends an earlier approval only with
  the key holder's word. Without a TPM, and on a desk, it is kept beside the
  node's saved state (root only) and counts once an administrator approves the waiting entry that carried it.
- **Waiting for an administrator's code** (a new PC, no TPM, a desk, a TPM not approved yet, a proof that failed): every
  waiting message carries the key (`renew_key`), with or without the TPM's six, under the name the thin client joins
  with (a desk: `<PC's node name>-d<N>`, its own line, its own code and its own key, never a TPM's six: the PC's TPM
  never speaks for a desk). After that approval a PC with a TPM proves
  itself once more without a code, so the ERP keeps the key by the TPM too.
- **While it runs** a PC with a TPM proves itself again every 12 hours (`thinclient-tpm-reprove.timer`,
  `thinclient-tailnet prove`), as the ERP keeps a key for a limited number of days.
- **Each session:** the Desk asks the ERP for a one-time challenge, hands it to the thin client's helper
  (`POST /session/proof` on 127.0.0.1:8768, with the same checks as `/session/begin`), and sends the answer with its
  ticket request. The helper passes it to `thinclient-profile-ctl` (root), which signs only for its own next session
  id, its own device, Work or Personal, over seven lines: `tc-session-v2`, the site, the challenge, the session id, the
  device, the profile and its own old name `was` (as `/session/status` gives it, never from the page; empty when there
  is none, so the text then ends with a line feed). The person sees nothing.
- **When the ERP asks every session for a proof** (its switch on: `offer` says `"ticket_proof": "on"`) and this start's
  key does not count, the thin client asks for a new code: once per start, only while nobody is signed in on it (the
  new join request cuts its private network), never on a PC that only hosts desks. It gives up its login and joins
  again: today's approval page with a new code, the TPM's six where it has a TPM, and the waiting messages with the
  key. No new text. While someone is signed in it waits until they are out.
- **When the ERP refuses a proof that was sent** (for example the key's row is gone after the PC was removed), the Desk
  tells the helper once (`POST /session/proof-refused` {session_id}, answered `{"ok": true}`); from then on this start's
  key does not count, as after a failed proof, and the new code above follows.

### Logic

- **Why a person's own PC gets no ticket:** it can ask for a challenge (it is signed in), but it has no key the ERP
  kept: the key never leaves the thin client (root only), and the ERP takes it only through this thin client's TPM
  proof or an administrator's approval of this thin client's waiting entry. **Why a recorded answer does not work
  again:** the challenge is used once (a wrong try uses it up too) and is bound to the signed-in person, the session
  id, the device and the profile.
- **The device of a session is the node's name** (replaces the name made from the first network card, 25 December
  2026): on a PC the name `thinclient-tailnet` joins with; on a desk `<PC's node name>-d<N>`. On most PCs this is the
  same text as before; it differs on a PC whose name came from its Wi-Fi card, a hardware ID or a random end, and on
  every desk (before: the desk VM's own card). When the old name differs, `/session/status` gives it as `was`, and the
  thin client sends it with `offer`, so a site or hours set under the old name still count (not signed).
- **A desk never joins under a name of its own** (replaces "with no answer within 30 seconds it takes a name of its
  own", section 26 item 6): the PC writes its node name before it joins (before: only after), and a desk that has no
  answer from its PC does not join yet and asks again 30 seconds later. A desk that joined under a name of its own
  before this update asks for `<PC's node name>-d<N>` at its next start with its saved node; whether the control server
  then shows the new name in its node list is not checked yet on a real control server. The desk's screen shows
  nothing new.
- **When a key counts:** kept after a TPM proof, or taken by an administrator's approval. The first failed TPM proof of
  a key ends an approval given before it; an approval given after it stays when a later try of the same start fails
  again, so the 12-hourly try locks nobody out.
- **Ed25519 by the image's openssl** (no new package; the image has no Python library for it).

### Code

- `rootfs/usr/local/lib/thinclient/tcproof.py`: the signed bytes (`session_text`: `tc-session-v2`, the site, the
  challenge, the session id, the device, the profile, `was`, joined by line feeds; `start_text` and `start_signature`
  for `key_signature`), the site (`site`: `https://<host>` in
  lower case from the image's own Desk address), the key (`ensure_key`, `public_key`, `sign`), when it counts
  (`accept`, `note_failed`, `refused_by_erp`, `counted`), the helper's checks (`proof`; refusals `bad-request` 400, `not-this-session`
  409, `no-key` 409), signing given bytes with this start's key for another contract section (`sign_with_session_key`,
  root only), the device (`node_device`) and the new code (`needs_new_code`).
- `tctpm.py`: `session_key` in `challenge`; the quote's bytes end with a zero byte and the key only when the ERP
  answers `"session_key": true` (`nonce`); `key_signature` in the prove call whenever `session_key` was sent
  (`key_signer`); `kept` in `prove`'s answer.
- `tcwaiting.py`: `renew_key` in every waiting message. `tcsession.py`: `was` and the switch (`proof_switch`, the one
  place that reads it; "on" or "off", missing = off) in `offer`.
- `thinclient-tailnet`: `session_key`, `approved_with_key`, `cmd_prove`, `cmd_new_code`; the PC's node name before the
  join; a desk without its PC's name does not join. `thinclient-profile-ctl`: the `proof` and `proof-refused` requests, `device`, `was`,
  `new_code`. `thinclient-web-helper`: `POST /session/proof`, `POST /session/proof-refused`, `was` in `/session/status`. `tcdesks.py`:
  `kept_desk_name`; an answer without a name is asked again.
- Units: `thinclient-tpm-reprove.timer` and `.service` (every 12 hours), `thinclient-tailnet-new-code.service`.
- Tests: `tests/test_thinclient_session_proof.py` (with section 14's test values), `tests/test_thinclient_desk_screens.py`.

### Setup checklist

1. The update with P394 on the PCs; the ERP with section 14's side.
2. The ERP's switch stays off until the new image runs everywhere; then on, once the session list shows no "none".
3. A PC approved before this image without a TPM needs one new approval: once the switch is on, it asks for it itself,
   at the sign-in page.

**Not shown yet, only on a real PC:** the TPM proof with `session_key` and the 12-hourly try on a real TPM; the new join
request after `tailscale logout` on the real control server (same node and name kept, today's page shown); a desk's
new name at its next start.

## 32. Who may view a thin client's screen: the owner's list in the ERP (P198; owner, 25 December 2026)

**Replaced on 26 December 2026 by section 34** ("Get help", CONTRACT.md section 17): the owner's list, `may_view` and
every direct viewer are gone from the thin client. What stays: the road to the ERP, the session key, the codes and the
times (20 and 50 seconds). Kept below so the history can be read.

The owner's list "Who may view screens for support" (the agreed list of the Windows client and the thin client of 25
December 2026, section 6) holds for thin clients too. **The exchange is the shared contract,
`integrations/desktop-client/CONTRACT.md` section 15**; where this section and the contract differ, section 15 counts.
The ERP's side is `erpnext_drive_integrations/private_network/support_viewers.py`.

### Workflow

- **The owner** puts the persons who may view screens for support on the list in the ERP. **The list is empty until
  then: with this update nobody can view a thin client before the owner fills it.**
- **A person on the list** joins the private network as themselves (SOP `thin-client-image.md`, "Support with the
  person's consent", step 1) and connects their viewer to the thin client as before.
- **The thin client** (`thinclient-vnc-gate`) checks the caller before the person at the screen is asked:
  1. a node with any tag (`tag:admin` included) or without a sign-in name names no person: refused, nobody is asked.
     A computer joined with a tag can no longer view by its tag alone;
  2. a sign-in name over 140 characters, or with a control or invisible formatting character: refused;
  3. it asks the ERP, waiting at most 10 seconds. Only a yes lets the person be asked; anything else closes the
     connection, and the person sees nothing.
- **The person at the thin client** still allows or declines (~~"Support wants to see your screen: Allow / Decline", as
  before~~; replaced on 26 December 2026 by the texts of section 33); the banner with **End now** and both time limits stay.
- **While the prompt is open and while the view runs** the thin client asks the ERP again every 20 seconds, beside the
  copying of the picture: a no (or the ERP no longer knowing this thin client's key) ends the view at once; with any
  other answer, or none, the view goes on and ends when the last yes is 50 seconds old. A name the owner takes off the
  list ends a running view within about 20 seconds.
- **A thin client whose key the ERP did not keep** (no TPM proof and no administrator's approval with this image,
  section 31) gets `not_known` and cannot be viewed until its next proof or approval. An older image does not ask, so
  nothing changes on it.

### Logic

- The list decides who views, not the computer (owner, 25 December 2026; the contract's section 15). This replaces,
  for thin clients with this update, "a signed-in administrator looks" (P348, 21 December 2026, the bullets at the top
  of this guide): a person on the owner's list looks. The private network's rules still decide who can reach the port.
- The question is signed with this start's session key (section 31; no second key), under its own first line
  `tc-support-v1`, so a session's proof is never a question here, nor the other way round. Only the gate signs it,
  itself, as root: `/session/proof` and `thinclient-profile-ctl` still sign session proofs only, so the browser and
  the page never reach this signature.
- The question holds no time and no nonce (the ERP's side: it only reads). A recorded question asks only about the same
  person on the same thin client; every connection asks again, and a late yes counts from when its question was
  sent, never from when it arrived.
- Asking while the prompt is open too (the contract asks only while the view runs) keeps the last yes fresh when the
  view starts, so a slow "Allow" (the prompt waits up to `support.consent_timeout_seconds`, at most 120) does not end
  the view at once. A no that arrives while the prompt is open refuses the view after an "Allow".

### Code

- `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcsupport.py`: `refusal` (the checks before the
  prompt), `support_text` (the five lines), `Asker` (the call), `read_answer`, `machine_key` (from tailscaled's state
  file, named on its own command line: the same 32 hex digits `waiting.announce` and `tpm.prove` send), `Watch` (every
  20 seconds, the 50-second rule on a monotonic clock).
- `integrations/thinclient/rootfs/usr/local/sbin/thinclient-vnc-gate`: `whois` (now with the node's tags), `Gate.handle`
  (the checks, the first question, the prompt, the view), `join` (ends the view when `Watch.reason` says so).
- **The call:** `POST https://<site>/api/method/erpnext_drive_integrations.private_network.support_viewers.may_view`,
  JSON `{machine_key, name, viewer, signature}`: `machine_key` 32 lower-case hex, `name` the node name the key was kept
  under (`tcproof.node_device`), `viewer` the sign-in name unchanged, `signature` 128 lower-case hex,
  `tcproof.sign_with_session_key` over `tc-support-v1`, the site (`tcproof.site` of `/etc/thinclient/desk-url`), the
  machine key, the name and the viewer, joined by line feeds, none at the end. No cookie, the normal TLS check, no
  redirect followed. The answer, in `message`: `{"ok":true,"allowed":true|false}` or `{"ok":false,"code"}` with
  `bad_request`, `not_known`, `bad_proof`, `too_many`, `not_available`. Another HTTP status, a time-out or an unreadable
  text is no usable answer.
- **Numbers** (the contract's, constants in `tcsupport.py`, not settings): `ASK_SECONDS` 10, `EVERY_SECONDS` 20,
  `GRACE_SECONDS` 50, `VIEWER_MAX` 140.
- **The record:** the journal and `support-log.jsonl`, one line per request and answer as before, also for a refusal
  before the prompt and an end by the list. New `answer` values (log words, on no screen): `refused: tagged device`,
  `refused: no person`, `refused: not on the list` (`allowed: false` or `not_known`), `refused: no answer from the ERP`
  (every other answer, and a thin client whose key does not count, `no key`), `session over (not on the list)`,
  `session over (no answer from the ERP)`. The line's `erp` field holds the ERP's answer. A refused name is escaped in
  the journal line, so it cannot forge another line.
- **No new text on any screen.**
- Tests: ~~`tests/test_thinclient_support_viewers.py`~~ (removed with section 34; the contract's test values, the signature recomputed, the call's
  form, refusals, time-outs, the empty list, replays, an end by the list), `tests/test_thinclient_consent.py`.

### Setup checklist

1. The ERP's side (`support_viewers.may_view`) is on the site the thin clients use, and the thin clients' keys are kept
   there (section 31).
2. The owner puts the persons on "Who may view screens for support".
3. Each of them joins the private network as themselves, without a tag, and connects as in the SOP.

**Not shown yet, only on a real PC and the test site:** the question to the real ERP over the private network (the
site's name resolving to its private address on the thin client), its TLS check, a real session key from a TPM proof
or an approval, `tailscale whois` naming a tagged node and a person on a real control server, and a view ended by the
list on a real viewer.

## 33. Get help, the extension's part: the question, the strip and the road to the gate (P198; owner, 26 December 2026)

"Get help" lets a helper see the person's window inside the Desk, view only. **The exchange is the shared contract,
`integrations/desktop-client/CONTRACT.md` section 17**; where this section and the contract differ, section 17 counts. This
section covers the thin client's own browser extension (the consent extension) and its native helper. The support gate
(`thinclient-vnc-gate`, `tcsupport.py`), the ERP's `support_help/` and the Desk's page are described with their own parts.

### Workflow

- **The Desk's page** shows "Get help" only on an image whose `tc-info` lists `support` in `can` (agreed for section 17,
  26 December 2026); an older image sends no `support`, and the Desk then offers nothing.
- **The Desk's page** (the person's Desk, once a helper has taken the request) posts `support-open` with the request's id,
  and while the view runs `cover` messages with what the picture must hide, then `support-close`. It never draws the
  question or the strip.
- **The extension** takes these only from the Desk's own page, passes them through its native helper to the gate, and
  hands the gate's answers (`cover-ok`, `support-state`, `support-ended`) back to the Desk's page only.
- **The person** sees the question, drawn by the extension over the page with the ERP's helper name:

  | Situation | Text | What the person can do |
  |---|---|---|
  | A helper asks to see the window | "{helper} wants to help you and asks to see this window. Nothing is shown unless you allow it. You can end it at any time." | **Allow** or **Decline** |
  | The helper is seeing the window | "{helper} is seeing this window." (a strip at the top) | **End now** |
  | The page is covered (the helper sees grey) | "{helper} can't see this page." (the same strip) | **End now** |

  The question and the strip go when the gate says the request was withdrawn or the view ended. Every other message
  ("ended", "connection lost" and so on) is the Desk's, not the extension's.

### Logic

- **The question and the strip are ours, never the page's** (agreed between the thin-client and Windows-client sessions, 26 December 2026; contract section 17, step 5; the texts are the owner's of 26 December). They
  are drawn in a closed shadow root that the page cannot reach. **Only a real click counts** (`event.isTrusted`) for
  Allow, Decline and End now, so a page's script cannot press them. A page's script that removes our element, changes its
  style, sets it hidden or adds an element after it gets it back at once: while the question or the strip shows, our
  element is put back and kept the page's last element, with its own style. These texts replace the support texts of
  section 32 and the top of this guide ("Support wants to see your screen", "Support (…) is seeing your screen.").
- **The strip's text follows the gate.** The gate sends `strip {covered: true|false}`; the strip shows "can't see this
  page" only when the gate says so, otherwise "is seeing this window", so the person is never told the helper sees nothing
  when it might see something. A page opened during the view shows the strip as it stands.
- **Only the Desk's own page reaches the gate**, and only from its top frame: the page posts to its own window
  (`event.source` is the window and `event.origin` its own address), the content script runs in the top frame only, and
  the background checks again that the sender is the Desk's address (`desk.json`, written from the signed settings by
  `tcsettings.own_hosts`) and frame 0. A message from any other page, from a frame, or from another extension is dropped
  and reaches nothing. The page can never answer the question or end a view through this road: `answer` and `end` come
  only from our own buttons.
- **The shapes are checked three times** (content script, background, native helper), and each message is rebuilt with
  its own fields only: `support-open {view}` (the request's id: exactly 32 lower-case hex); `cover {seq,
  all, boxes}` (`seq` a whole number from 0, `all` true or false, `boxes` at most 32, each four numbers, width and height
  not below 0, no number beyond 100000; with `all: true` the boxes are dropped); `support-close`. Anything else is
  dropped, and the Desk then gets no `cover-ok`: the gate's 2-second rule ends the view (`cover_failed`), the safe side.
- **When the Desk's page goes away, the view is closed** (review finding, 27 December 2026): a sign-out, a reload, a
  crash or the tab closing used to say nothing, and the gate kept the last boxes, so the next page in that tab could be
  seen until the ERP's next no. Now the content script sends `support-close` on `pagehide` when its page handed a view
  over, and the background sends it when the Desk tab's top frame commits a new document (a load or reload, whatever
  the address) or the tab closes. An in-page history change keeps the page and its covers, so it closes nothing; a frame
  inside the page changes nothing. Whichever comes first counts; a second one changes nothing at the gate.
- **The gate's answers go to the Desk's page only**: `cover-ok {seq}`, `support-state {state, helper}` (the state a lower
  case word, the name at most 140 characters) and `support-ended {reason}` reach the top frame of the tab that shows the
  Desk's address, never another page. A gate message of any other kind reaches no page (before, every unknown message
  was shown to every page).

### Code

- `integrations/thinclient/rootfs/usr/share/thinclient/consent-extension/content.js`: the question and the strip
  (`ask`, `banner`, `stripText`, `show`), the `isTrusted` check, the guard that puts our element back.
- `.../consent-extension/desk-support.js` (new; top frame, document start): `fromDesk` (the page's three messages),
  `toDesk` (the gate's three answers). Registered in `manifest.json` with `all_frames: false`.
- `.../consent-extension/background.js`: `SCREEN` (`request`, `withdrawn`, `active`, `strip`, `ended`: to every page),
  `DESK_ONLY` (`cover-ok`, `support-state`, `support-ended`: `toDeskPage`), `SUPPORT_FROM_DESK` with `supportShape` (the
  Desk's address and frame 0 only), and `answer` / `end` rebuilt with their own fields.
- `integrations/thinclient/rootfs/usr/local/sbin/thinclient-consent-host`: `CAN` has `support` (in `tc-info`'s `can`);
  `support_shape` and `gate_line` (what goes to
  `/run/thinclient/consent.sock`); the gate's lines come back unchanged and the extension decides which page gets them.
- **The messages on `consent.sock`**: to the gate `answer {id, answer: accept|decline}`, `end`, `support-open {view}`,
  `cover {seq, all, boxes}`, `support-close`; from the gate `request {id, who, device, timeout}` (`who` is the ERP's
  helper name), `withdrawn`, `active {who}`, `strip {covered}`, `ended`, `cover-ok {seq}`, `support-state {state,
  helper}`, `support-ended {reason}`.
- **On the page's window**: the page posts `{source: "desk", type: "support-open" | "cover" | "support-close", ...}`; the
  extension posts `{source: "thinclient", type: "cover-ok" | "support-state" | "support-ended", ...}` to the page's own
  address.
- **Numbers** (constants, the contract's, not settings): at most 32 boxes; a coordinate at most 100000; a helper name at
  most 140 characters; a request id exactly 32 lower-case hex (contract section 17, "Exact forms"; ~~at most 140
  characters~~ until 26 December 2026).
- **No setting**, and no text on the screen beyond the three of the table.
- Tests: `tests/test_thinclient_get_help_extension.py` (the three texts and the buttons, `isTrusted`, hiding, each
  message both ways, the address and top-frame checks, the shapes, the native helper's line);
  `tests/test_thinclient_consent.py` (the existing prompt checks).

### Setup checklist

1. The image carries this extension (it is in every image; nothing to switch on).
2. `desk.json` names the Desk's address (the signed settings' `desk`), as for the Web app's token.
3. The gate (`thinclient-vnc-gate`) speaks the messages above; the Desk's page posts its three.

**Not shown yet, only on a real PC with the test site:** the question and the strip drawn by a real Chromium over the real
Desk (only a fake page in Node so far), the road Desk page to gate and back with the real gate, and a hostile page's
attempts on a real browser.

## 34. Get help, the support gate's part: the ERP's view, the relay and the grey boxes (P198, P347; owner, 26 December 2026)

A helper sees the person's screen inside their own Desk, through our relay on the server. View only, private network
only. **The exchange is the shared contract, `integrations/desktop-client/CONTRACT.md` section 17** (with sections 13 to
15 for the road to the ERP); where this section and the contract differ, section 17 counts. It replaces section 32 (the
owner's list, `may_view`) and the direct viewers of the SOP (UltraVNC on an administrator's computer). This section is
the thin client's support gate (`thinclient-vnc-gate`); the question and the strip the person sees are the consent
extension's (its own section), the ERP's `support_help/`, the relay and the Desk's page are described with their parts.

### Workflow

1. **The person** asks for help in the Desk. **A helper** (everyone above the person by `reports_to`, or an
   administrator; the ERP decides) takes it.
2. **The person's Desk** hands the view's id to the gate: `support-open {view}` on the consent channel.
3. **The gate** asks the ERP itself, `view`. Only `allowed: true` with a helper name goes on; anything else ends here
   (`support-ended`), and the person sees nothing.
4. **The consent extension** asks the person with the ERP's helper name (`request`) for the ERP's `answer_seconds` (its
   setting `support_help_answer_seconds`) when it is given and within 10 to 120, otherwise for
   `support.consent_timeout_seconds` (30 by default); only a real click counts.
5. **The gate** sends the ERP `answer`: `allow`, `decline` or `no_answer`. Only after the ERP took `allow` does it accept
   the relay's connection. A relay that dials once the person's Allow is on its way to the ERP is held, at most 10
   seconds, and judged when the ERP's reply is in. Once the ERP took the Allow the gate asks `view` again at once, so
   the Desk hears `support-state allowed` and uncovers without waiting for the next 20-second question.
6. **The relay** dials port 5900 on the thin client's private-network address and writes `support-v1 <view> <attempt>`;
   the gate checks the relay's name and tag, the view and the attempt, starts wayvnc (view only) and passes the picture through
   its proxy, with the grey boxes painted in.
7. **While the view runs** the gate asks `view` every 20 seconds. It ends when the ERP says no or allows without a
   usable attempt (at once), when the ERP
   has given no usable answer for 50 seconds after the last yes, at the earlier of the ERP's `seconds` (the time left)
   and 60 minutes, when the person presses **End now**,
   when the Desk sends `support-close`, or when the ERP names another helper, attempt or relay. The gate tells the ERP `ended:<reason>`
   where it decided the end itself (`ended_person` for **End now**, `time_limit`, `lost`).
8. **Asked again:** after `no_answer` the helper may ask again with the same id (the ERP raises the attempt and makes a
   new challenge). The gate takes a `support-open` for an id it has had before as a new view: the ERP is asked again and
   the person is asked anew. An attempt that already had its relay connection is never viewed again (`refused: the
   attempt was used`, and the person is not asked).

### Logic

- **The device believes no page** (contract section 17). The Desk only names the id; who may help, the helper's name,
  the attempt and the challenge come from the ERP's signed exchange. Without this start's session key
  (section 31): no view.
- **Only the relay connects** (owner, 26 December 2026): a connection is accepted only from a node with the tag
  `tag:support-relay` (`tailscale whois`), only while an allowed view is open and not yet connected, and only with the
  first line `support-v1 <view> <attempt>\n` for that view and the attempt the person was asked about. Everything else
  is refused and closed, and logged. Administrators' devices, `may_view` and the owner's list are gone.
- **Only the relay the ERP names** (contract section 17, the Windows client's security review, 27 December 2026): the
  ERP's `view` answer carries `relay`, the relay's full name on the private network, lower case, no dot at the end (the
  site's `cloud_support_relay.node`). The gate takes a connection only from the node whose `tailscale whois --json`
  `Node.Name` (lower-cased, one dot at the end taken off: the network gives `name.domain.`) equals it **and** that has
  the tag, so a stray node that was given the same tag cannot stand in for the relay. A wrong node is refused before
  the first line is read (`refused: not the relay`) and uses up no attempt. `allowed: true` without a usable `relay`
  (lower-case labels of a-z, 0-9 and '-', 1 to 63 each, at least one dot, 1 to 253 characters, no dot at the end;
  `tcsupport.relay_ok`) means no view, as a missing attempt does (`erp: no relay` in the log). A different `relay`
  during the question or a view ends it, as another attempt does.
- **A counter in place of the one-time secret** (owner, 27 December 2026, "no, in this build only"; contract section
  17): the ERP's `view` answer carries `attempt`, a whole number from 1 to 9999, while `allowed` is true, and 0 with
  `allowed: false`. `secret_sha256` is no longer read. `allowed: true` without a usable attempt (missing, 0, text, a
  boolean, over 9999) means no view (section 17): before the question the person is not asked (`not_allowed`), and
  during the question or a view it ends at once (`not_allowed`, not told to the ERP, as for another attempt; logged
  `refused: not allowed` or `session over (not allowed)` with `erp: no attempt`), not by the 50-second rule. The ERP raises the attempt
  whenever a helper takes the request or asks again, also when a helper drops it and another takes it, so the gate
  compares it only for "the same as when the person was asked", never for "the last one plus 1". The relay's first
  line carries it in decimal without a leading zero. **Exactly one relay connection counts per attempt**, and it counts
  once its first line is right, not when the port opens: a wrong first line uses up nothing (`refused: not this view`,
  `refused: another attempt`), a second connection with a right one is refused and closed (`refused: the attempt was
  used`). The gate remembers the last 64 attempts that had their connection, so a `support-open` for the same view
  and attempt later is never viewed again. The forms are read in one place, `tcsupport.relay_line` and
  `tcsupport.attempt_ok`. *Replaces* the one-time secret of 26 December 2026 (the first line `support-v1 <view>
  <secret>`, its SHA-256 compared in constant time with the ERP's `secret_sha256`, the secret counted once).
- **A fast relay is held, not refused** (review finding, 27 December 2026): the relay may dial before the ERP's reply to
  the Allow reaches the gate. From the moment the Allow is sent, a connection with the right view and attempt is held
  up to 10 seconds (`HOLD_SECONDS`) and accepted once the ERP took the Allow; it is refused when the ERP did not take
  it (`refused: the allow was not taken`) or the time runs out (`refused: the allow was not taken in time`). Its first
  line was right, so it is the attempt's one connection either way.
- **The helper is the same person, by name and attempt** (review finding, 27 December 2026; the attempt since the
  owner's counter of the same day): two people can share a name, so while the question is open, when the person
  answers and when the Allow is sent the gate compares both the ERP's helper name and its `attempt` with those the
  person was asked about. A difference while the question is open takes the question away at once (`withdrawn`) and
  nothing is sent to the ERP for it, because its request may now belong to another attempt; later it ends the view.
  Either way the end is `not_allowed`, logged as `refused: another helper` or `refused: another attempt` (`session
  over (another helper)` or `session over (another attempt)` during a view); the same holds for another `relay`
  (`refused: another relay`, `session over (another relay)`).
- **The Desk hears the Allow at once** (review finding, 27 December 2026): `support-state` comes only from a `view`
  answer, and the next question was up to 20 seconds away, so the helper saw grey that long. The gate now asks `view`
  right after the ERP took the Allow. Every end reaches the Desk as `support-ended` with its reason, also one before
  the first `allowed` state, and one the gate did not foresee (then `lost`).
- **One time for the question** (review finding, 27 December 2026): the ERP's `view` answer carries `answer_seconds`
  (the owner's setting `support_help_answer_seconds`, 30, 10 to 120). The gate uses it when it is a number within its
  own limits, 10 to 120; otherwise `support.consent_timeout_seconds`.
- **Any doubt about the Desk's page means grey** (review finding, 27 December 2026): when a consent connection drops
  (the browser, the extension or its helper went away) the gate covers everything at once; a new `cover` with a higher
  `seq` from a Desk that is there again shows it again. On `support-close` the gate covers everything at once, before
  the view ends.
- **The port is fixed at 5900** (contract section 17). `tailnet.vnc_port` is still accepted in a signed file so an
  earlier file passes, but its value is not used.
- **View only, twice**: wayvnc runs with `--disable-input` (the baseline of 21 December 2026), and the proxy drops
  `KeyEvent`, `PointerEvent` and `ClientCutText`; the person's clipboard (`ServerCutText`) never leaves either. Any
  message the proxy does not know ends the view, because its length is not known.
- **Raw pictures only**: the viewer's `SetEncodings` is rewritten to Raw, so the gate can paint grey into every row.
  A compressed rectangle ends the view. `SetPixelFormat` passes only before the first picture is asked for (a later one
  could leave a picture in the old format on its way) and only for true colour at 8, 16 or 32 bits.
- **A view starts covered.** The Desk sends `cover {seq, all, boxes}`; boxes are `[x, y, w, h]` in screen pixels, at most
  32, rounded outwards; `all: true` covers everything, `[]` shows everything. The proxy paints each row while holding
  the cover's lock and `cover` takes the same lock, so `cover-ok {seq}` goes out once no row without the boxes can leave;
  the wait is at most one row. An old `seq` gets no ok; a cover that cannot be read covers everything and gets no ok (the
  Desk then ends the view with `cover_failed` after 2 seconds).
- **The screen itself covers all**: another window of any program (the Web window, a page the Desk opened, a dialog),
  the locked screen, and the Desk put away. The gate watches sway (window and workspace events, and a look every half
  second for the lock); the Desk's own window must be the only window on the screen and have the keyboard. When sway
  cannot be asked, everything is covered.
- **The relay is told what is covered** (contract section 17, "Exact forms"): an RFB `ServerCutText` with exactly
  `support-covered-v1 all`, `support-covered-v1 part` or `support-covered-v1 none`, at the start of the first picture
  update it is about (and only when it changes). Every row of that update keeps the boxes it started with as well as
  any newer ones, so nothing the notice calls covered is shown before the next notice. The relay takes these out and
  passes no `ServerCutText` on, so the helper's viewer never sees the person's clipboard or the notice.
- **Exact forms** (contract section 17): the view's id is exactly 32 lower-case hex (the gate, the consent extension
  and its native helper refuse anything else), a challenge exactly 64, the attempt 1 to 9999 (owner, 27 December 2026;
  it replaces the secret of 64 and its `secret_sha256`); `until` is seconds since 1970 (0 before the Allow) and `seconds` the time left, counted
  here on the monotonic clock from when its question was sent, so a PC with a wrong clock still ends in time.
- **The strip follows the cover**: `strip {covered: true}` while the whole picture is grey (the helper sees nothing),
  `false` while any part is shown, so the person is never told the helper sees nothing when they might see something.
- **The record**: one line per event in the journal and `support-log.jsonl` (the view's id, the helper's name, the
  device, the relay's node, the time, the answer, and the ERP's answer in `erp`). No picture and no page name.

### The consent channel's messages (the extension builds to exactly this list)

| Direction | Message | Meaning |
|---|---|---|
| into the gate | `support-open {view}` | the Desk hands over the view's id |
| into the gate | `cover {seq, all, boxes}` | what to cover |
| into the gate | `support-close {}` | the Desk ends the view (it tells the ERP itself) |
| into the gate | `answer {id, answer}` | the person's click: `accept` or `decline` (as before) |
| into the gate | `end {}` | the person's **End now** (as before) |
| out of the gate | `request {id, who, device, timeout}` | ask the person; `who` is the ERP's helper name |
| out of the gate | `withdrawn {id}` | the question is taken away |
| out of the gate | `active {who}` | the view runs |
| out of the gate | `ended {}` | the view ended |
| out of the gate | `cover-ok {seq}` | no picture without this cover can leave any more |
| out of the gate | `support-state {state, helper}` | the ERP's state of the view and its helper, when either changes |
| out of the gate | `support-ended {reason}` | the view ended, with one of the ERP's reasons |
| out of the gate | `strip {covered}` | whether the whole picture is grey |

`support-ended` reasons the gate uses: `not_allowed` (the ERP said no, or named another helper or attempt, or the
attempt already had its relay connection), `lost` (no usable
answer, the relay or the screen closed, the picture's protocol broke), `declined`, `no_answer` (no click in time, or
nobody at the screen), `ended_person` (**End now**, or `support-close`), `time_limit`.

### Code

- `integrations/thinclient/rootfs/usr/local/sbin/thinclient-vnc-gate`: `Screen` (the consent channel), `Gate.open` and
  `_run` (the order), `_view` (the relay, wayvnc, the proxy, the ends), `Gate.relay` (the tag, the first line, the
  attempt, one connection per attempt), `whois` (the node's full name and tags), `_changed` (another helper, attempt
  or relay), `read_first_line`, `PORT` 5900,
  `RELAY_TAG`, `SPENT_KEEP` 64.
- `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcsupport.py`: `view_text`, `answer_text`, `Asker.view`,
  `Asker.answer`, `read_view`, `read_reply`, `attempt_ok`, `relay_line`, `relay_ok`, `node_name` (the forms, in one
  place), `Watch`
  (every 20 seconds, the 50-second rule, `take_challenge`).
- `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcrfb.py`: `Proxy` (the opening, `from_viewer`,
  `from_screen`), `paint_row`, `grey_pixel`, `covered_message`.
- `integrations/thinclient/rootfs/usr/local/lib/thinclient/tccover.py`: `read_cover`, `Cover`, `desk_alone`, `FocusWatch`.
- **The calls:** `POST https://<site>/api/method/erpnext_drive_integrations.support_help.device_api.view`
  `{machine_key, name, view, signature}` (signed: `tc-support-view-v1`, the site, machine_key, name, view) and
  `...device_api.answer` `{machine_key, name, view, challenge, answer, signature}` (signed: `tc-support-answer-v1`, the
  site, machine_key, name, view, challenge, answer), joined by line feeds, none at the end; Ed25519 by this start's
  session key; JSON, no cookie, the normal TLS check, no redirect, 10 seconds. Codes: `bad_request`, `not_known`,
  `bad_proof`, `too_many`, `not_available`; another status, a time-out or an unreadable text is no usable answer.
- **Numbers** (the contract's, constants, not settings): `ASK_SECONDS` 10, `EVERY_SECONDS` 20, `GRACE_SECONDS` 50,
  `CHALLENGE_SECONDS` 60 (a challenge is used only while younger than `CHALLENGE_USE` 45), `VIEW_MINUTES` 60 (or the
  ERP's `seconds`, whichever ends first), at most 32 boxes. **Settings:** `support.consent_timeout_seconds` (30, 10 to 120) and `support.max_session_minutes` (60, 5 to 480,
  never more than 60 here), owner-set in the signed settings file.
- **Log words** (`answer`, on no screen): `refused: not allowed`, `refused: no answer from the ERP`, `refused: no helper
  name`, `refused: busy`, `refused: not a view id`, `allow`, `decline`, `no_answer`, `closed by the Desk`,
  `refused: the ERP did not take the allow`, `refused: not the relay`, `refused: no view open`, `refused: not this
  view`, `refused: another attempt`, `refused: another helper`, `refused: another relay`, `refused: the attempt was used`, `refused: the allow
  was not taken`, `refused: the allow was not taken in time`, `relay connected`, `session over (...)`.
- **No text on any screen from the gate**: the extension draws the question and the strip.
- Tests: `tests/test_thinclient_support_help.py` (the calls and their signatures, the ERP's answers, the 20- and
  50-second rules, the 60-minute limit and the ERP's `seconds`, the order, asking again with the same id, the tag, the
  attempt and its one connection, the exact forms, the consent channel),
  `tests/test_thinclient_support_rfb.py` (fake RFB streams: the opening, the Raw rewrite, grey painting, dropped input,
  unknown messages, the order of `cover-ok`, the covered notice to the relay, covers rounded outwards, sway's focus).

### Setup checklist

1. The ERP's `support_help/` (`device_api.view` and `answer`) is on the site the thin clients use, and their keys are
   kept there (section 31).
2. The relay runs as a node tagged `tag:support-relay`, and the control server's policy opens TCP 5900 of
   `tag:thinclient` to that tag only (and no longer to `group:admins` or `tag:admin`).
3. The thin clients run the image with this gate; the SOP `thin-client-image.md`, "Support with the person's consent",
   describes the helper's steps.

**Not shown yet, only on a real PC with the test site:** the calls to the real ERP and its signature check, a real
relay's connection and tag, wayvnc's real picture through the proxy into a real viewer, the speed of Raw pictures over
the private network, sway's real focus events, and the short moment between another window appearing and its event
(a picture taken in that moment may show the other window before it is covered).

## 35. The business system's part: a session only for a thin client that proves itself, desks, and who may view for support (P394, P198; owner, 25 December 2026)

**State:** the server's part is built and off by default, not released. The thin client's part comes with its next image. Tried with stand-ins and made-up keys, not on a
real TPM and not with a real control server.

### Workflow

- **A person** notices nothing. When a PC cannot prove itself and the setting is `on`, the PC shows a code for the administrator once nobody is signed in on it.
- **The administrator** sees in the session list, column "Proof of the thin client", how each session was proven: `TPM`, `Approval` or `none`. An approval also takes over
  the PC's key ([SOP](../sop/thin-client-approval.md)).
- **The owner** switches off, `watch`, `on` in that order ([SOP](../sop/thin-client-tpm.md), E).
- **Support:** the thin client asks the business system before the question to the person, after Allow, and every 20 seconds, whether this administrator may view. It waits at most 10
  seconds; no answer is a no. An older image does not ask.

### Logic

| Rule | Who decided, why |
| --- | --- |
| A session is given only to a thin client that proves itself | Owner, 25 December 2026 |
| The security chip vouches for the PC's session key; without a chip the key taken over at the approval counts | Owner, 25 December 2026 |
| After a failed proof an administrator's code is needed | Owner, 25 December 2026 |
| `watch` first: nobody is refused | Design: older images and forgotten PCs show before anybody is locked out |
| `on` when every remaining `none` is a known PC and an administrator is there | Design, 25 December 2026; replaces ~~"on when no session says none"~~: during `watch` such a PC never asks for a new code |
| The PC's older name, whose settings still count for it, is part of what is signed | Design: a PC gets its own rules, not another's |
| An approval ends after a failed proof only when the key's holder signed that proof | Design: the public half of a key is no secret |
| Every desk has a key of its own; the approval of one never counts for another | Design: a desk's key taken from a PC opens nothing on the others |
| Removing a PC, or its end, deletes its keys and its desks' keys | Design |
| Who may view is the list "Who may view screens for support" | Owner, 25 December 2026; the owner's setting, administrators only (design) |

### Code

- `thinclient_sessions/ticket_proof.py`, `private_network/thinclient_keys.py`, doctype **Thin Client Key**. The PC signs (`tc-session-v2`, seven lines, the last its older name `was` or empty) a challenge of the business system for this one session, good for two minutes and once;
  the helper's calls are `POST /session/proof` (`bad-request` 400, `not-this-session` and `no-key` 409) and `/session/proof-refused`. Refusal of the business system: `tc_not_proven` (403; text to be agreed).
- At a start with a session key the PC sends `key_signature` with `tpm.prove` (`tc-start-v1`). It is read only when the proof fails; without it an approval given before stays.
- A desk is a name of its own, `<PC>-d<number>`, and sends its key itself.
- ~~`private_network/support_viewers.py`, `may_view`~~ (gone, 26 December 2026): `allowed`, or the codes `bad_request`, `not_known`, `bad_proof`, `too_many`, `not_available`. A device with a tag names no person and is refused.
- Interface: `integrations/desktop-client/CONTRACT.md`, sections 14 and 15.

| Setting (Phone App Settings) | Default | Allowed | Who |
| --- | --- | --- | --- |
| `thinclient_ticket_proof` | `off` | `off`, `watch`, `on` | owner |
| `thinclient_key_days`: how long a key vouched for by the chip counts | 7 | 1 to 30 days | owner |
| ~~`support_viewers`~~ gone, 26 December 2026: [help inside the Desk](support-help.md) | | | |

### Setup checklist

1. Update the approval service, then the business system with its migrate.
2. The owner fills the support list **before** the new image goes out, or nobody can view.
3. The image on every thin client; `watch` for a week at least; then `on` ([SOP](../sop/thin-client-tpm.md), E). Agree the text for a refused person first.

**What it does not do:** it shows that the PC is one we approved, not who sits at it, and not that a program running on it is unaltered beyond what the chip measured at the start (section 28).

## Colour themes (P198; owner, 28 December 2026)

The Desk's six colour themes (Unformat, Ocean, Forest, Plum, Brick, Graphite, each light and dark; the Desk's guide
[the Desk](desk-portal.md), "The colour themes", on the ERP branch) reach the thin client's own parts too, as in the Windows
client. Owner, 28 December 2026: "i asked other session to give coloured themes to wc. i need the same look in both
places. so get it here on tc".

**Workflow.** The person picks a colour or a mode in the Desk's person menu. While they are signed in, the Web window's
row of tabs, its tiles, the + tab's box and our page for a refused address follow it (when our page comes to the front or
is shown, else within a minute), and so do the Get help question and the update notice over the Desk. Before the sign-in
(start, enrolment, Wi-Fi, the sign-in page) and after the sign-out the default (Unformat) counts, so nobody sees whose PC
it was. The session lock's page keeps its own look.

**Logic.**

| Rule | Who decided, when, why |
|:--|:--|
| The same look on the thin client as on the Windows client. | Owner, 28 December 2026. |
| Only the name and light or dark travel; a name that is not in the list gives the default; nothing of a message reaches a style. | The Desk's rule of 27 December 2026. |
| Red, green and amber stay (Allow, End now, the strip, Restart now); a site's own icon keeps its white. | The Desk's rule of 27 December 2026. |
| The default before the sign-in and after the sign-out (and after the session's idle end or a sign-out elsewhere, which restart the kiosk). The Web window's own idle end keeps the colour: the person is still signed in. | As the Windows client (27 December 2026). |

**Code.**
- The way: the Desk's own page (top frame, its origin) -> `consent-extension/desk-look.js` (the Desk's message
  `{source: 'desk', type: 'look', colour, dark}` on its own window; until the first one, `<html data-colour>` and
  `<html data-theme>`, with the browser's light or dark for "auto", only when that name is in the list: a page of the
  Desk's address without one, as a print view, says nothing; a window of its own (`ph-own`) or one another page opened
  never speaks; sent again when the page is shown again, only after the Desk's own message; with the page's signed-in
  user from `#ph-tc-data`) ->
  `consent-extension/background.js` (`tc-look`, the Desk's top frame only; the last one sent again when the helper
  reconnects, forgotten when the Desk's tab gets a new page or closes) -> `thinclient-consent-host` ->
  `thinclient-web-ctl` (request `look`, answered `{kept}`: kept in memory only while a Work session is open and its
  person is the page's user (compared without regard to capitals, then not kept or logged), with that session's id
  from `thinclient-profile-ctl`, and dropped when a sign-out or kiosk start came meanwhile; written to
  `look.json` in the Web browser's runtime folder, never into a Web session of another Work session) -> `thinclient-web-bt-host` (`look`) -> `web-extension/background.js`
  (session storage `look`) -> `web-extension/look.js` (`<html data-colour>`, `<html data-theme>`). `tclook.py` holds
  the shape and the file. `thinclient-web-ctl` forgets the look at `end` (the Desk's sign-out), `kiosk-start` and `wipe`.
- The values: `web-extension/colours.css` and the block in `consent-extension/colours.js`, between `DESK-COLOURS-BEGIN`
  and `DESK-COLOURS-END`, in the form `tools/desk_colours.py` writes. Until the ERP branch's tool writes them too,
  `tests/test_thinclient_colours.py` checks them against `tests/fixtures/thinclient_desk_colours.json` (a copy of
  `portal/colours.json` and its values). When the release joins the branches, `tools/desk_colours.py` adds the thin
  client's two files and that fixture goes.
- A live change of colour needs the Desk to post its `look` message to its own window on a thin client (one line beside
  the Windows client's `desktopClient.look`); without it the thin client takes the colour the page came with.
- Numbers (constants): the Web extension reads the look at most once a minute by itself (`LOOK_SECONDS` 60; each read
  starts the native helper); `thinclient-web-ctl` asks for the Work session for at most 2 seconds (`LOOK_ASK_SECONDS`). No setting: each person chooses
  their colour in the Desk.

**Setup checklist.** Nothing to set. Tests: `tests/test_thinclient_colours.py`.

## The keys of 28 December 2026: the Web window's tabs popup, and Ctrl let go told to the Desk (P198)

The owner's points of 28 December 2026 ("build all of it, with picture B"; "whatever we agree here also goes to tc"),
with the Windows client's CONTRACT lines 1 and 2 of that day. **Replaces** in section 18.12.6: "Ctrl+Tab / Ctrl+Shift+Tab:
the next / previous tab ... in the Web window, its tab strip" (25 December 2026) -> the Web window's tabs popup below.
Desk popups shown over the Web window without the screen going to the Desk are built separately, not here.

**Workflow.**

| Keys | In the Web window (the thin client's browser) |
|:--|:--|
| Ctrl+Tab, held | The tabs popup opens in the lower half of the window: the Web window's tabs, most recently used first, the one used before the tab in front marked. Each further Ctrl+Tab marks the next, Ctrl+Shift+Tab the one before, round the end |
| Ctrl+Tab, quick press and release | The tab used before this one opens, without the popup showing |
| Arrow keys (Ctrl held) | Left and Up mark the one before, Right and Down the next |
| Enter | Opens the marked tab |
| Esc | Closes the popup; nothing changes |
| Letting go of Ctrl | Opens the marked tab |
| A click on a tab in the popup / beside it | Opens that tab / closes the popup; nothing changes |
| Ctrl+\` | As before: the Web window goes away and the Desk's apps popup takes over |
| Alt+Space | The Desk's command box (the Windows client's word `commands`). The website does not get the key. For a Desk that shows its popups over the Web window (`over-1228`) the Web window stays and the Desk opens its box over it; otherwise the Web window goes away first, so the box shows |
| Alt+\` (the key above Tab, by its place) | The Desk's home page (word `home`), as Alt+Home (owner, 28 December 2026: "ya build it"; Alt+Home keeps working beside it). The website does not get the key; the Desk hides the Web window itself |
| Alt+Home | The Desk's home page (word `home`). The website does not get the key; the Desk hides the Web window itself |

Alt+Space, Alt+\` and Alt+Home are taken from the websites only while the Desk's page says it takes the keys of 28 December
(`keys-1228`); with a Desk page that does not, they stay the website's, as before. Alt with Ctrl, Shift or the Windows
key is not taken.

Between the key and the box (as the Windows client, its CONTRACT section 9): the keys typed after Alt+Space, Alt+\`,
Alt+Home or Ctrl+\`, before the Desk's box has the keyboard, never reach the website (4 seconds at most). The letters
typed after Alt+Space go to the Desk's command box, in order, up to 100 ("drive" typed quickly after Alt+Space shows
in the box), told once for each Alt+Space, also when nothing was typed; after Alt+\`, Alt+Home, Ctrl+\` and Ctrl+Tab
they are dropped.

A tab is named as the row of tabs names it: the site's name from the administrator's list; a + tab by its page's host,
or "New tab" while it has none (both texts are the row's, from 27 December 2026). Never the website's own title. The
popup is the Desk's apps popup's look (icons and names in a box, the marked one framed) in the person's colours. While it
is open the website gets no key; a click on the website closes the popup.

The Desk (all windows): after Ctrl+\` or Ctrl+Tab, the Desk's page hears once when Ctrl is let go, whatever window or
page had the keyboard (the Desk, a frame of another site, a window the Desk opened, the Web window), so its popup
switches at once. Meanwhile, while the Desk's page says it takes them, the arrow keys, Enter and Esc with Ctrl held go to
the Desk as words and no page sees them. A Desk page that does not say so gets the keys as before.

The browser's own keys in the Desk's Shortcuts box (29 December 2026): the thin client's `tc-info` `can` has
`keys-1229`, so the Desk lists Ctrl+F (find), Ctrl+plus, Ctrl+minus and Ctrl+0 (the page's size) for both windows and
Ctrl+P (print) for the Desk window. The Browser prints nothing (printing stays off for the sites, P219). Esc twice
(minimise) is the Windows client's only: the thin client has no desktop behind its one window. An image without
`keys-1229` shows none of these lines.

The Desk's tabs (P369 steps 3 to 5, 28 December 2026, agreed with the Desk side for this build): in the Desk window,
while the Desk's page says it takes them (`tab-keys-1228` in its hello), Ctrl+Tab and Ctrl+Shift+Tab never reach a page,
whatever frame has the keyboard (the Desk itself, Chat, a mail's text, the editor, another site's frame inside an app):
the Desk gets them as the words `tab-next` and `tab-previous`, one for each press, and switches its tabs; letting go of
Ctrl, the arrows, Enter and Esc then work as after Ctrl+\`. A Desk page that does not say so gets Ctrl+Tab in the page
as before. The Browser window and the Personal profile keep Ctrl+Tab for their own tabs. `tab-keys-1228` needs
`keys-1228` in the same hello: without it the Desk gets the presses but not `ctrl-up` or the arrows, so its popup cannot
be moved or closed from the keyboard. If the kiosk's add-on restarts, it first lets the pages have Ctrl+Tab again and asks
the Desk's page for its hello once more; the Desk's answer gives the key back to the Desk.

| Keys, in the Desk window | With `tab-keys-1228` | Without |
|:--|:--|:--|
| Ctrl+Tab | The Desk hears `tab-next` (no page gets the key) | The page gets it (our pages pass it on to the Desk) |
| Ctrl+Shift+Tab | `tab-previous` | The page gets it |
| Ctrl+Tab held (the key repeating) | One word only, for the press | The page gets each repeat |
| Ctrl let go, the arrows, Enter, Esc with Ctrl held | `ctrl-up`, `left`/`right`/`up`/`down`, `enter`, `cancel`, as after Ctrl+\` | As before |
| In a window the Desk opened | The page gets it | The page gets it |

**Logic.**

| Rule | Who decided, when, why |
|:--|:--|
| Ctrl+Tab: a popup of the app's tabs, most recently used first, below the middle; the apps popup above it; never both open; quick press swaps the last two | Owner, 28 December 2026 (points of that day, table A) |
| The Web window draws its own tabs popup (in the top frame of the window that has the keyboard, in a closed shadow root, so the site's script cannot reach it) | The Desk's view cannot be laid over the Web window here today (a separate piece of work); the coordinator's note of 28 December 2026 allows our own popup with the same behaviour |
| The tab's name: the administrator's site name, or the + tab's host / "New tab"; never the website's title or an address | CONTRACT line 7 (28 December 2026) |
| ctrl-up once per release after an app or tab key, whatever page had the keyboard; the Desk's own 5-second fallback stays as a net | CONTRACT line 1 (28 December 2026) |
| left, right, up, down, enter, cancel for those keys with Ctrl held, from the press until ctrl-up | CONTRACT line 2 (28 December 2026) |
| Only for a Desk that says "keys-1228" in its hello; the image says "keys-1228" in tc-info's can | The Desk page ships before the image (coordinator, 28 December 2026) |
| Alt+Space -> `commands`, Alt+Home -> `home`, on the same path as Ctrl+\` and only after the Desk named `keys-1228`; the thin client hides the Web window for `commands` only when the Desk did not name `over-1228`, never for `home` (the Desk hides it over `/web/hide`) | Coordinator, 28 December 2026 (the agreed list; the Windows client uses the same words) |
| The keys between a Desk key and its box are held 4 seconds at most (was 3); the letters typed after Alt+Space go to the Desk's command box, in order, up to 100; exactly one `typed` for each Alt+Space, also empty, sent first when the page loses the keyboard (the Desk lets Enter wait up to 0.5 s for it); a second Alt+Space before that drops the first letters; dropped after the other keys and when the hold ends first; never logged; nothing carried across a sign-out | Agreed with the Windows client's side, 28 December 2026 (its CONTRACT section 9, "Between the key and the box"); the Desk waits 2.5 seconds for its answer plus about 1 second for the keyboard; one `typed` per Alt+Space, also empty, from the Desk side's review of the same day. **Replaces** "3 seconds at most" of the same day |

**Code.**
- The tabs popup: `web-extension/keys.js` (the keys in every Web window and frame, `tab-key`, `tab-move`, `tab-up`,
  `tab-pick`, `tab-cancel`; draws `tabs-popup` in the top frame), `web-extension/tabswitch.js` (loaded by
  `background.js` with `importScripts`: the order in session storage `tabsUsed`, the popup's state, `TABS_QUICK_MS` 150
  before it shows, the colours resolved from `colours.css` for the person's look, then `activate` as a click on the row).
  `step` (the old Ctrl+Tab) is still taken but no key sends it.
- The Desk's keys from the kiosk browser: `consent-extension/ctrl-words.js` (every frame, document start: tells the press
  and the release; takes the arrows, Enter and Esc only while armed and while the Desk takes words),
  `consent-extension/background.js` (`ctrlWordsMessage`, `deskKeyFromWeb`; armed at most `CTRL_WORDS_ARMED_MS` 10 s; every
  frame told `ctrl-words-armed`), `consent-extension/desk-link.js` (posts `{source: 'thinclient', type: 'key', key}` to
  the Desk's own window only when its hello's `can` has `keys-1228`; tells the background `desk-can`).
- The Desk's tabs (P369): `desk-link.js` tells `desk-can` `{tabs}` (the hello named `tab-keys-1228`) and posts
  `tab-next` / `tab-previous` (`TAB_WORDS`) only then; `background.js` keeps the tab whose top frame said so
  (`tabsTab`, forgotten when that tab loads another page or closes), tells each tab's frames `ctrl-words-armed {tabs}`
  and the hello's answer `{tabs}`, and turns `{what: 'tab', back}` from that tab only into the word; `ctrl-words.js`
  takes Ctrl+Tab and Ctrl+Shift+Tab before the page while `tabs` is true and tells one `tab` per press (repeats
  swallowed). At its start `background.js` tells every tab `tabs` false and sends the Desk's top frame
  `desk-hello-again`, on which `desk-link.js` posts the hello again. Tests: `tests/test_thinclient_keys_1228.py` (`KioskKeys`).
- From the Web window: `keys.js` asks `ctrl-up` when Ctrl is let go there after Ctrl+\` -> `background.js` `st.up` ->
  the strip's eighth title word (`tabs.js`) -> `tcwindow.py` (`STRIP_TITLE`, `take_ctrl_up`, `on_ctrl_up`, after
  `on_switch`) -> `thinclient-web-ctl` (`ctrl_up`; `switch_to_desk` also tells `app-next`; `DeskKeys`, the request
  `keys`: one JSON line per key, a ping every `KEYS_PING_SECONDS` 20, at most `KEYS_LISTENERS_MAX` 4 listeners) ->
  `thinclient-consent-host` (`keys_from_web`, retried every `KEYS_RETRY_SECONDS` 5; `desk-key`; `CAN` has `keys-1228`)
  -> the consent extension -> the Desk.
- Alt+Space and Alt+Home from the Web window: the Desk's hello -> `desk-link.js` `desk-over` `{on, keys}` (`keys`: the
  hello named `keys-1228`) -> `consent-extension/background.js` -> `thinclient-consent-host` (`desk_over`) ->
  `thinclient-web-ctl` (the request `desk-over`: `desk_over`, `desk_words`; `desk.json` in the Web browser's runtime
  folder, `tclook.write_desk`, written when it changes and when a Web session is made; false again at every kiosk start)
  -> `thinclient-web-bt-host` (the `look` answer carries `keys`, `tclook.read_desk`) -> `web-extension/background.js`
  (`deskWords`, read with the look at the worker's start, at most once a minute and when our page comes to the front;
  `desk-words` answers `keys.js`, which asks when a page loads and at every focus). The key: `keys.js` (`ALT_WORDS`,
  `desk-word`) -> `background.js` `st.word` {seq, word} -> the strip's ninth title word `SEQ:commands` / `SEQ:home`
  (`tabs.js`) -> `tcwindow.py` (`take_word`, `on_word`; the first value seen is only the start) ->
  `thinclient-web-ctl` (`desk_word`; `CTRL_WORDS` has `commands`, `home`) -> `thinclient-consent-host` (`CTRL_WORDS`)
  -> `consent-extension/background.js` (`deskKeyFromWeb`, not armed) -> `desk-link.js` (`CTRL_WORDS`) -> the Desk.
- The letters typed after Alt+Space: `keys.js` (`HOLD_MS` 4000, `TYPED_MAX` 100; collected only after `commands`, a
  new Alt+Space starts again; sent once, first, on the page's `blur` within the hold as `typed`, also empty) ->
  `background.js` (`typed`, only while `deskWords`, 0 to 100 characters without control characters; `st.typed` {seq,
  text}, numbered by `st.tseq`, cleared after `TYPED_KEEP_MS` 5 s as `st.addr`, and when the worker starts) -> the
  strip's tenth title word `SEQ:TEXT` (TEXT in base64url, empty when nothing was typed, at most `TYPED_B64_MAX` 400,
  about 140 for 100 plain letters), or `-` (`tabs.js`) -> `tcwindow.py` (`typed_text`, `take_typed`, `on_typed`, after
  `on_word`; 0 to `TYPED_MAX` 100 printable characters; once per SEQ, also empty; the first value seen is only the
  start, also after `reset_tabs` at a wipe, so a late title of a signed-out session is never handed on) ->
  `thinclient-web-ctl` (`desk_typed`, under its lock as `desk_word`, only with a Web browser; `DeskKeys.tell_typed`:
  the line `{"type": "typed", "text": ...}` on the request `keys`; nothing hidden or shown; the journal says only
  "keys: typed: N characters") -> `thinclient-consent-host`
  (`desk_key`, checked again: `desk-typed`) -> `consent-extension/background.js` (`deskTypedFromWeb`, to the Desk's top
  frame) -> `desk-link.js` (checked again, only after the hello named `keys-1228`) -> the Desk.
- What the Desk page must accept (sent to the Desk's window, 28 December 2026): on its own window, from its own origin,
  `{source: 'thinclient', type: 'key', key}` with key `ctrl-up`, `app-next`, `left`, `right`, `up`, `down`, `enter`,
  `cancel`; it announces `keys-1228` in its hello's `can`, and reads `keys-1228` in `thinclientInfo.can`. With it, the
  rise of `/web/status` `switched` that follows an `app-next` is not a second press. Also `commands` (Alt+Space in the
  Web window: open the command box; with `over-1228` the Web window is still shown and the Desk asks
  `thinclient-over-ask` as for its other popups) and `home` (Alt+Home there: the Desk hides the Web window over
  `/web/hide` and shows its home page); `switched` does not rise for either. Also `{source: 'thinclient', type:
  'typed', text}` (the letters typed in the Web window after Alt+Space before its box had the keyboard, 0 to 100
  characters, in order; exactly one after each `commands` key, `text` empty when nothing was typed; none when the
  hold ended first): put them in the command box. A Desk that does not know the
  type ignores it, so there is no new capability word.
- Tests: `tests/test_thinclient_keys_1228.py`; `tests/test_thinclient_web.py` (`WebKeys`).
- Not tested: a real keyboard on a real thin client (that Chromium delivers the Ctrl release to the window that got the
  keyboard with Ctrl held, and in which order the Web window's release and its hiding arrive; that Chromium in an app
  window lets the page's script cancel Alt+Home, its own key for the home page, and Alt+Space; that the letters typed
  quickly after Alt+Space show in the Desk's command box, in order, within the 4 seconds).

**Setup checklist.** Nothing to set: no setting (the numbers above are constants of the key handling).

## Fault reports to the ERP, the thin client's part (P198; owner, 28 December 2026)

**Why.** The owner, 28 December 2026: "build a feature for tc and wc to send logs automatically when something unusual
happens. also build a mechanism they're analyzed and sent for admin review". The ERP's side and the Windows client's were
built first; this is the thin client's, to the same form ([fault reports](fault-logs.md), section 3; shared contract
section 23). The person at the PC sees nothing new: nothing is shown, and no word of ours goes on a screen.

**Workflow.** Nothing for anybody to do on the PC. When one of these happens, the thin client keeps a report and sends it
to the ERP by itself; the administrators find it in their alerts as the fault-logs guide says.

| Kind | When, on the thin client | Part |
|:--|:--|:--|
| `screen_frozen` | sway takes the question on its IPC and gives no answer for 30 seconds; or the Desk's browser stops its beat (every 5 seconds, from the consent extension) for 30 seconds while its helper still runs and sway answers | `screen`; `desk` |
| `page_hung` | a page of the Desk's browser (a tab's top frame, or the editor's frame in it) that answered before has not answered for 15 seconds, while in sight and with no message box or print window open in its tab (counted from when the last one closed); the website in front of the Browser (the Web window: its active tab's top frame) the same way | `desk`, `editor`, `sign_in` (the sign-in pages), `start` (our pages on 127.0.0.1); `browser` for a website, never its address |
| `page_crashed` | a document there that answered before is gone, or refuses, twice in a row, without a new page in its frame | as above |
| `program_crashed` | the Desk's browser ended with a status other than 0 and nobody asked systemd to stop the kiosk; sway killed by a signal of its own; the Web app's browser killed by a signal of its own, or ended with a status other than 0 or 143, unasked | `program`; `screen`; `browser` |
| `graphics_crashed` | Chromium's GPU process exited or hung (its own line), the kernel's GPU hang or reset lines, sway's renderer lost | `graphics` |
| `helper_crashed` | Chromium's network service crashed or a child process did not start; one of our services that run all the time failed, unasked (`tcfaults.HELPERS`) | `program`; `node` for the private network's |
| `out_of_memory` | the kernel's out-of-memory killer took a process of the Desk's or the Web app's unit (its line names the unit) | `desk`; `browser`; `program` for another unit |
| `screen_frozen`, `kiosk_not_started` | at a session's end the kiosk ended, but systemd refused to start it again, twice, and once more just before the restart: `thinclient-lock` says `stuck` with `why` `not_started` (root only), the same report with this code at s 0, then the PC restarts (second reading, 1 January 2027) | `screen` |
| `screen_frozen`, `kiosk_not_ended` | at a session's end the kiosk did not end even when killed, nor `lock.stuck_restart_seconds` (5 minutes) later: `thinclient-lock` says `stuck` (root only) on the service's socket just before it restarts the PC (owner, 1 January 2027); always a report of its own, its log what came before and `kiosk_not_ended` at s 0; the answer `1` once it is written and synced on TC_DATA, `0` when not (the PC restarts either way; a report still waiting goes after the restart, once) | `screen` |
| `start_failed` | "did not start": the start before never showed the kiosk (no beat; not a PC that only hosts desks) within 3 minutes; or a start before this one was refused by the image check (31 December 2026; see "A refused start"): one report at this start's good mark, its log only the code `refused_start_line` or `refused_check` | `start` |
| `sign_in_failed` | a sign-in came back to the sign-in gateway's empty 400 more than three times in a minute in one tab, so the restart of P252 gave up | `sign_in` |
| `update_failed` | the start before had written a new version for this start, and this start runs another one; once for each version | `update` |
| `network_drops` | the default route went 5 times within 30 minutes | `network` |
| `box_waits` | a message box in the Desk's window has been open for 5 minutes, somebody clicks, and 2 seconds later it is still open; once for each box | `desk` |

**Logic.**
- From the system side only (`thinclient-faults`, root), never through a page: a page that hangs or is gone changes
  nothing. The consent extension's part is a word and a part over its helper; the report is made, kept and sent by root.
  The Browser's extension (the Web window, in its own sandbox) says a word only (`hung`, `back`, `crashed`) through its
  helper `thinclient-web-bt-host` into `faults.json` in the Web browser's runtime folder, which `thinclient-faults`
  takes every 5 seconds (never following a link; any other shape is not read); its part is always `browser`.
- A message box (`alert`, `confirm`, `prompt`, "Leave site?") or a print window (its preview, from `print()` or Ctrl+P)
  stops its page, so its tab is left alone while it is open. In the Desk's window the consent extension's `box-main.js`
  and `box.js` mark them (the print window for this watch only; for the Desk it is no message box, `tcbox.py` is
  unchanged). The Browser's websites get nothing of ours in their own world (review of 29 December 2026: a script there
  that replaces `alert` or `preventDefault` can be seen by a bank's page or a bot check): the Browser's own `box.js`
  hears only the browser's events in the extension's world, a trusted `beforeunload` ("Leave site?" may follow: the mark
  closes from a timer that runs only after the question is answered) and the print events. An `alert`, `confirm` or
  `prompt` on a website is not seen: a page that stands still behind one for 15 seconds is reported as hung, and that is
  accepted. A file window does not stop its page, so nothing is needed for it. The Browser cannot print today (its
  policy has `PrintingEnabled` off), so its print marks matter only if that changes.
- The Windows client's numbers, so both clients behave the same: a page is asked every 5 seconds and hangs after 15; 30
  seconds without an answer is a frozen screen; 5 drops in 30 minutes; a box waits after 5 minutes; the same kind and part
  once in 10 minutes; 20 reports for 7 days; each class within its hours and days; the serious ones first and dropped last;
  the answers as the guide's table. They are fixed in code, not settings (as in the Windows client; the ERP's own switch
  `cloud_features.fault_logs` turns reports off: the PC then deletes each one).
- Codes and numbers only (`tcfaults.EVENTS`, all in the ERP's `events.json`), and up to 40 technical lines that
  `tctech.clean` gives back. `tctech.py` is the ERP's `fault_logs/tech.py`, carried unchanged (a test compares the two).
  Never a line of our own log, a text, an address, a file name, a title or a person's name: the extension sends only
  `beat`, `hung`, `back`, `crashed`, `box` and `sign_in` with a part from a fixed list, and the helper and the service
  check that form again (`tcfaults.from_kiosk`).
- Signed with this start's session key (P394's, `tcproof.sign_with_session_key`): `pc-fault-v1`, the site, the SHA-256 of
  the report. When the key does not count, the open Work session's ticket goes instead, without technical lines, only for
  a ticket of this thin client's own name. Neither: the report waits.
- Personal (Guest): only that it hung (`screen_frozen`, `page_hung`), part `browser`, `up_s` 0, nothing else. Nothing is
  noted while Personal runs, and what was noted is forgotten when it starts and when it ends, so no later report holds
  anything from before its end; the codes `personal_started` and `personal_ended` are never sent. The cut is by time,
  not by the 5-second round: `thinclient-profile-ctl` tells `thinclient-faults` (root, on its socket) before Personal's
  browser opens and when Personal has ended, and nothing timed before that end is taken any more, whatever the road (a
  code, a technical line, a fault, a journal line read late). `thinclient-profile-ctl` waits up to 1 second for the
  service's one-byte answer before Personal's browser opens. The status every 5 seconds is the second road: a status
  whose question began before `thinclient-profile-ctl`'s last word is dropped, so a late answer never ends the quiet,
  and an end learned from the status alone cuts at the time of its answer; when it gives no answer, the last known
  state holds. While Personal runs, the Work Browser's words are thrown away. At the service's start nothing is known: it is quiet (only that it hung)
  until `thinclient-profile-ctl` first answers, and nothing from before that answer is taken.
- A restart of `thinclient-faults` within the same start (the mark keeps the boot ID) reports nothing of the start
  before again; the journal is read from the service's start (`-n 0`) and, after journalctl itself restarts, from the
  last line read (its cursor).
- A storm is not a storm of work: a repeat (`again`) is written to the stick at most once a minute, at most 50 of the browsers'
  and sway's journal lines are read a second (the kernel's and systemd's lines always), and "is the PC shutting down" is asked once in 5 seconds. One kind and part keeps 5 of the 20
  places at most, so a fault that lasts for days leaves room for the others.
- A broken queue or mark file (not JSON, or JSON of another shape) is an empty start; each waiting report is made again
  from its known fields when it is read back, so nothing else in the file is ever sent. Reports are dropped by age (7
  days) only once the clock can be trusted: set from the internet time, or this start has run for 15 minutes.
- The Desk's beat goes through the consent helper from a thread of its own, never behind a call that takes its time.
  A sleep of the PC is told by the clock that counts the sleep (`CLOCK_BOOTTIME`), so a slow round (sway's or the
  status's question taking its time) is never taken for one.
- What systemd was asked to stop (a restart of the kiosk, the Web app's sign-out, the shutdown) is no fault: an end within
  30 seconds after systemd's "Stopping", or while the PC is stopping, is left out. A fault of the reporting itself is
  never reported.
- Clicks for `box_waits`: only the buttons of pointer devices and touch screens without letter keys, and only while a box
  has been open for 5 minutes; never a key, never a position.
- `up_s` is the seconds since the PC started; `version` the running build ID (a desk VM: its host's short number, with a
  dash for the space); `mem` the PC's total and available memory and the kiosk's own.
- No `can` word in tc-info: neither the Desk nor the ERP needs to know (contract section 23: the Desk has no part).

**Code.**
- `lib/thinclient/tcfaults.py`: the form, the queue (`Faults`: `note`, `tech`, `personal`, `happened`, `send_one`), the
  limits and answers, the codes of the kernel's, the browsers' and systemd's lines (`kernel_line`, `browser_line`,
  `systemd_line`, `unit_fault`), the watches (`Stalls`, `Drops`, `Box`), the start before (`after_start`), the network
  (`post`), the pointer's buttons (`pointer_devices`, `presses`).
- `lib/thinclient/tctech.py`: the ERP's `tech.py`, unchanged.
- `sbin/thinclient-faults` and `thinclient-faults.service`: the journal of this start (`journalctl -b -f -n 0 -o json`, the
  kernel, PID 1 and the kiosk's and Web app's units), `/run/thinclient/faults.sock` (the kiosk user only), sway's IPC, the
  default route, thinclient-profile-ctl's status (Work or Personal) and "work-ticket", the update's ready file, the mark of
  each start and the queue in `TC_DATA/faults/` (`reports.json`, `start.json`; in memory without TC_DATA).
- `consent-extension/alive.js` (every frame, the extension's world: answers `tc-alive`) and `background.js`: one
  heartbeat (review of 29 December 2026), the net's round (`netRound`, every frame every 2 seconds, one question out per
  frame) with the fault reports' `faultHung` in it; `faultRound` every 5 seconds only beats and sees a page that is
  gone (`crashed`), from the net's frames, and asks no page itself; the print windows, `faultPrintLine`; the sign-in's
  400 after the third restart; `box.js` (a print
  window's line `thinclient-print`); `thinclient-consent-host` (`fault_tell` from its own reading thread, and every box
  told from `box_tell`).
- `web-extension/alive.js` (the Desk extension's file, the same bytes), `box.js` (the Browser's own: a trusted
  `beforeunload` and the print events, no `box-main.js`) and `background.js` (`wfRound`); `thinclient-web-bt-host` (`fault`: `tcfaults.web_add`); `thinclient-faults` (`tcfaults.web_take`, `web`).
- `thinclient-profile-ctl` (`faults_tell`: before Personal's browser opens, waiting up to 1 second for the answer, and
  in `wipe`).
- The sway configuration's exec line writes `thinclient-kiosk-browser: ended N` when the Desk's browser ends.
- Tests: `tests/test_thinclient_faults.py`.

**Not covered.**
- Personal's own pages: its browser is the person's, sealed, without an extension of ours, so its pages are not asked. A
  frozen screen in Personal is sent.
- Parts `drive`, `mail`, `chat`, `documents` and `rights`: the Desk's frames have no mark of their own, so they are `desk`
  (as in the Windows client); `rights` is the Windows client's.
- A sign-in page that does not load (its own "The sign-in page did not load" text runs in the page's world, with no road to
  the extension) and a network error on it are not reported: a network outage would read as a serious fault.
- A PC that hangs before its own programs start writes no mark; a start switched off within 3 minutes is no fault; without
  TC_DATA no mark lasts to the next start.
- An update that did not download, or was refused, is tried again every 15 minutes and is not reported; only a version
  that did not come up is (as in the Windows client).
- Only the website in front of the Browser is asked (its active tab's top frame), not its other tabs or frames.
- Not tried on a PC or a virtual PC yet: a page that really hangs, a crashed page ("Aw, Snap"), sway that stands still,
  the exec line's status through sway, the journal's fields and the kernel's out-of-memory line on Debian 13, the
  pointer's buttons, a print preview's events, and the ERP's answers on the test site. The extensions' files were only
  checked by GitHub's `node --check` and by reading.

**Setup checklist.** Nothing to set on the thin client. The ERP's side as the [fault reports guide](fault-logs.md)
says, section 5 (the record, the site's `host_name`, the public proxy's rule for the one call).

## "Report error", the thin client's part, first step (P107; owner, 29 and 30 December 2026, "build" 1 January 2027)

**Why.** A person who is stopped and can't go on should not have to explain the fault to somebody: one press sends the
page, the error code, a covered picture and the log to the administrators, and the person gets a case number. The
button shows only where a person is stopped (a page does not open, no sign-in), never on a page that works and never
beside something that is still being sent; faults in sending report themselves (the fault reports above). The phone
app, the thin client and the Windows client work the same way. The ERP's side (the calls, the case, the limits, the
grey rule) is the server side's (its own guide, `docs/guides/report-error.md`, on its branch); the Desk draws the
button and its answers.

**Workflow.**

| Situation | What the person sees (the Desk's, not the thin client's) | What the person can do next |
|:--|:--|:--|
| Stopped on a Desk page (it does not open, the sign-in failed) | "Didn't work." with the button "Report error" | press it, or go on elsewhere |
| Pressed, and the case is open | "Sent. Case T-1042." (the number as the ERP gives it) | nothing; the case is with the administrators |
| Pressed, no answer of the ERP yet (no network, the ERP busy) | "Will be sent." | nothing: it goes by itself |
| Nobody signed in | no button and no QR code (the SMS way is off on every site for now) | as before |

The thin client draws nothing of its own in this step: its own pages get no button yet (see "Not built" below).

**Logic.**
- **One press is one case.** The Desk makes the report's `id` when the person presses; the thin client keeps it with
  that `id`, and the same `id` again sends nothing new. The ERP answers a repeat with the same case.
- **What goes, and how.** The thin client opens the case (`error_reports.api.open`) with the report's fields (client
  `thin`, this PC's name, the version, the kind, the page's code, the error code, the sentence the person read, the
  seconds since the press, counted again at every try, and the id of the automatic fault report of the last two
  minutes, if any), then sends the log and the picture (`attach`, one call each, with their SHA-256, and with the
  client and the PC's name beside the ticket, contract version 5). The proof is the open Work session's ticket, as for
  fault reports; the ERP takes the person from it, never from the report. Nothing
  is sent while nobody is signed in to Work, or while Guest runs.
- **Kept, and for whom.** In `TC_DATA/faults/error-reports.json` (in memory without a TC_DATA, lost with a restart),
  root only: at most 5 unsent of one person, 7 days (the server side's contract, section 24, 1 January 2027). One
  more of that person is not taken: its state is `failed`, and no report that waits, the person's or another's, is
  dropped for it (**replaced:** until 1 January 2027 a sixth on the PC dropped the oldest, whoever's it was). A report
  whose case is open counts no more while its log and picture still go. Each belongs to the person who pressed, kept as
  HMAC-SHA-256 of the sign-in name in lower case with this PC's own key (never the name or the ticket, and no plain
  hash, which could be guessed from a list of names; contract version 6), and goes only with that person's ticket.
- **Whose it is, asked once at the press** (contract version 7, section 3). `thinclient-faults` asks who is signed in
  to Work at the press, beside the picture, and hands that answer on to the names, the owner binding and the sending;
  it is not asked again while the log is read (which can take 15 seconds). If somebody else is signed in by the time
  the picture is taken, nothing is kept and the Desk is told `failed`.
- **Cases first.** The sender opens every waiting case of the person first, then sends the parts, the one tried
  longest ago first, so a log or a picture that keeps failing holds up no other report.
- **No end is lost unheard** (the server side's contract, section 24, 1 January 2027). The end of a report, `sent`
  with its case or `failed`, is kept (`ends` in `error-reports.json`: the id, the person's keyed value, the state
  and the case, never the log or the picture) until a Desk page of that person has heard it, at most 7 days after the
  end, and at most 200 on the PC (the oldest go; our own bound, so the file can't grow without end). A report that
  was 7 days in the queue ends `failed`, or `sent` when its case is open, and is kept as an end too. After the
  Desk has loaded (its first `hello` in a document), the person signed in to Work is told the state of each report
  of theirs whose end no Desk heard yet: `waiting`, `sent` with its case, or `failed`, as `report-state`, the
  name it had already; a waiting one is then asked again as after a press. The Desk offers no answer of its own, so
  an end counts as heard when `desk-support.js` posted it to a Desk page that had said its `hello` in that
  document (so its own script listens): it answers the background `{posted: true}`, the background tells the
  helper `report-heard` with the id, and `thinclient-faults` keeps that end no longer, only when it is the report
  of the person signed in to Work then. An end that reached no such page is told again after the next load.
- **Only the person's own reports.** `thinclient-faults` answers the asks of a report's state, the list after a
  load and the ends heard only for the person signed in to Work at that moment (it asks who that is; nothing while
  Personal runs). A report of somebody else is `other`: the helper tells the Desk nothing and stops asking after
  three `other` in a row (`REPORT_OTHER_MOST`; one can be the ticket service not answering once), so a person who
  signed in after another never hears of the other's report; its own person hears it after their next load.
- **A late answer** (the server side's readers, 1 January 2027). A's report is being sent, A's session ends, B signs
  in, then the ERP's answer comes: the case is kept on disk under A, never told to B's Desk, and told to A's Desk
  after A has signed in again and the Desk has loaded. So `thinclient-faults` asks who is signed in before it reads a
  report and again after (`Service.signed_in`): the same person in the same session both times, or nothing is told
  (`other`, an empty list) and nothing is marked heard. After a press the helper asks the state once more before it
  tells `waiting` (the press's answer can come 30 seconds later). A press that was not kept (five wait already, or
  somebody else signed in by the picture) is kept as an end of its person (`Reports.not_taken`, no log, no picture),
  so its `failed` is told to that person only, at the press or after their next load.
- **No answer is no `failed`** (the same readers). When `thinclient-faults` does not answer the helper (it is starting
  again, or slower than 25 seconds), the report may still go: while following, nothing is told and it is asked
  again; `failed` is told only when `thinclient-faults` says so, after its check of who is signed in. A press that
  got no answer at all (`thinclient-faults` down) is told nothing, not even `report-taken`, and nothing is asked
  after it (the helper logs one line): the Desk then sends the report itself after 2.5 seconds, without the PC's
  picture and log, and says what is true; the same id of the same person is the same case on the server, so no
  second case is made. A `report-taken` without a state would have made the Desk show "Will be sent." and
  "1 report not sent yet." for a report nobody sends; a question asked a moment later could have answered
  `failed` for an id the service does not know and hidden the Desk's own "Sent". A press whose end is not known
  yet (`failed` from the press, or `taken` and then the connection broke) and whose person check got no answer or
  `other` is followed, so its first answer is told. After an hour of asking (`REPORT_ASK`) one last ask: an end
  is told; still waiting is logged and told after the next load. **Replaced:** until
  1 January 2027 no answer was told as `failed`, and a later `sent` was then lost on the Desk.
- **The list after a load, asked once more** (the same readers). When `thinclient-faults` does not answer, or can't
  tell who is signed in (the ticket service did not answer once just as the Desk loaded; its answer then says
  `again`), the helper asks once more after 5 seconds (`REPORT_BACK_AGAIN`), then nothing more for that load.
- **This PC's key** (`tcreport.report_key`): 32 random bytes, made once on the PC and kept root only (0600 in a 0700
  folder) in its vault, `/run/thinclient-vault/error-reports/key`, which only this PC opens (sealed to its TPM, or bound
  to its hardware), so a copy of the stick does not carry it. The key is in no report, no log and no queue; the queue
  keeps only a keyed value of a fixed text (`key_id`), to know its key again. Without an open vault (a PC that keeps no
  vault), a new key is made for this start only, in memory. **A new key** (none was kept, the vault is new, or the PC
  started again with the key in memory) can't match the kept reports: they are dropped at once, with their log and
  picture, and their state is `failed`. They are never sent with no owner binding: they would then go with whoever
  signs in next, under that person's name. At most 5 reports are lost, and the person can press again.
- **Stray files:** at the start, a log or a picture of no kept report (a stop between writing it and the queue, a
  half-written `.new`) is deleted. The ERP's refusals:
  `bad_request`, `too_big`, `id_taken`: given up (for a log or a picture: that part only, the case stays);
  `not_known`: it waits until the person signs in again; `off`: an hour; `too_many`: as long as `wait_s` says;
  anything else or no answer: after 1, 5 and 15 minutes, then every hour. A sent report is deleted at once. "Sent" is
  never said before the ERP's `ok`.
- **The log.** This start's last 3000 journal lines of the thin client's own services (the support report's list, so
  never iwd's, which name the networks it sees; less `thinclient-ssh`, whose lines name the account an administrator
  typed, `REPORT_LEFT_OUT`) and of this service, and one line for each automatic fault report that
  waits. Each line keeps its time (UTC) and place: `YYYY-MM-DD HH:MM:SS place: text`, one line each, the newest last,
  at most 256 KB (the older lines are cut). First our own scrub, always: named passwords, passphrases (Wi-Fi too),
  tokens, tickets, keys, signatures and cookies (their value), Bearer and Basic credentials, private key blocks, signed
  web tokens, the private network's keys, runs of 40 or more hex digits, runs of 40 or more letters and digits that
  mix capitals, small letters and digits, and the network's name in the path of an iwd network file (its file is
  named after the network, and a phone's hotspot is often named after its owner; an error text can carry the path). Then the grey rule's `log`, with the names this PC knows (below), and every
  one of those names still in a line is grey.
- **No names from our own programs** (the server side asked, 1 January 2027; read across every collected unit on
  1 January 2027). None of the collected services writes a sign-in name, a full or first name or a phone number: the
  programs that hold them (the lock, the session control, the Web window's control and the file sharing)
  run in units that are not collected, and the lock browser's output is discarded. Left: a Wi-Fi network's name in
  an error text's path (now removed by the scrub, above), an administrator's typed SSH login (the unit is left out),
  and a USB device's maker and product name in the USB block's lines (the maker's text, not the owner's; kept). Not
  checked: what the kiosk's Chromium writes on its own (no logging switch is set, but its default warnings reach the
  kiosk unit's journal), sway's default output, and the Desk's own pages. The grey rule's `log` and our names pass
  run over all of it all the same.
- **The names, and the error sentence greyed again** (the server side, 1 January 2027; contract versions 4, 6 and 7).
  The names this PC knows are the signed-in person's sign-in name and the part before its `@` (from the Work ticket),
  the person's full name as the Desk last showed it (the `tc-name` message the lock screen gets too; the consent helper
  keeps it in memory and adds it to the report's `names`), and the Desk's `names` (at most 200, of 2 to 80
  characters). They are used only for cleaning, in memory, and are never kept or sent. The sentence the Desk sends
  (`message`) is greyed again here: our scrub first, then the grey rule's `sentence(message, [], names)`, then cut at
  300 characters. So one name the Desk missed is not enough to let it through. The same greyed sentence is kept, sent
  and drawn on the picture. After the grey rule, our own pass greys every name and every word of three letters or
  more of it that is still there (any case, never inside a longer word), with **one pattern for all the names** and
  **one search over the whole log** (the grey rule's `log` also gets the whole log in one call): 200 names and 3000
  lines are one pass, not one for each line and name.
- **The grey rule** is the server side's `grey.json` with its reader `grey.py`, carried unchanged in
  `integrations/thinclient/rootfs/usr/local/lib/thinclient/grey/` (on the PC `/usr/local/lib/thinclient/grey/`,
  `tcreport.GREY_FILE`) and swapped whole when the server side makes a new one (the server side, 1 January 2027: a
  new one is coming, with new page names); nothing of the thin client's own code or tests names a page, a label or a
  sample of one particular copy. `tcreport.Grey` loads the reader from there and calls its `sentence`, `log` (with the
  names, when the reader takes them), `private_page` and `label`. Without them, or with a reader that can't be read, the safe side: every page counts as private, a
  sentence without its list is all grey, a log line loses what stands in quotation marks, no button's word is drawn.
  A page that the file does not name as open is covered whole.
- **The picture: drawn grey, nothing of the screen taken.** For now no picture of the screen is taken at all, for
  every call, whatever `page`, `all` and `boxes` the Desk sends (the server side's contract, section 24, 1 January
  2027, as the Windows client: the Desk shows people's data on nearly every page). `tcreport.grey_frame` draws a
  plain grey picture of the focused monitor's size, as sway's IPC says it (`tccapture.focused_size`: the monitor's
  place times its scale, only sway's numbers, nothing of the screen), so the Desk's boxes for the buttons and the
  sentence stand where they stood; 1280 x 720 (`tcreport.GREY_SIZE`, our own) when sway can't say. **Replaced:** until
  1 January 2027 one frame of the screen was taken (the next three points) and a call with `all: false`, at most 32
  boxes and a page the grey rule names as open kept the rest of it. The Desk has always sent `all: true`, but any
  script of the Desk's own page could have sent `all: false`; that is closed. `from_desk` still reads the boxes and
  `cover` can still paint boxes only, `covered_picture` now greys all of it, and `capture`, `looked_frame`,
  `press_arrived` and `tccapture.capture` stay in the tree, unused by the report, for a page that needs more one day.
  On the grey picture the buttons (`labels`, only words on `grey.json`'s list) and
  the error sentence (`message_box`, the same text that goes to the ERP; a `▇` as a solid block) are drawn again as
  text in DejaVu Sans Bold (tcmark's reader, standard library only): smaller to fit, down to 0.3 of the size, then cut
  at the box, never drawn outside it; a box not wholly in the picture is left out. The picture goes as PNG, at most
  2 MB and 8192 pixels a side, or not at all; the case goes either way.
- **Taking the picture** (`tccapture`; coordinator's choice of option 2, 1 January 2027; **unused by the report since
  the contract of 1 January 2027, section 24**, kept in the tree; this point and the next three describe it as it
  was built). Our own small Wayland client,
  standard library only, like `tcwayland`: it connects to sway's main socket in the kiosk user's runtime folder, asks
  sway's IPC which monitor has the focus, and takes one frame of it through wlr-screencopy
  (`zwlr_screencopy_manager_v1`, version 1) into a shared-memory buffer of its own (memfd: memory only, never a file).
  It reads XRGB8888 and ARGB8888, the formats sway offers on a usual PC, rows bottom first too; any other format, a
  failed frame, a size of no screen, or no frame within 1.5 seconds (`tccapture.SECONDS`): no picture, and the case
  and its log go all the same. `report-taken` goes as soon as the frame is in memory, so within 2 seconds. Nothing of
  the frame is written anywhere before the cover is painted on it. The service may use 150 MB (its unit's
  `MemoryMax`), so the frame is read straight from its buffer and turned into RGB 64 rows at a time, and the PNG is
  compressed row by row: no second whole copy is made. A frame over 64 MB (`tccapture.RAW_MOST`; a 5K monitor still
  fits) gives no picture. The buffer is sealed against shrinking, so the compositor can't end the service while it is
  read. No package is added, nothing listens, and no VNC
  server runs: "Get help"'s rule stays as it is (its VNC server runs only after the person's Allow). sway gives
  screen capture to programs on its main socket; the Web browser's own socket is refused it (`tcwayland`).
- **Only the Desk on the screen, or all of it grey** (the reviewer, 1 January 2027). The frame is the whole focused
  monitor, but the Desk's boxes know only its own page. So sway is asked "Get help"'s question (`tccover.desk_alone`
  through `tccapture.desk_alone`): is the Desk's own window the only window on the screen, with the keyboard, and the
  screen not locked? It is asked three times (`tcreport.looked_frame`): look, wait 0.25 seconds (`tcreport.LOOK_GAP`),
  look again, take the frame, look a last time. A window that closed just before the press can stay on the screen for
  about 200 ms after sway stops listing it; the wait lets it go before the frame. If any answer is no, or can't be told
  (no answer from sway), the picture is all grey and neither the buttons nor the sentence are drawn again
  (`tcreport.not_alone`), also on an open page: a website beside or over the Desk, a window it opened, or the lock
  screen with the first name stay covered.
- **One deadline for the looks and the frame** (the reviewer, 1 January 2027). The Desk paints again 2 seconds after
  the press, so its boxes could belong to an older page than a later frame. All three looks and the frame keep within
  1.7 seconds (`tcreport.FRAME_SECONDS`) of the press; each step gets only the time left (sway is asked within 0.3
  seconds at most, the frame within `tccapture.SECONDS` at most). Past it, or with no time left for a step: no
  picture, and the case and its log go all the same. `report-taken` goes right after.
- **The press's time is the extension's own** (the reviewer, 1 January 2027). `desk-support.js` puts `at`
  (`Date.now()`, when the Desk's message reaches it) on the report it rebuilds; an `at` from the page is never used.
  The background and `thinclient-consent-host` pass it on as a finite number only, and `tcreport.from_desk` takes it
  the same way; it is neither kept nor sent to the ERP (the contract is unchanged). When `thinclient-faults` reads
  the press, its age is `time.time()` less `at` (`tcreport.press_arrived`), and the 1.7 seconds count from that
  moment less the age, so the time on the way from the Desk's click to `faults.sock` counts too. No `at`, an age
  below 0, or over 1.7 seconds: no picture, and the case goes all the same. A clock set back while the press is on its
  way moves the limit by that much; accepted, because it must happen within that same moment.
- **The road.** The Desk's page posts `{source: 'desk', type: 'report', ...}` on its own window; `desk-support.js` (top
  frame) and the background take it only from the Desk's own address and top frame, rebuild it with its own fields
  (`names` too), and hand it to `thinclient-consent-host`, which passes it to `thinclient-faults` on `faults.sock`. Back to the Desk's
  page only: `report-taken` (the picture is taken; the Desk paints nothing new until then, 2 seconds at most) and
  `report-state` (`waiting`, `sent` with the case, or `failed`); a waiting report is asked again every 5 seconds for a
  minute, then every minute for an hour, then one last time, and the Desk is told when it changes. `tc-info`'s `can` has `report`; without
  it the Desk sends the case itself, without a picture or a log.
- **A page inside the Desk that did not open** (the server side's contract, section 24, 1 January 2027), so ordinary
  people meet the button too: the Desk's page is told `{source: 'thinclient', type: 'frame-failed', origin, code,
  frame}` through the same `desk-support.js` path, to the Desk's own origin and top frame, in the Desk's own tab of
  the Desk's window only. `origin` is the address's origin, never its path. `frame` (contract section 24,
  1 January 2027: ERPNext and an Admin tab share one address, and a failed Admin tab put its sentence over a working
  ERPNext) is the name the Desk gave that frame (`place-holder-...`, of the Windows client's form), or `''`. For
  `SERVER_ERROR` it is the frame's own `window.name`, read by `frame-status.js` at the document's start, before
  the page's own scripts run. For `NO_ANSWER` no script of ours runs in the failed frame (Chromium's error page), so
  the background passes the failed address to `desk-support.js` only (never to the page), which takes the name of
  the one frame element of the Desk's page whose address is that one (its `#` part aside); none, or two with
  different names (a link followed inside the frame, a redirect): `''`, and the Desk then believes the word only for a
  single frame of that origin that never opened. `NO_ANSWER`: the frame's load failed (`webNavigation.onErrorOccurred`); `SERVER_ERROR`: the server answered 500 or above, which the frame's own document
  reads from its answer (`frame-status.js`, `PerformanceNavigationTiming.responseStatus`) and the background checks.
  Only a frame whose parent is the Desk's top frame; not for a load that was stopped (`net::ERR_ABORTED`) or that the
  thin client itself refused (`net::ERR_BLOCKED_BY_ADMINISTRATOR`, `net::ERR_BLOCKED_BY_CLIENT`); the same origin and
  code once in 10 seconds for a tab and frame (its name, or its address). **Not as agreed:** on 1 January 2027 the server side named
  `webRequest.onCompleted` as the source for `SERVER_ERROR`. It is not used, because it would need the extension to
  watch every site's requests, and P252 allows its `webRequest` the sign-in gateway's return address only. So an
  answer of 400 or above with an empty body, which Chromium replaces with its own error page (where no script of ours
  runs; `net::ERR_HTTP_RESPONSE_CODE_FAILURE`), is not told: the server answered, and whether it was 500 or above is
  not known there. Not checked in a browser. Without any of this nothing breaks.

**Code.** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcreport.py`: `from_desk` (the Desk's message),
`scrub` (the secrets), `Grey` (the grey rule), `known_names`, `name_words`, `names_form`, `grey_names`, `grey_message`
(the names), `journal_rows`, `fault_rows`, `log_text` (the log), `cover`,
`words_in_box`, `png`, `covered_picture`, `grey_frame` and `GREY_SIZE` (the picture; `tccapture.focused_size` its size;
unused for now: `capture`, `looked_frame`, `tccapture.py`: `capture`, `focused_output`,
`kiosk_display`, `to_rgb`), `call`, `read_offer`, `button_shown`,
`report_key`, `key_id`, `who`,
`Reports` (the queue and the ERP's answers; `unsent`, `back`, `heard`, `whose`, `ends`, `not_taken`). `thinclient-faults`: `work`,
`journal_units`, `journal_lines`, `Service.report` (a press, on its own thread), `Service.signed_in`, `Service.report_word` (the words
`report_state`, `report_back` and `report_heard`, `REPORT_WORDS`, each on its own thread, at most `HEARD_MOST` 64
ids), `last_fault`, `report_log`, the word `report` on its
socket (at most `WORD_MOST` bytes, 128 KB, for 200 names), the sender thread, and a sign-in that wakes it. `thinclient-consent-host`:
`REPORT_CAPABILITY`, `report_word`, `KNOWN_NAME`, `report_tell`, `report_state`, `report_follow` (one thread for each
waiting report; no answer is no `failed`), `REPORT_OTHER_MOST` 3, `report_back` (`REPORT_BACK_AGAIN` 5), `report_note`, `report_heard`, `REPORT_WORD_SECONDS` 25 (who is signed in is asked twice), `REPORT_BACK_MOST` 64, `IN_MOST` (one message from the
extension, 128 KB). `consent-extension/background.js` (`reportShape`, `DESK_ONLY`, `toDeskPage`, `reportToDesk`,
`report-back`, `frameFailed`, `FRAME_NAME`) and `desk-support.js` (`reportShape`, `toDesk`, `frameAt`, the first
`hello`, `{posted: true}`), `frame-status.js` (the frame's own name). Limits, as constants in `tcreport` from the server side's
contract: `KEPT` 5, `KEPT_SECONDS` 7 days, `LOG_MOST` 256 KB, `PICTURE_MOST` 2 MB, `SIDE_MOST` 8192, `BOXES_MOST` and
`LABELS_MOST` 32, `MESSAGE_MOST` 300, `NAMES_MOST` 200, `NAME_MOST` 80; our own: `NAME_LEAST` 2, `JOURNAL_LINES` 3000, `LINE_MOST` 1000 characters,
`ENDS_MOST` 200 ends no Desk heard yet. Tests:
`tests/test_thinclient_report_error.py` (also every example of the carried `grey.json`) and
`tests/test_thinclient_capture.py` (the capture against a fake compositor).

**Not built in this step, and why.**
- **The picture on a real screen:** the capture is tested against a fake compositor only; its first run on the
  virtual PC (sway, real monitors, the time it takes) comes before the image. Which monitor's size the Desk's boxes
  are measured in, with a display scale other than 1 or a turned monitor, is checked in that run too.
- **A button on the thin client's own pages** (the sign-in page that did not load, the sign-in that keeps failing, the
  locked screen whose unlock did not work, a desk that did not start, the enrolment page that finds no set-up service):
  nobody is signed in to Work on most of them, nothing could be sent without the SMS way, and their texts are for the
  owner to agree first. `tcreport.read_offer` and `button_shown` are ready for it.
- **The SMS way** for a person who is not signed in, and its QR code: off on every site for now.
- **"1 report not sent yet." before a sign-out:** the Desk's text, counted from the states it was told; since
  1 January 2027 a Desk that has loaded again is told each report of the person that waits ("No end is lost unheard"
  above), so its count holds. No count of its own is asked of the thin client.
- **The road after a load, in a real browser:** that the Desk's `hello` comes after its "Report error" listener is
  in place (both are in the Desk's one script, read from the server side's branch, not tried), and that an end
  posted to the Desk's page is shown there, are checked on the virtual PC with the Desk of the server side's branch.
- Not tried on a PC, a virtual PC or the test site: every part is checked by the unit tests only (run on the build VM
  or GitHub), the extensions' files by reading and `node --check`.

**Setup checklist.** Nothing to set on the thin client. When the server side makes a new `grey.json` or `grey.py`,
replace both files whole in `usr/local/lib/thinclient/grey/`, never edit them here. The tests compare them byte for
byte with the server side's once both are on one branch, and run every example of the new file through the reader and
through `tcreport.Grey`; the pages and labels they check are read from the file itself.

## The last copy without a connection (P198; owner, 29 December 2026)

The Windows client's "last copy" (its guide, [the Windows client](desktop-client.md), "The last copy", and its CONTRACT
section 5) on the thin client too, with the same texts, limits and clearing. The owner, 29 December 2026: "whatever is
done at one place, also changes in the other. make it this way always."

**Workflow.**

| Situation | Text shown | What the person can do next |
|:--|:--|:--|
| The Desk was open, then its address does not answer for 5 seconds, no copy | "No connection. Trying again by itself." | read, wait |
| The same, with a copy of decisions | "No connection. This is the last copy. Deciding needs a connection." and the decisions | read, wait |
| The same, with a copy of tasks | "No connection. This is the last copy. Changing a task needs a connection." and the tasks | read, wait |
| The connection is back | the cover goes; the Desk is as it was (a Desk tab whose own load failed goes back to the Desk) | work |
| The sign-out (or the sign-in page) did not load for want of a connection | the copy is gone first; "No connection. Trying again by itself." | wait: the sign-out is tried again, never the Desk |
| Get help's question or a helper's view is on the screen | no cover: the question, the strip and "End now" stay as they are | answer, end the view; the cover comes back after it |
| A start without a network | the start page, as before: "Waiting for the network" (no copy: it never outlives the browser) | wait |

The texts are the Windows client's, agreed by the owner with its screens on 24 December 2026 (its guide, "The person's screens"). The cover
lies over the whole Desk window; nothing under it can be clicked or typed into. The Web window is not covered: its
outside websites do not work without a connection, as in the Windows client.

**Logic.**

| Rule | Who decided, when, why |
|:--|:--|
| Kept: the person's own Inbox decisions and own tasks as last read, without pay or amounts (the server chooses the lines); at most 50 of each, 200 characters a text. | The Windows client, 24 December 2026; the thin client the same, 29 December 2026. |
| In memory only: the consent extension's worker and `chrome.storage.session` (Chromium keeps it in memory, never on disk); never `chrome.storage.local`, `TC_DATA` or any file. | As the Windows client ("Now memory only", 24 December 2026). |
| At most `offline_hours` (12), counted from its reading on the PC's clock since its start, sleep included (CLOCK_BOOTTIME), which nobody can set. Without that clock nothing is kept or shown. | As the Windows client; the clock, review of 29 December 2026. |
| Cleared at the sign-out (the Desk's tab leaves its address or goes to `/login`, also when the server ended the session), when the Desk's page names another person or nobody (Guest), when a helper begins to see the screen (Get help), and with the browser: every kiosk or PC start, a session's idle end, Personal, a lock that another person met (its only way out is a restart). | As the Windows client; Get help, Guest and the lock, review of 29 December 2026. |
| "No connection" 5 seconds after the Desk's address stopped answering, once the Desk was open. Tested every 15 s while a tab shows the Desk, every 2 s from a failed test, a failed load or the browser's "offline" event. A test is answered when the background's request or the Desk page's own one gets any answer (the page's own address is never stopped by Local Network Access, also for a Desk on a private address). | As the Windows client (5 seconds); the tests, 29 December 2026; the page's request, review of 29 December 2026. |
| A first load of the Desk that fails with no answer (a network error, not an answered error page), in a tab that has not shown the Desk: the start page's test passed and then the network went, or the next person's Desk after a sign-out; or, in the Desk's own tab, a load of the sign-in service (`tailnet.signin_hosts`; without them any address outside the Desk) that fails so. 2 s later the tab goes back to the kiosk's start page (`start.html#next=`), handed only the Desk's start address, its `/login`, or, for a step of the sign-out, the sign-out (never the Desk), never the address that failed (a sign-in callback would be opened again); a tab that shows another page within the 2 s stays there. A sign-out handed over opens as soon as the Desk answers, before Work or Personal is offered. The start page shows its own text ("Waiting for the network") and opens the Desk once it answers. The start page opens only an address on the Desk's origin or a page of this computer (127.0.0.1); anything else opens the Desk. A window the Desk opened and any other tab are left alone. | Review of the live run, 29 December 2026: before, Chromium's own error page stayed. |
| A failed load of a step of the sign-out (on the Desk's address `logout`, `finish_logout` or the sign-in gate's `sign_out`; `end-session` on any address), of the Desk's sign-in page or of the sign-in service (`tailnet.signin_hosts`) from the Desk's tab clears the copy first and goes back to that same address, at least 2 s after it failed; any other address outside the Desk clears it and goes to the Desk, or, without `signin_hosts` (the default), back to that same address too; a failed page of the Desk goes back to the Desk. Where each parked tab goes is kept in `chrome.storage.session`; a parked tab a new worker cannot place goes to the sign-out and the copy goes. Our page shows Get help's question and strip as every page does. A sign-out that never reached the server must not sign the same person back in. | Reviews of 29 December 2026. |
| A step of the sign-out answered with a page (an error of the server's, e.g. 500) and no sign-in page (the Desk's `/login` or the sign-in service) within 15 s: the kiosk restarts through `thinclient-profile-ctl` (`signout-stuck`, with nothing in it: the Work session ends, the browser is wiped, the Desk's sign-in page follows). Each answered step starts the 15 s anew (kept in `chrome.storage.session` on the PC's clock, so a worker that starts again keeps the rest of it, and only while the tab still shows a step of the sign-out: any other mark is dropped, so it never restarts the kiosk in the next person's work); a failed load (tried again until answered) or a closed tab stops it; nothing is done while Personal is open (ending Personal restarts the kiosk anyway), when a Work session began since, or within a minute of the last such restart. The Windows client gives up after about five error answers instead: it has no kiosk to restart. Known, not covered: an error page on the sign-in service's own address (not a step of the sign-out) or on the Desk's `/login` counts as the sign-in page and stops the 15 s, so the person stays in front of it; telling its status apart would need the extension to read every answer of those addresses (a wider host permission than the sign-in callback it has). | Design, 29 December 2026 (review of eb20f82a6): nobody is left in front of a 500 page. |
| No cover while Get help's question or a helper's view is on the screen; only a tab that shows the Desk (never its sign-in page) gets it; every tab on the Desk's address is told when it goes; the covered page asks every 3 s and takes it off at "off" or without an answer within 5 s; a worker that started again finds the Desk's tabs again. | Review of 29 December 2026: a cover must never hide Get help or stay for good. |

**Code.**
- The Desk (`public/team_tasks/inbox.js`, the Windows client's branch) asks `home?offline=1` and posts
  `{source: 'desk', type: 'keep-offline', inbox, tasks}` on its own window when `thinclientInfo.can` has
  `offline-1229`; two empty lists clear the copy.
- `consent-extension/desk-offline.js` (the Desk's own page, top frame) hands it to the background with the page's user
  (`#ph-tc-data`), tells the user at each load, and draws the cover (a modal dialog in a closed shadow root, put back if a
  page script removes it, raised again above a dialog or popover the Desk opens), asks the background every 3 s while
  it is up, and answers the background's `offline-probe` with the same request from the page; `offline-view.js` holds the texts and draws the lines as text only; `offline.html` and
  `offline-page.js` are our page for a Desk tab whose own load failed (allowed in the Desk window's `URLAllowlist`,
  `tcsettings.OFFLINE_PAGE`; it loads `content.js` too, for Get help). `desk.json` carries `offline_hours` and
  `signin_hosts`.
- `thinclient-profile-ctl` `signout-stuck` (`Ctl.signout_stuck`), relayed by `thinclient-consent-host` (`signout_stuck`, the verb alone); the 15 s in `offline.js` (`STUCK_MS`).
- `tcsettings.signin_allowed_errors`: a `tailnet.signin_hosts` entry that does not open in the Desk window stops the
  render and the signed file; on the thin client `thinclient-settings` only logs it ("applied anyway") and applies the
  file.
- `consent-extension/offline.js` (loaded by `background.js`): the checks of the lines, the copy, its clock and its
  clearing, the tests of the Desk's address (a HEAD of `/api/method/ping`, no cookies) and when the cover shows.
- `thinclient-consent-host`: `can` has `offline-1229`; `uptime` answers the milliseconds since the start (CLOCK_BOOTTIME);
  the clearings go to the link log (`offline-copy-cleared-...`).
- Setting: `offline_hours`, default 12, 0 to 12 (0 = none), the company's administrator in the signed settings; left out
  of the file at its default. Numbers (constants of `offline.js`): 5 s before the cover, tests every 2 s and every 15 s,
  4 s for one test, the copy's age looked at every minute.
- Memory and the disk: a thin client alone has no swap (live-boot without `swap`, nothing calls `swapon`). On a PC that
  runs desks the copy can reach that PC's swap, which is encrypted with a key that is gone at power-off
  (`tchost.swap_commands`); "memory only" means we write no file, as for every open Desk page there.

**Setup checklist.** Nothing to set (the default is 12 hours). Tests: `tests/test_thinclient_offline_copy.py`.

## Dialog windows stay above their window (owner, 28 December 2026)

**Why.** A Chromium dialog (the "Open File" chooser of a site's upload button, Save as) is a window of its own. Guest
placed it as a sway tab beside the browser; one click on the browser's tab hid it, and the browser took no input
until the dialog closed (reproduced in the virtual PC on 28 December 2026). Whether this was the cause of the Guest
freeze reported that day is not proven. The Desk placed such a window full screen under its bar, and the Web app as
one of its sites' windows. The rule agreed the same day: every dialog floats above its window, centred, with the
keyboard, in Guest, the Desk kiosk and the Web app's windows, and is never hidden behind or beside it.

**Workflow.** Nothing changes for the person but that the dialog is always in front: a click on the window behind it
gives the keyboard back to the dialog; Ctrl+` hides a Web dialog with the Web window and brings it back in front with
it. Bubbles inside the browser ("Leave site?", a site asking to notify or to know the place) are part of the browser's
own window and need nothing of ours (a notification question was seen working in Guest).

**Logic.**
- sway sends its "new" event before it floats a window (sway 1.10.1; the event says "con"), so the watch reads sway's
  tree right after the event. A window sway floats by itself is a dialog: GTK's dialogs name their parent window
  (xdg-foreign, which our sway offers), and sway floats those (seen for Guest's and the Desk's file chooser).
- The second sign: sway did not float the Web app's file chooser (likely timing, from reading, not proven: Chromium
  shows the dialog without waiting for its parent's handle, and sway decides once; so both signs hold for all three).
  Chromium names its own windows by its `--class` ("thinclient-...") or "chrome-..." for an app window; GTK's dialogs
  carry another name ("chromium"). A window of one of our browsers with neither name, while the same program has a
  window with another name, is a dialog. An X11 window's type or "transient for" counts too (our sway runs without
  X11).
- A window Chromium names as its own (`chrome-...`, `thinclient-...`) is never a dialog, asked before sway's tree: our
  own placing can float such a window before its "new" event is read.
- A window the watch placed before never counts (a new sway after a kiosk restart numbers its windows from 1 again:
  the list is emptied then).
- A dialog is marked in sway (`tc-dialog-<id>`), so a restarted window service knows it again.
- It goes to its program's workspace (the Desk's, or Guest's), never full screen, floating, inside its box, centred
  there, with the keyboard. On the Desk's workspace (the Desk's and the Web app's dialogs) the box starts below the
  Desk's top row, as the Web window does: a Desk dialog left open while the Web app is in front shows nothing over
  the top row, and is in front again with the keyboard when the person goes back to the Desk (case 7 of the review
  of 29 December 2026). The top row's height comes from the Desk's report (its row's height in screen pixels: zoom
  and display scale included): with "Web" (`POST /web/show`), and without a show (`POST /web/top`, 29 December 2026:
  once the row is drawn after the sign-in and whenever it changes, at most once a second; it never shows, hides or
  starts the Web app, and a later show wins with its own number). At the session's end (the Desk's sign-out, a kiosk
  start) the height goes back to the start height. Before the first report in a start it is the row's 44
  pixels times the browsers' display scale (`--force-device-scale-factor` in the browsers' flags, read by the same
  helper End uses; 1.0, said once in the log, when the flags cannot be read). Until 29 December 2026 it was 44 at
  every scale, and a Desk chooser opened before the first report covered part of the row at 1.25 and 1.5 (live
  dialog case "small"). Guest's box starts below End (`tcwindow.END_HEIGHT`, 40 pixels at display scale 1, times the
  browsers' display scale from the kiosk's flags), across the whole width: a click on the dialog's corner never lands
  on End (review of the End branch, 29 December 2026). The dialog is placed once more half a second later. One that
  grew past its box or was dragged out of it is put back only at the next time it, or a window of its program, gets
  the keyboard, and when the Web app is shown (GTK's chooser asks for 822 pixels again on an 800-pixel screen when it
  gets the keyboard back); not while it is being dragged.
- While another window of the same program, or an older dialog of it, gets the keyboard, the newest dialog of that
  program takes it back (a question over Save as waits for nothing; Save as waits for the question).
- A Web dialog is not a site's window: it is never resized as one, goes to the scratchpad with the Web windows and
  comes back last, in front, centred; on the screen already, it is left where the person put it.
- The Desk's popup over the Web window (tcabove) never takes a dialog as its window.

**Code.** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcwindow.py`: `note_dialog` and `_gtk_window`
(sway's "new" event), `known_dialogs` (the marks, at every connection), `is_dialog`, `_dialog_commands`, `_room`,
`front_dialog` (sway's "focus" event), `keep_inside`, `forget_dialog` (its "close"), `_layout_dialogs` (the Web app).
Tests: `tests/test_thinclient_sway.py` (`Dialogs`, with sway's events and tree as recorded in the virtual PC); the
virtual PC (`testing/tcend_try.py`, `testing/tcend_pc.py`: `record` writes sway's events and tree; a stand-in page
with a file input, a page that opens the chooser again and again, "Leave site?", permission questions).

**Known limits.** sway lets a person drag a floating window part way off the screen by its title; it is made to fit
again the next time it, or a window of its program, gets the keyboard, or when the Web app is shown. The Desk's zoom
(Ctrl plus) is inside its browser: the window service knows it from the Desk's report without a show (`/web/top`,
live case `zoomed`). A Desk image without that report (and a thin client that answers it with 404) leaves the start
height until the Web app is shown, as before 29 December 2026. All sites of the Web app are one program: a
dialog of one site takes the keyboard back from another site's window until it is closed.

**Setup checklist.** Nothing to set.

## Signing in with a code from the phone (P422; owner, 1 January 2027)

The person taps "Sign in on a computer" in the company phone app and gives the finger. The phone sends a random
8-byte number N by Bluetooth LE. The logged-out PCs and desks that hear it, and the person's own locked desk, open a
small field; the person types the two characters the phone shows at the PC they mean, and that PC's browser is signed
in (or the desk is unlocked). Built switched off: nothing of it shows until our own switches and the ERP's `offered`
say on and the PC's Bluetooth listens. The contract between the phone, the ERP and the PCs is private; this section is
the thin client's whole part. It has three pieces that talk through one interface:

- **the desk's helper** (`tcphone.Phone` in `thinclient-profile-ctl`, root): it hears N, asks the ERP, keeps every
  start of this desk and answers the requests below;
- **the sign-in page's part** (the consent extension's `phone-signin-main.js`, `phone-signin.js`, `background.js`;
  the requests go through `thinclient-consent-host`);
- **the lock** (`thinclient-lock`, root): it asks the same requests on `thinclient-profile-ctl`'s socket itself.

### Workflow

1. **Setting up:** the image carries the way switched off. The administrator signs `phone_signin.sign_in: true` (and
   `phone_signin.unlock: true` for the lock) into the settings file; the ERP's own switch (`offered`) must say on
   too. Nothing restarts.
2. **Before the sign-in page or the lock opens,** the helper asks the ERP `offered` and keeps the answer (in memory,
   at most 15 minutes), again every 10 minutes while the page stands. No answer: today's page and no listening.
3. **At rest.** The sign-in page is today's page. When its passkey step comes, our card stands in its place:
   "Initiate login on your phone" and **Show QR**. On the lock: the same line, and **Show QR** in place of Unlock.
4. **The phone sends N.** A PC with several desks: the host listens while no desk has borrowed the controller and
   passes N to every running desk that asked for numbers. A PC with one desk, or a desk with its own stick: the desk
   listens beside `bluetoothd`.
5. **The desk takes N** when it is strong enough, once: if its screen is on, it asks the ERP `heard`; if its screen is
   dark, it waits for a touch of its mouse or keys (at most 3 s after it last heard N), or for hearing N again once
   the screen is lit.
6. **The field opens** when the ERP says `show`: the page and the lock ask `phone-window` once a second and show the
   field for two characters with a bar for the seconds left.
7. **The person types the two characters.** A bar shows. The sign-in page runs the sign-in service's
   `computer-signin` flow in its own browser; the lock runs `computer-unlock` itself. Then the Desk opens (the sign-in
   page, which only reports how it ended), or, on the lock, once the ERP accepted `unlocked`, the Desk is back where
   it was. The page or the lock tells the helper how it ended, and the helper tells the ERP, again while it is busy.
8. **Show QR** starts exactly today's passkey step (Chromium's own dialog with the QR code, or today's unlock page on
   the lock), for everybody. Meanwhile no field opens on that desk.
9. **Something went wrong.** A wrong code: "Wrong code. Start again on your phone." Anything else: "Not signed in.
   Start again on your phone." The person starts again on the phone.
10. **No Bluetooth, or it is switched off:** today's page, with the QR starting by itself; the line comes back when the
    radio does.

| Situation | Text shown | What the person can do |
|---|---|---|
| At rest (the way on, the radio listening) | Initiate login on your phone; Show QR | start on the phone, or press Show QR |
| A phone near it has started | the same line, a field for two characters and a bar | type the code |
| The code was typed | a bar | nothing |
| Typed on another PC, or the time is over | at rest again | |
| Wrong code | Wrong code. Start again on your phone. | start again on the phone |
| It did not work | Not signed in. Start again on your phone. | start again on the phone |
| Off, no radio, no answer within 3 seconds, an error | today's page, unchanged | as today |
| Somebody else's locked desk | at rest; no field | |
| Three windows with nothing typed within 5 minutes (quiet) | the same line, now a button; no field opens by itself for 5 minutes | press the line (then start on the phone), or Show QR |

### Logic

| Rule | Who, when | Why |
|---|---|---|
| The way shows only while our switch and the ERP's `offered` both say on; no answer means today's page | contract draft 5, owner's base of 1 January 2027 | no new image or setting to switch it on or off; never a page that changes under the person |
| One switch for unlocking: `phone_signin.unlock` (with `sign_in`, and the ERP's `unlock`). `lock.phone_unlock` (Decision 2's switch, 22 December 2026) is retired: a file or profile that still carries it passes, its value is not used | P422 integration, 1 January 2027 | one place to switch it; a signed file written before still passes |
| "Initiate login on your phone" on the PC; the same way unlocks the thin client; two characters, 15 seconds | owner, 1 January 2027 | |
| **Show QR** stands for everybody, on the sign-in page and on the lock | owner, 1 January 2027: "normal qr continues to work until android app is launched / apple users will get eventually / guests always use it this way" | |
| "Show QR" and the two failure texts are ours, on the owner's review list | owner, 1 January 2027: "skip checking texts with me. keep them short and relevant" | |
| The QR never comes and goes: the passkey call waits at most 3 s for our part's decision; off, no radio, unknown or no answer: it goes on at once | contract draft 5 | the person never sees a QR vanish |
| No working Bluetooth, no line: `listening` is true only while listening really runs for that desk | P422, 1 January 2027 | a line nothing can answer is not shown |
| `phone-offered` with `wait` (the page's first ask, the lock's) also waits for listening when the way is on and the desk takes numbers, looking every 0.1 s (`tcphone.LISTEN_WAIT_STEP`) until 0.3 s (`ANSWER_MARGIN`) before the same 3 seconds end | P422, 1 January 2027 | the listener starts a second or a few after the way is on; without the wait the first passkey step would often go on without the line; the margin lets the answer reach the page before its own 3 s |
| While the QR step runs on a desk (`phone-qr`), no field opens there, no number is taken and our own listener closes; a PC with several desks stops the host's scan anyway while that desk has borrowed the controller | contract draft 5, "The Bluetooth is only listened to, never lent, for this way" | Chromium's QR search has the radio alone |
| Below the minimum signal a number is not taken | contract, "N" | only who is near the phone counts |
| Many numbers at once: a desk takes a new number only while fewer than 4 `heard` questions run (`tcphone.ASKING_MOST`), fewer than 32 starts are kept (`STARTS_MOST`) and there is room for a new number: 20 at once (`NEW_BURST`), then room for one more every 3 seconds (`NEW_EVERY`: 20 a minute, coming back steadily, so a real phone is taken a few seconds into a flood and not only after it); the rest are dropped and not remembered. R is kept for 400 numbers at most (`REMEMBERED_MOST`; 20, then 20 a minute for 15 minutes, is 320), the soonest to go first. The host passes new numbers to its desks the same way: 20 at once (`FORWARD_NEW_BURST`), then one every second (`FORWARD_NEW_EVERY`: three times a desk's pace, as the host also passes numbers its desks drop, too weak or already used). Every number the host passes, new or known, also needs room in all: 20 at once (`FORWARD_ALL_BURST`), then one every 0.05 s (`FORWARD_ALL_EVERY`: 20 a second, so known numbers, each passed every 0.5 s, cannot fill the desks' channels however many there are). These replace a fixed count per minute (`tcphone.Room`, the same day). Fixed, no setting. No thread to be had: that start goes; any error while passing a number on closes the listener's socket (no line meanwhile) and it opens again after 5 seconds | P422, 1 January 2027 | anyone in range can send made-up numbers; each costs a thread, a signature and ERP calls. 4 and 20 are far above a busy office (one or two people start at a time) and keep what a flood can cost well under the ERP's 600 calls a minute for one PC; room comes back steadily, so a real phone that is heard again is taken within seconds, during the flood too |
| Each number once; R remembered 15 minutes; N only in memory, never logged, never to a server | contract, "N" and "Logged" | N is what proves nearness |
| What openssl signs stays in memory: a memfd (`/proc/self/fd/N`), else a file in `/run/thinclient`, never beside the key (`tcproof.sign`; openssl needs the message's size, so no pipe) | P422, 1 January 2027 | `typed`'s signed lines hold the window's secret, the two characters and F, and without a TPM the key lies beside the node's saved state |
| A dark screen has not heard the phone; a touch within 3 s asks, and so does hearing the number again once the screen is lit (looked at once a second at most, `tcphone.DARK_LOOK_EVERY`) | contract, "When the PC's screen is dark"; P422, 1 January 2027 | nothing lights up by itself; a person who wakes the screen and starts a moment later is still heard |
| The host listens only while no desk has borrowed the controller, and resets it before a desk borrows it | P281's reset kept | a desk gets the controller clean |
| `typed` carries the newest start's secret; the answer's `number_hash` says which start matched, and N comes with the note | contract, "Several starts at one PC" | two people near one PC |
| No key after the 15 seconds; a `typed` on its way is still answered | contract, "The code" | the last moment costs nobody |
| A busy ERP (`not_available`, `limited`; an HTTP 429 counts as `limited`, a 502 or 503 as `not_available`: `tcphone.HTTP_BUSY`) ends nothing: `heard` is asked again every 2 seconds (`tcphone.HEARD_AGAIN_EVERY`) while the number is still heard (within 3 s) and for the code's 15 seconds at most; `typed` again with the same fields once a second while the code's seconds last, 10 seconds at most (`TYPED_MOST_SECONDS`, two `ASK_SECONDS`: what the page and the lock already wait for); `state` again at the next round, the field staying open. A busy answer never counts as a window with nothing typed | contract draft 6, change 10 ("ask again; it never ends a sign-in"); P422, 1 January 2027 | one busy moment of the ERP must not close a field, fail a code or make the PC quiet; a 429 is the ERP's own limit and a 502 or 503 its proxy while it restarts, the same busy moment, so none of them gives up after two tries or keeps the number from being asked for 15 minutes; 2 s keeps a flood's retries well under the ERP's limit |
| A desk that waits calls nothing but `offered`; `state` once a second only while a field is open or a sign-in runs | contract | no load on the ERP from idle PCs |
| How it ended (`state` with `end`) is sent again once a second while the ERP gives no answer (none, another HTTP error) or is busy (`not_available`, `limited`, or an HTTP 429, 502 or 503), until 30 seconds after it was first sent (`tcphone.END_SECONDS`; `END_TRIES` only an outer cap). Accepted only with the answer's `accepted: true` (true only when this PC's own `unlocked` or `signed_in` came in time; a repeat gets the same answer); `accepted: false`, an ok answer without the field (an older server) or another refusal (`not_proven`, `too_late`, ...) stops it at once, not accepted | contract draft 6, changes 7, 10, 15 and 16; the server's review, 1 January 2027 | one busy moment of the ERP must not sign an honest person out |
| The lock opens only after the ERP accepted `unlocked`: the flow ended signed in, the same person, the login ended (with the retry-then-go rule), `phone-end unlocked`, then the helper's `phone-result` `told` `accepted` (asked at once, then once a second, the bar shown), then `_unlock`. `not_accepted`, or no acceptance within 35 seconds (`PHONE_ACCEPT_SECONDS`: the helper's 30 and a little): still locked, "Not signed in. Start again on your phone." The page (`signed_in`) only reports; what it shows does not change | contract draft 6, changes 15 and 16, 1 January 2027 (replaces locking again after an unaccepted unlock, the same day) | the phone's "Not signed in" is then true, and the desk never stands open for a login the ERP refused |
| After 3 windows within 5 minutes that closed with nothing typed anywhere, no window opens by itself for 5 minutes; fixed, not a setting. A code typed at another PC does not count | contract draft 6, change 6 (the PC counts); what counts as "nothing typed" is ours | somebody who keeps starting in a busy office |
| The line "Initiate login on your phone" is plain text, not a button and not focusable, at all times but one: while the PC keeps quiet it is a real button with the same words (Tab and Enter reach it), and a press only ends the quiet (`phone-wake`). The same on the lock | contract draft 6 ("a press on 'Initiate login on your phone' ends the PC's quiet time"); review of 1 January 2027 | nobody thinks the line starts something on the phone |
| The flow's GET only after both characters | contract, "F is fetched only when the two characters are there" | the GET replaces the running sign-in plan in that browser; Show QR would break |
| N and the note only in a request's body, never an address, the history, a log or the console | contract, "Who brings what" | |
| The page asks who is signed in in that browser just before its last step (the POST) too. After a time-out or an unreadable answer to that step it asks again (5 s at most each time; no answer by then is "not known"): nobody before and somebody after, on to the Desk; anything else (nobody after, not known, or somebody already before, so not this login), the page itself runs the sign-in service's end of a session (`default-invalidation-flow`, a GET in that browser with its cookies, as the lock ends its own login), then "Not signed in" and today's sign-in page anew. No `cookies` permission | server's review and review of 1 January 2027; the ask before the POST, P422, 1 January 2027 | the page never says "Not signed in" while a login stands behind it, no half login stays behind, and a login that stood before is never taken for this one |
| The lock runs `computer-unlock` itself, in a cookie jar in memory, asks "who am I", compares the person as after a passkey, and ends that login at once | contract draft 6, change 3 | the lock browser has no extension and its pipe cannot run a page's script |
| Every doubt about **who** it is keeps the desk locked. When only the **end** of the lock's login fails (the invalidation call, or "who am I" still answering after it), it is tried once more, then the same person goes on all the same (to the ERP's acceptance), with one log line | contract side, 1 January 2027 | the person is proven and the jar is emptied; the sign-in service keeps that login one minute at most and it opens nothing |
| The 15 seconds are not a setting | owner, 1 January 2027 | |
| "Sign-in: by the person's phone only" (2 December 2026) still holds | owner | the passkey stays on the phone |

**The sign-in page in detail.** The passkey call is held in the page's own world (`phone-signin-main.js`) until our
part decides, at most 3 seconds. Only on our own sign-in host's flow pages (`tailnet.signin_hosts`), in the top frame;
address-bar suggestions (`mediation: "conditional"`) and calls without a challenge are never held. A question held
longer than 5 minutes may have run out at the sign-in service: **Show QR** then loads the page anew and that load's
step starts at once. "On" needs the helper's `sign_in` and `listening`: asked when the page loads (`wait`: the helper
asks the ERP now when it keeps nothing) and every 5 seconds from memory while it stands. A running QR question is
never taken away; one held while the radio goes is let go at once. The field takes 2 to 9 and A to Z without I, L
and O, small letters as large ones, and no keys after its seconds. After both characters: GET
`/api/v3/flows/executor/computer-signin/` in that browser with its cookies (F is the `initial_value` of the field
`browser`); `phone-typed` with the characters and F, and after `wait` `phone-result` once a second; POST
`{component: "ak-stage-prompt", browser: F, note, number: N}`. `xak-flow-redirect`: on to the flow page's own `next`,
the Desk's ordinary sign-in. A refusal: today's sign-in page anew, with the text. A time-out (20 s), an error or an
unreadable answer: "who am I" first (`/api/v3/core/users/me/`, 5 s at most, `ME_MS`: no answer by then counts as
not known; it was asked just before the POST too), as in the table above; anything but nobody before and somebody after: GET
`/api/v3/flows/executor/default-invalidation-flow/` in that browser (5 s at most), then "Not signed in". While
`phone-window` says `quiet`, the line is a button (`wake`, the same words) and the plain line is hidden; a press
sends `phone-wake` and the line is plain text again at once.

**The lock in detail.** It draws the field on its own page (`lock.html`). Its browser runs without extensions and
its control pipe is browser level only, so the page puts the typed characters after its fragment (`k=`,
`location.replace`, no history entry) and `thinclient-lock` reads them from the pipe's `Target.targetInfoChanged`.
While the PC keeps quiet the page gets `q=1` and shows the line as a button; a press puts `z=1` after the fragment
(`tclock.woken_in`), and `thinclient-lock` asks `phone-wake` and draws the line as plain text again.
It then runs `computer-unlock` (the same steps and fields as `computer-signin`; the ERP's note says what it is for,
and each flow refuses the other's note) in a cookie jar in memory made for this one run (`tclock.code_unlock`). F comes
from this run's own GET. It asks "who am I" with the login it got, then ends that login at the sign-in service
(`/api/v3/flows/executor/default-invalidation-flow/` in the same jar, also after an error, a refusal or a time-out;
tried a second time when "who am I" still answers), and empties the jar. It compares the person exactly as after a
passkey (`tclock.same_person`). The lock never signs in to the business system. The conditions of 1 January 2027
from the contract's side, and how each is met:

- **Memory only:** F, N, the note and the jar live in the thread that runs the flow; no file, no log, no other
  process, no command line.
- **The login ends at once:** the invalidation flow's logout stage ends the session of the request it runs in, this
  jar's only. It does not end the Desk's sign-in behind the lock, and it is not a computer session: the jar talks only
  to the sign-in service, never to the Desk or the business system (P172, `portal/sso.py`).
- **The same way as the lock browser:** no proxy (`tclock.flow_opener`, `ProxyHandler({})`; the lock browser starts
  with no proxy flag, no proxy in its environment and `DnsOverHttpsMode` off), and the sign-in host by name through
  the hosts file, where `thinclient-tailnet` puts the sign-in gate's private-network address (P193).
- **The headers in one place** (`tclock.FLOW_HEADERS`, `FLOW_POST_HEADERS`, `FLOW_CSRF_HEADER`): JSON, no Referer,
  no Origin, no CSRF token, until the contract side's test says otherwise.
- **Who:** only the same person unlocks, through `_unlock`; every doubt about who it is keeps the desk locked.

**Why the lock asks `thinclient-profile-ctl` and does not import `tcphone` itself.** The desk's `Phone` in
`thinclient-profile-ctl` already knows when the desk is locked (`phone_place`), holds the listener, the starts, the
secrets and the kept `offered` answer, and its socket is the one the lock already asks for the session. A second
`Phone` in `thinclient-lock` would listen on the same radio and ask the ERP `heard` a second time for the same desk,
with two sets of secrets. So there is one `Phone` a desk, and the lock is one more caller of its requests.

### Code

| Where | What |
|---|---|
| `rootfs/usr/local/lib/thinclient/tcphone.py` | the number in the air (`ad_number`, `hci_reports`, `mgmt_reports`), the host's scan (`scan_commands`, `HostScan`, `Forward`), the one-desk listener (`LocalListener`), the dark screen (`screen_dark`), the ERP's answers (`read_offered`, `read_heard`, `read_typed`, `read_state`), the calls (`Asker`), the desk's side (`Phone`: `window`, `typed`, `result`, `end`, `_end_told` and `_tell_end`, `qr`, `quiet`, `wake`, `poll_once`) |
| `rootfs/usr/local/lib/thinclient/tcproof.py` | `heard_text` (`tc-heard-v1`, six lines) and `typed_text` (`tc-typed-v1`, seven lines), signed with `sign_with_session_key`; `sign` keeps the message in memory (`_sign_in_memory`, else `_sign_in_run`) |
| `rootfs/usr/local/lib/thinclient/tcbt.py` | `Share.listen`, `_listen_switch`, `_command`; the reset before a desk borrows a listening controller |
| `rootfs/usr/local/sbin/thinclient-host` | `phone_number`, `phone_send`, `phone_round`; the desk's `{"phone": "listen"}` (`tchost.parse_agent_line`) |
| `rootfs/usr/local/sbin/thinclient-desk` | `PhoneAsks`, `host_phone` |
| `rootfs/usr/local/sbin/thinclient-profile-ctl` | `phone_place`, the `phone-*` requests, `seat active` -> `Phone.woken` |
| `rootfs/usr/local/sbin/thinclient-consent-host` | `phone_answer`: the page part's six messages, each with its own fields only |
| `consent-extension/phone-signin-main.js` | the page's world: holds `navigator.credentials.get` until Show QR, the radio going, or no "on" within 3 s |
| `consent-extension/phone-signin.js` | the card (line, the line's button while quiet, field, bar, Show QR), the `phone-offered` and `phone-window` asks, the flow, "who am I" and `endHere` after an unclear end, `setQuiet` and `wakeUp`, the texts at rest after a reload |
| `consent-extension/background.js` | `phonePage`, `phoneFromPage`, `phoneWindow`, `phoneAnswer`: the relay to `thinclient-consent-host`, for our sign-in host's flow pages only |
| `consent-extension/manifest.json` | the two scripts, top frame, at document start; the page's one after `bluetooth-main.js` |
| `rootfs/usr/local/sbin/thinclient-lock` | `_phone_round`, `_phone_window`, `_phone_wake`, `_phone_accept`, `_phone_qr`, `_phone_typed`, `_phone_run`, `_phone_note`, `_phone_finish`; `System.phone` (`thinclient-profile-ctl`'s socket) and `System.code_unlock` |
| `rootfs/usr/local/lib/thinclient/tclock.py` | `PHONE_TEXTS`, `PHONE_ALPHABET`, `page_url`'s phone part, `code_chars`, `typed_in`, `woken_in`; `code_unlock`, `computer_unlock`, `end_signin` (`END_TRIES`), `flow_opener`, `UNLOCK_EXECUTOR`, `END_EXECUTOR`, the headers |
| `rootfs/usr/share/thinclient/pages/lock.html` | the lock page's line (a button only with `q=1`), field, bar and texts |
| `tcsettings.py` (`DEFAULTS['phone_signin']`, `LIMITS`, `RETIRED`, `files`), `thinclient.py` (`merged`, `leave_out_defaults`) | the settings and `/etc/thinclient/phone-signin.json` (group `phone_signin`: nothing restarts) |

**The ERP's calls** (`POST .../erpnext_drive_integrations.private_network.phone_signin.<call>`, `offered` a GET;
checked against the ERP's own `phone_signin.py` on 1 January 2027): `offered` -> {sign_in, unlock, minimum_signal};
`heard` {machine_key, name, number_hash, place, signature} -> {show, secret, seconds_left} or {show: false};
`typed` {machine_key, name, secret, characters, browser, signature} -> {number_hash, note} or {number_hash, wait};
`state` {secret, end} -> {state: waiting, typed or ended; note after a wait}. Refusals: `bad_request`, `not_proven`,
`wrong_code`, `too_late`, `not_yours`, `not_available` (`limited` is read too). Too many calls: HTTP 429, no answer.

**The requests of `thinclient-profile-ctl`** (the page's through the consent helper, the lock's on the socket):

| Request | Answer |
|---|---|
| `phone-offered` {wait} | {sign_in, unlock, listening} or {unknown: true, listening: false}; without `wait` from memory only |
| `phone-window` | {show, seconds_left, place, quiet}: `place` `out` is the sign-in page's, `locked` the lock's; `quiet`: the PC keeps quiet (never with a field, a sign-in or the QR step) |
| `phone-typed` {characters, browser} | {result: note, note, number} \| {result: wait} \| {result: a refusal, busy or failed} |
| `phone-result` | {state: none, waiting, note, ended or failed; note and number with note; once an end was told: told (telling, accepted or not_accepted) and told_end} |
| `phone-end` {end} | {}: signed_in, unlocked, other_way or failed |
| `phone-qr` {on} | {}: the QR step runs (true) or is over; over by itself after 5 minutes or when the kiosk starts again |
| `phone-wake` | {}: the line was pressed while quiet: the quiet ends |
| `phone-listen`, `phone-number` {n, rssi}, `phone-host` {listening} | root only, for `thinclient-desk` |

The background keeps only each answer's own fields and gives the page {sign_in, listening}, {show, seconds_left}
(`place` `out` only) and `quiet`, and {note, number} | {wait: true} | {code}.

**Settings** (in the signed file; who changes them: the company's administrator; left out of the file at their
defaults):

| Setting | Default | Range |
|---|---|---|
| `phone_signin.sign_in` | false | true or false |
| `phone_signin.unlock` | false | true or false (needs `sign_in`): "unlocking by it" |
| `phone_signin.minimum_signal` | -75 | -90 to -50 dBm (the ERP's `minimum_signal` wins where given) |
| `lock.phone_unlock` | retired | accepted and not used (`tcsettings.RETIRED`) |

Fixed, not settings: the 15 seconds; the page's wait for `offered` (3 s) and its ask every 5 s; `phone-window` once a
second; a held passkey question let go only younger than 5 minutes (`HOLD_MOST_MS`); quiet after 3 windows in
5 minutes, for 5 minutes (`tcphone.QUIET_*`); `end` again once a second for 30 seconds while the ERP is busy (`tcphone.END_SECONDS`); the
lock's end of its login tried twice (`tclock.END_TRIES`); the lock's wait for the ERP's acceptance of `unlocked`,
35 seconds at most (`PHONE_ACCEPT_SECONDS`).

Tests: `tests/test_thinclient_phone_signin.py` (the helper), `tests/test_thinclient_phone_signin_page.py` (the
page's scripts, in Node with a fake page), `tests/test_thinclient_phone_signin_lock.py` (the lock: `FlowTest`,
`MemoryTest`, `RouteTest`), `tests/test_thinclient_lock.py` (the old two digits gone, `lock.phone_unlock` retired).

### Setup checklist

1. The ERP's `offered` answers on the test site.
2. `phone_signin.sign_in: true` signed into the test settings file (and `phone_signin.unlock: true` for the lock,
   only once the server part is live); a thin client shows the line only with both on and its Bluetooth working.
3. On a PC with desks: the support report's Bluetooth line says "listening for phones" while a desk is logged out.
4. On a real thin client (cannot be tested without one): the card in place of the passkey step; Show QR opens
   Chromium's dialog; a code signs in and opens the Desk; a wrong code and a code typed late; Bluetooth switched off
   shows today's page and its QR; the same on the lock, with another person's phone too; a phone in the next room
   (the minimum signal).

### Not done or not checked

- The sign-in service's `computer-proof`, `computer-signin` and `computer-unlock` flows are built on the server side
  (`integrations/authentik/phone-signin`) and tried on a throwaway sign-in service; not installed on ours. Whether
  the executor takes the lock's POST from a program (an empty jar, JSON, no Referer, no CSRF token) is being tried on
  the contract's side.
- That `default-invalidation-flow` ends only the jar's own login on our sign-in service (our blueprint carries an
  edited copy of it): not checked live. Section 25's statement that the passkey check leaves the Desk's sign-in as it
  was stays; the sign-in service's side is making it true for the phone-key rules (P173's session gate).
- That the page's own `default-invalidation-flow` GET ends the half login in that browser on our sign-in service
  (the same call the lock makes in its jar): not checked live.
- Whether our listener and Chromium's own QR search work at the same moment on a one-desk PC (`phone-qr` closes ours
  meanwhile); how strongly phones arrive across a room; which controllers take the extended scan commands; that
  Chromium reports the lock page's fragment change over the browser-level pipe; the card's place over authentik's
  page: not checked on a real PC.

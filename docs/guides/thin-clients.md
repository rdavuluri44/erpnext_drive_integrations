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
  drive (Windows: `install.cmd`; Linux: `linux/install-thinclient.sh`), or start the PC from the stick, hold Space
  (Shift on an old BIOS PC; P223), and choose "Install on this PC" (a blank disk, or unallocated space next to an EFI partition). The new PC shows a
  code; an administrator approves it. The installed PC's menu lists every system it has.
- **A new stick from a thin client** (P226): when the downloaded image is lost or a stick is needed in a hurry, an
  administrator starts any thin client's stick holding Space (Shift on an old BIOS PC), or chooses the office
  desktop's own menu line, and picks "Make a new stick". The screen shows the version and its image check, asks to
  plug in a USB stick of 8 GB or more, lists the disks with the reason any is refused, and writes the chosen stick
  after ERASE is typed. The new stick asks for its own approval code at its first start (SOP "Make a new stick").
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
  window is a hidden one (0x0, behind the Desk); the rule closes it too (checked in the test container).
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
  - **The stick's install mode:** "Install on this PC" and "Remove from this PC" in the stick's hidden menu (Space; Shift on BIOS PCs), never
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
      the private-network key, settings. So it starts "verified" and shows its own approval code, like a stick written
      from the image. Why not a copy of the disk: a used stick carries its identity, and a copy would be a second
      device with the same one (on a PC without TPM 2.0, it could join as the original).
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
    - **Read back:** the boot files, the BIOS loader, the system files and the image check are read again from the new
      stick before it is called ready.
    - **Noted for the support report:** each run adds a line to `make-stick.log` on this thin client's TC_DATA (time,
      version, the disk's model, size and serial, written or failed and why; the last 50 kept); the support report
      sends the last 10 at the next normal start.
    - **An office desktop** offers it too; it has no install bundle in its slot, so the new stick's TC_INSTALL stays
      empty until the new stick's first update (it starts, updates and works; Install and Remove need that update).
    - **The start code in the protective MBR** now rides in the boot set (`i386-pc/boot.img`, already set to load
      core.img from sector 34), so a thin client writes it from its own version; a set without it takes it from the
      stick the program runs from, and failing that the new stick starts UEFI PCs only (said on the screen).
  - **One screen for a PC that already has the thin client** (owner, 11 December 2026: "if i boot pc with this key and
    if that pc happens to have thinclient already, it can compare the two and give a choice if the use wants to upgrade
    or remove the installed image and bring the bootloader back to bootable state" and "when usb.key is run within
    windows or linux, it gives the same functionality"; before: the stick removed only setups made from a stick, the
    Linux installer refused a second run, and `install.cmd` upgraded without asking). Started from the stick, inside
    Windows or inside Linux: "Installed: X · This stick: Y", 1 Upgrade, 2 Remove, 3 Cancel. Upgrade writes the new
    system into the slot not in use, checks it, replaces the boot files and the menu, puts the boot entry first (makes
    it again if it was lost) and writes the trial last, so until then the PC starts the version it had; the vault stays,
    so no new approval. Remove asks for REMOVE typed and runs the uninstaller. A setup that stopped part-way can only be
    removed; the same version offers nothing to upgrade.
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
    default line are signed settings (`boot_menu.seconds`, 5, 1 to 30; `boot_menu.default`, `thinclient` or `other`),
    written into the desktop's boot state; while an update's trial is pending the thin client stays the default.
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
- **Every stick also starts old BIOS (MBR) PCs** (P221, owner, 11 December 2026: an old office PC with Windows 7 on an
  MBR disk, 8 GB and a Core 2 Duo did not start from the stick; "its decent enough to run our kiosk so i want to take
  advantage of it", and, offered network boot or a stick that also starts the BIOS way, "i like your idea"). GRUB's
  BIOS loader sits in the gap before the first partition (partition 7, `TC_BIOS`) and reads the same menu and boot
  state as the UEFI way, so there is still one stick image for every PC and updates, trials and the fall-back work
  the same. Such a PC runs from the stick (USB first in its BIOS setup); the stick is not installed onto an MBR disk.
  The Shift menu has one more line there, "This PC's own system", which starts the PC's own disk. Before: the stick
  started only UEFI PCs.
  **BIOS PCs start without Secure Boot:** the PC does not check the stick's start files, so someone with the stick in
  hand could change them unnoticed. On a PC without a TPM 2.0 (most BIOS PCs) the stick's saved state is bound to the
  PC's hardware IDs instead of a TPM seal, which is weaker. The owner accepted both for BIOS PCs (11 December 2026,
  "yes add all four, go"); a seal that records what started, on PCs with a TPM 2.0, is a later item. The support
  report says how each PC started (`start:`) and what holds its vault (`vault lock:`).
- **The system image is checked at every start, on UEFI and BIOS** (P221, owner, 11 December 2026: "can you chk
  signatures when our thinclients start regardless its on bios or efi"). Secure Boot checks only the boot loader and
  the kernel; nothing checked the start-up image or the system image at start. Now each slot keeps the signed list of
  files its update was checked against (`latest.json` and its signature; a new stick's first slot gets the release's
  own list), and before the system is used the start-up image checks the slot's system, kernel and start-up image
  against it with the update keys built into the image. A slot that does not match is not started: an update's trial
  gives way to the version before at once; a good slot gives way to the other slot when that one checks out; else
  the screen says so and the PC turns off (no shell). A slot without a list (a stick written before, or a slot an
  older system updated) starts "unverified", and its first good start fetches the published list and keeps it when
  it is for that very version and the slot's files match. The check costs a read of the system image (about 650 MB)
  at each start. **Its limit:** the checker is on the stick too; on a BIOS PC, someone who knows the system could
  replace both. It stops damage and casual changes, not a determined attacker with the stick in hand.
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
    good slot, `tc-z0-grub` GRUB while a PC moves (below), on a stick "Install on this PC" and "Remove from this PC",
    and on a stick and a desktop `tc-m0-makestick` "Make a new stick" (P226), never the default. The default is the first line whose name matches `tc-z*`.
  - **Trial and fall-back by systemd-boot's own count:** a trial's line is counted (`+2-0` in its name); each start
    spends one try, and a line with none left is never picked by default again, so a version that does not start
    twice falls back to the good slot without anyone at the PC, as GRUB's tries did. The good mark then writes the
    lines again from the new state. A boot-file trial whose line has no tries left is over (`boot_trial` cleared).
  - **Where the files are:** a stick keeps systemd-boot's files on TC_EFI, with each slot's kernel and start-up image
    copied to `EFI/thinclient/slots/<slot>/` (systemd-boot reads only its own partition). An office desktop keeps
    `\loader\loader.conf` on the PC's EFI partition and its lines and slots on TC_DATA, which is FAT32 with systemd-boot's
    XBOOTLDR partition type (Windows mounts it only for as long as the installer writes to it).
  - **The menu:** a stick's stays hidden and the thin client starts at once; **hold Space** while the stick starts to
    see it (before: Shift, which systemd-boot cannot see). Windows is listed by systemd-boot itself ("Windows Boot
    Manager") when it is on the same EFI partition, and on a desktop every other system's loader there gets a line.
    A system on another disk is not listed (systemd-boot starts only from its own disk; GRUB listed those too); the
    PC's own boot menu (F12 or similar) still reaches it.
  - **A stick or desktop on GRUB moves by an update:** when an update's boot files carry systemd-boot and the PC still
    starts GRUB, the good mark of the start from those boot files writes systemd-boot's menu first, keeps the GRUB in
    use as one more line (`tc-z0-grub`, from `EFI/thinclient/grub/`), makes the first start through systemd-boot a
    trial too, and only then puts systemd-boot in. When a start through systemd-boot reaches the good mark, GRUB's copy
    goes (`sdboot=on` in the boot state). When GRUB is what started instead, systemd-boot did not work on this PC: GRUB
    goes back in as shim's second stage, systemd-boot's files go, and it is not tried again there (`sdboot=failed`).
    Boot files that carry GRUB never replace a systemd-boot in use. A desktop set up inside Linux before P223 (TC_DATA
    in ext4, which systemd-boot cannot read) keeps GRUB (`sdboot=unsupported`). The Windows and Linux installers'
    upgrade moves a GRUB setup the same way.
  - **Its limit:** the trial covers systemd-boot's menu and the start of the kernel, not systemd-boot itself failing to
    run: a systemd-boot that shim refuses or that stops at once leaves the stick unable to start, as a bad shim would.
    The boot-file checks (Debian's key, SBAT, and on Secure Boot PCs the firmware's db and dbx) run before it goes in,
    and the move was tried in a virtual PC with Secure Boot and Microsoft's keys before release.
- **In-memory boot with Debian's live-boot**, not mkosi: the system stays compressed in memory (decision log,
  "Thin clients: the first image").

## 5. In the code

`integrations/thinclient/` (README: every setting with its default and range):

| File | What it does |
|:--|:--|
| `rootfs/usr/local/sbin/thinclient-make-stick` | "Make a new stick" (P226): the source check (`check_source`), the refusals (`refusal`), the layout (`write_stick`, `efi_files`, `fresh_state`, `start_code`), the read-back and `make-stick.log` (`note`); started by `thinclient-install` for `tc_mode=makestick`; tests `tests/test_thinclient_make_stick.py` |
| `rootfs/usr/local/lib/thinclient/tcsdboot.py`, `thinclient-stick` (`sd_*`) | systemd-boot on UEFI PCs (P223): its lines from the boot state, boot counting, the move from GRUB with GRUB kept until systemd-boot has started the PC (`sd_move`, `sd_good`), `tc_loader=` on every kernel line (`sdboot`, `grub-efi`, `grub-pc`) |
| `thinclient.py` | Checks the profile (defaults in `DEFAULTS`, ranges in `check_profile`) and renders the files below |
| `build_stick.sh` (P221 part), `templates/stick-grub.cfg` | Partition 7 `TC_BIOS` and GRUB's BIOS loader (core.img in the gap, the start code in the protective MBR, written by hand: no loop device); GRUB's BIOS modules in `EFI/debian/i386-pc`; `--signed-list` puts the release's signed list into slot A; `--pmbr-active` for a BIOS that wants an active entry; the BIOS-only menu line for the PC's own disk |
| `rootfs/usr/local/lib/thinclient/tc-verify-slot`, `rootfs/usr/lib/live/boot/0031-thinclient-verify`, `rootfs/etc/initramfs-tools/hooks/thinclient-verify` | The image check at every start (P221): results `verified`, `unverified` (no list; exit 10, or no key; 11) and `refused` (signature 2, a file 3, the version 4); written to `/run/thinclient-verify` and the console |
| `build.sh`, `customize.sh`, `build_in_container.sh` | The build: mmdebstrap from a pinned Debian snapshot, our files, kiosk user, masks, initramfs, squashfs |
| `rootfs/etc/systemd/system/thinclient-kiosk.service` | sway (P219, in place of cage) and the browser for the user `kiosk`, restarted when it ends |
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
| `rootfs/usr/share/thinclient/consent-extension/`, `thinclient-consent-host` | The prompt and banner over the page, the return to the Desk from a refused page and the Ctrl+N rule (our extension, loaded from the image; no other can arrive), and its native-messaging link to the gate |
| `rootfs/usr/local/lib/thinclient/tcsettings.py`, `rootfs/usr/local/sbin/thinclient-settings` (+ two services) | The signed settings file: checks, signature (gpgv), last good copy, serial, what each setting becomes on the PC |
| `sign_settings.py` | Makes and signs the settings file from the profile |
| `rootfs/usr/local/sbin/thinclient-stick` (+ `thinclient-stick-update`, `thinclient-stick-good`, `thinclient-stick-install`, `thinclient-stick-boot` timers), `templates/stick-loader.cfg`, `templates/desktop-loader.cfg` | The update for sticks and, since 10 December 2026, desktops: fetch the signed list, write the idle slot (a stick's partition, a desktop's `\live` or `\live-b` folder), trial, mark good; `install`: TC_INSTALL from the good slot, partition 6 added to an older stick (P218); `menu`: the desktop menu's wait and default line into its `grubenv` (P218) |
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
disk" or "the thin client is already on this disk"; "is no longer blank: not touched"; "The thin client was not found on this
PC". For a PC that already has it: "This PC uses BitLocker: nothing is changed from the stick" (use `install.cmd` in
Windows); "Its TC_DATA partition was not found" (remove it inside its own system); "Nothing to upgrade" (the same
version); "A setup that stopped part-way is not upgraded: choose Remove". The Linux script's own refusals follow ("--from-stick needs
--disk", "is the stick this runs from", "already has a partition labelled TC_DATA", "--upgrade: no thin client set up on
this PC", "A setup that stopped part-way is not upgraded", "does not start at the recorded sector: not touched", "The
partition at the recorded place is '...', not TC_DATA", "TC_DATA has no room for a second version" (remove it and set
it up again: a new setup gets 4096 MB), "The copy of ... on TC_DATA does not match the bundle" (the PC still starts
the version it had)).

**Refusals the Windows installer gives** (each changes nothing): "A setup on this PC stopped part-way" (run the
uninstall, then the install); "The record does not say where TC_DATA is" (a record from before partition offsets: same);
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

- SOP: [thin-client image](../sop/thin-client-image.md) (build, try, roll out, roll back, a PC that will not start).
- Guides: [Sign-in](sign-in.md) (passkeys), [The Desk](desk-portal.md).
- Work items: P166 (thin clients), P167 (the phone system's server), P48 (branch routers), P195 (office desktops),
  P218 (the stick as the one download and installer), P226 (a new stick from a thin client).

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
- **Daily use:** anyone signed in on a thin client presses "Web" on the Desk bar. The screen switches to the Web
  workspace: the Web window opens on the tiles page (or the site the Desk asked for), with a bar on top that has
  "← Desk" and "Close". "← Desk" switches back and leaves the Web window as it is; "Web" on the Desk bar switches to it
  again. A file from Drive ("Use in the web
  browser") lands in the Web app's folder, where the site's upload dialog finds it; a download from a site is saved to
  the person's Drive (Personal, Downloads) by the Desk.
- **Ending:** "Close" stops the Web browser; the session is wiped once every download is saved. Signing out of the Desk
  asks about unsaved downloads, then wipes. No input in the Web window for `web.idle_minutes`: the Desk gets
  `web.save_seconds` to save, then everything is wiped. A browser restart without the sign-out button deletes unsaved
  downloads at the next start.

**Logic** (each line says who decided it and when; "design" means the P219 design, not an owner decision)

- Who: every user of a thin client (owner, 10 December 2026; a role setting may come later, not in P219).
- Off by default: no sites in the signed settings means no "Web" button, and the kiosk is exactly as before: the Desk
  alone, no bar (design). An image built before P219 (cage) has no Web app either.
- The compositor is sway, in place of cage (owner, 11 December 2026; labwc was the alternative). cage shows one window
  only, so it could not show the Desk and the Web app side by side.
- The Web browser never carries the Desk's session: its sites can never be the Desk's own domains, its allowed hosts
  or the sign-in hosts (refused by the settings check), and it runs as its own user with its own policy and profile
  (design).
- It reaches the internet only: name lookups through the local resolver and `web.ports`; never this machine, the
  office networks or the private network (its firewall rule; the sandbox's address filter is a second layer) (design).
- Thin clients never reach SMB shares or the office network: files reach them through Drive, where people already have
  their department's space (owner, 11 December 2026).
- One window, never a tab; a site may open one second window, only to an allowed address (payment pages); it shows on
  the Web workspace beside the first, and closing it goes back to the first (owner, 10 December 2026). A page cannot go
  full screen, so the bar stays reachable (design).
- Any other new window or tab is closed at once: one that no page opened (Ctrl+N, Ctrl+Shift+N, Ctrl+T), from whichever
  window is in front, the site's second window included; only the windows a site opens itself stay, within the rule
  above (owner, 11 December 2026: "block it"). An address the Desk asks for from outside loads in the first window.
- Our own extensions (the Web browser's window rules, the kiosk's consent prompt and the Desk's token) load from the
  image's folders; no extension comes from outside the image (`BlockExternalExtensions`), and the Web Store and the
  extensions page are behind the URL filter. There is no "block every extension" entry, because Chromium then refuses
  our own extensions too (owner, 11 December 2026; with P194's pull request #325).
- PDFs are downloaded (and saved to Drive), not opened (owner, 10 December 2026; `web.pdf_download`).
- Saved downloads stay in the folder until Close or the wipe, so a site can take a file back (owner, 10 December 2026).
- Unsaved downloads are deleted at the next start after a browser restart without the sign-out button (owner,
  10 December 2026).
- Idle: no key or mouse in the Web window for `web.idle_minutes` (15) ends the Web session after the Desk has saved
  the downloads (owner, 10 December 2026). The time counts from the last input.
- No extra keyboard shortcut: the bar's "← Desk" and the Desk bar's "Web" switch (owner, 10 December 2026). sway has no
  key bindings at all: no key switches workspaces, reloads sway, ends it or switches to another console (design).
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
| `rootfs/usr/local/sbin/thinclient-web-ctl` (+ `thinclient-web-ctl.service`, root) | The session in memory, the handover folder (no links followed, never overwritten, 100 MB per file), the firewall rule, starting and stopping the Web browser, Close, idle, the wipe at every kiosk start, the token |
| `rootfs/usr/local/sbin/thinclient-web-helper` (+ `thinclient-web-helper.service`, user kiosk) | The Desk's calls on 127.0.0.1:8768: Host, Origin, the caller's user, the token |
| `rootfs/usr/local/lib/thinclient/tcweb.py` | File names, the nftables rule, the caller lookup in `/proc/net/tcp`, the control socket |
| `rootfs/usr/local/lib/thinclient/tcwindow.py` | The window interface (`show_desk`, `show_web`, `web_running`, `web_focused`, `sandbox_socket`, `watch`): sway over its IPC socket; every new window placed by the user its program runs as (the Web user's on the Web workspace and never full screen, the kiosk's on the Desk, anything else closed); cage (older images): not available |
| `rootfs/usr/local/lib/thinclient/tcwayland.py` | The Web browser's own Wayland socket, registered with sway's security context (`wp_security_context_manager_v1`), accepting only while the session lives |
| `rootfs/usr/share/thinclient/sway/config`, `thinclient-kiosk.service` | sway: no key bindings, no console switch (`srvrkeys:none`), no Xwayland, no sway messages; the Desk's workspace first; the Web bar invisible until the Web workspace; swayidle's hooks |
| `rootfs/usr/local/sbin/thinclient-web-bar` | The bar's "← Desk" and "Close" (swaybar's click events) |
| `rootfs/usr/local/sbin/thinclient-vnc-gate` | A support request brings the Desk to the front first, so the consent prompt is seen |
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

**What needs testing on the test VM (the virtual PC; not covered by the unit tests):** sway under the kiosk unit
(logind seat, `XDG_RUNTIME_DIR`, the IPC socket at `/run/thinclient-sway/ipc.sock`), and with
`boot.software_render` in the virtual PC; Ctrl+Alt+F1 to F12 doing nothing; switching with the buttons; the bar
hidden on the Desk and shown on the Web workspace; the Web window placed and kept out of full screen; the
security-context socket (in the Web browser no screenshot, no fake input; the support screen's wayvnc still works);
a second window beside the first; swayidle's hooks; a support request while on the Web workspace; that systemd builds the sandbox as written (bind mounts into `/home/tcweb`, the hidden
paths, `DeviceAllow`, `IPAddressDeny` with the nftables rule); the firewall in practice (`sudo -u tcweb curl` to this
machine, the office network, the private network, and public HTTPS); Chromium 156's behaviour (its own policy folder
only, `--app` without a title bar, `--class` as the window name, `LoopbackNetworkBlockedForUrls` with `*`, blob and
data downloads under the block list, the file dialog showing only `Files`, the extension's window rules,
`nsenter` handing a site to the running browser); downloads saved while the Desk window is hidden (timer throttling);
memory on a 4 GB PC for `web.memory_max_mb`; the sites themselves with real logins (owner's go). On real thin
clients: sway's renderer on their graphics (the virtual PC uses the processor), and two screens.

Tests: `tests/test_thinclient_web.py`, `tests/test_thinclient_sway.py`.


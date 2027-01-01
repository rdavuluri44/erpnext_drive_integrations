# Thin-client test harness (P303)

The harness builds the thin client ONCE, with the release profile's public update keys (build once, guide section 17),
starts a test stick made from those same files on throwaway virtual PCs (UEFI with Secure Boot and a TPM, or an old
BIOS PC) and records what it saw. It sizes the tests to the change: a tier table says, from the files a change touches,
whether unit tests are enough, a 10-minute quick check, or the full round.

Development of this harness is assisted by AI agents (Claude Code); the people who run it remain responsible for it.

It runs on the build machine, as root, with Docker and `/dev/kvm`. The only private key it uses is the throwaway test
key's (it signs the test stick's list). On a build machine without the production keys, the release profile carries a
throwaway stand-in for the production update key, never the real one. Disks are throwaway; the release files are only
read.

## Files

| File | What it is |
|---|---|
| `tc-round.sh` | The entry: `image`, `build`, `addon`, `quick`, `full`, `run`, `results`, `list`, `clean`, `install-timer` |
| `tccases.py` | The cases and their runner (places, resource check, results) |
| `tcoff_run.sh`, `tcoff_try.py`, `tcoff_pc.py` | The last copy without a connection (P198), live: one virtual PC from a built version's test stick with the branch's changed files laid over it (a gate compares their SHA-256 with the branch head first), the Desk stand-in with the real Desk's sign-out, the network cut and back, a slow line (nftables), Get help, the 500 sign-out and its kiosk restart, a failed first load and a start without a network. Run as root with both locks held; `TCOFF_DIR`, `TCOFF_TESTING`, `TCOFF_IMAGE` and `TCOFF_CONFIG` say where |
| `tcbrowser.py`, `tcbrowser_pc.py` | The browser case (the Web app's window, "Browser"): the case on the build machine, and its helper copied into the started PC (the stand-in sites and Desk, DevTools, the sites' key recording) |
| `tcfreeze.py`, `tcfreeze_pc.py` | The freeze look (28 December 2026), run by name only (`run VERSION_DIR freeze`): one PC driven step by step from command files dropped into the run's `freeze/cmd` folder (shell, helper, keys, clicks, screenshots, `work`: the Desk's own address loaded, checked, before a case), read in name order, for up to `TC_FREEZE_MINUTES`, on one monitor or two (`TC_FREEZE_HEADS=2`; `series`: quick pictures of every monitor every few tenths of a second while a command runs, with Personal's red End counted in each corner); the helper adds a stand-in for Personal's ERP calls, a heavy page, sway and process state, thread wait channels and a page/browser answer probe |
| `tcend_try.py`, `tcend_pc.py`, `tcend_layer.py` | A try, not a round case (items 177-177c, step 1): one virtual PC kept on between commands, a personal browser as `thinclient-profile-ctl` starts it (no ERP, no filter), and a prototype of the red "End" as our own layer-shell surface, to see where it can live in the tab row. Since 28 December 2026 also the dialog cases: `record` (sway's events and tree), `install` (the branch's files over the image's, in that start only), `lockon` (the lock screen without a company sign-in; no unlock), `render` (our Desk page from the ERP's template with neutral values, served as the stand-in Desk with an app whose page has a file input), `state` (every window with its workspace, stack and marks, for the verdicts) |
| `tcdialog_cases.py` | The dialog cases with a verdict each (29 December 2026, gate line 19 of the review): in the PC that `tcend_try.py` started, every case prints `CASE <name>: PASS`, `FAIL` or `NOT RUN` with its number of checks and its evidence, read from sway's tree, and the run ends with a table (also `cases.json` in the work folder). A failed precondition (`need`: the state, the top row, the scale read back, the side in front after a switch, the chooser or popups opened, Guest started) or a broken case is NOT RUN, never FAIL; no check made is NOT RUN. A check that failed before a precondition broke keeps the case FAIL with both reasons. Run once with `--old` on the image's own code first: there a case counts as `FAULT SEEN` only with its expected reason (`OLD_FAULT`, written before the run); then after `tcend_pc.py install`. A case whose fault the old code does not show is proved by `broken CASE` (`BROKEN`): one piece of the copy pushed into the PC changed in place (`tcend_pc.py patch`, the old text exactly once; never in the branch) or one precondition taken away, FAULT SEEN with its reason, then put back (always, also when the case broke) with its checksum compared (a difference stops the whole run), and PASS; the window service must be running before and after each such run (a dead one is NOT RUN), and the results go to `cases-broken.json`. The display scale is set as the product sets it (`tcb.py setup N SCALE`: `--force-device-scale-factor` in the browsers' flags), sway's own scale stays 1, and the Desk page's `devicePixelRatio` is read back. After every show of the Web app the test firewall rule for the Browser goes back in (`tcb.py rules`, as in `tcbrowser.py`), and a site page that failed before it is loaded again. The lock case's unlock is the stand-in (`unlockstub`): the real unlock stays untried. Harness setup in `prepare`, in the started PC's memory only: the stand-in's throwaway certificate is made inside the PC (`tcend_try.py`'s push does not carry one), and the PC's default TCP receive buffer is raised to 1 MB (`net.ipv4.tcp_rmem` 4096 1048576 6291456) because a big answer over 127.0.0.1 stopped part way with the default 128 KB (the stand-in Desk page stayed "loading"); nothing else of the PC's network changes (no MTU, offloading or traffic control). `prepare` fails when the stand-in Desk does not answer with its whole page, and each case needs the Desk page complete. The switch between the Desk and the Web app is made as the Desk makes it on Ctrl+` (thinclient-web-ctl's `desk` and `show`): since "over-1228" Ctrl+` itself is only told to the Desk page, and the stand-in Desk has no Web app to switch to; the key is the browser case's (`tcbrowser.py`, ctrl-backquote), not these cases'. The case `zoomed` zooms the Desk (Ctrl plus twice) at display scale 1.25 with the Web app not started: the Desk's report without a show (`POST /web/top`) must be taken, must not start or show the Web app, and a chooser opened then stands below the zoomed row. Harness: while the ERP's Desk page has no `/web/top` of its own, `tcend_try.py render` puts a stand-in script into the rendered page that sends it as the Desk is to (`STAND_IN_TOP`: once the row is drawn and on every change, at most once a second); a page that has its own is left as it is. With the Desk's own /web/top (`render TEMPLATE browser recorder`): the page is rendered with its Browser part (`DESK_WEB_APP`; without it the Desk's report code never runs), a recorder at the top of the page keeps each /web/top fetch and its answer (`RECORD_TOP`, it changes nothing the page does), and the case needs a 200 for the zoomed row's height from the page itself; the case also sends one report of its own before the zoom and notes the answer The cases open the Desk at its start address with the thin-client marker (`?thinclient=1`, as `tcsettings.desk_start_url` gives it) and stop as NOT RUN when the Desk does not keep it: without it, after a kiosk start with a wiped profile, the Desk's thin-client code (its `/web/top` report among it) does not run. The recorder also keeps the page's script errors of its load (`tcErrors`). |
| `tcpc.py` | One virtual PC: QEMU in the tools container, the test add-on laid on before every power-on, its monitor, console, test shell, screenshots |
| `tclib.py` | The pure parts: settings, results lines, locks, firmware variables, GRUB environment, console waits, screen reading |
| `tcdisk.sh` | Throwaway disks (blank, stand-in Windows, old BIOS Windows, office desktop with GRUB, installed thin client, old stick) |
| `tiers.json`, `tiers.py` | The tier table and the tool that reads it |
| `tc-nightly.sh`, `systemd/` | The nightly full round and its service and timer (installed, not enabled) |
| `qemu-image.Dockerfile` | The virtual-PC tools image (QEMU, OVMF, swtpm, tesseract, disk tools, virt-fw-vars, Debian's signed GRUB) |
| `thinclient-testing.env.example` | The settings, with neutral placeholders |
| `tc-delete-check` | Run before deleting any folder on the build machine: what still depends on it (read-only) |
| `sound/` | The shared sound's cases in one virtual PC kept on (see "The shared sound's cases") |
| `bt/` | A site's passkey prompt and the PC's Bluetooth in one virtual PC kept on (see "The passkey prompt and Bluetooth") |
| `windows-case.sh`, `winvm/` | The Windows 11 PC with BitLocker: the harness's command and the tools that make and drive the PC (see "The Windows test PC") |

Unit tests: `tests/test_thinclient_testing.py` (`python3 -m unittest tests.test_thinclient_testing`; the lock and case
tests need Linux).

## Setting it up

1. Copy `thinclient-testing.env.example` to `/etc/thinclient-testing.env` (root, mode 600) and fill it in. Every
   machine-specific value lives there: the work folder, the git clone used for builds, the release profile (`TC_PROFILE`:
   the production public update keys, or a throwaway stand-in for them; no software renderer), the throwaway
   test key's GnuPG folder and name, the older versions for the update cases, the private desk script, the commands for
   the multi-desk PC and the Windows PC. The real values belong in the private operations records, not here. Another
   file can be given with `--config FILE` (first argument).
2. `sudo ./tc-round.sh image` builds the tools image from the pinned Debian image and snapshot and prints the
   `TC_QEMU_IMAGE=` line to put in the settings.
3. Optional: `sudo ./tc-round.sh install-timer` copies the nightly service and timer. It does **not** enable the timer:
   when it runs is the owner's decision. Once agreed: `systemctl enable --now thinclient-testing-nightly.timer` (and the
   time in the timer file set to the agreed one).

## Running it

    sudo ./tc-round.sh build REF [--fresh-base]          # build once from a commit or branch: prints both folders
    sudo ./tc-round.sh quick VERSION_DIR [--base REF --head REF] [--runners N]
    sudo ./tc-round.sh full VERSION_DIR [--skip windows,hpc] [--runners N]
    sudo ./tc-round.sh run VERSION_DIR [--runners N] menu-stick-blank journal   # single cases or groups
    sudo ./tc-round.sh results VERSION
    ./tc-round.sh list                                    # every case, by group
    sudo ./tc-round.sh addon status|remove|apply DISK [ADDON]   # the test add-on on a raw stick or disk image

`build` always goes through the repository's own build (`build_in_container.sh`, with `--cache` when the source has
it), so the start-up image is made again every time; there is no "lay changed files over an older image" mode any more.
It builds **once**, with `TC_PROFILE`, then:

1. the install bundle and the boot set (`--bundle-only` when the source has it): the six release files
   (`vmlinuz`, `initrd.img`, `filesystem.squashfs`, `filesystem.squashfs.chunks`, `install.tar`, `boot.tar`) in
   `TC_OUT/VERSION` are final;
2. their SHA-256 as the tested set (`TC_WORK/tested-VERSION.sha256`, `release_scan.py sums`) and the cleanliness scan
   (`release_scan.py scan` against `TC_PROFILE`'s keys): a finding stops the build (result line `build-scan FAIL`);
3. the **test folder** `TC_WORK/test/VERSION`: the four system files linked, `install.tar`, `boot.tar` and the build
   records copied; a list signed with the throwaway test key; the test stick (`--no-xz` when the source has it); the
   test add-on (`tc-test-addon.img`, from the test key's public part) built and laid on the stick
   (`test_addon.py apply`); `release-dir` and `tested.sha256` beside it;
4. the release folder compared with the tested set again (`release_scan.py compare`): nothing wrote into it.

`quick`, `full` and `run` take the **test folder**. At the end of every run the release folder is compared with the
tested set once more (result line `release-unchanged`). A version folder without `tc-test-addon.img` (built before
build once) is used as it is: nothing is laid on.

### The quick check (about 10 minutes, two virtual PCs at a time)

| Case | What it shows |
|---|---|
| `q1-stick-start` | The stick on a blank UEFI PC: the console says "verified VERSION" and "TEST start: test add-on loaded", the first-start page starts, no menu; the screen shows the first-start page |
| `q2-menu-uefi` | The start-up menu on UEFI: the stick's start screen ("Press Space for the start menu", P313), Space, then our menu with the agreed lines |
| `q3-nokey-disk` | The installed thin client started from its disk with no key: no menu, a normal start |
| Q4 | The cases the tier table adds for the files touched (`--base`/`--head`), e.g. the menu cases, the journal, the Windows PC |

### The full round

All cases: the menu on UEFI and BIOS (`menu`), no key (`nokey-*`), "Make a new stick" with an old stick plugged in
(`early`), the kept journal (`journal`), an update from a stick (`update`: an older TEST version that has the staged unit,
`TC_OLD_P296_VERSION_DIR`, installed and started once so the menu offers the Update line), a reset from a stick on the
same older install (`reset-old`: RESET typed, then the PC from its own disk removes the company and the reset mark), the
5-second screen next to Windows (`bootscreen-windows`: "Thin client", "Windows", "Reset this thin client" and "Make a
new stick" shown, from the first start after the install; no key and Enter start the thin client without the start
menu, Down and Enter start no thin client), no placeholder TLS key in the running system
(`no-snakeoil`), the USB block (`usb-block`, P309: with a second USB stick plugged in, the running system sees one USB
disk, its own, and the report lists the other as blocked mass storage), installing next to Windows (`installfull`),
the BIOS install title, erase and its heading, the second ERASE answered wrongly, the installer's texts, the office
desktop through GRUB (`grub`), the own-device step (`owndev`), the release state (`addon-off`: the same test
stick with the add-on taken off must refuse the test-signed list, start nothing and open no test shell), one desk next
to Windows (`desk-windows`: a UEFI PC with 8 GB (`TC_DESKWIN_MEMORY_MB`), 4 processors and graphics with two outputs;
install next to stand-in Windows, then start the installed thin client from its own disk through systemd-boot with
TC_DATA as XBOOTLDR; result lines for the start and that `thinclient-host` runs one desk there, native with "next to
Windows: one desk", since desks next to Windows were removed on 23 December 2026), the desk cases, the multi-desk PC (8 GB) and the Windows 11 PC with BitLocker. The desk cases (`TC_DESKCASE`, the
private case script run in a chroot of the image) and the Windows PC (`TC_WINDOWS_CMD`) run from the settings; without
them they FAIL, naming the setting (see "No silent skips"). The multi-desk PC (`hpc`) runs `TC_HPC_CMD` when it is given;
without it, the built-in full-size PC: only the thin client, UEFI, 8 GB (`TC_DESKWIN_MEMORY_MB`), 4 processors, two
outputs, started from its own disk with this version installed, with a start line, the host-or-native line, the desks-up
line and the spare-screen line. An 8 GB PC is a host with desk 1 only (owner, 21 December 2026: "if 8gb, one desk and
one buildvm with the desk priority rule, if 16gb, second desk is available"; `host.second_desk_memory_gb`, 16 by
default): the case reads the desks the host starts from its mode file (`"desks"`) and waits for those only, so `hpc
desks up` passes with "desk 1 running; desk 2 held back by memory" when desk 1 runs and `thinclient-desk@2` stays
inactive (desks three virtual-PC levels deep are "not run" here and checked on a real PC; a missing mode line is
"needs a look"). `hpc spare screen` reads a screenshot of the second output, which has no desk: it must show "A second
desk needs 16 GB of memory in this PC. Ask IT." (owner, 22 December 2026; the host screen's `spare` bar, text from
`tchost.py`). When it does not, the line says what was read and what the PC has for it: the bar's outputs in the host
screen's configuration, whether its text command runs, the outputs sway drives and the host screen's unit.

The nightly runner (`tc-nightly.sh`) builds `TC_NIGHTLY_REF` with a fresh base and runs the full round on it.

### The browser case (owner, 28 December 2026)

`browser` (in the full round; the tier table adds it to the quick check when the Browser's files change): one UEFI PC
with 3 GB started from the stick, about 7 minutes. The round has no Desk and no outside sites, so the case brings a
stand-in for both, in the started PC's memory only (`tcbrowser_pc.py`, copied in over the test shell): an HTTPS server on
127.0.0.1 with a throwaway certificate made for the run (`openssl` on the build machine), eight sites and a Desk
address written through the image's own `tcsettings`, and Chromium's DevTools port in both browsers (the Browser 9222,
the kiosk 9223; DevTools allowed and the Browser's unit allowed 127.0.0.1 for this start only, an nftables rule marked
`tc-test`). The sites' pages record every key and click; a key typed into a site first proves the recording, or every
"the site got no key" is "needs a look". The stand-in Desk greets the thin client with `keys-1228` and `over-1228` in
its `can`, records the words posted to it, opens a stand-in popup window when the case asks (`tcOver`), and hides the
Browser on `home` as the Desk does. Keys go in through QMP (pressed and let go one by one, so Ctrl can be held).

| Line | What it checks (time) |
|---|---|
| `browser setup` | the stand-in is up (~150 s with the start) |
| `browser name` | no heading above the tiles; "Web" read nowhere in the strip (~10 s) |
| `browser buttons` | Back, Forward, Reload in the active tab with these exact titles; greyed out with nowhere to go; Back and Forward work; "Reload" right after a click (~40 s) |
| `browser narrow` | eight tabs: only the active one shows the three; every tab keeps its x (~30 s) |
| `browser ctrl-tab` | the Browser's own tabs popup: a quick press opens the tab used before; held, the popup shows the administrator's names, Down and Enter open the marked tab, Esc changes nothing, letting go opens the marked one; the site gets no key (~45 s) |
| `browser ctrl-backquote` | Ctrl+` in a site: the site gets no key; the Desk hears `app-next`, then one `ctrl-up`; the Browser stays on the screen (~10 s) |
| `browser alt-space` | Alt+Space in a site: the Desk hears `commands`, the site gets no key, the Browser stays (~10 s) |
| `browser alt-home` | Alt+Home in a site: the Desk hears `home`, the site gets no key, the thin client does not hide the Browser itself; after the Desk's `POST /web/hide` it is hidden (~15 s) |
| `browser over` | a Desk popup over the Browser (`over-1228`, thin-clients guide section 7): the ask is answered ok; the popup's window opens although `window.open` comes after the answer and not from a key press (`PopupsAllowedForUrls`); it floats at its box with the keyboard; the Browser keeps its place (sway's tree); a key goes to the popup, none to the site (~15 s) |
| `browser over click-outside` | a click on the website closes the popup's window and reaches no site (~5 s) |
| `browser over end` | the Desk closes its popup window: gone, the website has the keyboard again (~10 s) |
| `browser ctrl-up` | in the Desk window: with Ctrl+` held the arrows come to the Desk as words, one `ctrl-up` when Ctrl is let go; once after Ctrl+Tab too (~10 s) |
| `browser app-keys APP` | the apps' own keys (29 December 2026; their texts wait for the owner's yes): Mail (C, R, A, Delete, /, Ctrl+Enter), Chat (Ctrl+K, Alt+Up, Alt+Down, Ctrl+Shift+U, Up, Ctrl+D, M) and Drive (Ctrl+A, Ctrl+C, Ctrl+X, Ctrl+V, Space), pressed with the keyboard in another site's frame in the Desk window: each reaches the page with its modifiers and no kiosk script takes it or stops its default (~40 s) |
| `browser app-keys typing` | in a text field of the Desk window: the letters C, R, A, / and Delete go into the field, and Ctrl+C, Ctrl+X and Ctrl+V copy, cut and paste its selected text; nothing of the kiosk takes them (~15 s) |
| `browser app-keys browser` | F5 and Ctrl+R in the Browser reload the page; in the Desk window they do nothing, by design (`no-reload.js`) (~20 s) |
| `browser crash WINDOW HOW` | the keys after a crashed renderer (29 December 2026, a finding of the Windows client: no key worked there until a click): a site in the Browser, or another site's frame in the Desk window, crashes while it has the keyboard (DevTools `Page.crash`); then Ctrl+` and one more key (the Browser: Alt+Home; the Desk: Alt+Space) with no click (`no-click`) and after a click (`click`); the Desk must hear them. A report: nothing is fixed by it (~60 s) |
| `browser image` | before any case: the build ID as the running PC has it (`/run/live/medium/version`, and `build-info.json` there when present) and the harness's commit; no case runs when the PC cannot name it. The cases try that image's own extension unless a `gate` line says another was laid on |
| `browser desk-tabs WHERE` | P369: the Desk names `tab-keys-1228`; Ctrl+Tab / Ctrl+Shift+Tab with the keyboard in the Desk page, another site's frame, a sandboxed text frame (a mail's text) or a sandboxed frame of the Desk's address: the Desk hears `tab-next` / `tab-previous` once per press (quick and held), the words and one `ctrl-up` after; no page gets the key. `LOOK` on an image from before P369. "another site's frame" in the Desk window is an app's host on a site of its own (`www.tcapp.example`, in the round's `allowed_hosts` with the Desk's parent domain), as Chat, Mail or the ERP are: the Web window's sites are blocked in the kiosk (round of 29 December 2026, "Your organization doesn't allow you to view this site"). On another site than the Desk, the frame has a renderer of its own, which the crash case crashes alone. `desk-real` says the page's script and console errors while it loads when its Home tabs do not come (~60 s) |
| `browser desk-tabs old-desk` | a Desk page without `tab-keys-1228`: Ctrl+Tab reaches the page as before (~10 s) |
| `browser desk-real CASE` | only when our real Desk page was rendered beside the harness (`desk-real.html`, `tcend_try.py render`): the kiosk opens it in place of the stand-in; on its Home tabs a quick Ctrl+Tab switches and a second one switches back, with no popup left open (`quick`); Ctrl+Tab pressed in the Desk and let go in the Browser: the popup is gone about 5 s later (`away`); with a Desk dialog open Ctrl+Tab does nothing (`dialog`). `LOOK` without the rendered page (~60 s) |
| `browser mark` | the name over the Browser as picture B: no mail address, strength 1, the tile's size from the agreed numbers (~5 s) |
| `browser key WINDOW KEY` | the Desk window and the Browser: Ctrl+F shows the find bar and Esc closes it; Ctrl+plus, Ctrl+0, Ctrl+minus zoom; Ctrl+P: nothing in the Browser, the print preview or a print job in the Desk window, as the policies say (~100 s for all ten) |

The stand-in Desk page cannot play the Desk's own half (its popups, its "Browser" button, its switching): those lines
check the thin client's side and say "needs the Desk page". The constants marked ADJUST at the top of `tcbrowser.py`
are written against the agreed behaviour and change when the branches that build it name things differently.

### The shared sound's cases (29 December 2026)

`sound/sound-run.sh` runs the shared sound's cases (`docs/guides/thin-clients.md`, "The shared sound") in one virtual PC
kept on, with an emulated sound card (`tcpc.PC.sound`): it waits for a queue file if given, takes the build lock and
then the virtual-PC lock, holds them for at most 40 minutes, and takes the PC down at the end. It lays this checkout's
sound files on in the PC's memory and stops unless their SHA-256 read inside the PC equals the checkout's (the gate).
The stand-in Desk gets its throwaway certificate inside the PC, must answer before any case, and the start page's Work
pick opens it. Cases: `sound` (1 to 3 and the bare-device variant), `unticked` (4: a video with sound on an unticked
site, with and without another site ticked), `desks` (5: ALSA's default as desk 1's and desk 2's QEMU users; the desks
themselves need a third level of virtualisation and are checked on a real PC) and `clear` (6: a microphone key left
behind, and the kiosk's start that removes it). It drives the PC with `tcend_try.py`, `tcend_pc.py` and
`tcbrowser_pc.py` of the dialogs branch (`--tools`, a testing folder that has them) until that branch joins; inside the
PC `sound/sndpc.sh` and `sound/tcsnd_pc.py` do the steps. Nothing sent through the test shell has an exclamation mark
(an interactive bash with history expansion).

### The passkey prompt and Bluetooth (29 December 2026)

`bt/bt-run.sh` answers a review question (P415): what a site's passkey prompt offers and says when the PC has no
Bluetooth adapter, a virtual one, or one switched off. One virtual PC kept on, started from a built version's test
stick; nothing of the product is laid on. It waits until no other run holds or waits on the build lock or the
virtual-PC lock and no queued run (`--queue`) is alive, then takes both, holds them for at most 40 minutes and takes the
PC down at the end. The gate compares `bt/btpc.sh` read inside the PC with the checkout and the virtual controller with
Debian's `btvirt` (bluez-test-tools of the image's BlueZ version, `--btvirt`, kept on the build machine, not in the
repository), and lists whether the image's Bluetooth and passkey files equal the checkout's. In each state (no adapter;
the kernel's `hci_vhci` with `btvirt`; powered off by BlueZ; its radio switch blocked; powered off with the kiosk started
again) the stand-in Desk and a stand-in site ask `PublicKeyCredential.getClientCapabilities()`, then make a passkey and
use one; each prompt is photographed and read (`shots/bt-STATE-WINDOW-make.png` and its `.txt`), with BlueZ's state
while it is up, and the page cancels its own request. At set points `bt/btpc.sh check` reads the adapter's
Pairable, Discoverable and Connectable and its paired devices (the points and FAIL rules are in the scripts' headers;
`--part checks` runs only these readings). Since 1 January 2027 (the image's `PairableTimeout = 1`), once the adapter
is up `bt/btpc.sh pairtimeout` turns Pairable on over D-Bus and fails unless it reads off again within 3 seconds, and
after BlueZ is started again while pairing is on (`bt/btpc.sh restartpairing`; in case r with a prompt open, in
`--part checks` without one, and there also killed as in a crash, `bt/btpc.sh killpairing`) the image's pairing-off
step must have run and ended ("inactive") and Pairable must read off (`check restart`); the control watches BlueZ's
signals too, as Pairable is on for under 2 seconds. `bt/btpc.sh relift` checks that Bluetooth switched off during use
comes back by itself (the radio switch blocked: lifted by the image within 5 seconds; blocked again at once: left
blocked and said in the journal); the blocked state's cases hold the block by masking that step for the boot. Two desks sharing one adapter cannot run here (a desk is a third
level of virtualisation). It drives the PC with `tcend_try.py`, `tcend_pc.py` and `tcbrowser_pc.py` of the dialogs
branch (`--tools`), as the sound run.

### The round keeps its promise (P306)

The full round's promise is about 50 minutes (`TC_TARGET_MIN`). On 20 December 2026 it took 2 h 7 min: it ran one
virtual PC at a time, waited half an hour for the disk, four cases spent most of their time waiting for deadlines,
and three groups were "not run" for want of a setting and looked like passes in the totals. Since P306:

- **Runners.** `quick`, `full` and `run` split their cases over `TC_RUNNERS` runners (default 2; `--runners N` for one
  run). Each runner has its own work folder (`TC_WORK/runs/VERSION-TIME/rN`: `shots/`, `logs/`, `disks/`), its own
  tools container and its own disks, and runs its cases one after the other, each on a virtual-PC place of the
  machine's pool (`TC_PLACES`; a runner without a free place waits for one). The units are the groups of the full
  round (a group stays on one runner: the menu cases share their primed disk) or the names given to `run`; they are
  split by recorded time, longest first, each to the runner with the least so far. The times are each case's last
  run in this work folder (`TC_WORK/case-times.json`), or the 20 December figures (`DEFAULT_SECS` in `tccases.py`).
  The run's log (`run.log` in the run folder) prints each runner's share and its estimate.
- **The disk guard stays.** Before every case the work folder's disk must be under `TC_DISK_LIMIT`; when it is not,
  the case waits up to `TC_DISK_WAIT` seconds (default 1800; another runner's disks go when its case ends), then it is
  "not run" as before.
- **No silent skips.** A case whose setting or file is missing (`TC_DESKCASE`, `TC_HPC_CMD`, `TC_WINDOWS_CMD`,
  `TC_OLD_VERSION_DIR`, `TC_OLD_P296_VERSION_DIR`, the test add-on in the version folder) is a **FAIL** that names it.
  Only a case or group listed by name in `TC_OPT_OUT` (agreed with the owner; the agreement in the private records) is
  "not run", with "opted out by name in TC_OPT_OUT". "Not run" stays only for a resource that is not there in time
  (`/dev/kvm`, memory, disk, a free place, the Windows PC).
- **The end of a run** prints this run's own counts (the results file also holds earlier runs of the version) and the
  cases that failed or were not run, by name. At the end of a **full** round it prints its total time against the
  target; when the time is within `TC_TARGET_MIN` and nothing failed or was not run (an opt-out counts as not run), it
  adds the line `Target met: P306 step 3 is due (working-agreements rule).` Otherwise `Target not met: ...` says why.
- **Less waiting in the slow cases**, the checks unchanged:

| Case (20 December) | Where it waited | Now |
|---|---|---|
| `desk-windows` (997 s) | 720 s (480 s x the factor) polling for desks that cannot start in a virtual PC (a third level of virtualisation), then the third-level try (2 x 45 s) | The third-level try runs first, each try ends at its first bytes, and the "without KVM" try only when KVM printed nothing. When KVM gives nothing, the desks' wait is skipped and the result is "not run, checked on a real PC", as before; when KVM works, the wait is as before |
| `early-disk-bios` (945 s, FAIL) | "End, Enter" pressed blind left the menu open; then 360 s and 540 s of deadlines for screens that could not come | "Make a new stick" picked by its number with its screen checked (3 tries, as the other menu cases); "No new USB stick found", "too small" and "could not be made" are final screens: the case ends there, naming what was shown |
| `bootscreen-windows` (499-576 s) | 180 s for the Windows line at the first start after the install, which that start never shows; 135 s after Down and Enter although the firmware had already stopped | The first start waits for the Windows line or the image check (whichever comes first); after Down and Enter the wait ends 10 s after the firmware's "No bootable option or device was found". A fixed 30 s sleep was replaced by the line it stood for (the good mark, which writes the menu files) |
| `grub-enter` (471-512 s, FAIL) | 450 s for the kiosk after Enter while GRUB showed its submenu (no start began) | The kiosk wait ends when no Linux start begins within 120 s (no kernel line, no image check); a start that began keeps the full deadline. The same for the kiosk waits in `bootscreen-windows` |

  Not done: reusing one install next to Windows for `bootscreen-windows` and `desk-windows`. The install also writes
  the PC's firmware boot entries and its TPM state, which belong to the virtual PC, not the disk; copying them is a
  change to check on the build machine first.
- **Expected time:** about 80 minutes of cases one after the other with these cuts (from the 20 December times), so
  about 40 to 48 minutes on two runners, with two virtual PCs sharing the machine's processors, provided the disk is
  under its limit at the start.

### Locks of the outside cases

The build lock is for builds only. The outside cases take a lock only for what they really share with other runs on
the machine: the **Windows case** the one Windows 11 PC (`TC_LOCK_DIR/windows-pc.lock`, waited for up to
`TC_RESOURCE_WAIT` s); the **desk cases** and the **multi-desk PC** only memory (a virtual-PC place with the memory
check, `TC_DESK_MEMORY_MB` or `TC_BIG_PC_MEMORY_MB`; when memory is short the memory holder grows it, see "Locks").
The desk chroot works in the run's own folder (it used one fixed folder under `TC_WORK`, shared by two runs at once).
Every other case shares only the virtual-PC places.

## Before deleting a folder on the build machine

    sudo ./tc-delete-check [--config FILE] [--root DIR ...] FOLDER ...

It lists what still depends on the folders, and deletes nothing: (a) processes that run in them or hold a file open
there, and mounts inside them; (b) git repositories whose `objects/info/alternates` borrows objects from them; (c)
settings, scripts and records that name them (`tc*.conf`, `*.conf`, `*.env`, `*.sh`, `*.json`, `*.service`,
`*.timer`, `*.cfg`, `*.txt`, `release-dir`, `last-build`) and symbolic links into them; (d) the same in the harness's
own work and out folders. It searches every `--root`, the settings' `TC_DELETE_CHECK_ROOTS` (the machine's working
folders, in the private records), `TC_WORK`, `TC_OUT` and the folder above `TC_REPO`, and the settings file. Exit 0:
nothing depends on them; exit 1: the list. It prints file names, line numbers and setting names, never a line's
content. Why: on 20 December 2026 a folder was deleted after a check of open files and processes only; a checkout
borrowed its git objects and a setting pointed an older version into it.

## Results

One file per version, `TC_RESULTS/VERSION.txt`, one line per check, tab-separated: UTC time, case, status, detail.

| Status | Meaning |
|---|---|
| `PASS` | The console (and the screen, where it is checked) showed what was expected |
| `FAIL` | The console showed the step did not happen, or the disk afterwards is wrong |
| `needs a look` | The console says the step passed but the screen reading differs, or the harness itself failed (the detail says which): a person looks at the screenshot or the trace in the run folder before it counts either way |
| `not run` | The case could not start: no `/dev/kvm`, not enough memory, the disk at its limit, no free virtual-PC place in time, the Windows PC busy; or it is opted out by name in `TC_OPT_OUT`. Never counted as passed. A missing setting or older version is a FAIL (P306) |

Screenshots, consoles and traces are in `TC_WORK/runs/VERSION-TIME/rN/` (each runner's `shots/`, `logs/`, `*.trace`);
the run's `run.log` is in `TC_WORK/runs/VERSION-TIME/`.

## How the harness waits and checks

- **The start menu since P313** (owner, 20 December 2026). A stick shows no loader screen: the thin client's own screen
  "Starting the thin client… Press Space for the start menu" (`thinclient-start-key`) opens our menu on Space, so the
  stick cases (UEFI and BIOS) press Space every 0.2 s from the image check's console line until our menu opens, the
  kiosk starts, or that unit has ended (`space_at_start_screen`); not from the unit's own line, which the serial
  console may not show (it shows systemd's lines only from a later point of some starts). The PC's own disk shows the loader's whole list at every start ("Thin client (v1.N)",
  "Reset this thin client", "Make a new stick"): the cases stop its countdown (UEFI: End once the list is on the
  console; BIOS: Down from SeaBIOS's start line, GRUB's list is on the screen only), read it, and pick from it (End,
  Enter for "Make a new stick"); our menu never opens there. The firmware variables below are left for the cases that
  still use them.
- **No held keys (before P313).** On UEFI the menu is opened by firmware variables written into the virtual PC's firmware file while
  it is off: `LoaderConfigTimeoutOneShot` (systemd-boot shows its one line once) and `LoaderTimeMenuUSec` (what
  systemd-boot notes when its screen was shown; in a virtual machine it reads no clock, so it is set here). They are
  deleted again, while the PC is off, before a start that must not open the menu. The office desktop's GRUB wait and
  default come from its `grubenv`, written when its disk is made. Keys are pressed only in cases about the key itself
  (the BIOS menu and GRUB's Space), from the firmware's own start line (OVMF's console line; SeaBIOS's debug port),
  not from a fixed sleep; menu lines and prompts are picked after the screen shows them.
- **Markers with deadlines.** Every step waits for a line on the PC's serial console, counted only after the PC's last
  power-on, with a deadline. The lines are the module's own (`MARKERS` in `tccases.py`); a unit test fails when the
  code no longer writes them. Menu texts are read from `thinclient-menu` and `tcsdboot.py` themselves.
- **Screen reading is a second opinion.** Screenshots are read twice (as shown, and with the highlighted line made
  plain) and compared with folded case and spacing. When the console says the step passed and only the reading
  differs, the result is "needs a look", not FAIL.
- **Disks are read only when the PC is off** (its QEMU process gone); firmware variables are written the same way.
- **A case's own disks go when the case ends** (a written stick or an install takes gigabytes; a full round on a
  shared machine otherwise reached the disk limit and the later cases were "not run"). The primed disk stays for the
  round. `TC_KEEP_DISKS=1` keeps them all, to look at afterwards.

## Locks

- **The build lock** (`TC_BUILD_LOCK`) is for builds only (since P306; before, the desk cases, the multi-desk PC and
  the Windows PC took it too, and two rounds at once waited on each other there). Of the cases only the memory holder
  takes it, to grow the memory. The build machine grows its memory only while that lock is held: its host asks every
  ~15 s, through the guest agent, whether the lock is free (`flock -n -s`).
- **The Windows PC** (`TC_LOCK_DIR/windows-pc.lock`): the Windows case, one run at a time.
- **Virtual-PC places** (`TC_PLACES`, default 2: flock files `TC_LOCK_DIR/place.N.lock`): every other case takes one, so
  a quick check never waits behind a build. When memory is short for its PC (2 GB plus a margin), one *memory holder*
  takes the build lock as soon as it is free and keeps it while any place is busy, then gives it back; during a build
  the memory is already grown and the cases run beside it. A build that starts while the holder has the lock waits
  for the running cases (minutes), not the other way round. `TC_MEMORY_HOLD=never` turns the holder off (cases then
  wait for memory and are "not run" when it does not come).

## The Windows test PC

The `windows` case runs `windows-case.sh` (`TC_WINDOWS_CMD`), which drives a Windows 11 virtual PC with Secure Boot, a
TPM 2.0 and BitLocker through the tools in `winvm/`. Everything it keeps lives in one folder, `TC_WINVM_HOME`
(snapshots `snap/<name>`, working PCs `run/<name>`, logs `log/`, the host's ssh key `keys/`), owned by `TC_WINVM_USER`
(the TPM emulator drops to that user and must read the snapshot's TPM state). The guest has no internet.

| File | What it does |
|---|---|
| `winvm/winvm` | The PC itself: `new` (a PC from a snapshot), `start`, `stop`, `snap`, `ps`/`ssh`/`put`, `keys`, `shot`, `usb-add`/`usb-del` (a stick plugged in while it runs) |
| `winvm/make-config-iso.sh` | Once: the setup disc for the unattended install (a throwaway administrator password, made and kept in `keys/`, never printed; the host's ssh key) |
| `winvm/install.sh` | Once, under the build lock: the unattended Windows install, then the snapshot `fresh-bl-off` (needs the Windows 11 evaluation ISO in `iso/`) |
| `winvm/make-bl-on.sh` | Once: BitLocker on C: with the TPM, a restart to prove it starts alone, then the snapshot `bl-on-tpm` |
| `winvm/tc.sh`, `case-a.sh`, `case-g.sh`, `state.ps1`, `killer.ps1` | The case: install from the stick's TC_INSTALL drive, restart into Windows, BitLocker on TC_DATA, Remove, Windows back; the PC's state (partitions, BitLocker, boot entries) after each step |
| `windows-case.sh` | The harness's command: copies this version's test stick to `TC_WINVM_HOME/run/tmp` (6.7 GB: not to a `/tmp` in memory), takes `TC_WINVM_LOCK`, runs `case-g.sh` from `TC_WINVM_SNAPSHOT` as `TC_WINVM_USER`, then checks the disk part of the state files: TC_DATA there and BitLocker-encrypted after the install, gone after Remove, Windows back |

Settings (`thinclient-testing.env.example`): `TC_WINVM_HOME`, `TC_WINVM_USER` (default root), `TC_WINVM_SNAPSHOT`
(default `bl-on-tpm`), `TC_WINVM_LOCK` (default `/run/thinclient-testing/windows-pc.lock`, the one lock every Windows
round on the machine takes, besides the harness's own `TC_LOCK_DIR/windows-pc.lock`). The harness hands every
`TC_WINVM_*` setting to the command. The PC takes at most 4 GB and 4 processors and does not start when less than
1.5 GB would be left free (a shared machine). Setting up from scratch: `make-config-iso.sh`, then `install.sh` (about
an hour), then `make-bl-on.sh`.

## The test add-on (build once)

The image under test is the production-keyed release image; nothing is laid into it. What a test needs comes from the
test add-on (`../test_addon.py`, guide section 17): a second start-up image on the test stick's EFI partition that
only test boot lines load. It brings the test key's public part, the test shell on the second serial port
(`singletest-shell.service`, in memory), the software renderer, and the console line "TEST start: test add-on loaded".

- **Before every power-on** `tcpc.py` (inside the tools container, the PC off) lays it on again on each of the PC's
  disks that hold thin-client boot lines: the stick, the PC's own disk (an erase-install or update writes new boot
  lines), a second stick. A qcow2 disk is opened as a raw file through `qemu-storage-daemon`'s FUSE export (the writes
  go into that qcow2, never into the stick image it is made over). A disk with no thin-client boot lines (blank,
  Windows, an old stick not yet written) is left alone. The line `test add-on: stick on (2 boot lines load it); disk
  ...` goes into the case's log.
- **The office desktop through GRUB** (`desktop-grub` disks: TC_DATA and `\EFI\debian\grub.cfg`) gets the add-on
  as `TC_DATA/tc-test-addon.img`, added to the slot lines' `initrd` command; the same before every power-on.
- **The thin client next to Windows through systemd-boot** (TC_DATA as XBOOTLDR: our entries and the slots are on
  TC_DATA): the add-on goes on TC_DATA (`EFI/thinclient/test/tc-test-addon.img`, on the entry's own partition) and into
  our entries there (`test_addon.sd_with_addon`).
- **The release state:** a case sets `addon = 'off'` and the add-on is taken off every disk before the power-on
  (`test_addon.py remove`); `addon-off` uses it. By hand: `tc-round.sh addon status|remove|apply DISK`.
- **A boot line written while the PC runs** (the staged update: the installed version starts, writes the new slot's
  line and restarts into it) has no add-on, and the production key rightly refuses the test-signed list from it. The
  `update` case catches that restart ("reboot: Restarting system"), powers the PC off and on, and so lays the add-on
  on the new line too; the release starts it without any of this.
- **What the harness relies on:** the console line "Started singletest-shell" and the second serial port, as before.

## The tier table

`tiers.json` lists rows of path patterns (from the repository root; `**` any folders, `*` any name part) with what
they need: `unit`, `quick` (plus the cases the row adds), `full`, `full+release` (the release check after signing) or
`base+full` (a new base, then the full round). Each file takes the first row it matches; the change needs the most any
of its files needs; more than 10 files or more than 3 rows take the full round; a thin-client file that only the
catch-all matches takes the full round.

    python3 tiers.py --base origin/main --head HEAD     # {"tier": ..., "cases": [...], "rows": [...], "files": N}
    python3 tiers.py --unmatched                         # files that only the catch-all matches

**Adding a row:** a new file under `integrations/thinclient/` fails the unit test until a row (other than the
catch-all) matches it. Add its pattern to the row whose tests cover it, or a new row above the rows it should outrank,
with the cases (`tccases.py list` names them) that show it works.

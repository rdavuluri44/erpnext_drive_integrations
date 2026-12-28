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
| `tcbrowser.py`, `tcbrowser_pc.py` | The browser case (the Web app's window, "Browser"): the case on the build machine, and its helper copied into the started PC (the stand-in sites and Desk, DevTools, the sites' key recording) |
| `tcpc.py` | One virtual PC: QEMU in the tools container, the test add-on laid on before every power-on, its monitor, console, test shell, screenshots |
| `tclib.py` | The pure parts: settings, results lines, locks, firmware variables, GRUB environment, console waits, screen reading |
| `tcdisk.sh` | Throwaway disks (blank, stand-in Windows, old BIOS Windows, office desktop with GRUB, installed thin client, old stick) |
| `tiers.json`, `tiers.py` | The tier table and the tool that reads it |
| `tc-nightly.sh`, `systemd/` | The nightly full round and its service and timer (installed, not enabled) |
| `qemu-image.Dockerfile` | The virtual-PC tools image (QEMU, OVMF, swtpm, tesseract, disk tools, virt-fw-vars, Debian's signed GRUB) |
| `thinclient-testing.env.example` | The settings, with neutral placeholders |
| `tc-delete-check` | Run before deleting any folder on the build machine: what still depends on it (read-only) |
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

### The quick check (about 15 minutes, two virtual PCs at a time)

| Case | What it shows |
|---|---|
| `q1-stick-start` | The stick on a blank UEFI PC: the console says "verified VERSION" and "TEST start: test add-on loaded", the first-start page starts, no menu; the screen shows the first-start page |
| `q2-menu-uefi` | The start-up menu on UEFI: the stick's start screen ("Press Space for the start menu", P313), Space, then our menu with the agreed lines |
| `q3-nokey-disk` | The installed thin client started from its disk with no key: no menu, a normal start |
| `untouched` | The stick started with no key at all, three times on the same stick, on the `hp` profile (below): each start must show the first-start page on the screen within 300 s; the first start ends with the power key, the second with the power cut, the third with the power key. Read from the screen only |
| Q4 | The cases the tier table adds for the files touched (`--base`/`--head`), e.g. the menu cases, the journal, the Windows PC |

### Untouched starts on a PC like a laptop with Windows (`hp` profile; 28 December 2026)

A stick started with no key at all hung at its start screen on a laptop with Windows beside it, while every round
passed. The rounds' sticks started on a PC with a serial port, a clock in UTC, a blank disk, and only once. The `hp`
profile (`tcpc.PROFILES`) is that kind of laptop as far as QEMU goes: no serial port at ttyS0 (the stick's line names
`console=ttyS0`, so the kernel's console is a port with no chip behind it, as there), the test shell alone at ttyS1, the
hardware clock in local time as Windows keeps it (+05:30), a disk with Windows' partitions (`tcdisk.sh win`), the
panel's 1920x1080 on the standard VGA card, Secure Boot, a TPM 2.0, a PS/2 keyboard, the stick on USB. Its cases read
the screen only.

| Case | Round | What it shows |
|---|---|---|
| `untouched` | quick and full | 3 untouched starts on the same stick (power key, power cut, power key): the page each time |
| `untouched-many` | full | 10 untouched starts on the same stick, the second ended by the power cut |
| `untouched-release` | full | 2 untouched starts with the add-on taken off: the release files alone. Not run on a test stick (its list is signed with the test key, which only the add-on brings; `addon-off` checks that refusal); runs on a version folder whose stick is signed with the production key |
| `untouched-gpu` | full | 2 untouched starts with `tc-test-addon-gpu.img` in place of the usual add-on (`test_addon.py build --no-software-render`): the kiosk's renderer is not forced to software. Not run without that file |
| `later` | quick and full | The stick as a person gets it: `stick-nolist.img` (the same release files with no signed list, so no release mark, no add-on, no test key; the release image starts it "unverified"), never touched by the add-on. The first start, held on the page 150 s so its rewrite of the boot lines is done, then 5 later starts (power key and power cuts): the page each time. With the PC off it reads the stick's boot lines as built, after the first start and at the end (`PC.boot_lines`): after the first start the stick must have its own partition IDs (P274), and every time no add-on line and the release's own options (`stick-cmdline.txt`). Its entries stay as built: the thin client writes an entry again only when its text changes (`tcsdboot.plan`), and this stick has no add-on line to drop; that the rewrite drops one is `later-addon`'s proof |
| `later-addon` | quick and full | The test stick with the add-on laid on for its first start only, as the owner's stick of 28 December 2026: the first start reaches the page; its boot lines then hold no add-on line (read with the PC off); the 2 later ones run without the add-on (the rewrite took it off) and are refused by design. Each refusal must be read on the screen ("Neither version on this stick passed its check"), never only the start line, and the PC must turn itself off within 200 s |

Every hp case (`untouched*`, `later*`) keeps the release's own options on its boot lines: the add-on is laid on
without the serial console there, and at the end the case checks the stick's boot lines (`tccases.line_problems`):
systemd-boot's slot lines equal to the version folder's `stick-cmdline.txt`, GRUB's kernel lines holding every word of
it, and, absolutely, no serial console (`console=ttyS`) on any of them nor in `stick-cmdline.txt` itself, so an image
built with a profile that has `boot.serial_log` on fails although its lines match its own `stick-cmdline.txt`. The
stick's copy is made at the first read when the PC has not started yet (`tcpc.stick_overlay`). So a text the start shows on the screen is
seen by these cases as a person would see it.

Before 28 December 2026 every case laid the add-on on again before each power-on (`tcpc.inner_addon`), so no round
ever started a test stick after its first good start had rewritten the boot lines without the add-on; `later` and
`later-addon` start sticks as they are between starts (`PC.addon = 'keep'`). `tc-round.sh build` writes
`stick-nolist.img` beside the test stick for `later`.

What QEMU cannot be: Intel graphics (on the laptop i915 takes over from the firmware's screen while the start-up image
runs), the laptop's own firmware, TPM, I2C touchpad and Wi-Fi, an enrolled PC (the virtual PC has no server to enrol
at, so it stops at the first-start page, not the sign-in page), and a real USB stick's speed.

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
| `browser mark` | the name over the Browser as picture B: no mail address, strength 1, the tile's size from the agreed numbers (~5 s) |
| `browser key WINDOW KEY` | the Desk window and the Browser: Ctrl+F shows the find bar and Esc closes it; Ctrl+plus, Ctrl+0, Ctrl+minus zoom; Ctrl+P: nothing in the Browser, the print preview or a print job in the Desk window, as the policies say (~100 s for all ten) |

The stand-in Desk page cannot play the Desk's own half (its popups, its "Browser" button, its switching): those lines
check the thin client's side and say "needs the Desk page". The constants marked ADJUST at the top of `tcbrowser.py`
are written against the agreed behaviour and change when the branches that build it name things differently.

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
Laying it on also adds the serial console to each boot line it goes into that has none (`test_addon.TEST_SERIAL`:
`console=tty0 console=ttyS0,115200n8 systemd.journald.forward_to_console=1`; systemd-boot's at the end of the options
line, GRUB's right after the kernel's path, on a stick and on an office desktop), for the cases that read the serial
log; never on the hp profile (`test_addon.py apply --no-serial`, `addon_disk(serial=False)`). The vault seal is
predicted from the line on the disk, so the line changes only where the add-on goes in. Since 28 December 2026 the release profile has
`boot.serial_log` off (a stick a person gets shows everything on its screen); the rounds still read the serial console
through the add-on, one build for both. Taking the add-on off removes it again.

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
  (`test_addon.py remove`); `addon-off` uses it and reads the refusal from the screen and waits for the PC to turn
  itself off (the release line has no serial console, so nothing is read from the serial port). By hand: `tc-round.sh addon status|remove|apply DISK`.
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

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
| `tcpc.py` | One virtual PC: QEMU in the tools container, the test add-on laid on before every power-on, its monitor, console, test shell, screenshots |
| `tclib.py` | The pure parts: settings, results lines, locks, firmware variables, GRUB environment, console waits, screen reading |
| `tcdisk.sh` | Throwaway disks (blank, stand-in Windows, old BIOS Windows, office desktop with GRUB, installed thin client, old stick) |
| `tiers.json`, `tiers.py` | The tier table and the tool that reads it |
| `tc-nightly.sh`, `systemd/` | The nightly full round and its service and timer (installed, not enabled) |
| `qemu-image.Dockerfile` | The virtual-PC tools image (QEMU, OVMF, swtpm, tesseract, disk tools, virt-fw-vars, Debian's signed GRUB) |
| `thinclient-testing.env.example` | The settings, with neutral placeholders |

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
    sudo ./tc-round.sh quick VERSION_DIR [--base REF --head REF]
    sudo ./tc-round.sh full VERSION_DIR [--skip windows,hpc]
    sudo ./tc-round.sh run VERSION_DIR menu-stick-blank journal   # single cases or groups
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
| `q2-menu-uefi` | The start-up menu on UEFI: the loader's one line ("Started from: USB stick"), then our menu with the agreed lines |
| `q3-nokey-disk` | The installed thin client started from its disk with no key: no menu, a normal start |
| Q4 | The cases the tier table adds for the files touched (`--base`/`--head`), e.g. the menu cases, the journal, the Windows PC |

### The full round

All cases: the menu on UEFI and BIOS (`menu`), no key (`nokey-*`), "Make a new stick" with an old stick plugged in
(`early`), the kept journal (`journal`), an update from a stick (`update`: an older TEST version that has the staged unit,
`TC_OLD_P296_VERSION_DIR`, installed and started once so the menu offers the Update line), installing next to Windows (`installfull`),
the BIOS install title, erase and its heading, the second ERASE answered wrongly, the installer's texts, the office
desktop through GRUB (`grub`), the own-device step (`owndev`), the release state (`addon-off`: the same test
stick with the add-on taken off must refuse the test-signed list, start nothing and open no test shell), desks next
to Windows (`desk-windows`: a UEFI PC with 8 GB (`TC_DESKWIN_MEMORY_MB`), 4 processors and graphics with two outputs;
install next to stand-in Windows, then start the installed thin client from its own disk through systemd-boot with
TC_DATA as XBOOTLDR; result lines for the start and for what `thinclient-host` decided about desks, host or native and
why), the desk cases, the multi-desk PC (8 GB) and the Windows 11 PC with BitLocker. The desk cases, the multi-desk PC
and the Windows PC run commands from the settings; without them they are "not run".

The nightly runner (`tc-nightly.sh`) builds `TC_NIGHTLY_REF` with a fresh base and runs the full round on it.

## Results

One file per version, `TC_RESULTS/VERSION.txt`, one line per check, tab-separated: UTC time, case, status, detail.

| Status | Meaning |
|---|---|
| `PASS` | The console (and the screen, where it is checked) showed what was expected |
| `FAIL` | The console showed the step did not happen, or the disk afterwards is wrong |
| `needs a look` | The console says the step passed but the screen reading differs, or the harness itself failed (the detail says which): a person looks at the screenshot or the trace in the run folder before it counts either way |
| `not run` | The case could not start: no `/dev/kvm`, not enough memory, the disk at its limit, no free virtual-PC place in time, or a setting or older version missing. Never a FAIL, never counted as passed |

Screenshots, consoles and traces are in `TC_WORK/runs/VERSION-TIME/` (`shots/`, `logs/`, `*.trace`, `run.log`).

## How the harness waits and checks

- **No held keys.** On UEFI the menu is opened by firmware variables written into the virtual PC's firmware file while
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

## Locks

- **The build lock** (`TC_BUILD_LOCK`) is for builds, the desk cases, the multi-desk PC and the Windows PC (as
  before). The build machine grows its memory only while that lock is held: its host asks every ~15 s, through the
  guest agent, whether the lock is free (`flock -n -s`).
- **Virtual-PC places** (`TC_PLACES`, default 2: flock files `TC_LOCK_DIR/place.N.lock`): every other case takes one, so
  a quick check never waits behind a build. When memory is short for its PC (2 GB plus a margin), one *memory holder*
  takes the build lock as soon as it is free and keeps it while any place is busy, then gives it back; during a build
  the memory is already grown and the cases run beside it. A build that starts while the holder has the lock waits
  for the running cases (minutes), not the other way round. `TC_MEMORY_HOLD=never` turns the holder off (cases then
  wait for memory and are "not run" when it does not come).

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

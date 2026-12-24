THIN CLIENT ON A LINUX OFFICE PC, WITHOUT A STICK (P195, P218)

Written with AI assistance (Claude). Full steps: docs/sop/thin-client-image.md, "Office desktop without a stick",
part "A Linux PC". For a Windows PC use the README.txt one folder up.

What it does
- Makes one 4 GB partition (TC_DATA; 2 GB when that is all the room, with a note) in UNALLOCATED space on the PC's
  disk. It never shrinks, moves or changes an existing partition, so you must leave free space first (below).
- Puts the signed boot files on the EFI partition and a boot entry first, named "Thin Client"
  (the same on every PC). A menu offers that name (starts after a few seconds) and every other system the PC
  has (found at each start: this Linux, Windows, others).
- At the first start the screen shows a code: the administrator approves the PC on the private network's server.

What it needs
- A PC that starts in UEFI mode (the folder /sys/firmware/efi exists) with a GPT disk.
- The tools sgdisk, efibootmgr, mkfs.ext4 (Debian or Ubuntu: sudo apt install gdisk efibootmgr e2fsprogs).
- Not a PC running Debian itself: Debian's own boot menu sits where the thin client's menu goes, so the script stops
  without changing anything. Use a USB stick on such a PC. Ubuntu, Fedora, Mint and others are fine.

Before you start: free some space
1. Back up anything important on the PC.
2. Check for free space: sudo bash linux/install-thinclient.sh --dry-run
   If it says there is no unallocated space, make some:
   - Start the PC from a live USB stick (GParted Live, or an Ubuntu or Debian live stick that has GParted).
   - In GParted, shrink a partition (usually the largest one) by at least 4096 MB (2048 MB at the least). Leave the freed space
     UNALLOCATED: do not create or format anything in it. Apply, then start the PC normally.
   - Encrypted disks (LUKS) and LVM need more care: ask IT, or use a stick instead.
   Or give a second disk that has free space with --disk /dev/sdb (or /dev/nvme1n1).

Set up
1. Plug in a thin-client stick: its TC_INSTALL drive is this bundle (P218). Open a terminal in that drive's folder
   (the folder that holds SHA256SUMS, efi/, live/ and linux/); a copy of the whole folder works too.
   Or, without starting Linux at all: hold Space while the stick starts and choose "Install on this PC (keep Windows)" (it uses
   only unallocated space, as this script does).
2. Try it first; this changes nothing and shows every step:
     sudo bash linux/install-thinclient.sh --dry-run --sums-sha256 <the value from the release record>
3. Then run it for real:
     sudo bash linux/install-thinclient.sh --sums-sha256 <the value from the release record>
   (the SHA-256 of SHA256SUMS; read it from the release record, not from this folder. Without --sums-sha256 the
   script shows the value for you to compare.)
   Options: --disk /dev/DISK (where TC_DATA goes; default the disk Linux runs from), --partition-mb N (1024 to 8192,
   default 4096).
   If a step fails, the script undoes what it made and stops: the PC is as before.
4. Take the stick out and restart. The menu shows; the thin client starts after a few seconds. Give the code on the
   screen to the administrator. To start Linux, choose it in the menu (or the PC's boot menu: F12, F11 or Esc).

Upgrade or remove later
- Run sudo bash linux/install-thinclient.sh again from a current stick's TC_INSTALL drive. It shows
  "Installed: X . This bundle: Y" and 1 Upgrade, 2 Remove, 3 Cancel (--upgrade or --remove choose without asking).
  Upgrade puts the new version next to the one in use, replaces the boot files and the menu, and the next start tries
  it; if it does not start twice, the version before starts again. No new approval. A TC_DATA smaller than 4 GB grows
  when the space right after it is unallocated. Remove asks for REMOVE typed and runs the uninstall below.

Undo
- Start Linux (choose it in the menu), then:
     sudo bash /var/lib/thinclient/uninstall-thinclient.sh
  (the setup keeps a copy there; linux/uninstall-thinclient.sh in the bundle does the same). Add --dry-run to see
  what it would do. It removes the boot entry (the old boot order comes back), the boot files and TC_DATA, which
  it wipes first (zeros over all of it up to 8 GB; it says how much it wiped). The
  space of TC_DATA stays unallocated: grow your partition back with GParted from a live stick if you want it.

If something goes wrong
- The PC goes straight to Linux: Secure Boot may refuse the boot files. In the PC's firmware setup allow
  "Microsoft 3rd-party UEFI CA" (sometimes "Allow Microsoft UEFI CA"), or use a stick. Never turn Secure Boot off.
- The setup stopped part-way (power cut, crash): run the install again. It says "The thin client's setup on this PC
  stopped part-way. It has to be removed before it can be set up again." and offers 1 Remove or 2 Cancel (P296);
  Remove undoes only what was made. The uninstall above does the same.
- Failures show one line: "It did not work. Nothing was changed.", "The update did not finish. The thin client still
  starts its previous version." (both followed by "Run the installer again, or tell IT."), or "The removal did not
  finish. Run it again to complete it." The details, and the
  tools' own error output, are in install-errors.log beside the record (/var/lib/thinclient). A dry run shows them.
- After a system update the PC starts Linux again: a small service (thinclient-bootorder) puts the thin client first
  again when Linux starts; the restart after that is the thin client.

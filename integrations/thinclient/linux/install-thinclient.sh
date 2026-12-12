#!/bin/bash
# Set up the thin client on a Linux office PC, without a stick (P195; owner, 7 December 2026: "in the uefi boot, pl add
# instructions for linux systems too"). The Linux counterpart of windows/install-thinclient.ps1.
#
# Run as root from the bundle folder:   sudo bash linux/install-thinclient.sh [--dry-run] [--sums-sha256 HEX]
#                                                                          [--disk /dev/DISK] [--partition-mb N]
#                                                                          [--from-stick]
#  1. Checks (nothing changes yet): root, UEFI, the bundle against SHA256SUMS (and SHA256SUMS against the published
#     fingerprint when --sums-sha256 is given), the EFI system partition, no Debian boot menu of another system on it,
#     and enough UNALLOCATED space on the disk. It never shrinks, resizes or moves a partition: with no free space it
#     stops and says how to make some.
#  2. A record (/var/lib/thinclient/install.json) is written before the disk changes and updated at every step
#     (started -> partition -> efi -> entry -> done). If a step fails, uninstall-thinclient.sh undoes what was made.
#  3. Makes one FAT32 partition, label TC_DATA (default 2048 MB, 1024 to 8192), in the free space, with GPT type
#     XBOOTLDR (P223: systemd-boot reads its entries and the system's kernel there). It holds the system files and the
#     node's vault file. GPT attributes 62 and 63 are set (hidden, no automount), as on Windows.
#  4. Copies Debian's Microsoft-signed shim and signed systemd-boot (as grubx64.efi, the name shim starts) to the EFI
#     partition (/EFI/thinclient), systemd-boot's settings to /loader/loader.conf and its entries to TC_DATA, so Secure
#     Boot stays on (P223). systemd-boot offers Windows by itself; the thin client adds a line for each other system's
#     loader on this EFI partition at its first start. /EFI/debian/grub.cfg stays the mark of our setup.
#  5. Adds a firmware boot entry (named by the bundle's boot-name) first in BootOrder, the old order after it; a small boot-time service
#     puts it first again if a system update moves it.
# --dry-run prints every step and changes nothing. Undo everything with uninstall-thinclient.sh.
# --from-stick (P218): run by the stick's install mode (thinclient-install), from the stick's own system, not from a
# system installed on the PC. --disk is then required and may not be the stick; the record is kept in memory and on the
# PC's EFI partition (/EFI/thinclient-record/install.json), where the stick's "Remove from this PC" finds it; no
# boot-order service is made (there is no system of ours on the PC to run it); only the target disk is checked for a
# TC_DATA partition (the stick has its own).
# Written with AI assistance (Claude Code).
set -euo pipefail
set -E

say() { printf '[thin client] %s\n' "$*"; }
here=$(cd "$(dirname "$0")" && pwd)
# The scripts sit in the bundle's linux/ folder; the bundle is its parent (or this folder, if copied beside SHA256SUMS).
if [ -f "$here/../SHA256SUMS" ]; then bundle=$(cd "$here/.." && pwd); else bundle=$here; fi
state_dir=/var/lib/thinclient
state=$state_dir/install.json
esp_type=c12a7328-f81f-11d2-ba4b-00a0c93ec93b
marker='# thinclient-desktop'
loader='\EFI\thinclient\shimx64.efi'
# The firmware boot entry's name: the bundle's boot-name (the profile's brand_name, P206); without one, ours.
entry_label=$(head -n1 "$bundle/boot-name" 2>/dev/null || true); entry_label=${entry_label:-Unformat}
printf '%s' "$entry_label" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$' || { echo "boot-name: not a boot name" >&2; exit 1; }
helper=/usr/local/sbin/thinclient-bootorder
unit=/etc/systemd/system/thinclient-bootorder.service
esp_record_dir=EFI/thinclient-record   # P218: the record on the PC's EFI partition, for a setup made from the stick

dry=0 sums_expected='' disk='' partition_mb=2048 from_stick=0
usage() { sed -n '5,7p' "$0" | sed 's/^# \{0,1\}//'; }
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) dry=1; shift ;;
    --sums-sha256) sums_expected=${2:-}; shift 2 || { usage; exit 2; } ;;
    --disk) disk=${2:-}; shift 2 || { usage; exit 2; } ;;
    --partition-mb) partition_mb=${2:-}; shift 2 || { usage; exit 2; } ;;
    --from-stick) from_stick=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) say "unknown argument: $1"; usage; exit 2 ;;
  esac
done
rec_esp=''
if [ "$from_stick" = 1 ]; then state_dir=/run/thinclient-install; state=$state_dir/install.json; rec_esp=yes; fi

changing=0      # 1 once the disk may have changed: a failure then runs the uninstall
tc_mnt='' esp_tmp='' menu=''
cleanup() {
  if [ -n "$menu" ]; then rm -f "$menu"; fi
  if [ -n "$tc_mnt" ]; then umount "$tc_mnt" 2>/dev/null || true; rmdir "$tc_mnt" 2>/dev/null || true; tc_mnt=''; fi
  if [ -n "$esp_tmp" ]; then umount "$esp_tmp" 2>/dev/null || true; rmdir "$esp_tmp" 2>/dev/null || true; esp_tmp=''; fi
}
fail() {
  trap - ERR INT TERM
  say "$*" >&2
  if [ "$changing" = 1 ]; then
    say 'The setup failed. Undoing what was made so far (uninstall-thinclient.sh)' >&2
    cleanup
    if ! bash "$here/uninstall-thinclient.sh" --record "$state"; then
      say "The undo did not finish. The record is kept in $state; run uninstall-thinclient.sh again." >&2
    fi
  fi
  cleanup
  exit 1
}
trap 'fail "A command failed (line $LINENO)."' ERR
trap 'fail "Stopped."' INT TERM
trap cleanup EXIT

# run: carry out one change, or with --dry-run only print it.
run() {
  if [ "$dry" = 1 ]; then printf '[dry-run] would run:'; printf ' %q' "$@"; printf '\n'; return 0; fi
  "$@"
}
# write_file PATH: write standard input to PATH (or, with --dry-run, say so).
write_file() {
  if [ "$dry" = 1 ]; then say "[dry-run] would write $1"; cat >/dev/null; return 0; fi
  cat > "$1"
}

# ---- 1. checks (nothing changes yet) ----
[ "$(id -u)" -eq 0 ] || fail 'Run as root: sudo bash linux/install-thinclient.sh'
[ -d /sys/firmware/efi ] || fail 'This PC starts in legacy BIOS mode (no /sys/firmware/efi): the thin client needs UEFI. Use a stick.'
[ ! -e "$state" ] || fail "The thin client is already set up on this PC ($state). Run uninstall-thinclient.sh first."
case "$partition_mb" in ''|*[!0-9]*) fail '--partition-mb: a whole number from 1024 to 8192' ;; esac
[ "$partition_mb" -ge 1024 ] && [ "$partition_mb" -le 8192 ] || fail '--partition-mb: 1024 to 8192'
if [ -n "$sums_expected" ]; then
  printf '%s' "$sums_expected" | grep -Eqx '[0-9a-fA-F]{64}' || fail '--sums-sha256: 64 hexadecimal characters'
fi
for tool in sha256sum sgdisk efibootmgr mkfs.vfat partx blkid lsblk findmnt blockdev mount umount dd; do
  command -v "$tool" >/dev/null 2>&1 || fail "$tool is missing (Debian/Ubuntu: apt install gdisk efibootmgr dosfstools util-linux)"
done
[ "$dry" = 1 ] && say 'Dry run: every step is shown, nothing is changed.'
medium_disk=''
if [ "$from_stick" = 1 ]; then
  [ -n "$disk" ] || fail '--from-stick needs --disk /dev/DISK (the PC'"'"'s disk).'
  # The stick this system runs from: never a target.
  medium=$(findmnt -nvo SOURCE /run/live/medium 2>/dev/null || true)
  if [ -n "$medium" ]; then medium_disk=/dev/$(lsblk -ndo PKNAME "$medium" 2>/dev/null || true); fi
  [ "$(readlink -f "$disk")" != "$(readlink -f "${medium_disk:-/nonexistent}")" ] || fail "$disk is the stick this runs from."
fi

sb=$(od -An -tu1 -j4 -N1 /sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c 2>/dev/null | tr -d ' ' || true)
if [ "$sb" = 1 ]; then say 'Secure Boot is on (the signed shim is used)'; else say 'Secure Boot is off'; fi

for f in SHA256SUMS version efi/shimx64.efi efi/mmx64.efi efi/grubx64.efi efi/grub.cfg efi/loader.conf \
         efi/entries/tc-z1-good-A.conf live/vmlinuz live/initrd.img live/filesystem.squashfs; do
  [ -f "$bundle/$f" ] || fail "Missing from the bundle: $f (run the script from the bundle folder: sudo bash linux/install-thinclient.sh)"
  [ "$f" = SHA256SUMS ] && continue
  grep -Eq "^[0-9a-fA-F]{64} [ *]$f\$" "$bundle/SHA256SUMS" || fail "SHA256SUMS does not list $f: not a complete bundle."
done
# SHA256SUMS sits beside the files it checks: alone it catches a damaged copy, not a changed one. Its own fingerprint
# is published in the release record and compared through another channel (docs/sop/thin-client-image.md).
sums=$(sha256sum "$bundle/SHA256SUMS" | cut -d' ' -f1)
if [ -n "$sums_expected" ]; then
  [ "$sums" = "$(printf '%s' "$sums_expected" | tr 'A-F' 'a-f')" ] ||
    fail "SHA256SUMS is not the published one ($sums): the bundle was changed. Not installed."
  say 'SHA256SUMS matches the published fingerprint'
else
  say "SHA-256 of SHA256SUMS: $sums. Compare it with the release record, or run again with --sums-sha256 <fingerprint>."
fi
say 'Checking the bundle against SHA256SUMS'
(cd "$bundle" && sha256sum --quiet --strict -c SHA256SUMS) || fail 'A file in the bundle is damaged or missing (see above). Not installed.'
head -n1 "$bundle/efi/grub.cfg" | grep -q "^$marker" || fail "The bundle's grub.cfg is not the thin client's menu."
need_mb=$(( $(du -sbc "$bundle/live" | tail -n1 | cut -f1) / 1048576 + 160 ))
[ "$need_mb" -le "$partition_mb" ] || fail "The partition is too small for this system: use --partition-mb $((need_mb + 64))"

# The EFI system partition: mounted at /boot/efi or /efi (or /boot), else found on the system disk and mounted here.
parttype() { lsblk -ndo PARTTYPE "$1" 2>/dev/null | tr 'A-F' 'a-f' | tr -d ' '; }
root_src=$(findmnt -nvo SOURCE /)
system_disk=$(lsblk -nrsp -o NAME,TYPE "$root_src" 2>/dev/null | awk '$2 == "disk" { print $1; exit }' || true)
esp_dev='' esp_mnt=''
for m in /boot/efi /efi /boot; do
  src=$(findmnt -nvo SOURCE --mountpoint "$m" 2>/dev/null || true)
  if [ -n "$src" ] && [ "$(parttype "$src")" = "$esp_type" ]; then esp_dev=$src; esp_mnt=$m; break; fi
done
if [ -z "$esp_dev" ]; then
  search=${disk:-$system_disk}
  [ -n "$search" ] || fail 'The system disk was not found: give it with --disk /dev/DISK.'
  esp_dev=$(lsblk -nrp -o NAME,PARTTYPE "$search" | awk -v t="$esp_type" 'tolower($2) == t { print $1; exit }')
  [ -n "$esp_dev" ] || fail "No EFI system partition on $search (and none mounted at /boot/efi or /efi)."
  esp_tmp=$(mktemp -d /run/thinclient-esp.XXXXXX)
  if [ "$dry" = 1 ]; then mount -o ro "$esp_dev" "$esp_tmp"; else mount "$esp_dev" "$esp_tmp"; fi
  esp_mnt=$esp_tmp
fi
esp_disk=/dev/$(lsblk -ndo PKNAME "$esp_dev")
esp_part=$(cat "/sys/class/block/$(basename "$(readlink -f "$esp_dev")")/partition")
say "EFI system partition: $esp_dev (partition $esp_part of $esp_disk), mounted at $esp_mnt"
debian_menu_is_other() { [ -f "$esp_mnt/EFI/debian/grub.cfg" ] && ! head -n1 "$esp_mnt/EFI/debian/grub.cfg" | grep -q "^$marker"; }
# P223: another systemd-boot's settings on this EFI partition (a Linux that starts systemd-boot): not touched
sdboot_is_other() { [ -f "$esp_mnt/loader/loader.conf" ] && ! head -n1 "$esp_mnt/loader/loader.conf" | grep -q '^# thinclient-sdboot'; }
if debian_menu_is_other; then
  fail 'The EFI partition already has a Debian boot menu (/EFI/debian/grub.cfg: this PC runs Debian, or another Linux using Debian'"'"'s boot files): not touched. Use a stick instead.'
fi
[ ! -e "$esp_mnt/$esp_record_dir" ] || fail "$esp_mnt/$esp_record_dir exists: the thin client was set up here from a stick. Remove it first (the stick's \"Remove from this PC\")."
if sdboot_is_other; then fail 'The EFI partition already has systemd-boot settings (/loader/loader.conf: this PC starts another system with systemd-boot): not touched. Use a stick.'; fi
[ ! -e "$esp_mnt/EFI/thinclient" ] || fail "$esp_mnt/EFI/thinclient already exists but there is no record: left from an earlier setup? Check it and remove it by hand first."
esp_free_kb=$(df -Pk "$esp_mnt" | awk 'NR == 2 { print $4 }')
[ "$esp_free_kb" -ge 20480 ] || fail 'The EFI partition has less than 20 MB free.'
if [ "$from_stick" = 1 ]; then   # the stick has its own TC_DATA: only the PC's disk counts
  ! lsblk -nro LABEL "$disk" 2>/dev/null | grep -qx TC_DATA || fail "$disk already has a partition labelled TC_DATA: not set up twice."
else
  ! blkid -L TC_DATA >/dev/null 2>&1 || fail "A partition labelled TC_DATA already exists ($(blkid -L TC_DATA)): not set up twice."
fi

# The disk for TC_DATA: --disk, else the system disk. Only unallocated space is used.
disk=${disk:-$system_disk}
[ -n "$disk" ] && [ -b "$disk" ] || fail "The disk for the thin client's partition was not found: give it with --disk /dev/DISK."
[ "$(lsblk -ndo TYPE "$disk")" = disk ] || fail "$disk is not a whole disk (give the disk, for example /dev/sda or /dev/nvme0n1)."
[ "$(lsblk -ndo PTTYPE "$disk")" = gpt ] || fail "$disk is not GPT-partitioned: not supported."
ss=$(blockdev --getss "$disk")
align=$((1048576 / ss))
size_sectors=$((partition_mb * 1048576 / ss))
first=$(sgdisk -F "$disk" 2>/dev/null | tail -n1 || true)
last=$(sgdisk -E "$disk" 2>/dev/null | tail -n1 || true)
no_room() {
  fail "$disk has no unallocated space of $partition_mb MB (largest free block: ${1} MB). This script never shrinks or moves a partition.
  To make room: start the PC from a live USB stick (for example GParted Live, or an Ubuntu or Debian live stick with
  GParted), shrink a partition by at least $partition_mb MB and leave the space UNALLOCATED (do not format it), then
  run this script again. Back up first. Or add a second disk and give it with --disk."
}
case "$first$last" in ''|*[!0-9]*) no_room 0 ;; esac
start=$(( (first + align - 1) / align * align ))
end=$((start + size_sectors - 1))
if [ "$end" -gt "$last" ]; then
  if [ "$last" -ge "$start" ]; then no_room $(( (last - start + 1) * ss / 1048576 )); else no_room 0; fi
fi
used=$(sgdisk -p "$disk" | awk '$1 ~ /^[0-9]+$/ && $2 ~ /^[0-9]+$/ { print $1 }')
partnum=''
for n in $(seq 1 128); do
  printf '%s\n' "$used" | grep -qx "$n" || { partnum=$n; break; }
done
[ -n "$partnum" ] || fail "$disk has no free partition number."
say "TC_DATA: partition $partnum on $disk, sectors $start to $end ($partition_mb MB), in unallocated space"

boot_order_before=$(efibootmgr | sed -n 's/^BootOrder: *//p' | tr -d ' ')
version=$(head -n1 "$bundle/version" | tr -cd 'A-Za-z0-9._+-')

# The menu: the bundle's menu as it is. It finds this PC's other systems by itself at each start (P218: Windows, this
# Linux, any other), so nothing about them is written in here.
menu=$(mktemp)
cat "$bundle/efi/grub.cfg" > "$menu"

# ---- the record, written before anything changes on the disk, so a failure part-way can always be undone ----
# stage: started (nothing on the disk yet) -> partition -> efi -> entry -> done.
stage=started entry='' unit_made=no
save_record() {
  [ "$dry" = 1 ] && return 0
  mkdir -p "$state_dir"; chmod 700 "$state_dir"
  printf '{\n  "stage": "%s",\n  "disk": "%s",\n  "partition_number": "%s",\n  "partition_start": "%s",\n  "partition_mb": "%s",\n  "esp": "%s",\n  "entry": "%s",\n  "boot_order_before": "%s",\n  "unit": "%s",\n  "installed": "%s",\n  "version": "%s",\n  "record_on_esp": "%s"\n}\n' \
    "$stage" "$disk" "${rec_partnum:-}" "${rec_start:-}" "$partition_mb" "$esp_dev" "$entry" "$boot_order_before" \
    "$unit_made" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$version" "$rec_esp" > "$state.tmp"
  mv "$state.tmp" "$state"
  sync "$state" 2>/dev/null || sync
  if [ "$from_stick" = 1 ]; then   # P218: a copy on the PC, where the stick's "Remove from this PC" reads it
    mkdir -p "$esp_mnt/$esp_record_dir"
    cp "$state" "$esp_mnt/$esp_record_dir/install.json.tmp"
    mv "$esp_mnt/$esp_record_dir/install.json.tmp" "$esp_mnt/$esp_record_dir/install.json"
    sync
  fi
}
rec_partnum='' rec_start=''
[ "$dry" = 1 ] || changing=1
save_record
run cp "$here/uninstall-thinclient.sh" "$state_dir/uninstall-thinclient.sh"

# ---- 2. the thin client's partition, only in unallocated space ----
say "Making the TC_DATA partition ($partition_mb MB) in the free space of $disk"
rec_partnum=$partnum rec_start=$start stage=partition; save_record
run sgdisk -n "$partnum:$start:$end" -t "$partnum:ea00" -c "$partnum:TC_DATA" -A "$partnum:set:62" -A "$partnum:set:63" "$disk"
run partx -a --nr "$partnum" "$disk" 2>/dev/null || true   # the disk is in use: tell the kernel of this one partition
part=''
if [ "$dry" = 1 ]; then
  part="<partition $partnum of $disk>"
else
  for _ in $(seq 1 20); do
    command -v udevadm >/dev/null 2>&1 && udevadm settle 2>/dev/null || true
    for p in /sys/block/"$(basename "$(readlink -f "$disk")")"/*/partition; do
      if [ -f "$p" ] && [ "$(cat "$p")" = "$partnum" ]; then part=/dev/$(basename "$(dirname "$p")"); fi
    done
    if [ -n "$part" ] && [ -b "$part" ]; then break; fi
    part=''; sleep 0.5
  done
  [ -n "$part" ] || fail "The new partition $partnum on $disk did not appear (partx)."
fi
run mkfs.vfat -F 32 -n TC_DATA "$part" >/dev/null
# The menu finds TC_DATA by this ID, never by the label: a thin-client stick plugged in has a TC_DATA too.
if [ "$dry" = 1 ]; then data_uuid='0000-0000'; else
  data_uuid=$(blkid -s UUID -o value "$part")
  printf '%s' "$data_uuid" | grep -Eq '^[0-9A-F]{4}-[0-9A-F]{4}$' || fail "Could not read the ID of $part."
fi
sed -i "s/@DATA_UUID@/$data_uuid/g" "$menu"
say "Copying the system files to the TC_DATA partition ($part)"
if [ "$dry" = 1 ]; then tc_mnt='<TC_DATA mounted>'; say "[dry-run] would mount $part"; else tc_mnt=$(mktemp -d /run/thinclient-data.XXXXXX); mount "$part" "$tc_mnt"; fi
run mkdir -p "$tc_mnt/live"
run cp "$bundle/live/vmlinuz" "$bundle/live/initrd.img" "$bundle/live/filesystem.squashfs" "$tc_mnt/live/"
run cp "$bundle/version" "$tc_mnt/version"
run cp "$bundle/version" "$tc_mnt/live/version"
# The boot state the menu and the updates keep (as on the stick): slot A is /live, slot B /live-b. grub's format:
# exactly 1024 bytes, padded with '#'.
if [ "$dry" = 1 ]; then say '[dry-run] would write the boot state (slot A) to TC_DATA/grubenv'; else
  { printf '# GRUB Environment Block
slot=A
trial=
tries=0
version_a=%s
version_b=
sdboot=on
' "$version"
    head -c 1024 /dev/zero | tr '\0' '#'; } | head -c 1024 > "$tc_mnt/grubenv"
fi
# The vault file: zeros here; the thin client makes it an encrypted vault at its first start, bound to this PC.
run dd if=/dev/zero of="$tc_mnt/vault.img" bs=1M count=64 status=none
# systemd-boot's entries (P223), with this PC's TC_DATA ID
run mkdir -p "$tc_mnt/loader/entries"
for e in "$bundle"/efi/entries/*.conf; do
  if [ "$dry" = 1 ]; then say "[dry-run] would write $(basename "$e") to TC_DATA/loader/entries"; else
    sed "s/@DATA_UUID@/$data_uuid/g" "$e" > "$tc_mnt/loader/entries/$(basename "$e")"; fi
done
printf '' | write_file "$tc_mnt/wifi-name"
run sync
if [ "$dry" = 1 ]; then tc_mnt=''; else umount "$tc_mnt"; rmdir "$tc_mnt"; tc_mnt=''; fi

# ---- 3. boot files on the EFI partition ----
if debian_menu_is_other; then fail 'The EFI partition already has a Debian boot menu (another Linux on this PC): not touched.'; fi
stage=efi; save_record
say "Copying the boot files to $esp_mnt/EFI/thinclient and the menu to $esp_mnt/EFI/debian/grub.cfg"
run mkdir -p "$esp_mnt/EFI/thinclient" "$esp_mnt/EFI/debian"
run cp "$bundle/efi/shimx64.efi" "$bundle/efi/mmx64.efi" "$bundle/efi/grubx64.efi" "$esp_mnt/EFI/thinclient/"
run cp "$menu" "$esp_mnt/EFI/debian/grub.cfg"
run mkdir -p "$esp_mnt/loader/entries"
run cp "$bundle/efi/loader.conf" "$esp_mnt/loader/loader.conf"   # P223: systemd-boot's wait and default
if [ "$dry" = 1 ]; then say '[dry-run] the menu (grub.cfg) would be:'; sed 's/^/    /' "$menu"; fi
rm -f "$menu"; menu=''
run sync

# ---- 4. the firmware boot entry, first in the order, the old order after it ----
stage=entry; save_record
before=$(efibootmgr | sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\).*/\1/p' | sort)
run efibootmgr -q -c -d "$esp_disk" -p "$esp_part" -L "$entry_label" -l "$loader"
if [ "$dry" = 1 ]; then
  entry='XXXX'
else
  entry=$(efibootmgr | sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\).*/\1/p' | sort | comm -13 <(printf '%s\n' "$before") - | head -n1 || true)
  [ -n "$entry" ] || fail 'efibootmgr did not make a new boot entry.'
  save_record
fi
run efibootmgr -q -o "$entry${boot_order_before:+,$boot_order_before}" ||
  fail 'efibootmgr could not put the thin client first in the boot order.'
# A system update (grub-install) can put its own entry first again: a boot-time service puts ours back first.
if [ "$from_stick" = 0 ] && command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
  unit_made=yes; save_record
  write_file "$helper" <<'EOF'
#!/bin/sh
# thinclient-bootorder (P195): puts the thin client's boot entry first again after a system update moved it.
# Written by install-thinclient.sh; removed by uninstall-thinclient.sh.
e=$(sed -n 's/^ *"entry": *"\([0-9A-Fa-f]\{4\}\)".*/\1/p' /var/lib/thinclient/install.json 2>/dev/null)
[ -n "$e" ] || exit 0
order=$(efibootmgr | sed -n 's/^BootOrder: *//p' | tr -d ' ')
case "$order" in "$e"|"$e",*) exit 0 ;; esac
rest=$(printf '%s\n' "$order" | tr ',' '\n' | grep -vix "$e" | paste -sd, -)
exec efibootmgr -q -o "$e${rest:+,$rest}"
EOF
  run chmod 755 "$helper"
  write_file "$unit" <<EOF
[Unit]
Description=Thin client: keep its boot entry first (P195)
ConditionPathExists=$state

[Service]
Type=oneshot
ExecStart=$helper

[Install]
WantedBy=multi-user.target
EOF
  run systemctl daemon-reload
  run systemctl enable thinclient-bootorder.service
fi

stage='done'; save_record
changing=0
if [ "$dry" = 1 ]; then
  say 'Dry run finished: nothing was changed. Run again without --dry-run to set it up.'
  exit 0
fi
if [ "$from_stick" = 1 ]; then
  say 'Done. Take the stick out and restart the PC: it starts the thin client after a few seconds (the menu lists the PC'"'"'s other systems).'
else
  say 'Done. Restart the PC: it starts the thin client after a few seconds (choose this PC'"'"'s system in the menu to start it).'
fi
say 'At the first start the screen shows a code: give it to the administrator, who approves the PC.'

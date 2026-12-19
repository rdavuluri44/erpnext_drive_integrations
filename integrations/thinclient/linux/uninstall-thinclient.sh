#!/bin/bash
# Remove the thin client from a Linux office PC (P195): the boot entry (and the old boot order back), the boot-time
# service, the boot files on the EFI partition and the TC_DATA partition. The Linux counterpart of
# windows/uninstall-thinclient.ps1. Run as root:   sudo bash uninstall-thinclient.sh [--dry-run] [--record FILE]
# (from the bundle's linux/ folder, or the copy the installer keeps in /var/lib/thinclient/).
# --record FILE (P218): the record to undo, when it is not /var/lib/thinclient/install.json: the stick's install mode
# passes a copy of the record it found on the PC's EFI partition (/EFI/thinclient-record), and a setup from the stick
# that fails passes its record in memory. When the record says "record_on_esp", that copy on the EFI partition is
# removed last, once everything else is undone.
# It reads the record /var/lib/thinclient/install.json and undoes only what the setup reached (its stage):
# started (nothing on the disk) -> partition -> efi -> entry -> done. TC_DATA is wiped before it is deleted (P218,
# 11 December 2026): overwritten whole with zeros up to 8 GB (2 GB by default), else each of its files overwritten
# and deleted and its first and last 64 MB zeroed. Its space is then left unallocated; no other partition is grown,
# moved or touched. Afterwards delete the PC's node on the private network's server.
# A setup made inside Windows, removed from the stick (P218, owner 11 December 2026): the stick passes a record it made
# from what it found (origin "windows"). The firmware entry is found by its loader, TC_DATA (FAT32) is wiped and
# deleted the same way, and its space stays unallocated: Linux never grows C:. When Windows' own record could be read
# ("windows_ntfs"), it is renamed install.json.removed-from-stick, so uninstall-thinclient.ps1 in Windows finishes the
# rest (C: grown back, Fast startup as it was, the scheduled task and Windows' copy of the boot entry removed).
# P296 (owner, 18 December 2026): a failure shows "The removal did not finish. Run it again to complete it." once
# something was changed, else "It did not work. Nothing was changed."; what failed, and the tools' own error output, go
# to install-errors.log beside the record, never to the screen (a dry run shows them). Progress lines say "the thin
# client's data", not TC_DATA, and name no device or folder.
# Written with AI assistance (Claude Code).
set -euo pipefail

say() { printf '[thin client] %s\n' "$*"; }
changed=0   # 1 from the first change on
errlog=''
log() {
  if [ "${dry:-0}" = 1 ] || [ -z "$errlog" ]; then local m=${*//TC_DATA/the thin client\'s data}; say "${m//TC_INSTALL/the installer stick}"; return 0; fi
  printf '%s uninstall-thinclient.sh: %s\n' "$(date +%FT%T)" "$*" >> "$errlog" 2>/dev/null || true
}
shown=0
failed_text() {
  shown=1
  if [ "$changed" = 1 ]; then say 'The removal did not finish. Run it again to complete it.'
  else say 'It did not work. Nothing was changed.'; say 'Run the installer again, or tell IT.'; fi
}
die() { log "failed: $*"; failed_text; exit 1; }
state_dir=/var/lib/thinclient
state=$state_dir/install.json
esp_type=c12a7328-f81f-11d2-ba4b-00a0c93ec93b
marker='# thinclient-desktop'
helper=/usr/local/sbin/thinclient-bootorder
unit=/etc/systemd/system/thinclient-bootorder.service

esp_record_dir=EFI/thinclient-record
dry=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) dry=1; shift ;;
    --record) [ -n "${2:-}" ] || die 'usage: sudo bash uninstall-thinclient.sh [--dry-run] [--record FILE]'
              state=$2; state_dir=$(dirname "$2"); shift 2 ;;
    *) die "unknown argument: $1 (usage: sudo bash uninstall-thinclient.sh [--dry-run] [--record FILE])" ;;
  esac
done
run() {
  if [ "$dry" = 1 ]; then printf '[dry-run] would run:'; printf ' %q' "$@"; printf '\n'; return 0; fi
  changed=1
  "$@"
}
# ---- wipe: begin (P218, 11 December 2026: nothing of the thin client stays in the freed space; tested on its own by
# tests/test_thinclient_install.py) ----
wipe_all_mb=8192   # TC_DATA up to this size is overwritten whole with zeros
wipe_edge_mb=64    # a larger one: each of its files overwritten and deleted, then its first and last 64 MB zeroed
zero_range() {     # zero_range TARGET OFFSET_BYTES LENGTH_BYTES
  run dd if=/dev/zero of="$1" bs=1M seek="$2" count="$3" oflag=seek_bytes iflag=count_bytes conv=notrunc,fsync \
    status=none
}
wipe_files() {     # wipe_files FOLDER: every file overwritten with zeros, then deleted; prints how many
  local n=0 f
  while IFS= read -r -d '' f; do
    run shred --iterations=0 --zero --remove=unlink -- "$f"
    n=$((n + 1))
  done < <(find "$1" -xdev -type f -print0)
  echo "$n"
}
wipe_partition() { # wipe_partition DISK FIRST_SECTOR LAST_SECTOR SECTOR_BYTES [FOLDER where it is mounted, if larger]
  local bytes mb edge files=0
  bytes=$(( ($3 - $2 + 1) * $4 )); mb=$(( bytes / 1048576 ))
  if [ "$mb" -le "$wipe_all_mb" ]; then
    say "Wiping the thin client's data: all of its $mb MB overwritten with zeros"
    zero_range "$1" $(( $2 * $4 )) "$bytes"
    [ "${dry:-0}" = 1 ] || say "Wiped $mb MB of the thin client's data (all of it)"
  else
    edge=$(( wipe_edge_mb * 1048576 ))
    if [ -n "${5:-}" ]; then files=$(wipe_files "$5"); fi
    say "Wiping the thin client's data ($mb MB): its first and last $wipe_edge_mb MB overwritten with zeros"
    zero_range "$1" $(( $2 * $4 )) "$edge"
    zero_range "$1" $(( ($3 + 1) * $4 - edge )) "$edge"
    [ "${dry:-0}" = 1 ] || say "Wiped $files files and $(( 2 * wipe_edge_mb )) MB of the thin client's data ($mb MB)"
  fi
}
# ---- wipe: end ----
esp_tmp=''
cleanup() { if [ -n "$esp_tmp" ]; then umount "$esp_tmp" 2>/dev/null || true; rmdir "$esp_tmp" 2>/dev/null || true; fi; }
# A command that failed (set -e) ends the script here too: the same texts, the details in the log.
finish() {
  local rc=$?
  cleanup
  if [ "$rc" -ne 0 ] && [ "$shown" = 0 ]; then log "a command failed (exit code $rc)"; failed_text; fi
}
trap finish EXIT

[ "$(id -u)" -eq 0 ] || { say 'Run as root: sudo bash uninstall-thinclient.sh'; shown=1; exit 1; }   # no log without root
if [ "$dry" = 0 ] && mkdir -p "$state_dir" 2>/dev/null; then errlog=$state_dir/install-errors.log; exec 2>> "$errlog"; fi
[ -f "$state" ] || die "No thin client set up by install-thinclient.sh on this PC ($state is missing)."
get() { sed -n 's/^ *"'"$1"'": *"\([^"]*\)".*/\1/p' "$state" | head -n1; }
# A record without a stage is a finished setup. A setup that stopped part-way has a stage, and only what that stage
# reached is undone.
stage=$(get stage); stage=${stage:-done}
order='started partition efi entry done'
index() { local i=0 s; for s in $order; do [ "$s" = "$1" ] && { echo "$i"; return; }; i=$((i + 1)); done; echo -1; }
reached() { [ "$(index "$stage")" -ge "$(index "$1")" ]; }
[ "$(index "$stage")" -ge 0 ] || die "The record has an unknown stage '$stage': nothing removed."
log "removing the thin client (setup stage: $stage)"
say 'Removing the thin client'

# ---- the boot entry, only if recorded, and the old boot order ----
entry=$(get entry)
path_is_ours() { efibootmgr -v | grep -i "^Boot$1" | grep -qi 'EFI\\thinclient\\shimx64\.efi'; }
remove=''
if [ -n "$entry" ] && command -v efibootmgr >/dev/null 2>&1 && efibootmgr | grep -qi "^Boot$entry"; then
  path_is_ours "$entry" || die "Boot entry $entry does not point at \\EFI\\thinclient\\shimx64.efi: not removed."
  remove=$entry
elif reached entry && command -v efibootmgr >/dev/null 2>&1; then
  # Also a recorded entry that is gone: the thin client renamed it "Thin Client" under a new number (15 December 2026).
  # The setup stopped between making the entry and recording its number: it is the one pointing at our loader.
  remove=$(efibootmgr -v | grep -i 'EFI\\thinclient\\shimx64\.efi' | sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\).*/\1/p' | paste -sd' ' - || true)
fi
for e in $remove; do
  say "Removing boot entry $e"
  run efibootmgr -q -b "$e" -B
done
before=$(get boot_order_before)
if [ -n "$remove" ] && [ -n "$before" ]; then
  # The old order, without entries that no longer exist, then any entry added since.
  existing=$(efibootmgr | sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\).*/\1/p' | tr 'a-f' 'A-F')
  for e in $remove; do existing=$(printf '%s\n' "$existing" | grep -vix "$e" || true); done
  new=''
  for e in $(printf '%s' "$before" | tr ',' ' '); do
    if printf '%s\n' "$existing" | grep -qix "$e"; then new=$new${new:+,}$e; fi
  done
  current=$(efibootmgr | sed -n 's/^BootOrder: *//p' | tr -d ' ')
  for e in $(printf '%s' "$current" | tr ',' ' '); do
    printf '%s\n' "$remove" | tr ' ' '\n' | grep -qix "$e" && continue
    printf '%s\n' "$new" | tr ',' '\n' | grep -qix "$e" || new=$new${new:+,}$e
  done
  if [ -n "$new" ]; then say "Restoring the boot order: $new"; run efibootmgr -q -o "$new"; fi
fi
if [ -f "$unit" ] || [ -f "$helper" ]; then
  say 'Removing the boot-order service'
  if command -v systemctl >/dev/null 2>&1; then run systemctl disable thinclient-bootorder.service 2>/dev/null || true; fi
  run rm -f "$unit" "$helper"
  if command -v systemctl >/dev/null 2>&1; then run systemctl daemon-reload || true; fi
fi

# The EFI partition: where this system mounts it, else the recorded one, mounted here.
esp_mnt=''
esp_mount() {
  [ -z "$esp_mnt" ] || return 0
  esp_dev=$(get esp)
  for m in /boot/efi /efi /boot; do
    src=$(findmnt -nvo SOURCE --mountpoint "$m" 2>/dev/null || true)
    if [ -n "$src" ] && [ "$(lsblk -ndo PARTTYPE "$src" 2>/dev/null | tr 'A-F' 'a-f')" = "$esp_type" ]; then
      esp_mnt=$m; break
    fi
  done
  if [ -z "$esp_mnt" ]; then
    [ -n "$esp_dev" ] && [ -b "$esp_dev" ] || die "The EFI partition ($esp_dev) was not found: boot files not removed; the record is kept."
    [ "$(lsblk -ndo PARTTYPE "$esp_dev" | tr 'A-F' 'a-f')" = "$esp_type" ] || die "$esp_dev is no longer an EFI system partition: not touched."
    esp_tmp=$(mktemp -d /run/thinclient-esp.XXXXXX)
    mount "$esp_dev" "$esp_tmp"; esp_mnt=$esp_tmp
  fi
}

# ---- the boot files on the EFI partition, from stage efi on ----
if reached efi; then
  esp_mount
  say 'Removing the boot files from the EFI partition'
  if [ -d "$esp_mnt/EFI/thinclient" ]; then run rm -rf "$esp_mnt/EFI/thinclient"; fi
  if [ -f "$esp_mnt/EFI/debian/grub.cfg" ] && head -n1 "$esp_mnt/EFI/debian/grub.cfg" | grep -q "^$marker"; then
    run rm -f "$esp_mnt/EFI/debian/grub.cfg"
    if [ -z "$(ls -A "$esp_mnt/EFI/debian" 2>/dev/null)" ]; then run rmdir "$esp_mnt/EFI/debian"; fi
  fi
  # P223: systemd-boot's settings and our entries on the EFI partition (only ours: their first line is our mark)
  for f in "$esp_mnt/loader/loader.conf" "$esp_mnt"/loader/entries/tc-*.conf; do
    if [ -f "$f" ] && head -n1 "$f" | grep -q '^# thinclient-sdboot'; then run rm -f "$f"; fi
  done
  for d in "$esp_mnt/loader/entries" "$esp_mnt/loader"; do
    if [ -d "$d" ] && [ -z "$(ls -A "$d" 2>/dev/null)" ]; then run rmdir "$d"; fi
  done
  run sync
fi

# ---- the TC_DATA partition, only if recorded: by its number and start sector, and its label checked ----
disk=$(get disk) partnum=$(get partition_number) start=$(get partition_start)
if reached partition && [ -n "$disk" ] && [ -n "$partnum" ] && [ -n "$start" ]; then
  first=$(sgdisk -i "$partnum" "$disk" 2>/dev/null | sed -n 's/^First sector: *\([0-9]*\).*/\1/p' || true)
  if [ -z "$first" ]; then
    log "no partition $partnum on $disk: the setup stopped before making it"
  elif [ "$first" != "$start" ]; then
    die "Partition $partnum on $disk starts at sector $first, not at the recorded $start: not removed."
  else
    part=''
    for p in /sys/block/"$(basename "$(readlink -f "$disk")")"/*/partition; do
      if [ -f "$p" ] && [ "$(cat "$p")" = "$partnum" ]; then part=/dev/$(basename "$(dirname "$p")"); fi
    done
    if [ -n "$part" ]; then
      label=$(blkid -s LABEL -o value "$part" 2>/dev/null || true)
      # A setup that stopped before the format leaves a partition with no label: still ours, at the recorded place.
      [ -z "$label" ] || [ "$label" = TC_DATA ] || die "The partition at the recorded place is '$label', not TC_DATA: not removed."
      for m in $(findmnt -nro TARGET -S "$part" 2>/dev/null || true); do run umount "$m"; done
    else
      name=$(sgdisk -i "$partnum" "$disk" 2>/dev/null | sed -n "s/^Partition name: *'\(.*\)'.*/\1/p" || true)
      [ -z "$name" ] || [ "$name" = TC_DATA ] || die "Partition $partnum on $disk is named '$name', not TC_DATA: not removed."
    fi
    # Wiped before it is deleted (P218): nothing of the thin client (vault file, Wi-Fi name, logs) stays in the space.
    last=$(sgdisk -i "$partnum" "$disk" 2>/dev/null | sed -n 's/^Last sector: *\([0-9]*\).*/\1/p' || true)
    [ -n "$last" ] && [ "$last" -ge "$first" ] || die "Partition $partnum on $disk has no readable end: not wiped, not removed."
    sector=$(blockdev --getss "$disk" 2>/dev/null || echo 512)
    files_at=''
    if [ -n "$part" ] && [ $(( (last - first + 1) * sector / 1048576 )) -gt "$wipe_all_mb" ] && [ "$dry" = 0 ]; then
      files_at=$(mktemp -d /run/thinclient-wipe.XXXXXX)
      mount "$part" "$files_at" 2>/dev/null || { say "The thin client's data could not be mounted: only its first and last part are wiped"; rmdir "$files_at"; files_at=''; }
    fi
    wipe_partition "$disk" "$first" "$last" "$sector" "$files_at"
    if [ -n "$files_at" ]; then umount "$files_at"; rmdir "$files_at"; fi
    run sync
    say "Removing the thin client's data; its space stays unallocated"
    run sgdisk -d "$partnum" "$disk"
    run partx -d --nr "$partnum" "$disk" 2>/dev/null || true
  fi
fi

# ---- the desks' disks (TC_DESKS, P281; next to Windows since 20 December 2026): made by the thin client itself, in
# free space on the same disk; found by their GPT name and Linux type only; their space stays unallocated ----
if reached partition && [ -n "$disk" ]; then
  while read -r dn; do
    [ -n "$dn" ] || continue
    dname=$(sgdisk -i "$dn" "$disk" 2>/dev/null | sed -n "s/^Partition name: *'\(.*\)'.*/\1/p" || true)
    dtype=$(sgdisk -i "$dn" "$disk" 2>/dev/null | sed -n 's/^Partition GUID code: *\([0-9A-Fa-f-]*\).*/\1/p' || true)
    [ "$dname" = TC_DESKS ] && [ "${dtype^^}" = 0FC63DAF-8483-4772-8E79-3D69D8477DE4 ] || continue
    log "removing the desks' disks (TC_DESKS, partition $dn); their space stays unallocated"
    run sgdisk -d "$dn" "$disk"
    run partx -d --nr "$dn" "$disk" 2>/dev/null || true
  done < <(sgdisk -p "$disk" 2>/dev/null | awk '$1 ~ /^[0-9]+$/ { print $1 }')
fi

# ---- the copy of the record on the EFI partition (a setup made from the stick, P218), last ----
if [ "$(get record_on_esp)" = yes ]; then
  esp_mount
  if [ -d "$esp_mnt/$esp_record_dir" ]; then
    say "Removing the setup's record from the EFI partition"
    run rm -rf "${esp_mnt:?}/$esp_record_dir"
    run sync
  fi
fi

# ---- a setup made inside Windows (removed from the stick): Windows' own record marked, so Windows finishes ----
origin=$(get origin)
win_ntfs=$(get windows_ntfs)
win_marked=no
if [ "$origin" = windows ] && [ -n "$win_ntfs" ] && [ -b "$win_ntfs" ] && [ "$dry" = 0 ]; then
  ntfs_mnt=$(mktemp -d /run/thinclient-ntfs.XXXXXX)
  # ntfs3 refuses to write to a volume Windows left hibernated or unclean: then nothing is written there.
  if mount -t ntfs3 "$win_ntfs" "$ntfs_mnt" 2>/dev/null; then
    rec_win="$ntfs_mnt/ProgramData/ThinClient/install.json"
    if [ -f "$rec_win" ] && mv "$rec_win" "$rec_win.removed-from-stick" 2>/dev/null; then win_marked=yes; fi
    sync; umount "$ntfs_mnt" || true
  fi
  rmdir "$ntfs_mnt" 2>/dev/null || true
fi

if [ "$dry" = 1 ]; then say 'Dry run finished: nothing was changed.'; exit 0; fi
rm -f "$state" "$state_dir/uninstall-thinclient.sh"
rmdir "$state_dir" 2>/dev/null || true
if [ "$origin" = windows ]; then
  say 'Done. The PC starts Windows as before. The space of the thin client'"'"'s data stays unallocated, and Fast startup is left as it is.'
  if [ "$win_marked" = yes ]; then
    say 'To give the space back to C: and set Fast startup back: start Windows, open the installer stick and'
    say 'run uninstall-thinclient.ps1 as administrator (it finishes what Windows has to do itself).'
  else
    say 'To give the space back to C:: in Windows open Disk Management, right-click C: and choose "Extend Volume".'
    say 'Windows'"'"' own record could not be reached (BitLocker, or Windows was not shut down fully): if'
    say 'uninstall-thinclient.ps1 is run in Windows, it may say the setup is still there; it then removes what is left.'
  fi
  say 'Delete the PC'"'"'s node on the private network server.'
elif [ "$origin" = linux ] && [ "$state" != /var/lib/thinclient/install.json ]; then
  say 'Done. The PC starts its own system as before. Delete its node on the private network server.'
  say 'This setup was made inside the PC'"'"'s Linux: there, sudo bash uninstall-thinclient.sh (from the installer'
  say 'stick) clears what is left inside that Linux (its record and the boot-order service).'
elif reached entry; then
  say 'Done. The PC starts its own system as before. Delete its node on the private network server.'
else
  say 'Done. The part-way setup is undone; the PC is as it was.'
fi

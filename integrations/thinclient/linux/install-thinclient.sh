#!/bin/bash
# Set up the thin client on a Linux office PC, without a stick (P195; owner, 7 December 2026: "in the uefi boot, pl add
# instructions for linux systems too"). The Linux counterpart of windows/install-thinclient.ps1.
#
# Run as root from the bundle folder:   sudo bash linux/install-thinclient.sh [--dry-run] [--sums-sha256 HEX]
#                                                                          [--disk /dev/DISK] [--partition-mb N]
#                                                                          [--from-stick] [--upgrade|--remove]
#                                                                          [--record FILE]
#  1. Checks (nothing changes yet): root, UEFI, the bundle against SHA256SUMS (and SHA256SUMS against the published
#     fingerprint when --sums-sha256 is given), the EFI system partition, no Debian boot menu of another system on it,
#     and enough UNALLOCATED space on the disk. It never shrinks, resizes or moves a partition: with no free space it
#     stops and says how to make some.
#  2. A record (/var/lib/thinclient/install.json) is written before the disk changes and updated at every step
#     (started -> partition -> efi -> entry -> done). If a step fails, uninstall-thinclient.sh undoes what was made.
#  3. Makes one FAT32 partition, label TC_DATA (default 4096 MB since P222, 1024 to 8192), in the free space. It holds
#     the system files (two versions: the one in use and the next) and the node's vault file. GPT attributes 62 and 63
#     are set (hidden, no automount), as on Windows. Without --partition-mb, a disk with room for 2048 MB but not for
#     4096 MB gets 2048 MB, and the script says so.
#  4. Copies Debian's Microsoft-signed shim and signed grub to the EFI partition (/EFI/thinclient, the menu in
#     /EFI/debian/grub.cfg), so Secure Boot stays on. The menu finds this PC's other systems by itself at each start
#     (P218): Windows, this Linux and any other.
#  5. Adds a firmware boot entry ("Thin Client") first in BootOrder, the old order after it; a small boot-time service
#     puts it first again if a system update moves it.
# --dry-run prints every step and changes nothing. Undo everything with uninstall-thinclient.sh.
# --from-stick (P218): run by the stick's install mode (thinclient-install), from the stick's own system, not from a
# system installed on the PC. --disk is then required and may not be the stick; the record is kept in memory and on the
# PC's EFI partition (/EFI/thinclient-record/install.json), where the stick's "Remove from this PC" finds it; no
# boot-order service is made (there is no system of ours on the PC to run it); only the target disk is checked for a
# TC_DATA partition (the stick has its own).
# A PC that already has the thin client (P218, owner 11 December 2026: "if that pc happens to have thinclient already,
# it can compare the two and give a choice if the use wants to upgrade or remove"): the script shows
#     Installed: <version> · This bundle: <version>   1 Upgrade   2 Remove   3 Cancel
# and does what is chosen. --upgrade or --remove choose without asking (the stick's install mode passes the choice it
# asked for, and --record with the record it found on the PC). Upgrade writes the new system into the slot that is
# not in use on TC_DATA, replaces the boot files and the menu, and makes the new version the next start's trial (if it
# does not start twice, the version before starts again); the vault, so the PC's approval and saved Wi-Fi, stays.
# A TC_DATA smaller than 4096 MB is grown at an upgrade when the space right after it is unallocated (ext4 only);
# otherwise it keeps its size and the script says so. Remove asks for REMOVE typed and runs uninstall-thinclient.sh.
# Every setup keeps a copy of its record on the PC's EFI partition (/EFI/thinclient-record/install.json), where the
# stick finds it.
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
# The firmware boot entry's name: always "Thin Client" (owner, 15 December 2026), whatever the bundle's boot-name says
# (P206 named it by the profile's brand_name until then).
entry_label='Thin Client'
printf '%s' "$entry_label" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$' || { echo "boot-name: not a boot name" >&2; exit 1; }
helper=/usr/local/sbin/thinclient-bootorder
unit=/etc/systemd/system/thinclient-bootorder.service
esp_record_dir=EFI/thinclient-record   # P218: the record on the PC's EFI partition, for a setup made from the stick

partition_default=4096   # P222 (owner, 11 December 2026): room for two versions as the system grows
partition_floor=2048     # without --partition-mb, a disk without room for the default gets this, and is told so
grow_to_mb=4096          # an upgrade grows a smaller TC_DATA to this when the space right after it is free
dry=0 sums_expected='' disk='' partition_mb=$partition_default partition_given=0 from_stick=0 action='' given_record=''
usage() { sed -n '5,8p' "$0" | sed 's/^# \{0,1\}//'; }
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) dry=1; shift ;;
    --sums-sha256) sums_expected=${2:-}; shift 2 || { usage; exit 2; } ;;
    --disk) disk=${2:-}; shift 2 || { usage; exit 2; } ;;
    --partition-mb) partition_mb=${2:-}; partition_given=1; shift 2 || { usage; exit 2; } ;;
    --from-stick) from_stick=1; shift ;;
    --upgrade) action=upgrade; shift ;;
    --remove) action=remove; shift ;;
    --record) given_record=${2:-}; shift 2 || { usage; exit 2; } ;;
    -h|--help) usage; exit 0 ;;
    *) say "unknown argument: $1"; usage; exit 2 ;;
  esac
done
# Every setup keeps a copy of its record on the EFI partition (P218, 11 December 2026: the stick finds setups made
# inside Linux and Windows too), with where it came from.
rec_esp=yes origin=linux
if [ "$from_stick" = 1 ]; then state_dir=/run/thinclient-install; state=$state_dir/install.json; origin=stick; fi
if [ -n "$given_record" ]; then
  [ -f "$given_record" ] || { say "--record: $given_record is missing"; exit 2; }
  [ -n "$action" ] || { say '--record goes with --upgrade or --remove'; exit 2; }
fi
[ -z "$action" ] || [ "$dry" = 0 ] || { say '--upgrade and --remove have no dry run'; exit 2; }

changing=0      # 1 once the disk may have changed: a failure then runs the uninstall
# P296 (owner, 18 December 2026): a failure shows one agreed text, true for where the script was ($phase); what failed
# goes to install-errors.log beside the record (/var/lib/thinclient, or /run/thinclient-install from the stick), with
# the tools' own error output, never to the screen. A dry run shows its details on the screen, as all of its steps.
#   check    nothing has changed yet                  It did not work. Nothing was changed.
#   setup    the record is written; a failure is undone  the same once the undo finished; else the removal's text
#   upgrade  the version in use stays until the end   The update did not finish. The thin client still starts its previous version.
#   (a removal: uninstall-thinclient.sh shows its own: The removal did not finish. Run it again to complete it.)
phase=check
fail_text='It did not work. Nothing was changed.'
update_fail_text='The update did not finish. The thin client still starts its previous version.'
remove_fail_text='The removal did not finish. Run it again to complete it.'
hint='Run the installer again, or tell IT.'   # the next step after the general and the update text (owner, 18 Dec)
errlog=$state_dir/install-errors.log
log() {
  if [ "$dry" = 1 ]; then local m=${*//TC_DATA/the thin client\'s data}; say "${m//TC_INSTALL/the installer stick}"; return 0; fi
  { mkdir -p "$state_dir" && printf '%s install-thinclient.sh: %s\n' "$(date +%FT%T)" "$*" >> "$errlog"; } 2>/dev/null || true
}
tc_mnt='' esp_tmp='' menu=''
cleanup() {
  if [ -n "$menu" ]; then rm -f "$menu"; fi
  if [ -n "$tc_mnt" ]; then umount "$tc_mnt" 2>/dev/null || true; rmdir "$tc_mnt" 2>/dev/null || true; tc_mnt=''; fi
  if [ -n "$esp_tmp" ]; then umount "$esp_tmp" 2>/dev/null || true; rmdir "$esp_tmp" 2>/dev/null || true; esp_tmp=''; fi
}
fail() {
  trap - ERR INT TERM
  log "failed ($phase, stage ${stage:-none}): $*"
  local text=$fail_text
  if [ "$changing" = 1 ]; then
    # Undone at once; the undo's own lines go to the log.
    cleanup
    if ! bash "$here/uninstall-thinclient.sh" --record "$state" >> "$errlog" 2>&1; then
      log "the undo did not finish; the record is kept in $state"
      text=$remove_fail_text
    fi
  elif [ "$phase" = upgrade ]; then
    text=$update_fail_text
  fi
  cleanup
  say "$text"
  [ "$text" = "$remove_fail_text" ] || say "$hint"
  exit 1
}
trap 'fail "A command failed (line $LINENO)."' ERR
trap 'fail "Stopped."' INT TERM
trap cleanup EXIT

# run: carry out one change, or with --dry-run only print it. The tool's own output goes to the log, never to the
# screen (owner, 19 December 2026: the stick's install screen showed the partition tool's "Warning: The kernel is still
# using the old partition table" and "The operation has completed successfully."); its error output is there already.
run() {
  if [ "$dry" = 1 ]; then printf '[dry-run] would run:'; printf ' %q' "$@"; printf '\n'; return 0; fi
  "$@" >> "$errlog"
}
# write_file PATH: write standard input to PATH (or, with --dry-run, say so).
write_file() {
  if [ "$dry" = 1 ]; then say "[dry-run] would write $1"; cat >/dev/null; return 0; fi
  cat > "$1"
}

# ---- a PC that already has the thin client (P218, owner 11 December 2026): Upgrade, Remove or Cancel ----
# ---- record and boot state helpers: begin (tested on their own by tests/test_thinclient_install.py) ----
# rget FILE KEY: a value of our record (one "key": "value" per line); rset FILE KEY VALUE: set one, the others kept.
rget() { sed -n 's/^ *"'"$2"'": *"\([^"]*\)".*/\1/p' "$1" | head -n1; }
rset() {
  local file=$1 key=$2 value=$3 out='' k v found=0 line
  while IFS= read -r line; do
    if [[ $line =~ ^\ *\"([A-Za-z_]+)\":\ *\"([^\"]*)\" ]]; then
      k=${BASH_REMATCH[1]} v=${BASH_REMATCH[2]}
      if [ "$k" = "$key" ]; then v=$value; found=1; fi
      out+="  \"$k\": \"$v\","$'\n'
    fi
  done < "$file"
  [ "$found" = 1 ] || out+="  \"$key\": \"$value\","$'\n'
  printf '{\n%s\n}\n' "${out%,$'\n'}" > "$file.tmp"
  mv "$file.tmp" "$file"
}
# grub's state file: exactly 1024 bytes, "key=value" lines after a header, padded with '#'. genv_set keeps every
# other key (the menu's wait and default line too).
genv_get() { head -c 1024 "$1" 2>/dev/null | sed -n "s/^$2=//p" | head -n1; }
genv_set() {
  local file=$1 k v i found lines=()
  shift
  if [ -f "$file" ]; then
    mapfile -t lines < <(head -c 1024 "$file" | sed -n '2,$p' | grep -E '^[A-Za-z_][A-Za-z0-9_]*=' || true)
  fi
  while [ $# -ge 2 ]; do
    k=$1 v=$2 found=0; shift 2
    for i in "${!lines[@]}"; do
      if [ "${lines[$i]%%=*}" = "$k" ]; then lines[i]="$k=$v"; found=1; fi
    done
    [ "$found" = 1 ] || lines+=("$k=$v")
  done
  { printf '# GRUB Environment Block\n'; [ "${#lines[@]}" -eq 0 ] || printf '%s\n' "${lines[@]}"; } > "$file.new"
  [ "$(stat -c %s "$file.new")" -le 1024 ] || fail 'The boot state is too large.'
  { cat "$file.new"; head -c 1024 /dev/zero | tr '\0' '#'; } | head -c 1024 > "$file.tmp"
  rm -f "$file.new"
  mv "$file.tmp" "$file"
  sync
}
# ---- record and boot state helpers: end ----
# The TC_DATA partition a record names: by its number and start sector, its label checked.
record_part() {
  local rec=$1 d pn st first p part='' label
  d=$(rget "$rec" disk) pn=$(rget "$rec" partition_number) st=$(rget "$rec" partition_start)
  [ -n "$d" ] && [ -n "$pn" ] && [ -n "$st" ] || fail 'The record does not say where TC_DATA is: not touched.'
  first=$(sgdisk -i "$pn" "$d" 2>/dev/null | sed -n 's/^First sector: *\([0-9]*\).*/\1/p' || true)
  [ "$first" = "$st" ] || fail "Partition $pn on $d does not start at the recorded sector $st: not touched."
  for p in /sys/block/"$(basename "$(readlink -f "$d")")"/*/partition; do
    if [ -f "$p" ] && [ "$(cat "$p")" = "$pn" ]; then part=/dev/$(basename "$(dirname "$p")"); fi
  done
  [ -n "$part" ] && [ -b "$part" ] || fail "Partition $pn on $d is not visible: not touched."
  label=$(blkid -s LABEL -o value "$part" 2>/dev/null || true)
  [ "$label" = TC_DATA ] || fail "The partition at the recorded place is '$label', not TC_DATA: not touched."
  printf '%s\n' "$part"
}
# P222: a TC_DATA smaller than grow_to_mb grows at an upgrade, only into unallocated space right after it, and only
# an ext4 one (a FAT32 TC_DATA was made by Windows: install.cmd there grows it). Otherwise it keeps its size.
grow_tc_data() {
  local rec=$1 part=$2 d pn st last ss size_mb next s want fs guid rc=0
  d=$(rget "$rec" disk) pn=$(rget "$rec" partition_number) st=$(rget "$rec" partition_start)
  ss=$(blockdev --getss "$d")
  last=$(sgdisk -i "$pn" "$d" | sed -n 's/^Last sector: *\([0-9]*\).*/\1/p')
  size_mb=$(( (last - st + 1) * ss / 1048576 ))
  [ "$size_mb" -lt $((grow_to_mb - 64)) ] || return 0
  fs=$(blkid -s TYPE -o value "$part" 2>/dev/null || true)
  if [ "$fs" != ext4 ]; then
    say "The thin client's data is $size_mb MB and keeps its size: it was made by Windows (install.cmd there makes it $grow_to_mb MB)."
    return 0
  fi
  next=$(( $(sgdisk -E "$d" | tail -n1) + 1 ))
  while read -r s; do
    if [ "$s" -gt "$last" ] && [ "$s" -lt "$next" ]; then next=$s; fi
  done < <(sgdisk -p "$d" | awk '$1 ~ /^[0-9]+$/ && $2 ~ /^[0-9]+$/ { print $2 }')
  want=$(( st + grow_to_mb * 1048576 / ss - 1 ))
  if [ "$want" -ge "$next" ]; then
    say "The thin client's data is $size_mb MB and keeps its size: the space right after it is not free. It holds two versions of today's size."
    return 0
  fi
  guid=$(sgdisk -i "$pn" "$d" | sed -n 's/^Partition unique GUID: *//p')
  say "Growing the thin client's data from $size_mb MB to $grow_to_mb MB into the unallocated space right after it"
  run sgdisk -d "$pn" -n "$pn:$st:$want" -t "$pn:8300" -c "$pn:TC_DATA" -u "$pn:$guid" -A "$pn:set:62" -A "$pn:set:63" "$d" >/dev/null
  partx -u --nr "$pn" "$d" 2>/dev/null || true
  udevadm settle 2>/dev/null || true
  e2fsck -f -y "$part" >/dev/null 2>&1 || rc=$?
  [ "$rc" -le 1 ] || fail "TC_DATA's file system check ended with code $rc: not grown further; the PC still starts the version it has."
  resize2fs "$part" >/dev/null 2>&1 || fail 'TC_DATA could not be grown (resize2fs); the PC still starts the version it has.'
  rset "$rec" partition_mb "$grow_to_mb"
}
upgrade_setup() {
  local rec=$1 part v_inst good idle dir need free uuid e order rest f want have stages moving gname gdir
  v_inst=$(rget "$rec" version)
  part=$(record_part "$rec")
  grow_tc_data "$rec" "$part"
  tc_mnt=$(mktemp -d /run/thinclient-data.XXXXXX)
  mount "$part" "$tc_mnt"
  good=$(genv_get "$tc_mnt/grubenv" slot)
  [ "$good" = B ] || good=A
  # P296 follow-up (owner, 18 December 2026): the version in use is the one the good slot holds, not the record's (a
  # version whose trial fell back sits in the other slot and is written again there).
  v_inst=$(genv_get "$tc_mnt/grubenv" "version_${good,,}"); v_inst=${v_inst:-$(rget "$rec" version)}
  if [ "$(genv_get "$tc_mnt/grubenv" "version_${good,,}")" = "$version" ]; then
    say "This PC already runs version $version: nothing to do."
    [ "$(rget "$rec" version)" = "$version" ] || rset "$rec" version "$version"   # the record matches what starts
    return 0
  fi
  idle=A; [ "$good" = B ] || idle=B
  dir=live; [ "$idle" = A ] || dir=live-b
  need=$(du -sbc "$bundle/live" | tail -n1 | cut -f1)
  free=$(df -PB1 "$tc_mnt" | awk 'NR == 2 { print $4 }')
  if [ -d "$tc_mnt/$dir" ]; then free=$(( free + $(du -sb "$tc_mnt/$dir" | cut -f1) )); fi
  [ "$free" -ge $(( need + need / 20 )) ] ||
    fail "TC_DATA has no room for a second version ($(( free / 1048576 )) MB free, $(( need / 1048576 )) MB needed): remove the thin client and set it up again (a new setup gets $partition_default MB)."
  say "Copying version $version into slot $idle; the version in use (${v_inst:-?}, slot $good) stays as the way back"
  rm -rf "${tc_mnt:?}/$dir"
  mkdir "$tc_mnt/$dir"
  cp "$bundle/live/vmlinuz" "$bundle/live/initrd.img" "$bundle/live/filesystem.squashfs" "$tc_mnt/$dir/"
  printf '%s\n' "$version" > "$tc_mnt/$dir/version"
  if [ -f "$bundle/live/short-version" ]; then cp "$bundle/live/short-version" "$tc_mnt/$dir/"; fi   # P296 follow-up
  sync
  for f in vmlinuz initrd.img filesystem.squashfs; do
    want=$(sed -n "s/^\([0-9a-fA-F]\{64\}\) [ *]live\/$f\$/\1/p" "$bundle/SHA256SUMS" | tr 'A-F' 'a-f')
    have=$(sha256sum "$tc_mnt/$dir/$f" | cut -d' ' -f1)
    [ -n "$want" ] && [ "$have" = "$want" ] || fail "The copy of $f on TC_DATA does not match the bundle: the PC still starts the version it has."
  done
  # A PC set up before the slots: its system is in /live (slot A).
  [ -n "$(genv_get "$tc_mnt/grubenv" slot)" ] || genv_set "$tc_mnt/grubenv" slot A version_a "$v_inst"
  uuid=$(blkid -s UUID -o value "$part")
  [ -n "$uuid" ] || fail "Could not read the ID of $part."
  if debian_menu_is_other; then fail 'The EFI partition has a Debian boot menu that is not ours: not touched.'; fi
  if sdboot_is_other; then fail 'The EFI partition has systemd-boot settings that are not ours (/loader/loader.conf): not touched.'; fi
  # P223: systemd-boot as shim's second stage, its menu written first. A PC that started GRUB until now keeps it as one
  # more line (the way back) until systemd-boot has started it once; its first start through systemd-boot is a trial.
  # A TC_DATA that is not FAT32 (set up inside Linux before P223) keeps GRUB: systemd-boot cannot read ext4.
  stages='shimx64.efi mmx64.efi grubx64.efi'
  if [ "$(blkid -s TYPE -o value "$part" 2>/dev/null)" = vfat ]; then
    moving=no
    grep -aq '\.sdmagic' "$esp_mnt/EFI/thinclient/grubx64.efi" 2>/dev/null || moving=yes
    say "Writing systemd-boot's menu (its settings on the EFI partition, its lines on the thin client's data)"
    mkdir -p "$tc_mnt/loader/entries" "$esp_mnt/loader/entries"
    rm -f "$tc_mnt"/loader/entries/tc-*.conf
    if [ "$moving" = yes ]; then gname="tc-z1-good-$good+2-0.conf"; else gname="tc-z1-good-$good.conf"; fi
    gdir=live; [ "$good" = A ] || gdir=live-b
    sd_entry "$good" "$uuid" "$(genv_get "$tc_mnt/grubenv" "version_${good,,}")" "$(sd_title "$tc_mnt/$gdir")" > "$tc_mnt/loader/entries/$gname"
    sd_entry "$idle" "$uuid" "$version" "$(sd_title "$bundle/live")" > "$tc_mnt/loader/entries/tc-z2-trial-$idle+2-0.conf"   # P296: the same words
    sd_tools "$good" "$uuid" "$tc_mnt/loader/entries"   # P313 follow-up: the tools start the good slot, as sd_sync's
    cp "$bundle/efi/loader.conf" "$esp_mnt/loader/loader.conf"
    # P249: Windows' line (systemd-boot's own lines are off); a bundle from before P249 has none
    for f in "$bundle"/efi/esp-entries/tc-*.conf; do if [ -f "$f" ]; then cp "$f" "$esp_mnt/loader/entries/"; fi; done
    if [ "$moving" = yes ]; then
      mkdir -p "$esp_mnt/EFI/thinclient/grub"
      cp "$esp_mnt/EFI/thinclient/grubx64.efi" "$esp_mnt/EFI/thinclient/grub/grubx64.efi"
      printf '# thinclient-sdboot\ntitle %s\nefi /EFI/thinclient/grub/grubx64.efi\n' \
        "$(sed -n 's/^title //p' "$bundle/efi/entries/tc-z1-good-A.conf")" > "$esp_mnt/loader/entries/tc-z0-grub.conf"
      genv_set "$tc_mnt/grubenv" sdboot trial
    fi
    run sgdisk -t "$(rget "$rec" partition_number):ea00" "$(rget "$rec" disk)" >/dev/null
  else
    stages='shimx64.efi mmx64.efi'
    say "The thin client's data is not FAT32 (set up inside Linux before P223): GRUB stays; systemd-boot cannot read it"
  fi
  say 'Replacing the boot files and the menu on the EFI partition'
  mkdir -p "$esp_mnt/EFI/thinclient" "$esp_mnt/EFI/debian"
  for f in $stages; do
    cp "$bundle/efi/$f" "$esp_mnt/EFI/thinclient/$f.new"
    mv "$esp_mnt/EFI/thinclient/$f.new" "$esp_mnt/EFI/thinclient/$f"
  done
  sed "s/@DATA_UUID@/$uuid/g" "$bundle/efi/grub.cfg" > "$esp_mnt/EFI/debian/grub.cfg.new"
  mv "$esp_mnt/EFI/debian/grub.cfg.new" "$esp_mnt/EFI/debian/grub.cfg"
  sync
  # The firmware's boot entry: ours first (made again if a firmware reset or Windows removed it).
  e=$(efibootmgr -v | grep -i 'EFI\\thinclient\\shimx64\.efi' | sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\).*/\1/p' | head -n1 || true)
  if [ -z "$e" ]; then
    say 'The boot entry was gone: making it again'
    run efibootmgr -q -c -d "$esp_disk" -p "$esp_part" -L "$entry_label" -l "$loader"
    e=$(efibootmgr -v | grep -i 'EFI\\thinclient\\shimx64\.efi' | sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\).*/\1/p' | head -n1 || true)
    [ -n "$e" ] || fail 'efibootmgr did not make the boot entry.'
  fi
  order=$(efibootmgr | sed -n 's/^BootOrder: *//p' | tr -d ' ')
  rest=$(printf '%s\n' "$order" | tr ',' '\n' | grep -vix "$e" | paste -sd, - || true)
  run efibootmgr -q -o "$e${rest:+,$rest}" || fail 'efibootmgr could not put the thin client first in the boot order.'
  # Last: the trial. Until this is written, the PC starts the version it had.
  genv_set "$tc_mnt/grubenv" trial "$idle" tries 2 "version_${idle,,}" "$version"
  umount "$tc_mnt"; rmdir "$tc_mnt"; tc_mnt=''
  rset "$rec" upgraded_from "${v_inst:-}"
  rset "$rec" upgraded "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  rset "$rec" version "$version"
  rset "$rec" data_uuid "$uuid"
  [ "$(rget "$rec" origin)" = windows ] || [ "$(rget "$rec" entry)" = "$e" ] || rset "$rec" entry "$e"
  if [ "$(rget "$rec" record_on_esp)" = yes ] || [ "$(rget "$rec" origin)" != windows ]; then
    rset "$rec" record_on_esp yes
    mkdir -p "$esp_mnt/$esp_record_dir"
    cp "$rec" "$esp_mnt/$esp_record_dir/install.json.tmp"
    mv "$esp_mnt/$esp_record_dir/install.json.tmp" "$esp_mnt/$esp_record_dir/install.json"
    sync
  fi
  say "Done. Restart the PC: it starts version $version. If it does not start twice, it goes back to the version before by itself."
  say 'No new approval is needed: the PC keeps its vault and its saved Wi-Fi.'
}
existing_setup() {
  local rec=$1 v_inst stage_was choice word
  v_inst=$(rget "$rec" version)
  stage_was=$(rget "$rec" stage)
  # P296 (owner, 18 December 2026): a setup that stopped part-way gets only this, and is never upgraded.
  if [ -n "$stage_was" ] && [ "$stage_was" != done ]; then
    echo
    say "The thin client's setup on this PC stopped part-way. It has to be removed before it can be set up again."
    [ "$action" != upgrade ] || fail '--upgrade: the setup on this PC stopped part-way; it can only be removed.'
    if [ -z "$action" ]; then
      say '  1. Remove (the PC starts its own system as before)'
      say '  2. Cancel'
      if [ "$dry" = 1 ]; then say 'Stopped. Nothing was changed.'; return 0; fi
      printf 'Type 1 or 2: '
      read -r choice < /dev/tty || choice=2
      [ "$choice" = 1 ] || { say 'Stopped. Nothing was changed.'; return 0; }
    fi
    cleanup
    bash "$here/uninstall-thinclient.sh" --record "$rec" || return 1   # it shows its own failure text
    return 0
  fi
  echo
  say 'The thin client is already on this PC.'
  say "  Installed: ${v_inst:-unknown} · This bundle: $version"
  if [ -z "$action" ]; then
    if [ "$dry" = 1 ]; then say 'Dry run: this would offer 1 Upgrade, 2 Remove, 3 Cancel. Nothing was changed.'; return 0; fi
    say '  1. Upgrade (keeps the PC'"'"'s approval and its saved Wi-Fi)'
    say '  2. Remove (the PC starts its own system as before)'
    say '  3. Cancel'
    printf 'Type 1, 2 or 3: '
    read -r choice < /dev/tty || choice=3
    case "$choice" in
      1) action=upgrade ;;
      2) action=remove ;;
      *) say 'Stopped. Nothing was changed.'; return 0 ;;
    esac
    if [ "$action" = remove ]; then
      printf 'Type REMOVE (capital letters) to go ahead, or press Enter to stop: '
      read -r word < /dev/tty || word=''
      [ "$word" = REMOVE ] || { say 'Stopped. Nothing was changed.'; return 0; }
    fi
  fi
  if [ "$action" = upgrade ]; then
    phase=upgrade
    upgrade_setup "$rec"
  else
    cleanup
    bash "$here/uninstall-thinclient.sh" --record "$rec" || return 1   # it shows its own failure text
  fi
}

# ---- 1. checks (nothing changes yet) ----
[ "$(id -u)" -eq 0 ] || { say 'Run as root: sudo bash linux/install-thinclient.sh'; exit 1; }   # no log without root
# P296: the tools' own error output goes to the log, not to the screen (a dry run keeps it on the screen).
if [ "$dry" = 0 ]; then mkdir -p "$state_dir"; exec 2>> "$errlog"; fi
[ -d /sys/firmware/efi ] || fail 'This PC starts in legacy BIOS mode (no /sys/firmware/efi): the thin client needs UEFI. Use a stick.'
existing=''
if [ -n "$given_record" ]; then existing=$given_record; elif [ -e "$state" ]; then existing=$state; fi
[ -n "$existing" ] || [ -z "$action" ] || fail "--$action: no thin client set up on this PC ($state is missing)."
case "$partition_mb" in ''|*[!0-9]*) fail '--partition-mb: a whole number from 1024 to 8192' ;; esac
[ "$partition_mb" -ge 1024 ] && [ "$partition_mb" -le 8192 ] || fail '--partition-mb: 1024 to 8192'
if [ -n "$sums_expected" ]; then
  printf '%s' "$sums_expected" | grep -Eqx '[0-9a-fA-F]{64}' || fail '--sums-sha256: 64 hexadecimal characters'
fi
for tool in sha256sum sgdisk efibootmgr mkfs.vfat partx blkid lsblk findmnt blockdev mount umount dd; do
  command -v "$tool" >/dev/null 2>&1 || fail "$tool is missing (Debian/Ubuntu: apt install gdisk efibootmgr dosfstools e2fsprogs util-linux)"
done
[ "$dry" = 1 ] && say 'Dry run: every step is shown, nothing is changed.'
# A TC_DATA on a disk that also carries TC_INSTALL belongs to a thin-client stick (the one this runs from, or another
# one plugged in), not to this PC: only the others mean the thin client is already set up here.
pc_tc_data() {
  local p pd
  for p in $(blkid -t LABEL=TC_DATA -o device 2>/dev/null); do
    pd=$(lsblk -ndo PKNAME "$p" 2>/dev/null || true)
    if [ -n "$pd" ] && lsblk -nro LABEL "/dev/$pd" 2>/dev/null | grep -qx TC_INSTALL; then continue; fi
    echo "$p"
    return 0
  done
  return 1
}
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
elif [ "$from_stick" = 1 ] && [ "$dry" = 0 ]; then
  # Owner, 19 December 2026: not shown on the stick's own install screen; it goes to the log.
  log "SHA-256 of SHA256SUMS: $sums"
else
  say "SHA-256 of SHA256SUMS: $sums. Compare it with the release record, or run again with --sums-sha256 <fingerprint>."
fi
say 'Checking the bundle against SHA256SUMS'
# The check's own lines (which file failed) go to the log; a dry run keeps them on the screen.
(cd "$bundle" && if [ "$dry" = 1 ]; then sha256sum --quiet --strict -c SHA256SUMS; else sha256sum --quiet --strict -c SHA256SUMS >> "$errlog"; fi) || fail 'A file in the bundle is damaged or missing (see above). Not installed.'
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
log "EFI system partition: $esp_dev (partition $esp_part of $esp_disk), mounted at $esp_mnt"
debian_menu_is_other() { [ -f "$esp_mnt/EFI/debian/grub.cfg" ] && ! head -n1 "$esp_mnt/EFI/debian/grub.cfg" | grep -q "^$marker"; }
# P223: another systemd-boot's settings on this EFI partition (a Linux that starts systemd-boot): not touched
sdboot_is_other() { [ -f "$esp_mnt/loader/loader.conf" ] && ! head -n1 "$esp_mnt/loader/loader.conf" | grep -q '^# thinclient-sdboot'; }
# P223: one of systemd-boot's lines for this PC, from the bundle's (slot A, this version): SLOT UUID VERSION TITLE
sd_entry() {
  local s=$1 u=$2 v=$3 title=$4
  sed -e "s/@DATA_UUID@/$u/g" -e "s/^version .*/version $v/" "$bundle/efi/entries/tc-z1-good-A.conf" |
    if [ "$s" = B ]; then sed -e 's| /live/| /live-b/|g' -e 's|live-media-path=/live |live-media-path=/live-b |' -e 's/tc_slot=A/tc_slot=B/'; else cat; fi |
    if [ -n "$title" ]; then sed "s/^title .*/title $title/"; else cat; fi
}
# P313 follow-up (21 December 2026): the PC's own list is whole from the first start, before the thin client has ever
# run (until then the running thin client's sd_sync wrote the tool lines, about a minute after its first start, so
# the first starts showed only "Thin client" and "Windows").
# sd_title FOLDER: the title of a thin-client line for the slot in FOLDER, "Thin client (v1.13)" (tcsdboot.shown_title)
# from the slot's short-version; '' (the bundle's own "Thin client") when it has none. sd_sync writes the number again
# from the signed list first (tcshort).
sd_title() {
  local short
  short=$(head -n1 "$1/short-version" 2>/dev/null | tr -d '\r' || true)
  if printf '%s\n' "$short" | grep -Eqx 'v1\.[1-9][0-9]{0,4}( test)?'; then
    printf '%s (%s)' "$(sed -n 's/^title //p' "$bundle/efi/entries/tc-z1-good-A.conf")" "$short"
  fi
}
# sd_tools SLOT UUID FOLDER: "Reset this thin client" (tc-m1-reset) and "Make a new stick" (tc-m0-makestick) from the
# bundle, for the good slot, as tcsdboot.desktop_entries writes them (tc_check=<slot>, no tc_slot), under the same
# names, so sd_sync later rewrites the same two files (no second copy). A bundle from before P313 has none.
sd_tools() {
  local s=$1 u=$2 to=$3 id
  for id in tc-m1-reset tc-m0-makestick; do
    [ -f "$bundle/efi/entries/$id.conf" ] || continue
    sed -e "s/@DATA_UUID@/$u/g" "$bundle/efi/entries/$id.conf" |
      if [ "$s" = B ]; then sed -e 's| /live/| /live-b/|g' -e 's|live-media-path=/live |live-media-path=/live-b |' -e 's/tc_check=A/tc_check=B/'; else cat; fi \
      > "$to/$id.conf"
  done
}
if debian_menu_is_other; then
  fail 'The EFI partition already has a Debian boot menu (/EFI/debian/grub.cfg: this PC runs Debian, or another Linux using Debian'"'"'s boot files): not touched. Use a stick instead.'
fi
version=$(head -n1 "$bundle/version" | tr -cd 'A-Za-z0-9._+-')
# A setup this system has no record of, but whose copy is on the EFI partition (made from the stick, or a record lost):
# that copy, in memory.
if [ -z "$existing" ] && [ -f "$esp_mnt/$esp_record_dir/install.json" ]; then
  mkdir -p /run/thinclient-install; chmod 700 /run/thinclient-install
  cp "$esp_mnt/$esp_record_dir/install.json" /run/thinclient-install/install.json
  existing=/run/thinclient-install/install.json
fi
if [ -n "$existing" ]; then
  rc=0; existing_setup "$existing" || rc=$?
  exit "$rc"
fi
if sdboot_is_other; then fail 'The EFI partition already has systemd-boot settings (/loader/loader.conf: this PC starts another system with systemd-boot): not touched. Use a stick.'; fi
[ ! -e "$esp_mnt/EFI/thinclient" ] || fail "$esp_mnt/EFI/thinclient already exists but there is no record: set up inside Windows (run install.cmd there to upgrade or remove it), or left from an earlier setup (check it and remove it by hand first)."
esp_free_kb=$(df -Pk "$esp_mnt" | awk 'NR == 2 { print $4 }')
[ "$esp_free_kb" -ge 20480 ] || fail 'The EFI partition has less than 20 MB free.'
if [ "$from_stick" = 1 ]; then   # the stick has its own TC_DATA: only the PC's disk counts
  ! lsblk -nro LABEL "$disk" 2>/dev/null | grep -qx TC_DATA || fail "$disk already has a partition labelled TC_DATA: not set up twice."
else
  if found=$(pc_tc_data); then fail "A partition labelled TC_DATA already exists ($found): not set up twice."; fi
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
floor_end=$((start + partition_floor * 1048576 / ss - 1))
if [ "$end" -gt "$last" ] && [ "$partition_given" = 0 ] && [ "$floor_end" -le "$last" ]; then
  say "Note: no room for $partition_mb MB, so the thin client's data gets $partition_floor MB. That holds two versions of today's size; a later, larger version may need the thin client removed and set up again with more room."
  partition_mb=$partition_floor
  size_sectors=$((partition_mb * 1048576 / ss))
  end=$floor_end
fi
if [ "$end" -gt "$last" ]; then
  if [ "$last" -ge "$start" ]; then no_room $(( (last - start + 1) * ss / 1048576 )); else no_room 0; fi
fi
used=$(sgdisk -p "$disk" | awk '$1 ~ /^[0-9]+$/ && $2 ~ /^[0-9]+$/ { print $1 }')
partnum=''
for n in $(seq 1 128); do
  printf '%s\n' "$used" | grep -qx "$n" || { partnum=$n; break; }
done
[ -n "$partnum" ] || fail "$disk has no free partition number."
log "TC_DATA: partition $partnum on $disk, sectors $start to $end ($partition_mb MB), in unallocated space"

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
  printf '{\n  "stage": "%s",\n  "disk": "%s",\n  "partition_number": "%s",\n  "partition_start": "%s",\n  "partition_mb": "%s",\n  "esp": "%s",\n  "entry": "%s",\n  "boot_order_before": "%s",\n  "unit": "%s",\n  "installed": "%s",\n  "version": "%s",\n  "record_on_esp": "%s",\n  "origin": "%s",\n  "data_uuid": "%s"\n}\n' \
    "$stage" "$disk" "${rec_partnum:-}" "${rec_start:-}" "$partition_mb" "$esp_dev" "$entry" "$boot_order_before" \
    "$unit_made" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$version" "$rec_esp" "$origin" "${data_uuid:-}" > "$state.tmp"
  mv "$state.tmp" "$state"
  sync "$state" 2>/dev/null || sync
  if [ "$rec_esp" = yes ]; then   # P218: a copy on the PC's EFI partition, where the stick finds every setup
    mkdir -p "$esp_mnt/$esp_record_dir"
    cp "$state" "$esp_mnt/$esp_record_dir/install.json.tmp"
    mv "$esp_mnt/$esp_record_dir/install.json.tmp" "$esp_mnt/$esp_record_dir/install.json"
    sync
  fi
}
rec_partnum='' rec_start=''
[ "$dry" = 1 ] || changing=1
phase=setup
save_record
run cp "$here/uninstall-thinclient.sh" "$state_dir/uninstall-thinclient.sh"

# ---- 2. the thin client's partition, only in unallocated space ----
say "Making the thin client's data ($partition_mb MB) in the free space of the disk"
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
say "Copying the system files to the thin client's data"
if [ "$dry" = 1 ]; then tc_mnt="<the thin client's data>"; say "[dry-run] would mount $part"; else tc_mnt=$(mktemp -d /run/thinclient-data.XXXXXX); mount "$part" "$tc_mnt"; fi
run mkdir -p "$tc_mnt/live"
run cp "$bundle/live/vmlinuz" "$bundle/live/initrd.img" "$bundle/live/filesystem.squashfs" "$tc_mnt/live/"
# P221: a release stick's bundle carries the signed list and the release-stick mark in live/; with the mark, a slot whose
# list is missing is refused at the start instead of started "unverified" (the mark also goes on TC_DATA itself).
for f in latest.json latest.json.sig release-stick short-version; do   # short-version: P296 follow-up
  if [ -f "$bundle/live/$f" ]; then run cp "$bundle/live/$f" "$tc_mnt/live/"; fi
done
if [ -f "$bundle/live/release-stick" ]; then run cp "$bundle/live/release-stick" "$tc_mnt/release-stick"; fi
run cp "$bundle/version" "$tc_mnt/version"
run cp "$bundle/version" "$tc_mnt/live/version"
# The boot state the menu and the updates keep (as on the stick): slot A is /live, slot B /live-b. grub's format:
# exactly 1024 bytes, padded with '#'.
if [ "$dry" = 1 ]; then say '[dry-run] would write the boot state (slot A) to the thin client'"'"'s data'; else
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
# systemd-boot's line for the thin client (P223), with this PC's TC_DATA ID
run mkdir -p "$tc_mnt/loader/entries"
if [ "$dry" = 1 ]; then say '[dry-run] would write systemd-boot'"'"'s line to the thin client'"'"'s data'; else
  sd_entry A "$data_uuid" "$version" "$(sd_title "$bundle/live")" > "$tc_mnt/loader/entries/tc-z1-good-A.conf"
  sd_tools A "$data_uuid" "$tc_mnt/loader/entries"; fi   # P313 follow-up: the whole list from the first start
printf '' | write_file "$tc_mnt/wifi-name"
run sync
if [ "$dry" = 1 ]; then tc_mnt=''; else umount "$tc_mnt"; rmdir "$tc_mnt"; tc_mnt=''; fi

# ---- 3. boot files on the EFI partition ----
if debian_menu_is_other; then fail 'The EFI partition already has a Debian boot menu (another Linux on this PC): not touched.'; fi
stage=efi; save_record
say 'Copying the boot files and the menu to the EFI partition'
run mkdir -p "$esp_mnt/EFI/thinclient" "$esp_mnt/EFI/debian"
run cp "$bundle/efi/shimx64.efi" "$bundle/efi/mmx64.efi" "$bundle/efi/grubx64.efi" "$esp_mnt/EFI/thinclient/"
run cp "$menu" "$esp_mnt/EFI/debian/grub.cfg"
run mkdir -p "$esp_mnt/loader/entries"
run cp "$bundle/efi/loader.conf" "$esp_mnt/loader/loader.conf"   # P223: systemd-boot's wait and default
# P249: Windows' line (systemd-boot's own lines are off); a bundle from before P249 has none
for f in "$bundle"/efi/esp-entries/tc-*.conf; do if [ -f "$f" ]; then run cp "$f" "$esp_mnt/loader/entries/"; fi; done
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

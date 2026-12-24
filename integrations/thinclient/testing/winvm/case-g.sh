#!/bin/bash
# Confirming pass: install on <snapshot>, restart into Windows, BitLocker-encrypt TC_DATA as T:, Remove.  case-g.sh <run> <snapshot> <stick>
export STICK=$3
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/tc.sh"
run=$1; L=$(tc_log "$run")
$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/case-a.sh "$run" "$2" || exit 1
tc_win_restart "$run" after-install || exit 1
tc_state "$run" after-install-restart
winvm ps "$run" "\$r = Get-Content C:\ProgramData\ThinClient\install.json | ConvertFrom-Json; \$p = Get-Partition -DiskNumber \$r.disk | ? Offset -eq ([int64]\$r.partition_offset); \"TC_DATA is partition \$(\$p.PartitionNumber)\"; \"select disk \$(\$r.disk)\`r\`nselect partition \$(\$p.PartitionNumber)\`r\`nset id=ebd0a0a2-b9e5-4433-87c0-68b6b72699c7 override\`r\`ngpt attributes=0x0000000000000000\`r\`nassign letter=T\`r\`n\" | Set-Content -Encoding ASCII C:\ProgramData\dp-enc.txt; diskpart /s C:\ProgramData\dp-enc.txt | ? { \$_.Trim() }; Start-Sleep 5; Enable-BitLocker -MountPoint T: -RecoveryPasswordProtector -UsedSpaceOnly -WarningAction SilentlyContinue | ft MountPoint,VolumeStatus,ProtectionStatus" 2>&1 | tr -d "\r" | grep -av "^\s*$" | grep -v "^\s\+[0-9]\{6\}-" > "$L/encrypt-tcdata.txt"
tail -n 4 "$L/encrypt-tcdata.txt" | cut -c1-160
tc_bl_wait "$run" T: "FullyEncrypted On*"
tc_state "$run" tcdata-encrypted
d=$(tc_stick "$run"); tc_say "TC_INSTALL is $d:"
tc_cmd "$run" remove "$d" "2\nREMOVE"
tc_state "$run" after-remove
winvm usb-del "$run"
winvm ssh "$run" "shutdown /r /t 0 /f" >/dev/null 2>&1; sleep 25; date +%s > "$W/run/$run/started"
if winvm wait-ssh "$run" 900; then tc_state "$run" final; else winvm shot "$run" "$L/final-NO-WINDOWS.png"; tc_say "Windows did NOT come back"; fi
winvm stop "$run"; tc_say "case-g done"

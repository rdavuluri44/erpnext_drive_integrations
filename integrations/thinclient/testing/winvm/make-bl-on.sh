#!/bin/bash
# From fresh-bl-off: turn BitLocker on for C: with the TPM (plus a recovery password, kept on the host as a test
# value), restart once to prove it starts by itself, then the snapshot bl-on-tpm. Run under the build lock.
set -uo pipefail
export PATH=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd):$PATH
W=${WINVM_HOME:?WINVM_HOME is not set}; L=$W/log/bl-on; mkdir -p "$L"
t0=$(date +%s); say() { echo "$(date +%T) +$(( $(date +%s) - t0 ))s $*"; }
say "starting (no lock; winvm start checks free memory)"
winvm new blon fresh-bl-off || exit 1
winvm start blon || exit 1
winvm wait-ssh blon 900 || exit 1
say "Windows is up"
( umask 077; winvm ps blon '$k = Add-BitLockerKeyProtector -MountPoint C: -RecoveryPasswordProtector -WarningAction SilentlyContinue; ($k.KeyProtector | ? KeyProtectorType -eq RecoveryPassword).RecoveryPassword' > "$L/recovery-password.TEST-VALUE.txt" )
winvm ps blon 'Enable-BitLocker -MountPoint C: -TpmProtector -UsedSpaceOnly -SkipHardwareTest -WarningAction SilentlyContinue | ft MountPoint,VolumeStatus,ProtectionStatus' > "$L/enable.txt" 2>&1
say "BitLocker turned on; encrypting"
for i in $(seq 360); do
  s=$(winvm ps blon '$v = Get-BitLockerVolume C:; "$($v.VolumeStatus) $($v.ProtectionStatus) $($v.EncryptionPercentage)"' 2>/dev/null | tr -d '\r')
  case $s in "FullyEncrypted On"*) break;; esac; sleep 10
done
say "state: $s"
winvm ps blon 'manage-bde -status C:; manage-bde -protectors -get C: | Select-String -NotMatch "^\s+\d{6}-"; msinfo32 /report C:\ProgramData\msinfo.txt /categories +SystemSummary; Start-Sleep 20; Select-String -Path C:\ProgramData\msinfo.txt -Pattern "PCR7|Secure Boot State|Device Encryption"' > "$L/status-before-restart.txt" 2>&1
winvm ps blon 'shutdown /r /t 0 /f' >/dev/null 2>&1; sleep 30; date +%s > $W/run/blon/started
winvm wait-ssh blon 900 || { winvm shot blon "$L/after-restart-FAILED.png"; say "no ssh after the restart: see the screenshot"; exit 1; }
say "restarted by itself, no recovery prompt"
winvm shot blon "$L/after-restart.png"
winvm ps blon 'Get-BitLockerVolume | ft MountPoint,VolumeStatus,ProtectionStatus,EncryptionPercentage' > "$L/status-after-restart.txt" 2>&1
cat "$L/status-after-restart.txt"
winvm stop blon || exit 1
winvm snap blon bl-on-tpm "BitLocker on C: (TPM + recovery password; used space only); recovery password in log/bl-on/recovery-password.TEST-VALUE.txt" || exit 1
cp "$L/recovery-password.TEST-VALUE.txt" $W/snap/bl-on-tpm/
say "done"

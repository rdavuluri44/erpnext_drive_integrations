#!/bin/bash
# Unattended Windows install into run "install", then the snapshot fresh-bl-off. Run under the build lock:
#   flock /srv/build.lock ./install.sh
set -uo pipefail
export PATH=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd):$PATH
W=${WINVM_HOME:?WINVM_HOME is not set}; L=$W/log/install; mkdir -p "$L"
t0=$(date +%s); say() { echo "$(date +%T) +$(( $(date +%s) - t0 ))s $*"; }
say "lock taken; waiting 20 s for memory"; sleep 20; free -m | sed -n 2p
winvm blank install 64 || exit 1
WINVM_BIG=1 winvm start install -m 6144 -c 6 --cd $W/iso/win11-ent-eval-26100.1742-x64-en-us.iso --cd $W/iso/winvm-config.iso || exit 1
for i in $(seq 60); do winvm keys install ret; sleep 0.4; done     # "Press any key to boot from CD or DVD"
say "keys sent"
n=0
until winvm wait-ssh install 60 >/dev/null 2>&1; do
  n=$((n+1)); winvm shot install "$L/$(printf %03d $n).png" >/dev/null 2>&1
  [ $n -ge 120 ] && { say "no ssh after 2 hours: giving up (PC left running)"; exit 1; }
  kill -0 "$(cat $W/run/install/qemu.pid)" 2>/dev/null || { say "qemu ended"; exit 1; }
done
say "ssh answers: Windows is installed and signed in"
for i in $(seq 60); do winvm ps install 'Test-Path C:\ProgramData\winvm-ready.txt' 2>/dev/null | grep -q True && break; sleep 5; done
say "first-logon script finished"
winvm shot install "$L/desktop.png"
winvm ps install 'Get-ComputerInfo OsName,OsVersion,OsBuildNumber | fl; Confirm-SecureBootUEFI; Get-Tpm | fl TpmPresent,TpmReady,TpmEnabled,TpmActivated,ManufacturerVersion; (Get-CimInstance -Namespace root\cimv2\Security\MicrosoftTpm -Class Win32_Tpm).SpecVersion; Get-BitLockerVolume | ft MountPoint,VolumeStatus,ProtectionStatus,EncryptionPercentage,KeyProtector; Get-Partition | ft DiskNumber,PartitionNumber,DriveLetter,Size,Type,GptType; reagentc /info; bcdedit /enum firmware; Get-Content C:\ProgramData\winvm-firstlogon.log | select -Last 30' > "$L/state.txt" 2>&1
say "state written"
sleep 60    # let the first sign-in settle before shutting down
winvm stop install && winvm snap install fresh-bl-off "Windows 11 Enterprise evaluation 24H2 (26100.1742), just installed, BitLocker off" 
say "done"

# Prints the PC's state for the thin-client test round: partitions with their IDs, BitLocker, boot entries, the record.
$ErrorActionPreference = 'Continue'
$p = Get-Partition -DiskNumber 0 | Sort-Object Offset
"PARTITIONS (in disk order)"
$p | ForEach-Object { "  #$($_.PartitionNumber) off=$($_.Offset) size=$($_.Size) id=$($_.Guid) type=$($_.GptType) hidden=$($_.IsHidden) noletter=$($_.NoDefaultDriveLetter) letter=$($_.DriveLetter)" }
$dups = $p | Group-Object Guid | Where-Object Count -gt 1
"IDS DISTINCT: $(if ($dups) { 'NO: ' + ($dups.Name -join ' ') } else { 'yes' })"
"C SIZE: $((Get-Partition -DriveLetter C).Size)"
"VOLUMES"
Get-Volume | ForEach-Object { "  letter=$($_.DriveLetter) label=$($_.FileSystemLabel) fs=$($_.FileSystem) size=$($_.Size)" }
"BITLOCKER"
Get-BitLockerVolume | ForEach-Object { "  $($_.MountPoint) $($_.VolumeStatus) protection=$($_.ProtectionStatus) $($_.EncryptionPercentage)% protectors=$(($_.KeyProtector.KeyProtectorType) -join ',')" }
(manage-bde -status) | Where-Object { $_ -match '^Volume|Conversion Status|Protection Status|Percentage' } | ForEach-Object { "  mbde: $($_.Trim())" }
"FIRMWARE ENTRIES"
(bcdedit /enum firmware) | Where-Object { $_ -match '^(identifier|description|path|displayorder|bootsequence)|^\s+\{' } | ForEach-Object { "  $_" }
"FAST STARTUP: $((Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power').HiberbootEnabled)"
"TASK: $((Get-ScheduledTask -TaskName ThinClientBootOrder -ErrorAction SilentlyContinue).State)"
"RECORD"
Get-ChildItem C:\ProgramData\ThinClient -ErrorAction SilentlyContinue | ForEach-Object { "  $($_.Name) $($_.Length)" }
if (Test-Path C:\ProgramData\ThinClient\install.json) { Get-Content C:\ProgramData\ThinClient\install.json | ForEach-Object { "  $_" } }
"ERRORS LOG (install-errors.log, last lines)"
if (Test-Path C:\ProgramData\ThinClient\install-errors.log) { Get-Content C:\ProgramData\ThinClient\install-errors.log -Tail 12 | ForEach-Object { "  $_" } }

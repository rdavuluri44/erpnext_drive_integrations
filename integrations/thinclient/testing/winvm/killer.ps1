# Case (d): stop the setup right after the thin client's partition is made.
$n = (Get-Partition -DiskNumber 0).Count
while ((Get-Partition -DiskNumber 0).Count -le $n) { Start-Sleep -Milliseconds 200 }
"partition made at $((Get-Date).ToString('HH:mm:ss.fff'))"
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -match 'install-thinclient' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; "killed installer process $($_.ProcessId) at $((Get-Date).ToString('HH:mm:ss.fff'))" }
Get-Partition -DiskNumber 0 | Sort-Object Offset | ForEach-Object { "  #$($_.PartitionNumber) off=$($_.Offset) id=$($_.Guid) type=$($_.GptType) hidden=$($_.IsHidden) noletter=$($_.NoDefaultDriveLetter) letter=$($_.DriveLetter)" }

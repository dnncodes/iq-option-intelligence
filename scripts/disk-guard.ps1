<#
.SYNOPSIS
    Stop every engine if the machine runs low on disk space.

.DESCRIPTION
    Started by dev.ps1 whenever an engine is started. Every minute it checks the free space on the
    drive that holds the repository and on the drive that holds the temp folder. If either has
    less than -MinFreeMB free, it writes a line to .run\logs\disk-guard.log and runs
    `dev.ps1 -Stop`, which stops the API, recorder, emitter and notifier. A full disk corrupts
    SQLite writes, so stopping early is the safe choice.
#>
param(
    [int]$MinFreeMB = 500,
    [int]$EverySeconds = 60
)
$root   = Split-Path -Parent $PSScriptRoot
$log    = Join-Path $root ".run\logs\disk-guard.log"
$drives = @((Get-Item $root).PSDrive.Name, (Get-Item $env:TEMP).PSDrive.Name) | Select-Object -Unique

while ($true) {
    foreach ($name in $drives) {
        $freeMB = [math]::Floor((Get-PSDrive -Name $name).Free / 1MB)
        if ($freeMB -lt $MinFreeMB) {
            "$(Get-Date -Format s) drive ${name}: has ${freeMB} MB free (limit ${MinFreeMB} MB). Stopping all engines." |
                Add-Content -Path $log
            & (Join-Path $PSScriptRoot "dev.ps1") -Stop
            exit 0
        }
    }
    Start-Sleep -Seconds $EverySeconds
}

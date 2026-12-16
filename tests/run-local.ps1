# Run tests with browser profiles and temporary files scoped to this project.
param(
    [ValidateSet('Unit','Browser','Workspace','Schedule','Collection','Release','Desktop')]
    [string]$Suite='Unit',
    [ValidateRange(1,86400)][int]$Seconds=60,
    [ValidateRange(0,96)][int]$Periods=0
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$project=Split-Path $PSScriptRoot
$temp=Join-Path $project 'version/.build/test-temp'
$release=Join-Path $project 'version/forum-monitor-v2.2'
New-Item -ItemType Directory -Force -Path $temp | Out-Null
$prior=@{}
Push-Location $project
try {
    foreach ($key in 'TMP','TEMP','TMPDIR','PYTHONPATH') {
        $prior[$key]=[Environment]::GetEnvironmentVariable($key)
        $value=if ($key -eq 'PYTHONPATH') {"$project;$env:PYTHONPATH"} else {$temp}
        [Environment]::SetEnvironmentVariable($key,$value)
    }
    switch ($Suite) {
        Unit       { python -m unittest discover -s tests -v }
        Browser    { python tests/browser_roundtrip.py }
        Workspace  { python tests/workspace_roundtrip.py }
        Schedule   { python tests/schedule_roundtrip.py --periods $Periods }
        Collection { python tests/monitor_soak.py --seconds $Seconds }
        Release    { python tests/portable_soak.py (Join-Path $release 'resources') --seconds $Seconds }
        Desktop    { python tests/desktop_storage.py (Join-Path $release 'Monitor.exe') }
    }
} finally {
    foreach ($key in $prior.Keys) { [Environment]::SetEnvironmentVariable($key,$prior[$key]) }
    Pop-Location
}

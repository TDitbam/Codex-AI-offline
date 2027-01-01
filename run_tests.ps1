# Runs every test module at the same time, each in its own process.
$root = $PSScriptRoot
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = Join-Path $root 'TDitbam-Streamer-Suite\.venv\Scripts\python.exe' }
$logs = Join-Path ([IO.Path]::GetTempPath()) ('codex-tests-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $logs | Out-Null
$runs = foreach ($file in Get-ChildItem (Join-Path $root 'tests') -Filter 'test_*.py') {
    $name = $file.BaseName
    $process = Start-Process $py -ArgumentList '-X', 'utf8', '-m', 'unittest', "tests.$name" -WorkingDirectory $root `
        -NoNewWindow -PassThru -RedirectStandardError "$logs\$name.err" -RedirectStandardOutput "$logs\$name.out"
    $null = $process.Handle  # keeps ExitCode readable
    [pscustomobject]@{ Name = $name; Process = $process }
}
$failed = $false
$deadline = (Get-Date).AddSeconds(60)
foreach ($run in $runs) {
    $left = [Math]::Max(1, [int]($deadline - (Get-Date)).TotalMilliseconds)
    $finished = $run.Process.WaitForExit($left)
    if (-not $finished) { $run.Process.Kill() }
    $ok = $finished -and $run.Process.ExitCode -eq 0
    if (-not $ok) { $failed = $true }
    "=== $($run.Name): $(if ($ok) { 'OK' } elseif ($finished) { 'FAILED' } else { 'TIMEOUT' })"
    if ($ok) { Get-Content "$logs\$($run.Name).err" -Encoding UTF8 | Select-String '^Ran ' | ForEach-Object Line }
    else { Get-Content "$logs\$($run.Name).err", "$logs\$($run.Name).out" -Encoding UTF8 }
}
Remove-Item $logs -Recurse -Force -ErrorAction SilentlyContinue
if ($failed) { exit 1 }

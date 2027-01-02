# Builds dist\CodexAIOffline\CodexAIOffline.exe and the installer in installer\.
# -WithCable adds VB-CABLE: only with the agreement of its author, see installer_script.iss.
param([switch]$SkipInstaller, [switch]$WithCable)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location -LiteralPath $root
$base = Join-Path $root 'TDitbam-Streamer-Suite'
if (-not (Test-Path -LiteralPath $base)) { $base = Join-Path (Split-Path $root) 'TDitbam-Streamer-Suite' }     # beside this project

# The base program first: a .venv here may only borrow its libraries, and then PyInstaller packs far too much.
$python = @("$base\.venv\Scripts\python.exe", "$root\.venv\Scripts\python.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $python) { throw 'Python environment not found. See README.md.' }
$version = & $python -c "import codex_offline; print(codex_offline.__version__)"
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') { throw "Bad version: $version" }

Write-Host "[1/3] Building the application $version..."
& $python -m PyInstaller --noconfirm --log-level WARN build_exe.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
$exe = "$root\dist\CodexAIOffline\CodexAIOffline.exe"

Write-Host '[2/3] Checking that the built application starts...'
$test = Join-Path ([IO.Path]::GetTempPath()) ('codex-build-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $test | Out-Null
$process = Start-Process $exe -ArgumentList '--self-test', "`"$test\report.json`"", "`"$test`"" -PassThru
$null = $process.Handle
if (-not $process.WaitForExit(40000)) { $process.Kill(); throw "The built application did not finish its self-test ($test)" }
if ($process.ExitCode -ne 0) { throw "Self-test failed, see $test\report.json" }
Remove-Item -LiteralPath $test -Recurse -Force
if ($SkipInstaller) { Write-Host "Done: $exe"; exit 0 }

Write-Host '[3/3] Building the installer...'
if ($WithCable -and -not (Test-Path -LiteralPath "$root\third_party\vbcable")) { throw 'third_party\vbcable is missing.' }
$iscc = @("$root\.tools\Inno Setup 6\ISCC.exe", "$base\.tools\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 (ISCC.exe) was not found. The EXE itself was built.' }
$options = @('/Qp', "/DMyAppVersion=$version") + @(if ($WithCable) { '/DAddCable' })
& $iscc @options installer_script.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE" }

$setup = Get-Item "$root\installer\Codex-AI-Offline-Setup-v$version.exe"
$hash = (Get-FileHash -LiteralPath $setup.FullName -Algorithm SHA256).Hash
"$hash  $($setup.Name)" | Set-Content -LiteralPath "$root\installer\$($setup.BaseName)-SHA256.txt" -Encoding ascii
Write-Host ("Done: {0} ({1:N0} MB)" -f $setup.FullName, ($setup.Length / 1MB))

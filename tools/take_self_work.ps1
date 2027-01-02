# Brings what the AI did in its own copy of this project here, as a branch "from-ai-...". Nothing of yours is changed.
# Look at the branch in GitHub Desktop, then merge it into main there, or delete it.
param([string]$Copy = 'D:\code\ai testing\Codex-AI-self')
$root = Split-Path $PSScriptRoot
$git = Get-ChildItem "$env:LOCALAPPDATA\GitHubDesktop\app-*\resources\app\git\cmd\git.exe" -ErrorAction SilentlyContinue | Select-Object -Last 1 -ExpandProperty FullName
if (-not $git) { $git = 'git' }
$from = & $git -C $Copy branch --show-current
if (-not $from) { throw "No copy of the project at $Copy" }
$new = 'from-ai-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
& $git -C $root fetch --quiet --no-tags $Copy "${from}:refs/heads/$new"
if ($LASTEXITCODE -ne 0) { throw 'The work could not be fetched.' }
"งานของ AI อยู่ที่ branch $new (มาจาก $from) ยังไม่รวมเข้า main"
& $git -C $root log --oneline "main..$new"
& $git -C $root diff --stat "main...$new"
'ดูใน GitHub Desktop ก่อน ถ้าชอบ เลือก Branch > Merge into current branch ตอนอยู่ที่ main'

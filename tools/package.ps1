$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)

$version = (Select-String -Path tavuro\__init__.py -Pattern 'APP_VERSION = "(.+)"').Matches[0].Groups[1].Value
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 is missing: winget install --id JRSoftware.InnoSetup -e --scope user" }
if (git status --porcelain) {
    throw "Commit the source first: the Mac app and GitHub's source download are made from the last commit"
}
# Written by hand for each version.
$news = (Get-Content installer\whats-new.md -Raw -Encoding utf8).Trim()
if ($news -notmatch "(?m)^## What's new in $([regex]::Escape($version))\s*$") { throw "installer\whats-new.md isn't about $version" }

New-Item -ItemType Directory -Force release | Out-Null
# First, because it stops when GitHub hasn't built these files yet.
& .\.venv\Scripts\python.exe tools\mac_build.py
if ($LASTEXITCODE -ne 0) { throw "There is no Mac app for this release" }

.\build.ps1

function New-Zip($folder, $zip) {
    if (Test-Path $zip) { Remove-Item $zip }
    Compress-Archive -Path $folder -DestinationPath $zip -CompressionLevel Optimal
}

& $iscc /Q "/DAppVersion=$version" installer\Tavuro.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

& .\.venv\Scripts\python.exe tools\release_key.py sign "release\Tavuro-Setup.exe" $version release\update.json
if ($LASTEXITCODE -ne 0) { throw "The update isn't signed: installed copies would never get this version" }

$stage = Join-Path $env:TEMP "tavuro-zip-$version"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory $stage | Out-Null
$app = Join-Path $stage "Tavuro"
Copy-Item dist\Tavuro $app -Recurse
Copy-Item installer\windows-start-here.txt (Join-Path $app "START HERE.txt")
Copy-Item installer\portable.txt $app
New-Zip $app "release\Tavuro-Portable.zip"
Remove-Item $stage -Recurse -Force

# The text of the release's page. The app's own source is GitHub's "Source code" download; the page and SOURCES.txt in
# the app link the rest, as the GPL asks.
$page = "release\page-$version.md"
$releases = (Select-String -Path tavuro\updates.py -Pattern '^RELEASES = "(.+)"').Matches[0].Groups[1].Value
$sources = (Get-Content dist\Tavuro\SOURCES.txt -Raw -Encoding utf8).Trim()
(Get-Content installer\release-page.md -Raw -Encoding utf8).Replace("{news}", $news).Replace("{sources}", $sources).
    Replace("{files}", "$releases/download/v$version").Replace("{version}", $version) | Set-Content $page -Encoding utf8

"Upload these four to the release, with $page as its text:"
$upload = "Tavuro-Setup.exe", "Tavuro-Portable.zip", "Tavuro-Mac.zip", "update.json"
$upload | ForEach-Object { "  release\{0}  {1:N1} MB" -f $_, ((Get-Item "release\$_").Length / 1MB) }

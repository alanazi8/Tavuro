$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)

$version = (Select-String -Path tavuro\__init__.py -Pattern 'APP_VERSION = "(.+)"').Matches[0].Groups[1].Value
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 is missing: winget install --id JRSoftware.InnoSetup -e --scope user" }
if (git status --porcelain) {
    throw "Commit the source first: the Mac zip and the source zip are made from the last commit"
}

.\build.ps1
New-Item -ItemType Directory -Force release | Out-Null

function New-Zip($folder, $zip) {
    if (Test-Path $zip) { Remove-Item $zip }
    Compress-Archive -Path $folder -DestinationPath $zip -CompressionLevel Optimal
}

& $iscc /Q "/DAppVersion=$version" installer\Tavuro.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

& .\.venv\Scripts\python.exe tools\release_key.py sign "release\Tavuro-$version-setup.exe" $version release\update.json
if ($LASTEXITCODE -ne 0) { throw "The update isn't signed: installed copies would never get this version" }

foreach ($portable in $false, $true) {
    $stage = Join-Path $env:TEMP "tavuro-zip-$version-$portable"
    if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
    New-Item -ItemType Directory $stage | Out-Null
    $app = Join-Path $stage "Tavuro"
    Copy-Item dist\Tavuro $app -Recurse
    Copy-Item installer\windows-start-here.txt (Join-Path $app "START HERE.txt")
    if ($portable) { Copy-Item installer\portable.txt $app }
    $name = if ($portable) { "portable-windows-x64" } else { "windows-x64" }
    New-Zip $app "release\Tavuro-$version-$name.zip"
    Remove-Item $stage -Recurse -Force
}

$mac = "release\Tavuro-$version-macos.zip"
if (Test-Path $mac) { Remove-Item $mac }
git archive --format=zip --prefix=Tavuro/ -o $mac HEAD `
    LICENSE README.md README.ar.md THIRD-PARTY-NOTICES.md licenses assets main.py requirements.txt run-macos.sh tavuro
if ($LASTEXITCODE -ne 0) { throw "git archive failed" }
# The GPL's side of it: Tavuro's own source, and where the rest comes from.
git archive --format=zip --prefix="Tavuro-$version-source/" -o "release\Tavuro-$version-source.zip" HEAD
if ($LASTEXITCODE -ne 0) { throw "git archive failed" }
Copy-Item dist\Tavuro\SOURCES.txt "release\Tavuro-$version-SOURCES.txt"
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::Open((Resolve-Path $mac), "Update")
try {
    [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, (Resolve-Path installer\mac-start-here.txt),
        "Tavuro/START HERE.txt") | Out-Null
} finally { $archive.Dispose() }

(Get-Content installer\how-to-install.txt -Raw).Replace("{version}", $version) |
    Set-Content "release\Tavuro-$version-HOW TO INSTALL.txt" -Encoding utf8

$sums = "release\Tavuro-$version-SHA256SUMS.txt"
$lines = @("SHA-256 fingerprints for Tavuro $version. Check a download with:",
           "  Windows PowerShell:  Get-FileHash <file>        Mac Terminal:  shasum -a 256 <file>", "")
$lines += Get-ChildItem release\*$version* -Exclude *SHA256SUMS* | Sort-Object Name |
    ForEach-Object { "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name }
$lines | Set-Content $sums -Encoding utf8
"Upload release\update.json with them: thats what installed copies look for"
Get-ChildItem release\*$version* | ForEach-Object { "{0}  {1:N1} MB" -f $_.Name, ($_.Length / 1MB) }

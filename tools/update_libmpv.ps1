param([switch]$Check, [switch]$Rollback, [switch]$Sources)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)

$vendor = "vendor\libmpv-2.dll"
$previous = "vendor\libmpv-2.dll.old"
$built = "dist\Tavuro\_internal\libmpv-2.dll"
$versionFile = "vendor\libmpv-release.txt"

# The GPL asks for the exact sources of what ships. The build's page goes after about a month, so note them now.
function Save-Sources {
    if ((Get-Content $versionFile -Raw) -notmatch '-(\d{8})-git-') { throw "$versionFile names no build" }
    .\.venv\Scripts\python.exe tools\libmpv_sources.py $Matches[1] $vendor vendor
    if ($LASTEXITCODE -ne 0) { throw "Couldn't look up the sources: run .\tools\update_libmpv.ps1 -Sources again (needs gh, signed in)" }
}

function Install-Dll($from) {
    Copy-Item $from $vendor -Force
    if (Test-Path (Split-Path $built)) { Copy-Item $from $built -Force }
}

if ($Sources) { Save-Sources; return }

if (-not $Check -and (Get-Process Tavuro -ErrorAction SilentlyContinue)) { throw "Close Tavuro first" }

if ($Rollback) {
    if (-not (Test-Path $previous)) { throw "No previous DLL to go back to" }
    Install-Dll $previous
    Remove-Item $versionFile, vendor\libmpv-sources.txt, vendor\libmpv-licenses.txt -ErrorAction SilentlyContinue
    Write-Host "Back on the previous libmpv"
    return
}

$release = Invoke-RestMethod "https://api.github.com/repos/shinchiro/mpv-winbuild-cmake/releases/latest"
$asset = $release.assets | Where-Object { $_.name -match '^mpv-dev-x86_64-\d' } | Select-Object -First 1
if (-not $asset) { throw "Release $($release.tag_name) has no mpv-dev-x86_64 package" }
if ($asset.digest -notmatch '^sha256:[0-9a-f]{64}$') { throw "GitHub gave no SHA-256 for $($asset.name)" }

$current = if ((Test-Path $vendor) -and (Test-Path $versionFile)) { (Get-Content $versionFile -Raw).Trim() }
           elseif (Test-Path $vendor) { "unknown" } else { "none" }
Write-Host "Installed: $current"
Write-Host "Newest:    $($asset.name)"
if ($current -eq $asset.name) { Write-Host "Already up to date"; return }
if ($Check) { return }

$work = Join-Path $env:TEMP ("sp-libmpv-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory $work | Out-Null
try {
    $archive = Join-Path $work "mpv-dev.7z"
    Invoke-WebRequest $asset.browser_download_url -OutFile $archive
    $hash = (Get-FileHash $archive -Algorithm SHA256).Hash.ToLower()
    if ("sha256:$hash" -ne $asset.digest) { throw "Download doesn't match GitHub's SHA-256, nothing was changed" }
    tar.exe -xf $archive -C $work libmpv-2.dll
    if ($LASTEXITCODE -ne 0) { throw "Couldn't unpack the archive" }
    New-Item -ItemType Directory -Force (Split-Path $vendor) | Out-Null
    if (Test-Path $vendor) { Copy-Item $vendor $previous -Force }
    Install-Dll (Join-Path $work "libmpv-2.dll")
    Set-Content $versionFile $asset.name
    Remove-Item vendor\libmpv-sources.txt, vendor\libmpv-licenses.txt -ErrorAction SilentlyContinue
    Save-Sources
    Write-Host ("Updated." + $(if (Test-Path $previous) { " The previous DLL is saved as $previous" } else { "" }))
}
finally {
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}

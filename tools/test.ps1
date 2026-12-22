# Runs the whole test suite, four files at a time. .\tools\test.ps1 test_ui test_web runs only those.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$names = if ($args) { $args } else { (Get-ChildItem $root\tests\test_*.py).BaseName }
$env:PATH = "$root\vendor;$env:PATH"
$env:PYTHONUTF8 = "1"
$results = $names | ForEach-Object -ThrottleLimit 4 -Parallel {
    Set-Location "$using:root\tests"
    $text = & "$using:root\.venv\Scripts\python.exe" -m unittest $_ 2>&1 | Out-String
    [pscustomobject]@{ Name = $_; Passed = $LASTEXITCODE -eq 0; Text = $text
                       Count = [int]([regex]::Match($text, "Ran (\d+) test").Groups[1].Value + "") }
}
$results | Where-Object { -not $_.Passed } | ForEach-Object { "===== $($_.Name)"; $_.Text }
$failed = @($results | Where-Object { -not $_.Passed }).Name
"{0} tests in {1} files. {2}" -f ($results | Measure-Object Count -Sum).Sum, @($results).Count,
    $(if ($failed) { "FAILED: $($failed -join ', ')" } else { "All passed." })
if ($failed) { exit 1 }

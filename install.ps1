# dbrowser one-click installer for Windows.
#   Right-click > "Run with PowerShell"   (or:  powershell -ExecutionPolicy Bypass -File install.ps1)
# Creates .venv, installs the backend + Chromium, writes .env, creates start.bat and a desktop shortcut.
param(
    [string]$ApiKey = "",
    [switch]$NoShortcut,
    [switch]$NoPrompt
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
function Say($m) { Write-Host "==> $m" -ForegroundColor Cyan }

# 1. Python 3.11+
$py = $null
foreach ($cand in @("py -3.12", "py -3.11", "python")) {
    try {
        $v = & cmd /c "$cand -c ""import sys;print(sys.version_info[:2] >= (3,11))"" 2>nul"
        if ($v -eq "True") { $py = $cand; break }
    } catch {}
}
if (-not $py) {
    Write-Host "Python 3.11 or newer is required. Install it from https://www.python.org/downloads/ (tick 'Add to PATH') and run this again." -ForegroundColor Red
    exit 1
}
Say "Using $py"

# 2. venv + packages
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Say "Creating virtual environment"
    & cmd /c "$py -m venv .venv"
}
$vpy = Join-Path $root ".venv\Scripts\python.exe"
Say "Installing dbrowser (a few minutes the first time)"
& $vpy -m pip install --quiet --upgrade pip
& $vpy -m pip install --quiet -e .
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
Say "Installing Chromium for the built-in browser"
& $vpy -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw "playwright install failed" }

# 3. .env
if (-not (Test-Path ".env")) {
    if (-not $ApiKey -and -not $NoPrompt) { $ApiKey = Read-Host "Paste your Google AI Studio API key (Enter to skip)" }
    $tok = -join ((48..57) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ })
    "GEMINI_API_KEY=$ApiKey`nDB_API_TOKEN=$tok`n" | Out-File -Encoding ascii ".env"
    Say "Wrote .env (admin token: $tok - enter it in the extension's Settings)"
} else { Say ".env already exists, kept" }

# 4. launcher + shortcut
@"
@echo off
cd /d "%~dp0"
start "" http://127.0.0.1:8000/
".venv\Scripts\python.exe" -m dbrowser.cli serve
"@ | Out-File -Encoding ascii "start.bat"
Say "Created start.bat"
if (-not $NoShortcut) {
    $lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "dbrowser.lnk"
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $s.TargetPath = Join-Path $root "start.bat"; $s.WorkingDirectory = $root
    $s.IconLocation = Join-Path $root "extension\icon128.png"; $s.Save()
    Say "Desktop shortcut: $lnk"
}

& $vpy -m dbrowser.cli package-extension | Out-Host
Write-Host ""
Write-Host "Done. Next:" -ForegroundColor Green
Write-Host "  1. Double-click start.bat (or the desktop shortcut) to start the backend."
Write-Host "  2. Chrome > chrome://extensions > Developer mode > Load unpacked > $root\extension"
Write-Host "     (or install from the Chrome Web Store link your admin gave you)."
Write-Host "  3. Click the extension icon > Settings: paste the DB_API_TOKEN from .env > Save."

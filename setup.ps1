<#
.SYNOPSIS
    One-command Windows setup for Chess Coach Suite:
    Stockfish + En Croissant + Lucas Chess R6 + Live Interactive Chess MCP (chessground)
    + Automated Daily Chess.com Sync & Blunder Reports.

.EXAMPLE
    .\setup.ps1 -ChessUsername "YourChessComHandle"
    .\setup.ps1 -ChessUsername "YourChessComHandle" -SyncTime "21:00" -SkipApps
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$ChessUsername,

    [string]$SyncTime = "21:00",

    [string]$InstallDir = (Join-Path $env:USERPROFILE "Documents\ChessCoachSuite"),

    [switch]$SkipApps,
    [switch]$SkipMcp,
    [switch]$SkipDailySync
)

$ErrorActionPreference = "Stop"

if (-not $ChessUsername) {
    $ChessUsername = Read-Host "Enter your Chess.com username"
}
$ChessUsername = $ChessUsername.Trim()
if (-not $ChessUsername) {
    throw "Chess.com username cannot be empty."
}

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

function Find-Stockfish {
    $cmd = Get-Command stockfish -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $wg = Get-ChildItem -Path "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Filter "*stockfish*.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($wg) { return $wg.FullName }
    return $null
}

Write-Host "`n[1/5] Checking Stockfish engine..." -ForegroundColor Cyan
$StockfishPath = Find-Stockfish
if (-not $StockfishPath) {
    Write-Host "Installing Stockfish via winget..."
    winget install --id Stockfish.Stockfish -e --accept-package-agreements --accept-source-agreements --silent
    $StockfishPath = Find-Stockfish
}
if (-not $StockfishPath) {
    Write-Warning "Stockfish was not auto-detected. Install it manually and set STOCKFISH_PATH."
} else {
    Write-Host "Stockfish ready: $StockfishPath" -ForegroundColor Green
}

if (-not $SkipApps) {
    Write-Host "`n[2/5] Installing En Croissant & Lucas Chess R6 (latest official releases)..." -ForegroundColor Cyan
    $dlDir = Join-Path $InstallDir "installers"
    New-Item -ItemType Directory -Force -Path $dlDir | Out-Null

    # En Croissant
    $ecExeInstalled = Join-Path $env:LOCALAPPDATA "en-croissant\en-croissant.exe"
    if (-not (Test-Path $ecExeInstalled)) {
        $ecRel = Invoke-RestMethod -Uri "https://api.github.com/repos/franciscoBSalgueiro/en-croissant/releases/latest" -Headers @{"User-Agent" = "ChessCoachSuiteSetup"}
        $ecAsset = $ecRel.assets | Where-Object { $_.name -match "x64-setup\.exe$" } | Select-Object -First 1
        if ($ecAsset) {
            $ecInstaller = Join-Path $dlDir $ecAsset.name
            Write-Host "Downloading En Croissant ($($ecRel.tag_name))..."
            curl.exe -fL --retry 3 -o $ecInstaller $ecAsset.browser_download_url
            Start-Process -FilePath $ecInstaller -ArgumentList "/S" -Wait
            Write-Host "En Croissant installed." -ForegroundColor Green
        }
    } else {
        Write-Host "En Croissant already installed: $ecExeInstalled" -ForegroundColor Green
    }

    # Lucas Chess R6
    $lcDir = Join-Path $env:LOCALAPPDATA "Programs\LucasChessR6"
    $lcExeInstalled = Join-Path $lcDir "bin\LucasR.exe"
    if (-not (Test-Path $lcExeInstalled)) {
        $lcRel = Invoke-RestMethod -Uri "https://api.github.com/repos/lukasmonk/lucaschessR6/releases/latest" -Headers @{"User-Agent" = "ChessCoachSuiteSetup"}
        $lcAsset = $lcRel.assets | Where-Object { $_.name -match "^InsLucasChessR6.*\.exe$" } | Select-Object -First 1
        if ($lcAsset) {
            $lcInstaller = Join-Path $dlDir $lcAsset.name
            Write-Host "Downloading Lucas Chess ($($lcRel.tag_name))..."
            curl.exe -fL --retry 3 -o $lcInstaller $lcAsset.browser_download_url
            Start-Process -FilePath $lcInstaller -ArgumentList "/SP-","/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/CURRENTUSER","/DIR=`"$lcDir`"" -Wait
            Write-Host "Lucas Chess installed." -ForegroundColor Green
        }
    } else {
        Write-Host "Lucas Chess already installed: $lcExeInstalled" -ForegroundColor Green
    }
} else {
    Write-Host "`n[2/5] Skipping desktop apps (-SkipApps)." -ForegroundColor Yellow
}

$McpDir = Join-Path $InstallDir "ChessReviewMCP"
if (-not $SkipMcp) {
    Write-Host "`n[3/5] Setting up Interactive Visual Chess MCP (tintins-chess-analysis)..." -ForegroundColor Cyan
    if (-not (Test-Path $McpDir)) {
        git clone --depth 1 https://github.com/Chess-analysis-mcp/tintins-chess-analysis.git $McpDir
    }
    $sysPy = (Get-Command python).Source
    Push-Location $McpDir
    try {
        # Use signed system Python to stay compatible with Windows Smart App Control
        if (Get-Command uv -ErrorAction SilentlyContinue) {
            uv sync --python $sysPy --python-preference only-system --no-install-project
        } else {
            & $sysPy -m venv .venv
            & ".\.venv\Scripts\pip.exe" install --quiet python-chess "mcp[cli]" fastapi uvicorn pydantic pydantic-settings
        }
    } finally {
        Pop-Location
    }

    $sfResolved = if ($StockfishPath) { $StockfishPath } else { "stockfish" }
    $snippet = [ordered]@{
        mcpServers = [ordered]@{
            "chess-review" = [ordered]@{
                command = (Join-Path $McpDir ".venv\Scripts\python.exe")
                args    = @("-m", "server.mcp_server")
                env     = [ordered]@{
                    PYTHONPATH             = $McpDir
                    CHESS_USERNAME         = $ChessUsername
                    STOCKFISH_PATH         = $sfResolved
                    CHESS_PROFILE_RECENT   = "100"
                    CHESS_PROFILE_LIFETIME = "all"
                }
            }
        }
    }
    $snippetPath = Join-Path $InstallDir "mcp_config.snippet.json"
    $snippet | ConvertTo-Json -Depth 5 | Set-Content -Path $snippetPath -Encoding UTF8
    Write-Host "Applying Chess Coach Suite upgrades (instant Stockfish explanations, playback UI, Google Gemini routing)..."
    & $sysPy (Join-Path $RepoRoot "apply_coach_upgrades.py") --target $McpDir
    Write-Host "Applying Lichess tournament board & piece skins..."
    & $sysPy (Join-Path $RepoRoot "apply_board_skin.py") --target $McpDir
    Write-Host "Interactive Chess MCP ready. Merge $snippetPath into your AI client's mcp_config.json." -ForegroundColor Green
} else {
    Write-Host "`n[3/5] Skipping MCP setup (-SkipMcp)." -ForegroundColor Yellow
}

if (-not $SkipDailySync) {
    Write-Host "`n[4/5] Setting up isolated Python venv & daily Chess.com sync..." -ForegroundColor Cyan
    Copy-Item (Join-Path $RepoRoot "sync_chess_games.py") (Join-Path $InstallDir "sync_chess_games.py") -Force
    Copy-Item (Join-Path $RepoRoot "analyze_patterns.py") (Join-Path $InstallDir "analyze_patterns.py") -Force
    Copy-Item (Join-Path $RepoRoot "requirements.txt") (Join-Path $InstallDir "requirements.txt") -Force

    @{ username = $ChessUsername } | ConvertTo-Json | Set-Content (Join-Path $InstallDir "config.json") -Encoding UTF8

    $venvDir = Join-Path $InstallDir ".venv"
    if (-not (Test-Path (Join-Path $venvDir "Scripts\python.exe"))) {
        python -m venv $venvDir
    }
    & (Join-Path $venvDir "Scripts\pip.exe") install --quiet -r (Join-Path $InstallDir "requirements.txt")

    Write-Host "Running initial Chess.com archive sync for '$ChessUsername'..."
    & (Join-Path $venvDir "Scripts\python.exe") (Join-Path $InstallDir "sync_chess_games.py") --username $ChessUsername --data-dir $InstallDir --no-analyze

    Write-Host "`n[5/5] Registering Windows Scheduled Task 'ChessComDailySync' at $SyncTime..." -ForegroundColor Cyan
    $pyw = Join-Path $venvDir "Scripts\pythonw.exe"
    $exec = if (Test-Path $pyw) { $pyw } else { Join-Path $venvDir "Scripts\python.exe" }
    $scriptPath = Join-Path $InstallDir "sync_chess_games.py"
    $action = New-ScheduledTaskAction -Execute $exec -Argument "`"$scriptPath`" --data-dir `"$InstallDir`"" -WorkingDirectory $InstallDir
    $trigger = New-ScheduledTaskTrigger -Daily -At $SyncTime
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
    Register-ScheduledTask -TaskName "ChessComDailySync" -Action $action -Trigger $trigger -Settings $settings -Description "Daily Chess.com PGN sync and Stockfish blunder report" -Force | Out-Null
    Write-Host "Scheduled Task 'ChessComDailySync' registered for $SyncTime daily." -ForegroundColor Green
} else {
    Write-Host "`n[4-5/5] Skipping daily sync setup (-SkipDailySync)." -ForegroundColor Yellow
}

Write-Host "`nAll set! Data & reports folder: $InstallDir" -ForegroundColor Cyan

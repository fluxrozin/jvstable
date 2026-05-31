#Requires -RunAsAdministrator
<#
.SYNOPSIS
    JVStable 自動化の完全アンインストール
.DESCRIPTION
    以下をすべて削除し、手動実行の状態に戻す:
    1. admin-ui の Windows サービス（NSSM）
    2. タスクスケジューラのタスク（realtime / morning / realtime-once-prev / realtime-once / realtime-once-next / night / audit）
    3. NSSM 自体（オプション）
    4. ログファイルの削除（オプション）
    アプリケーション本体・DB は削除しない。
.NOTES
    管理者権限の PowerShell で実行すること。
    詳細: docs/operations/automation.md
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ─────────────────────────────────────────────
# 設定値
# ─────────────────────────────────────────────

$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path
$LogDir      = Join-Path $ProjectRoot "logs"

$ServiceName   = "jvstable-admin-ui"
$TaskRealtime      = "JVStable-Realtime"
$TaskMorning       = "JVStable-Morning"
$TaskRealtimeOnce  = "JVStable-RealtimeOnce"
$TaskRealtimeOncePrev = "JVStable-RealtimeOncePrevDay"
$TaskRealtimeOnceNext = "JVStable-RealtimeOnceNextDay"
$TaskNight         = "JVStable-Night"
$TaskAudit         = "JVStable-Audit"

# ─────────────────────────────────────────────
# ユーティリティ関数
# ─────────────────────────────────────────────

function Write-Step {
    param([string]$Step, [string]$Message)
    Write-Host "`n[$Step] $Message" -ForegroundColor Yellow
}

function Write-Ok {
    param([string]$Message)
    Write-Host "  $Message" -ForegroundColor Green
}

function Write-Skip {
    param([string]$Message)
    Write-Host "  $Message" -ForegroundColor Gray
}

function Test-NssmServiceExists {
    param([string]$Name)
    $nssmCmd = Get-Command nssm -ErrorAction SilentlyContinue
    if (-not $nssmCmd) { return $false }
    $result = [string](nssm status $Name 2>&1)
    return ($result -notmatch "Can't open service")
}

# ─────────────────────────────────────────────
# 開始
# ─────────────────────────────────────────────

Write-Host "============================================" -ForegroundColor Cyan
Write-Host " JVStable 自動化アンインストーラー" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "以下を削除する:" -ForegroundColor White
Write-Host "  - Windows サービス: $ServiceName" -ForegroundColor White
Write-Host "  - タスク: $TaskRealtime, $TaskMorning, $TaskRealtimeOncePrev, $TaskRealtimeOnce, $TaskRealtimeOnceNext, $TaskNight, $TaskAudit" -ForegroundColor White
Write-Host "  - NSSM 自体（オプション）" -ForegroundColor White
Write-Host "  - ログファイル（オプション）" -ForegroundColor White
Write-Host ""
Write-Host "※ アプリケーション本体・DB は削除しない" -ForegroundColor Gray
Write-Host ""

$confirm = Read-Host "続行するか？ (y/N)"
if ($confirm -ne "y") {
    Write-Host "中断した。" -ForegroundColor Gray
    exit 0
}

# ─────────────────────────────────────────────
# Step 1: NSSM サービスの停止・削除
# ─────────────────────────────────────────────

Write-Step "1/4" "NSSM サービスの削除..."

if (Test-NssmServiceExists $ServiceName) {
    nssm stop $ServiceName 2>&1 | Out-Null
    nssm remove $ServiceName confirm 2>&1 | Out-Null
    Write-Ok "$ServiceName サービスを削除した"
} else {
    Write-Skip "$ServiceName サービスは存在しない（スキップ）"
}

# ─────────────────────────────────────────────
# Step 2: タスクスケジューラのタスク削除
# ─────────────────────────────────────────────

Write-Step "2/4" "タスクスケジューラのタスク削除..."

foreach ($taskName in @($TaskRealtime, $TaskMorning, $TaskRealtimeOncePrev, $TaskRealtimeOnce, $TaskRealtimeOnceNext, $TaskNight, $TaskAudit)) {
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($task) {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
        Write-Ok "$taskName を削除した"
    } else {
        Write-Skip "$taskName は存在しない（スキップ）"
    }
}

# ─────────────────────────────────────────────
# Step 3: NSSM 自体のアンインストール（オプション）
# ─────────────────────────────────────────────

Write-Step "3/4" "NSSM のアンインストール（オプション）..."

$nssmCmd = Get-Command nssm -ErrorAction SilentlyContinue
if ($nssmCmd) {
    $answer = Read-Host "  NSSM 自体もアンインストールするか？ (y/N)"
    if ($answer -eq "y") {
        $scoopCmd = Get-Command scoop -ErrorAction SilentlyContinue
        if ($scoopCmd) {
            scoop uninstall nssm
            Write-Ok "NSSM をアンインストールした"
        } else {
            Write-Host "  scoop が見つからない。手動で NSSM を削除すること。" -ForegroundColor Magenta
            Write-Host "  NSSM の場所: $($nssmCmd.Source)" -ForegroundColor Magenta
        }
    } else {
        Write-Skip "NSSM は残した"
    }
} else {
    Write-Skip "NSSM は既にインストールされていない"
}

# ─────────────────────────────────────────────
# Step 4: ログファイルの削除（オプション）
# ─────────────────────────────────────────────

Write-Step "4/4" "ログファイルの削除（オプション）..."

$LogFiles = @(
    (Join-Path $LogDir "admin-ui-out.log"),
    (Join-Path $LogDir "admin-ui-error.log")
)
if (Test-Path $LogDir) {
    $LogFiles += Get-ChildItem -Path $LogDir -File -ErrorAction SilentlyContinue |
        Where-Object {
            $_.Name -match '^(.+-month\d{2}\.log|real-time.*\.log|morning\.log|night\.log|audit\.log)$'
        } |
        ForEach-Object { $_.FullName }
}
$LogFiles = @($LogFiles | Select-Object -Unique)

$existingLogs = @($LogFiles | Where-Object { Test-Path $_ })
if ($existingLogs.Count -gt 0) {
    Write-Host "  以下のログファイルが存在する:" -ForegroundColor White
    foreach ($log in $existingLogs) {
        Write-Host "    - $log" -ForegroundColor White
    }
    $logAnswer = Read-Host "  ログファイルを削除するか？ (y/N)"
    if ($logAnswer -eq "y") {
        foreach ($log in $existingLogs) {
            Remove-Item $log -ErrorAction SilentlyContinue
        }
        Write-Ok "ログファイルを削除した"
    } else {
        Write-Skip "ログファイルは残した"
    }
} else {
    Write-Skip "削除対象のログファイルは存在しない（スキップ）"
}

# ─────────────────────────────────────────────
# 完了
# ─────────────────────────────────────────────

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host " アンインストール完了" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "手動実行に戻す場合:" -ForegroundColor White
Write-Host "  admin-ui : uv run jvstable admin-ui" -ForegroundColor White
Write-Host "  realtime : uv run jvstable realtime" -ForegroundColor White
Write-Host "  morning  : uv run jvstable load-data" -ForegroundColor White
Write-Host "  night    : uv run jvstable load-data" -ForegroundColor White

# ─────────────────────────────────────────────
# 検証
# ─────────────────────────────────────────────

Write-Host ""
Write-Host "--- 検証 ---" -ForegroundColor Yellow

# サービス確認
$nssmCmd = Get-Command nssm -ErrorAction SilentlyContinue
if ($nssmCmd) {
    $result = [string](nssm status $ServiceName 2>&1)
    if ($result -match "Can't open service") {
        Write-Ok "サービス $ServiceName : 削除済み"
    } else {
        Write-Host "  [WARN] サービス $ServiceName がまだ存在する: $result" -ForegroundColor Red
    }
}

# タスク確認
foreach ($taskName in @($TaskRealtime, $TaskMorning, $TaskRealtimeOncePrev, $TaskRealtimeOnce, $TaskRealtimeOnceNext, $TaskNight, $TaskAudit)) {
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if (-not $task) {
        Write-Ok "タスク $taskName : 削除済み"
    } else {
        Write-Host "  [WARN] タスク $taskName がまだ存在する" -ForegroundColor Red
    }
}

# ログファイル確認
$remainingLogs = @($LogFiles | Where-Object { Test-Path $_ })
if ($remainingLogs.Count -eq 0) {
    Write-Ok "ログファイル : 削除済みまたは存在しない"
} else {
    Write-Host "  [INFO] 残存ログファイル: $($remainingLogs -join ', ')" -ForegroundColor Gray
}

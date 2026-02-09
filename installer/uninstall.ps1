#Requires -RunAsAdministrator
<#
.SYNOPSIS
    JVStable 自動化の完全アンインストール
.DESCRIPTION
    以下をすべて削除し、手動実行の状態に戻す:
    1. admin-ui の Windows サービス（NSSM）
    2. タスクスケジューラのタスク（realtime / morning / night / audit）
    3. NSSM 自体（オプション）
    アプリケーション本体・DB・ログファイルは削除しない。
.NOTES
    管理者権限の PowerShell で実行すること。
    詳細: docs/app/operations/07-startup-automation.md
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ─────────────────────────────────────────────
# 設定値
# ─────────────────────────────────────────────

$ServiceName   = "jvstable-admin-ui"
$TaskRealtime  = "JVStable-Realtime"
$TaskMorning   = "JVStable-Morning"
$TaskNight     = "JVStable-Night"
$TaskAudit     = "JVStable-Audit"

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
    $result = nssm status $Name 2>&1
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
Write-Host "  - タスク: $TaskRealtime, $TaskMorning, $TaskNight, $TaskAudit" -ForegroundColor White
Write-Host "  - NSSM 自体（オプション）" -ForegroundColor White
Write-Host ""
Write-Host "※ アプリケーション本体・DB・ログは削除しない" -ForegroundColor Gray
Write-Host ""

$confirm = Read-Host "続行するか？ (y/N)"
if ($confirm -ne "y") {
    Write-Host "中断した。" -ForegroundColor Gray
    exit 0
}

# ─────────────────────────────────────────────
# Step 1: NSSM サービスの停止・削除
# ─────────────────────────────────────────────

Write-Step "1/3" "NSSM サービスの削除..."

if (Test-NssmServiceExists $ServiceName) {
    nssm stop $ServiceName 2>$null
    nssm remove $ServiceName confirm
    Write-Ok "$ServiceName サービスを削除した"
} else {
    Write-Skip "$ServiceName サービスは存在しない（スキップ）"
}

# ─────────────────────────────────────────────
# Step 2: タスクスケジューラのタスク削除
# ─────────────────────────────────────────────

Write-Step "2/3" "タスクスケジューラのタスク削除..."

foreach ($taskName in @($TaskRealtime, $TaskMorning, $TaskNight, $TaskAudit)) {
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

Write-Step "3/3" "NSSM のアンインストール（オプション）..."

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
# 完了
# ─────────────────────────────────────────────

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host " アンインストール完了" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "手動実行に戻す場合:" -ForegroundColor White
Write-Host "  admin-ui : uv run python -m jvstable.admin_ui.app" -ForegroundColor White
Write-Host "  realtime : uv run python -m jvstable.cli realtime" -ForegroundColor White
Write-Host "  morning  : uv run python -m jvstable.cli load-data" -ForegroundColor White
Write-Host "  night    : uv run python -m jvstable.cli load-data" -ForegroundColor White
Write-Host ""
Write-Host "ログファイルを削除する場合（オプション）:" -ForegroundColor Gray
Write-Host "  Remove-Item logs/admin-ui-out.log, logs/admin-ui-error.log, logs/realtime.log, logs/morning.log, logs/night.log, logs/audit.log -ErrorAction SilentlyContinue" -ForegroundColor Gray

# ─────────────────────────────────────────────
# 検証
# ─────────────────────────────────────────────

Write-Host ""
Write-Host "--- 検証 ---" -ForegroundColor Yellow

# サービス確認
$nssmCmd = Get-Command nssm -ErrorAction SilentlyContinue
if ($nssmCmd) {
    $result = nssm status $ServiceName 2>&1
    if ($result -match "Can't open service") {
        Write-Ok "サービス $ServiceName : 削除済み"
    } else {
        Write-Host "  [WARN] サービス $ServiceName がまだ存在する: $result" -ForegroundColor Red
    }
}

# タスク確認
foreach ($taskName in @($TaskRealtime, $TaskMorning, $TaskNight, $TaskAudit)) {
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if (-not $task) {
        Write-Ok "タスク $taskName : 削除済み"
    } else {
        Write-Host "  [WARN] タスク $taskName がまだ存在する" -ForegroundColor Red
    }
}

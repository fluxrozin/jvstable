<#
.SYNOPSIS
    JVStable 自動化の状態確認
.DESCRIPTION
    以下の状態を一覧表示する:
    - admin-ui サービス（NSSM）
    - タスクスケジューラのタスク（realtime / morning / realtime-once-next / night / audit）
    - 各ログファイルの最終更新日時
    管理者権限は不要。
#>

Set-StrictMode -Version Latest

# ─────────────────────────────────────────────
# 設定値
# ─────────────────────────────────────────────

$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path

$ServiceName   = "jvstable-admin-ui"
$TaskRealtime      = "JVStable-Realtime"
$TaskMorning       = "JVStable-Morning"
$TaskRealtimeOnce  = "JVStable-RealtimeOnce"
$TaskRealtimeOncePrev = "JVStable-RealtimeOncePrevDay"
$TaskRealtimeOnceNext = "JVStable-RealtimeOnceNextDay"
$TaskNight         = "JVStable-Night"
$TaskAudit         = "JVStable-Audit"
$LogDir        = Join-Path $ProjectRoot "logs"

# ─────────────────────────────────────────────
# 表示
# ─────────────────────────────────────────────

Write-Host "============================================" -ForegroundColor Cyan
Write-Host " JVStable 自動化ステータス" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "プロジェクト: $ProjectRoot"
Write-Host "確認日時:     $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"

# ─────────────────────────────────────────────
# 1. NSSM サービス
# ─────────────────────────────────────────────

Write-Host "`n--- サービス ---" -ForegroundColor Yellow

$nssmCmd = Get-Command nssm -ErrorAction SilentlyContinue
if ($nssmCmd) {
    $status = ([string](nssm status $ServiceName 2>&1)).Trim()
    if ($status -match "Can't open service") {
        Write-Host "  $ServiceName : " -NoNewline
        Write-Host "未登録" -ForegroundColor Gray
    } elseif ($status -eq "SERVICE_RUNNING") {
        Write-Host "  $ServiceName : " -NoNewline
        Write-Host $status -ForegroundColor Green
    } elseif ($status -eq "SERVICE_STOPPED") {
        Write-Host "  $ServiceName : " -NoNewline
        Write-Host $status -ForegroundColor Red
    } elseif ($status -eq "SERVICE_PAUSED") {
        Write-Host "  $ServiceName : " -NoNewline
        Write-Host "$status (クラッシュループ - 再登録が必要)" -ForegroundColor Red
    } else {
        Write-Host "  $ServiceName : " -NoNewline
        Write-Host $status -ForegroundColor Magenta
    }
} else {
    Write-Host "  NSSM: " -NoNewline
    Write-Host "未インストール" -ForegroundColor Gray
}

# ─────────────────────────────────────────────
# 2. タスクスケジューラ
# ─────────────────────────────────────────────

Write-Host "`n--- タスクスケジューラ ---" -ForegroundColor Yellow

# 実行時刻の昇順（推奨運用 automation.md §1.1）
foreach ($taskName in @(
        $TaskRealtimeOncePrev,
        $TaskRealtimeOnce,
        $TaskMorning,
        $TaskRealtime,
        $TaskRealtimeOnceNext,
        $TaskNight,
        $TaskAudit
    )) {
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($task) {
        $info = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction SilentlyContinue
        $stateColor = switch ($task.State) {
            "Ready"   { "Green" }
            "Running" { "Cyan" }
            "Disabled" { "Red" }
            default   { "Magenta" }
        }

        Write-Host "  $taskName :" -NoNewline
        Write-Host " $($task.State)" -ForegroundColor $stateColor

        # トリガー情報
        $triggerTimes = @(
            foreach ($trigger in $task.Triggers) {
                if ($trigger.StartBoundary) {
                    ([datetime]$trigger.StartBoundary).ToString("HH:mm")
                }
            }
        ) | Sort-Object
        foreach ($time in $triggerTimes) {
            Write-Host "    スケジュール: 毎日 $time" -ForegroundColor White
        }

        # 前回実行
        # 未実行時: LastTaskResult=267011 (SCHED_S_TASK_HAS_NOT_RUN), LastRunTime=1999-11-30
        $hasRun = $info -and $info.LastTaskResult -ne 267011 -and
                  $info.LastRunTime -and
                  $info.LastRunTime -ne [datetime]::MinValue -and
                  $info.LastRunTime.Year -gt 2000
        if ($hasRun) {
            $lastRun = $info.LastRunTime.ToString("yyyy-MM-dd HH:mm:ss")
            $resultCode = $info.LastTaskResult
            $resultColor = if ($resultCode -eq 0) { "Green" } else { "Magenta" }
            Write-Host "    前回実行: $lastRun (結果: $resultCode)" -ForegroundColor $resultColor
        } else {
            Write-Host "    前回実行: 未実行" -ForegroundColor Gray
        }

        # 次回実行
        if ($info -and $info.NextRunTime -and $info.NextRunTime -ne [datetime]::MinValue) {
            $nextRun = $info.NextRunTime.ToString("yyyy-MM-dd HH:mm:ss")
            Write-Host "    次回実行: $nextRun" -ForegroundColor White
        }
    } else {
        Write-Host "  $taskName : " -NoNewline
        Write-Host "未登録" -ForegroundColor Gray
    }
}

# ─────────────────────────────────────────────
# 3. ログファイル
# ─────────────────────────────────────────────

Write-Host "`n--- ログファイル ---" -ForegroundColor Yellow

$monthSuffix = (Get-Date).Month.ToString("00")
$logFiles = @(
    @{ Name = "admin-ui (stdout)"; File = "admin-ui-out.log" },
    @{ Name = "admin-ui (stderr)"; File = "admin-ui-error.log" },
    @{ Name = "realtime";          File = "realtime-month$monthSuffix.log" },
    @{ Name = "load-data";         File = "load-data-month$monthSuffix.log" },
    @{ Name = "realtime-once";     File = "realtime-once-month$monthSuffix.log" },
    @{ Name = "check-integrity";   File = "check-integrity-month$monthSuffix.log" },
    @{ Name = "check-stubs";       File = "check-stubs-month$monthSuffix.log" }
)

foreach ($log in $logFiles) {
    $path = Join-Path $LogDir $log.File
    if (Test-Path $path) {
        $fileInfo = Get-Item $path
        $size = if ($fileInfo.Length -gt 1MB) {
            "{0:N1} MB" -f ($fileInfo.Length / 1MB)
        } elseif ($fileInfo.Length -gt 1KB) {
            "{0:N1} KB" -f ($fileInfo.Length / 1KB)
        } else {
            "$($fileInfo.Length) B"
        }
        $modified = $fileInfo.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
        Write-Host "  $($log.Name): $size (最終更新: $modified)" -ForegroundColor White
    } else {
        Write-Host "  $($log.Name): " -NoNewline
        Write-Host "なし ($($log.File))" -ForegroundColor Gray
    }
}

# 旧ファイル名（移行前）が残っている場合のみ表示
$legacyLogs = Get-ChildItem -Path $LogDir -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '^(real-time|morning|night|audit|real-time-once)' }
if ($legacyLogs) {
    Write-Host "  （旧ログ名）:" -ForegroundColor DarkGray
    foreach ($legacy in $legacyLogs) {
        Write-Host "    $($legacy.Name)" -ForegroundColor DarkGray
    }
}

# ─────────────────────────────────────────────
# 4. 前提条件
# ─────────────────────────────────────────────

Write-Host "`n--- 前提条件 ---" -ForegroundColor Yellow

# .venv
$venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (Test-Path $venvPython) {
    Write-Host "  .venv: " -NoNewline
    Write-Host "OK" -ForegroundColor Green
} else {
    Write-Host "  .venv: " -NoNewline
    Write-Host "見つからない ($venvPython)" -ForegroundColor Red
}

# uv
$uvExe = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
if (Test-Path $uvExe) {
    Write-Host "  uv:    " -NoNewline
    Write-Host "OK" -ForegroundColor Green
} else {
    Write-Host "  uv:    " -NoNewline
    Write-Host "見つからない ($uvExe)" -ForegroundColor Red
}

# NSSM
if ($nssmCmd) {
    Write-Host "  nssm:  " -NoNewline
    Write-Host "OK ($($nssmCmd.Source))" -ForegroundColor Green
} else {
    Write-Host "  nssm:  " -NoNewline
    Write-Host "未インストール" -ForegroundColor Red
}

Write-Host ""

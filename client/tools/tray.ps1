# SD generation station with a persistent tray, background-thread edition.
#
# Previous bug: menu callbacks sent HTTP directly, so Start Desktop Backend waited 56 seconds for A1111 cold start and the 15-second status refresh sent two requests, while WinForms menus and timers share the UI thread, freezing menu clicks and openings.
#
# Split into a background runspace that sends requests, fetches the client, polls status, and writes state plus a UI thread that reads state every second for tray updates without touching the network.
#
# Since 2026-09-28 the tray no longer starts the client, which is the job of the desktop or Start menu SD Generator shortcut through launcher.py; the tray only controls phone channel, backend, and exit after the client is running, and the old 3-second HTTP probe fallback could relaunch the client and reopen a closed window.

param(
    [switch]$DumpMenu,
    [ValidateSet('', 'zh', 'ja', 'en')]
    [string]$Language = '',
    [string]$LanguageFile = ''
)

$ErrorActionPreference = 'Stop'

# All paths follow the script location under the client tools directory because drive letters and directory names differ after redistribution.
$ClientDir = Split-Path -Parent $PSScriptRoot
$LanguagePath = if ($LanguageFile) {
    [System.IO.Path]::GetFullPath($LanguageFile)
} else {
    Join-Path $ClientDir 'data\web-ui-language.txt'
}

# The tray is a background resident process where failures are invisible to anyone, so it must keep its own log.
$LogPath = Join-Path $ClientDir 'data\logs\tray.log'
function Write-TrayLog([string]$text) {
    try {
        $dir = Split-Path -Parent $LogPath
        if (-not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
        }
        "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $text" |
            Add-Content -LiteralPath $LogPath -Encoding UTF8
    } catch { }
}

function Get-TrayLanguage([string]$preferred = '') {
    if ($preferred -in @('zh', 'ja', 'en')) {
        return $preferred
    }
    try {
        $saved = (Get-Content -LiteralPath $LanguagePath -Raw -Encoding UTF8).Trim().ToLowerInvariant()
        if ($saved -in @('zh', 'ja', 'en')) {
            return $saved
        }
    } catch { }
    $system = [System.Globalization.CultureInfo]::CurrentUICulture.TwoLetterISOLanguageName.ToLowerInvariant()
    if ($system -in @('zh', 'ja', 'en')) {
        return $system
    }
    return 'en'
}

function Get-TrayLabels([string]$trayLanguage) {
    switch ($trayLanguage) {
        'zh' {
            return [ordered]@{
                open = '打开界面'
                pair = '打开配对页'
                startMobile = '启动手机通道'
                stopMobile = '关闭手机通道'
                startBackend = '启动电脑后端（A1111）'
                restartBackend = '重启电脑后端（A1111）'
                quit = '退出客户端'
                quitFailed = '出图台未能退出，请稍后重试。'
            }
        }
        'ja' {
            return [ordered]@{
                open = '画面を開く'
                pair = 'ペアリングページを開く'
                startMobile = 'スマホ接続を開始'
                stopMobile = 'スマホ接続を停止'
                startBackend = 'PC バックエンドを起動（A1111）'
                restartBackend = 'PC バックエンドを再起動（A1111）'
                quit = 'クライアントを終了'
                quitFailed = 'SD Studio を終了できませんでした。しばらくして再試行してください。'
            }
        }
        default {
            return [ordered]@{
                open = 'Open app'
                pair = 'Open pairing page'
                startMobile = 'Start phone connection'
                stopMobile = 'Stop phone connection'
                startBackend = 'Start PC backend (A1111)'
                restartBackend = 'Restart PC backend (A1111)'
                quit = 'Quit client'
                quitFailed = 'Could not quit SD Studio. Try again shortly.'
            }
        }
    }
}

if ($DumpMenu) {
    $resolved = Get-TrayLanguage $Language
    [ordered]@{
        language = $resolved
        labels = Get-TrayLabels $resolved
    } | ConvertTo-Json -Depth 3
    exit 0
}

trap {
    Write-TrayLog "异常退出：$($_.Exception.GetType().Name): $($_.Exception.Message)"
    exit 1
}

# Single-instance lock: launcher.py also starts the tray whenever the UI opens, so this must be idempotent and the already-running instance exits immediately without creating a second icon; use Local rather than Global because ordinary users need extra privileges to create Global objects.
$trayHasher = [System.Security.Cryptography.SHA256]::Create()
try {
    $trayKey = [System.BitConverter]::ToString($trayHasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($ClientDir.ToUpperInvariant()))).Replace('-', '')
} finally {
    $trayHasher.Dispose()
}
$mutex = New-Object System.Threading.Mutex($false, ('Local\SDStudioTray-' + $trayKey))
if (-not $mutex.WaitOne(0)) {
    Write-TrayLog "已有托盘在跑，这次直接退出（pid=$PID）"
    exit 0
}

Write-TrayLog "托盘启动（pid=$PID，客户端目录 $ClientDir）"

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$Port = 7870
$SettingsPath = Join-Path $ClientDir 'data\settings.json'
if (Test-Path -LiteralPath $SettingsPath) {
    try {
        $settings = Get-Content -LiteralPath $SettingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($settings.client_port) { $Port = [int]$settings.client_port }
    } catch { }
}
$Base = "http://127.0.0.1:$Port"
$IconPath = Join-Path $ClientDir 'assets\tray.ico'

$Browser = @(
    'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    'C:\Program Files\Google\Chrome\Application\chrome.exe',
    'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe'
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1

# The single communication channel between the UI thread and background thread.
$state = [hashtable]::Synchronized(@{
    stop    = $false
    command = ''
    finish  = $false
    quitFailed = $false
    windowTitle = "SD Studio · $Port"
    clientPidFile = Join-Path $ClientDir 'data\logs\client.pid'
    # The background runspace cannot see script-scope variables, so pass paths together with state.
    quitMarker = Join-Path $ClientDir 'data\logs\client-quit.marker'
    logPath    = $LogPath
})

$worker = {
    param($state, $Base)

    function Write-WorkerLog([string]$text) {
        try {
            "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $text" |
                Add-Content -LiteralPath $state.logPath -Encoding UTF8
        } catch { }
    }

    # Only send the request regardless of whether the client is running because the shortcut starts the client, and silently ignore commands when the client is down.
    function Invoke-Api([string]$path, [int]$timeout = 15) {
        try {
            return Invoke-RestMethod -Method POST -Uri "$Base$path" -TimeoutSec $timeout
        } catch {
            return $null
        }
    }

    $tick = 0          # Loop counter used to probe the client every 10 seconds.
    $offline = 0       # Number of consecutive probe failures.

    while (-not $state.stop) {
        $command = $state.command
        if ($command) {
            $state.command = ''
            switch ($command) {
                'start-mobile' {
                    [void](Invoke-Api '/api/mobile/start')
                }
                'stop-mobile' {
                    [void](Invoke-Api '/api/mobile/stop' 15)
                }
                'start-backend' {
                    [void](Invoke-Api '/api/engine/start' 180)
                }
                'restart-backend' {
                    # Restart runs on the server in the background, with stop and cold start taking about one minute, and this side only initiates it.
                    [void](Invoke-Api '/api/engine/restart' 30)
                }
                'quit-client' {
                    $result = $null
                    try {
                        $clientPid = [int](Get-Content -LiteralPath $state.clientPidFile -TotalCount 1)
                        $client = Invoke-RestMethod -Method GET -Uri "$Base/api/status" -TimeoutSec 6
                        if ($clientPid -gt 0 -and $clientPid -eq $client.server.pid) {
                            $result = Invoke-Api '/api/quit' 60
                        }
                    } catch { Write-WorkerLog "退出本实例失败：$($_.Exception.Message)" }
                    if (!$result.ok) {
                        $state.quitFailed = $true
                        break
                    }
                    Start-Sleep -Milliseconds 800
                    Get-Process -ErrorAction SilentlyContinue |
                        Where-Object { $_.MainWindowTitle -eq $state.windowTitle } |
                        ForEach-Object { [void]$_.CloseMainWindow() }
                    # Exiting the client removes the tray icon too (user choice 2026-09-27); next use needs no memory because double-clicking the SD Studio shortcut makes launcher.py check for the tray and start it if absent.
                    $state.finish = $true
                }
            }
        }

        # The UI Exit action leaves this flag so Exit removes the tray icon too, otherwise the icon lingers and Open UI only shows connection refused.
        if (Test-Path -LiteralPath $state.quitMarker) {
            Remove-Item -LiteralPath $state.quitMarker -Force -ErrorAction SilentlyContinue
            Write-WorkerLog '界面上点了退出，托盘跟着收掉'
            $state.finish = $true
        }

        # If the client crashes or is killed, remove the tray after a while because a stale icon is misleading; 90 seconds leaves room for the launcher restart window.
        $tick++
        if ($tick % 10 -eq 0) {
            $alive = $false
            try {
                [void](Invoke-RestMethod -Method GET -Uri "$Base/api/status" -TimeoutSec 5)
                $alive = $true
            } catch { }
            if ($alive) {
                $offline = 0
            } else {
                $offline++
                if ($offline -ge 9) {
                    Write-WorkerLog '客户端一直没响应，托盘跟着收掉'
                    $state.finish = $true
                }
            }
        }

        Start-Sleep -Milliseconds 1000
    }
}

$powerShell = [powershell]::Create()
[void]$powerShell.AddScript($worker).AddArgument($state).AddArgument($Base)
$async = $powerShell.BeginInvoke()

# Icons and menus; these only mutate $state and send no requests.
$tray = New-Object System.Windows.Forms.NotifyIcon
if (Test-Path -LiteralPath $IconPath) {
    $tray.Icon = New-Object System.Drawing.Icon($IconPath)
} else {
    # Work even if the icon is missing and never let one .ico stop the whole tray from starting.
    $tray.Icon = [System.Drawing.SystemIcons]::Application
}
$tray.Visible = $true
$tray.Text = 'SD Studio'

function Open-Window([string]$path) {
    $url = "$Base$path"
    if ($Browser) {
        Start-Process -FilePath $Browser -ArgumentList "--app=$url", '--window-size=1500,950'
    } else {
        Start-Process $url
    }
}

$menu = New-Object System.Windows.Forms.ContextMenuStrip
$openItem = New-Object System.Windows.Forms.ToolStripMenuItem
$pairItem = New-Object System.Windows.Forms.ToolStripMenuItem
$startMobileItem = New-Object System.Windows.Forms.ToolStripMenuItem
$stopMobileItem = New-Object System.Windows.Forms.ToolStripMenuItem
$startBackendItem = New-Object System.Windows.Forms.ToolStripMenuItem
$restartBackendItem = New-Object System.Windows.Forms.ToolStripMenuItem
$quitItem = New-Object System.Windows.Forms.ToolStripMenuItem
$openItem.add_Click({ Open-Window '/' })
$pairItem.add_Click({ Open-Window '/pair' })
$startMobileItem.add_Click({ $state.command = 'start-mobile' })
$stopMobileItem.add_Click({ $state.command = 'stop-mobile' })
$startBackendItem.add_Click({ $state.command = 'start-backend' })
$restartBackendItem.add_Click({ $state.command = 'restart-backend' })
$quitItem.add_Click({ $state.command = 'quit-client' })
[void]$menu.Items.Add($openItem)
[void]$menu.Items.Add($pairItem)
[void]$menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator))
[void]$menu.Items.Add($startMobileItem)
[void]$menu.Items.Add($stopMobileItem)
[void]$menu.Items.Add($startBackendItem)
[void]$menu.Items.Add($restartBackendItem)
[void]$menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator))
[void]$menu.Items.Add($quitItem)
$tray.ContextMenuStrip = $menu
$tray.add_MouseDoubleClick({ Open-Window '/' })

$trayLanguage = ''
$uiTick = 0
function Update-TrayLanguage {
    $next = Get-TrayLanguage
    if ($next -eq $script:trayLanguage) {
        return
    }
    $labels = Get-TrayLabels $next
    $script:openItem.Text = $labels.open
    $script:pairItem.Text = $labels.pair
    $script:startMobileItem.Text = $labels.startMobile
    $script:stopMobileItem.Text = $labels.stopMobile
    $script:startBackendItem.Text = $labels.startBackend
    $script:restartBackendItem.Text = $labels.restartBackend
    $script:quitItem.Text = $labels.quit
    $script:trayLanguage = $next
    Write-TrayLog "托盘语言：$next"
}

function Refresh-Ui {
    # The hover tooltip is always just the app name per the 2026-09-28 user request with no status and no appearing or disappearing; the old code built a running/mobile/alive status string polled every 5 seconds, which flickered during client restart when probe failures fell back to the name, so the tray stays quiet and status belongs inside the UI.
    if ($state.finish) {
        $state.stop = $true
        $timer.Stop()
        $tray.Visible = $false
        $tray.Dispose()
        Write-TrayLog '客户端已退出，结束托盘进程并释放单实例锁'
        [System.Windows.Forms.Application]::ExitThread()
        # Background worker runspaces may leave PowerShell processes behind, so truly end the process or next startup misjudges that a tray is already running.
        [Environment]::Exit(0)
        return
    }
    Update-TrayLanguage
    if ($state.quitFailed) {
        $state.quitFailed = $false
        $tray.ShowBalloonTip(4000, 'SD Studio', (Get-TrayLabels $script:trayLanguage).quitFailed,
            [System.Windows.Forms.ToolTipIcon]::Warning)
    }
    if (-not $tray.Visible) {
        $tray.Visible = $true
        Write-TrayLog '托盘图标被系统隐藏，已重新显示'
    }
    $uiTick++
    if ($uiTick % 300 -eq 0 -and -not $menu.Visible) {
        # Explorer sometimes drops the notification icon while the process and mutex remain, so re-register every 5 minutes when the menu is closed.
        $tray.Visible = $false
        $tray.Visible = $true
        Write-TrayLog '托盘图标自检刷新'
    }
    $tray.Text = 'SD Studio'
}

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 1000
$timer.add_Tick({ Refresh-Ui })
$timer.Start()

Update-TrayLanguage
Refresh-Ui

[System.Windows.Forms.Application]::Run()
$timer.Stop()
$state.stop = $true
$tray.Visible = $false
$tray.Dispose()
Write-TrayLog "托盘正常退出"

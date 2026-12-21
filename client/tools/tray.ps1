# SD 出图台 · 托盘常驻（后台线程版）
#
# 上一版的毛病：菜单回调里直接发 HTTP。「启动电脑后端」要等 A1111 冷启动 56 秒、
# 状态刷新每 15 秒也要发两个请求 —— 而 WinForms 的菜单和定时器都跑在 UI 线程上，
# 于是点菜单、开菜单都会僵住。
#
# 现在拆成两边：
#   后台线程（独立 runspace）：发请求、拉客户端、轮询状态，结果写进 $state
#   界面线程：一秒读一次 $state，只负责改托盘提示和弹气泡 —— 不碰网络，所以永远不卡
#
# 2026-09-28 起托盘**不再负责启动客户端**：
#   起客户端是桌面/开始菜单「SD 出图台」快捷方式（launcher.py）的事。
#   托盘只管「客户端已经跑起来之后」的那些开关（手机通道 / 后端 / 退出）。
#   之前这里有个「客户端没跑就自动拉起」的兜底，判断依据是一次 3 秒超时的
#   HTTP 探测；客户端刚启动那阵子探测会失败，于是托盘又去调一次 launcher ——
#   结果就是用户关掉窗口后，过一会儿又冒出一个新窗口。

param(
    [switch]$DumpMenu,
    [ValidateSet('', 'zh', 'ja', 'en')]
    [string]$Language = '',
    [string]$LanguageFile = ''
)

$ErrorActionPreference = 'Stop'

# 路径全部跟着这个脚本自己走：这份文件在 <客户端目录>\tools\ 下面。
# 分发给别人之后盘符、目录名都不一样，写死就等于装不上。
$ClientDir = Split-Path -Parent $PSScriptRoot
$LanguagePath = if ($LanguageFile) {
    [System.IO.Path]::GetFullPath($LanguageFile)
} else {
    Join-Path $ClientDir 'data\web-ui-language.txt'
}

# 托盘是后台常驻进程，出问题没人看得见 —— 所以它必须自己留日志。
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

# 单实例锁：启动器（launcher.py）每次开界面都会顺手拉起托盘，所以这里必须幂等 ——
# 已经在跑的那一次立刻退出，不会堆出第二个图标。
# 用 Local\ 而不是 Global\：普通用户创建 Global 对象需要额外权限。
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

# 界面线程和后台线程之间唯一的通信通道
$state = [hashtable]::Synchronized(@{
    stop    = $false
    command = ''
    finish  = $false
    quitFailed = $false
    windowTitle = "SD Studio · $Port"
    clientPidFile = Join-Path $ClientDir 'data\logs\client.pid'
    # 后台 runspace 里拿不到脚本作用域的变量，路径随 $state 一起传过去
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

    # 只发请求，不管客户端起没起 —— 起客户端是快捷方式的事（见文件开头的说明）。
    # 客户端没跑时这些命令就是发不出去，静默失败即可。
    function Invoke-Api([string]$path, [int]$timeout = 15) {
        try {
            return Invoke-RestMethod -Method POST -Uri "$Base$path" -TimeoutSec $timeout
        } catch {
            return $null
        }
    }

    $tick = 0          # 循环计数：用来每 10 秒探一次客户端
    $offline = 0       # 连续多少次探测失败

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
                    # 重启在服务端是后台跑的（停 + 冷启动约 1 分钟），这里只负责发起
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
                    # 退出客户端 = 连图标一起收掉（2026-09-27 用户选定）。
                    # 再想用的时候不用记：双击「SD 出图台」快捷方式时，
                    # launcher.py 会检查托盘在不在，不在就顺手带起来。
                    $state.finish = $true
                }
            }
        }

        # 界面上的「退出」会留下这个标记：用户要求点了退出就把托盘一起收掉，
        # 不然图标还亮着，再点「打开界面」只会是一张「拒绝连接」。
        if (Test-Path -LiteralPath $state.quitMarker) {
            Remove-Item -LiteralPath $state.quitMarker -Force -ErrorAction SilentlyContinue
            Write-WorkerLog '界面上点了退出，托盘跟着收掉'
            $state.finish = $true
        }

        # 客户端要是没在跑（崩了、被任务管理器杀了），过一段时间也把托盘收掉 ——
        # 图标留着只会误导。90 秒是给启动器的重启窗口留的余量。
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

# ---- 图标与菜单（都只改 $state，不发请求）----
$tray = New-Object System.Windows.Forms.NotifyIcon
if (Test-Path -LiteralPath $IconPath) {
    $tray.Icon = New-Object System.Drawing.Icon($IconPath)
} else {
    # 图标丢了也要能用，不要因为一个 .ico 让整个托盘起不来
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
    # 悬停提示固定就是应用名（2026-09-28 用户要求：不要状态、也不要一会有一会没）。
    # 之前这里按 running/mobile/alive 拼状态串，而状态每 5 秒才轮询一次：客户端正在
    # 重启时那次探测会失败，文字就退回纯名字、下次轮询又变回来 —— 看起来就是闪烁。
    # 想再看状态就去界面里看，托盘保持安静。
    if ($state.finish) {
        $state.stop = $true
        $timer.Stop()
        $tray.Visible = $false
        $tray.Dispose()
        Write-TrayLog '客户端已退出，结束托盘进程并释放单实例锁'
        [System.Windows.Forms.Application]::ExitThread()
        # 后台 worker 的 runspace 可能让 PowerShell 进程残留在后台；
        # 这里必须真正结束进程，否则下次启动会误判“已有托盘在跑”。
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
        # Explorer / 通知区域偶尔会丢图标而进程和 mutex 仍在；
        # 每 5 分钟在菜单未打开时重注册一次，代价很小。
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

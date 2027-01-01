# OpenSky in the notification area: one icon that starts OpenSky (the brain,
# its Control Center and, when it is built, the Windows client) and stops what
# it started. Runs from opensky-tray.cmd, with Windows PowerShell; no other
# program.
#
# -SelfTest does the same clicks the menu does on a real message loop, prints
# what it found and exits 0 only when everything it started also stopped. It
# is a diagnostic, not something the tray runs for you.
param(
  [int]$Port = 8775,
  [int]$CenterPort = 0,
  [switch]$SelfTest
)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$script:brain = $null
$script:client = $null
$script:centerPort = 0
$script:selfTestOk = $false

function Say([string]$line) {
  if ($SelfTest) {
    [Console]::Out.WriteLine($line)
    [Console]::Out.Flush()
  }
}

function Test-Port([int]$p) {
  if ($p -le 0) { return $false }
  $client = New-Object System.Net.Sockets.TcpClient
  try {
    $client.Connect('127.0.0.1', $p)
    return $true
  } catch {
    return $false
  } finally {
    $client.Close()
  }
}

function Test-Brain {
  return (Test-Port $Port)
}

# The Control Center's default port 8777 is also used by other local tools, so
# pick the first free port at or after the preferred one.
function Get-FreeCenterPort([int]$preferred) {
  foreach ($c in $preferred..($preferred + 15)) {
    if ($c -le 65535 -and -not (Test-Port $c)) { return $c }
  }
  return 0
}

function Start-Brain([int]$center) {
  $serveArgs = @('--port', "$Port", '--center-port', "$center", '--open-center')
  # Installed layout: the bundled interpreter is the one that matters. The
  # launcher script is also present in a checkout, where the interpreter is not.
  $bundled = Join-Path $PSScriptRoot 'brain\python\python.exe'
  $cmd = Join-Path $PSScriptRoot 'opensky-brain.cmd'
  if ((Test-Path $bundled) -and (Test-Path $cmd)) {
    return Start-Process -FilePath $cmd -ArgumentList $serveArgs -PassThru -WindowStyle Hidden
  }
  # In a checkout: run the brain from the repo's own venv.
  $root = Join-Path $PSScriptRoot '..\..\..'
  $py = Join-Path $root '.venv\Scripts\python.exe'
  if (Test-Path $py) {
    return Start-Process -FilePath $py -ArgumentList (@('-m', 'opensky.cli', 'serve') + $serveArgs) -PassThru -WindowStyle Hidden -WorkingDirectory $root
  }
  return $null
}

function Wait-Brain([int]$tries = 240) {
  for ($i = 0; $i -lt $tries; $i++) {
    if (Test-Brain) { return $true }
    if ($script:brain -and $script:brain.HasExited) { return $false }
    [System.Windows.Forms.Application]::DoEvents()
    Start-Sleep -Milliseconds 250
  }
  return $false
}

# Returns 'started', 'missing' (the Rust client is not built in this folder),
# or 'port' (the client only knows the default brain port).
function Start-Client {
  $exe = Join-Path $PSScriptRoot 'bin\opensky-windows.exe'
  $cmd = Join-Path $PSScriptRoot 'opensky.cmd'
  if (-not (Test-Path $exe) -or -not (Test-Path $cmd)) { return 'missing' }
  if ($Port -ne 8775) { return 'port' }
  $script:client = Start-Process -FilePath $cmd -WorkingDirectory $PSScriptRoot -PassThru
  return 'started'
}

function Invoke-Start {
  if (Test-Brain) {
    $tray.ShowBalloonTip(2000, 'OpenSky', 'OpenSky is already running.', [System.Windows.Forms.ToolTipIcon]::Info)
    return
  }
  $preferred = 8777
  if ($CenterPort -gt 0) { $preferred = $CenterPort }
  $script:centerPort = Get-FreeCenterPort $preferred
  if ($script:centerPort -le 0) {
    $tray.ShowBalloonTip(3000, 'OpenSky', 'No free port for the Control Center.', [System.Windows.Forms.ToolTipIcon]::Warning)
    return
  }
  $script:brain = Start-Brain -center $script:centerPort
  if (-not $script:brain) {
    $tray.ShowBalloonTip(3000, 'OpenSky', 'OpenSky is not installed in this folder.', [System.Windows.Forms.ToolTipIcon]::Warning)
    return
  }
  if (-not (Wait-Brain)) {
    $script:brain = $null
    $tray.ShowBalloonTip(4000, 'OpenSky', 'OpenSky did not start. Run opensky serve in a terminal to see why.', [System.Windows.Forms.ToolTipIcon]::Warning)
    return
  }
  $state = Start-Client
  if ($state -eq 'started') {
    $tray.ShowBalloonTip(3000, 'OpenSky', 'OpenSky is running: brain, Control Center and client.', [System.Windows.Forms.ToolTipIcon]::Info)
  } elseif ($state -eq 'missing') {
    $tray.ShowBalloonTip(5000, 'OpenSky', 'Brain and Control Center are running. The Windows client is not built in this folder (bin\opensky-windows.exe is missing), so no client was started.', [System.Windows.Forms.ToolTipIcon]::Warning)
  } else {
    $tray.ShowBalloonTip(5000, 'OpenSky', "Brain and Control Center are running on port $Port. The client was not started: it connects to the default port 8775 only.", [System.Windows.Forms.ToolTipIcon]::Warning)
  }
}

function Stop-Owned($proc) {
  if ($proc -and -not $proc.HasExited) {
    # taskkill takes the whole tree (the client may have started helpers of
    # its own). If it cannot be run, stop at least the process this icon owns.
    & taskkill.exe /PID $proc.Id /T /F 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
      Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    }
  }
}

function Stop-OpenSky {
  # Only what this icon started is stopped; a brain that was already running
  # when the tray opened is left alone.
  Stop-Owned $script:client
  Stop-Owned $script:brain
  $script:client = $null
  $script:brain = $null
}

$tray = New-Object System.Windows.Forms.NotifyIcon
$tray.Text = 'OpenSky'
$exe = Join-Path $PSScriptRoot 'bin\opensky-windows.exe'
if (Test-Path $exe) {
  $tray.Icon = [System.Drawing.Icon]::ExtractAssociatedIcon($exe)
} else {
  $tray.Icon = [System.Drawing.SystemIcons]::Application
}

$menu = New-Object System.Windows.Forms.ContextMenuStrip
$startItem = $menu.Items.Add('Start OpenSky')
$stopItem = $menu.Items.Add('Stop OpenSky')
$menu.Items.Add('-') | Out-Null
$quitItem = $menu.Items.Add('Quit')

$startItem.Add_Click({ Invoke-Start })
$stopItem.Add_Click({ Stop-OpenSky })
$quitItem.Add_Click({
  Stop-OpenSky
  $tray.Visible = $false
  $tray.Dispose()
  [System.Windows.Forms.Application]::Exit()
})

$tray.ContextMenuStrip = $menu
$tray.Add_DoubleClick({ $startItem.PerformClick() })
$tray.Visible = $true

if ($SelfTest) {
  # Variables an event handler writes must be $script: scoped: the handler runs
  # in its own scope and plain assignments would be lost between ticks.
  $script:selfPhase = 0
  $script:selfBusy = $false
  $script:timer = New-Object System.Windows.Forms.Timer
  $script:timer.Interval = 500
  $script:timer.Add_Tick({
    if ($script:selfBusy) { return }
    $script:selfBusy = $true
    try {
    if ($script:selfPhase -eq 0) {
      $script:selfPhase = 1
      Say ("tray icon visible: {0}; menu: {1}" -f $tray.Visible, (($menu.Items | ForEach-Object { $_.Text }) -join ', '))
      $startItem.PerformClick()
      $alive = ($null -ne $script:brain) -and (-not $script:brain.HasExited)
      Say ("after Start: brain process={0} alive={1} pid={2}" -f ($null -ne $script:brain), $alive, $(if ($script:brain) { $script:brain.Id } else { 0 }))
      Say ("brain port {0} answers: {1}" -f $Port, (Test-Brain))
      $centerUp = $false
      if ($script:centerPort -gt 0) {
        try {
          $res = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/" -f $script:centerPort) -UseBasicParsing -TimeoutSec 5
          $centerUp = $true
          Say ("control center port {0} answers: True (HTTP {1})" -f $script:centerPort, [int]$res.StatusCode)
        } catch {
          $r = $_.Exception.Response
          if ($r) { $centerUp = $true; Say ("control center port {0} answers: True (HTTP {1})" -f $script:centerPort, [int]$r.StatusCode) }
          else { Say ("control center port {0} answers: False ({1})" -f $script:centerPort, $_.Exception.Message) }
        }
      }
      $clientAlive = ($null -ne $script:client) -and (-not $script:client.HasExited)
      Say ("client started: {0}" -f $clientAlive)
      $script:selfTestOk = $alive -and (Test-Brain) -and $centerUp
      $script:timer.Start()
    } elseif ($script:selfPhase -eq 1) {
      $script:selfPhase = 2
      $brainPid = 0
      if ($script:brain) { $brainPid = $script:brain.Id }
      $stopItem.PerformClick()
      $closed = $false
      for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 250
        [System.Windows.Forms.Application]::DoEvents()
        $still = Get-Process -Id $brainPid -ErrorAction SilentlyContinue
        if (($null -eq $still) -and (-not (Test-Brain))) { $closed = $true; break }
      }
      $still = Get-Process -Id $brainPid -ErrorAction SilentlyContinue
      Say ("after Stop: brain pid {0} still running={1}; brain port {2} answers: {3}" -f $brainPid, ($null -ne $still), $Port, (Test-Brain))
      if (-not $closed) { $script:selfTestOk = $false }
      Say ("self test passed: {0}" -f $script:selfTestOk)
      $script:timer.Stop()
      $quitItem.PerformClick()
      return
    }
    } finally {
      $script:selfBusy = $false
    }
  })
  $script:timer.Start()
  [System.Windows.Forms.Application]::Run()
  if (-not $script:selfTestOk) { exit 1 }
  exit 0
}

[System.Windows.Forms.Application]::Run()

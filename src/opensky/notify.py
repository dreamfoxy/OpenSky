"""A desktop notification, e.g. while an approval waits in the Control Center.

Best effort only: the answer still comes from the page or the Mac app, and a
machine without a notification tool just gets no bubble. Nothing here may
block the run or raise into it.
"""

from __future__ import annotations

import base64
import shutil
import subprocess
import sys


def _ps_script(title: str, message: str) -> str:
    # The message is written into single quotes, so a quote inside doubles.
    t, m = title.replace("'", "''"), message.replace("'", "''")
    return (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$n = New-Object System.Windows.Forms.NotifyIcon;"
        "$n.Icon = [System.Drawing.SystemIcons]::Information;"
        "$n.Visible = $true;"
        f"$n.ShowBalloonTip(10000, '{t}', '{m}', [System.Windows.Forms.ToolTipIcon]::Info);"
        "Start-Sleep -Seconds 10;"
        "$n.Dispose()"
    )


def _command(title: str, message: str, platform: str | None = None, which=shutil.which) -> list[str] | None:
    """The command that shows the bubble, or None when this system has no way."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        shell = which("powershell.exe") or which("powershell") or which("pwsh")
        if not shell:
            return None
        script = _ps_script(title, message)
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        return [shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    if platform == "darwin":
        script = 'display notification "%s" with title "%s"' % (
            message.replace("\\", "\\\\").replace('"', '\\"'),
            title.replace("\\", "\\\\").replace('"', '\\"'),
        )
        exe = which("osascript")
        return [exe, "-e", script] if exe else None
    sender = which("notify-send")
    return [sender, title, message] if sender else None


def available(platform: str | None = None, which=shutil.which) -> bool:
    return _command("OpenSky", "", platform=platform, which=which) is not None


def notify(title: str, message: str, *, run=subprocess.Popen) -> bool:
    """Show a notification now, without waiting for it. False when it could
    not be shown; the caller goes on either way."""
    cmd = _command(title, message)
    if cmd is None:
        return False
    try:
        run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    except OSError:
        return False
    return True

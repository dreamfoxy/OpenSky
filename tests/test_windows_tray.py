"""The Windows tray launcher (clients/windows/packaging/opensky-tray.*)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PACKAGING = Path(__file__).resolve().parent.parent / "clients" / "windows" / "packaging"
TRAY = PACKAGING / "opensky-tray.ps1"
CMD = PACKAGING / "opensky-tray.cmd"


@pytest.mark.skipif(sys.platform != "win32", reason="the tray is a Windows script")
def test_the_tray_script_parses():
    shell = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")
    assert shell, "PowerShell is needed for the tray"
    code = (
        "$e = $null; "
        f"[System.Management.Automation.Language.Parser]::ParseFile('{TRAY}', [ref]$null, [ref]$e) | Out-Null; "
        "if ($e.Count) { $e | ForEach-Object { $_.Message }; exit 1 }"
    )
    done = subprocess.run([shell, "-NoProfile", "-Command", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_tray_starts_the_brain_and_can_stop_it():
    text = TRAY.read_text(encoding="utf-8")
    assert "opensky-brain.cmd" in text and "--open-center" in text
    assert "NotifyIcon" in text and "taskkill" in text
    assert "opensky-tray.ps1" in CMD.read_text(encoding="utf-8")

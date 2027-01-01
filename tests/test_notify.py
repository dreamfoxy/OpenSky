"""The approval-wait notification (notify.py, server/approvals.py)."""

import asyncio
import base64

from opensky import notify
from opensky.server import approvals


def test_the_windows_notification_carries_the_text_encoded():
    cmd = notify._command("OpenSky", "Approve 'delete'?", "win32", which=lambda name: r"C:\ps\powershell.exe")
    assert cmd is not None and cmd[0] == r"C:\ps\powershell.exe"
    assert "-EncodedCommand" in cmd
    script = base64.b64decode(cmd[-1]).decode("utf-16-le")
    assert "ShowBalloonTip" in script
    assert "Approve ''delete''?" in script
    assert "OpenSky" in script


def test_a_missing_windows_shell_means_no_notification():
    assert notify._command("t", "m", "win32", which=lambda name: None) is None
    assert notify.available("win32", which=lambda name: None) is False


def test_mac_notification_escapes_the_message():
    cmd = notify._command("OpenSky", 'Approve "delete"?', "darwin", which=lambda name: "/usr/bin/osascript")
    assert cmd is not None and cmd[0] == "/usr/bin/osascript"
    assert cmd[1] == "-e"
    assert 'with title "OpenSky"' in cmd[2]
    assert 'Approve \\"delete\\"?' in cmd[2]


def test_linux_notification_uses_notify_send():
    cmd = notify._command("OpenSky", "Approve?", "linux", which=lambda name: "/usr/bin/notify-send")
    assert cmd == ["/usr/bin/notify-send", "OpenSky", "Approve?"]
    assert notify._command("t", "m", "linux", which=lambda name: None) is None


def test_notify_does_not_wait_for_the_tool_and_reports_failure(monkeypatch):
    monkeypatch.setattr(notify, "_command", lambda title, message: ["tool", title, message])
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)

    assert notify.notify("OpenSky", "x", run=run) is True
    assert calls == [["tool", "OpenSky", "x"]]

    def boom(cmd, **kw):
        raise OSError("no")

    assert notify.notify("OpenSky", "x", run=boom) is False
    monkeypatch.setattr(notify, "_command", lambda title, message: None)
    assert notify.notify("OpenSky", "x") is False


def test_an_approval_waiting_shows_one_notification(monkeypatch):
    shown = []
    monkeypatch.setattr(approvals, "notify", lambda title, message: shown.append((title, message)) or True)
    monkeypatch.setattr(approvals, "MIN_READ_S", 0.0)

    async def go():
        desk = approvals.ApprovalDesk()
        job = asyncio.create_task(desk.ask("Delete report", "deletes a file", "Files"))
        while desk.pending is None:
            await asyncio.sleep(0)
        assert desk.answer(desk.pending.id, True) is None
        assert await job is True

    asyncio.run(go())
    assert len(shown) == 1
    assert shown[0][0] == "OpenSky needs your approval"
    assert "Delete report" in shown[0][1] and "Files" in shown[0][1]

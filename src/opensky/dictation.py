"""Dictation chain watchdog: keep the local speech-to-text (Whisper, 8178) and
the local vision-language grounding model (Qwen3-VL, 8686) answering.

Both are ordinary loopback HTTP servers started outside OpenSky. Nothing here
kills a process or touches a healthy service: it asks each one whether it is
up (`/v1/models`) and, only when the answer is missing, launches the command
configured for it. A service that is up but slow is left alone.

The services are described in the brain's data directory, `dictation.toml`:

    [[service]]
    name = "whisper"
    port = 8178
    command = ["C:\\\\...\\\\start-stt.cmd"]

The command runs hidden, with no window, and is never passed any audio or
transcript. The watchdog logs only service names, ports and up/down states.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

CHECK_TIMEOUT = 2.0
START_GRACE = 20.0  # how long a freshly launched service gets to answer
POLL = 5.0  # default seconds between checks in `watch`

# The dictation chain on this machine, used when no dictation.toml exists.
# Paths are outside the repo on purpose: these are the user's own services.
DEFAULTS: list[dict] = [
    {
        "name": "whisper",
        "port": 8178,
        "command": [r"C:\Users\17807\WorkBuddy\2026-12-30-16-24-46\faster-whisper-server\start-stt.cmd"],
    },
    {
        "name": "qwen3vl",
        "port": 8686,
        "command": [r"C:\Users\17807\WorkBuddy\2026-12-21-20-47-26\locmodel-start\start_locmodel_qwen.bat"],
    },
]


@dataclass
class Service:
    name: str
    port: int
    command: list[str] = field(default_factory=list)
    proc: subprocess.Popen | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1/models"


def healthy(port: int, timeout: float = CHECK_TIMEOUT) -> bool:
    """True when a loopback model server on `port` lists its models."""
    import httpx

    try:
        # trust_env=False: a system proxy must never answer for the loopback.
        res = httpx.get(f"http://127.0.0.1:{port}/v1/models", timeout=timeout, trust_env=False)
        if res.status_code != 200:
            return False
        body = res.json()
        return isinstance(body, dict) and isinstance(body.get("data"), list)
    except Exception:  # noqa: BLE001 - any failure means "not answering"
        return False


def load_services(path: str | Path | None = None) -> list[Service]:
    """Read dictation.toml from the data directory, or the built-in defaults."""
    import tomllib

    if path is None:
        path = Path(os.environ.get("OPENSKY_DATA_DIR") or Path.home() / ".opensky") / "dictation.toml"
    path = Path(path)
    rows = DEFAULTS
    if path.is_file():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            if isinstance(data.get("service"), list):
                rows = data["service"]
        except (OSError, tomllib.TOMLDecodeError):
            rows = DEFAULTS
    out: list[Service] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        try:
            port = int(row.get("port") or 0)
        except (TypeError, ValueError):
            continue
        if not name or not 1 <= port <= 65535:
            continue
        command = row.get("command") or []
        if isinstance(command, str):
            command = [command]
        out.append(Service(name=name, port=port, command=[str(part) for part in command]))
    return out


def _spawn(service: Service) -> bool:
    """Launch the configured command hidden; False when there is nothing to run."""
    if not service.command:
        return False
    exe = service.command[0]
    if not (os.path.exists(exe) or _which(exe)):
        return False
    cwd = str(Path(exe).parent) if os.path.isabs(exe) else None
    kwargs: dict = {"cwd": cwd, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    try:
        service.proc = subprocess.Popen(service.command, **kwargs)
        return True
    except OSError:
        service.proc = None
        return False


def _which(name: str) -> bool:
    import shutil

    return bool(shutil.which(name))


class Watchdog:
    """Checks services on a schedule and starts the ones that do not answer."""

    def __init__(self, services: list[Service], *, probe=healthy, spawn=_spawn, log=print, clock=time.monotonic):
        self.services = services
        self.probe = probe
        self.spawn = spawn
        self.log = log
        self.clock = clock
        self._last_attempt: dict[str, float] = {}

    def check(self) -> list[dict]:
        """One pass over every service. Returns a row per service."""
        rows = []
        now = self.clock()
        for service in self.services:
            if self.probe(service.port):
                rows.append({"name": service.name, "port": service.port, "state": "up"})
                continue
            last = self._last_attempt.get(service.name)
            if last is not None and now - last < START_GRACE:
                # We already launched it; give it time instead of piling up starts.
                rows.append({"name": service.name, "port": service.port, "state": "starting"})
                continue
            started = self.spawn(service)
            self._last_attempt[service.name] = now
            state = "restarted" if started else "down"
            rows.append({"name": service.name, "port": service.port, "state": state})
        return rows

    def run(self, interval: float = POLL, once: bool = False) -> list[dict]:
        rows = self.check()
        self.log_rows(rows)
        if once:
            return rows
        try:
            while True:
                time.sleep(interval)
                rows = self.check()
                self.log_rows(rows)
        except KeyboardInterrupt:
            return rows

    def log_rows(self, rows: list[dict]) -> None:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        for row in rows:
            self.log(f"{stamp} {row['name']} :{row['port']} {row['state']}")


def main(argv: list[str] | None = None) -> int:
    """`opensky dictation status|ensure|watch`."""
    import argparse

    parser = argparse.ArgumentParser(prog="opensky dictation", description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["status", "ensure", "watch"], nargs="?", default="status")
    parser.add_argument("--once", action="store_true", help="watch: one pass, then exit")
    parser.add_argument("--interval", type=float, default=POLL, help="watch: seconds between checks")
    args = parser.parse_args(argv)

    services = load_services()
    if args.action == "status":
        any_down = False
        for service in services:
            up = healthy(service.port)
            any_down = any_down or not up
            print(f"{service.name}: :{service.port} {'up' if up else 'down'}", flush=True)
        return 1 if any_down else 0
    watchdog = Watchdog(services)
    if args.action == "ensure":
        rows = watchdog.check()
        watchdog.log_rows(rows)
        return 0 if all(row["state"] in ("up", "restarted") for row in rows) else 1
    watchdog.run(interval=max(1.0, args.interval), once=args.once)
    return 0


if __name__ == "__main__":
    sys.exit(main())

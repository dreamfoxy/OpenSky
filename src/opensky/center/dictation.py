"""Per-page Windows dictation. Audio never passes through the web server."""

from __future__ import annotations

import asyncio
import contextlib
import sys
from pathlib import Path

from starlette.websockets import WebSocket


@contextlib.asynccontextmanager
async def helper():
    # A fresh process records each page session and binds the local Whisper
    # server only. No microphone access survives a closed page or a failure.
    source = Path(__file__).with_name("voice_helper.py").resolve()
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-B",
        "-u",
        str(source),
        cwd=str(source.parent),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        creationflags=0x08000000,
    )
    try:
        yield proc
    finally:
        if proc.returncode is None:
            with contextlib.suppress(OSError):
                proc.stdin.write(b"close\n")
            try:
                async with asyncio.timeout(1.5):
                    await proc.wait()
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                await proc.wait()


async def relay(ws: WebSocket, busy):
    """One browser tab per recognizer. Only fixed commands can cross stdin."""
    # Watch the page while the local helper starts. Keep cleanup outside the
    # racing tasks so a disconnect cannot interrupt closing the helper process.
    async with contextlib.AsyncExitStack() as stack:
        stdin = None

        async def commands():
            while True:
                command = await ws.receive_text()
                if stdin is None or command not in ("start", "stop", "wake") or busy():
                    return
                stdin.write((command + "\n").encode("ascii"))
                await stdin.drain()

        async def results():
            nonlocal stdin
            proc = await stack.enter_async_context(helper())
            while True:
                line = await proc.stdout.readline()
                if busy():
                    return
                if not line:
                    await ws.send_text("error engine")
                    return
                event = line.decode("utf-8").rstrip("\r\n")
                if event.startswith("ready "):
                    stdin = proc.stdin
                await ws.send_text(event)
                if event.startswith("error "):
                    return

        async def guard():
            while not busy():
                await asyncio.sleep(0.2)

        tasks = [asyncio.create_task(fn()) for fn in (guard, commands, results)]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

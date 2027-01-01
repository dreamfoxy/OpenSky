"""Offline checks for the Windows dictation channel. No microphone or desktop actions."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from opensky.center import Center, dictation


def test_dictation_requires_local_authenticated_idle_page(monkeypatch):
    hub = SimpleNamespace(acting=False, runner=SimpleNamespace(busy=False))
    center = Center(hub, 8777)
    root = "http://127.0.0.1:8777"
    headers = {"origin": root}
    auth = "Bearer " + center._redeem(center.link().partition("#code=")[2])
    opened = []

    async def fake(ws, busy):
        opened.append(True)
        await ws.send_text("idle")
        await ws.receive_text()

    monkeypatch.setattr(dictation, "relay", fake)
    from starlette.routing import WebSocketRoute
    from starlette.applications import Starlette

    with TestClient(Starlette(routes=[WebSocketRoute("/dictation", center._dictation)]), base_url=root) as client:
        url = "ws://127.0.0.1:8777/dictation"
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(url, headers={"origin": "https://invalid.example"}),
        ):
            pass
        with client.websocket_connect(url, headers=headers) as socket:
            socket.send_text("invalid")
            with pytest.raises(WebSocketDisconnect):
                socket.receive_text()
        hub.acting = True
        with client.websocket_connect(url, headers=headers) as socket:
            socket.send_text(auth)
            assert socket.receive_text() == "error busy"
        assert not opened
        hub.acting = False
        with client.websocket_connect(url, headers=headers) as socket:
            socket.send_text(auth)
            assert socket.receive_text() == "idle"
            with client.websocket_connect(url, headers=headers) as other:
                other.send_text(auth)
                assert other.receive_text() == "error busy"
        assert len(opened) == 1 and not center.dictating


def test_dictation_forwards_only_fixed_commands_and_final_text(monkeypatch):
    async def check():
        sent = []
        writes = []
        stream = asyncio.StreamReader()
        stream.feed_data("ready 89\r\ntext 打开记事本\r\n".encode())
        started = asyncio.Event()

        @asynccontextmanager
        async def helper():
            yield SimpleNamespace(stdout=stream, stdin=SimpleNamespace(write=writes.append, drain=started.wait))

        commands = iter(("wake", "start", "stop", "invalid"))

        async def receive():
            await started.wait()
            return next(commands)

        async def send(text):
            sent.append(text)
            started.set()

        monkeypatch.setattr(dictation, "helper", helper)
        await asyncio.wait_for(dictation.relay(SimpleNamespace(receive_text=receive, send_text=send), lambda: False), 1)
        assert sent == ["ready 89", "text 打开记事本"]
        assert writes == [b"wake\n", b"start\n", b"stop\n"]

    asyncio.run(check())


@pytest.mark.parametrize("reason", ["disconnect", "busy", "premature_start"])
def test_dictation_cancels_startup_when_page_can_no_longer_listen(monkeypatch, reason):
    async def check():
        starting = asyncio.Event()
        cancelled = asyncio.Event()
        blocked = asyncio.Event()

        @asynccontextmanager
        async def slow_helper():
            starting.set()
            try:
                await blocked.wait()  # Stand in for the compiler, before hotkey registration.
                yield
            finally:
                cancelled.set()

        async def receive():
            await starting.wait()
            if reason == "disconnect":
                raise WebSocketDisconnect()
            if reason == "busy":
                await blocked.wait()
            return "start"

        def busy():
            return reason == "busy" and starting.is_set()

        monkeypatch.setattr(dictation, "helper", slow_helper)
        relay = dictation.relay(SimpleNamespace(receive_text=receive), busy)
        if reason == "disconnect":
            with pytest.raises(WebSocketDisconnect):
                await asyncio.wait_for(relay, 1)
        else:
            await asyncio.wait_for(relay, 1)
        assert cancelled.is_set()

    asyncio.run(check())

"""Cross-platform WebSocket test transport.

POSIX tests use real unix sockets under /tmp (short paths, as before).
Windows has no asyncio unix-server support, so there the tests bind an
ephemeral 127.0.0.1 TCP port instead, keeping the requested ws:// path.
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
from contextlib import asynccontextmanager
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, urlunsplit

from websockets.asyncio.client import connect, unix_connect
from websockets.asyncio.server import serve, unix_serve
from websockets.protocol import State


def socket_dir() -> TemporaryDirectory:
    """A temporary directory for test sockets: /tmp on POSIX keeps paths short."""
    return TemporaryDirectory(dir=None if sys.platform == "win32" else "/tmp")


async def _abort_when_close_stalls(ws) -> None:
    """Release a close handshake that never delivers EOF to the client.

    Measured on this Windows box: once the peer's close frame completes the
    handshake, the client's transport sometimes keeps an overlapped read
    pending forever, so ``connection_lost`` never runs. websockets then leaves
    ``recv()`` waiting on a frame that will never come, even though the
    protocol is already closing. Aborting the transport gives the test the
    close exception it was waiting for.
    """
    while True:
        await asyncio.sleep(0.02)
        if ws.protocol.state in (State.CLOSING, State.CLOSED) and not ws.connection_lost_waiter.done():
            transport = getattr(ws, "transport", None)
            if transport is not None and not transport.is_closing():
                transport.abort()
            return


class _Watched:
    """A connect() result usable both as ``async with`` and as ``await``.

    Some callers use ``async with connect(uri) as ws``; the pointer client
    awaits the factory instead. Both ways get the Windows close watchdog.
    """

    def __init__(self, connection):
        self._connection = connection
        self._task = None

    def _start(self, ws):
        if sys.platform == "win32":
            self._task = asyncio.create_task(_abort_when_close_stalls(ws))
        return ws

    def __await__(self):
        return self._opened().__await__()

    async def _opened(self):
        return self._start(await self._connection)

    async def __aenter__(self):
        return self._start(await self._connection.__aenter__())

    async def __aexit__(self, *exc_info):
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        return await self._connection.__aexit__(*exc_info)


@asynccontextmanager
async def ws_endpoint(handler, path):
    """Serve `handler` and yield a connect(uri) factory."""
    if sys.platform != "win32":
        async with unix_serve(handler, str(path)):
            yield lambda uri: unix_connect(str(path), uri=uri)
        return

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]

        def connect_to(uri: str):
            parts = urlsplit(uri)
            return _Watched(
                connect(
                    urlunsplit((parts.scheme, f"127.0.0.1:{port}", parts.path, parts.query, parts.fragment)),
                    proxy=None,
                    # Windows Proactor can lose the peer's FIN during a simultaneous
                    # close; websockets' 10s default close timeout turns that race
                    # into a visible stall. Bound it in tests; the transport aborts
                    # cleanly once the deadline expires.
                    close_timeout=1,
                )
            )

        yield connect_to


@asynccontextmanager
async def ws_connection(handler, path, uri="ws://localhost/v1/session"):
    """Serve `handler` and yield one connected client websocket."""
    async with ws_endpoint(handler, path) as connect_to:
        async with connect_to(uri) as ws:
            yield ws


# The owner token the app hands to the brain it starts (public #958): test
# clients that stand for the app present it, so they may set Drive consent,
# turn confirmations off and pick the Live provider.
APP_OWNER_TOKEN = "test-owner-token-" + "0" * 32


def owner_fields(token=APP_OWNER_TOKEN, nonce=None):
    """What the app puts in session.create to prove the owner token (never
    the token itself): a fresh nonce and its HMAC."""
    import secrets

    from opensky.server import OWNER_APP_ROLE, owner_proof

    nonce = nonce or secrets.token_hex(32)
    return {"owner_nonce": nonce, "owner_proof": owner_proof(token, OWNER_APP_ROLE, nonce)}

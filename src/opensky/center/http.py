"""HTTP serving for the loopback Control Center."""

import sys

import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol


class _WindowsHTTP(H11Protocol):
    def eof_received(self) -> None:
        # Edge can drop an idle connection while Windows still rejects shutdown
        # with WSAEINVAL. Half-close after the last response so Proactor can
        # finish its normal socket close and detach from the server.
        if self.cycle is not None and self.cycle.response_complete and self.transport.can_write_eof():
            try:
                self.transport.write_eof()
            except OSError as exc:
                if getattr(exc, "winerror", None) != 10022:
                    raise
                # The peer is already gone. Leave the final shutdown to asyncio.
        super().eof_received()


def create_server(app, *, log_level="warning") -> uvicorn.Server:
    return uvicorn.Server(
        uvicorn.Config(
            app,
            http=_WindowsHTTP if sys.platform == "win32" else "auto",
            log_level=log_level,
            access_log=False,
            lifespan="off",
            timeout_graceful_shutdown=2,
        )
    )

"""Exercise the Control Center's HTTP transport without binding a port."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import uvicorn

from opensky.center import Center, http


def make_server(monkeypatch, platform):
    monkeypatch.setattr(http, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(uvicorn.Config, "configure_logging", lambda self: None)
    return http.create_server(Center(None, 8777).app())


def test_other_platforms_keep_uvicorn_defaults(monkeypatch):
    assert make_server(monkeypatch, "linux").config.http == "auto"


@pytest.mark.parametrize("error", [None, 10022, 10054])
def test_windows_http_eof_after_keep_alive(monkeypatch, error):
    async def check():
        server = make_server(monkeypatch, "win32")
        server.config.load()
        protocol = server.config.http_protocol_class(server.config, server.server_state, {})
        transport = Mock(spec=asyncio.Transport)
        transport.get_extra_info.return_value = None
        transport.is_closing.return_value = False
        transport.can_write_eof.return_value = True
        protocol.connection_made(transport)
        try:
            # The browser can reuse this connection until it sends EOF.
            for path in (b"/", b"/mark.svg"):
                protocol.data_received(b"GET " + path + b" HTTP/1.1\r\nHost: 127.0.0.1:8777\r\n\r\n")
                await asyncio.gather(*server.server_state.tasks)
                assert protocol.cycle.response_complete
            assert server.server_state.total_requests == 2
            transport.close.assert_not_called()
            transport.write_eof.assert_not_called()

            if error is not None:
                exc = OSError("shutdown")
                exc.winerror = error
                transport.write_eof.side_effect = exc
            if error == 10054:
                with pytest.raises(OSError, match="shutdown"):
                    protocol.eof_received()
            else:
                assert protocol.eof_received() is None
            transport.write_eof.assert_called_once_with()
        finally:
            protocol.connection_lost(None)
        assert not server.server_state.connections

    asyncio.run(check())


@pytest.mark.parametrize("complete,supported", [(None, True), (False, True), (True, False)])
def test_windows_http_skips_half_close_unless_idle(monkeypatch, complete, supported):
    async def check():
        server = make_server(monkeypatch, "win32")
        server.config.load()
        protocol = server.config.http_protocol_class(server.config, server.server_state, {})
        protocol.transport = Mock(spec=asyncio.Transport)
        protocol.transport.can_write_eof.return_value = supported
        if complete is not None:
            protocol.cycle = SimpleNamespace(response_complete=complete)
        assert protocol.eof_received() is None
        protocol.transport.write_eof.assert_not_called()

    asyncio.run(check())

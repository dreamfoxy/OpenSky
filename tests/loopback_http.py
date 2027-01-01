"""Windows loopback quirk shared by the fake HTTP servers in these tests.

A fake server that closes its socket right after writing the response can make
the waiting client see WinError 10054 (connection reset) instead of the reply:
on the machine where the full suite failed, 1-3% of freshly made loopback
connections were reset that way, while 2000 requests on one kept-alive
connection all went through. Holding the socket until the client closes it
removed the reset completely in the same measurement (1000/1000 ok), and also
keeps the handler thread from reading a request line on a socket the client
already reset (which stdlib http.server reports as a traceback on stderr).
"""

from __future__ import annotations

HOLD_SECONDS = 5.0


def let_peer_close_first(handler) -> None:
    """Wait for the client to close the connection, then let the server close.

    Call at the end of a BaseHTTPRequestHandler method, after the response is
    written. A client that already closed reads as EOF at once; one that keeps
    the connection open is bounded by HOLD_SECONDS. A client that makes more
    than one request on the same connection never calls this.
    """
    try:
        handler.connection.settimeout(HOLD_SECONDS)
        while handler.rfile.read(4096):
            pass
    except OSError:
        pass
    handler.close_connection = True

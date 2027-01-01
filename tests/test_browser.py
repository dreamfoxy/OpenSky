"""Browser by structure (browser.py): read and act on a page through DevTools, no pixels."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from websockets.sync.server import serve as ws_serve

from opensky import browser
from opensky.browser import BrowserError


class FakeCDP:
    """A DevTools port with one page: the HTTP listing and the websocket behind it."""

    def __init__(self, answer=None):
        self.expressions: list[str] = []
        self.answer = answer or (lambda expr: {"title": "Example", "url": "https://example.com", "text": "Hello page"})
        self.ws_port = 0
        self._ws = None
        self._http = None

    def _handle(self, ws):
        for raw in ws:
            msg = json.loads(raw)
            expr = msg.get("params", {}).get("expression", "")
            self.expressions.append(expr)
            value = self.answer(expr)
            ws.send(json.dumps({"id": msg.get("id"), "result": {"result": {"type": "object", "value": value}}}))

    def __enter__(self):
        self._ws = ws_serve(self._handle, "127.0.0.1", 0)
        self.ws_port = self._ws.socket.getsockname()[1]
        threading.Thread(target=self._ws.serve_forever, daemon=True).start()
        cdp = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps(
                    [
                        {
                            "id": "P1",
                            "type": "page",
                            "title": "Example",
                            "url": "https://example.com",
                            "webSocketDebuggerUrl": f"ws://127.0.0.1:{cdp.ws_port}/devtools/page/P1",
                        },
                        {"id": "W1", "type": "service_worker", "title": "worker", "url": "https://example.com/sw.js"},
                    ]
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._http.server_address[1]
        threading.Thread(target=self._http.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self._http.shutdown()
        self._http.server_close()
        self._ws.shutdown()


def test_pages_lists_only_real_pages():
    with FakeCDP() as cdp:
        assert browser.pages(cdp.port) == [{"id": "P1", "title": "Example", "url": "https://example.com"}]


def test_read_returns_title_address_and_text():
    with FakeCDP() as cdp:
        out = asyncio.run(browser.read(cdp.port))
        assert out == {"title": "Example", "url": "https://example.com", "text": "Hello page"}
        assert "document.body.innerText" in cdp.expressions[0]


def test_read_asks_again_while_a_new_page_is_still_empty():
    # A just-started browser lists its first page before the document has a
    # title or a body; one empty answer is not "the page is blank".
    answers = iter(
        [{"title": "", "url": "", "text": ""}, {"title": "Ready", "url": "https://example.com", "text": "Hello"}]
    )
    with FakeCDP(lambda expr: next(answers)) as cdp:
        out = asyncio.run(browser.read(cdp.port))
        assert out == {"title": "Ready", "url": "https://example.com", "text": "Hello"}
        assert len(cdp.expressions) == 2


def test_read_waits_for_a_page_that_is_still_loading():
    with FakeCDP() as cdp:
        asyncio.run(browser.read(cdp.port))
        assert "document.readyState === 'loading'" in cdp.expressions[0]


def test_click_reports_what_was_clicked():
    with FakeCDP(lambda expr: "Sign in") as cdp:
        assert asyncio.run(browser.click(cdp.port, "Sign in")) == {"clicked": "Sign in"}
        assert "Sign in" in cdp.expressions[0] and ".click()" in cdp.expressions[0]


def test_click_says_when_nothing_matches():
    with FakeCDP(lambda expr: None) as cdp:
        with pytest.raises(BrowserError, match="nothing on the page"):
            asyncio.run(browser.click(cdp.port, "Sign in"))


def test_fill_reports_the_field():
    with FakeCDP(lambda expr: "email address") as cdp:
        assert asyncio.run(browser.fill(cdp.port, "me@example.com", "email")) == {"filled": "email address"}
        assert "me@example.com" in cdp.expressions[0]
        assert "email" in cdp.expressions[0].lower()


def test_no_browser_answers():
    with pytest.raises(BrowserError, match="no browser answers"):
        browser.pages(1)


def test_a_missing_field_or_page_is_said_plainly():
    with FakeCDP(lambda expr: None) as cdp:
        with pytest.raises(BrowserError, match="no field"):
            asyncio.run(browser.fill(cdp.port, "x", "email"))
        with pytest.raises(BrowserError, match="only 1 pages"):
            asyncio.run(browser.read(cdp.port, page=3))
        with pytest.raises(BrowserError, match="no page matches"):
            asyncio.run(browser.read(cdp.port, page="nowhere"))


def live_agent(port, *, approve=True):
    from types import SimpleNamespace

    from opensky.live.agent import LiveAgent

    asked = []

    async def ask(summary, reason, app="", picture=None):
        asked.append(summary)
        return approve

    agent = object.__new__(LiveAgent)
    agent.s = SimpleNamespace(cfg=SimpleNamespace(browser_port=port), desk=SimpleNamespace(ask=ask), id="s_test")
    return agent, asked


def test_the_live_browser_tool_reads_without_asking_and_asks_before_clicking():
    with FakeCDP(lambda expr: {"title": "Example", "url": "https://example.com", "text": "Hello page"}) as cdp:
        agent, asked = live_agent(cdp.port)
        out = asyncio.run(agent.tool_browser(op="read"))
        assert out["ok"] and out["text"] == "Hello page"
        assert asked == []

    with FakeCDP(lambda expr: "Sign in") as cdp:
        agent, asked = live_agent(cdp.port)
        assert asyncio.run(agent.tool_browser(op="click", text="Sign in")) == {"ok": True, "clicked": "Sign in"}
        assert len(asked) == 1 and "Sign in" in asked[0]

    with FakeCDP(lambda expr: "Sign in") as cdp:
        agent, asked = live_agent(cdp.port, approve=False)
        out = asyncio.run(agent.tool_browser(op="click", text="Sign in"))
        assert out == {"ok": False, "error": "the user did not approve"}
        assert len(asked) == 1

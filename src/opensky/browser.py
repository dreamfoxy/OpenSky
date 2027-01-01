"""Reading and acting on a browser page through the browser's own protocol, not pixels.

The browser has to listen on a DevTools port: Chrome or Edge started with
`--remote-debugging-port=9222`. OpenSky then asks the page for its text, and
clicks or fills an element by its visible name, through the same kind of
approval an on-screen click needs. Reading never changes the page.
"""

from __future__ import annotations

import asyncio
import json
import time

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

DEFAULT_PORT = 9222
MAX_TEXT = 12000
ASK = 8.0

_CLICK = """(() => {
  const want = %s.toLowerCase();
  const els = document.querySelectorAll('a,button,input,textarea,select,summary,[role=button],[role=link],[role=tab],[role=checkbox],[role=radio],[onclick]');
  for (const el of els) {
    const label = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('title') || el.getAttribute('placeholder') || '').trim().toLowerCase();
    if (!label.includes(want) || el.disabled) continue;
    el.scrollIntoView({block: 'center'});
    el.click();
    return (el.innerText || el.value || el.getAttribute('aria-label') || el.tagName).trim().slice(0, 80);
  }
  return null;
})()"""

_FILL = """(() => {
  const want = %s.toLowerCase();
  const val = %s;
  const fields = document.querySelectorAll('input,textarea,[contenteditable="true"]');
  for (const el of fields) {
    const text = (v) => (v || '').trim();
    const labelText = el.id ? [...document.querySelectorAll('label')].filter(l => l.htmlFor === el.id).map(l => text(l.textContent)).filter(Boolean) : [];
    const names = [el.getAttribute('name'), el.getAttribute('id'), el.getAttribute('placeholder'), el.getAttribute('aria-label')].map(text).concat(labelText);
    const label = names.filter(Boolean).join(' ').toLowerCase();
    if (!label.includes(want) || el.disabled) continue;
    el.scrollIntoView({block: 'center'});
    el.focus();
    if (el.isContentEditable) {
      el.textContent = val;
      el.dispatchEvent(new Event('input', {bubbles: true}));
    } else {
      const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, val);
      el.dispatchEvent(new Event('input', {bubbles: true}));
      el.dispatchEvent(new Event('change', {bubbles: true}));
    }
    return (labelText[0] || text(el.getAttribute('aria-label')) || text(el.getAttribute('placeholder')) || text(el.getAttribute('name')) || text(el.id) || el.tagName).slice(0, 80);
  }
  return null;
})()"""


class BrowserError(RuntimeError):
    """No browser answers, or the page refused."""


def _get_json(url: str):
    import httpx

    last: Exception | None = None
    for _ in range(3):  # Windows loopback sometimes resets the first connect
        try:
            # trust_env=False: the DevTools port is loopback. A system proxy
            # (read from the Windows registry) would answer 502 instead of the browser.
            res = httpx.get(url, timeout=ASK, trust_env=False)
            res.raise_for_status()
            return res.json()
        except Exception as exc:  # noqa: BLE001 - every failure means "no browser there"
            last = exc
            time.sleep(0.05)
    raise BrowserError(f"no browser answers: {last}") from last


def _pages(port: int) -> list[dict]:
    rows = _get_json(f"http://127.0.0.1:{port}/json")
    pages = []
    for t in rows:
        if t.get("type") != "page" or not t.get("webSocketDebuggerUrl"):
            continue
        pages.append(
            {
                "id": t.get("id", ""),
                "title": t.get("title", ""),
                "url": t.get("url", ""),
                "ws": t["webSocketDebuggerUrl"],
            }
        )
    return pages


def pages(port: int = DEFAULT_PORT) -> list[dict]:
    """The open pages: id, title, url. Never changes them."""
    return [{k: p[k] for k in ("id", "title", "url")} for p in _pages(port)]


def _pick(port: int, page: str | int = 0) -> dict:
    found = _pages(port)
    if not found:
        raise BrowserError("the browser has no open page")
    if isinstance(page, int) or (isinstance(page, str) and page.isdigit()):
        i = int(page)
        if not -len(found) <= i < len(found):
            raise BrowserError(f"there are only {len(found)} pages")
        return found[i]
    want = str(page).lower()
    for p in found:
        if want in p["title"].lower() or want in p["url"].lower():
            return p
    raise BrowserError(f"no page matches {page!r}")


async def _evaluate(ws_url: str, expression: str, timeout: float = ASK):
    # A page that has just been opened is still navigating: its body is empty
    # until document.readyState leaves "loading". Wait for it (bounded) so a
    # read never reports an empty page and click/fill never miss early.
    wait_ms = int(max(0.0, min(timeout - 1.0, 6.0)) * 1000)
    script = (
        "(async () => { const until = Date.now() + %d; "
        "while (document.readyState === 'loading' && Date.now() < until) "
        "await new Promise(r => setTimeout(r, 100)); return (%s); })()"
    ) % (wait_ms, expression)
    msg = {
        "id": 1,
        "method": "Runtime.evaluate",
        "params": {"expression": script, "returnByValue": True, "awaitPromise": True},
    }
    try:
        # proxy=None: the page runs in the browser on this computer, never through a proxy.
        # The deadline covers the question and its answer only. Closing the
        # socket afterwards is a courtesy: a page that already answered must
        # not turn into "did not answer" because the close handshake stalls.
        async with connect(ws_url, max_size=8 * 1024 * 1024, open_timeout=timeout, proxy=None, close_timeout=1) as ws:
            async with asyncio.timeout(timeout):
                await ws.send(json.dumps(msg))
                while True:
                    answer = json.loads(await ws.recv())
                    if answer.get("id") != 1:
                        continue
                    if "error" in answer:
                        raise BrowserError(str((answer["error"] or {}).get("message", "the page refused"))[:200])
                    result = (answer.get("result") or {}).get("result") or {}
                    if result.get("subtype") == "error":
                        raise BrowserError(str(result.get("description", "the page script failed"))[:200])
                    return result.get("value")
    except BrowserError:
        raise
    except TimeoutError as exc:
        raise BrowserError("the page did not answer") from exc
    except (OSError, WebSocketException) as exc:
        raise BrowserError(f"cannot reach the page: {exc}") from exc


async def read(port: int = DEFAULT_PORT, page: str | int = 0, limit: int = MAX_TEXT) -> dict:
    """What the page says: its title, address and visible text."""
    target = _pick(port, page)
    expression = (
        "({title: document.title, url: location.href, "
        f"text: (document.body ? document.body.innerText : '').slice(0, {int(limit)})}})"
    )
    # A freshly started browser answers the listing before its first page has
    # parsed: the title and body are still empty for a moment. Ask again.
    for _ in range(6):
        value = await _evaluate(target["ws"], expression)
        if not isinstance(value, dict):
            raise BrowserError("the page gave no text")
        title = str(value.get("title") or "")
        text = str(value.get("text") or "")
        if title or text:
            return {"title": title, "url": target["url"], "text": text}
        await asyncio.sleep(0.25)
    return {"title": target["title"], "url": target["url"], "text": ""}


async def click(port: int = DEFAULT_PORT, text: str = "", page: str | int = 0) -> dict:
    """Click the first button or link whose visible name contains `text`."""
    if not (text or "").strip():
        raise BrowserError("say what to click")
    target = _pick(port, page)
    done = await _evaluate(target["ws"], _CLICK % json.dumps(text.strip(), ensure_ascii=False))
    if done is None:
        raise BrowserError(f"nothing on the page is called {text!r}")
    return {"clicked": done}


async def fill(port: int = DEFAULT_PORT, text: str = "", into: str = "", page: str | int = 0) -> dict:
    """Type `text` into the field whose label, name or placeholder contains `into`."""
    if not (into or "").strip():
        raise BrowserError("say which field")
    target = _pick(port, page)
    expression = _FILL % (json.dumps(into.strip(), ensure_ascii=False), json.dumps(text, ensure_ascii=False))
    done = await _evaluate(target["ws"], expression)
    if done is None:
        raise BrowserError(f"no field is called {into!r}")
    return {"filled": done}

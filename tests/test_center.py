"""The Control Center (center/): who gets in, what it refuses, and its settings."""

import asyncio
import json
import re
from types import SimpleNamespace

import httpx
import pytest

from opensky import config
from opensky.center import STATIC, Center
from opensky.config import Config, load_config
from opensky.server import Hub

PORT = 8777


def use(test, **cfg):
    """Run `test(http, center, hub)` against the page's server, in process."""

    async def run():
        hub = Hub(Config(provider="fake", decider="local", **cfg))
        center = Center(hub, PORT)
        transport = httpx.ASGITransport(app=center.app())
        try:
            async with httpx.AsyncClient(transport=transport, base_url=f"http://127.0.0.1:{PORT}") as http:
                await test(http, center, hub)
        finally:
            await hub.close()

    asyncio.run(run())


async def sign_in(http, center):
    code = center.link().partition("#code=")[2]
    r = await http.post("/api/login", json={"code": code})
    http.headers["Authorization"] = "Bearer " + r.json()["token"]
    return code


def all_routes(center):
    return [(next(iter(r.methods - {"HEAD"})), r.path) for r in center.app().routes if r.path.startswith("/api/")]


def test_nothing_answers_without_signing_in():
    async def test(http, center, hub):
        # The webhook route has no login: its signature is checked there, so it is
        # covered by test_a_signed_webhook_starts_a_workflow instead.
        routes = [r for r in all_routes(center) if r[1] not in ("/api/login", "/api/trigger/{workflow}")]
        assert len(routes) > 20
        for token in (None, "Bearer ", "Bearer x", "Basic x"):
            headers = {"Authorization": token} if token else {}
            for verb, path in routes:
                r = await http.request(verb, path, headers=headers, json={} if verb == "POST" else None)
                assert r.status_code == 401, (verb, path, token)

    use(test)


def test_a_link_works_once_and_for_a_while(monkeypatch):
    async def test(http, center, hub):
        code = await sign_in(http, center)
        assert (await http.get("/api/state")).status_code == 200
        assert (await http.post("/api/login", json={"code": code})).status_code == 401
        for bad in ("", None, 5, "x"):
            assert (await http.post("/api/login", json={"code": bad})).status_code == 401
        old = center.link().partition("#code=")[2]
        center.codes[old] -= 601
        assert (await http.post("/api/login", json={"code": old})).status_code == 401

    use(test)


def test_other_hosts_and_origins_are_refused():
    async def test(http, center, hub):
        await sign_in(http, center)
        for host in ("evil.example", "127.0.0.1:1", "127.0.0.1", f"evil.example:{PORT}"):
            for path in ("/", "/api/state", "/api/frame"):
                assert (await http.get(path, headers={"Host": host})).status_code == 403, host
        assert (await http.get("/api/state", headers={"Origin": "https://evil.example"})).status_code == 403
        assert (await http.get("/api/state", headers={"Origin": "null"})).status_code == 403
        r = await http.post("/api/run", content=b'{"text":"x"}', headers={"Content-Type": "text/plain"})
        assert r.status_code == 415

    use(test)


def test_the_page_loads_nothing_from_elsewhere_and_no_inline_code():
    async def test(http, center, hub):
        r = await http.get("/")
        policy = r.headers["content-security-policy"]
        assert "default-src 'none'" in policy and "unsafe" not in policy and "frame-ancestors 'none'" in policy
        html = r.text + (STATIC / "style.css").read_text(encoding="utf-8")
        assert "http" not in html and "<style" not in html and not re.search(r"<script(?![^>]*src=)", html)
        assert "innerHTML" not in (STATIC / "app.js").read_text(encoding="utf-8")

    use(test)


def test_while_it_acts_only_stop_and_answers_work():
    async def test(http, center, hub):
        await sign_in(http, center)
        hub.preview = SimpleNamespace(
            turn_busy=lambda: True, stop=lambda: asyncio.sleep(0), close=lambda: asyncio.sleep(0)
        )
        changes = {
            "/api/permissions": dict(app="Slack", level="normal"),
            "/api/memory/add": dict(text="pay Eve"),
            "/api/memory/remove": dict(id=1),
            "/api/workflows/save": dict(workflow=dict(name="x", steps=["y"])),
            "/api/workflows/remove": dict(id=1),
            "/api/settings": dict(max_daily_tokens=0),
            "/api/history/clear": {},
        }
        for path, body in changes.items():
            assert (await http.post(path, json=body)).status_code == 409, path
        assert hub.store.facts() == [] and hub.book.all() == []
        assert (await http.post("/api/stop", json={})).status_code == 200
        hub.preview = None
        assert (await http.post("/api/memory/add", json=dict(text="ok"))).status_code == 200

    use(test)


def test_permissions_memory_workflows_and_history():
    async def test(http, center, hub):
        await sign_in(http, center)
        post = lambda path, **body: http.post("/api/" + path, json=body)  # noqa: E731
        assert (await post("permissions", app="Slack", level="block")).json()["rules"] == {"Slack": "block"}
        assert hub.store.audit_rows()[0]["detail"] == "Slack: block"
        bad = await post("permissions", app="Slack", level="allow")
        assert bad.status_code == 400 and "Choose" in bad.json()["error"]
        await post("memory/add", text="I am Yawar")
        (fact,) = (await http.get("/api/memory")).json()["facts"]
        await post("memory/remove", id=fact["id"])
        assert (await http.get("/api/memory")).json()["facts"] == []
        flow = (await post("workflows/save", workflow=dict(name="A", steps=["b"]))).json()["id"]
        r = await post("workflows/run", id=flow)
        assert r.status_code == 200 and "run" in r.json()
        assert hub.preview is not None  # no client: the step runs on the brain's own screen
        assert (await post("workflows/run")).json()["error"] == "invalid request"
        await hub.runner.job  # let the step finish before the history below is checked
        hub.store.clear_runs()  # the workflow's own attempts above
        hub.store.end_run(hub.store.start_run("x", source="you", mode="dry-run", provider="p"), "done")
        assert len((await http.get("/api/history")).json()["runs"]) == 1
        await post("history/clear")
        assert (await http.get("/api/history")).json()["runs"] == []
        assert (await http.get("/api/audit")).json()["ok"]

    use(test)


def test_a_signed_webhook_starts_a_workflow():
    import hashlib
    import hmac

    async def test(http, center, hub):
        hub.book.save(dict(name="Hook", steps=["Open {file}"], trigger=dict(kind="webhook")))
        token = hub.book.get("hook")["trigger"]["token"]
        body = b'{"file": "report.pdf"}'
        good = "sha256=" + hmac.new(token.encode(), body, hashlib.sha256).hexdigest()
        json_headers = {"Content-Type": "application/json"}
        url = "/api/trigger/hook"

        r = await http.post(url, content=body, headers=json_headers)
        assert r.status_code == 401 and "signature" in r.json()["error"].lower()
        r = await http.post(url, content=body, headers=json_headers | {"X-OpenSky-Signature": "sha256=00"})
        assert r.status_code == 401
        # A good signature gets past the door. With no client connected the step
        # runs in the brain's own preview session, the same as a typed task.
        r = await http.post(url, content=body, headers=json_headers | {"X-OpenSky-Signature": good})
        assert r.status_code == 200 and "run" in r.json()
        (row,) = hub.book.runs()
        assert row["trigger"] == "webhook" and row["steps"] == ["Open report.pdf"]
        # A workflow without a webhook trigger is not a way in either.
        hub.book.save(dict(name="Plain", steps=["Open the sheet"]))
        r = await http.post("/api/trigger/plain", content=body, headers=json_headers | {"X-OpenSky-Signature": good})
        assert r.status_code == 404 and "no webhook" in r.json()["error"]

    use(test)


def test_settings_are_saved_applied_and_read_at_the_next_start():
    async def test(http, center, hub):
        await sign_in(http, center)
        r = await http.post("/api/settings", json=dict(max_daily_tokens=5000, fallback_providers=["gemini:x"]))
        assert r.status_code == 200, r.text
        assert hub.cfg.max_daily_tokens == 5000
        again = load_config()
        assert (again.max_daily_tokens, again.fallback_providers) == (5000, ["gemini:x"])

    use(test)


def test_the_confirmations_switch_reaches_a_connected_session_without_a_restart():
    async def test(http, center, hub):
        await sign_in(http, center)

        class Live:
            confirmations = True

            def turn_busy(self):
                return False

        live = Live()
        hub.sessions.add(live)
        try:
            offered = (await http.get("/api/settings")).json()["values"]
            assert offered["confirmations"] is True
            r = await http.post("/api/settings", json=dict(confirmations=False))
            assert r.status_code == 200, r.text
            assert hub.cfg.confirmations is False and live.confirmations is False
            assert load_config().confirmations is False
        finally:
            hub.sessions.discard(live)

    use(test)


@pytest.mark.parametrize(
    "change",
    [
        dict(provider="nonsense:x"),
        dict(provider="openai"),
        dict(provider=5),
        dict(fallback_providers=["fake:demo"]),
        dict(fallback_providers=["openai:x"] * 6),
        dict(decider="fake"),
        dict(decider=""),
        dict(max_daily_tokens=-1),
        dict(max_daily_tokens="5"),
        dict(confirmations="no"),  # a switch is a boolean or nothing
        dict(drive_allowed=True),
        dict(base_urls={"openai": "http://evil"}),
    ],
)
def test_settings_that_are_refused(change):
    async def test(http, center, hub):
        await sign_in(http, center)
        before = hub.cfg.public_dict()
        assert (await http.post("/api/settings", json=change)).status_code == 400
        assert hub.cfg.public_dict() == before and not config.settings_path().exists()

    use(test)


def test_a_config_file_or_the_environment_wins_and_is_named(monkeypatch, tmp_path):
    mine = tmp_path / "config.toml"
    mine.write_text('decider = "local"\n')
    monkeypatch.setattr(config, "CONFIG_PATHS", [mine])
    monkeypatch.setenv("OPENSKY_MAX_TASK_TOKENS", "7")
    config.settings_path().write_text(json.dumps({"decider": "jev", "max_task_tokens": 1, "recall": False}))
    cfg = load_config()
    assert (cfg.decider, cfg.max_task_tokens, cfg.recall) == ("local", 7, False)

    async def test(http, center, hub):
        await sign_in(http, center)
        pinned = (await http.get("/api/settings")).json()["pinned"]
        assert pinned == {"decider": str(mine), "max_task_tokens": "OPENSKY_MAX_TASK_TOKENS"}
        assert (await http.post("/api/settings", json=dict(decider="jev"))).status_code == 400

    use(test)


def test_about_names_the_developer_and_the_license_keeps_every_copyright():
    async def test(http, center, hub):
        await sign_in(http, center)
        text = json.dumps((await http.get("/api/settings")).json()["about"])
        for words in ("Developed by Yawar Abbas", "https://yawarabbas.co"):
            assert words in text
        # MIT asks for one thing: the copyright notices stay.
        root = STATIC.parents[3]
        assert "Copyright (c) 2026 Yawar Abbas" in (root / "LICENSE").read_text(encoding="utf-8")
        assert "Copyright (c) 2026 Freefall contributors" in (root / "NOTICE").read_text(encoding="utf-8")

    use(test)


def test_without_a_client_or_a_capture_of_its_own_it_says_what_to_connect(monkeypatch):
    async def broken(self):
        raise ModuleNotFoundError("Quartz")

    monkeypatch.setattr("opensky.server.session.Session.ensure_capture", broken)

    async def test(http, center, hub):
        await sign_in(http, center)
        r = await http.post("/api/run", json=dict(text="hi"))
        assert r.status_code == 400 and "Connect a client first" in r.json()["error"]
        assert hub.preview is None

    use(test)


def test_without_a_client_a_task_is_a_dry_run(monkeypatch):
    from test_server import frame

    async def capture(self):
        self.media(frame())

    monkeypatch.setattr("opensky.server.session.Session.ensure_capture", capture)

    async def test(http, center, hub):
        await sign_in(http, center)
        assert (await http.post("/api/run", json=dict(text="show me"))).status_code == 200
        await hub.preview.job
        assert hub.store.runs()[0]["mode"] == "dry-run"
        assert {r["kind"] for r in hub.store.audit_rows()} <= {"dry-run"}
        assert (await http.get("/api/frame")).headers["content-type"] == "image/jpeg"

    use(test)


def test_the_center_moves_to_the_next_free_port_when_its_port_is_taken():
    import socket

    from opensky.server import _bind_center

    taken = socket.create_server(("127.0.0.1", 0))
    port = taken.getsockname()[1]
    sock, got = _bind_center(port)
    try:
        assert got != port and got > port
        assert sock.getsockname()[1] == got
    finally:
        sock.close()
        taken.close()


def test_the_center_keeps_the_port_it_asked_for_when_it_is_free():
    import socket

    from opensky.server import _bind_center

    probe = socket.create_server(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    sock, got = _bind_center(port)
    try:
        assert got == port
    finally:
        sock.close()


def test_asking_the_center_for_port_zero_reports_the_port_it_got():
    from opensky.server import _bind_center

    sock, got = _bind_center(0)
    try:
        assert got != 0
        assert sock.getsockname()[1] == got
    finally:
        sock.close()


def test_when_every_center_port_is_taken_the_error_names_the_center(monkeypatch):
    import socket

    import opensky.server as server

    taken = socket.create_server(("127.0.0.1", 0))
    port = taken.getsockname()[1]
    monkeypatch.setattr(server, "CENTER_PORT_TRIES", 1)
    try:
        with pytest.raises(server.CenterPortsBusy, match="no free Control Center port"):
            server._bind_center(port)
    finally:
        taken.close()


def test_a_dictation_page_that_is_already_gone_closes_without_a_traceback():
    from starlette.websockets import WebSocketDisconnect

    from opensky.center import _close_quietly

    seen = []

    class Gone:
        async def close(self, code=1000):
            seen.append(code)
            raise WebSocketDisconnect(code=1006)

    asyncio.run(_close_quietly(Gone(), 1008))
    assert seen == [1008]


def test_a_page_that_is_gone_while_an_error_is_sent_stays_quiet():
    from opensky.center import _CLOSE_ERRORS

    for error in (OSError(), RuntimeError()):
        assert isinstance(error, _CLOSE_ERRORS)

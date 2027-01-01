"""Dictation watchdog (dictation.py): the Whisper and Qwen3-VL servers on loopback."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

from opensky import dictation
from opensky.dictation import Service, Watchdog, healthy, load_services


class FakeModelServer:
    def __init__(self, status=200, body=None):
        self.status = status
        self.body = body if body is not None else {"data": [{"id": "whisper-1"}]}

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                payload = json.dumps(outer.body).encode()
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._http.server_address[1]
        threading.Thread(target=self._http.serve_forever, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._http.shutdown()
        self._http.server_close()


def test_a_model_server_that_lists_its_models_is_healthy():
    with FakeModelServer() as srv:
        assert healthy(srv.port) is True


def test_an_error_or_a_strange_answer_is_not_healthy():
    with FakeModelServer(status=500) as srv:
        assert healthy(srv.port) is False
    with FakeModelServer(body={"object": "list"}) as srv:
        assert healthy(srv.port) is False


def test_nothing_listening_is_not_healthy():
    import socket

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    assert healthy(port, timeout=0.3) is False


def test_a_healthy_service_is_never_spawned():
    spawned = []
    wd = Watchdog([Service("whisper", 8178, ["x"])], probe=lambda port: True, spawn=lambda s: spawned.append(s) or True)
    rows = wd.check()
    assert rows == [{"name": "whisper", "port": 8178, "state": "up"}]
    assert spawned == []


def test_a_missing_service_is_started_once_and_given_time():
    spawned = []
    now = [0.0]
    wd = Watchdog(
        [Service("whisper", 8178, ["x"])],
        probe=lambda port: False,
        spawn=lambda s: spawned.append(s) or True,
        clock=lambda: now[0],
    )
    assert wd.check()[0]["state"] == "restarted"
    assert len(spawned) == 1
    now[0] = 1.0
    assert wd.check()[0]["state"] == "starting"
    assert len(spawned) == 1
    now[0] = dictation.START_GRACE + 1
    assert wd.check()[0]["state"] == "restarted"
    assert len(spawned) == 2


def test_a_service_without_a_command_is_reported_down():
    wd = Watchdog([Service("whisper", 8178, [])], probe=lambda port: False, spawn=lambda s: bool(s.command))
    assert wd.check()[0]["state"] == "down"


def test_the_defaults_name_both_services_and_their_ports(tmp_path):
    services = load_services(tmp_path / "dictation.toml")
    assert {(s.name, s.port) for s in services} == {("whisper", 8178), ("qwen3vl", 8686)}
    assert all(s.command == [] for s in services)


def test_dictation_toml_overrides_the_defaults(tmp_path):
    path = tmp_path / "dictation.toml"
    path.write_text(
        '[[service]]\nname = "whisper"\nport = 9178\ncommand = ["C:\\\\x\\\\start.cmd"]\n', encoding="utf-8"
    )
    services = load_services(path)
    assert len(services) == 1
    assert services[0].name == "whisper" and services[0].port == 9178
    assert services[0].command == ["C:\\x\\start.cmd"]


def test_a_broken_dictation_toml_falls_back_to_the_defaults(tmp_path):
    path = tmp_path / "dictation.toml"
    path.write_text("not toml at all [", encoding="utf-8")
    assert len(load_services(path)) == len(dictation.DEFAULTS)


def test_watch_once_logs_only_names_ports_and_states():
    lines = []
    wd = Watchdog(
        [Service("whisper", 8178, ["x"]), Service("qwen3vl", 8686, ["x"])],
        probe=lambda port: port == 8178,
        spawn=lambda s: True,
        log=lines.append,
    )
    wd.run(once=True)
    assert any("whisper :8178 up" in line for line in lines)
    assert any("qwen3vl :8686 restarted" in line for line in lines)
    joined = "\n".join(lines)
    assert "transcript" not in joined.lower() and "me@" not in joined

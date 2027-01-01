"""The wake phrase (wake.py and the local helper): heard on this machine only."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from opensky.center import voice_helper as vh
from opensky.wake import hear


@pytest.mark.parametrize(
    "said, rest",
    [
        ("OpenSky", ""),
        ("opensky open the report", "open the report"),
        ("Open sky, open the report.", "open the report"),
        ("open sky", ""),
        ("hey, OpenSky", ""),
        ("小欧 打开报告", "打开报告"),
        ("Please open the report", None),
        ("", None),
        (None, None),
    ],
)
def test_the_words_after_the_wake_phrase(said, rest):
    assert hear(said) == rest


def test_a_phrase_with_words_after_it_is_already_the_command():
    assert hear("OpenSky click Save", ("opensky",)) == "click Save"


class FakeStream:
    def __init__(self, callback):
        self.callback = callback

    def start(self):
        self.callback(b"\x00" * 1600, 0, None, None)

    def stop(self):
        pass

    def close(self):
        pass


def test_the_local_helper_sends_only_the_command(monkeypatch):
    said = []
    monkeypatch.setattr(vh, "emit", said.append)
    monkeypatch.setattr(vh, "WAKE_CHUNK_S", 0.01)
    monkeypatch.setattr(vh, "heard_speech", lambda pcm, rate: True)
    sd = SimpleNamespace(RawInputStream=lambda **kw: FakeStream(kw["callback"]))

    async def go():
        helper = vh.Helper()
        helper.sd = sd

        async def transcribe(_pcm):
            return "OpenSky open the report"

        helper.transcribe = transcribe
        assert helper.begin("wake")
        helper.wake_on = True
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(helper.wake_loop(), 0.2)
        helper.stop()

    asyncio.run(go())
    assert "woke" in said and "text open the report" in said


def test_a_silent_chunk_never_reaches_the_page(monkeypatch):
    said = []
    monkeypatch.setattr(vh, "emit", said.append)
    monkeypatch.setattr(vh, "WAKE_CHUNK_S", 0.01)
    monkeypatch.setattr(vh, "heard_speech", lambda pcm, rate: False)
    sd = SimpleNamespace(RawInputStream=lambda **kw: FakeStream(kw["callback"]))

    async def go():
        helper = vh.Helper()
        helper.sd = sd
        helper.transcribe = lambda _pcm: (_ for _ in ()).throw(AssertionError("no transcription without speech"))
        assert helper.begin("wake")
        helper.wake_on = True
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(helper.wake_loop(), 0.2)
        helper.stop()

    asyncio.run(go())
    assert "woke" not in said and not [line for line in said if line.startswith("text ")]

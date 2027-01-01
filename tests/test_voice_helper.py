"""Offline checks for the local microphone helper. No microphone or STT request."""

import asyncio

import httpx

from opensky.center import voice_helper


class FakeStream:
    def __init__(self, callback):
        self.callback = callback
        self.started = False
        self.stopped = False
        self.closed = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


class FakeSoundDevice:
    def __init__(self):
        self.streams = []

    def RawInputStream(self, **options):
        stream = FakeStream(options["callback"])
        self.streams.append(stream)
        return stream


def test_helper_hold_emits_text_then_idle(monkeypatch):
    async def check():
        events = []
        monkeypatch.setattr(voice_helper, "emit", events.append)
        monkeypatch.setattr(voice_helper, "heard_speech", lambda pcm, rate: True)
        helper = voice_helper.Helper()
        helper.sd = FakeSoundDevice()

        async def transcribe(pcm):
            assert pcm
            return "测试文本"

        helper.transcribe = transcribe
        assert helper.begin("hold")
        stream = helper.sd.streams[0]
        assert stream.started
        stream.callback(b"\x01\x00" * 1600, 1600, None, None)
        helper.stop()
        assert helper.transcription is not None
        await helper.transcription

        assert events == ["hold", "finishing", "text 测试文本", "idle"]
        assert stream.stopped and stream.closed
        assert helper.state == "idle"

    asyncio.run(check())


def test_helper_skips_an_empty_recording(monkeypatch):
    async def check():
        events = []
        monkeypatch.setattr(voice_helper, "emit", events.append)
        monkeypatch.setattr(voice_helper, "heard_speech", lambda pcm, rate: False)
        helper = voice_helper.Helper()
        await helper.finish(b"\x00\x00" * 1600)

        assert events == ["empty", "idle"]
        assert helper.state == "idle"

    asyncio.run(check())


def test_helper_sends_a_loopback_wav_multipart_request():
    async def check():
        seen = {}

        def answer(request):
            seen["url"] = str(request.url)
            seen["type"] = request.headers["content-type"]
            seen["body"] = request.content
            return httpx.Response(200, json={"text": " 本地识别 "})

        helper = voice_helper.Helper()
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(answer),
            base_url=voice_helper.STT_URL,
            trust_env=False,
        ) as client:
            helper.client = client
            text = await helper.transcribe(b"\x00\x00" * 1600)

        assert text == "本地识别"
        assert seen["url"] == voice_helper.STT_URL + "/audio/transcriptions"
        assert seen["type"].startswith("multipart/form-data; boundary=")
        assert b'name="file"; filename="speech.wav"' in seen["body"]
        assert b"RIFF" in seen["body"]

    asyncio.run(check())

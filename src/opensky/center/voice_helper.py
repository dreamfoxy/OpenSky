"""Microphone helper for the Control Center dictation WebSocket.

The web page can only send ``start`` and ``stop``.  Global keys are read here
(F8 hold, F9 toggle, Esc stop) and audio never leaves this machine: it is sent
to the loopback faster-whisper server configured by OpenSky.

Only fixed status events and the final transcript are written to stdout.
Closing stdin releases the microphone and ends the process.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import sys
import threading
import time
import wave

try:
    from opensky.audio.utterance import clean_transcript, heard_speech
except Exception:  # reported by run() before any microphone is opened
    clean_transcript = heard_speech = None

try:
    from opensky.wake import hear
except Exception:  # the wake phrase is optional; dictation still works without it
    hear = None

STT_URL = "http://127.0.0.1:8178/v1"
RATE = 16000
CHANNELS = 1
BLOCK = 1600  # 100 ms of 16 kHz mono PCM16
MAX_TALK_S = 120
STT_TIMEOUT_S = 90
WAKE_CHUNK_S = 3.0  # how much audio one wake check listens to
WAKE_CMD_S = 12.0  # the longest command that follows the phrase
WAKE_SILENCE_S = 1.2  # this much quiet ends that command
FRAME_S = 0.1  # one microphone block, for counting blocks of quiet

# GetAsyncKeyState virtual-key codes.
F8, F9, ESC = 0x77, 0x78, 0x1B


def emit(line: str) -> None:
    """Write one protocol event; a closed parent makes the helper stop."""
    try:
        sys.stdout.buffer.write(line.encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()
    except (BrokenPipeError, OSError):
        raise SystemExit(0) from None


def wav_bytes(pcm: bytes) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(CHANNELS)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(pcm)
    return buffer.getvalue()


class Helper:
    def __init__(self) -> None:
        self.sd = None
        self.state = "idle"
        self.stream = None
        self.frames: list[bytes] = []
        self.lock = threading.Lock()
        self.started = 0.0
        self.finished = asyncio.Event()
        self.transcription = None
        self.user32 = None
        self.client = None
        self.wake_on = False  # the page asked to listen for the wake phrase
        self.wake_task = None

    def begin(self, mode: str) -> bool:
        if self.state != "idle":
            return False
        with self.lock:
            self.frames.clear()
        stream = None
        try:
            stream = self.sd.RawInputStream(
                samplerate=RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=BLOCK,
                callback=self._audio,
            )
            stream.start()
        except Exception:
            if stream is not None:
                with contextlib.suppress(Exception):
                    stream.close()
            emit("error device")
            self.finished.set()
            return False
        self.stream = stream
        self.started = time.monotonic()
        self.state = mode
        emit(mode)
        return True

    def _audio(self, indata, _frames, _time, _status) -> None:
        # Called by PortAudio. Only bytes are retained; no content is logged.
        with self.lock:
            self.frames.append(bytes(indata))

    def stop(self) -> None:
        if self.state == "wake":
            stream, self.stream = self.stream, None
            if stream is not None:
                with contextlib.suppress(Exception):
                    stream.stop()
                with contextlib.suppress(Exception):
                    stream.close()
            self.state = "idle"
            emit("idle")
            return
        if self.state not in ("hold", "listening"):
            return
        self.state = "finishing"
        stream, self.stream = self.stream, None
        if stream is not None:
            with contextlib.suppress(Exception):
                stream.stop()
            with contextlib.suppress(Exception):
                stream.close()
        with self.lock:
            pcm = b"".join(self.frames)
            self.frames.clear()
        emit("finishing")
        self.transcription = asyncio.create_task(self.finish(pcm))

    def _rest(self) -> None:
        """Back to rest; when the page asked for always-listening, listen again."""
        self.state = "idle"
        emit("idle")
        if self.wake_on:
            self.begin("wake")

    async def finish(self, pcm: bytes) -> None:
        try:
            if not pcm or not heard_speech(pcm, RATE):
                emit("empty")
                self._rest()
                return
            try:
                text = await self.transcribe(pcm)
            except asyncio.TimeoutError:
                emit("error timeout")
                self.finished.set()
                return
            except Exception:
                emit("error stt")
                self.finished.set()
                return
            if text:
                emit("text " + text)
            else:
                emit("empty")
            self._rest()
        finally:
            self.transcription = None

    async def wake_loop(self) -> None:
        """On this machine only: chunks go to the local Whisper and only a chunk
        that holds the wake phrase opens a command."""
        while self.wake_on:
            await asyncio.sleep(0.1)
            if self.state != "wake":
                continue
            await asyncio.sleep(WAKE_CHUNK_S)
            if self.state != "wake":
                continue
            with self.lock:
                pcm = b"".join(self.frames)
                self.frames.clear()
            if not pcm or not heard_speech(pcm, RATE):
                continue
            try:
                text = await self.transcribe(pcm)
            except Exception:
                continue
            rest = hear(text) if hear is not None else None
            if rest is None:
                continue
            emit("woke")
            if rest:
                emit("text " + rest)
                continue
            await self.wake_command()

    async def wake_command(self) -> None:
        """The phrase alone was said: what follows is the command, up to quiet."""
        self.state = "listening"
        self.started = time.monotonic()
        emit("listening")
        tail_blocks = max(1, int(WAKE_SILENCE_S / FRAME_S))
        while self.state == "listening":
            await asyncio.sleep(FRAME_S)
            with self.lock:
                tail = b"".join(self.frames[-tail_blocks:])
            quiet = len(tail) >= tail_blocks * BLOCK and not heard_speech(tail, RATE)
            if quiet or time.monotonic() - self.started > WAKE_CMD_S:
                self.stop()
                return

    async def transcribe(self, pcm: bytes) -> str:
        assert self.client is not None
        response = await self.client.post(
            "/audio/transcriptions",
            files={"file": ("speech.wav", wav_bytes(pcm), "audio/wav")},
            data={"model": "whisper-1"},
        )
        response.raise_for_status()
        payload = response.json()
        return clean_transcript(str(payload.get("text", ""))) if isinstance(payload, dict) else ""

    async def commands(self) -> None:
        while True:
            line = await asyncio.to_thread(sys.stdin.readline)
            if not line:
                self.finished.set()
                return
            command = line.strip()
            if command == "start":
                self.begin("listening")
            elif command == "wake":
                self.wake_on = True
                if self.begin("wake") and self.wake_task is None:
                    self.wake_task = asyncio.create_task(self.wake_loop())
            elif command == "stop":
                self.wake_on = False
                self.stop()
            elif command in ("close", "quit"):
                self.finished.set()
                return

    async def keys(self) -> None:
        previous = {"f8": False, "f9": False, "esc": False}
        while True:
            current = {
                name: bool(self.user32.GetAsyncKeyState(code) & 0x8000)
                for name, code in (("f8", F8), ("f9", F9), ("esc", ESC))
            }
            if current["f8"] and not previous["f8"]:
                self.begin("hold")
            if previous["f8"] and not current["f8"] and self.state == "hold":
                self.stop()
            if current["f9"] and not previous["f9"]:
                if self.state == "idle":
                    self.begin("listening")
                elif self.state == "listening":
                    self.stop()
                elif self.state == "wake":
                    self.wake_on = False
                    self.stop()
            if current["esc"] and not previous["esc"]:
                self.wake_on = False
                self.stop()
            if self.state in ("hold", "listening") and time.monotonic() - self.started > MAX_TALK_S:
                self.stop()
            previous = current
            await asyncio.sleep(0.03)

    async def run(self) -> int:
        if clean_transcript is None or heard_speech is None:
            emit("error engine")
            return 1
        try:
            import ctypes

            import httpx
            import sounddevice
        except Exception:
            emit("error device")
            return 1
        self.sd = sounddevice
        self.user32 = ctypes.windll.user32
        async with httpx.AsyncClient(
            base_url=STT_URL,
            timeout=httpx.Timeout(STT_TIMEOUT_S, connect=3.0),
            trust_env=False,
        ) as self.client:
            emit("ready 89")
            commands = asyncio.create_task(self.commands())
            keys = asyncio.create_task(self.keys())
            try:
                await self.finished.wait()
            finally:
                commands.cancel()
                keys.cancel()
                if self.wake_task is not None:
                    self.wake_task.cancel()
                if self.transcription is not None:
                    self.transcription.cancel()
                await asyncio.gather(commands, keys, return_exceptions=True)
                if self.wake_task is not None:
                    await asyncio.gather(self.wake_task, return_exceptions=True)
                if self.transcription is not None:
                    await asyncio.gather(self.transcription, return_exceptions=True)
                if self.stream is not None:
                    with contextlib.suppress(Exception):
                        self.stream.stop()
                    with contextlib.suppress(Exception):
                        self.stream.close()
                    self.stream = None
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(Helper().run()))
    except KeyboardInterrupt:
        raise SystemExit(0) from None

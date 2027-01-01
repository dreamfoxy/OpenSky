"""Find where the brain's event loop stops answering (issue 5).

The brain runs one asyncio event loop. A synchronous call on that thread
(a blocking HTTP client, time.sleep, a slow OS call) freezes every task at
once: the websocket, the Control Center, and the `max_seconds` task timeout
that only fires once the loop is free again. A task that recorded `timeout`
long after its 120 s limit therefore points at a blocked loop, not at a slow
model.

This script watches the loop from another thread. Every interval it posts a
callback and measures how late the loop runs it. When the callback is late
by more than the threshold, it takes a picture of the loop thread's stack,
then prints the stall when it ends. Run it in place of `opensky run
--dry-run` for the same task:

    .venv\\Scripts\\python.exe scripts\\loop_lag.py --task "打开计算器" ^
        --provider openai-compatible:Qwen3VL-2B-Instruct-Q8_0.gguf --decider local

    .venv\\Scripts\\python.exe scripts\\loop_lag.py --demo

To watch the real brain (the loop that serves a connected client), run the
server under the same watchdog and drive it from the Control Center or a
client as usual:

    .venv\\Scripts\\python.exe scripts\\loop_lag.py --serve --center --seconds 90

`--demo` blocks the loop on purpose; it proves the watchdog works (exit 0
only when the stall was seen and the stack points at the sleep).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import threading
import time
import traceback
from dataclasses import dataclass


def _stack(frame, limit: int = 12) -> str:
    """The loop thread's stack, newest frame last, trimmed to `limit` lines."""
    lines = traceback.format_stack(frame, limit=limit)
    return "".join(lines).rstrip()


@dataclass
class Stall:
    at: float  # seconds since the watchdog started
    seconds: float  # how late the callback ran (a lower bound on the block)
    stack: str
    thread: str = ""  # which thread held the loop when it was late


class LoopWatchdog:
    """Thread that measures event loop latency and prints the blocked stack."""

    def __init__(self, interval: float = 0.05, threshold: float = 0.4) -> None:
        self.interval = interval
        self.threshold = threshold
        self.stalls: list[Stall] = []
        self._loop = None
        self._loop_thread = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._started = 0.0

    def start(self) -> "LoopWatchdog":
        self._loop = asyncio.get_running_loop()
        self._loop_thread = threading.get_ident()
        self._started = time.perf_counter()
        self._thread = threading.Thread(target=self._watch, name="loop-watchdog", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def summary(self) -> dict:
        longest = max((s.seconds for s in self.stalls), default=0.0)
        return {
            "ran_s": round(time.perf_counter() - self._started, 2),
            "stalls": len(self.stalls),
            "longest_s": round(longest, 2),
            "detail": [{"at_s": round(s.at, 2), "seconds": round(s.seconds, 2), "stack": s.stack} for s in self.stalls],
        }

    def report(self) -> None:
        data = self.summary()
        print(
            f"=== event loop watchdog: ran {data['ran_s']} s, {data['stalls']} stall(s), "
            f"longest {data['longest_s']} s ===",
            file=sys.stderr,
        )
        for i, s in enumerate(self.stalls, 1):
            print(f"--- stall {i}: {s.seconds:.2f} s at t={s.at:.2f} s", file=sys.stderr)
            if s.stack:
                for line in s.stack.splitlines():
                    print(f"    {line}", file=sys.stderr)

    def _watch(self) -> None:
        while not self._stop.wait(self.interval):
            sent = time.perf_counter()
            done = threading.Event()
            try:
                assert self._loop is not None
                self._loop.call_soon_threadsafe(done.set)  # type: ignore[union-attr]
            except RuntimeError:  # the loop closed under us
                return
            if done.wait(self.threshold):
                continue
            # The callback is late: the loop thread is busy or blocked. Take a
            # picture now, before the loop frees up and moves on.
            frame = sys._current_frames().get(self._loop_thread)
            stack = _stack(frame) if frame is not None else ""
            thread = ""
            if frame is not None:
                name = threading.current_thread().name
                for t in threading.enumerate():
                    if t.ident == self._loop_thread:
                        name = t.name
                        break
                thread = name
            done.wait()  # wait for the loop to come back
            seconds = time.perf_counter() - sent
            stall = Stall(at=sent - self._started, seconds=seconds, stack=stack, thread=thread)
            self.stalls.append(stall)
            print(
                f"[stall] event loop was late by {seconds:.2f} s (loop thread {self._loop_thread}); stack when late:\n{stack}",
                file=sys.stderr,
            )


async def _demo() -> int:
    watchdog = LoopWatchdog(interval=0.05, threshold=0.3)
    watchdog.start()
    try:
        await asyncio.sleep(0.25)
        time.sleep(1.2)  # deliberate blocking call: the watchdog must see it
        await asyncio.sleep(0.25)
    finally:
        watchdog.stop()
    watchdog.report()
    longest = max((s.seconds for s in watchdog.stalls), default=0.0)
    ok = any("_demo" in s.stack for s in watchdog.stalls) and longest >= 1.0
    print("demo: watchdog saw the blocking call" if ok else "demo: FAILED to see the blocking call")
    return 0 if ok else 1


async def _task(args: argparse.Namespace) -> int:
    from opensky import cli

    argv = ["run", "--dry-run", "--text", args.task, "--quiet"]
    if args.provider:
        argv += ["--provider", args.provider]
    if args.decider:
        argv += ["--decider", args.decider]
    if args.max_turns:
        argv += ["--max-turns", str(args.max_turns)]
    if args.live:
        argv += ["--live", "--yes-live"]
    ns = cli.build_parser().parse_args(argv)
    cfg = cli._config_from_args(ns)  # noqa: SLF001 - the same config the command uses

    watchdog = LoopWatchdog(interval=args.interval, threshold=args.threshold)
    watchdog.start()
    try:
        rc = await cli._run_async(ns, cfg)  # noqa: SLF001 - run the same loop, in this process
    finally:
        watchdog.stop()
    watchdog.report()
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(watchdog.summary(), fh, ensure_ascii=False, indent=2)
        print(f"wrote {args.json}", file=sys.stderr)
    return rc


async def _server(args: argparse.Namespace) -> int:
    """Run the brain server itself under the watchdog (tasks come from a client)."""
    from opensky import cli
    from opensky.server import serve

    argv = ["serve", "--port", str(args.port)]
    if args.center:
        argv += ["--center", "--center-port", str(args.center_port)]
    if args.provider:
        argv += ["--provider", args.provider]
    if args.decider:
        argv += ["--decider", args.decider]
    ns = cli.build_parser().parse_args(argv)
    cfg = cli._config_from_args(ns)  # noqa: SLF001 - the same config the command uses
    center = {}
    if args.center:
        center = dict(center_port=args.center_port, pinned={}, on_center=lambda c: cli.offer_center(c, False))

    print(
        f"watching the brain loop: ws://{ns.host}:{args.port}/v1/session (provider={cfg.provider})",
        flush=True,
    )
    watchdog = LoopWatchdog(interval=args.interval, threshold=args.threshold)
    watchdog.start()
    stopped = False
    if args.seconds:

        async def stopper():
            nonlocal stopped
            await asyncio.sleep(args.seconds)
            stopped = True

        asyncio.get_running_loop().create_task(stopper())
    try:
        task = asyncio.create_task(serve(ns.host, ns.port, cfg, **center))
        while not task.done():
            if stopped:
                task.cancel()
                break
            await asyncio.sleep(0.5)
        try:
            await task
        except asyncio.CancelledError:
            pass
    finally:
        watchdog.stop()
    watchdog.report()
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(watchdog.summary(), fh, ensure_ascii=False, indent=2)
        print(f"wrote {args.json}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--demo", action="store_true", help="block the loop on purpose and check the watchdog")
    p.add_argument("--task", help="the request to run, like opensky run --text")
    p.add_argument(
        "--serve", action="store_true", help="watch the brain server loop instead of running one task (needs a client)"
    )
    p.add_argument("--center", action="store_true", help="with --serve: also serve the Control Center")
    p.add_argument("--port", type=int, default=8775, help="with --serve: brain port")
    p.add_argument("--center-port", type=int, default=8777, help="with --serve --center: first Control Center port")
    p.add_argument(
        "--seconds", type=float, default=0.0, help="with --serve: stop after this many seconds (0: until Ctrl+C)"
    )
    p.add_argument("--provider", help="vendor:model (default: from config / env)")
    p.add_argument("--decider", help="local | openai:... | structured:...")
    p.add_argument("--max-turns", type=int)
    p.add_argument("--live", action="store_true", help="inject real input (default: dry-run, inject nothing)")
    p.add_argument("--json", help="write the stall summary to this file")
    p.add_argument("--interval", type=float, default=0.05, help="how often the loop is pinged (s)")
    p.add_argument("--threshold", type=float, default=0.4, help="how late a ping may be before a stall is printed (s)")
    args = p.parse_args(argv)
    if args.demo:
        return asyncio.run(_demo())
    if args.serve:
        return asyncio.run(_server(args))
    if not args.task:
        p.error("pass --task, --serve or --demo")
    return asyncio.run(_task(args))


if __name__ == "__main__":
    raise SystemExit(main())

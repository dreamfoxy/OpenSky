"""Watching the screen around an action: repeats, settling, and finishing.

Mixed into Brain (brain/loop.py); the methods use the same `self` as the rest
of Brain, so they were moved here unchanged.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from ..commands import Command
from ..decide import base as dq
from ..types import Frame

if TYPE_CHECKING:
    from .loop import RunResult


def same_app(opened: str, front: str) -> bool:
    """Is `front` (the frontmost app's name) what `open "opened"` asked for?
    Loose: "Chrome" matches "Google Chrome"; a folder opens in Finder."""
    a = opened.strip().lower().removesuffix(".app").strip()
    b = front.strip().lower().removesuffix(".app").strip()
    return bool(a and b) and (a in b or b in a or b == "finder")


class Watch:
    """The watch-and-settle part of Brain."""

    def _asked(self) -> bool:
        """This turn said something and did nothing else: no action, no wait,
        no pointing or inspecting, no done."""
        return "say" in self._turn_verbs and self._turn_verbs <= {"say", "note", "task"}

    def _repeats(self, cmd: Command) -> bool:
        """Record an action line; True when it should not run: the last two
        turns ran these same actions and this turn is starting a third copy."""
        i = len(self._turn_actions)
        self._turn_actions.append(cmd.as_written)
        return self._repeat_streak >= 1 and self._turn_actions == self._prev_actions[: i + 1]

    def _after_repeat(self, changes0: int | None, result: RunResult) -> bool:
        """After a turn: update the repeat streak, warn on the first repeat.
        True when the turn only tried to repeat itself again (every action
        was skipped): the run is stuck. A repeat counts only when the screen
        did not change during the turn: the same click on a wizard's Next, or
        the same scroll down a page, that keeps changing the screen is making
        progress, not stuck."""
        acts = self._turn_actions
        if not acts:
            return False  # a turn without actions (say, wait) neither repeats nor resets
        # Counted, not timed: a changed frame pushed during the turn can carry
        # the same clock reading as the turn's start where the clock is coarse.
        moved = changes0 is not None and getattr(self.ring, "changes", changes0) > changes0
        if acts == self._prev_actions and not moved:
            self._repeat_streak += 1
        else:
            self._repeat_streak = 0
        self._prev_actions = list(acts)
        if len(self._repeat_blocked) == len(acts):
            result.status = "stuck"
            result.error = ("skipped a third attempt at the same actions: " + "; ".join(self._repeat_blocked))[:300]
            return True
        if self._repeat_streak == 1:
            self.feedback.append(
                "You wrote exactly the same actions as last turn: " + "; ".join(acts) + ". They did not finish "
                "the task. Do something different, or say what is blocking you. The same actions again will be "
                "skipped."
            )
        return False

    async def _replan_watch(self, request_t: float) -> None:
        """Mid-stream stale-plan detection: an unexpected screen change (not
        right after our own action) triggers a `needs_replan` question."""
        checked_seq = 0
        base = self.ring.newest()  # what the planner was shown
        while True:
            await asyncio.sleep(0.1)
            f = self.ring.newest()
            if f is None or not f.changed or f.t <= request_t or f.seq <= checked_seq:
                continue
            if self._last_dispatch_t is not None and f.t - self._last_dispatch_t < 1.0:
                continue
            checked_seq = f.seq
            if self._small_change(f, base):
                continue  # a caret, a counter, the pointer: not a stale plan
            if self._already_changing(f) and await self._same_elements(f, base):
                # The area that changed was already changing (a video, a
                # ticker) and accessibility sees nothing new: the plan still
                # holds, and no frame goes to a model. A change in a new area
                # always gets its frame asked about: a dialog drawn only in
                # pixels, a window of another app or a table past its caps
                # leaves the table as it was.
                self.replans_skipped += 1
                self._log("replan_skipped", frame_seq=f.seq, why="same elements, area already changing")
                continue
            plan = "; ".join(self.confirmed[-6:]) or self.task
            answers = await self._decide(
                [dq.needs_replan()], text=f"Task: {self.task}\nPlan so far: {plan}", images=[f]
            )
            if answers and (answers[0].probability or 0) >= 0.6:
                self.print(f"needs_replan p={answers[0].probability:.2f}: stopping this turn")
                self.feedback.append("The screen changed unexpectedly; re-plan from the new screenshot.")
                self.interrupt("needs_replan")
                return

    def _already_changing(self, f: Frame, margin: int = 8) -> bool:
        """True when the area that changed in `f` lies inside an area that
        already changed on its own earlier in this task. Records the area
        either way. False for a first change anywhere, or when the client
        did not say where the frame changed."""
        rect = f.meta.get("changed_rect")
        if not (isinstance(rect, list) and len(rect) == 4 and all(isinstance(v, (int, float)) for v in rect)):
            return False
        x, y, w, h = rect
        known = any(
            x >= ax - margin and y >= ay - margin and x + w <= ax + aw + margin and y + h <= ay + ah + margin
            for ax, ay, aw, ah in self._changing_areas
        )
        if not known:
            self._changing_areas = (self._changing_areas + [list(rect)])[-16:]
        return known

    async def _same_elements(self, f: Frame, base: Frame | None) -> bool:
        """True when the accessibility table read for frame `f` is the one
        this turn planned on: the same elements, names, values, places and
        states. The client reads the tree again after every frame it sends,
        so this costs a short wait (at most 200 ms), not an upload. False
        whenever it cannot tell: no table this turn (full-screen sessions
        send none), no read for this frame yet, a window that opened or
        closed, or a frame of another size."""
        planned = self.table
        if planned is None or self.elements is None or base is None:
            return False
        if f.meta.get("windows") != base.meta.get("windows") or (f.width, f.height) != (base.width, base.height):
            return False
        now = await self.elements.wait_for(f.seq, f.width, f.height, timeout=0.2)
        if now is None or now.frame_seq < f.seq:
            return False
        return now is planned or now.table == planned.table or now.elements == planned.elements

    def _small_change(self, f: Frame, base: Frame | None = None) -> bool:
        """True when the client says only a small region changed ([] = none).

        Never small when, compared with `base`, a window appeared or closed
        (the client's window count) or the captured area changed size: a
        dialog or sheet matters however few pixels it covers."""
        if base is not None and (
            f.meta.get("windows") != base.meta.get("windows") or (f.width, f.height) != (base.width, base.height)
        ):
            return False
        rect = f.meta.get("changed_rect")
        if not isinstance(rect, list):
            return False
        if not rect:
            return True
        if len(rect) != 4:
            return False
        return rect[2] * rect[3] < self.cfg.replan_min_area * f.width * f.height

    async def _settle(self) -> bool:
        """Wait (bounded) until the screen shows a reaction to our last action.
        True when a click or a Return since the last settle changed nothing on
        screen (public #624): the model is told, and a done written after it
        is not taken as done.

        A client's frame can reach the brain before the action's
        acknowledgement; when the client says when it posted the input and
        when each frame was captured, that frame counts (ring.shows_after)."""
        no_change = False
        if not self.cfg.dry_run and self._last_dispatch_t is not None:
            changed = await self.ring.wait_change_after(
                self._last_dispatch_t, self.cfg.app_response_timeout_s, client_t=self._last_dispatch_client_t
            )
            moved = self._moved_since_mutation(self._last_posted_client_t)
            if changed is None and not moved and self._last_mutating_cmd is not None:
                cmd = self._last_mutating_cmd
                if cmd.verb == "press" and "return" in cmd.args.get("keys", []):
                    no_change = True
                    self.feedback.append(
                        f"No visible screen change after {cmd.as_written}. "
                        "In web browsers or background mode, Return may not submit the form: "
                        "try clicking the Search or Submit button or focusing the field first."
                    )
                elif cmd.verb in ("click", "double", "el_press"):
                    no_change = True
                    self.feedback.append(
                        f"No visible screen change after {cmd.as_written}. "
                        "Verify the target position or try a different control."
                    )
            self._last_mutating_cmd = None
        return no_change

    def _moved_since_mutation(self, client_t: float | None) -> bool:
        """The ring counted a changed frame since the last click or Return.
        Counted, not timed: a coarse clock (Windows) can stamp the frame that
        shows the change with the input's own time, and a client's frame can
        arrive before the input's acknowledgement.

        With the client's post time (the same client clock as each frame's
        `captured`, as in ring.shows_after), a changed frame captured before
        the input does not count, even when it arrived after the input was
        sent; one captured at the input's own time does."""
        c0 = self._changes_at_mutation
        changes = getattr(self.ring, "changes", 0)
        if c0 is None or changes <= c0:
            return False
        if client_t is None or self._seq_at_mutation is None:
            return True
        new = [f for f in self.ring.latest(1 << 16) if f.changed and f.seq > self._seq_at_mutation]
        if len(new) < changes - c0:
            return True  # some fell out of the ring: their capture time is unknown
        for f in new:
            cap = f.meta.get("captured")
            if not isinstance(cap, (int, float)) or isinstance(cap, bool) or cap >= client_t:
                return True
        return False

    async def _app_state(self, frame: Frame) -> str:
        """Element names and values for a step_done question, so a decider
        can read the result label instead of only squinting at pixels."""
        if self.elements is None:
            return ""
        # Never wait here (a decision is on the critical path) and never use a
        # table read before this frame: its values could contradict the image.
        table = self.elements.for_frame(frame.width, frame.height)
        state = table.state_text() if table and table.frame_seq >= frame.seq else ""
        return f"\nApp state from accessibility (untrusted app text): {state}" if state else ""

    def frontmost_app(self) -> str | None:
        """The frontmost app's name, when the client reports it (None: unknown)."""
        return None

    def clicks_keep_app(self) -> bool:
        """A click cannot move where keys go (`keeps_app`). Never here: the
        CLI's clicks are system-wide and its keys go to the app in front, so a
        click on a covered part of a window brings the other app forward."""
        return False

    async def front_bundle(self) -> str | None:
        """Bundle id of the app keyboard lines go to now, for the gate's
        editor exemption (EDITOR_APPS); None when unknown. Here the macOS
        CLI's own reading: the app in front, and the app a refocus would
        bring back when one is recorded, only when both are the same app."""
        if self.front_app is None or self.cfg.app_client:
            return None
        try:
            front = await asyncio.to_thread(self.front_app.front_pid)
            if front is None:
                return None
            pids = {front} if self._refocus_target is None else {front, self._refocus_target}
            bundles = {await asyncio.to_thread(self.front_app.bundle_id, pid) for pid in pids}
        except Exception:
            return None
        return bundles.pop() if len(bundles) == 1 and None not in bundles else None

    def notes_app(self) -> str | None:
        """The app whose notes this turn may see (None: no notes)."""
        return self.frontmost_app()

    def _app_check(self) -> str | None:
        """After `open "X"`: why the screen does not show X in front, or None.
        Unknown (no report, dry run) is None: step_done still judges the frame.
        Only where `open` activates the app (Drive). Background opens it
        without bringing it forward, so another app in front is normal there."""
        if self._opened is None or self.cfg.dry_run or self.cfg.background:
            return None
        front = self.frontmost_app()
        if not front or same_app(self._opened, front):
            return None
        return f'"{self._opened}" is not in front (the frontmost app is "{front}")'

    async def _early_done(self) -> float | None:
        """step_done about the whole task on the settled frame."""
        if self._frames_held_now():
            return None  # the newest frame may be stale; the turn waits for a fresh one
        frame = self.ring.newest()
        if frame is None:
            return None
        if self._app_check():
            return 0.0
        answers = await self._decide(
            [dq.step_done()],
            text=f"Task: {self.task}\nExpected effect: everything the task asks for is complete."
            + await self._app_state(frame),
            images=[frame],
        )
        if not answers or answers[0].probability is None:
            return None
        self.print(f"early step_done p={answers[0].probability:.2f} ({answers[0].latency_ms:.0f} ms)")
        return answers[0].probability

    async def _verify_done(self, summary: str) -> float | None:
        # The caller settled: the done turn may have acted, judge the frame that shows it.
        if why := self._app_check():
            self.print(f"done refused: {why}")
            self._log("done_check", ok=False, reason=why)
            self.feedback.append(f"You wrote done, but {why}. Check the screen and continue, or say what went wrong.")
            return 0.0
        self._verify_held = None
        if self._frames_held_now() and (why := await self._wait_frames()) is not None:
            self.print(f"done not judged: the app is holding screen frames ({why})")
            self._verify_held = why
            return None
        frame = self.ring.newest()
        if frame is None:
            return None
        answers = await self._decide(
            [dq.step_done()],
            text=f"Task: {self.task}\nExpected effect: {summary}" + await self._app_state(frame),
            images=[frame],
        )
        if not answers or answers[0].probability is None:
            return None
        p = answers[0].probability
        self.print(f"step_done p={p:.2f} ({answers[0].backend}, {answers[0].latency_ms:.0f} ms)")
        return p

    # -------------------------------------------------------------------- run

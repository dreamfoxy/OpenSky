"""A workflow recorded from a task that already ran well.

The audit log holds every change a task made, in order, with the text it typed
replaced by its length (store.redacted_line). Here those lines become steps:
the same clicks, keys and openings in plain words, with a `{text 1}` blank
wherever the task typed something, since that text is not kept.

A recorded step goes through the same planner, safety gate, confirmations and
app rules as any other step. Coordinates are the ones the task used, so a
recorded workflow is a head start on the same screen, not a promise.
"""

from __future__ import annotations

import time
from typing import Any, Iterable

from .store import StoreError
from .workflows import MAX_STEPS


def _where(app: str) -> str:
    return f" in {app}" if app else ""


def _words(rest: str) -> list[str]:
    return rest.split()


def describe(line: str, app: str = "", blanks: list[str] | None = None) -> str | None:
    """One audit line as a step, or None when it is not something a step can say."""
    line = " ".join(line.split())
    verb, _, rest = line.partition(" ")
    verb, rest = verb.lower(), rest.strip()
    where = _where(app)
    if verb == "type":
        blanks = [] if blanks is None else blanks
        name = f"text {len(blanks) + 1}"
        blanks.append(name)
        return f"Type {{{name}}}{where}"
    if verb in ("click", "double"):
        if rest.startswith("#"):
            return f"{'Click' if verb == 'click' else 'Double-click'} the element {rest}{where}"
        xy = _words(rest)
        if len(xy) != 2:
            return None
        return f"{'Click' if verb == 'click' else 'Double-click'} at {xy[0]}, {xy[1]}{where}"
    if verb == "drag":
        xy = _words(rest)
        if len(xy) != 4:
            return None
        return f"Drag from {xy[0]}, {xy[1]} to {xy[2]}, {xy[3]}{where}"
    if verb == "scroll":
        xy = _words(rest)
        if len(xy) != 4:
            return None
        return f"Scroll at {xy[0]}, {xy[1]} by {xy[2]}, {xy[3]}{where}"
    if verb == "copy":
        xy = _words(rest)
        if len(xy) != 4:
            return None
        return f"Copy the area at {xy[0]}, {xy[1]}, {xy[2]}, {xy[3]}{where}"
    if verb == "press":
        return f"Press {rest}{where}" if rest else None
    if verb in ("hold", "release"):
        return f"{verb.capitalize()} {rest}{where}" if rest else None
    if verb == "open":
        return f"Open {rest}" if rest else None
    return None


def steps_from_audit(rows: Iterable[dict[str, Any]], limit: int = MAX_STEPS) -> list[str]:
    """The steps of what these audit rows did, oldest first.

    Only rows that changed something and went through (`kind` "action",
    `result` "ok") count. A run of type lines becomes one Type step, because
    the text is not in the log and one blank asks for it once.
    """
    ordered = sorted(rows, key=lambda r: r.get("n", 0))
    steps: list[str] = []
    blanks: list[str] = []
    typing = False
    for row in ordered:
        if row.get("kind") != "action" or row.get("result") != "ok":
            typing = False
            continue
        step = describe(str(row.get("detail", "")), str(row.get("app", "") or ""), blanks)
        if step is None:
            typing = False
            continue
        if step.startswith("Type {") and typing:
            blanks.pop()  # the same blank covers the next chunk of typing
            typing = True
            continue
        typing = step.startswith("Type {")
        steps.append(step)
    return steps[:limit]


def from_run(store, run_id: int, name: str | None = None) -> dict[str, Any]:
    """A workflow spec made of everything a finished run did."""
    row = store.run(run_id)
    if row is None:
        raise StoreError("No task by that number.")
    end = row["ended"] if row["ended"] is not None else time.time()
    # Audit times are rounded to the millisecond, so the window is widened by
    # that much on both sides.
    steps = steps_from_audit(store.audit_between(row["started"] - 0.001, end + 0.001))
    if not steps:
        raise StoreError("That task changed nothing that can be a step.")
    label = " ".join((name or row["title"]).split())[:80] or "Recorded workflow"
    return {"name": label, "steps": steps}


def from_latest(store, name: str | None = None) -> dict[str, Any]:
    """From the newest finished task whose audit rows can make a step."""
    for row in store.runs(20):
        if row["ended"] is None:
            continue
        try:
            return from_run(store, row["id"], name)
        except StoreError:
            continue
    raise StoreError("No recent task left actions that can be a step.")

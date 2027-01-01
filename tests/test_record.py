"""Recording a workflow from what a finished task did (record.py)."""

import time

from opensky import record
from opensky.store import Store, StoreError
from opensky.workflows import Workflow


def audit(store, detail, *, app="Chrome", result="ok", kind="action"):
    store.audit(kind, detail, app=app, result=result)


def test_clicks_presses_and_typing_become_steps():
    store = Store(":memory:")
    audit(store, "open Google Chrome", app="")
    audit(store, 'type "[5 chars]"')
    audit(store, 'type "[3 chars]"')
    audit(store, "press ctrl+s")
    audit(store, "click 619 435")
    steps = record.steps_from_audit(store.audit_between(0, 1 << 60))
    assert steps == [
        "Open Google Chrome",
        "Type {text 1} in Chrome",
        "Press ctrl+s in Chrome",
        "Click at 619, 435 in Chrome",
    ]
    # A recorded workflow must be a workflow the app would accept.
    assert Workflow.read({"name": "Recorded", "steps": steps}).blanks == ["text 1"]
    store.close()


def test_failed_and_dry_run_rows_are_not_steps():
    store = Store(":memory:")
    audit(store, "click 1 2", result="failed: blocked")
    audit(store, "click 2 3", kind="dry-run")
    audit(store, "click 5 6")
    audit(store, "click 7 8", result="failed: blocked")
    assert record.steps_from_audit(store.audit_between(0, 1 << 60)) == ["Click at 5, 6 in Chrome"]
    store.close()


def test_the_other_commands_keep_their_shape():
    lines = {
        "double 10 20": "Double-click at 10, 20 in A",
        "drag 1 2 3 4": "Drag from 1, 2 to 3, 4 in A",
        "scroll 5 6 0 -120": "Scroll at 5, 6 by 0, -120 in A",
        "copy 1 2 30 40": "Copy the area at 1, 2, 30, 40 in A",
        "press #3": "Press #3 in A",
        "hold ctrl": "Hold ctrl in A",
    }
    for line, step in lines.items():
        assert record.describe(line, "A") == step
    assert record.describe("move 1 2", "A") is None
    assert record.describe("say something", "A") is None


def test_from_run_takes_only_what_happened_during_the_run():
    store = Store(":memory:")
    run_id = store.start_run("Make the report", source="app", mode="live", provider="openai:x")
    time.sleep(0.03)  # the clock on Windows is coarse; a whole run can share one tick
    audit(store, "click 10 20", app="Files")
    time.sleep(0.03)
    store.end_run(run_id, "done", "made it")
    time.sleep(0.03)
    audit(store, "click 30 40", app="Files")
    spec = record.from_run(store, run_id)
    assert spec == {"name": "Make the report", "steps": ["Click at 10, 20 in Files"]}
    store.close()


def test_from_run_refuses_a_task_that_did_nothing():
    store = Store(":memory:")
    run_id = store.start_run("Just talk", source="app", mode="live", provider="openai:x")
    store.end_run(run_id, "done")
    try:
        record.from_run(store, run_id)
    except StoreError as exc:
        assert "changed nothing" in str(exc)
    else:
        raise AssertionError("a task with no actions cannot become a workflow")
    store.close()


def test_from_latest_skips_a_task_that_did_nothing():
    store = Store(":memory:")
    older = store.start_run("Older task", source="app", mode="live", provider="openai:x")
    time.sleep(0.03)
    audit(store, "click 1 2")
    time.sleep(0.03)
    store.end_run(older, "done")
    time.sleep(0.03)
    newer = store.start_run("Newer task", source="app", mode="live", provider="openai:x")
    store.end_run(newer, "done")
    spec = record.from_latest(store)
    assert spec["name"] == "Older task"
    store.close()

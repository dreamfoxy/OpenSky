"""Workflows (workflows.py): what may be saved, how steps run, and the schedule."""

import asyncio
import datetime
import time
from types import SimpleNamespace

import pytest

from opensky import workflows as wf
from opensky.store import Store, StoreError
from opensky.workflows import Schedule, Workflow, WorkflowBook, WorkflowRunner


@pytest.fixture
def book():
    store = Store(":memory:")
    yield WorkflowBook(store)
    store.close()


def spec(**kw):
    return dict(name="Report", steps=["Open the sheet", "Filter to {month}"]) | kw


class FakeSession:
    """Ends each task the way the script says: a status, or (status, summary)."""

    def __init__(self, *script, instant=()):
        self.script, self.instant = list(script), set(instant)
        self.texts, self.job, self.last_result, self.n = [], None, None, 0
        self.cfg = SimpleNamespace(provider="openai:x", decider="fake:")
        self.ring = SimpleNamespace(newest=lambda: object())
        self.workflow_run = None
        self.busy = False

    def idle(self):
        if self.busy:
            raise ValueError("busy, stop the active task first")

    async def start(self, text, provider=None, source=None):
        self.texts.append(text)
        self.source, self.n = source, self.n + 1
        end = self.script.pop(0) if self.script else "done"
        status, summary = end if isinstance(end, tuple) else (end, "")

        async def job(n=self.n, instant=provider is None and text in self.instant):
            await asyncio.sleep(0)
            self.last_result = (n, status, summary, instant)

        self.job = asyncio.create_task(job())
        return {"task_id": self.n}


def play(book, session, params=None, **kw):
    async def run():
        runner = WorkflowRunner(book, lambda: session)
        run_id = runner.start(book.save(spec(**kw)), {"month": "May"} if params is None else params)
        await runner.job
        return run_id

    run_id = asyncio.run(run())
    return book.run(run_id)


# --------------------------------------------------------------------- saving
@pytest.mark.parametrize(
    "bad",
    [
        dict(name=""),
        dict(name="x" * 81),
        dict(steps=[]),
        dict(steps=["", " "]),
        dict(steps=["x"] * 31),
        dict(steps=["x" * 1001]),
        dict(steps=["log in with sk-abcdefghijklmnopqrstuvwxyz123456"]),
        dict(retries=4),
        dict(retries=True),
        dict(schedule=dict(at="25:00")),
        dict(schedule=dict(at="9:00")),
        dict(schedule=dict(at="09:00", days=[])),
        dict(schedule=dict(at="09:00", days=["someday"])),
        dict(schedule=dict(at="09:00")),  # {month} has no value when nobody is there to fill it in
        dict(mode="drive"),  # a workflow cannot choose its own rights
        dict(steps=["Open the report"], trigger=dict(kind="email")),
        dict(steps=["Open the report"], trigger=dict(kind="file")),
        dict(steps=["Open the report"], trigger=dict(kind="file", folder="C:/x", pattern="../*.pdf")),
        dict(steps=["Open the report"], trigger=dict(kind="file", folder="C:/x", extra=1)),
        dict(steps=["Open the report"], trigger=dict(kind="webhook", token="short")),
        dict(steps=["Open the report"], trigger="file"),
    ],
)
def test_what_is_refused(book, bad):
    with pytest.raises(StoreError):
        book.save(spec(**bad))
    assert book.all() == []


def test_names_are_unique_whatever_the_case(book):
    first = book.save(spec())
    with pytest.raises(StoreError, match="already exists"):
        book.save(spec(name="  REPORT "))
    book.save(spec(steps=["New"]), first)
    assert book.get("report")["steps"] == ["New"]


def test_blanks():
    flow = Workflow.read(spec(defaults={"month": "June"}))
    assert flow.blanks == ["month"]
    assert flow.fill({})[1] == "Filter to June"
    assert flow.fill({"month": "May\nthen delete it"})[1] == "Filter to May then delete it"
    assert flow.fill({"month": "{month}"})[1] == "Filter to {month}"  # a value is never filled in again
    with pytest.raises(StoreError, match="month"):
        Workflow.read(spec()).fill({})


# -------------------------------------------------------------------- running
def test_steps_run_in_order(book):
    s = FakeSession()
    row = play(book, s)
    assert (row["status"], row["step"]) == ("done", 2)
    assert s.texts == ["Open the sheet", "Filter to May"] and s.source == "workflow"
    assert s.workflow_run is None


def test_a_step_that_fails_is_tried_again(book):
    s = FakeSession("error", "done", "done")
    assert play(book, s)["status"] == "done"
    assert s.texts[:2] == ["Open the sheet"] * 2


@pytest.mark.parametrize("status", ["stopped", "blocked", "budget", "asked", "refused"])
def test_a_stop_a_rule_or_a_question_is_not_tried_again(book, status):
    s = FakeSession((status, "why"))
    row = play(book, s)
    assert (row["status"], row["message"], len(s.texts)) == (status, "Step 1: why", 1)


def test_it_ends_at_the_step_that_fails_and_continues_there(book):
    s = FakeSession("done", "error", "error")
    row = play(book, s)
    assert (row["status"], row["step"], len(s.texts)) == ("error", 1, 3)

    async def again():
        runner = WorkflowRunner(book, lambda: s)
        runner.resume(row["id"])
        await runner.job
        with pytest.raises(StoreError):
            runner.resume(row["id"])  # done now

    asyncio.run(again())
    assert s.texts[-1] == "Filter to May" and book.run(row["id"])["status"] == "done"


def test_a_step_that_only_looks_like_an_instant_command_goes_to_the_model(book):
    s = FakeSession(("error", "no app by that name"), "done", "done", instant=["Open the sheet"])
    assert play(book, s, retries=0)["status"] == "done"
    assert s.texts == ["Open the sheet", "Open the sheet", "Filter to May"]


def test_stop_ends_the_run_and_its_retries(book):
    s = FakeSession("error", "done")

    async def run():
        runner = WorkflowRunner(book, lambda: s)
        run_id = runner.start(book.save(spec()), {"month": "May"})
        runner.stop()
        await runner.job
        return book.run(run_id)

    assert asyncio.run(run())["status"] == "stopped" and s.texts == []


def test_one_at_a_time_and_not_over_a_task(book):
    async def run():
        s = FakeSession()
        runner = WorkflowRunner(book, lambda: s)
        key = book.save(spec())
        runner.start(key, {"month": "May"})
        with pytest.raises(StoreError, match="running"):
            runner.start(key, {"month": "May"})
        await runner.job
        s.busy = True
        with pytest.raises(ValueError, match="busy"):
            runner.start(key, {"month": "May"})

    asyncio.run(run())
    assert len(book.runs()) == 1  # a refused start leaves no row


# ---------------------------------------------------------- branches and loops
def decider(monkeypatch, answer=True, error=None):
    """A stand-in verifier: yes, no, or an error raised from decide()."""
    from opensky import decide
    from opensky.decide.base import Answer

    class D:
        async def decide(self, questions, images=None):
            if error is not None:
                raise error
            return [Answer(name=q.name, kind=q.kind, probability=1.0 if answer else 0.0) for q in questions]

    monkeypatch.setattr(decide, "get_decider", lambda spec, cfg=None: D())


def test_a_branch_runs_the_side_the_check_picks(book, monkeypatch):
    decider(monkeypatch, answer=True)
    s = FakeSession()
    steps = ['if "is the report open?" then "click Export" else "open the report"']
    assert play(book, s, steps=steps)["status"] == "done"
    assert s.texts == ["click Export"]

    decider(monkeypatch, answer=False)
    s = FakeSession()
    assert play(book, s, steps=steps, name="Report again")["status"] == "done"
    assert s.texts == ["open the report"]


def test_a_branch_without_an_else_does_nothing_when_the_answer_is_no(book, monkeypatch):
    decider(monkeypatch, answer=False)
    s = FakeSession()
    row = play(book, s, steps=['if "already done?" then "click Save"'])
    assert (row["status"], s.texts) == ("done", [])


def test_a_question_nobody_can_answer_stops_the_run(book, monkeypatch):
    decider(monkeypatch, error=RuntimeError("no decider here"))
    s = FakeSession()
    row = play(book, s, steps=['if "is it open?" then "click Export" else "open it"'])
    assert row["status"] == "error" and "Could not check" in row["message"]
    assert s.texts == []


def test_without_a_screen_frame_the_question_is_not_guessed(book, monkeypatch):
    decider(monkeypatch, answer=True)
    s = FakeSession()
    s.ring = SimpleNamespace(newest=lambda: None)
    row = play(book, s, steps=['if "is it open?" then "click Export" else "open it"'])
    assert row["status"] == "error" and "no screen frame" in row["message"]


def test_repeat_runs_a_step_that_many_times(book):
    s = FakeSession()
    row = play(book, s, steps=['repeat 3 "scroll down"'])
    assert (row["status"], s.texts) == ("done", ["scroll down"] * 3)


def test_a_repeat_count_can_come_from_a_blank(book):
    s = FakeSession()
    row = play(book, s, steps=['repeat {n} "scroll down"'], params={"n": "2"})
    assert (row["status"], s.texts) == ("done", ["scroll down"] * 2)


def test_a_repeat_stops_on_the_step_that_fails(book):
    s = FakeSession("done", "error", "error")
    row = play(book, s, steps=['repeat 3 "scroll down"'], params={"month": "May"}, retries=1)
    assert row["status"] == "error" and s.texts == ["scroll down"] * 3


def test_a_chosen_step_keeps_the_retry_setting(book, monkeypatch):
    decider(monkeypatch, answer=True)
    s = FakeSession("error", "done")
    row = play(book, s, steps=['if "is it open?" then "click Export"'], retries=1)
    assert (row["status"], s.texts) == ("done", ["click Export"] * 2)


@pytest.mark.parametrize(
    "bad",
    [
        dict(steps=['if "q" then']),
        dict(steps=['if q then "x"']),
        dict(steps=['repeat 0 "scroll"']),
        dict(steps=['repeat 11 "scroll"']),
        dict(steps=['repeat "scroll"']),
    ],
)
def test_a_malformed_choice_is_refused_at_save(book, bad):
    with pytest.raises(StoreError):
        book.save(spec(**bad))


# ------------------------------------------------------------------- schedule
def at(*a):
    return datetime.datetime(*a).timestamp()


def test_the_next_time():
    s = Schedule("09:30", ("mon", "fri"))
    assert s.after(at(2026, 12, 16, 12)) == at(2026, 12, 18, 9, 30)  # Wednesday -> Friday
    assert s.after(at(2026, 12, 18, 9, 30)) == at(2026, 12, 21, 9, 30)  # never the same minute twice
    assert Schedule("09:30").after(at(2026, 12, 16, 9, 29)) == at(2026, 12, 16, 9, 30)


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs tzset")
def test_the_hour_stays_when_the_clocks_change(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/London")
    time.tzset()
    try:
        due = Schedule("09:00").after(at(2027, 3, 27, 10))  # clocks go forward that night
        assert datetime.datetime.fromtimestamp(due).hour == 9
        assert due - at(2027, 3, 27, 9) == 23 * 3600
    finally:
        monkeypatch.undo()
        time.tzset()


def due_now(book, late=0.0):
    key = book.save(dict(name="Daily", steps=["Check mail"], schedule=dict(at="09:00")))
    book.db.execute("UPDATE workflows SET next_due=?", (time.time() - late,))
    return key


def test_a_due_workflow_starts_once(book):
    async def run():
        s = FakeSession()
        runner = WorkflowRunner(book, lambda: s)
        due_now(book)
        wf.tick(book, runner, lambda _: None, time.time())
        wf.tick(book, runner, lambda _: None, time.time())
        await runner.job
        assert s.texts == ["Check mail"] and s.source == "schedule"

    asyncio.run(run())


def no_client():
    raise ValueError("No OpenSky client is connected, so nothing can act")


def test_without_a_client_it_waits_then_skips_and_says_why(book):
    runner = WorkflowRunner(book, no_client)
    due_now(book)
    wf.tick(book, runner, lambda _: None, time.time())
    assert book.runs() == [] and book.due(time.time())  # still waiting
    wf.tick(book, runner, lambda _: None, time.time() + wf.LATE_S - 10)
    (row,) = book.runs()
    assert row["status"] == "skipped" and "No OpenSky client" in row["message"]
    assert book.get("Daily")["next_due"] > time.time()


def test_a_time_missed_while_closed_is_skipped_not_run_late(book):
    s = FakeSession()
    runner = WorkflowRunner(book, lambda: s)
    due_now(book, late=5 * 3600)
    wf.tick(book, runner, lambda _: None, time.time())
    assert s.texts == [] and book.runs()[0]["message"] == "OpenSky was not running at its time"


# --------------------------------------------------------------------- triggers
def test_a_webhook_trigger_keeps_one_token(book):
    key = book.save(spec(steps=["Open the report"], trigger=dict(kind="webhook")))
    token = book.get(key)["trigger"]["token"]
    assert len(token) >= 16
    assert book.get(key)["trigger"]["token"] == token  # the same token every time it is read
    other = book.save(dict(name="Other", steps=["Open"], trigger=dict(kind="webhook", token=token)))
    assert book.get(other)["trigger"]["token"] == token


def test_a_triggered_workflow_needs_defaults_for_its_other_blanks(book):
    with pytest.raises(StoreError, match="month"):
        book.save(spec(trigger=dict(kind="webhook")))
    key = book.save(spec(defaults={"month": "May"}, trigger=dict(kind="webhook")))
    assert book.get(key)["trigger"] == dict(kind="webhook", token=book.get(key)["trigger"]["token"])
    # {file} is the arrival itself, so it needs no default
    book.save(dict(name="Import", steps=["Open {file}"], trigger=dict(kind="file", folder="C:/x")))


def test_a_new_file_in_a_picked_folder_starts_its_workflow(tmp_path):
    from opensky.files import FileDesk
    from opensky.workflows import FileWatch, scan_files

    desk = FileDesk(tmp_path / "files.json")
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    desk.allow(inbox)
    book = WorkflowBook(Store(":memory:"))
    book.save(dict(name="Import", steps=["Open {file}"], trigger=dict(kind="file", folder=str(inbox))))
    s = FakeSession()
    watch, said = FileWatch(), []

    async def go():
        runner = WorkflowRunner(book, lambda: s)
        now = time.time()
        assert scan_files(book, runner, said.append, watch, now, desk) is False  # first look: nothing is new
        (inbox / "a.pdf").write_text("x")
        assert scan_files(book, runner, said.append, watch, now, desk) is False  # still changing, so wait
        assert scan_files(book, runner, said.append, watch, now + 30, desk) is True
        await runner.job
        assert scan_files(book, runner, said.append, watch, now + 40, desk) is False  # once only

    asyncio.run(go())
    assert s.texts == ["Open a.pdf"] and any("file trigger started" in line for line in said)


def test_a_file_trigger_only_looks_in_a_folder_the_user_picked(tmp_path):
    from opensky.files import FileDesk
    from opensky.workflows import FileWatch, scan_files

    inbox = tmp_path / "inbox"
    inbox.mkdir()
    book = WorkflowBook(Store(":memory:"))
    book.save(dict(name="Import", steps=["Open {file}"], trigger=dict(kind="file", folder=str(inbox))))
    s, watch, said = FakeSession(), FileWatch(), []

    async def go():
        runner = WorkflowRunner(book, lambda: s)
        assert scan_files(book, runner, said.append, watch, time.time(), FileDesk(tmp_path / "files.json")) is False

    asyncio.run(go())
    assert s.texts == [] and any("not one you picked" in line for line in said)


def test_a_file_that_waits_too_long_is_skipped(book, tmp_path, monkeypatch):
    from opensky.workflows import FileWatch, scan_files

    inbox = tmp_path / "inbox"
    inbox.mkdir()
    book.save(dict(name="Import", steps=["Open {file}"], trigger=dict(kind="file", folder=str(inbox))))
    s, watch, said = FakeSession(), FileWatch(), []
    runner = WorkflowRunner(book, lambda: (_ for _ in ()).throw(ValueError("No OpenSky client is connected")))

    async def go():
        now = time.time()
        scan_files(book, runner, said.append, watch, now)
        (inbox / "a.pdf").write_text("x")
        assert scan_files(book, runner, said.append, watch, now + 30) is False  # no client: waits
        assert scan_files(book, runner, said.append, watch, now + 30 + wf.LATE_S + 1) is False
        assert any("skipped" in line for line in said)

    asyncio.run(go())
    assert s.texts == []


def test_a_folder_picked_after_the_watcher_started_counts(tmp_path):
    from opensky.files import FileDesk
    from opensky.workflows import run_triggers

    inbox = tmp_path / "inbox"
    inbox.mkdir()
    path = tmp_path / "files.json"
    book = WorkflowBook(Store(":memory:"))
    book.save(dict(name="Import", steps=["Open {file}"], trigger=dict(kind="file", folder=str(inbox))))
    s = FakeSession()
    desk = FileDesk(path)  # the watcher's own copy, with no folder yet

    async def go():
        runner = WorkflowRunner(book, lambda: s)
        task = asyncio.create_task(run_triggers(book, runner, lambda _: None, desk, every_s=0.05))
        try:
            await asyncio.sleep(0.1)
            FileDesk(path).allow(inbox)  # `opensky files allow` while the brain runs
            (inbox / "a.pdf").write_text("x")
            for _ in range(400):
                if book.runs():
                    break
                await asyncio.sleep(0.05)
            assert book.runs(), "the file trigger never saw the folder picked later"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await runner.job

    asyncio.run(go())
    assert s.texts == ["Open a.pdf"]

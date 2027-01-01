"""Files without clicking (files.py): folders picked, moves, renames, undo."""

import pytest

from opensky.files import FileDesk, FileError


@pytest.fixture
def desk(tmp_path):
    return FileDesk(tmp_path / "files.json")


@pytest.fixture
def docs(tmp_path, desk):
    folder = tmp_path / "docs"
    folder.mkdir()
    desk.allow(folder)
    return folder


def test_list_shows_folders_first_then_files(desk, docs):
    (docs / "b.txt").write_text("hello", encoding="utf-8")
    (docs / "sub").mkdir()
    (docs / "a.txt").write_text("hi", encoding="utf-8")
    assert desk.list(docs) == [
        {"name": "sub", "kind": "folder", "size": 0},
        {"name": "a.txt", "kind": "file", "size": 2},
        {"name": "b.txt", "kind": "file", "size": 5},
    ]
    assert [e["name"] for e in desk.list(docs, "sub")] == []


def test_a_folder_has_to_be_picked_first(tmp_path, desk):
    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / "x.txt").write_text("x", encoding="utf-8")
    with pytest.raises(FileError, match="not one of the folders"):
        desk.list(other)
    with pytest.raises(FileError, match="not a folder"):
        desk.allow(tmp_path / "missing")


def test_move_and_undo_bring_it_back(desk, docs):
    (docs / "a.txt").write_text("a", encoding="utf-8")
    (docs / "sub").mkdir()
    assert desk.move(docs, "a.txt", "sub/a.txt") == {"from": "a.txt", "to": "sub/a.txt"}
    assert (docs / "sub" / "a.txt").exists()
    assert not (docs / "a.txt").exists()
    assert desk.pending() == 1
    assert desk.undo()["back"].endswith("a.txt")
    assert (docs / "a.txt").read_text(encoding="utf-8") == "a"
    assert not (docs / "sub" / "a.txt").exists()
    assert desk.pending() == 0


def test_rename_and_undo_bring_it_back(desk, docs):
    (docs / "a.txt").write_text("a", encoding="utf-8")
    assert desk.rename(docs, "a.txt", "b.txt") == {"from": "a.txt", "to": "b.txt"}
    assert (docs / "b.txt").exists()
    desk.undo()
    assert (docs / "a.txt").exists()


def test_a_path_cannot_leave_the_picked_folder(tmp_path, desk, docs):
    (docs / "a.txt").write_text("a", encoding="utf-8")
    with pytest.raises(FileError, match="outside"):
        desk.list(docs, "..")
    with pytest.raises(FileError, match="absolute"):
        desk.move(docs, str(docs / "a.txt"), "b.txt")
    with pytest.raises(FileError, match="absolute"):
        desk.list(docs, str(docs))
    with pytest.raises(FileError, match="nothing at"):
        desk.move(docs, "missing.txt", "b.txt")


def test_an_existing_target_and_a_bad_name_are_refused(desk, docs):
    (docs / "a.txt").write_text("a", encoding="utf-8")
    (docs / "b.txt").write_text("b", encoding="utf-8")
    with pytest.raises(FileError, match="already exists"):
        desk.move(docs, "a.txt", "b.txt")
    with pytest.raises(FileError, match="already exists"):
        desk.rename(docs, "a.txt", "b.txt")
    with pytest.raises(FileError, match="not a file name"):
        desk.rename(docs, "a.txt", "x/y.txt")
    with pytest.raises(FileError, match="not a file name"):
        desk.rename(docs, "a.txt", "..")
    assert (docs / "a.txt").exists()


def test_nothing_to_undo_is_said_plainly(desk, docs):
    with pytest.raises(FileError, match="nothing to undo"):
        desk.undo()


def test_undo_refuses_when_the_item_is_no_longer_there(desk, docs):
    (docs / "a.txt").write_text("a", encoding="utf-8")
    desk.rename(docs, "a.txt", "b.txt")
    (docs / "b.txt").unlink()
    with pytest.raises(FileError, match="no longer"):
        desk.undo()
    assert desk.pending() == 1


def test_the_picked_folders_are_remembered(tmp_path, desk, docs):
    again = FileDesk(tmp_path / "files.json")
    assert [str(p) for p in again.folders()] == [str(docs.resolve())]
    assert again.forget(docs) is True
    assert again.forget(docs) is False
    assert FileDesk(tmp_path / "files.json").folders() == []


def test_a_folder_picked_elsewhere_is_seen_after_a_reload(tmp_path, desk, docs):
    # The brain holds its own FileDesk while `opensky files allow` writes the file.
    brain = FileDesk(tmp_path / "files.json")
    later = tmp_path / "later"
    later.mkdir()
    desk.allow(later)
    assert [str(p) for p in brain.folders()] == [str(docs.resolve())]
    brain.reload()
    assert [str(p) for p in brain.folders()] == [str(docs.resolve()), str(later.resolve())]


def live_agent(tmp_path, *, approve=True):
    """A LiveAgent with only the pieces the files tool needs."""
    import asyncio
    from types import SimpleNamespace

    from opensky.live.agent import LiveAgent

    asked = []

    async def ask(summary, reason, app="", picture=None):
        asked.append(summary)
        return approve

    agent = object.__new__(LiveAgent)
    agent.s = SimpleNamespace(
        cfg=SimpleNamespace(data_dir=str(tmp_path)),
        desk=SimpleNamespace(ask=ask),
        _store=None,
        id="s_test",
    )
    return agent, asked, asyncio.run


def test_the_live_files_tool_lists_and_asks_before_a_change(tmp_path, docs):
    (docs / "a.txt").write_text("a", encoding="utf-8")
    agent, asked, run = live_agent(tmp_path)
    out = run(agent.tool_files(op="list", folder=str(docs)))
    assert out == {"ok": True, "entries": [{"name": "a.txt", "kind": "file", "size": 1}]}
    assert asked == []
    out = run(agent.tool_files(op="move", folder=str(docs), path="a.txt", to="sub/a.txt"))
    assert out == {"ok": True, "from": "a.txt", "to": "sub/a.txt"}
    assert len(asked) == 1 and "files move a.txt" in asked[0]
    assert (docs / "sub" / "a.txt").exists()
    assert run(agent.tool_files(op="undo"))["ok"] is True
    assert (docs / "a.txt").exists()


def test_the_live_files_tool_leaves_everything_alone_without_approval(tmp_path, docs):
    (docs / "a.txt").write_text("a", encoding="utf-8")
    agent, asked, run = live_agent(tmp_path, approve=False)
    out = run(agent.tool_files(op="rename", folder=str(docs), path="a.txt", to="b.txt"))
    assert out == {"ok": False, "error": "the user did not approve"}
    assert len(asked) == 1
    assert (docs / "a.txt").exists() and not (docs / "b.txt").exists()

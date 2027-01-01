"""Files without clicking: list, move and rename inside folders a person picked, with undo.

The folders live in `files.json` in the data directory (mode 600). Only paths
inside one of them are touched; `..`, absolute paths and symlinks that lead out
are refused. Every move or rename is written to the same file before the
answer, so `undo` can bring the newest one back. Nothing is ever deleted.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

FILE_NAME = "files.json"
MAX_LIST = 200
_BAD_NAME = set('/\\:*?"<>|')


class FileError(RuntimeError):
    """A file request OpenSky will not do."""


def _key(path: Path) -> str:
    """How two paths are compared on this system (case does not matter on Windows)."""
    return os.path.normcase(str(path))


class FileDesk:
    """The folders a person allowed, and the moves still to undo."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._data = self._load()

    # ---------------------------------------------------------------- storage
    def _load(self) -> dict[str, Any]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {"folders": [], "undo": []}
        except OSError as exc:
            raise FileError(f"cannot read {self.path}: {exc}") from exc
        try:
            data = json.loads(raw)
        except ValueError:
            return {"folders": [], "undo": []}
        if not isinstance(data, dict):
            return {"folders": [], "undo": []}
        return {
            "folders": [str(f) for f in data.get("folders", []) if isinstance(f, str)],
            "undo": [u for u in data.get("undo", []) if isinstance(u, dict) and "src" in u and "dst" in u],
        }

    def _save(self) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---------------------------------------------------------------- folders
    def folders(self) -> list[Path]:
        """Every folder a person picked for OpenSky."""
        return [Path(f) for f in self._data["folders"]]

    def reload(self) -> None:
        """Read the file again. The brain and the CLI each hold their own
        FileDesk, so a folder picked in the CLI arrives here without a restart."""
        self._data = self._load()

    def allow(self, folder: str | Path) -> Path:
        """Remember one folder. It must exist and be a folder."""
        p = Path(folder).expanduser()
        if not p.is_dir():
            raise FileError(f"not a folder: {folder}")
        p = p.resolve()
        if _key(p) not in {_key(Path(f)) for f in self._data["folders"]}:
            self._data["folders"].append(str(p))
            self._save()
        return p

    def forget(self, folder: str | Path) -> bool:
        p = Path(folder).expanduser().resolve()
        keep = [f for f in self._data["folders"] if _key(Path(f)) != _key(p)]
        if len(keep) == len(self._data["folders"]):
            return False
        self._data["folders"] = keep
        self._save()
        return True

    def _root(self, folder: str | Path) -> Path:
        p = Path(folder).expanduser().resolve()
        for f in self._data["folders"]:
            if _key(Path(f)) == _key(p):
                return p
        raise FileError(f"{folder} is not one of the folders you picked for OpenSky")

    @staticmethod
    def _inside(root: Path, rel: str | Path) -> Path:
        """`rel` under `root`, refusing anything that would leave it."""
        rel = str(rel or "").replace("\\", "/").strip()
        if rel.startswith("/") or Path(rel).drive:
            raise FileError("give a path inside the folder, not an absolute one")
        target = (root / rel).resolve()
        if target != root and _key(root) not in {_key(x) for x in target.parents}:
            raise FileError("that path leads outside the folder")
        return target

    @staticmethod
    def _shown(root: Path, target: Path) -> str:
        try:
            return target.relative_to(root).as_posix()
        except ValueError:
            return str(target)

    # ------------------------------------------------------------- operations
    def list(self, folder: str | Path, rel: str | Path = "") -> list[dict[str, Any]]:
        """What is in one folder: names, kind, size; folders first."""
        root = self._root(folder)
        here = self._inside(root, rel)
        if not here.is_dir():
            raise FileError(f"{self._shown(root, here) or 'the folder'} is not a folder")
        entries = []
        for p in sorted(here.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            try:
                size = p.stat().st_size if p.is_file() else 0
            except OSError:
                size = 0
            entries.append({"name": p.name, "kind": "folder" if p.is_dir() else "file", "size": size})
            if len(entries) >= MAX_LIST:
                break
        return entries

    def _record(self, src: Path, dst: Path) -> None:
        self._data["undo"].append({"t": time.time(), "src": str(src), "dst": str(dst)})
        self._save()

    def move(self, folder: str | Path, src: str | Path, to: str | Path) -> dict[str, str]:
        """Move one file or folder inside the folder; an existing target is left alone."""
        root = self._root(folder)
        a, b = self._inside(root, src), self._inside(root, to)
        if _key(a) == _key(b):
            raise FileError("that is the same place")
        if not a.exists():
            raise FileError(f"there is nothing at {self._shown(root, a) or 'the folder'}")
        if b.exists():
            raise FileError(f"{self._shown(root, b)} already exists")
        b.parent.mkdir(parents=True, exist_ok=True)
        os.rename(a, b)
        self._record(a, b)
        return {"from": self._shown(root, a), "to": self._shown(root, b)}

    def rename(self, folder: str | Path, rel: str | Path, name: str) -> dict[str, str]:
        """Give one file or folder in the folder a new name in the same place."""
        name = (name or "").strip()
        if not name or name in {".", ".."} or any(c in _BAD_NAME for c in name):
            raise FileError("that is not a file name")
        root = self._root(folder)
        a = self._inside(root, rel)
        if not a.exists():
            raise FileError(f"there is nothing at {self._shown(root, a) or 'the folder'}")
        if _key(a) == _key(root):
            raise FileError("the picked folder itself cannot be renamed")
        b = a.with_name(name)
        if b.exists():
            raise FileError(f"{name} already exists here")
        os.rename(a, b)
        self._record(a, b)
        return {"from": self._shown(root, a), "to": self._shown(root, b)}

    def pending(self) -> int:
        """How many moves can still be undone."""
        return len(self._data["undo"])

    def undo(self) -> dict[str, str]:
        """Put the newest move or rename back where it was."""
        while self._data["undo"]:
            row = self._data["undo"][-1]
            a, b = Path(row["src"]), Path(row["dst"])
            if b.exists() and not a.exists():
                a.parent.mkdir(parents=True, exist_ok=True)
                os.rename(b, a)
                self._data["undo"].pop()
                self._save()
                return {"back": str(a), "from": str(b)}
            if _key(a) == _key(b):
                self._data["undo"].pop()
                self._save()
                continue
            raise FileError(f"nothing to undo: {b} is no longer where OpenSky put it")
        raise FileError("nothing to undo")

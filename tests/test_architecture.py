"""The dependency direction the architecture relies on (docs/adr/0001, 0002).

Clients capture and act, the brain plans and decides, the gate is code. Those
statements are only true while the imports stay pointing one way: an inner
module that imports the server, the Control Center or the CLI is the start of
the next tangle. This test reads the source, so a bad import fails CI.
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "opensky"

# Policy, planning and the outside adapters: they must not know how a client
# is spoken to, how a page is served, or what a command-line flag is.
INNER = ("brain", "safety", "decide", "providers", "audio", "capture", "act")
# The delivery side: only these may know about each other and the transports.
DELIVERY = ("server", "center", "cli", "mcp")


def _package_of(path: Path) -> str:
    rel = path.relative_to(SRC).parts
    return rel[0] if len(rel) > 1 else ""


def _imported_packages(path: Path) -> set[str]:
    """The opensky top-level packages a file imports, absolute or relative."""
    rel = path.relative_to(SRC).parts
    package = list(rel[:-1])  # the package this file lives in
    out: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                base = package[: len(package) - (node.level - 1)] if node.level > 1 else package
                if node.module:
                    base = base + node.module.split(".")
                if base:
                    out.add(base[0])
            elif node.module and node.module.startswith("opensky."):
                out.add(node.module.split(".")[1])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("opensky."):
                    out.add(alias.name.split(".")[1])
    return out


def _offenders(package: str, forbidden: tuple[str, ...]) -> list[str]:
    return [
        f"{path.relative_to(SRC).as_posix()}: {name}"
        for path in sorted((SRC / package).rglob("*.py"))
        if "__pycache__" not in path.parts
        for name in sorted(_imported_packages(path) & set(forbidden))
    ]


@pytest.mark.parametrize("package", INNER)
def test_inner_modules_do_not_import_the_delivery_side(package):
    assert _offenders(package, DELIVERY) == []


def test_the_gate_does_not_depend_on_a_model_adapter_or_the_planner():
    assert _offenders("safety", ("providers", "brain")) == []


def test_model_adapters_do_not_import_the_command_parser():
    """An adapter only reads a vendor's replies. The limits and `quote` it
    needs are in `limits.py`, so it never has to touch the parser."""
    assert _offenders("providers", ("commands",)) == []


def test_the_control_center_does_not_import_the_command_line():
    """The page asks `vendors.key_vendor` directly; importing `cli` for a
    private helper would drag every argparse flag into the server."""
    assert _offenders("center", ("cli",)) == []


def test_the_import_graph_helper_reads_relative_imports():
    """Guard the guard: a relative `from ..server import` must be seen."""
    path = SRC / "brain" / "loop.py"
    seen = _imported_packages(path)
    assert "types" in seen or "act" in seen or "providers" in seen
    assert _package_of(path) == "brain"

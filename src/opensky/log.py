"""One line of diagnostics on stderr: the app keeps the brain's stderr as brain.log."""

import sys


def log(line: str) -> None:
    print(line, file=sys.stderr, flush=True)

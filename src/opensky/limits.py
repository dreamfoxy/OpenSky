"""Small numbers and text helpers shared by the command model, the gate and
the model adapters.

They live here so an adapter or the gate can use a limit or `quote` without
importing the parser (`commands.py`). `commands.py` re-exports every name
here, so existing `from opensky.commands import quote` callers keep working.
"""

import re

MAX_WAIT_MS = 10_000
MAX_TYPE_CHARS = 2_000
PIXELS, NORM1000 = "pixels", "norm1000"


def quote(text: str) -> str:
    """Double-quoted, with the escapes `_unquote` (and the Swift parser) read."""
    s = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return f'"{s}"'


def model_space(model: str) -> str:
    """Convention by model id, for adapters that serve many vendors' models."""
    model = model.lower()
    # Qwen3-VL uses relative coordinates. Qwen2.5-VL uses pixels.
    name = model.rsplit("/", 1)[-1]
    if re.match(r"qwen3-vl(?:$|[:-])", name):
        return NORM1000
    return NORM1000 if "gemini" in model else PIXELS

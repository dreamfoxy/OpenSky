"""The wake phrase that starts listening, on this machine only.

Always-on listening is a privacy decision first. The phrase is heard by the
same local Whisper the dictation uses; audio and text never go anywhere else,
and nothing but the fixed status events reaches the page. A phrase said alone
opens the command that follows; a phrase with words after it is the command.
"""

from __future__ import annotations

# What a transcript may hold when the phrase was said. Whisper writes the name
# in English most of the time and in Chinese sometimes.
WAKE_WORDS = ("opensky", "open sky", "欧朋sky", "欧朋斯开", "小欧")


def hear(text: str, words: tuple[str, ...] = WAKE_WORDS) -> str | None:
    """The words after the wake phrase, or None when the phrase was not said."""
    flat = " ".join((text or "").split())
    low = flat.lower()
    for word in words:
        at = low.find(word)
        if at >= 0:
            return flat[at + len(word) :].strip(" ,.!?:;，。！？：；")
    return None

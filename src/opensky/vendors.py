"""Which vendor's key a provider spec needs.

Shared by the CLI (which checks keys before a task) and the Control Center
(which shows which provider needs a key) so the page does not have to import
the command line.
"""

from .config import split_spec

NO_KEY_VENDORS = {
    "local",
    "heuristic",
    "none",
    "fake",
    "nemotron",
    "ollama",
    "lmstudio",
    "vllm",
    "openai-compatible",
    "whisper-local",
    "chatgpt",
    "codex",
    "parakeet",
    "canary",
    "whisper",
}

ALIASES = {
    "openai-decisions": "openai",
    "decisions": "openai",
    "jev": "typesafe",
    "claude": "anthropic",
    "google": "gemini",
    "gemini-live": "gemini",
    "gemini-computer-use": "gemini",
    "openai-responses": "openai",
    "openai-realtime": "openai",
    "realtime": "openai",
    "qwen": "dashscope",
    "qwen-omni": "dashscope",
}


def key_vendor(spec: str) -> str | None:
    """The vendor whose key a spec needs (None = no key needed)."""
    vendor, rest = split_spec(spec)
    if vendor in NO_KEY_VENDORS:
        return None
    if vendor == "structured":
        return key_vendor(rest)
    if vendor in {"jev", "typesafe"} and rest.startswith("openrouter:"):
        return "openrouter"
    return ALIASES.get(vendor, vendor)

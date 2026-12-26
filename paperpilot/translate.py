"""Translate short text with Sarvam Mayura."""

from typing import Any

MODEL = "mayura:v1"
MAX_CHARACTERS = 1000
LANGUAGES = {"en-IN": "English", "ta-IN": "Tamil", "hi-IN": "Hindi"}


def _chunks(text: str) -> list[str]:
    """Split on line ends, then sentences, so that no part is over the limit."""
    parts, current = [], ""
    for line in text.splitlines(keepends=True):
        while len(current) + len(line) > MAX_CHARACTERS:
            if current:
                parts.append(current)
                current = ""
                continue
            cut = line.rfind(". ", 0, MAX_CHARACTERS) + 1 or MAX_CHARACTERS
            parts.append(line[:cut])
            line = line[cut:]
        current += line
    return parts + [current] if current else parts


def translate(client: Any, text: str, target: str) -> str:
    if target not in LANGUAGES:
        raise ValueError(f"Unsupported language: {target}")
    return "\n".join(
        client.text.translate(input=part.strip(), source_language_code="auto",
                              target_language_code=target, model=MODEL).translated_text
        for part in _chunks(text) if part.strip())

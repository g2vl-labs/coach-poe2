"""Every text the player reads and every prompt sent to the assistant, in the language in use.

``strings.NAME`` looks the text up when it is used, so the language can change while running.
For the same reason, no text may be kept in a constant or in a default argument.
"""

from __future__ import annotations

from typing import Any

from . import en, es

DEFAULT_LANGUAGE = "en"
_TEXTS = {"en": en, "es": es}
LANGUAGES = tuple(_TEXTS)
_language = DEFAULT_LANGUAGE


def use(language: str) -> None:
    """Change the language. One that does not exist means the default one."""
    global _language
    _language = language if language in _TEXTS else DEFAULT_LANGUAGE


def language() -> str:
    return _language


def __getattr__(name: str) -> Any:
    if name.isupper():
        return getattr(_TEXTS[_language], name)
    raise AttributeError(name)

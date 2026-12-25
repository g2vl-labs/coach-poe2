"""Which assistant answers, according to the ``assistant`` setting."""

from __future__ import annotations

import enum
from collections.abc import Sequence

from .. import strings
from .base import Answer, Assistant
from .claude import Claude
from .codex import Codex

__all__ = ["Answer", "Assistant", "Claude", "Codex", "Selector", "Status", "create_assistants"]


class Status(enum.Enum):
    READY = "ready"
    OFF = "off"
    MISSING = "missing"


def _model_for(name: str, choice: str, model: str) -> str:
    """The model belongs to the chosen assistant; with "auto" it applies to Claude."""
    owner = choice if choice in ("claude", "codex") else "claude"
    return model if name.lower() == owner else ""


def create_assistants(choice: str, model: str, web: bool = True) -> list[Assistant]:
    """Every supported assistant, in the order "auto" tries them."""
    return [kind(_model_for(kind.name, choice, model), web) for kind in (Claude, Codex)]


class Selector:
    def __init__(self, choice: str, assistants: Sequence[Assistant]) -> None:
        self.choice = choice.strip().lower()
        self._assistants = list(assistants)
        self._working: Assistant | None = None  # the last one that answered during this run

    def use(self, choice: str, model: str, web: bool = True) -> None:
        """Apply the settings as they are now; it can change which assistant answers while running."""
        self.choice = choice.strip().lower()
        for assistant in self._assistants:
            assistant.model = _model_for(assistant.name, self.choice, model)
            assistant.web = web

    def candidates(self) -> list[Assistant]:
        if self.choice == "off":
            return []
        # "auto" takes any; a choice takes only that one, and an unknown word takes none
        found = [a for a in self._assistants if self.choice in ("auto", a.name.lower()) and a.is_installed()]
        if self._working in found:
            found.remove(self._working)
            found.insert(0, self._working)
        return found

    @property
    def searches(self) -> bool:
        """Whether the one that would answer now can look things up."""
        candidates = self.candidates()
        return bool(candidates) and candidates[0].searches

    @property
    def status(self) -> Status:
        if self.choice == "off":
            return Status.OFF
        return Status.READY if self.candidates() else Status.MISSING

    def ask(self, prompt: str) -> tuple[Answer, str]:
        """The answer and the name of who gave it. Moves on to the next one only on sign-in problems."""
        candidates = self.candidates()
        if not candidates:
            message = strings.ASSISTANT_OFF if self.choice == "off" else strings.ASSISTANT_MISSING
            return Answer(False, message), ""
        for assistant in candidates:
            answer = assistant.ask(prompt)
            if answer.ok:
                self._working = assistant
            if not answer.auth_error:
                break
        return answer, assistant.name

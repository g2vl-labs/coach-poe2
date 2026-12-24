"""What is sent to the assistant, and how often it may be called without being asked."""

from __future__ import annotations

import time
from collections.abc import Sequence

from . import strings
from .engine import Verdict
from .passives import PassiveOption
from .settings import SettingsStore

AUTO_EVERY_S, AUTO_PER_DAY = 300, 20  # automatic calls: minimum gap and daily limit
_MAX_ITEM, _MAX_QUESTION = 3000, 600


class AutoLimit:
    """Calls nobody asked for spend the player's subscription, so they are rationed."""

    def __init__(self, store: SettingsStore) -> None:
        self.store = store
        self._last = 0.0

    def spend(self) -> bool:
        """Count one automatic call, if the gap and the daily limit allow it."""
        today = time.strftime("%Y-%m-%d")
        settings = self.store.load()
        used = settings.auto_count if settings.auto_day == today else 0
        if time.time() - self._last < AUTO_EVERY_S or used >= AUTO_PER_DAY:
            return False
        self._last = time.time()
        self.store.update(auto_day=today, auto_count=used + 1)
        return True


def why_request(item: str, verdicts: Sequence[Verdict]) -> str:
    lines = "\n".join(
        strings.ASK_WHY_LINE.format(phrase=v.rating.phrase, slot=v.slot, detail="; ".join(v.detail)) for v in verdicts
    )
    return strings.ASK_WHY.format(item=item[:_MAX_ITEM], verdicts=lines)


def question_request(question: str, last_item: str | None) -> str:
    item = strings.ASK_LAST_ITEM.format(item=last_item[:_MAX_ITEM]) if last_item else ""
    return strings.ASK_QUESTION.format(question=question[:_MAX_QUESTION], item=item)


def build_prompt(
    request: str,
    *,
    character: str,
    level: int,
    points: int,
    notes: str | None,
    passives: Sequence[PassiveOption],
    zone: str,
    zone_level: str,
    events: Sequence[str],
) -> str:
    """The request together with everything known about the character and the session."""
    nearby = "; ".join(
        strings.CONTEXT_PASSIVE.format(name=o.name, points=o.points, damage=o.damage, defence=o.defence)
        for o in passives[:5]
    )
    return strings.CONTEXT.format(
        character=character,
        level=level,
        points=points,
        notes=strings.CONTEXT_NO_NOTES if notes is None else notes,
        passives=nearby or strings.CONTEXT_NO_PASSIVES,
        zone=zone or "?",
        zone_level=zone_level or "?",
        events="; ".join(events[-8:]) or strings.CONTEXT_NO_EVENTS,
        request=request,
    )

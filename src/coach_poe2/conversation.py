"""What is sent to the assistant, and how often it may be called without being asked."""

from __future__ import annotations

import re
import time
from collections.abc import Sequence

from . import passives, strings
from .engine import Verdict
from .passives import Node, PassiveOption
from .settings import SettingsStore

AUTO_EVERY_S, AUTO_PER_DAY = 300, 20  # automatic calls: minimum gap and daily limit
ANSWER_LIMIT = 900  # what fits on the card
_MAX_ITEM, _MAX_QUESTION = 3000, 600
_MAX_NOTES, _MAX_TAKEN, _MAX_NEARBY, _NEARBY = 4000, 4500, 3500, 6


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


def is_off_topic(answer: str) -> bool:
    """The assistant answered nothing but the word that means the question was not about the game."""
    word = answer.strip(" \t\r\n.,;:!?¡¿\"'`*()[]<>#")
    return re.sub(r"[\s\-]+", "_", word).upper() == "OFF_TOPIC"


def plain(text: str) -> str:
    """Without the markdown an answer sometimes carries: the card shows it as it is."""
    text = re.sub(r"\*\*|__|`", "", text)
    return re.sub(r"(?m)^#{1,6} +", "", text)


def clip(text: str, limit: int = ANSWER_LIMIT) -> str:
    """Cut a long answer between words."""
    if len(text) <= limit:
        return text
    head = text[: limit + 1]
    cut = max(head.rfind(" "), head.rfind("\n"))
    return text[: cut if cut > 0 else limit].rstrip() + "…"


def _bounded(lines: Sequence[str], limit: int) -> str:
    """As many whole lines as fit."""
    kept: list[str] = []
    for line in lines:
        if sum(len(k) + 1 for k in kept) + len(line) > limit:
            break
        kept.append(line)
    return "\n".join(kept)


def _taken_line(node: Node) -> str:
    kind = strings.CONTEXT_ASCENDANCY if node.ascendancy else strings.CONTEXT_KEYSTONE if node.keystone else ""
    return strings.CONTEXT_TAKEN.format(name=node.name, kind=kind, text="; ".join(node.stats))


def _nearby_line(option: PassiveOption) -> str:
    path = " → ".join(strings.CONTEXT_STEP.format(name=s.name, text="; ".join(s.stats)) for s in option.path)
    changes = "; ".join(passives.changes_text(option)) or strings.PASSIVES_NO_CHANGES
    line = strings.CONTEXT_PASSIVE.format(name=option.name, points=option.points, path=path, changes=changes)
    if option.conditions:
        line += strings.CONTEXT_CONDITION.format(conditions="; ".join(option.conditions))
    if option.confusable:
        line += " " + strings.PASSIVES_CONFUSABLE.format(names=", ".join(option.confusable))
    return line


def build_prompt(
    request: str,
    *,
    character: str,
    build_level: int,
    level: int,
    points: int,
    league: str,
    taken: Sequence[Node],
    nearby: Sequence[PassiveOption],
    notes: str | None,
    zone: str,
    zone_level: str,
    events: Sequence[str],
) -> str:
    """The request together with everything known about the character and the session."""
    best = list(passives.picks(nearby).values())  # the ones the card shows go first
    ordered = best[:1] + [o for o in best[1:] if o != best[0]] + [o for o in nearby if o not in best]
    return strings.CONTEXT.format(
        character=character,
        build_level=build_level,
        level=level,
        points=points,
        stale=strings.CONTEXT_STALE if level > build_level else "",
        league=league,
        taken=_bounded([_taken_line(node) for node in taken], _MAX_TAKEN) or strings.CONTEXT_NO_TAKEN,
        passives=_bounded([_nearby_line(o) for o in ordered[:_NEARBY]], _MAX_NEARBY) or strings.CONTEXT_NO_PASSIVES,
        notes=strings.CONTEXT_NO_NOTES if notes is None else notes[:_MAX_NOTES],
        zone=zone or "?",
        zone_level=zone_level or "?",
        events="; ".join(events[-8:]) or strings.CONTEXT_NO_EVENTS,
        request=request,
    )

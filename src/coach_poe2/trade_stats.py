"""Official trade filter ids, read from the list Path of Building 2 ships with.

Adapted from backend/app/tools/trade.py of Path of Assistant v1.8.8
(MIT License, Copyright (c) 2026 Arif Taha Bülbül): see _vendor/path_of_assistant/LICENSE and NOTICE.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

# Preference when the same wording exists as several kinds of mod
_TYPES = (
    "explicit", "implicit", "pseudo", "fractured", "crafted",
    "enchant", "augment", "desecrated", "sanctum", "skill",
)  # fmt: skip
_STRING = r'"((?:[^"\\]|\\.)*)"'
_FIELD_RE = re.compile(r'\["(id|text|type)"\]\s*=\s*' + _STRING)
_NUMBER_RE = re.compile(r"[+-]?\(?\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\)?")
_RANGE = r"\(\s*([+-]?\d+(?:\.\d+)?)\s*[-–—]\s*[+-]?\d+(?:\.\d+)?\s*\)"
_ROLLED_RANGE_RE = re.compile(r"(?<=\d)" + _RANGE)
_BARE_RANGE_RE = re.compile(_RANGE)
# A "(Local)" stat naming a defence belongs to armour pieces; the others belong to weapons
_ARMOUR_LOCAL_RE = re.compile(r"\b(armour|evasion|energy shield|block|ward)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Stat:
    id: str
    text: str
    type: str


@dataclass(frozen=True)
class Match:
    ids: tuple[str, ...]  # the trade site lists a few mods twice; either id is that mod
    text: str
    type: str


def parse_lua(source: str) -> list[Stat]:
    """Every ``{id, text, type}`` entry of ``TradeSiteStats.lua``."""
    stats: list[Stat] = []
    entry: dict[str, str] = {}
    for key, value in _FIELD_RE.findall(source):
        if key == "id":
            entry = {}
        entry[key] = value.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
        if len(entry) == 3:
            stats.append(Stat(entry["id"], entry["text"], entry["type"]))
            entry = {}
    return stats


def _normalize(text: str) -> str:
    """'+85 to maximum Life' and '# to maximum Life' become the same template."""
    plain = _BARE_RANGE_RE.sub(r"\1", _ROLLED_RANGE_RE.sub("", text)).strip().lower()
    plain = _NUMBER_RE.sub("#", plain).replace("+#", "#").replace("-#", "#").replace("+", "")
    return " ".join(plain.split()).strip(" .")


def _wording(normalized: str) -> str:
    """The words without number placement or plurals; '%' still tells flat and percent apart."""
    words = normalized.replace("#", " ").replace("%", " ").split()
    folded = (w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words)
    return f"{' '.join(folded)} {normalized.count('%')}"


class TradeStats:
    def __init__(self, stats: Iterable[Stat]) -> None:
        self._stats = list(stats)
        self._by_template: dict[str, list[Stat]] = {}
        self._by_wording: dict[str, list[Stat]] = {}
        for stat in self._stats:
            template = _normalize(stat.text)
            self._by_template.setdefault(template, []).append(stat)
            self._by_wording.setdefault(_wording(template), []).append(stat)

    def __len__(self) -> int:
        return len(self._stats)

    @classmethod
    def from_pob(cls, install: Path) -> TradeStats | None:
        try:
            stats = parse_lua((install / "Data" / "TradeSiteStats.lua").read_text(encoding="utf-8"))
        except OSError:
            return None
        return cls(stats) if stats else None

    def find(self, text: str, stat_type: str | None = None, item_kind: str = "") -> Match | None:
        """The filter for a mod line, or None: a mod is never guessed.

        ``item_kind`` ('weapon' / 'armour') picks the "(Local)" version of a stat where the
        mod on that kind of item changes the item itself.
        """
        template = _normalize(text)
        found = self._by_template.get(template) or self._by_wording.get(_wording(template)) or []
        if stat_type:
            found = [s for s in found if s.type == stat_type]
        if not found:
            return None
        best = min(found, key=lambda s: (_TYPES.index(s.type) if s.type in _TYPES else len(_TYPES), len(s.text)))
        match_text = best.text
        if item_kind and not match_text.endswith("(Local)"):
            owner = "armour" if _ARMOUR_LOCAL_RE.search(match_text) else "weapon"
            local = f"{match_text} (Local)"
            if owner == item_kind and any(s.text == local and s.type == best.type for s in self._stats):
                match_text = local
        ids = dict.fromkeys(s.id for s in self._stats if s.text == match_text and s.type == best.type)
        return Match(tuple(ids), match_text, best.type)

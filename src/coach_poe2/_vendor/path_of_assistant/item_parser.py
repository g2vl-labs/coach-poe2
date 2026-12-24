"""Total DPS of a weapon from its Ctrl+C text (English client)."""

from __future__ import annotations

import re

_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)")
_NUMBER_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)")
_DECIMAL_COMMA_RE = re.compile(r"(?<=\d),(?=\d{1,2}(?!\d))")
_THOUSANDS_COMMA_RE = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_ROLL_RANGE_RE = re.compile(r"(?<=\d)\(-?\d+(?:[.,]\d+)?--?\d+(?:[.,]\d+)?\)")
_ELEMENTAL = ("Fire Damage:", "Cold Damage:", "Lightning Damage:", "Elemental Damage:")


def _avg_ranges(text: str) -> float:
    return sum((float(low) + float(high)) / 2.0 for low, high in _RANGE_RE.findall(text))


def _first_float(text: str) -> float | None:
    match = _NUMBER_RE.search(_DECIMAL_COMMA_RE.sub(".", _THOUSANDS_COMMA_RE.sub("", text)))
    return float(match.group(1)) if match else None


def total_dps(item_text: str) -> float | None:
    """Physical + elemental + chaos DPS, or None when the item is not a weapon."""
    physical = elemental = chaos = 0.0
    attacks: float | None = None
    for raw in item_text.replace("\r\n", "\n").split("\n"):
        line = _ROLL_RANGE_RE.sub("", raw).strip()
        if line.startswith("Physical Damage:"):
            physical = _avg_ranges(line)
        elif line.startswith(_ELEMENTAL):
            elemental += _avg_ranges(line)
        elif line.startswith("Chaos Damage:"):
            chaos += _avg_ranges(line)
        elif line.startswith("Attacks per Second:"):
            attacks = _first_float(line.split(":", 1)[1])
    if not attacks or not (physical > 0 or elemental > 0 or chaos > 0):
        return None
    return round(sum(round(part * attacks, 2) for part in (physical, elemental, chaos)), 2)

"""Reading the text the game puts on the clipboard (English client)."""

from __future__ import annotations

import re

from . import strings

WEAPON_CLASSES = (
    "Quarterstaves", "Talismans", "Bows", "Crossbows", "Spears", "Wands", "Sceptres", "Staves",
    "One Hand Maces", "Two Hand Maces", "Flails", "One Hand Swords", "Two Hand Swords",
    "One Hand Axes", "Two Hand Axes", "Daggers", "Claws", "Shields", "Bucklers", "Foci", "Quivers",
)  # fmt: skip
EQUIPMENT_CLASSES = WEAPON_CLASSES + (
    "Rings", "Amulets", "Belts", "Gloves", "Boots", "Helmets", "Body Armours",
)  # fmt: skip

_HEADER = "Item Class:"
_ROLL_RANGE_RE = re.compile(r"(?<=\d)\(-?[\d.]+(?:--?[\d.]+)?\)")
_UNSCALABLE_RE = re.compile(r" — Unscalable Value$")
_REQUIRED_LEVEL_RE = re.compile(r"Requires?(?:ments)?:.*?Level:? (\d+)", re.S)
_PRICED_RARITY_RE = re.compile(r"^Rarity: (Rare|Unique)\s*$", re.M)


def clean(text: str) -> str:
    """Turn the advanced copy (F2 / Ctrl+Alt+C) into the plain one: no ``{ ... }`` lines, no ``90(80-99)``."""
    if not text.startswith(_HEADER):
        return text
    lines = [line for line in text.replace("\r\n", "\n").split("\n") if not line.lstrip().startswith("{")]
    return "\n".join(_UNSCALABLE_RE.sub("", _ROLL_RANGE_RE.sub("", line)) for line in lines)


def item_class(text: str) -> str:
    return text.split("\n", 1)[0].split(":", 1)[-1].strip()


def _header_lines(text: str) -> tuple[str, str]:
    """The name line and the line after it (the base type on rares and uniques)."""
    lines = [line.strip() for line in text.split("\n")]
    start = next((i for i, line in enumerate(lines) if line.startswith("Rarity:")), 0)
    name = lines[start + 1] if start + 1 < len(lines) else ""
    base = lines[start + 2] if start + 2 < len(lines) else ""
    return name, "" if base.startswith("--------") else base


def item_name(text: str) -> str:
    return _header_lines(text)[0] or strings.DEFAULT_ITEM_NAME


def base_type(text: str) -> str:
    return _header_lines(text)[1]


def is_unique(text: str) -> bool:
    match = _PRICED_RARITY_RE.search(text)
    return bool(match and match[1] == "Unique")


def has_price(text: str) -> bool:
    """Only identified rares and uniques."""
    return bool(_PRICED_RARITY_RE.search(text)) and "Unidentified" not in text


def is_equipment(text: str) -> bool:
    return item_class(text) in EQUIPMENT_CLASSES


def is_relevant(text: str) -> bool:
    """Something the coach can compare or look up."""
    return text.startswith(_HEADER) and (is_equipment(text) or has_price(text))


def required_level(text: str) -> int:
    match = _REQUIRED_LEVEL_RE.search(text)
    return int(match[1]) if match else 0

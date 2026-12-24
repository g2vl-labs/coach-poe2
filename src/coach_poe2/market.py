"""The link to the official trade site for a copied item: cheapest first, instant buyout only.

No price is read and nothing is requested from anywhere: GGG does not allow using the trade
API. The page is opened by the player's browser.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from . import item_text, strings
from ._vendor.path_of_assistant.item_parser import total_dps
from .trade_stats import TradeStats

TRADE_URL = "https://www.pathofexile.com/trade2/search/poe2/"
MARGIN = 0.8  # ask for a bit less than the item has, so that similar ones show up

CATEGORIES = {
    "Amulets": "accessory.amulet",
    "Belts": "accessory.belt",
    "Rings": "accessory.ring",
    "Body Armours": "armour.chest",
    "Boots": "armour.boots",
    "Bucklers": "armour.buckler",
    "Foci": "armour.focus",
    "Gloves": "armour.gloves",
    "Helmets": "armour.helmet",
    "Quivers": "armour.quiver",
    "Shields": "armour.shield",
    "Charms": "flask.charm",
    "Life Flasks": "flask.life",
    "Mana Flasks": "flask.mana",
    "Jewels": "jewel",
    "Waystones": "map.waystone",
    "Bows": "weapon.bow",
    "Claws": "weapon.claw",
    "Crossbows": "weapon.crossbow",
    "Daggers": "weapon.dagger",
    "Flails": "weapon.flail",
    "One Hand Axes": "weapon.oneaxe",
    "One Hand Maces": "weapon.onemace",
    "One Hand Swords": "weapon.onesword",
    "Quarterstaves": "weapon.warstaff",
    "Sceptres": "weapon.sceptre",
    "Spears": "weapon.spear",
    "Staves": "weapon.staff",
    "Talismans": "weapon.talisman",
    "Two Hand Axes": "weapon.twoaxe",
    "Two Hand Maces": "weapon.twomace",
    "Two Hand Swords": "weapon.twosword",
    "Wands": "weapon.wand",
}

_ATTACK_WEAPON_RE = re.compile(r"Quarterstaves|Talismans|Bows|Spears|Crossbows|Maces|Swords|Axes|Flails|Daggers|Claws")
# Mods that barely move the price, or that the item's DPS / defences already include
_JUNK_RE = re.compile(
    r"Accuracy|Stun|Thorns|Light Radius|Attribute Requirements|per enemy killed|Mana Regeneration|"
    r"Life Regeneration|Bleed|Poison|Ignite|Freeze Threshold|increased (Armour|Evasion|Energy Shield)|"
    r"to (Armour|Evasion Rating|Evasion)$|Charm Slot|Unidentified|Corrupted|Mirrored|Socket",
    re.IGNORECASE,
)
_WEAPON_DAMAGE_RE = re.compile(r"Adds |\d+% increased (Physical Damage|Attack Speed)|\+[\d.]+% to Critical")
_ELEMENTAL_RESIST_RE = re.compile(
    r"\+(\d+)% to (?:all Elemental Resistances|(Fire|Cold|Lightning) (?:and (Fire|Cold|Lightning) )?Resistances?)"
)
_TOTAL_RESIST_TEXT = "+1% total Elemental Resistance"
_DEFENCES = (
    ("Evasion Rating", "ev", strings.MARKET_EVASION),
    ("Armour", "ar", strings.MARKET_ARMOUR),
    ("Energy Shield", "es", strings.MARKET_ENERGY_SHIELD),
)


class MarketError(ValueError):
    pass


@dataclass
class Search:
    url: str
    searched: list[str]  # what is being looked for, in words
    ignored: list[str] = field(default_factory=list)  # mods without a trade filter
    query: dict[str, Any] = field(default_factory=dict)


def _number(value: float) -> float | int:
    return int(value) if float(value).is_integer() else value


def _url(league: str, payload: dict[str, Any] | None = None) -> str:
    url = TRADE_URL + quote(league, safe="")
    if payload:
        url += "?q=" + quote(json.dumps(payload, separators=(",", ":")), safe="")
    return url


def _mod_lines(text: str) -> list[tuple[str, str | None]]:
    """(mod line without its suffix, "implicit" or None) for the mods that can matter to the price."""
    mods = []
    for raw in text.split("Item Level:", 1)[-1].split("\n")[1:]:
        line = raw.strip()
        kind = "implicit" if line.endswith("(implicit)") else None
        if re.search(r"\((rune|enchant|augment)\)$", line):
            continue
        line = re.sub(r"\s*\((implicit|fractured|desecrated|crafted)\)$", "", line)
        if line.startswith(("{", "-", "Note:", "~")) or _JUNK_RE.search(line):
            continue
        mods.append((line, kind))
    return mods


def _search(league: str, query: dict[str, Any], searched: list[str], ignored: list[str]) -> Search:
    payload = {"query": query, "sort": {"price": "asc"}}
    return Search(_url(league, payload), searched, ignored, payload)


def build_search(text: str, stats: TradeStats | None, league: str) -> Search:
    query: dict[str, Any] = {"status": {"option": "securable"}, "stats": []}

    def options(rarity: str, category: str = "") -> dict[str, Any]:
        chosen = {"category": {"option": category}} if category else {}
        return {"filters": {**chosen, "rarity": {"option": rarity}}, "disabled": False}

    if item_text.is_unique(text):
        name = item_text.item_name(text)
        query.update(name=name, type=item_text.base_type(text), filters={"type_filters": options("unique")})
        return _search(league, query, [name], [])

    category = CATEGORIES.get(item_text.item_class(text))
    if not category:
        raise MarketError(strings.MARKET_UNKNOWN_CLASS)
    attack_weapon = bool(_ATTACK_WEAPON_RE.search(item_text.item_class(text)))
    group = category.split(".")[0]
    item_kind = group if group in ("weapon", "armour") and category != "armour.quiver" else ""

    searched: list[str] = []
    equipment: dict[str, Any] = {}
    if attack_weapon and (dps := total_dps(text)):
        equipment["dps"] = {"min": round(dps * MARGIN)}
        searched.append(strings.MARKET_DPS.format(value=equipment["dps"]["min"]))
    for label, key, phrase in _DEFENCES:
        if match := re.search(rf"^{label}: (\d+)", text, re.M):
            equipment[key] = {"min": round(int(match[1]) * MARGIN)}
            searched.append(phrase.format(value=equipment[key]["min"]))

    wanted: list[tuple[str, str, str | None, float]] = []  # (mod text, words, kind, minimum)
    resistances = 0
    for line, kind in _mod_lines(text):
        numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", line)]
        if not numbers:
            continue
        if match := _ELEMENTAL_RESIST_RE.fullmatch(line):
            resistances += int(match[1]) * (3 if "all" in line else 2 if match[3] else 1)
            continue
        if attack_weapon and _WEAPON_DAMAGE_RE.match(line):
            continue
        value = sum(numbers[:2]) / 2 if line.startswith("Adds ") and len(numbers) > 1 else numbers[0]
        wanted.append((line, line, kind, round(value * MARGIN, 1)))
    if resistances:
        wanted.append((_TOTAL_RESIST_TEXT, strings.MARKET_RESISTANCES, "pseudo", round(resistances * MARGIN)))

    filters: dict[str, Any] = {"type_filters": options("rare", category)}
    if equipment:
        filters["equipment_filters"] = {"filters": equipment, "disabled": False}
    if wanted and stats is None:
        return Search(_url(league), [strings.MARKET_NO_STATS])

    single: list[dict[str, Any]] = []
    twins: list[dict[str, Any]] = []
    ignored: list[str] = []
    for line, words, kind, minimum in wanted:
        assert stats is not None
        found = stats.find(line, kind, item_kind)
        if not found:
            ignored.append(line)
            continue
        members = [{"id": i, "disabled": False, "value": {"min": _number(minimum)}} for i in found.ids]
        if len(members) == 1:
            single.append(members[0])
        else:
            twins.append({"type": "count", "value": {"min": 1}, "filters": members, "disabled": False})
        searched.append(strings.MARKET_MINIMUM.format(text=words, value=minimum))
    if not searched:
        raise MarketError(strings.MARKET_NOTHING)

    if single:
        main: dict[str, Any] = {"type": "and", "filters": single, "disabled": False}
        if len(single) >= 3:  # all mods but one is enough: otherwise there is hardly ever a similar item
            main.update(type="count", value={"min": len(single) - 1})
        query["stats"] = [main, *twins]
    else:
        query["stats"] = twins
    query["filters"] = filters
    return _search(league, query, searched, ignored)

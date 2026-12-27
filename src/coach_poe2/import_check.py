"""What Path of Building left out of a downloaded character, comparing GGG's answer with the build made of it."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass

from . import build_xml, strings

# The inventories Path of Building has a place for (ImportItem in its ImportTab.lua). The rest of what
# GGG may list as equipment never becomes an item there.
_INVENTORIES = frozenset({
    "Weapon", "Offhand", "Weapon2", "Offhand2", "Weapon3", "Offhand3", "Helm", "BodyArmour", "Gloves", "Boots",
    "Amulet", "Ring", "Ring2", "Ring3", "Belt", "Flask", "PassiveJewels", "IncursionArmLeft", "IncursionArmRight",
    "IncursionLegLeft", "IncursionLegRight", "AssassinCoin1", "AssassinCoin2",
})  # fmt: skip
_NOT_IMPORTED = frozenset({"dodge roll"})  # in no skill list of Path of Building
# GGG names these after the creature, Path of Building after a placeholder
_BY_PREFIX = ("spectre:", "companion:")
_SHOWN = 4


@dataclass(frozen=True)
class Check:
    unread: list[str]  # names, as the player knows them
    refused: bool  # too much is missing to put this build in place of the previous one


def _gear(character: dict) -> list[dict]:
    """The items of the answer that the build has to hold. They are told apart by the game's own id."""
    entries = [*(character.get("equipment") or []), *(character.get("jewels") or [])]
    return [entry for entry in entries if entry.get("inventoryId") in _INVENTORIES and entry.get("id")]


def _key(name: str) -> str:
    return name.strip().casefold().removesuffix(" support")


def check(character: dict, previous_xml: str, xml: str, aliases: Iterable[str] = ()) -> Check:
    """``aliases`` are other names Path of Building has for the gems that did come in.

    A skill the passive tree grants is in the build whatever happens, so skills are looked for by name:
    the group being there says nothing about the rest.
    """
    present = {_key(name) for name in aliases}
    present |= {_key(name) for group in build_xml.gem_groups(xml) for name, _ in group}

    def read(name: str) -> bool:
        key = _key(name)
        if key.startswith(_BY_PREFIX):
            kind = key[: key.index(":") + 1]
            return any(other.startswith(kind) for other in present)
        return key in present

    skills: list[str] = []
    supports: list[str] = []
    for entry in character.get("skills") or []:
        name = entry.get("typeLine") or ""
        sockets = entry.get("socketedItems") or []
        skills.append(name)
        skills += [gem.get("typeLine") or "" for gem in sockets if not gem.get("support")]
        if read(name):  # the supports of a skill that was left out go with it
            supports += [gem.get("typeLine") or "" for gem in sockets if gem.get("support")]
    skills = [name for name in skills if name and _key(name) not in _NOT_IMPORTED]

    gear = _gear(character)
    held = build_xml.used_item_ids(xml)
    lost_gear = [entry.get("name") or entry.get("typeLine") or "?" for entry in gear if entry["id"] not in held]
    lost_skills = [name for name in skills if not read(name)]
    main = _key(build_xml.main_skill(previous_xml)) if previous_xml else ""
    refused = (
        2 * len(lost_gear) > len(gear)
        or 2 * len(lost_skills) > len(skills)
        or main in {_key(name) for name in lost_skills}
    )
    lost_supports = [name for name in supports if name and not read(name)]
    return Check(list(dict.fromkeys(lost_gear + lost_skills + lost_supports)), refused)


def listed(names: list[str]) -> str:
    """A few names for a card."""
    shown = ", ".join(names[:_SHOWN])
    more = len(names) - _SHOWN
    return strings.POB_AND_MORE.format(names=shown, count=more) if more > 0 else shown


def made_by_1_2_0(xml: str, stamp: dict, response: str) -> bool:
    """1.2.0 left no stamp: a build without one, holding this download's own items, every reward unticked.

    A build code has no such items or, loaded since, has a stamp.
    """
    if "converter" in stamp or not build_xml.lost_quest_rewards(xml):
        return False
    ids = {entry["id"] for entry in _gear(json.loads(response)["character"])}
    return bool(ids & build_xml.used_item_ids(xml))

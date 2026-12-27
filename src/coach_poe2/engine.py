"""Item verdicts and character summary, calculated by the local Path of Building 2."""

from __future__ import annotations

import enum
import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from . import build_xml, import_check, item_text, strings
from .build_store import BuildStore

Stats = dict[str, float]

# Any equippable item will do: comparing one is the way to get the stats of the build as it is
_PROBE_ITEM = "Item Class: Rings\nRarity: Normal\nIron Ring\n--------\nItem Level: 10\n"
# Statistic in Path of Building -> name of its text
_RESISTS = (("FireResist", "RESIST_FIRE"), ("ColdResist", "RESIST_COLD"), ("LightningResist", "RESIST_LIGHTNING"))
_ATTRIBUTES = (("Intelligence", "ATTRIBUTE_INTELLIGENCE"), ("Strength", "ATTRIBUTE_STRENGTH"))
_MAX_RESIST = 75


class Calculator(Protocol):
    """The part of the Path of Building engine that is used here."""

    last_error: str
    last_error_kind: str

    def compare_item(self, build_xml: str, item_text: str) -> dict[str, Any] | None: ...
    def skill_details(self, build_xml: str) -> list[dict[str, Any]] | None: ...
    def equip_item(self, build_xml: str, item_text: str, slot: str) -> dict[str, Any] | None: ...
    def import_character(self, response: str, previous_xml: str = "") -> dict[str, Any] | None: ...
    def unavailable_reason(self) -> dict[str, Any] | None: ...


class Rating(enum.Enum):
    """Declared from best to worst: results are listed in this order."""

    YES = enum.auto()
    KEEP = enum.auto()
    DEPENDS = enum.auto()
    UNSURE = enum.auto()
    EQUIPPED = enum.auto()
    NO = enum.auto()

    @property
    def phrase(self) -> str:
        return getattr(strings, f"PHRASE_{self.name}")


_RATING_ORDER = list(Rating)


@dataclass
class Verdict:
    rating: Rating
    title: str
    detail: list[str] = field(default_factory=list)
    slot: str = ""
    score: float = 0.0
    replaced: str = ""


@dataclass(frozen=True)
class Conversion:
    """The build made from a downloaded character."""

    xml: str
    stats: Stats  # what PoB2 showed right after its import
    unread: list[str] = field(default_factory=list)  # what PoB2 could not read, by name


@dataclass
class _Change:
    slot: str
    damage: float
    toughness: float
    detail: list[str]
    breaks_resists: bool


def percent_change(before: float, after: float) -> float:
    return (after / before - 1) * 100 if before else 0.0


def _signed(percent: float) -> str:
    return f"{percent:+.0f}%"


def base_stats(calculator: Calculator, xml: str) -> Stats:
    result = calculator.compare_item(xml, _PROBE_ITEM)
    if not result:
        raise RuntimeError(strings.POB_CANNOT_READ_BUILD.format(reason=calculator.last_error))
    return result["base"]


class Analyzer:
    def __init__(self, store: BuildStore, calculator: Calculator) -> None:
        self.store = store
        self.calculator = calculator
        self._main_skill: tuple[int, str] | None = None

    def skills(self, xml: str) -> list[tuple[str, Stats]]:
        """(skill name, stats) according to PoB2."""
        result = self.calculator.skill_details(xml)
        if result is None:
            reason = self.calculator.last_error or self.calculator.unavailable_reason()
            raise RuntimeError(strings.POB_CANNOT_CALCULATE.format(reason=reason))
        return [((s["gems"][0].get("name") if s["gems"] else "") or "", s.get("stats") or {}) for s in result]

    def main_skill(self, xml: str) -> str:
        """Name of the skill PoB2 has selected as the main one."""
        key = hash(xml)
        if self._main_skill and self._main_skill[0] == key:
            return self._main_skill[1]
        damage = base_stats(self.calculator, xml).get("CombinedDPS") or 0
        name = strings.DEFAULT_SKILL_NAME
        if damage:
            name = min(self.skills(xml), key=lambda s: abs((s[1].get("CombinedDPS") or 0) - damage))[0]
        self._main_skill = (key, name)
        return name

    def _second_set_skill(self, xml: str) -> str:
        """The strongest of the skills that are only used with the second weapon set."""
        only_second = build_xml.second_set_skills(xml)
        ranked = ((s.get("CombinedDPS") or 0, name) for name, s in self.skills(xml) if name in only_second)
        return max(ranked, default=(0, ""))[1]

    def _skill_damage(self, xml: str, skill: str) -> float:
        return next(s.get("CombinedDPS") or 0 for name, s in self.skills(xml) if name == skill)

    def compare(self, text: str, level: int = 0) -> list[Verdict]:
        """One verdict per slot the item can go in; empty when it is not equipment."""
        if not item_text.is_equipment(text):
            return []
        xml = self.store.read()
        name = item_text.item_name(text)
        equipped = build_xml.equipped_items(xml)
        if "Unidentified" in text:
            return [Verdict(Rating.UNSURE, name, [strings.UNIDENTIFIED])]
        if any(item.name == name for item in equipped.values()):
            return [Verdict(Rating.EQUIPPED, name, [strings.ALREADY_EQUIPPED])]

        changes = self._second_set_changes(xml, text, equipped)
        if changes is None:
            result = self.calculator.compare_item(xml, text)
            if not result:
                return [Verdict(Rating.UNSURE, name, [strings.ITEM_UNREADABLE])]
            changes = self._active_set_changes(xml, result)

        pending_level = item_text.required_level(text)
        current_level = max(level, build_xml.level_of(xml))
        verdicts = [self._judge(change, text, name, equipped, pending_level, current_level) for change in changes]
        return sorted(verdicts, key=lambda v: (_RATING_ORDER.index(v.rating), -v.score))

    def _second_set_changes(
        self, xml: str, text: str, equipped: dict[str, build_xml.EquippedItem]
    ) -> list[_Change] | None:
        """A talisman kept in the second set is judged by the skill used with that set."""
        swap = equipped.get(build_xml.SWAP_WEAPON_SLOT)
        if item_text.item_class(text) != "Talismans" or not swap or "Talisman" not in swap.base:
            return None
        skill = self._second_set_skill(xml)
        if not skill:
            return None
        damage = percent_change(
            self._skill_damage(xml, skill), self._skill_damage(build_xml.with_swap_weapon(xml, text), skill)
        )
        return [_Change(build_xml.SWAP_WEAPON_SLOT, damage, 0.0, [f"{skill} {_signed(damage)}"], False)]

    def _active_set_changes(self, xml: str, result: dict[str, Any]) -> list[_Change]:
        skill = self.main_skill(xml)
        before = result["base"]
        changes = []
        for option in result["slots"]:
            after = option["stats"]

            def value(stats: Stats, key: str) -> float:
                return stats.get(key) or 0

            damage = percent_change(value(before, "CombinedDPS"), value(after, "CombinedDPS"))
            toughness = percent_change(value(before, "TotalEHP"), value(after, "TotalEHP"))
            detail = [strings.DETAIL_DAMAGE.format(skill=skill, damage=_signed(damage), toughness=_signed(toughness))]
            if round(value(before, "Life")) != round(value(after, "Life")):
                detail.append(strings.DETAIL_LIFE.format(before=value(before, "Life"), after=value(after, "Life")))
            breaks = False
            for key, resist in _RESISTS:
                if round(value(after, key)) < min(_MAX_RESIST, round(value(before, key))):
                    detail.append(
                        strings.DETAIL_RESIST_DROPS.format(name=getattr(strings, resist), value=value(after, key))
                    )
                    breaks = True
            if round(value(before, "ChaosResist")) != round(value(after, "ChaosResist")):
                detail.append(
                    strings.DETAIL_CHAOS.format(before=value(before, "ChaosResist"), after=value(after, "ChaosResist"))
                )
            changes.append(_Change(option["slot"], damage, toughness, detail, breaks))
        return changes

    def _judge(
        self,
        change: _Change,
        text: str,
        name: str,
        equipped: dict[str, build_xml.EquippedItem],
        required: int,
        level: int,
    ) -> Verdict:
        score = change.damage + change.toughness
        old = equipped.get(change.slot)
        detail = list(change.detail)
        if old:
            new_lines = re.sub(r" \([a-z]+\)", "", text).split("\n")
            for attribute, label in _ATTRIBUTES:
                lost = build_xml.attribute_total(old.mods, attribute) - build_xml.attribute_total(new_lines, attribute)
                if lost > 0:
                    detail.append(strings.DETAIL_LOSES_ATTRIBUTE.format(amount=lost, attribute=getattr(strings, label)))
        if item_text.item_class(text) == "Body Armours":
            detail.append(strings.DETAIL_BODY_ARMOUR)

        if change.damage <= -95 or score < 1:
            rating = Rating.NO
        elif change.breaks_resists or change.damage < -5 or change.toughness < -5:
            rating = Rating.DEPENDS
        else:
            rating = Rating.YES
        if required > level:
            detail.append(strings.DETAIL_NEEDS_LEVEL.format(level=required))
            if rating is Rating.YES:
                rating = Rating.KEEP
        replaced = old.name if old else ""
        if old:
            detail.insert(0, strings.DETAIL_INSTEAD_OF.format(name=old.name))
        return Verdict(rating, name, detail, change.slot, score, replaced)

    def equip(self, text: str, slot: str) -> None:
        xml = self.store.read()
        if slot == build_xml.SWAP_WEAPON_SLOT:
            updated = build_xml.with_swap_weapon(xml, text)
        else:
            result = self.calculator.equip_item(xml, text, slot)
            if not result:
                raise RuntimeError(self.calculator.last_error or strings.POB_CANNOT_EQUIP)
            updated = result["xml"]
        self.store.replace(updated, previous=xml)

    def import_character(self, response: str, previous_xml: str = "") -> Conversion:
        """The build for the character Path of Building downloaded.

        ``previous_xml`` keeps what the download does not carry. A result that lost most of the character's
        gear or skills, or the main skill, is an error; what else Path of Building could not read is in
        ``unread``.
        """
        result = self.calculator.import_character(response, previous_xml)
        if not result:
            if self.calculator.last_error_kind == "outdated":
                raise RuntimeError(strings.POB_OUTDATED)
            raise RuntimeError(strings.POB_CANNOT_IMPORT.format(reason=self.calculator.last_error[:160]))
        xml = result["xml"]
        character = json.loads(response)["character"]
        found = import_check.check(character, previous_xml, xml, result.get("names") or [])
        if found.refused:
            raise RuntimeError(strings.POB_IMPORT_INCOMPLETE.format(names=import_check.listed(found.unread)))
        lost_gear = bool(character.get("equipment")) and not build_xml.equipped_items(xml)
        if lost_gear or (bool(character.get("skills")) and not build_xml.gem_groups(xml)):
            raise RuntimeError(strings.POB_IMPORT_EMPTY)
        return Conversion(xml, result.get("stats") or {}, found.unread)

    def warm_up(self) -> None:
        """Leave PoB2 loaded so the first copied item is answered at once."""
        self.skills(self.store.read())

    def summary(self) -> str:
        """The character as text, for the assistant."""
        xml = self.store.read()
        skills = self.skills(xml)
        main = self.main_skill(xml)
        main_stats = next((s for name, s in skills if name == main), {})
        stats = base_stats(self.calculator, xml)
        dps = ", ".join(
            strings.SUMMARY_SKILL_DPS.format(name=name, dps=s["CombinedDPS"])
            for name, s in skills
            if s.get("CombinedDPS")
        )
        lines = [
            strings.SUMMARY_DPS.format(level=build_xml.level_of(xml), skills=dps),
            strings.SUMMARY_DEFENCES.format(**stats, skill=main, cost=main_stats.get("ManaCost", "?")),
            strings.SUMMARY_GEAR,
        ]
        lines += [
            f"- {slot}: {item.name} ({item.base}): " + "; ".join(item.mods)
            for slot, item in build_xml.equipped_items(xml).items()
            if not re.match(r"Flask|Charm", slot)
        ]
        lines.append(strings.SUMMARY_GEMS)
        lines += [
            strings.SUMMARY_GEM.format(
                name=group[0][0], level=group[0][1], supports=", ".join(name for name, _ in group[1:])
            )
            for group in build_xml.gem_groups(xml)
        ]
        return "\n".join(lines)

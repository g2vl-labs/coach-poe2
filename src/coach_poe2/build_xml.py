"""Reading and editing a Path of Building 2 build XML as text."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from . import strings

SWAP_WEAPON_SLOT = "Weapon 1 Swap"

# Against map monsters: with the boss configuration, penetration nodes come out inflated
_CAMPAIGN_ENEMY = '<Input name="enemyLevel" number="68"/>' + "".join(
    f'<Input name="enemy{element}Resist" number="0"/>' for element in ("Fire", "Cold", "Lightning")
)


@dataclass(frozen=True)
class EquippedItem:
    name: str
    base: str
    mods: list[str]


def level_of(xml: str) -> int:
    match = re.search(r'<Build [^>]*level="(\d+)"', xml)
    if not match:
        raise ValueError(strings.NOT_A_CODE)
    return int(match[1])


def class_of(xml: str) -> str:
    match = re.search(r'<Build [^>]*className="([^"]*)"', xml)
    if not match:
        raise ValueError(strings.NOT_A_CODE)
    return match[1]


def allocated_nodes(xml: str) -> set[int]:
    match = re.search(r'<Spec [^>]*nodes="([^"]*)"', xml)
    if not match:
        raise ValueError(strings.NOT_A_CODE)
    return {int(node) for node in match[1].split(",") if node}


def with_nodes(xml: str, nodes: set[int]) -> str:
    value = ",".join(map(str, sorted(nodes)))
    return re.sub(r'(<Spec [^>]*nodes=")[^"]*', lambda m: m[1] + value, xml, count=1)


def _after_config_set(xml: str, content: str) -> str | None:
    """``xml`` with ``content`` inside the configuration in use, or None if the build has none."""
    active = re.search(r'<Config [^>]*activeConfigSet="(\d+)"', xml)
    opening = re.search(rf'<ConfigSet id="{active[1] if active else 1}"[^>]*(?<!/)>', xml)
    return xml[: opening.end()] + content + xml[opening.end() :] if opening else None


def with_campaign_enemy(xml: str) -> str:
    return _after_config_set(xml, _CAMPAIGN_ENEMY) or xml


def with_custom_modifier(xml: str, line: str) -> str | None:
    """One more modifier line for the character, as Path of Building's custom modifiers."""
    block = f'<CustomModifierBlock title="Coach" enabled="true">{html.escape(line, quote=False)}</CustomModifierBlock>'
    return _after_config_set(xml, block)


def _without_braces(line: str) -> str:
    while (shorter := re.sub(r"\{[^{}]*\}", "", line)) != line:
        line = shorter
    return line


def equipped_items(xml: str) -> dict[str, EquippedItem]:
    """Slot name -> what is equipped there."""
    items = {m[1]: m[2] for m in re.finditer(r'<Item id="(\d+)">(.*?)</Item>', xml, re.S)}
    equipped: dict[str, EquippedItem] = {}
    for slot, item_id in re.findall(r'<Slot name="([^"]+)" itemId="(\d+)"', xml):
        if item_id not in items:
            continue
        lines = [
            _without_braces(html.unescape(raw.strip()))
            for raw in items[item_id].splitlines()
            if raw.strip() and not raw.strip().startswith("<")
        ]
        rarity = next((i for i, line in enumerate(lines) if line.startswith("Rarity")), None)
        if rarity is None or rarity + 2 >= len(lines):
            continue
        implicits = next((i for i, line in enumerate(lines) if line.startswith("Implicits")), rarity + 2)
        mods = [line for line in lines[implicits + 1 :] if "Bonded" not in line and line != "--------"]
        equipped[slot] = EquippedItem(lines[rarity + 1], lines[rarity + 2], mods)
    return equipped


def attribute_total(lines: list[str], attribute: str) -> int:
    """How much of an attribute (English name) the flat mods in ``lines`` give."""
    total = 0
    for line in lines:
        match = re.match(r"\+(\d+) to (.+)", line.strip())
        if match and (attribute in match[2] or "all Attributes" in match[2]):
            total += int(match[1])
    return total


def with_swap_weapon(xml: str, item_text: str) -> str:
    """Replace the weapon of the second set: PoB2 does not compare the inactive set."""
    match = re.search(rf'<Slot name="{SWAP_WEAPON_SLOT}" itemId="(\d+)"', xml)
    if not match or match[1] == "0":
        raise ValueError(strings.NO_SECOND_WEAPON)
    escaped = html.escape(item_text.strip(), quote=False)
    return re.sub(
        rf'(<Item id="{match[1]}">).*?(</Item>)',
        lambda m: m[1] + "\n" + escaped + "\n\t\t" + m[2],
        xml,
        count=1,
        flags=re.S,
    )


def _skill_blocks(xml: str) -> list[str]:
    return re.findall(r"<Skill .*?</Skill>", xml, re.S)


def second_set_skills(xml: str) -> set[str]:
    """Names of the skills that are only used with the second weapon set."""
    names = set()
    for block in _skill_blocks(xml):
        if 'set1="false"' in block and 'set2="true"' in block:
            match = re.search(r'nameSpec="([^"]+)"', block)
            if match:
                names.add(match[1])
    return names


def gem_groups(xml: str) -> list[list[tuple[str, str]]]:
    """(gem name, level) for every skill group; the first gem of a group is the skill."""
    groups = (re.findall(r'nameSpec="([^"]+)" level="(\d+)"', block) for block in _skill_blocks(xml))
    return [group for group in groups if group]

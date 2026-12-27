"""Reading and editing a Path of Building 2 build XML.

Everything goes through an XML parser: Path of Building writes the attributes of an element in no
particular order, so nothing here may depend on how a tag is spelled out.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from xml.etree import ElementTree
from xml.parsers import expat
from xml.sax.saxutils import escape, quoteattr

from . import strings

SWAP_WEAPON_SLOT = "Weapon 1 Swap"
# A start tag and its attributes, whatever their order and quotes
_TAG_RE = re.compile(rb"""<[^\s/>]+(?:\s+[^\s=/>]+\s*=\s*(?:"[^"]*"|'[^']*'))*\s*(/?)>""")
_ATTRIBUTE_RE = re.compile(rb"""\s([^\s=/>]+)\s*=\s*("[^"]*"|'[^']*')""")
# Rewards a quest always gives are named after their act; this many unticked at once is not a choice
_QUEST_RE = re.compile(r"quest(Act|Interlude) ")
_LOST_REWARDS = 5

# Against map monsters: with the boss configuration, penetration nodes come out inflated
_CAMPAIGN_ENEMY = {"enemyLevel": "68", "enemyFireResist": "0", "enemyColdResist": "0", "enemyLightningResist": "0"}


@dataclass(frozen=True)
class EquippedItem:
    name: str
    base: str
    mods: list[str]


# --- reading ----------------------------------------------------------------
def _root(xml: str) -> ElementTree.Element:
    try:
        return ElementTree.fromstring(xml)
    except ElementTree.ParseError as error:
        raise ValueError(strings.NOT_A_CODE) from error


def _text_of(element: ElementTree.Element) -> str:
    """The element's own text, including what comes between and after its children."""
    return "".join([element.text or "", *(child.tail or "" for child in element)])


def _in_use(root: ElementTree.Element, section: str, tag: str, choice: str) -> ElementTree.Element | None:
    """The ``tag`` set that ``section`` is using, or the section itself when it has no sets."""
    parent = root.find(section)
    if parent is None:
        return None
    sets = parent.findall(tag)
    wanted = parent.get(choice, "1")
    return next((s for s in sets if s.get("id") == wanted), sets[0] if sets else parent)


def _spec(root: ElementTree.Element) -> ElementTree.Element | None:
    tree = root.find("Tree")
    specs = tree.findall("Spec") if tree is not None else []
    if not specs:
        return None
    index = int(tree.get("activeSpec", "1") or 1)  # type: ignore[union-attr]
    return specs[index - 1] if 0 < index <= len(specs) else specs[0]


def _build_attribute(xml: str, name: str) -> str:
    build = _root(xml).find("Build")
    value = None if build is None else build.get(name)
    if value is None:
        raise ValueError(strings.NOT_A_CODE)
    return value


def level_of(xml: str) -> int:
    value = _build_attribute(xml, "level")
    if not value.isdigit():
        raise ValueError(strings.NOT_A_CODE)
    return int(value)


def class_of(xml: str) -> str:
    return _build_attribute(xml, "className")


def allocated_nodes(xml: str) -> set[int]:
    spec = _spec(_root(xml))
    nodes = None if spec is None else spec.get("nodes")
    if nodes is None:
        raise ValueError(strings.NOT_A_CODE)
    return {int(node) for node in nodes.split(",") if node}


def tree_version(xml: str) -> str:
    spec = _spec(_root(xml))
    return "" if spec is None else spec.get("treeVersion", "")


def _items(root: ElementTree.Element) -> dict[str, ElementTree.Element]:
    return {item.get("id", ""): item for item in root.iterfind("Items/Item")}


def _slots(root: ElementTree.Element) -> dict[str, str]:
    """Slot name -> item id, in the item set in use."""
    item_set = _in_use(root, "Items", "ItemSet", "activeItemSet")
    slots = [] if item_set is None else item_set.findall("Slot")
    return {slot.get("name", ""): slot.get("itemId", "0") for slot in slots}


def _without_braces(line: str) -> str:
    while (shorter := re.sub(r"\{[^{}]*\}", "", line)) != line:
        line = shorter
    return line


def equipped_items(xml: str) -> dict[str, EquippedItem]:
    """Slot name -> what is equipped there."""
    root = _root(xml)
    items = _items(root)
    equipped: dict[str, EquippedItem] = {}
    for slot, item_id in _slots(root).items():
        if item_id not in items:
            continue
        lines = [_without_braces(raw.strip()) for raw in _text_of(items[item_id]).splitlines() if raw.strip()]
        rarity = next((i for i, line in enumerate(lines) if line.startswith("Rarity")), None)
        if rarity is None or rarity + 1 >= len(lines):
            continue
        name = lines[rarity + 1]
        # Normal and magic items have no line of their own for the base: the name carries it
        base = lines[rarity + 2] if rarity + 2 < len(lines) and ":" not in lines[rarity + 2] else name
        implicits = next((i for i, line in enumerate(lines) if line.startswith("Implicits")), rarity + 2)
        mods = [line for line in lines[implicits + 1 :] if "Bonded" not in line and line != "--------"]
        equipped[slot] = EquippedItem(name, base, mods)
    return equipped


def used_item_ids(xml: str) -> set[str]:
    """The game's ids of the items the build has somewhere: a slot, a jewel socket."""
    root = _root(xml)
    used = {element.get("itemId") for element in root.iter()} - {None, "0"}
    return {
        found
        for item_id, item in _items(root).items()
        if item_id in used
        for found in re.findall(r"^\s*Unique ID: (\S+)", _text_of(item), re.MULTILINE)
    }


def attribute_total(lines: list[str], attribute: str) -> int:
    """How much of an attribute (English name) the flat mods in ``lines`` give."""
    total = 0
    for line in lines:
        match = re.match(r"\+(\d+) to (.+)", line.strip())
        if match and (attribute in match[2] or "all Attributes" in match[2]):
            total += int(match[1])
    return total


def _skill_groups(root: ElementTree.Element) -> list[tuple[ElementTree.Element, list[tuple[str, str]]]]:
    """Every skill group in use with its (gem name, level) pairs; the first gem is the skill."""
    skill_set = _in_use(root, "Skills", "SkillSet", "activeSkillSet")
    groups = []
    for group in [] if skill_set is None else skill_set.findall("Skill"):
        gems = [(gem.get("nameSpec", ""), gem.get("level", "")) for gem in group.findall("Gem")]
        if gems := [gem for gem in gems if gem[0]]:
            groups.append((group, gems))
    return groups


def main_skill(xml: str) -> str:
    """The skill the build is calculated with, or "" when it does not say."""
    root = _root(xml)
    build = root.find("Build")
    skill_set = _in_use(root, "Skills", "SkillSet", "activeSkillSet")
    groups = [] if skill_set is None else skill_set.findall("Skill")
    chosen = "" if build is None else build.get("mainSocketGroup", "")
    if not (chosen.isdigit() and 0 < int(chosen) <= len(groups)):
        return ""
    names = (gem.get("nameSpec", "") for gem in groups[int(chosen) - 1].findall("Gem"))
    return next((name for name in names if name), "")


def second_set_skills(xml: str) -> set[str]:
    """Names of the skills that are only used with the second weapon set."""
    return {
        gems[0][0]
        for group, gems in _skill_groups(_root(xml))
        if group.get("set1") == "false" and group.get("set2") == "true"
    }


def gem_groups(xml: str) -> list[list[tuple[str, str]]]:
    """(gem name, level) for every skill group; the first gem of a group is the skill."""
    return [gems for _, gems in _skill_groups(_root(xml))]


def unticked_quests(xml: str) -> set[str]:
    """Quest rewards the configuration says were not taken."""
    config = _in_use(_root(xml), "Config", "ConfigSet", "activeConfigSet")
    inputs = [] if config is None else config.findall("Input")
    return {i.get("name", "") for i in inputs if i.get("boolean") == "false" and i.get("name", "").startswith("quest")}


def lost_quest_rewards(xml: str) -> bool:
    """Every campaign reward unticked: what loading a character did before it knew how GGG lists them."""
    return sum(bool(_QUEST_RE.match(name)) for name in unticked_quests(xml)) >= _LOST_REWARDS


# --- editing ------------------------------------------------------------------
# An edit changes only the bytes it is about. Writing the whole document again would turn the line
# breaks PoB2 puts inside some attributes (a quest reward of two lines) into spaces.
def _start_tags(data: bytes) -> list[tuple[int, int]]:
    """(start of the start tag, start of the end tag) of every element, in document order."""
    found: list[list[int]] = []
    open_ones: list[int] = []
    parser = expat.ParserCreate()

    def start(*_: object) -> None:
        open_ones.append(len(found))
        found.append([parser.CurrentByteIndex, 0])

    def end(*_: object) -> None:
        found[open_ones.pop()][1] = parser.CurrentByteIndex

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(data, True)
    return [(first, last) for first, last in found]


class _Document:
    def __init__(self, xml: str) -> None:
        self.root = _root(xml)
        self.data = xml.encode("utf-8")
        self._places = dict(zip(self.root.iter(), _start_tags(self.data), strict=True))

    def _tag(self, element: ElementTree.Element) -> re.Match[bytes]:
        match = _TAG_RE.match(self.data, self._places[element][0])
        if match is None:
            raise ValueError(strings.NOT_A_CODE)
        return match

    def _replaced(self, start: int, end: int, new: bytes) -> str:
        return (self.data[:start] + new + self.data[end:]).decode("utf-8")

    def with_attribute(self, element: ElementTree.Element, name: str, value: str) -> str:
        tag = self._tag(element)
        for attribute in _ATTRIBUTE_RE.finditer(self.data, tag.start(), tag.end()):
            if attribute[1] == name.encode():
                return self._replaced(*attribute.span(2), quoteattr(value).encode("utf-8"))
        raise ValueError(strings.NOT_A_CODE)

    def with_content(self, element: ElementTree.Element, content: bytes, *, keep: bool) -> str:
        """``content`` first inside ``element``, or instead of what it holds."""
        tag = self._tag(element)
        if tag[1]:  # <Tag .../>
            opened = self.data[tag.start() : tag.end() - 2].rstrip() + b">"
            return self._replaced(tag.start(), tag.end(), opened + content + b"</" + element.tag.encode() + b">")
        return self._replaced(tag.end(), tag.end() if keep else self._places[element][1], content)


def with_nodes(xml: str, nodes: Iterable[int]) -> str:
    document = _Document(xml)
    spec = _spec(document.root)
    if spec is None:
        raise ValueError(strings.NOT_A_CODE)
    return document.with_attribute(spec, "nodes", ",".join(map(str, sorted(nodes))))


def _with_in_config(xml: str, content: bytes) -> str | None:
    """``xml`` with ``content`` first in the configuration in use, or None if the build has none."""
    document = _Document(xml)
    config = _in_use(document.root, "Config", "ConfigSet", "activeConfigSet")
    if config is None or config.tag != "ConfigSet":
        return None
    return document.with_content(config, content, keep=True)  # before the build's own, which still win


def with_campaign_enemy(xml: str) -> str:
    inputs = "".join(f'<Input name="{name}" number="{value}"/>' for name, value in _CAMPAIGN_ENEMY.items())
    return _with_in_config(xml, inputs.encode()) or xml


def with_custom_modifier(xml: str, line: str) -> str | None:
    """One more modifier line for the character, as Path of Building's custom modifiers."""
    block = f'<CustomModifierBlock title="Coach" enabled="true">{escape(line)}</CustomModifierBlock>'
    return _with_in_config(xml, block.encode("utf-8"))


def with_swap_weapon(xml: str, item_text: str) -> str:
    """Replace the weapon of the second set: PoB2 does not compare the inactive set."""
    document = _Document(xml)
    item = _items(document.root).get(_slots(document.root).get(SWAP_WEAPON_SLOT, "0"))
    if item is None:
        raise ValueError(strings.NO_SECOND_WEAPON)
    # Its whole content: also what PoB2 noted about the old weapon's mods
    return document.with_content(item, f"\n{escape(item_text.strip())}\n\t\t".encode(), keep=False)

"""What Path of Building left out of a downloaded character. The character and the build are invented."""

import json

import pytest

from coach_poe2 import import_check, strings

GEAR = {
    "Weapon": "Weapon 1", "Weapon2": "Weapon 1 Swap", "Helm": "Helmet", "BodyArmour": "Body Armour",
    "Gloves": "Gloves", "Boots": "Boots", "Amulet": "Amulet", "Ring": "Ring 1", "Ring2": "Ring 2", "Belt": "Belt",
    "Flask": "Flask 1", "Charm": "Charm 1", "PassiveJewels": "socket",
}  # fmt: skip
ACTIVE = ["Palm Test", "Bite Test", "Leap Test", "Load Test Bolt", "Granted Test"]
GRANTED = '<Skill source="Tree:1"><Gem nameSpec="Granted Test" level="1"/></Skill>'


def gear_answer(missing_names=()) -> list[dict]:
    entries = []
    for slot in GEAR:
        inventory = "Flask" if slot == "Charm" else slot
        name = "" if slot in ("Flask", "Charm") else f"{slot} Name"  # flasks and charms have only a type
        entries.append({"inventoryId": inventory, "id": f"id-{slot}", "name": name, "typeLine": f"{slot} Base"})
    return entries


def skill(name: str, *supports: str) -> dict:
    return {"typeLine": name, "socketedItems": [{"typeLine": s, "support": True} for s in supports]}


def character(skills: list[dict] | None = None, **extra) -> dict:
    skills = [skill(name, "Test Support I") for name in ACTIVE] if skills is None else skills
    return {"equipment": gear_answer(), "jewels": [], "skills": skills} | extra


def build(without_gear=(), skills=("Palm Test", "Bite Test", "Leap Test", "Test Bolt"), main=1, config="") -> str:
    items, slots = [], []
    for number, (slot, place) in enumerate(GEAR.items(), 1):
        if slot in without_gear:
            continue
        items.append(f'<Item id="{number}">\nRarity: RARE\nName\nBase\nUnique ID: id-{slot}\n</Item>')
        if place == "socket":
            slots.append(f'<Socket nodeId="5" itemId="{number}"/>')
        else:
            slots.append(f'<Slot name="{place}" itemId="{number}"/>')
    groups = "".join(
        f'<Skill><Gem nameSpec="{name}" level="1"/><Gem nameSpec="Test Support I" level="1"/></Skill>'
        for name in skills
    )
    return (
        f'<PathOfBuilding2><Build level="40" className="Monk" mainSocketGroup="{main}"/>'
        f'<Items>{"".join(items)}<ItemSet id="1">{"".join(slots)}</ItemSet></Items>'
        f"<Skills>{GRANTED}{groups}</Skills>{config}</PathOfBuilding2>"
    )


def check(found: dict, xml: str, previous: str = "", aliases=("Load Test Bolt",)):
    return import_check.check(found, previous, xml, aliases)


def test_a_whole_character_is_not_warned_about():
    # weapon swap, flask, charm, jewel, a granted skill, another name of a gem and one PoB2 never imports
    dodge = [skill(name, "Test Support I") for name in [*ACTIVE, "Dodge Roll"]]
    assert check(character(dodge), build(), previous=build()) == import_check.Check([], False)
    companion = character([skill("Companion: Test Beast")])
    assert not check(companion, build(skills=["Companion: {0}"])).unread


def test_a_granted_skill_does_not_hide_that_the_others_are_gone():
    skills = [*(skill(name, "Test Support I") for name in ACTIVE[:-1]), skill("Granted Test")]
    found = check(character(skills), build(skills=[]), aliases=())
    assert found.refused and "Palm Test" in found.unread and "Granted Test" not in found.unread
    assert "Test Support I" not in found.unread  # they went with their skills


def test_a_character_with_only_the_granted_skill_is_fine():
    assert check(character([skill("Granted Test")]), build(skills=[])) == import_check.Check([], False)


def test_a_few_things_missing_are_named():
    found = check(
        character(), build(without_gear=["Ring", "Charm", "Weapon2"], skills=["Palm Test", "Bite Test", "Test Bolt"])
    )
    assert not found.refused
    assert found.unread == ["Weapon2 Name", "Ring Name", "Charm Base", "Leap Test"]
    support = character([skill("Palm Test", "Test Support I", "New Support")])
    assert check(support, build()) == import_check.Check(["New Support"], False)


def test_most_of_the_gear_missing_is_refused():
    assert check(character(), build(without_gear=list(GEAR)[:7])).refused
    assert not check(character(), build(without_gear=list(GEAR)[:6])).refused


def test_losing_the_main_skill_is_refused():
    previous = build(main=2)  # the granted group comes first: this is Palm Test
    lost = build(skills=["Bite Test", "Leap Test", "Test Bolt"])
    assert check(character(), lost, previous=previous).refused
    assert not check(character(), lost, previous=build(main=3)).refused
    assert not check(character(), lost).refused


def test_the_card_names_a_few():
    assert import_check.listed(["a", "b"]) == "a, b"
    assert import_check.listed(list("abcdef")) == strings.POB_AND_MORE.format(names="a, b, c, d", count=2)


@pytest.mark.parametrize(
    "xml, stamp, expected",
    [
        ("made", {}, True),
        ("made", {"failed": "x"}, True),
        ("made", {"converter": 2, "source": "code"}, False),
        ("another", {}, False),  # a build code of somewhere else: none of this download's items
        ("rewards", {}, False),
    ],
)
def test_which_builds_the_earlier_version_made(xml, stamp, expected):
    rewards = "".join(f'<Input name="questAct {n}TestArea" boolean="false"/>' for n in range(1, 6))
    config = f'<Config><ConfigSet id="1">{rewards}</ConfigSet></Config>'
    xml = {
        "made": build(config=config),
        "another": build(config=config).replace("Unique ID: id-", "Unique ID: other-"),
        "rewards": build(),
    }[xml]
    assert import_check.made_by_1_2_0(xml, stamp, json.dumps({"character": character()})) is expected

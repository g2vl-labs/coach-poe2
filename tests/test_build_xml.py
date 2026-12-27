"""The build XML is read with a parser: how Path of Building happens to order a tag changes nothing."""

import random
from xml.etree import ElementTree

import pytest

from coach_poe2 import build_xml
from samples import BUILD_XML

# The shape PoB2 saves: several sets, a child after the item's text, an escaped apostrophe
SAVED = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
<Build level="71" className="Monk" mainSocketGroup="1" viewMode="TREE"></Build>
<Tree activeSpec="1"><Spec treeVersion="1_0" classId="10" nodes="5,7,9"/></Tree>
<Items activeItemSet="1" weaponSet="1">
<Item id="1">
Rarity: RARE
Test&apos;s Loop
Iron Ring
Implicits: 0
+20 to Intelligence<ModRange range="0.5" id="1"/>
</Item>
<Item id="2">
Rarity: RARE
Old Fang
Test Talisman
Implicits: 0
30% increased Physical Damage
</Item>
<Item id="3">
Rarity: MAGIC
Test Flask of Testing
Unique ID: abc
Implicits: 0
</Item>
<ItemSet id="1" title="Default">
<Slot itemId="1" itemPbURL="" name="Ring 1"/>
<Slot itemId="2" itemPbURL="" name="Weapon 1 Swap"/>
<Slot itemId="3" itemPbURL="" name="Flask 1"/>
</ItemSet>
</Items>
<Skills activeSkillSet="1"><SkillSet id="1">
<Skill enabled="true" set1="true" set2="false"><Gem corruptLevel="nil" level="17" nameSpec="Palm Test"/>
<Gem level="1" corrupted="nil" nameSpec="Support One"/></Skill>
<Skill set2="true" set1="false" mainActiveSkill="1"><Gem statSetIndex="nil" level="7" nameSpec="Bite Test"/></Skill>
</SkillSet></Skills>
<Config activeConfigSet="1"><ConfigSet title="Default" id="1">
<Input boolean="false" name="questAct 1ClearfellBeira"/>
<Input name="enemyLevel" number="80"/>
</ConfigSet></Config>
</PathOfBuilding2>
"""


def shuffled(xml: str, seed: int) -> str:
    root = ElementTree.fromstring(xml)
    order = random.Random(seed)
    for element in root.iter():
        attributes = list(element.attrib.items())
        order.shuffle(attributes)
        element.attrib.clear()
        element.attrib.update(attributes)
    return ElementTree.tostring(root, encoding="unicode")


def everything(xml: str) -> tuple:
    """What every reading function says about a build."""
    return (
        build_xml.level_of(xml),
        build_xml.class_of(xml),
        build_xml.allocated_nodes(xml),
        build_xml.tree_version(xml),
        build_xml.equipped_items(xml),
        build_xml.second_set_skills(xml),
        build_xml.gem_groups(xml),
        build_xml.unticked_quests(xml),
        build_xml.lost_quest_rewards(xml),
    )


def test_a_saved_build_is_read():
    equipped = build_xml.equipped_items(SAVED)
    assert equipped["Ring 1"] == build_xml.EquippedItem("Test's Loop", "Iron Ring", ["+20 to Intelligence"])
    assert equipped["Weapon 1 Swap"].base == "Test Talisman"
    assert equipped["Flask 1"].base == "Test Flask of Testing"
    assert build_xml.gem_groups(SAVED) == [[("Palm Test", "17"), ("Support One", "1")], [("Bite Test", "7")]]
    assert build_xml.second_set_skills(SAVED) == {"Bite Test"}
    assert build_xml.tree_version(SAVED) == "1_0"
    assert build_xml.unticked_quests(SAVED) == {"questAct 1ClearfellBeira"}
    assert not build_xml.lost_quest_rewards(SAVED)


@pytest.mark.parametrize("sample", [SAVED, BUILD_XML])
def test_the_order_of_the_attributes_does_not_matter(sample):
    for seed in range(20):
        other = shuffled(sample, seed)
        assert everything(other) == everything(sample)
        changed = build_xml.with_nodes(other, {1, 2})
        assert build_xml.allocated_nodes(changed) == {1, 2}
        assert build_xml.equipped_items(changed) == build_xml.equipped_items(sample)
        for edit in (build_xml.with_campaign_enemy(other), build_xml.with_custom_modifier(other, "it's +1")):
            if "<ConfigSet" in sample:
                assert "enemyColdResist" in edit or "it's +1" in edit
                assert everything(edit) == everything(sample)


def test_an_edit_leaves_everything_else_as_it_was():
    # PoB2 writes a two line quest reward with its line break inside the attribute
    reward = '<Input string="30% increased Charm Charges Gained\n\t+1 Charm Slot" name="questTest"/>'
    xml = SAVED.replace('<Input name="enemyLevel"', reward + '<Input name="enemyLevel"')
    assert build_xml.with_nodes(xml, {5, 7, 9}) == xml
    assert build_xml.with_nodes(xml.replace('nodes="5,7,9"', "nodes='5'"), {5, 7, 9}) == xml
    for edited in (build_xml.with_campaign_enemy(xml), build_xml.with_custom_modifier(xml, "x")):
        assert reward in edited
    assert reward in build_xml.with_swap_weapon(xml, "Rarity: Rare")
    empty = xml.replace("</ConfigSet></Config>", "</ConfigSet><ConfigSet id='2' title='b'/></Config>")
    changed = build_xml.with_custom_modifier(empty.replace('activeConfigSet="1"', 'activeConfigSet="2"'), "x")
    assert changed and "<ConfigSet id='2' title='b'><CustomModifierBlock" in changed


def test_the_campaign_enemy_goes_before_the_build_s_own_settings():
    changed = build_xml.with_campaign_enemy(SAVED)
    assert changed.index('number="68"') < changed.index('number="80"')


def test_a_new_second_weapon():
    changed = build_xml.with_swap_weapon(shuffled(SAVED, 1), "Rarity: Rare\nNew Fang\nTest Talisman\nImplicits: 0\n+1")
    assert build_xml.equipped_items(changed)["Weapon 1 Swap"].name == "New Fang"
    assert build_xml.equipped_items(changed)["Ring 1"] == build_xml.equipped_items(SAVED)["Ring 1"]
    with pytest.raises(ValueError):
        build_xml.with_swap_weapon(BUILD_XML.replace('name="Weapon 1 Swap" itemId="2"', 'name="X" itemId="2"'), "x")


def test_every_reward_unticked_is_not_a_choice():
    inputs = "".join(f'<Input name="questAct {n}TestArea" boolean="false"/>' for n in range(1, 6))
    lost = SAVED.replace('<ConfigSet title="Default" id="1">', '<ConfigSet title="Default" id="1">' + inputs)
    assert build_xml.lost_quest_rewards(lost) and build_xml.lost_quest_rewards(shuffled(lost, 3))


@pytest.mark.parametrize("bad", ["", "<x>", "<PathOfBuilding2/>"])
def test_what_is_not_a_build(bad):
    with pytest.raises(ValueError):
        build_xml.level_of(bad)

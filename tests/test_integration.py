"""Against the real Path of Building 2. The build in COACH_TEST_BUILD is only read."""

import base64
import json
import os
import subprocess
import sys
import zlib
from pathlib import Path
from xml.etree import ElementTree

import pytest

from coach_poe2 import build_xml, launch, market, passives
from coach_poe2._vendor.path_of_assistant.pob_engine import find_pob2_install, pob_engine
from coach_poe2.build_store import BuildStore
from coach_poe2.engine import Analyzer, Rating, base_stats
from coach_poe2.trade_stats import TradeStats
from samples import item

SOURCE_BUILD = os.environ.get("COACH_TEST_BUILD", "")

pytestmark = [
    pytest.mark.pob,
    pytest.mark.skipif(
        not (SOURCE_BUILD and Path(SOURCE_BUILD).is_file() and find_pob2_install()),
        reason="needs Path of Building 2 and COACH_TEST_BUILD",
    ),
]

GOOD_RING = item(
    "Rings", "+10% to all Elemental Resistances (implicit)", "--------", "Adds 20 to 30 Cold damage to Attacks",
    "Adds 1 to 60 Lightning damage to Attacks", "+130 to maximum Life", "+16% to all Elemental Resistances",
    "+40% to Fire Resistance", base="Prismatic Ring", level=1,
)  # fmt: skip
BAD_RING = item("Rings", "+10 to maximum Life", base="Iron Ring", level=1)
TALISMAN = item(
    "Talismans", "150% increased Physical Damage", "Adds 40 to 60 Physical Damage", "Adds 1 to 199 Lightning Damage",
    "25% increased Attack Speed", base="Condemned Talisman", level=1,
)  # fmt: skip


@pytest.fixture(scope="module", autouse=True)
def stop_engine():
    yield
    pob_engine.shutdown()


@pytest.fixture
def builds(tmp_path) -> BuildStore:
    store = BuildStore(tmp_path / "build")
    store.replace(Path(SOURCE_BUILD).read_text(encoding="utf-8"))
    return store


@pytest.fixture
def analyzer(builds) -> Analyzer:
    return Analyzer(builds, pob_engine)


def has_swap_talisman(builds: BuildStore) -> bool:
    swap = build_xml.equipped_items(builds.read()).get(build_xml.SWAP_WEAPON_SLOT)
    return bool(swap and "Talisman" in swap.base)


def test_verdicts(analyzer, builds):
    level = build_xml.level_of(builds.read())
    assert analyzer.compare(GOOD_RING, level)[0].rating is Rating.YES
    assert all(v.rating is Rating.NO for v in analyzer.compare(BAD_RING, level))
    later = GOOD_RING.replace("Requires: Level 1", f"Requires: Level {level + 7}")
    assert analyzer.compare(later, level)[0].rating is Rating.KEEP
    staff = item("Quarterstaves", "100% increased Physical Damage", base="Bolting Quarterstaff")
    assert analyzer.compare(staff, level)
    assert analyzer.compare(item("Stackable Currency", rarity="Currency"), level) == []


def test_talisman_in_the_second_set(analyzer, builds):
    if not has_swap_talisman(builds):
        pytest.skip("the build has no talisman in the second set")
    [verdict] = analyzer.compare(TALISMAN, 100)
    assert verdict.slot == build_xml.SWAP_WEAPON_SLOT and verdict.rating is Rating.YES


def test_equip_and_import(analyzer, builds):
    original = builds.read()
    analyzer.equip(GOOD_RING, "Ring 1")
    # What PoB2 saved is read back whole, and the next comparison knows what is worn
    assert build_xml.equipped_items(builds.read())["Ring 1"].name == "Test Item"
    assert build_xml.gem_groups(builds.read())
    [verdict, *_] = analyzer.compare(BAD_RING.replace("Test Item", "Other Item"), 100)
    assert verdict.detail[0].startswith("Instead of")
    if has_swap_talisman(builds):
        analyzer.equip(TALISMAN, build_xml.SWAP_WEAPON_SLOT)
        assert "Condemned Talisman" in builds.read()
    code = base64.urlsafe_b64encode(zlib.compress(original.encode("utf-8"))).decode()
    assert builds.import_code(code) == build_xml.level_of(original)
    assert builds.read() == original


def test_summary(analyzer):
    summary = analyzer.summary()
    assert "GEAR:" in summary and "GEMS" in summary and "DPS" in summary


def test_market_with_the_real_filter_list():
    search = market.build_search(GOOD_RING, TradeStats.from_pob(find_pob2_install()), "Test")
    assert not search.ignored
    assert len(search.query["query"]["stats"][0]["filters"]) == 4


def test_passives_process(builds, tmp_path):
    output = tmp_path / "passives.json"
    command, environment = launch.self_command(launch.PASSIVES_FLAG, str(builds.path), str(output))
    subprocess.run(command, env=environment, check=True, timeout=400, capture_output=True, stdin=subprocess.DEVNULL)
    options = passives.load_cache(output, builds.read())
    assert options and all(1 <= option.points <= passives.MAX_POINTS for option in options)
    for option in passives.picks(options).values():
        assert option.changes and all(step.stats for step in option.path[-1:])


def invented_character(level: int, nodes: list[int], skills: list[str], overrides: dict | None = None) -> str:
    """The shape of GGG's answer, as far as Path of Building reads it. Nothing here is anybody's."""

    def gem(name: str, support: bool = False) -> dict:
        return {"typeLine": name, "support": support, "properties": [{"name": "Level", "values": [["9", 0]]}]}

    supports = [gem("Rapid Attacks I", True), gem("Brutality I", True)]
    ring = {
        "inventoryId": "Ring", "id": "test-ring", "frameType": 2, "ilvl": 40, "name": "Test Loop",
        "typeLine": "Iron Ring", "explicitMods": ["+50 to maximum Life", "+20% to Fire Resistance"],
    }  # fmt: skip
    character = {
        "name": "TestMonk", "level": level, "class": "Martial Artist", "league": "Test League",
        "equipment": [ring], "jewels": [],
        "skills": [{**gem(name), "socketedItems": supports[: len(skills) - n]} for n, name in enumerate(skills)],
        "passives": {
            "hashes": nodes, "specialisations": {}, "skill_overrides": overrides or {}, "jewel_data": {},
            "quest_stats": ["12 [BrokenFace|Broken Boss Faces]"],
        },
    }  # fmt: skip
    return json.dumps({"character": character})


# Quest rewards as the tree has them. The answer lists the ones taken with the passives, and what was
# picked where there was a choice among the overrides
BEIRA, FREYTHORN, NGAMAHU = 34570, 14354, 7855


def fire_tattoo() -> dict:
    return {
        "isFree": True, "name": "Fire Tattoo of Ngamahu", "id": "QuestFlagRewardTest",
        "stats": ["+5% to [Resistances|Fire Resistance]"],
    }  # fmt: skip


def main_skill(xml: str) -> str:
    """The first gem of the group the build calculates with."""
    index = int(ElementTree.fromstring(xml).find("Build").get("mainSocketGroup"))
    return build_xml.gem_groups(xml)[index - 1][0][0]


def character_nodes(builds: BuildStore) -> list[int]:
    """The test build's passives, plus ids the tree does not have."""
    return [*sorted(build_xml.allocated_nodes(builds.read())), 90001, 90002, 90003, 90004, 90005]


def test_a_downloaded_character_becomes_a_build(analyzer, builds):
    nodes = sorted(build_xml.allocated_nodes(builds.read()))
    made = analyzer.import_character(
        invented_character(43, character_nodes(builds), ["Falling Thunder", "Tempest Bell"])
    )
    assert builds.import_xml(made.xml, converted=True) == 43
    assert build_xml.allocated_nodes(made.xml) >= set(nodes)
    assert 'ascendClassName="Martial Artist"' in made.xml
    assert build_xml.equipped_items(made.xml)["Ring 1"].name == "Test Loop"
    assert build_xml.gem_groups(made.xml)[0][0] == ("Falling Thunder", "9")
    assert main_skill(made.xml) == "Falling Thunder"  # with no previous build, the one doing the most damage
    # What PoB2 saves loads back to the same numbers as its own import showed
    reloaded = base_stats(pob_engine, made.xml)
    for key in ("CombinedDPS", "Life", "TotalEHP", "Spirit"):
        assert round(reloaded[key]) == round(made.stats[key]), key


def test_the_quest_rewards_taken_count_and_only_those(analyzer, builds):
    nodes = sorted(build_xml.allocated_nodes(builds.read()) - {BEIRA, FREYTHORN, NGAMAHU})

    def load(taken: list[int], overrides: dict | None = None, previous: str = ""):
        response = invented_character(70, [*nodes, *taken], ["Falling Thunder"], overrides)
        return analyzer.import_character(response, previous)

    none = load([])
    some = load([BEIRA, FREYTHORN, NGAMAHU], {str(NGAMAHU): fire_tattoo()})
    assert some.stats["ColdResistTotal"] == none.stats["ColdResistTotal"] + 10
    assert some.stats["FireResistTotal"] == none.stats["FireResistTotal"] + 5
    assert some.stats["Spirit"] == none.stats["Spirit"] + 30
    reloaded = base_stats(pob_engine, some.xml)
    assert {key: reloaded[key] for key in ("FireResistTotal", "Spirit")} == {
        key: some.stats[key] for key in ("FireResistTotal", "Spirit")
    }
    # Whatever the previous build says, a build code included, the download is what counts
    unticked = "".join(f'<Input name="questAct {n}Test" boolean="false"/>' for n in range(1, 12))
    code_build = build_xml._with_in_config(none.xml, unticked.encode())
    again = load([BEIRA, FREYTHORN, NGAMAHU], {str(NGAMAHU): fire_tattoo()}, code_build)
    assert again.stats["Life"] == some.stats["Life"] and again.stats["Spirit"] == some.stats["Spirit"]
    assert again.stats["ColdResistTotal"] == some.stats["ColdResistTotal"]


def test_the_next_download_keeps_the_main_skill_and_the_configuration(analyzer, builds):
    nodes = sorted(build_xml.allocated_nodes(builds.read()))
    first = analyzer.import_character(invented_character(43, nodes, ["Falling Thunder", "Tempest Bell"])).xml
    chosen = first.replace('mainSocketGroup="1"', 'mainSocketGroup="2"')
    marked = build_xml.with_custom_modifier(chosen, "+7 to maximum Life")
    assert marked and main_skill(marked) == "Tempest Bell"
    again = analyzer.import_character(invented_character(44, nodes, ["Falling Thunder", "Tempest Bell"]), marked).xml
    assert build_xml.level_of(again) == 44
    assert main_skill(again) == "Tempest Bell" and "+7 to maximum Life" in again


def test_the_basic_attack_is_not_taken_for_the_main_skill(analyzer, builds):
    nodes = character_nodes(builds)
    response = json.loads(invented_character(70, nodes, ["Tempest Bell", "Killing Palm"]))
    staff = {
        "inventoryId": "Weapon", "id": "test-staff", "frameType": 2, "ilvl": 70, "name": "Test Pole",
        "typeLine": "Bolting Quarterstaff", "explicitMods": ["Adds 100 to 200 Fire Damage"],
    }  # fmt: skip
    response["character"]["equipment"].append(staff)
    armed = analyzer.import_character(json.dumps(response)).xml
    assert 'source="Default Attack"' in armed and main_skill(armed) in ("Tempest Bell", "Killing Palm")
    # Nor is it kept from a build that has it as the main skill
    groups = ElementTree.fromstring(armed).find("Skills/SkillSet").findall("Skill")
    basic = next(n for n, group in enumerate(groups, 1) if group.get("source") == "Default Attack")
    current = ElementTree.fromstring(armed).find("Build").get("mainSocketGroup")
    stuck = armed.replace(f'mainSocketGroup="{current}"', f'mainSocketGroup="{basic}"', 1)
    assert main_skill(stuck) not in ("Tempest Bell", "Killing Palm")
    again = analyzer.import_character(json.dumps(response), stuck).xml
    assert main_skill(again) in ("Tempest Bell", "Killing Palm")


# The ascendancy node that grants Hollow Focus: PoB2 adds that skill on its own
GRANTING_NODE = 19370


def test_skills_path_of_building_does_not_know(analyzer, builds):
    nodes = [*character_nodes(builds), GRANTING_NODE]
    known = ["Falling Thunder", "Tempest Bell", "Hollow Focus"]
    made = analyzer.import_character(invented_character(43, nodes, known))
    assert made.unread == [] and 'source="Tree:' in made.xml
    only_granted = analyzer.import_character(invented_character(43, nodes, ["Hollow Focus"]))
    assert only_granted.unread == []
    with pytest.raises(RuntimeError, match="Unheard Strike"):  # the granted skill is still there
        analyzer.import_character(invented_character(43, nodes, ["Unheard Strike", "Unheard Bell", "Unheard Focus"]))
    one = analyzer.import_character(invented_character(43, nodes, ["Falling Thunder", "Tempest Bell", "Unheard Bell"]))
    assert one.unread == ["Unheard Bell"]
    # The main skill of the previous build is one PoB2 cannot read any more: refused, though only one is missing
    previous = ElementTree.fromstring(made.xml)
    groups = previous.find("Skills/SkillSet").findall("Skill")
    number, gem = next(
        (number, gem)
        for number, group in enumerate(groups, 1)
        for gem in group.findall("Gem")
        if gem.get("nameSpec") == "Tempest Bell"
    )
    gem.set("nameSpec", "Unheard Bell")
    previous.find("Build").set("mainSocketGroup", str(number))
    renamed = invented_character(43, nodes, ["Falling Thunder", "Unheard Bell", "Hollow Focus"])
    with pytest.raises(RuntimeError, match="Unheard Bell"):
        analyzer.import_character(renamed, ElementTree.tostring(previous, encoding="unicode"))


def test_items_path_of_building_does_not_know(analyzer, builds):
    response = json.loads(invented_character(43, character_nodes(builds), ["Falling Thunder"]))
    ring = response["character"]["equipment"][0]
    known = [ring | {"id": f"test-{slot}", "inventoryId": slot} for slot in ("Ring", "Ring2")]
    unheard = ring | {
        "id": "test-unheard",
        "inventoryId": "Amulet",
        "name": "Unheard Relic",
        "typeLine": "Unheard Base",
    }
    response["character"]["equipment"] = [*known, unheard]
    assert analyzer.import_character(json.dumps(response)).unread == ["Unheard Relic"]
    response["character"]["equipment"] = [known[0], unheard, unheard | {"id": "test-unheard-2", "inventoryId": "Belt"}]
    with pytest.raises(RuntimeError, match="Unheard Relic"):
        analyzer.import_character(json.dumps(response))


def test_an_edited_build_still_loads(builds):
    xml = builds.read()
    base = base_stats(pob_engine, xml)
    rewritten = build_xml.with_nodes(xml, build_xml.allocated_nodes(xml))
    assert base_stats(pob_engine, rewritten)["TotalEHP"] == base["TotalEHP"]
    tougher = build_xml.with_custom_modifier(rewritten, "+500 to maximum Life")
    assert tougher and base_stats(pob_engine, tougher)["Life"] > base["Life"] + 400
    campaign = build_xml.with_campaign_enemy(rewritten)
    assert base_stats(pob_engine, campaign)["TotalEHP"] != base["TotalEHP"]


def test_the_overlay_end_to_end(tmp_path):
    finished = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(Path(__file__).with_name("window_scenario.py")),
            SOURCE_BUILD,
            str(tmp_path),
        ],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=300,
        check=False,
    )
    assert finished.returncode == 0, finished.stdout + finished.stderr
    assert "scenario ok" in finished.stdout

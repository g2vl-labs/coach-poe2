"""Against the real Path of Building 2. The build in COACH_TEST_BUILD is only read."""

import base64
import json
import os
import re
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

from coach_poe2 import build_xml, launch, market, passives
from coach_poe2._vendor.path_of_assistant.pob_engine import find_pob2_install, pob_engine
from coach_poe2.build_store import BuildStore
from coach_poe2.engine import Analyzer, Rating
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
    assert "Test Item" in builds.read()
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


def invented_character(level: int, nodes: list[int], skills: list[str]) -> str:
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
            "hashes": nodes, "specialisations": {}, "skill_overrides": {}, "quest_stats": [], "jewel_data": {},
        },
    }  # fmt: skip
    return json.dumps({"character": character})


def main_skill(xml: str) -> str:
    """The first gem of the group the build calculates with."""
    index = int(re.search(r'mainSocketGroup="(\d+)"', xml)[1])
    groups = re.findall(r"<Skill\b[^>]*?(?:/>|>.*?</Skill>)", xml, re.S)
    return re.search(r'nameSpec="([^"]+)"', groups[index - 1])[1]


def test_a_downloaded_character_becomes_a_build(analyzer, builds):
    nodes = sorted(build_xml.allocated_nodes(builds.read()))
    response = invented_character(43, nodes, ["Falling Thunder", "Tempest Bell"])
    xml = analyzer.import_character(response, "")
    assert builds.import_xml(xml) == 43
    assert build_xml.allocated_nodes(xml) >= set(nodes) and "Test Loop" in xml
    assert 'ascendClassName="Martial Artist"' in xml
    assert main_skill(xml) == "Falling Thunder"  # with no previous build, the one doing the most damage


def test_the_next_download_keeps_the_main_skill_and_the_configuration(analyzer, builds):
    nodes = sorted(build_xml.allocated_nodes(builds.read()))
    first = analyzer.import_character(invented_character(43, nodes, ["Falling Thunder", "Tempest Bell"]), "")
    chosen = first.replace('mainSocketGroup="1"', 'mainSocketGroup="2"')
    marked = build_xml.with_custom_modifier(chosen, "+7 to maximum Life")
    assert marked and main_skill(marked) == "Tempest Bell"
    again = analyzer.import_character(invented_character(44, nodes, ["Falling Thunder", "Tempest Bell"]), marked)
    assert build_xml.level_of(again) == 44
    assert main_skill(again) == "Tempest Bell" and "+7 to maximum Life" in again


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

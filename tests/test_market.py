import json
import socket
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from coach_poe2 import market
from coach_poe2.trade_stats import TradeStats, parse_lua
from samples import item

STATS = [
    ("explicit.stat_life", "# to maximum Life", "explicit"),
    ("implicit.stat_life", "# to maximum Life", "implicit"),
    ("explicit.stat_cold", "Adds # to # Cold damage to Attacks", "explicit"),
    ("explicit.stat_dex", "# to Dexterity", "explicit"),
    ("implicit.stat_dex", "# to Dexterity", "implicit"),
    ("explicit.stat_spirit_a", "# to Spirit", "explicit"),
    ("explicit.stat_spirit_b", "# to Spirit", "explicit"),
    ("explicit.stat_speed", "#% increased Attack Speed", "explicit"),
    ("explicit.stat_speed_local", "#% increased Attack Speed (Local)", "explicit"),
    ("explicit.stat_es", "# to maximum Energy Shield", "explicit"),
    ("explicit.stat_es_local", "# to maximum Energy Shield (Local)", "explicit"),
    ("explicit.stat_arrows", "Bow Attacks fire # additional Arrows", "explicit"),
    ("pseudo.stat_res", "+#% total Elemental Resistance", "pseudo"),
]


def lua(stats) -> str:
    entries = "".join(
        f'\t\t\t{{\n\t\t\t\t["id"] = "{i}",\n\t\t\t\t["text"] = "{t}",\n\t\t\t\t["type"] = "{k}",\n\t\t\t}},\n'
        for i, t, k in stats
    )
    group = f'\t\t["entries"] = {{\n{entries}\t\t}},\n\t\t["id"] = "explicit",\n\t\t["label"] = "X",\n'
    return f"return {{\n\t{{\n{group}\t}},\n}}\n"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("tried to connect")

    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def stats(tmp_path):
    (tmp_path / "Data").mkdir()
    (tmp_path / "Data" / "TradeSiteStats.lua").write_text(lua(STATS), encoding="utf-8")
    return TradeStats.from_pob(tmp_path)


def decoded(search: market.Search) -> dict:
    return json.loads(parse_qs(urlsplit(search.url).query)["q"][0])


def filters(search: market.Search) -> list:
    return [
        (g["type"], g.get("value"), [(f["id"], f["value"]["min"]) for f in g["filters"]])
        for g in search.query["query"]["stats"]
    ]


def test_the_stats_file_is_read(stats):
    assert len(stats) == len(STATS)
    assert parse_lua('{ ["id"] = "a", ["text"] = "say \\"#\\"", ["type"] = "explicit" }')[0].text == 'say "#"'
    assert TradeStats.from_pob(Path("nowhere")) is None


def test_rare_ring(stats):
    ring = item(
        "Rings", "+137 to Accuracy Rating (implicit)", "--------", "Adds 20 to 25 Cold damage to Attacks",
        "+90 to maximum Life", "+17 to Dexterity (implicit)", "+11% to all Elemental Resistances",
        "Gain 45 Life per enemy killed", "+30% to Fire and Cold Resistances", "+9 to Strength (rune)",
    )  # fmt: skip
    search = market.build_search(ring, stats, "Test League")
    assert search.url.startswith(market.TRADE_URL + "Test%20League?q=")
    assert decoded(search) == search.query
    assert search.query["query"]["status"] == {"option": "securable"}
    assert search.query["sort"] == {"price": "asc"}
    assert filters(search) == [
        ("count", {"min": 3}, [
            ("explicit.stat_cold", 18), ("explicit.stat_life", 72), ("implicit.stat_dex", 13.6),
            ("pseudo.stat_res", 74),
        ])
    ]  # fmt: skip
    assert search.query["query"]["filters"]["type_filters"]["filters"] == {
        "category": {"option": "accessory.ring"},
        "rarity": {"option": "rare"},
    }
    assert search.searched[0] == "Adds 20 to 25 Cold damage to Attacks (mín. 18)"
    assert search.searched[-1] == "resistencias elementales (mín. 74)"


def test_two_mods_are_all_required_and_twins_are_either(stats):
    search = market.build_search(item("Amulets", "+50 to maximum Life", "+40 to Spirit"), stats, "L")
    assert filters(search) == [
        ("and", None, [("explicit.stat_life", 40)]),
        ("count", {"min": 1}, [("explicit.stat_spirit_a", 32), ("explicit.stat_spirit_b", 32)]),
    ]


def test_local_stats_depend_on_the_item(stats):
    mods = ("+40 to maximum Energy Shield", "20% increased Attack Speed")
    gloves = market.build_search(item("Gloves", *mods), stats, "L")
    assert [f[0] for f in filters(gloves)[0][2]] == ["explicit.stat_es_local", "explicit.stat_speed"]
    sceptre = market.build_search(item("Sceptres", *mods), stats, "L")
    assert [f[0] for f in filters(sceptre)[0][2]] == ["explicit.stat_es", "explicit.stat_speed_local"]


def test_weapon_damage_is_searched_as_dps(stats):
    properties = "Physical Damage: 100-200\nLightning Damage: 1-199\nAttacks per Second: 1.45\n"
    talisman = item("Talismans", "54% increased Physical Damage", "Adds 1 to 199 Lightning Damage",
                    properties=properties)  # fmt: skip
    search = market.build_search(talisman, stats, "L")
    assert search.query["query"]["filters"]["equipment_filters"]["filters"] == {"dps": {"min": 290}}
    assert search.query["query"]["stats"] == []
    assert search.searched == ["290+ de daño"]


def test_defences_and_plural_wording(stats):
    properties = "Quality: +20%\nEvasion Rating: 805 (augmented)\n"
    body = item("Body Armours", "78% increased Evasion Rating", properties=properties)
    search = market.build_search(body, stats, "L")
    assert search.query["query"]["filters"]["equipment_filters"]["filters"] == {"ev": {"min": 644}}
    quiver = market.build_search(item("Quivers", "Bow Attacks fire 1 additional Arrow"), stats, "L")
    assert filters(quiver)[0][2] == [("explicit.stat_arrows", 0.8)]


def test_unknown_mods_are_left_out(stats):
    search = market.build_search(item("Belts", "+50 to maximum Life", "10% increased Nonsense"), stats, "L")
    assert search.ignored == ["10% increased Nonsense"]
    assert filters(search) == [("and", None, [("explicit.stat_life", 40)])]


def test_unique_by_name_and_base(stats):
    ring = item("Rings", "x", rarity="Unique", name="Dream Test", base="Sapphire Ring")
    search = market.build_search(ring, None, "Conquerors of Wraeclast")
    query = search.query["query"]
    assert (query["name"], query["type"], query["stats"]) == ("Dream Test", "Sapphire Ring", [])
    assert "Dream Test" in unquote(search.url)


def test_without_the_stats_file_the_page_opens_unfiltered():
    search = market.build_search(item("Rings", "+50 to maximum Life"), None, "L")
    assert search.url == market.TRADE_URL + "L"
    assert search.query == {}


def test_what_cannot_be_searched(stats):
    with pytest.raises(market.MarketError):
        market.build_search(item("Relics", "+50 to maximum Life"), stats, "L")
    with pytest.raises(market.MarketError):
        market.build_search(item("Rings", "+5 to Accuracy Rating"), stats, "L")

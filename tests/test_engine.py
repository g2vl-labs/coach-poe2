import pytest

from coach_poe2 import build_xml, strings
from coach_poe2.build_store import BuildStore
from coach_poe2.engine import Analyzer, Rating
from samples import BUILD_XML, item

BASE = {
    "CombinedDPS": 1000, "TotalEHP": 5000, "Life": 900, "Mana": 300, "Evasion": 100, "EnergyShield": 50,
    "FireResist": 75, "ColdResist": 75, "LightningResist": 75, "ChaosResist": 0,
}  # fmt: skip


class FakeCalculator:
    last_error = ""

    def __init__(self, **changes):
        self.changes = changes  # slot -> stats that differ once the item is equipped
        self.equipped = []

    def compare_item(self, xml, text):
        slots = self.changes or {"Ring 1": {}}
        return {"base": dict(BASE), "slots": [{"slot": s, "stats": BASE | c} for s, c in slots.items()]}

    def skill_details(self, xml):
        swapped = "Stronger Fang" in xml
        return [
            {"gems": [{"name": "Palm Test"}], "stats": {"CombinedDPS": 1000, "ManaCost": 12}},
            {"gems": [{"name": "Bite Test"}], "stats": {"CombinedDPS": 600 if swapped else 400}},
        ]

    def equip_item(self, xml, text, slot):
        self.equipped.append(slot)
        return {"xml": xml.replace("Old Loop", "New Loop")}

    def unavailable_reason(self):
        return None


@pytest.fixture
def build(tmp_path):
    store = BuildStore(tmp_path / "build")
    store.replace(BUILD_XML)
    return store


def compare(build, text, level=40, **changes):
    return Analyzer(build, FakeCalculator(**changes)).compare(text, level)


def test_an_upgrade_is_yes(build):
    [verdict] = compare(build, item("Rings", "+20 to Intelligence"), Ring1={}, Ring_2={"CombinedDPS": 1200})[-1:]
    assert verdict.rating is Rating.NO  # "Ring1" changes nothing
    best = compare(build, item("Rings"), Ring_2={"CombinedDPS": 1200})[0]
    assert best.rating is Rating.YES
    assert best.detail[0] == "Palm Test +20%   Aguante +0%"


def test_no_gain_is_no(build):
    assert compare(build, item("Rings"))[0].rating is Rating.NO


def test_losing_resistance_is_depends(build):
    changes = {"Ring 1": {"CombinedDPS": 1200, "FireResist": 60, "Life": 950}}
    verdict = compare(build, item("Rings", "+20 to Intelligence"), **changes)[0]
    assert verdict.rating is Rating.DEPENDS
    assert verdict.replaced == "Old Loop"
    assert verdict.detail[0] == "En lugar de Old Loop"
    assert "Fuego baja a 60" in verdict.detail
    assert "Vida 900 → 950" in verdict.detail


def test_lost_attributes_are_reported(build):
    verdict = compare(build, item("Rings", "+5 to Intelligence"), **{"Ring 1": {"CombinedDPS": 1200}})[0]
    assert strings.DETAIL_LOSES_ATTRIBUTE.format(amount=15, attribute="Inteligencia") in verdict.detail


def test_too_high_level_is_kept_for_later(build):
    changes = {"Ring 1": {"CombinedDPS": 1200}}
    verdict = compare(build, item("Rings", level=60), **changes)[0]
    assert verdict.rating is Rating.KEEP
    assert "Pide nivel 60: todavía no" in verdict.detail
    assert compare(build, item("Rings", level=60), level=61, **changes)[0].rating is Rating.YES


def test_results_go_from_best_to_worst(build):
    changes = {"Ring 1": {"CombinedDPS": 900}, "Ring 2": {"CombinedDPS": 1500}}
    assert [v.slot for v in compare(build, item("Rings"), **changes)] == ["Ring 2", "Ring 1"]


def test_special_cases(build):
    assert compare(build, item("Rings", "Unidentified"))[0].rating is Rating.UNSURE
    assert compare(build, item("Rings", name="Old Loop"))[0].rating is Rating.EQUIPPED
    assert compare(build, item("Stackable Currency", rarity="Currency")) == []


def test_unreadable_item(build):
    calculator = FakeCalculator()
    calculator.compare_item = lambda xml, text: None
    [verdict] = Analyzer(build, calculator).compare(item("Rings"), 40)
    assert verdict.rating is Rating.UNSURE and verdict.detail == [strings.ITEM_UNREADABLE]


def test_talisman_is_judged_with_the_second_set_skill(build):
    [verdict] = compare(build, item("Talismans", name="Stronger Fang"))
    assert verdict.slot == build_xml.SWAP_WEAPON_SLOT
    assert verdict.rating is Rating.YES
    assert verdict.detail == ["En lugar de Old Fang", "Bite Test +50%"]


def test_equip_keeps_the_previous_build(build):
    calculator = FakeCalculator()
    analyzer = Analyzer(build, calculator)
    analyzer.equip(item("Rings", name="New Loop"), "Ring 1")
    assert calculator.equipped == ["Ring 1"]
    assert "New Loop" in build.read()
    assert "Old Loop" in (build.folder / "actual_anterior.xml").read_text(encoding="utf-8")
    analyzer.equip(item("Talismans", name="Stronger Fang"), build_xml.SWAP_WEAPON_SLOT)
    assert "Stronger Fang" in build.read() and "Old Fang" not in build.read()


def test_summary(build):
    summary = Analyzer(build, FakeCalculator()).summary()
    assert "Nivel 40" in summary and "habilidad principal Palm Test, coste 12" in summary
    assert "- Ring 1: Old Loop (Iron Ring): +20 to Intelligence" in summary
    assert "- Palm Test nivel 9: Support One" in summary

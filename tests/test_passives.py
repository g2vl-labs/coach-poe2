import json

import pytest

from coach_poe2 import passives, strings
from samples import BUILD_XML, options


def node(node_id: int, links: list[int], *, notable: bool = False, extra: str = "", name: str = "",
         stat: str = "") -> str:  # fmt: skip
    connections = "".join(f"\n\t\t\t\t[{i}]={{\n\t\t\t\t\tid={link},\n\t\t\t\t}}," for i, link in enumerate(links, 1))
    flag = "\n\t\t\tisNotable=true," if notable else ""
    return (
        f"\n\t\t[{node_id}]={{\n\t\t\tconnections={{{connections}\n\t\t\t}},{flag}{extra}"
        f'\n\t\t\tname="{name or f"Node {node_id}"}",'
        f'\n\t\t\tstats={{\n\t\t\t\t[1]="{stat or f"stat {node_id}"}"\n\t\t\t}}\n\t\t}},'
    )


def tree_text(*nodes: str) -> str:
    return "return {\n\tnodes={" + "".join(nodes) + "\n\t}\n}"


TREE = tree_text(
    node(1, [2, 6]),
    node(2, [4], name="Evasion and Energy Shield", stat="12% increased Evasion Rating"),
    node(4, [5], notable=True, name="Shimmering",
         stat="20% increased Evasion Rating if you haven't been Hit Recently"),
    node(5, []),
    node(6, [7], extra="\n\t\t\tisKeystone=true,"),
    node(7, [], notable=True),
    node(3, []),
    node(8, [], notable=True, name="Shimmering Mirage"),
    node(9, [], notable=True, name="Glimmering"),
)  # fmt: skip
XML = BUILD_XML.replace('nodes="1,2,3"', 'nodes="1,3,9999"')


def score(jobs):
    """The notable's path adds evasion and some estimated total defence."""
    base = {"CombinedDPS": 100.0, "TotalEHP": 1000.0, "Evasion": 500.0}
    return [base if len(nodes) <= 3 else {**base, "Evasion": 650.0, "TotalEHP": 1050.0} for _, nodes in jobs]


def test_paths_skip_blocked_nodes():
    tree = passives.parse_tree(TREE)
    assert tree[0][4].notable and tree[0][4].name == "Shimmering"
    assert passives.paths_to_notables(tree, {1, 3}) == {4: [2, 4]}
    assert passives.paths_to_notables(tree, {1}, max_points=1) == {}


def test_the_choices_a_node_offers_are_not_its_own_text():
    option = 'stats={\n\t\t\t\t\t\t[1]="+5 to Strength"\n\t\t\t\t\t}'
    choices = (
        f'\n\t\t\toptions={{\n\t\t\t\t[1]={{\n\t\t\t\t\ticon="Art/x.png",\n\t\t\t\t\t{option}\n\t\t\t\t}}\n\t\t\t}},'
    )
    [only] = passives.parse_tree(tree_text(node(1, [], extra=choices, stat="+5 to any Attribute")))[0].values()
    assert only.stats == ["+5 to any Attribute"]


def test_names_that_can_be_mistaken():
    tree = passives.parse_tree(TREE)
    assert passives.confusable_names(tree, "Shimmering") == ["Shimmering Mirage"]
    assert passives.confusable_names(tree, "Shimmering Mirage") == ["Shimmering"]
    assert passives.confusable_names(tree, "Glimmering") == []


@pytest.mark.parametrize(
    "line, condition",
    [
        ("20% increased Evasion Rating if you haven't been Hit Recently", "if you haven't been Hit Recently"),
        ("10% increased Attack Speed while Shapeshifted", "while Shapeshifted"),
        ("30% more damage when on Full Life", "when on Full Life"),
        ("12% increased maximum Energy Shield", ""),
    ],
)
def test_conditions_are_found(line, condition):
    assert passives.condition_of(line) == condition


def test_best_options():
    tree = passives.parse_tree(TREE)
    [option] = passives.best_options(XML, tree, score)
    assert (option.name, option.points, round(option.defence)) == ("Shimmering", 2, 5)
    assert [s.name for s in option.path] == ["Evasion and Energy Shield", "Shimmering"]
    assert option.path[0].stats == ["12% increased Evasion Rating"]
    assert [(c.stat, c.before, c.after) for c in option.changes] == [("Evasion", 500, 650), ("TotalEHP", 1000, 1050)]
    assert option.confusable == ["Shimmering Mirage"]
    assert list(passives.picks([option])) == ["defence"]


@pytest.mark.parametrize("counted", [True, False])
def test_a_condition_is_only_mentioned_when_the_numbers_count_on_it(counted):
    tree = passives.parse_tree(TREE)
    xml = XML.replace("</PathOfBuilding2>", '<Config><ConfigSet id="1"></ConfigSet></Config></PathOfBuilding2>')

    def probe(jobs):
        moved = {"Evasion": 1.0 if counted else 0.0}
        return [moved if "if you haven't" in job_xml else {"Evasion": 0.0} for job_xml, _ in jobs]

    [option] = passives.calculate(xml, tree, score, probe)
    assert option.conditions == (["if you haven't been Hit Recently"] if counted else [])
    assert option.unchecked == []


def test_a_condition_that_cannot_be_checked_is_said_so():
    [option] = passives.calculate(XML, passives.parse_tree(TREE), score, probe=None)  # the build has no config
    assert option.unchecked == ["if you haven't been Hit Recently"] and option.conditions == []


def test_the_cache_is_for_exactly_one_build(tmp_path):
    path = tmp_path / "passives.json"
    assert passives.load_cache(path, XML) is None
    passives.save_cache(path, XML, options())
    assert passives.load_cache(path, XML) == options()
    # the same number of nodes, but other ones
    assert passives.load_cache(path, XML.replace('nodes="1,3,9999"', 'nodes="1,2,3"')) is None


@pytest.mark.parametrize(
    "old", [{"nodes": 3, "options": []}, {"nodes": 3, "options": [{"name": "x"}]}, [], "text", {"format": 2}]
)
def test_an_old_or_damaged_cache_is_calculated_again(tmp_path, old):
    path = tmp_path / "passives.json"
    path.write_text(json.dumps(old), encoding="utf-8")
    assert passives.load_cache(path, XML) is None


@pytest.mark.parametrize(
    "language, expected",
    [
        ("en", ["Best for defence: Shimmering (2 points)", "Take: Test Dodge → Shimmering",
                "Evasion 100 → 150, ES 10 → 20", "Estimated total defence 1000 → 1050",
                "Not to be confused with Shimmering Mirage"]),
        ("es", ["Mejor de defensa: Shimmering (2 puntos)", "Evasión 100 → 150", "Defensa total estimada 1000 → 1050",
                "Shimmering Mirage"]),
    ],
)  # fmt: skip
def test_the_card_in_both_languages(language, expected):
    strings.use(language)
    try:
        label = strings.PASSIVES_DEFENCE
        card = "\n".join(passives.describe(options()[1], label))
    finally:
        strings.use("en")
    for text in expected:
        assert text in card
    assert "20% increased Evasion Rating if you haven't been Hit Recently" in card  # the game's words

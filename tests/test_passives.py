from coach_poe2 import passives
from samples import BUILD_XML


def node(node_id: int, links: list[int], *, notable: bool = False, extra: str = "") -> str:
    connections = "".join(f"\n\t\t\t\t[{i}]={{\n\t\t\t\t\tid={link},\n\t\t\t\t}}," for i, link in enumerate(links, 1))
    flag = "\n\t\t\tisNotable=true," if notable else ""
    return (
        f"\n\t\t[{node_id}]={{\n\t\t\tconnections={{{connections}\n\t\t\t}},{flag}{extra}"
        f'\n\t\t\tname="Node {node_id}",\n\t\t\tstats={{\n\t\t\t\t[1]="stat {node_id}"\n\t\t\t}}\n\t\t}},'
    )


TREE = "return {\n\tnodes={" + "".join(
    (
        node(1, [2, 6]),
        node(2, [4]),
        node(4, [5], notable=True),
        node(5, []),
        node(6, [7], extra="\n\t\t\tisKeystone=true,"),
        node(7, [], notable=True),
        node(3, []),
    )
) + "\n\t}\n}"  # fmt: skip


def test_paths_skip_blocked_nodes():
    tree = passives.parse_tree(TREE)
    assert tree[0][4].notable and tree[0][4].stats == ["stat 4"]
    assert passives.paths_to_notables(tree, {1, 3}) == {4: [2, 4]}
    assert passives.paths_to_notables(tree, {1}, max_points=1) == {}


def test_best_options_and_cache(tmp_path):
    tree = passives.parse_tree(TREE)

    def score(jobs):
        assert 'name="enemyLevel"' not in BUILD_XML
        return [(100.0, 1000.0) if len(nodes) == 3 else (120.0, 1000.0) for _, nodes in jobs]

    [option] = passives.best_options(BUILD_XML.replace('nodes="1,2,3"', 'nodes="1,3,9"'), tree, score)
    assert (option.name, option.points, round(option.damage), option.path) == ("Node 4", 2, 20, ["Node 2"])
    assert passives.load_cache(tmp_path / "missing.json") == (0, [])

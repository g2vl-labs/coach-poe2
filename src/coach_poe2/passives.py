"""Best nearby passive notables per point spent, scored with Path of Building 2.

It takes many calculations, so the app runs it in a process of its own at low priority.
"""

from __future__ import annotations

import collections
import json
import multiprocessing
import re
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from . import build_xml, launch, strings
from ._vendor.path_of_assistant.pob_engine import find_pob2_install, pob_engine
from .engine import base_stats, percent_change
from .files import read_json, write_text
from .jobs import JobPopen

MAX_POINTS = 5
KEPT_OPTIONS = 12
PROCESSES = 3
TIMEOUT_S = 400

Job = tuple[str, frozenset[int]]
Score = tuple[float, float]  # damage per second, effective hit pool


@dataclass(frozen=True)
class Node:
    name: str
    ascendancy: bool
    notable: bool
    blocked: bool  # keystones, class starts, masteries and decorations are never suggested
    stats: list[str]


@dataclass(frozen=True)
class PassiveOption:
    name: str
    points: int
    damage: float
    defence: float
    path: list[str]
    stats: list[str]


Tree = tuple[dict[int, Node], dict[int, set[int]]]


def latest_tree_file(install: Path) -> Path:
    def version(path: Path) -> list[int]:
        return [int(n) for n in re.findall(r"\d+", path.parent.name)] or [0]

    return max(install.glob("TreeData/*/tree.lua"), key=version)


def parse_tree(text: str) -> Tree:
    nodes: dict[int, Node] = {}
    links: dict[int, set[int]] = collections.defaultdict(set)
    for match in re.finditer(r"\n\t\t\[(\d+)\]=\{(.*?)\n\t\t\}", text, re.S):
        node_id, body = int(match[1]), match[2]
        name = re.search(r'\n\t\t\tname="([^"]+)"', body)
        stats = re.search(r"stats=\{(.*?)\}", body, re.S)
        nodes[node_id] = Node(
            name=name[1] if name else "?",
            ascendancy='ascendancyName="' in body,
            notable="isNotable=true" in body,
            blocked=any(mark in body for mark in ("isKeystone=true", "classesStart", "isMastery", "isOnlyImage=true")),
            stats=re.findall(r'"((?:[^"\\]|\\.)*)"', stats[1]) if stats else [],
        )
        connections = re.search(r"connections=\{(.*?)\n\t\t\t\}", body, re.S)
        for other in re.findall(r"id=(\d+)", connections[1]) if connections else ():
            links[node_id].add(int(other))
            links[int(other)].add(node_id)
    return nodes, links


def paths_to_notables(tree: Tree, allocated: set[int], max_points: int = MAX_POINTS) -> dict[int, list[int]]:
    """Notable -> nodes to allocate (in order) to reach it, for those within ``max_points``."""
    nodes, links = tree
    start = {n for n in allocated if n in nodes and not nodes[n].ascendancy}
    previous: dict[int, int | None] = dict.fromkeys(start)
    distance = dict.fromkeys(start, 0)
    pending = collections.deque(sorted(start))
    while pending:
        current = pending.popleft()
        if distance[current] == max_points:
            continue
        for other in sorted(links.get(current, ())):
            if other in previous or other not in nodes or nodes[other].ascendancy or nodes[other].blocked:
                continue
            previous[other], distance[other] = current, distance[current] + 1
            pending.append(other)

    paths = {}
    for target in previous:
        if target in start or not nodes[target].notable:
            continue
        path, step = [], target
        while step not in start:
            path.append(step)
            step = previous[step]  # type: ignore[assignment]
        paths[target] = path[::-1]
    return paths


def _score(job: Job) -> Score:
    xml, nodes = job
    stats = base_stats(pob_engine, build_xml.with_nodes(xml, set(nodes)))
    return stats.get("CombinedDPS") or 0, stats["TotalEHP"]


def _score_in_parallel(jobs: list[Job]) -> list[Score]:
    with multiprocessing.Pool(PROCESSES) as pool:
        return pool.map(_score, jobs, chunksize=6)


def best_options(
    xml: str, tree: Tree, score: Callable[[list[Job]], Iterable[Score]] = _score_in_parallel
) -> list[PassiveOption]:
    nodes = tree[0]
    allocated = build_xml.allocated_nodes(xml)
    enemy = build_xml.with_campaign_enemy(xml)
    paths = paths_to_notables(tree, allocated)
    jobs = [(enemy, frozenset(allocated))] + [(enemy, frozenset(allocated | set(p))) for p in paths.values()]
    (damage, defence), *scores = score(jobs)
    options = [
        PassiveOption(
            name=nodes[target].name,
            points=len(path),
            damage=percent_change(damage, new_damage),
            defence=percent_change(defence, new_defence),
            path=[nodes[n].name for n in path[:-1]],
            stats=nodes[target].stats,
        )
        for (target, path), (new_damage, new_defence) in zip(paths.items(), scores, strict=True)
    ]
    return sorted(options, key=lambda o: -(o.damage + o.defence) / o.points)


def run(build_path: Path, output_path: Path) -> None:
    """Entry point of the background process."""
    install = find_pob2_install()
    if not install:
        raise RuntimeError("Path of Building 2 is not installed")
    xml = build_path.read_text(encoding="utf-8")
    tree = parse_tree(latest_tree_file(install).read_text(encoding="utf-8"))
    try:
        options = best_options(xml, tree)[:KEPT_OPTIONS]
    finally:
        pob_engine.shutdown()
    cache = {"nodes": len(build_xml.allocated_nodes(xml)), "options": [asdict(o) for o in options]}
    write_text(output_path, json.dumps(cache, ensure_ascii=False))


def run_in_background_process(build_path: Path, output_path: Path) -> None:
    """``run`` in a new process at below-normal priority, so the game keeps the CPU. Blocks until it ends."""
    command, environment = launch.self_command(launch.PASSIVES_FLAG, str(build_path), str(output_path))
    process = JobPopen(
        command,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
    )
    try:
        _, errors = process.communicate(timeout=TIMEOUT_S)
    finally:
        process.end_tree()  # its pool workers and their PoBs too
    if process.returncode != 0:
        raise RuntimeError(errors.decode("utf-8", "replace")[-1500:] or f"exit code {process.returncode}")


def describe(options: list[PassiveOption]) -> list[str]:
    """The best option per point for damage and for defence."""
    lines = []
    for kind, attribute in ((strings.PASSIVES_DAMAGE, "damage"), (strings.PASSIVES_DEFENCE, "defence")):
        best = max(options, key=lambda o: getattr(o, attribute) / o.points)
        lines.append(
            strings.PASSIVES_OPTION.format(
                kind=kind,
                name=best.name,
                points=best.points,
                s="s" if best.points > 1 else "",
                damage=best.damage,
                defence=best.defence,
            )  # fmt: skip
        )
    return lines


def load_cache(path: Path) -> tuple[int, list[PassiveOption]]:
    """(allocated nodes when it was calculated, options); (0, []) when there is nothing usable."""
    data = read_json(path, {})
    try:
        return data["nodes"], [PassiveOption(**option) for option in data["options"]]
    except (KeyError, TypeError):
        return 0, []

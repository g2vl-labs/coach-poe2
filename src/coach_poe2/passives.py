"""The passive tree: what is taken, and which nearby notables are worth their points.

Scoring takes many Path of Building 2 calculations, so the app runs it in a process of its own at
low priority and keeps the result, tied to the exact build it was calculated for.
"""

from __future__ import annotations

import collections
import functools
import hashlib
import json
import multiprocessing
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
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
CACHE_FORMAT = 2
KINDS = ("damage", "defence")

# Statistic in Path of Building -> name of its text, in the order the cards list them
STATS = {
    "Evasion": "STAT_EVASION",
    "EnergyShield": "STAT_ENERGY_SHIELD",
    "Life": "STAT_LIFE",
    "Mana": "STAT_MANA",
    "Armour": "STAT_ARMOUR",
    "FireResist": "STAT_FIRE_RESIST",
    "ColdResist": "STAT_COLD_RESIST",
    "LightningResist": "STAT_LIGHTNING_RESIST",
    "ChaosResist": "STAT_CHAOS_RESIST",
    "CombinedDPS": "STAT_DPS",
    "TotalEHP": "STAT_TOTAL_DEFENCE",
}
_OWN_LINE = ("CombinedDPS", "TotalEHP")

_CONDITION_RE = re.compile(r"\b(?:if|while|when|whenever|during|against|on Full|on Low)\b.*", re.IGNORECASE)

Job = tuple[str, frozenset[int]]
Score = dict[str, float]
Scorer = Callable[[list[Job]], Sequence[Score]]


@dataclass(frozen=True)
class Node:
    name: str
    ascendancy: bool
    notable: bool
    blocked: bool  # keystones, class starts, masteries and decorations are never suggested
    stats: list[str]
    keystone: bool = False


@dataclass(frozen=True)
class Step:
    name: str
    stats: list[str]  # the game's own text, in English


@dataclass(frozen=True)
class Change:
    stat: str
    before: float
    after: float


@dataclass(frozen=True)
class PassiveOption:
    path: list[Step]  # every node to take, in order; the notable is the last one
    damage: float  # percent
    defence: float  # percent of Path of Building's estimated total defence
    changes: list[Change] = field(default_factory=list)
    confusable: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)  # the numbers count on these
    unchecked: list[str] = field(default_factory=list)  # conditions nobody could check

    @property
    def name(self) -> str:
        return self.path[-1].name

    @property
    def points(self) -> int:
        return len(self.path)


Tree = tuple[dict[int, Node], dict[int, set[int]]]


# --- the tree -----------------------------------------------------------------
def tree_file(install: Path, xml: str = "") -> Path:
    """The tree of the version the build uses, or the newest one."""
    wanted = build_xml.tree_version(xml) if xml else ""
    if re.fullmatch(r"\w+", wanted) and (path := install / "TreeData" / wanted / "tree.lua").is_file():
        return path

    def version(path: Path) -> list[int]:
        return [int(n) for n in re.findall(r"\d+", path.parent.name)] or [0]

    return max(install.glob("TreeData/*/tree.lua"), key=version)


def parse_tree(text: str) -> Tree:
    nodes: dict[int, Node] = {}
    links: dict[int, set[int]] = collections.defaultdict(set)
    for match in re.finditer(r"\n\t\t\[(\d+)\]=\{(.*?)\n\t\t\}", text, re.S):
        node_id, body = int(match[1]), match[2]
        name = re.search(r'\n\t\t\tname="([^"]+)"', body)
        # The node's own lines only: the choices some nodes offer carry theirs one level deeper
        stats = re.search(r"\n\t\t\tstats=\{(.*?)\n\t\t\t\}", body, re.S)
        lines = re.findall(r'"((?:[^"\\]|\\.)*)"', stats[1]) if stats else []
        keystone = "isKeystone=true" in body
        nodes[node_id] = Node(
            name=name[1] if name else "?",
            ascendancy='ascendancyName="' in body,
            notable="isNotable=true" in body,
            blocked=keystone or any(mark in body for mark in ("classesStart", "isMastery", "isOnlyImage=true")),
            stats=[" ".join(line.replace("\\n", " ").replace('\\"', '"').split()) for line in lines],
            keystone=keystone,
        )
        connections = re.search(r"connections=\{(.*?)\n\t\t\t\}", body, re.S)
        for other in re.findall(r"id=(\d+)", connections[1]) if connections else ():
            links[node_id].add(int(other))
            links[int(other)].add(node_id)
    return nodes, links


@functools.lru_cache(maxsize=2)
def _parsed(path: Path, _modified: int) -> Tree:
    return parse_tree(path.read_text(encoding="utf-8"))


def taken_passives(xml: str, tree: Tree | None = None) -> list[Node]:
    """Ascendancy nodes, keystones and notables the build already has, with their text."""
    if tree is None:
        install = find_pob2_install()
        if not install:
            return []
        path = tree_file(install, xml)
        tree = _parsed(path, path.stat().st_mtime_ns)
    nodes = tree[0]
    taken = [nodes[n] for n in build_xml.allocated_nodes(xml) if n in nodes]
    worth = [node for node in taken if node.stats and (node.ascendancy or node.keystone or node.notable)]
    return sorted(worth, key=lambda node: (not node.ascendancy, not node.keystone, node.name))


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


def confusable_names(tree: Tree, name: str) -> list[str]:
    """Other notables or keystones whose name contains this one, or the other way round."""

    def contains(longer: str, shorter: str) -> bool:
        return re.search(r"\b" + re.escape(shorter), longer, re.IGNORECASE) is not None

    others = {node.name for node in tree[0].values() if (node.notable or node.keystone) and node.name != name}
    return sorted(other for other in others if contains(other, name) or contains(name, other))[:3]


def condition_of(line: str) -> str:
    """The "if ..." / "while ..." part of a stat line, or "" when it always applies."""
    match = _CONDITION_RE.search(line)
    return match[0] if match else ""


# --- scoring --------------------------------------------------------------------
def _score(job: Job) -> Score:
    xml, nodes = job
    stats = base_stats(pob_engine, build_xml.with_nodes(xml, set(nodes)))
    return {key: stats.get(key) or 0 for key in STATS}


def _score_in_parallel(jobs: list[Job]) -> list[Score]:
    with multiprocessing.Pool(PROCESSES) as pool:
        return pool.map(_score, jobs, chunksize=6)


def _score_here(jobs: list[Job]) -> list[Score]:
    return [_score(job) for job in jobs]


def best_options(xml: str, tree: Tree, score: Scorer = _score_in_parallel) -> list[PassiveOption]:
    nodes = tree[0]
    allocated = build_xml.allocated_nodes(xml)
    enemy = build_xml.with_campaign_enemy(xml)
    paths = paths_to_notables(tree, allocated)
    jobs = [(enemy, frozenset(allocated))] + [(enemy, frozenset(allocated | set(p))) for p in paths.values()]
    base, *scores = score(jobs)
    options = [
        PassiveOption(
            path=[Step(nodes[n].name, nodes[n].stats) for n in path],
            damage=percent_change(base.get("CombinedDPS", 0), after.get("CombinedDPS", 0)),
            defence=percent_change(base.get("TotalEHP", 0), after.get("TotalEHP", 0)),
            changes=[
                Change(key, base.get(key, 0), after.get(key, 0))
                for key in STATS
                if round(base.get(key, 0)) != round(after.get(key, 0))
            ],
            confusable=confusable_names(tree, nodes[target].name),
        )
        for (target, path), after in zip(paths.items(), scores, strict=True)
    ]
    return sorted(options, key=lambda o: -(o.damage + o.defence) / o.points)


def picks(options: Sequence[PassiveOption]) -> dict[str, PassiveOption]:
    """The best option per point for damage and for defence, leaving out what gains nothing."""
    found = {}
    for kind in KINDS:
        best = max(options, key=lambda o: getattr(o, kind) / o.points, default=None)
        if best and getattr(best, kind) > 0.05:
            found[kind] = best
    return found


def with_conditions(option: PassiveOption, xml: str, tree: Tree, score: Scorer = _score_here) -> PassiveOption:
    """Find out which of the option's conditions Path of Building's numbers take for granted.

    The line is added once more to the build as a custom modifier: if the numbers move, Path of
    Building is counting that condition as true.
    """
    lines = {line: condition_of(line) for step in option.path for line in step.stats if condition_of(line)}
    if not lines:
        return option
    allocated = build_xml.allocated_nodes(xml)
    wanted = {step.name for step in option.path}
    path = next(
        (p for target, p in paths_to_notables(tree, allocated).items() if tree[0][target].name == option.name
         and {tree[0][n].name for n in p} == wanted),
        [],
    )  # fmt: skip
    after = frozenset(allocated | set(path))
    enemy = build_xml.with_campaign_enemy(xml)
    control = build_xml.with_custom_modifier(enemy, "")
    if control is None:
        return replace(option, unchecked=sorted(set(lines.values())))
    jobs = [(control, after)] + [(build_xml.with_custom_modifier(enemy, line), after) for line in lines]
    base, *probes = score(jobs)
    counted = [
        condition
        for condition, probe in zip(lines.values(), probes, strict=True)
        if any(abs(probe.get(key, 0) - base.get(key, 0)) > 0.01 for key in STATS)
    ]
    return replace(option, conditions=sorted(set(counted)))


def calculate(
    xml: str, tree: Tree, score: Scorer = _score_in_parallel, probe: Scorer = _score_here
) -> list[PassiveOption]:
    """What gets cached: the best options, always including the two the card shows."""
    options = best_options(xml, tree, score)
    chosen = picks(options)
    kept = options[:KEPT_OPTIONS]
    kept += [o for o in chosen.values() if o not in kept]
    checked = {o.name: with_conditions(o, xml, tree, probe) for o in chosen.values()}
    return [checked.get(o.name, o) for o in kept]


# --- the cache ----------------------------------------------------------------
def _build_key(xml: str) -> str:
    return hashlib.sha256(xml.encode("utf-8")).hexdigest()


def save_cache(path: Path, xml: str, options: Sequence[PassiveOption]) -> None:
    data = {"format": CACHE_FORMAT, "build": _build_key(xml), "options": [asdict(o) for o in options]}
    write_text(path, json.dumps(data, ensure_ascii=False))


def load_cache(path: Path, xml: str) -> list[PassiveOption] | None:
    """The options calculated for exactly this build, or None when they have to be calculated."""
    data = read_json(path)
    try:
        if data["format"] != CACHE_FORMAT or data["build"] != _build_key(xml):
            return None
        return [
            PassiveOption(
                **{
                    **option,
                    "path": [Step(**step) for step in option["path"]],
                    "changes": [Change(**change) for change in option["changes"]],
                }
            )
            for option in data["options"]
        ]
    except (KeyError, TypeError):
        return None


# --- the background process -----------------------------------------------------
def run(build_path: Path, output_path: Path) -> None:
    """Entry point of the background process."""
    install = find_pob2_install()
    if not install:
        raise RuntimeError("Path of Building 2 is not installed")
    xml = build_path.read_text(encoding="utf-8")
    tree = parse_tree(tree_file(install, xml).read_text(encoding="utf-8"))
    try:
        options = calculate(xml, tree)
    finally:
        pob_engine.shutdown()
    save_cache(output_path, xml, options)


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


# --- the texts ------------------------------------------------------------------
def changes_text(option: PassiveOption) -> list[str]:
    """ "Evasion 3125 → 3643, ES 112 → 121", then damage and total defence on their own lines."""

    def value(change: Change) -> str:
        return f"{getattr(strings, STATS[change.stat])} {change.before:.0f} → {change.after:.0f}"

    together = ", ".join(value(c) for c in option.changes if c.stat not in _OWN_LINE)
    lines = [together] if together else []
    return lines + [value(c) for c in option.changes if c.stat in _OWN_LINE]


def describe(option: PassiveOption, kind_label: str) -> list[str]:
    """The card of one option: what to take, what the notable says and what changes."""
    lines = [
        strings.PASSIVES_HEADING.format(
            kind=kind_label, name=option.name, points=option.points, s="s" if option.points > 1 else ""
        ),
        strings.PASSIVES_TAKE.format(path=" → ".join(step.name for step in option.path)),
        strings.PASSIVES_SAYS.format(name=option.name),
        *(f"· {line}" for line in option.path[-1].stats),
        *(strings.PASSIVES_CONDITION.format(condition=c) for c in option.conditions),
        *(strings.PASSIVES_UNCHECKED.format(condition=c) for c in option.unchecked),
        strings.PASSIVES_CHANGES,
        *(changes_text(option) or [strings.PASSIVES_NO_CHANGES]),
    ]
    if option.confusable:
        lines.append(strings.PASSIVES_CONFUSABLE.format(names=", ".join(option.confusable)))
    return lines

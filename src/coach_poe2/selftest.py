"""``--self-test <build.xml> [result.json]``: check an installation without showing any window.

Useful for support: it says whether Path of Building, the background processes, the trade
filter list and the window toolkit work on this PC. The assistant is not asked anything.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import __version__, build_xml, launch, market, passives, window
from ._vendor.path_of_assistant.pob_engine import find_pob2_install, pob_engine
from .assistants import create_assistants
from .build_store import BuildStore
from .engine import Analyzer
from .files import write_text
from .settings import DEFAULT_LEAGUE, SettingsStore
from .trade_stats import TradeStats
from .tray import Tray

SAMPLE_ITEM = """Item Class: Rings
Rarity: Rare
Sample Band
Iron Ring
--------
Item Level: 70
--------
+90 to maximum Life
+20% to Fire Resistance
+25% to Cold Resistance
"""


def _check(report: dict[str, Any], name: str, test: Callable[[], dict[str, Any]]) -> None:
    started = time.monotonic()
    try:
        result = {"ok": True, **test()}
    except Exception as error:
        result = {"ok": False, "error": f"{type(error).__name__}: {error}"}
    result["seconds"] = round(time.monotonic() - started, 1)
    report[name] = result


def _engine(build: Path) -> dict[str, Any]:
    store = BuildStore(build.parent)
    analyzer = Analyzer(store, pob_engine)
    level = build_xml.level_of(store.read())
    verdicts = analyzer.compare(SAMPLE_ITEM, level)
    if not verdicts or not verdicts[0].slot:
        raise RuntimeError(f"no comparison: {[v.detail for v in verdicts]} {pob_engine.last_error}")
    return {
        "level": level,
        "main_skill": analyzer.main_skill(store.read()),
        "verdicts": [{"slot": v.slot, "rating": v.rating.name, "detail": v.detail} for v in verdicts],
    }


def _passives(build: Path, output: Path) -> dict[str, Any]:
    passives.run_in_background_process(build, output)
    options = passives.load_cache(output, build.read_text(encoding="utf-8"))
    if not options:
        raise RuntimeError("no passive options")
    best = options[0]
    return {"options": len(options), "best": {"name": best.name, "points": best.points}}


def _market() -> dict[str, Any]:
    install = find_pob2_install()
    stats = TradeStats.from_pob(install) if install else None
    if stats is None:
        raise RuntimeError("TradeSiteStats.lua was not found")
    search = market.build_search(SAMPLE_ITEM, stats, DEFAULT_LEAGUE)
    return {"stats": len(stats), "searched": search.searched, "ignored": search.ignored}


def _window() -> dict[str, Any]:
    nothing = lambda: None  # noqa: E731
    overlay = window.OverlayWindow(window.Actions(nothing, nothing, nothing, lambda _: None, lambda: ()), lambda: False)
    try:
        overlay.show("test", ["test"])
        overlay.root.withdraw()
        icon = launch.resource("assets", "icon.ico")
        tray = Tray(nothing, nothing, "CoachPoE2SelfTest", icon, visible=False)
        tray.remove()
        return {"tk": overlay.root.tk.call("info", "patchlevel"), "icon": icon.is_file()}
    finally:
        overlay.root.destroy()


def run(build: Path, output: Path | None = None) -> int:
    store = SettingsStore()
    output = output or store.home / "selftest.json"
    install = find_pob2_install()
    report: dict[str, Any] = {
        "version": __version__,
        "frozen": bool(getattr(sys, "frozen", False)),
        "path_of_building": str(install).replace(str(Path.home()), "~") if install else None,
    }
    with tempfile.TemporaryDirectory(prefix="coach-poe2-selftest-", ignore_cleanup_errors=True) as scratch:
        copy = Path(scratch) / "actual.xml"
        try:
            shutil.copyfile(build, copy)
        except OSError as error:
            report["build"] = {"ok": False, "error": str(error)}
        _check(report, "engine", lambda: _engine(copy))
        _check(report, "passives", lambda: _passives(copy, Path(scratch) / "passives.json"))
        pob_engine.shutdown()
    _check(report, "market", _market)
    _check(report, "window", _window)
    report["assistants"] = {a.name: a.is_installed() for a in create_assistants("auto", "")}
    report["ok"] = all(report[name]["ok"] for name in ("engine", "passives", "market", "window"))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    write_text(output, text + "\n")
    print(text)
    return 0 if report["ok"] else 1

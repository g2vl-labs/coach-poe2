"""Starting another copy of this program, from source or from the frozen executable."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PASSIVES_FLAG = "--passives"


def self_command(*arguments: str) -> tuple[list[str], dict[str, str]]:
    """(command, environment) that runs this application again with ``arguments``."""
    environment = dict(os.environ)
    if getattr(sys, "frozen", False):
        return [sys.executable, *arguments], environment
    interpreter = Path(sys.executable)
    if interpreter.stem.lower() == "pythonw":
        interpreter = interpreter.with_name("python.exe")
    source = str(Path(__file__).resolve().parents[1])
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [source, environment.get("PYTHONPATH")]))
    return [str(interpreter), "-X", "utf8", "-m", "coach_poe2", *arguments], environment


def resource(*parts: str) -> Path:
    """A file shipped with the application, such as the icon."""
    root = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]  # type: ignore[attr-defined]
    return root.joinpath(*parts)

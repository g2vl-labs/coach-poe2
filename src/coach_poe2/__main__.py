"""Command line entry: the overlay, or one of the helper processes it starts."""

from __future__ import annotations

import multiprocessing
import sys
import traceback
from pathlib import Path

from .win32 import attach_std_streams

_HELPERS = ("--pob-worker", "--passives", "--self-test")


def _helper(flag: str, arguments: list[str]) -> int:
    if flag == "--pob-worker":
        from ._vendor.path_of_assistant.pob_engine import worker

        return worker.main(arguments[0])
    if flag == "--passives":
        from . import passives

        passives.run(Path(arguments[0]), Path(arguments[1]))
        return 0
    from . import selftest

    output = Path(arguments[1]) if len(arguments) > 1 else None
    return selftest.run(Path(arguments[0]), output)


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()
    arguments = sys.argv[1:] if argv is None else argv
    if arguments and arguments[0] in _HELPERS:
        attach_std_streams()
        try:
            return _helper(arguments[0], arguments[1:])
        except Exception:  # a windowed executable would otherwise show an error box
            traceback.print_exc()
            return 1
    from . import app

    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())

"""The overlay end to end with everything outside it faked. See app_scenario.py."""

import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("mode", ["normal", "broken"])
def test_overlay(tmp_path, mode):
    scenario = Path(__file__).with_name("app_scenario.py")
    finished = subprocess.run(
        [sys.executable, "-X", "utf8", str(scenario), str(tmp_path), mode],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=120,
        check=False,
    )
    assert finished.returncode == 0, finished.stdout + finished.stderr
    assert "scenario ok" in finished.stdout

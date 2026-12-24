"""With real processes: what the coach starts must not survive it, what the player opens must."""

import os
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest
import win32api
import win32con
import win32event

from coach_poe2.jobs import JobPopen

SOURCE = str(Path(__file__).resolve().parents[1] / "src")
# The interpreter itself: a virtual environment's python.exe is a launcher with a child of its own
PYTHON = getattr(sys, "_base_executable", sys.executable)

# A child that starts a grandchild, says both ids, and waits
CHILD = """
import os, subprocess, sys, time
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(os.getpid(), grandchild.pid, flush=True)
time.sleep(60)
"""
# Stands for the coach: one child in a job and one plain process, like the browser
COACH = """
import site, subprocess, sys, time
sys.path.insert(0, sys.argv[1])
site.addsitedir(sys.argv[2])  # also reads pywin32's .pth file
from coach_poe2.jobs import JobPopen
child = JobPopen([sys.executable, "-c", CHILD], stdout=subprocess.PIPE, text=True)
plain = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(child.stdout.readline().strip(), plain.pid, flush=True)
time.sleep(60)
"""


def watch(pid: int):
    """A handle taken while the process is alive, so a reused id cannot mislead the test."""
    return win32api.OpenProcess(win32con.SYNCHRONIZE | win32con.PROCESS_TERMINATE, False, pid)


def ended(handle, seconds: float = 10) -> bool:
    return win32event.WaitForSingleObject(handle, int(seconds * 1000)) == win32event.WAIT_OBJECT_0


def coach_command() -> list[str]:
    packages = sysconfig.get_path("purelib")
    return [PYTHON, "-c", f"CHILD = {CHILD!r}\n{COACH}", SOURCE, packages]


@pytest.mark.parametrize("inside_another_job", [False, True])
def test_children_die_with_the_coach_but_the_browser_stays(inside_another_job):
    start = JobPopen if inside_another_job else subprocess.Popen
    coach = start(coach_command(), stdout=subprocess.PIPE, text=True, env=dict(os.environ))
    handles = []
    try:
        handles = [watch(int(pid)) for pid in coach.stdout.readline().split()]
        child, grandchild, browser = handles
        assert not ended(child, 0) and not ended(grandchild, 0)
        coach.kill()  # no chance to clean anything up
        assert ended(child) and ended(grandchild)
        assert not ended(browser, 1)
    finally:
        coach.kill()
        for handle in handles:
            if not ended(handle, 0):
                win32api.TerminateProcess(handle, 0)


def test_end_tree_kills_the_grandchildren():
    child = JobPopen([PYTHON, "-c", CHILD], stdout=subprocess.PIPE, text=True)
    handles = []
    try:
        handles = [watch(int(pid)) for pid in child.stdout.readline().split()]
        child.end_tree()
        assert all(ended(handle) for handle in handles)
    finally:
        child.end_tree()

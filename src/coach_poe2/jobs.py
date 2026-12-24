"""Child processes that never outlive this program.

Each child gets a Windows job object of its own, and only this process holds its handle. When this
process ends, however it ends, Windows closes the handle and kills the child and everything it
started. This program itself is in none of those jobs, so what it opens for the player (the browser
behind "Precio") stays open.
"""

from __future__ import annotations

import ctypes
import logging
import subprocess
from collections.abc import Sequence
from ctypes import wintypes
from typing import Any

import pywintypes
import win32api
import win32con
import win32job

logger = logging.getLogger(__name__)

_CREATE_SUSPENDED = 0x00000004
_PROCESS_SUSPEND_RESUME = 0x0800
_resume_process = ctypes.WinDLL("ntdll").NtResumeProcess
_resume_process.argtypes = [wintypes.HANDLE]
_resume_process.restype = wintypes.LONG


class JobPopen(subprocess.Popen):
    """``subprocess.Popen`` whose whole process tree dies with this program."""

    def __init__(self, args: Sequence[str], *, creationflags: int = 0, **options: Any) -> None:
        self._job = None
        # Suspended until it is in the job, so it cannot start anything that would escape it
        super().__init__(args, creationflags=creationflags | _CREATE_SUSPENDED, **options)
        try:
            self._adopt()
        except BaseException:
            self.kill()  # never leave a frozen process behind
            raise

    def _adopt(self) -> None:
        access = win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE | _PROCESS_SUSPEND_RESUME
        process = win32api.OpenProcess(access, False, self.pid)
        try:
            try:
                job = win32job.CreateJobObject(None, "")
                limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
                limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
                win32job.AssignProcessToJobObject(job, process)
                self._job = job
            except pywintypes.error as error:  # an outer job that forbids nesting: run without the guarantee
                logger.warning("could not put a child process in a job: %s", error)
            if _resume_process(int(process)) != 0:
                raise OSError("could not start the child process")
        finally:
            process.Close()

    def end_tree(self) -> None:
        """Kill the child, if it is still running, and everything it started."""
        job, self._job = self._job, None
        if job is not None:
            win32job.TerminateJobObject(job, 1)
            job.Close()
        if self.poll() is None:
            self.kill()

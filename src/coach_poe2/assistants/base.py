"""An assistant is a command line program the player already has, signed in with their own account.

No API key is ever used, and the program gets no tools: it only answers.
"""

from __future__ import annotations

import abc
import contextlib
import os
import subprocess
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from typing import IO

from .. import strings
from ..jobs import JobPopen
from ..win32 import system_dll_search

TIMEOUT_S = 90.0
WEB_TIMEOUT_S = 150.0  # looking things up takes longer
_KEY_PREFIXES = ("ANTHROPIC_", "CLAUDE", "OPENAI_")
_KEY_NAMES = ("CODEX_API_KEY", "CODEX_ACCESS_TOKEN")


@dataclass(frozen=True)
class Answer:
    ok: bool
    text: str
    auth_error: bool = False


@dataclass(frozen=True)
class Finished:
    returncode: int
    stdout: str
    stderr: str


def subscription_env() -> dict[str, str]:
    """The environment without keys or tokens, so only the player's sign-in is used."""
    return {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith(_KEY_PREFIXES) and name.upper() not in _KEY_NAMES
    }


def signed_out() -> Answer:
    return Answer(False, strings.ASSISTANT_SIGNED_OUT, auth_error=True)


def failed(detail: str) -> Answer:
    return Answer(False, strings.ASSISTANT_NO_ANSWER.format(detail=detail.strip()[:200] or strings.ASSISTANT_NO_DETAIL))


def _feed(pipe: IO[str], text: str) -> None:
    # The program may end without reading everything: its exit code and output tell what happened
    with contextlib.suppress(OSError, ValueError), pipe:
        pipe.write(text)


def run(command: Sequence[str], text: str, cwd: str, timeout: float) -> Finished:
    """Run a command line program without a window, feeding ``text`` on stdin."""
    with system_dll_search():
        process = JobPopen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=subscription_env(),
            cwd=cwd,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    # Fed from a thread: on Windows, writing to a program that does not read blocks outside any timeout
    pipe, process.stdin = process.stdin, None
    threading.Thread(target=_feed, args=(pipe, text), daemon=True).start()
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.end_tree()  # a .cmd shim has children, and the pipes stay open while any of them lives
        with contextlib.suppress(OSError, ValueError, subprocess.TimeoutExpired):
            process.communicate(timeout=5)
        raise
    finally:
        process.end_tree()
    return Finished(process.returncode, stdout or "", stderr or "")


class Assistant(abc.ABC):
    name: str
    can_search = False  # whether this assistant can be given web search, and only web search

    def __init__(self, model: str = "", web: bool = True) -> None:
        self.model = model
        self.web = web

    @property
    def searches(self) -> bool:
        return self.can_search and self.web

    @abc.abstractmethod
    def executable(self) -> str | None:
        """Path of the program, or None when it is not installed."""

    def is_installed(self) -> bool:
        return self.executable() is not None

    def ask(self, prompt: str, timeout: float | None = None) -> Answer:
        timeout = timeout or (WEB_TIMEOUT_S if self.searches else TIMEOUT_S)
        program = self.executable()
        if not program:
            return Answer(False, strings.ASSISTANT_NOT_FOUND)
        try:
            return self._ask(program, prompt, timeout)
        except subprocess.TimeoutExpired:
            return Answer(False, strings.ASSISTANT_TIMEOUT)
        except FileNotFoundError:
            return Answer(False, strings.ASSISTANT_NOT_FOUND)
        except OSError as error:
            return failed(str(error))

    @abc.abstractmethod
    def _ask(self, program: str, prompt: str, timeout: float) -> Answer: ...

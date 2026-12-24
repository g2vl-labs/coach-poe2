"""Claude, through the official ``claude`` program."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

from .. import strings
from .base import Answer, Assistant, failed, run, signed_out

DEFAULT_MODEL = "sonnet"
_AUTH_RE = re.compile(
    r"not logged in|/login|authentication_error|invalid (api key|bearer token)|oauth token|401 ", re.IGNORECASE
)


class Claude(Assistant):
    name = "Claude"

    def executable(self) -> str | None:
        fallback = Path.home() / ".local" / "bin" / "claude.exe"
        return shutil.which("claude") or (str(fallback) if fallback.is_file() else None)

    def _ask(self, program: str, prompt: str, timeout: float) -> Answer:
        system = strings.SYSTEM_PROMPT
        if program.lower().endswith((".cmd", ".bat")):
            system = system.replace("\n", " ")  # cmd.exe cuts an argument at a line break
        result = run(
            [
                program,
                "-p",
                "--safe-mode",
                "--tools",
                "",
                "--strict-mcp-config",
                "--no-session-persistence",
                "--model",
                self.model or DEFAULT_MODEL,
                "--effort",
                "low",
                "--system-prompt",
                system,
                "--output-format",
                "json",
            ],  # fmt: skip
            prompt,
            tempfile.gettempdir(),
            timeout,
        )
        try:
            data = json.loads(result.stdout)
            text = str(data.get("result") or "").strip()
        except (ValueError, AttributeError):
            detail = result.stderr or result.stdout
            return signed_out() if _AUTH_RE.search(detail) else failed(detail)
        if data.get("is_error"):
            if data.get("api_error_status") in (401, 403) or _AUTH_RE.search(text):
                return signed_out()
            return Answer(False, text or strings.ASSISTANT_EMPTY)
        return Answer(True, text or strings.ASSISTANT_EMPTY)

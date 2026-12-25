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
# The game sites it may open. The program itself also lets through a few technical documentation sites,
# such as docs.python.org, whatever is allowed here. Not pathofexile.com: its internal trade interface lives there.
WEB_DOMAINS = ("poe2db.tw", "poe2wiki.net", "www.poe2wiki.net", "maxroll.gg")
_AUTH_RE = re.compile(
    r"not logged in|/login|authentication_error|invalid (api key|bearer token)|oauth token|401 ", re.IGNORECASE
)


def _tool_flags(web: bool) -> list[str]:
    if not web:
        return ["--tools", ""]
    allowed = ",".join(["WebSearch", *(f"WebFetch(domain:{domain})" for domain in WEB_DOMAINS)])
    # The player's own settings must not widen this: they are not loaded, and whatever is not allowed
    # here is refused without asking
    return ["--tools", "WebSearch,WebFetch", "--allowedTools", allowed,
            "--permission-mode", "dontAsk", "--setting-sources", ""]  # fmt: skip


class Claude(Assistant):
    name = "Claude"
    can_search = True

    def executable(self) -> str | None:
        fallback = Path.home() / ".local" / "bin" / "claude.exe"
        return shutil.which("claude") or (str(fallback) if fallback.is_file() else None)

    def _ask(self, program: str, prompt: str, timeout: float) -> Answer:
        system = strings.SYSTEM_PROMPT_WEB if self.web else strings.SYSTEM_PROMPT
        if program.lower().endswith((".cmd", ".bat")):
            # cmd.exe cuts an argument at a line break, and a quote inside one breaks the rest of the line
            system = system.replace("\n", " ").replace('"', "'")
        result = run(
            [
                program,
                "-p",
                "--safe-mode",
                *_tool_flags(self.web),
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

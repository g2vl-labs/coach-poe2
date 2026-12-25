"""Codex, through the official ``codex`` program signed in with ChatGPT."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from .. import strings
from .base import Answer, Assistant, failed, run, signed_out

# Every tool it could use. Only the ones the installed version knows about are turned off.
_TOOL_FEATURES = (
    "shell_tool", "unified_exec", "apps", "plugins", "hooks", "multi_agent",
    "browser_use", "computer_use", "image_generation", "view_image",
)  # fmt: skip
_AUTH_RE = re.compile(
    r"not logged in|access token|refresh token|sign in again|401 unauthorized|please log ?in", re.IGNORECASE
)
_FEATURES_TIMEOUT_S = 20.0


class Codex(Assistant):
    name = "Codex"

    def __init__(self, model: str = "", web: bool = True) -> None:
        super().__init__(model, web)
        self._features: set[str] | None = None

    def executable(self) -> str | None:
        return shutil.which("codex")

    def _known_features(self, program: str, folder: str) -> set[str] | None:
        """The feature names this version knows, or None when it does not say."""
        if self._features is None:
            listed = run([program, "features", "list"], "", folder, _FEATURES_TIMEOUT_S)
            names = {line.split()[0] for line in listed.stdout.splitlines() if line.strip()}
            if listed.returncode == 0 and names:
                self._features = names
        return self._features

    def command(self, program: str, output: Path, features: set[str]) -> list[str]:
        # The -c values go unquoted: codex reads them as text, and a .cmd shim would mangle quotes
        command = [
            program, "exec", "-", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
            "--ignore-user-config", "--ignore-rules", "-o", str(output),
            "-c", "web_search=disabled", "-c", "forced_login_method=chatgpt",
        ]  # fmt: skip
        if self.model:
            command += ["-m", self.model]
        for feature in _TOOL_FEATURES:
            if feature in features:
                command += ["--disable", feature]
        return command

    def _ask(self, program: str, prompt: str, timeout: float) -> Answer:
        with tempfile.TemporaryDirectory(prefix="coach-poe2-", ignore_cleanup_errors=True) as scratch:
            work = Path(scratch) / "work"  # empty folder it runs in
            work.mkdir()
            output = Path(scratch) / "answer.txt"
            features = self._known_features(program, str(work))
            if features is None:  # without the list its tools cannot be switched off: do not ask
                return Answer(False, strings.ASSISTANT_TOOLS_UNKNOWN)
            result = run(
                self.command(program, output, features),
                f"{strings.SYSTEM_PROMPT}\n\n{prompt}",
                str(work),
                timeout,
            )
            if result.returncode != 0:
                if _AUTH_RE.search(result.stderr + result.stdout):
                    return signed_out()
                return failed(_last_error(result.stderr or result.stdout))
            text = output.read_text(encoding="utf-8", errors="replace").strip() if output.is_file() else ""
        return Answer(True, text) if text else Answer(False, strings.ASSISTANT_EMPTY)


def _last_error(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    errors = [line for line in lines if "error" in line.lower()]
    return (errors or lines or [""])[-1]

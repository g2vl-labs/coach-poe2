"""With fake programs on PATH: no real assistant is ever run."""

import json
import os
import sys
import time
from pathlib import Path

import pytest

from coach_poe2 import strings
from coach_poe2.assistants import Claude, Codex, Selector, Status, create_assistants
from coach_poe2.assistants.base import subscription_env

FAKE = r"""
import json, os, sys, time
from pathlib import Path

folder, name, args = Path(__file__).parent, sys.argv[1], sys.argv[2:]
mode = os.environ.get("FAKE_" + name.upper(), "ok")
if args == ["features", "list"]:
    if mode == "nofeatures":
        print("error: unrecognized subcommand", file=sys.stderr)
        raise SystemExit(2)
    print("shell_tool   stable  true\nunified_exec stable  true\nmemories     stable  false")
    raise SystemExit(0)
if mode == "deaf":  # never reads what it is sent
    time.sleep(30)
stdin = sys.stdin.buffer.read().decode("utf-8")
(folder / (name + ".json")).write_text(
    json.dumps({"args": args, "stdin": stdin, "env": dict(os.environ), "cwd_files": os.listdir()}), encoding="utf-8"
)
if mode == "slow":
    time.sleep(30)
if name == "claude":
    if mode == "auth":
        print(json.dumps({"is_error": True, "result": "Not logged in · Please run /login"}))
        raise SystemExit(1)
    if mode == "broken":
        print("boom", file=sys.stderr)
        raise SystemExit(1)
    print(json.dumps({"is_error": mode == "error", "result": "answer from claude"}))
elif mode == "auth":
    print("ERROR: Your access token could not be refreshed. Please log out and sign in again.", file=sys.stderr)
    raise SystemExit(1)
elif mode == "broken":
    print("ERROR: stream disconnected", file=sys.stderr)
    raise SystemExit(1)
else:
    Path(args[args.index("-o") + 1]).write_text("answer from codex\n", encoding="utf-8")
"""


@pytest.fixture
def programs(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "fake.py").write_text(FAKE, encoding="utf-8")

    def install(name: str) -> None:
        script = f'@echo off\r\n"{sys.executable}" "%~dp0fake.py" {name} %*\r\n'
        (folder / f"{name}.cmd").write_text(script, encoding="utf-8", newline="")

    system = Path(os.environ["SYSTEMROOT"]) / "System32"
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{system}")
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # no ~/.local/bin/claude.exe
    monkeypatch.chdir(tmp_path)
    return folder, install


def seen(folder: Path, name: str) -> dict:
    return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))


def selector(choice: str = "auto", model: str = "") -> Selector:
    return Selector(choice, create_assistants(choice, model))


def value_of(args: list[str], flag: str) -> str:
    return args[args.index(flag) + 1]


def test_keys_never_reach_the_program(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "CLAUDE_CONFIG_DIR", "CLAUDECODE", "OPENAI_API_KEY", "CODEX_API_KEY",
                 "CODEX_ACCESS_TOKEN"):  # fmt: skip
        monkeypatch.setenv(name, "secret")
    monkeypatch.setenv("CODEX_HOME", "somewhere")
    env = subscription_env()
    assert "secret" not in env.values()
    assert env["CODEX_HOME"] == "somewhere"


@pytest.mark.parametrize("web", [True, False])
def test_claude_flags(programs, monkeypatch, web):
    folder, install = programs
    install("claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    answer = Claude(web=web).ask("hola ñandú")
    assert (answer.ok, answer.text) == (True, "answer from claude")
    call = seen(folder, "claude")
    assert call["stdin"] == "hola ñandú"
    assert "ANTHROPIC_API_KEY" not in call["env"]
    args = call["args"]
    assert args[:2] == ["-p", "--safe-mode"] and args[-2:] == ["--output-format", "json"]
    for flag in ("--strict-mcp-config", "--no-session-persistence"):
        assert flag in args
    assert (value_of(args, "--model"), value_of(args, "--effort")) == ("sonnet", "low")
    if not web:
        assert value_of(args, "--tools") == "" and "--allowedTools" not in args
        return
    assert value_of(args, "--tools") == "WebSearch,WebFetch"
    assert value_of(args, "--permission-mode") == "dontAsk" and value_of(args, "--setting-sources") == ""
    start = args.index("--allowedTools") + 1
    allowed = args[start : args.index("--permission-mode")]
    assert ",".join(allowed).split(",") == [
        "WebSearch",
        "WebFetch(domain:poe2db.tw)",
        "WebFetch(domain:poe2wiki.net)",
        "WebFetch(domain:www.poe2wiki.net)",
        "WebFetch(domain:maxroll.gg)",
    ]
    assert not any("pathofexile.com" in arg for arg in args)


def test_searching_gives_the_assistant_more_time():
    assert Claude().searches and not Claude(web=False).searches and not Codex().searches


def test_codex_has_no_tools(programs):
    folder, install = programs
    install("codex")
    answer = Codex("some-model").ask("question")
    assert (answer.ok, answer.text) == (True, "answer from codex")
    call = seen(folder, "codex")
    args = call["args"]
    assert args[:2] == ["exec", "-"]
    for flag in ("--skip-git-repo-check", "--ephemeral", "--ignore-user-config", "--ignore-rules"):
        assert flag in args
    assert args[args.index("--sandbox") + 1] == "read-only"
    assert "web_search=disabled" in args and "forced_login_method=chatgpt" in args
    assert [args[i + 1] for i, a in enumerate(args) if a == "--disable"] == ["shell_tool", "unified_exec"]
    assert args[args.index("-m") + 1] == "some-model"
    assert call["stdin"].replace("\r\n", "\n").startswith(strings.SYSTEM_PROMPT) and call["stdin"].endswith("question")
    assert "You cannot search the web" in call["stdin"]
    assert call["cwd_files"] == []


@pytest.mark.parametrize("name", ["claude", "codex"])
def test_sign_in_and_other_errors(programs, monkeypatch, name):
    _, install = programs
    install(name)
    assistant = Claude() if name == "claude" else Codex()
    monkeypatch.setenv(f"FAKE_{name.upper()}", "auth")
    answer = assistant.ask("q")
    assert not answer.ok and answer.auth_error and answer.text == strings.ASSISTANT_SIGNED_OUT
    monkeypatch.setenv(f"FAKE_{name.upper()}", "broken")
    answer = assistant.ask("q")
    assert not answer.ok and not answer.auth_error
    assert ("boom" if name == "claude" else "stream disconnected") in answer.text


def test_too_slow(programs, monkeypatch):
    _, install = programs
    install("claude")
    monkeypatch.setenv("FAKE_CLAUDE", "slow")
    answer = Claude().ask("q", timeout=2)
    assert answer.text == strings.ASSISTANT_TIMEOUT


def test_a_program_that_never_reads_still_times_out(programs, monkeypatch):
    _, install = programs
    install("claude")
    monkeypatch.setenv("FAKE_CLAUDE", "deaf")
    started = time.monotonic()
    answer = Claude().ask("x" * 4_000_000, timeout=2)  # far more than a pipe holds
    assert answer.text == strings.ASSISTANT_TIMEOUT
    assert time.monotonic() - started < 15


def test_a_long_question_arrives_whole(programs):
    folder, install = programs
    install("claude")
    assert Claude().ask("x" * 4_000_000).ok
    assert len(seen(folder, "claude")["stdin"]) == 4_000_000


def test_codex_is_not_asked_when_its_tools_cannot_be_listed(programs, monkeypatch):
    folder, install = programs
    install("codex")
    monkeypatch.setenv("FAKE_CODEX", "nofeatures")
    assistant = Codex()
    answer = assistant.ask("q")
    assert (answer.ok, answer.text, answer.auth_error) == (False, strings.ASSISTANT_TOOLS_UNKNOWN, False)
    assert not (folder / "codex.json").exists()  # "exec" never ran
    monkeypatch.setenv("FAKE_CODEX", "ok")  # and it looks again next time
    assert assistant.ask("q").ok


def test_the_setting_applies_to_a_selector_in_use(programs):
    _, install = programs
    install("claude")
    chosen = selector()
    chosen.use("off", "")
    assert chosen.status is Status.OFF and chosen.candidates() == []
    chosen.use("a-typo", "")
    assert chosen.candidates() == []
    chosen.use("claude", "opus")
    assert [(a.name, a.model) for a in chosen.candidates()] == [("Claude", "opus")]


def test_none_installed(programs):
    assert selector().status is Status.MISSING
    answer, name = selector().ask("q")
    assert (answer.ok, answer.text, name) == (False, strings.ASSISTANT_MISSING, "")


def test_off(programs):
    _, install = programs
    install("claude")
    assert selector("off").status is Status.OFF
    assert selector("off").ask("q")[0].text == strings.ASSISTANT_OFF


def test_auto_takes_the_first_installed(programs):
    _, install = programs
    install("codex")
    assert selector().ask("q")[1] == "Codex"
    install("claude")
    assert selector().ask("q")[1] == "Claude"
    assert selector("codex").ask("q")[1] == "Codex"


def test_auto_moves_on_after_a_sign_in_error_and_remembers(programs, monkeypatch):
    folder, install = programs
    install("claude")
    install("codex")
    monkeypatch.setenv("FAKE_CLAUDE", "auth")
    chosen = selector()
    answer, name = chosen.ask("q")
    assert (answer.text, name) == ("answer from codex", "Codex")
    assert [a.name for a in chosen.candidates()] == ["Codex", "Claude"]
    (folder / "claude.json").unlink()
    chosen.ask("q")
    assert not (folder / "claude.json").exists()


def test_auto_does_not_move_on_for_other_errors(programs, monkeypatch):
    folder, install = programs
    install("claude")
    install("codex")
    monkeypatch.setenv("FAKE_CLAUDE", "error")
    answer, name = selector().ask("q")
    assert not answer.ok and name == "Claude"
    assert not (folder / "codex.json").exists()


def test_an_explicit_choice_does_not_fall_back(programs, monkeypatch):
    folder, install = programs
    install("claude")
    install("codex")
    monkeypatch.setenv("FAKE_CLAUDE", "auth")
    answer, name = selector("claude").ask("q")
    assert answer.auth_error and name == "Claude"
    assert not (folder / "codex.json").exists()


def test_the_model_goes_to_the_chosen_assistant():
    claude, codex = create_assistants("auto", "opus")
    assert (claude.model, codex.model) == ("opus", "")
    claude, codex = create_assistants("codex", "gpt-test")
    assert (claude.model, codex.model) == ("", "gpt-test")

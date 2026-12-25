import json
from pathlib import Path

import pytest

from coach_poe2 import detect, settings, strings
from coach_poe2.app import mutex_name, prepare_data, tray_class
from coach_poe2.settings import SettingsStore


def test_data_folder(monkeypatch, tmp_path, home):
    assert settings.home_dir() == home
    assert mutex_name() != "CoachPoE2_SingleInstance"  # a test copy never wakes the installed one
    monkeypatch.delenv(settings.HOME_VARIABLE)
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert settings.home_dir() == tmp_path / "roaming" / "CoachPoE2"
    assert mutex_name() == "CoachPoE2_SingleInstance" and tray_class() == "CoachPoE2Tray"


def test_defaults(store):
    loaded = store.load()
    assert (loaded.assistant, loaded.league) == ("auto", "Conquerors of Wraeclast")
    assert store.build_dir() == store.home / "build"


@pytest.mark.parametrize("value, searches", [(None, True), (True, True), (False, False), ("no", False)])
def test_web_search_is_on_unless_switched_off(store, value, searches):
    store.path.write_text(json.dumps({} if value is None else {"web_search": value}), encoding="utf-8")
    assert store.load().web_search is searches


def test_update_keeps_what_the_user_wrote(store, tmp_path):
    builds = str(tmp_path / "my builds")
    store.path.write_text(json.dumps({"build_dir": builds, "mine": 1, "auto_count": "x"}), encoding="utf-8-sig")
    updated = store.update(window_position=[10, 20])
    assert updated.window_position == [10, 20] and updated.auto_count == 0
    assert json.loads(store.path.read_text(encoding="utf-8"))["mine"] == 1
    assert store.build_dir() == Path(builds)


@pytest.mark.parametrize("broken", ["{ nope", "", "[1, 2]", '{"assistant": "off",}'])
def test_a_broken_file_turns_the_assistant_off_and_is_never_overwritten(store, broken):
    store.path.write_text(broken, encoding="utf-8")
    assert store.assistant_choice() == ("off", strings.SETTINGS_UNREADABLE)
    assert store.load().assistant == "off"
    updated = store.update(character="TestMonk", window_position=[1, 2])
    assert (updated.assistant, updated.character, updated.window_position) == ("off", "TestMonk", [1, 2])
    prepare_data(store)
    assert store.path.read_text(encoding="utf-8") == broken


@pytest.mark.parametrize("value", ["of", "gemini", "", None, False, 3, ["off"]])
def test_an_unknown_assistant_means_off(store, value):
    store.path.write_text(json.dumps({"assistant": value}), encoding="utf-8")
    choice, problem = store.assistant_choice()
    assert choice == "off" and '"assistant"' in problem
    assert store.load().assistant == "off"
    store.update(character="TestMonk")
    assert json.loads(store.path.read_text(encoding="utf-8"))["assistant"] == value


def test_the_assistant_is_read_from_disk_every_time(store):
    assert store.assistant_choice() == ("auto", "")
    store.update()
    store.path.write_text('{"assistant": " OFF "}', encoding="utf-8")
    assert store.assistant_choice() == ("off", "")
    store.path.write_text('{"assistant": "Codex"}', encoding="utf-8")
    assert store.assistant_choice() == ("codex", "")


def test_steam_libraries(tmp_path):
    steam = tmp_path / "Steam"
    (steam / "steamapps").mkdir(parents=True)
    other = tmp_path / "Library two"
    escaped = str(other).replace("\\", "\\\\")
    (steam / "steamapps" / "libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n "path"  "{escaped}"\n}}\n')
    game = other / "steamapps" / "common" / "Path of Exile 2" / "logs" / "Client.txt"
    assert game in detect.log_candidates([steam])
    game.parent.mkdir(parents=True)
    game.write_text("")
    assert detect.find_game_log(detect.log_candidates([steam])) == game


def test_first_run(store, tmp_path, monkeypatch):
    log = tmp_path / "Client.txt"
    log.write_text(
        "x] : OldName (Witch) is now level 3\nx] : TestMonk (Monk) is now level 9\nx] : Friend has joined.\n"
    )
    monkeypatch.setattr(detect, "log_candidates", lambda: [tmp_path / "missing", log])
    prepare_data(SettingsStore())
    loaded = store.load()
    assert (loaded.game_log, loaded.character) == (str(log), "TestMonk")
    assert store.notes_path.read_text(encoding="utf-8") == strings.NOTES_TEMPLATE
    store.update(character="Chosen")
    store.notes_path.write_text("my notes", encoding="utf-8")
    prepare_data(SettingsStore())
    assert store.load().character == "Chosen"
    assert store.notes_path.read_text(encoding="utf-8") == "my notes"

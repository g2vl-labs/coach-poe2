"""The file Path of Building 2 writes after asking GGG for something."""

import json
import os
import time

from coach_poe2.pob_character import CharacterWatcher
from samples import character_response


def test_only_a_whole_character_is_reported(tmp_path):
    path = tmp_path / "response.json"
    watcher = CharacterWatcher(path)
    assert watcher.poll() is None
    for other in ({"characters": [{"name": "TestMonk"}]}, {"error": {"code": 1}}, [], {"character": {"name": "x"}}):
        path.write_text(json.dumps(other), encoding="utf-8")
        assert watcher.poll() is None
    path.write_text(character_response("TestMonk", 43), encoding="utf-8")
    found = watcher.poll()
    assert (found.name, found.level) == ("TestMonk", 43)
    assert "equipment" not in repr(found)  # what is in it never ends up in a log
    assert watcher.poll() is None


def test_a_half_written_file_is_read_again(tmp_path):
    path = tmp_path / "response.json"
    whole = character_response()
    path.write_text(whole[:40], encoding="utf-8")
    watcher = CharacterWatcher(path)
    assert watcher.poll() is None
    path.write_text(whole, encoding="utf-8")
    assert watcher.poll().name == "TestMonk"


def test_on_start_up_only_a_file_newer_than_the_build_counts(tmp_path):
    path = tmp_path / "response.json"
    path.write_text(character_response(), encoding="utf-8")
    old = time.time() - 100
    os.utime(path, (old, old))
    assert CharacterWatcher(path, loaded_at=old + 50).poll() is None
    assert CharacterWatcher(path, loaded_at=old - 50).poll().name == "TestMonk"
    assert CharacterWatcher(path).poll().name == "TestMonk"  # no build yet
    assert CharacterWatcher(None).poll() is None

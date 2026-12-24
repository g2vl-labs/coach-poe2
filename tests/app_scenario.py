"""The overlay against awkward situations, on a desktop nobody sees. It needs no Path of Building.

Run by test_app.py as ``python app_scenario.py <scratch folder> <normal|broken>``.
"""

import json
import os
import sys
import time
import tkinter as tk
from pathlib import Path

from fakes import FakeAssistant, FakeDesktop, use_hidden_desktop
from samples import BUILD_XML, item

BROKEN = "{ nope"


class FakeAnalyzer:
    def __init__(self, store) -> None:
        self.store = store
        self.while_preparing = lambda: None

    def compare(self, text, level=0):
        from coach_poe2.engine import Rating, Verdict

        return [Verdict(Rating.YES, "Test Loop")] if "Item Class: Rings" in text else []

    def warm_up(self):
        pass

    def summary(self):
        self.while_preparing()
        return "TEST CHARACTER"


def main(scratch: Path, mode: str) -> None:
    use_hidden_desktop()

    import win32gui

    from coach_poe2 import app, logbook, strings
    from coach_poe2.assistants import Selector
    from coach_poe2.build_store import BuildStore
    from coach_poe2.settings import SettingsStore
    from coach_poe2.watchers import Died, ZoneEntered

    store = SettingsStore()
    builds = BuildStore(scratch / "build")
    option = {"name": "Fake Notable", "points": 2, "damage": 4.0, "defence": 1.0, "path": [], "stats": []}
    store.passives_path.write_text(json.dumps({"nodes": 3, "options": [option]}), encoding="utf-8")
    if mode == "broken":
        store.path.write_text(BROKEN, encoding="utf-8")
    else:
        store.update()
        builds.replace(BUILD_XML)
    logbook.open_log(store.log_path)

    desktop, assistant, analyzer = FakeDesktop(), FakeAssistant(), FakeAnalyzer(builds)
    coach = app.CoachApp(
        store,
        desktop=desktop,
        analyzer=analyzer,
        assistants=Selector("auto", [assistant]),
        tray_icon=False,
        position=(-3000, 100),
    )
    ui = coach.window

    def title() -> str:
        return ui.verdict["text"]

    def body() -> str:
        return ui.text["text"]

    def logged() -> str:
        return store.log_path.read_text(encoding="utf-8") if store.log_path.is_file() else ""

    def wait(condition, seconds: float = 10) -> None:
        end = time.time() + seconds
        while time.time() < end:
            coach.root.update()
            time.sleep(0.02)
            if condition():
                return
        raise SystemExit(f"never happened: {title()!r} {body()!r}")

    def asked(expected_body: str, prompts: int) -> None:
        coach.show("waiting", [])
        coach.ask_improvement()
        wait(lambda: body() == expected_body and not coach.asking)
        assert len(assistant.prompts) == prompts

    def quit_although_nothing_can_be_saved() -> None:
        def fail(**_changes):
            raise OSError("disk full")

        store.update = fail
        coach.quit()
        assert not coach._alive()
        assert not win32gui.FindWindow(app.tray_class(), None)
        assert "closed by the player" in logged()

    if mode == "broken":
        assert strings.SETTINGS_UNREADABLE in body()
        wait(lambda: title() == strings.NO_BUILD_TITLE)
        assert strings.SETTINGS_UNREADABLE in body()
        builds.replace(BUILD_XML)
        asked(strings.SETTINGS_UNREADABLE, 0)
        coach.save_position()
        assert store.path.read_text(encoding="utf-8") == BROKEN
        quit_although_nothing_can_be_saved()
        return

    wait(lambda: coach.level == 40 and coach.tasks.empty())

    # An item followed at once by a jewel, before the window had drawn the first one
    coach.compare(item("Rings", "+1 to maximum Life"))
    coach.compare(item("Jewels", "+1 to maximum Life", name="Test Jewel"))
    wait(lambda: title() == "Test Jewel" and body() == strings.CANNOT_COMPARE)
    coach.show_item()  # nothing to compare: stays as it is
    assert title() == "Test Jewel" and "IndexError" not in logged()

    # The language selector: at once, for the current item too, and remembered
    def choose(label: str) -> None:
        next(w for w in ui.toolbar.winfo_children() if w["text"] == label).event_generate("<Button-1>")

    coach.compare(item("Rings", "+1 to maximum Life"))
    wait(lambda: title() == "EQUIP IT" and coach.tasks.empty())
    assert ui.ask_button["text"] == "Ask" and ui.header["text"] == "Coach · level 40"
    choose("ES")
    wait(lambda: title() == "PONÉTELO")
    assert ui.ask_button["text"] == "Preguntar" and ui.header["text"] == "Coach · nivel 40"
    assert ui.toolbar.winfo_children()[0]["text"] == "¿Qué mejoro?" and store.load().language == "es"
    choose("EN")
    wait(lambda: title() == "EQUIP IT")
    assert store.load().language == "en"

    def enter(area: str) -> None:
        coach.handle(ZoneEntered("2", area))  # (zone level, area)

    def die(expected: int) -> None:
        coach.handle(Died())
        assert coach.deaths == expected, (coach.zone.area, coach.deaths)

    # Campaign: deaths are counted in each zone, and going to town does not mix them
    enter("G1_1")
    die(1)
    enter("G1_town")
    die(1)
    enter("G1_2")
    die(1)
    assert assistant.prompts == []
    enter("G1_1")
    assert coach.deaths == 1
    die(2)
    wait(lambda: len(assistant.prompts) == 1 and not coach.asking)
    assert "died 2 times" in assistant.prompts[0]
    # Each map run starts again
    enter("MapTest")
    die(1)
    enter("HideoutTest")
    enter("MapTest")
    assert coach.deaths == 0

    # "off" counts from the next question on, and so does turning it on again
    store.update(assistant="off")
    asked(strings.ASSISTANT_OFF, 1)
    store.update(assistant="auto")
    asked("test answer", 2)
    analyzer.while_preparing = lambda: store.update(assistant="off")  # switched off half way
    asked(strings.ASSISTANT_OFF, 2)
    analyzer.while_preparing = lambda: None
    store.update(assistant="auto")

    # An error from Tk is reported and the loop goes on
    coach.ui.put(lambda: coach.root.tk.call("no_such_command"))
    wait(lambda: title() == strings.ERROR_TITLE and "TclError" in body(), 3)
    real_foreground = desktop.foreground
    failures = []

    def failing_foreground():
        if len(failures) < 3:
            failures.append(1)
            raise tk.TclError("passing problem")
        return real_foreground()

    desktop.foreground = failing_foreground
    wait(lambda: len(failures) == 3 and title() == strings.ERROR_TITLE, 3)
    coach.ui.put(lambda: coach.show("still alive", ["x"]))
    wait(lambda: title() == "still alive", 3)
    assert logged().count(" TclError: passing problem") == 1  # reported once, not on every tick

    # A file that stops being readable turns the assistant off for the rest of the run
    valid = store.path.read_text(encoding="utf-8")
    store.path.write_text(BROKEN, encoding="utf-8")
    asked(strings.SETTINGS_UNREADABLE, 2)
    assert store.path.read_text(encoding="utf-8") == BROKEN
    store.path.write_text(valid, encoding="utf-8")
    asked(strings.SETTINGS_UNREADABLE, 2)

    quit_although_nothing_can_be_saved()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
    print("scenario ok")
    sys.stdout.flush()
    os._exit(0)  # the background threads are still waiting

"""The overlay against awkward situations, on a desktop nobody sees. It needs no Path of Building.

Run by test_app.py as ``python app_scenario.py <scratch folder> <mode>``.
"""

import json
import os
import re
import sys
import time
import tkinter as tk
from pathlib import Path

from fakes import FakeAssistant, FakeDesktop, use_hidden_desktop
from samples import BUILD_XML, build_code, character_response, item, options

BROKEN = "{ nope"


class FakeAnalyzer:
    def __init__(self, store) -> None:
        self.store = store
        self.while_preparing = lambda: None
        self.fails = False

    def compare(self, text, level=0):
        from coach_poe2.engine import Rating, Verdict

        return [Verdict(Rating.YES, "Test Loop")] if "Item Class: Rings" in text else []

    def warm_up(self):
        pass

    def summary(self):
        self.while_preparing()
        return "TEST CHARACTER"

    def import_character(self, response, previous_xml):
        from coach_poe2.engine import Conversion

        level = json.loads(response)["character"]["level"]
        if self.fails:
            raise RuntimeError("could not be read")
        return Conversion(BUILD_XML.replace('level="40"', f'level="{level}"'), {}, ["Test Relic"])


def main(scratch: Path, mode: str) -> None:
    use_hidden_desktop()

    import win32gui

    from coach_poe2 import app, logbook, passives, strings
    from coach_poe2.assistants import Selector
    from coach_poe2.build_store import BuildStore
    from coach_poe2.settings import SettingsStore
    from coach_poe2.watchers import Died, LevelUp, ZoneEntered

    calculated = []

    def calculate(build_path, output_path):  # stands in for the process that asks Path of Building
        calculated.append(1)
        passives.save_cache(output_path, build_path.read_text(encoding="utf-8"), options())

    passives.run_in_background_process = calculate
    app.CHARACTER_POLL_S = 0.05
    store = SettingsStore()
    builds = BuildStore(scratch / "build")
    if mode == "broken":
        store.path.write_text(BROKEN, encoding="utf-8")
    else:
        store.update()
        builds.replace(BUILD_XML)
        passives.save_cache(store.passives_path, builds.read(), options())
    if mode in ("upgrade", "code", "fails", "fails_again"):  # as loaded by the version that lost the rewards
        rewards = "".join(f'<Input name="questAct {n}TestArea" boolean="false"/>' for n in range(1, 6))
        config = f'<Config><ConfigSet id="1">{rewards}</ConfigSet></Config>'
        lost = BUILD_XML.replace("</PathOfBuilding2>", config + "</PathOfBuilding2>")
        lost = lost.replace("Old Loop\n", "Old Loop\nUnique ID: old-loop\n")
        if mode == "code":  # the same, but brought by the player as a build code
            builds.import_code(build_code(lost))
        else:
            if mode != "fails_again":  # the second start finds the note the first one left
                builds.stamp_path.unlink(missing_ok=True)
            builds.replace(lost)
        store.update(character="TestMonk")
        (scratch / "pob").mkdir(exist_ok=True)
        written = scratch / "pob" / "poe_api_response.json"
        written.write_text(character_response("TestMonk", 40, item_ids=["old-loop"]), encoding="utf-8")
        os.utime(written, (time.time() - 100,) * 2)  # older than the build: not news on its own
    logbook.open_log(store.log_path)

    desktop, assistant, analyzer = FakeDesktop(), FakeAssistant(), FakeAnalyzer(builds)
    desktop.pob = scratch / "pob"  # its program appears later
    desktop.pob.mkdir(exist_ok=True)
    response = desktop.pob / "poe_api_response.json"
    analyzer.fails = mode.startswith("fails")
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

    def settle(seconds: float = 0.6) -> None:
        end = time.time() + seconds
        wait(lambda: time.time() >= end, seconds + 5)

    def press(label: str) -> None:
        coach.root.update()  # a button just made has to be on screen to be clicked
        next(w for w in ui.row.winfo_children() if w["text"] == label).event_generate("<Button-1>")

    def pressable() -> list[str]:
        return [w["text"] for w in ui.row.winfo_children()]

    def update_button() -> None:
        next(w for w in ui.toolbar.winfo_children() if w["text"] == strings.BUTTON_UPDATE).event_generate("<Button-1>")

    def new_features() -> None:
        # The passives card: the path, the notable's own words, what changes and the other option
        coach.show_passives()
        assert title() == strings.PASSIVES_TITLE and "Take: Test Strike" in body()
        assert pressable() == [strings.BUTTON_SEE_DEFENCE]
        press(strings.BUTTON_SEE_DEFENCE)
        for text in ("Test Dodge → Shimmering", "if you haven't been Hit Recently", "Evasion 100 → 150, ES 10 → 20",
                     "Not to be confused with Shimmering Mirage"):  # fmt: skip
            assert text in body(), body()
        assert pressable() == [strings.BUTTON_SEE_DAMAGE]

        # What is not about the game, and an answer longer than the card
        assistant.answer = "OFF_TOPIC."
        asked(strings.OFF_TOPIC_REPLY, 3)
        assistant.answer = "word " * 400
        coach.ask_improvement()
        wait(lambda: not coach.asking and body().endswith("word…"))
        assistant.answer, assistant.can_search = "test answer", True
        coach.ask_improvement()
        assert body() == strings.ASSISTANT_THINKING_WEB
        wait(lambda: not coach.asking and body() == "test answer")
        assistant.can_search = False

        # The character is now higher than the loaded one: every advice says so
        coach.handle(LevelUp(41))
        stale = strings.STALE_BUILD.format(build=40, actual=41)
        assert title() == strings.LEVEL_UP_TITLE.format(level=41) and stale in body()
        assert strings.BUTTON_UPDATE in pressable()
        coach.ask_improvement()
        wait(lambda: not coach.asking and "test answer" in body())
        assert stale in body()
        assert "Loaded character: level 40. Actual level: 41" in assistant.prompts[-1]
        assert "WARNING" in assistant.prompts[-1]

        # "Update" without Path of Building: a build code, with the player in the browser meanwhile
        desktop.copy("junk")
        settle()
        reads = desktop.reads
        update_button()
        assert desktop.reads == reads + 1 and desktop.opened == [app.BUILD_CODE_URL]
        assert title() == strings.UPDATE_TITLE and body() == "\n".join(strings.UPDATE_STEPS)
        desktop.title, coach.summoned_until = "A browser", 0
        settle()
        assert coach.root.state() == "normal"
        desktop.copy("a-secret-password")
        settle()
        assert coach.waiting == "code" and body() == "\n".join(strings.UPDATE_STEPS)
        desktop.copy(build_code(BUILD_XML.replace('level="40"', 'level="41"'))[:-40])
        wait(lambda: "incomplete" in body())
        assert coach.waiting == "code" and 'level="40"' in builds.read()
        update_button()  # a second click stops waiting
        assert coach.waiting == "" and body() == strings.UPDATE_STOPPED
        wait(lambda: coach.root.state() == "withdrawn")
        reads = desktop.reads
        desktop.copy(build_code(BUILD_XML.replace('level="40"', 'level="41"')))
        settle()
        assert desktop.reads == reads  # not waiting: the clipboard of another window is left alone
        desktop.copy("junk")
        update_button()
        coach.waiting_until = time.time()  # nobody copies anything
        wait(lambda: body() == strings.UPDATE_TIMED_OUT)
        assert coach.waiting == ""
        update_button()
        desktop.copy(build_code(BUILD_XML.replace('level="40"', 'level="41"')))
        wait(lambda: title() == strings.UPDATED_TITLE)
        assert coach.waiting == "" and 'level="41"' in builds.read()
        assert body() == strings.UPDATED_LINE.format(level=41) and coach.stale_warning() == ""

        # A code already copied is taken at once
        desktop.title = "Path of Exile 2"
        opened = len(desktop.opened)
        desktop.text = build_code(BUILD_XML.replace('level="40"', 'level="42"'))
        update_button()
        wait(lambda: 'level="42"' in builds.read() and title() == strings.UPDATED_TITLE and "42" in body())
        assert len(desktop.opened) == opened and coach.level == 42

        # The same code, or an older one, still on the clipboard is not news: the usual way follows
        for old in (desktop.text, build_code(BUILD_XML)):
            desktop.text = old
            update_button()
            assert coach.waiting == "code" and title() == strings.UPDATE_TITLE
            update_button()
            assert coach.waiting == "" and 'level="42"' in builds.read()

        # With Path of Building installed: its window, and the steps
        (desktop.pob / "Path of Building-PoE2.exe").write_bytes(b"")
        coach.handle(LevelUp(43))
        desktop.text = "junk"
        opened = len(desktop.opened)
        press(strings.BUTTON_UPDATE)
        assert coach.waiting == "pob" and desktop.shown == [desktop.pob / "Path of Building-PoE2.exe"]
        assert body() == "\n".join(strings.POB_STEPS) and len(desktop.opened) == opened
        assert pressable() == [strings.BUTTON_USE_CODE]
        press(strings.BUTTON_USE_CODE)
        assert coach.waiting == "code" and len(desktop.opened) == opened + 1
        # Path of Building cannot be opened: the build code way instead of an error
        update_button()
        assert coach.waiting == ""
        desktop.pob_fails = True
        update_button()
        assert coach.waiting == "code" and len(desktop.opened) == opened + 2
        update_button()
        desktop.pob_fails = False
        update_button()
        update_button()

        # What Path of Building downloads: only a whole character counts
        response.write_text(json.dumps({"characters": [{"name": "ListedName"}]}), encoding="utf-8")
        settle()
        response.write_text(character_response("TestMonk", 43)[:30], encoding="utf-8")
        settle()
        assert title() == strings.UPDATE_TITLE and 'level="42"' in builds.read()
        response.write_text(character_response("Stranger", 50), encoding="utf-8")
        wait(lambda: title() == strings.POB_TITLE and "Stranger" in body())  # no name set: it asks
        press(strings.BUTTON_NO)
        assert body() == strings.POB_DECLINED and store.load().character == ""
        response.write_text(character_response("Stranger", 50), encoding="utf-8")
        settle()
        assert body() == strings.POB_DECLINED
        response.write_text(character_response("TestMonk", 43), encoding="utf-8")
        wait(lambda: title() == strings.POB_TITLE and "TestMonk" in body())
        press(strings.BUTTON_YES)
        wait(lambda: title() == strings.UPDATED_TITLE and coach.waiting == "")
        assert 'level="43"' in builds.read() and store.load().character == "TestMonk"
        assert coach.parser.parse("x [INFO Client 1] : TestMonk has been slain.") == Died()
        assert coach.level == 43 and coach.pending_points == 0

        # The same again changes nothing, and says so only to someone waiting for it
        coach.show("quiet", [])
        response.write_text(character_response("TestMonk", 43), encoding="utf-8")
        settle()
        assert title() == "quiet"
        desktop.text = "junk"
        update_button()
        response.write_text(character_response("TestMonk", 43), encoding="utf-8")
        wait(lambda: body() == strings.POB_SAME.format(level=43) and coach.waiting == "")
        coach.show("quiet", [])
        response.write_text(character_response("SomebodyElse", 60), encoding="utf-8")
        settle()
        assert title() == "quiet" and 'level="43"' in builds.read()
        update_button()
        coach.waiting_until = time.time()
        wait(lambda: body() == strings.POB_TIMED_OUT.format(name="TestMonk"))
        for private in ("ListedName", "SomebodyElse", "a-secret-password"):
            assert private not in logged()
        assert not re.search("Traceback", logged().split("passing problem")[-1])
        wait(lambda: not coach.calculating)
        assert calculated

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

    if mode == "upgrade":
        wait(lambda: title() == strings.UPDATED_TITLE)
        assert strings.POB_RECONVERTED in body()
        assert strings.POB_UNREAD.format(names="Test Relic") in body()
        assert builds.stamp() == {"converter": 2}
        assert "questAct" not in builds.read()
        coach.show("quiet", [])
        settle()
        assert title() == "quiet"  # once
        return

    if mode == "code":
        coach.show("quiet", [])
        wait(lambda: coach.tasks.empty() and not coach.calculating)
        settle()
        assert title() == "quiet" and "questAct" in builds.read()  # the player's build stays as brought
        return

    if mode.startswith("fails"):
        if mode == "fails":
            wait(lambda: title() == strings.UPDATE_FAILED)
        coach.show("quiet", [])
        written.write_text(written.read_text(encoding="utf-8"), encoding="utf-8")  # the watcher takes it too
        settle()
        assert title() == "quiet" and "questAct" in builds.read()  # once per download
        assert logged().count("could not load the character") >= (2 if mode == "fails" else 1)
        return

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

    analyzer.while_preparing = lambda: None
    new_features()
    prompts = len(assistant.prompts)

    # A file that stops being readable turns the assistant off for the rest of the run
    valid = store.path.read_text(encoding="utf-8")
    store.path.write_text(BROKEN, encoding="utf-8")
    asked(strings.SETTINGS_UNREADABLE, prompts)
    assert store.path.read_text(encoding="utf-8") == BROKEN
    store.path.write_text(valid, encoding="utf-8")
    asked(strings.SETTINGS_UNREADABLE, prompts)

    quit_although_nothing_can_be_saved()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
    print("scenario ok")
    sys.stdout.flush()
    os._exit(0)  # the background threads are still waiting

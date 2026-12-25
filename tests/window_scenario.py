"""The whole overlay with a fake game, clipboard and assistant, on a desktop nobody sees.

Run by test_integration.py as ``python window_scenario.py <build.xml> <scratch folder>``. It runs in
its own process: the window toolkit has to be created after moving to the hidden desktop.
"""

import ctypes
import os
import sys
import time
from pathlib import Path

from fakes import FakeAssistant, FakeDesktop, use_hidden_desktop


def main(build: Path, scratch: Path) -> None:
    use_hidden_desktop()

    import win32gui

    from coach_poe2 import app, build_xml, logbook, passives, strings
    from coach_poe2._vendor.path_of_assistant.pob_engine import pob_engine
    from coach_poe2.assistants import Selector
    from coach_poe2.build_store import BuildStore
    from coach_poe2.engine import Analyzer, Rating
    from coach_poe2.settings import SettingsStore
    from coach_poe2.tray import wake
    from coach_poe2.win32 import enable_dpi_awareness
    from samples import item, options

    enable_dpi_awareness()
    builds = BuildStore(scratch / "build")
    builds.replace(build.read_text(encoding="utf-8"))
    xml = builds.read()
    level = build_xml.level_of(xml)
    log = scratch / "Client.txt"
    line = "2026/01/01 1 [INFO Client 1] : {}"
    log.write_bytes(line.format(f"TestMonk (Martial Artist) is now level {level}").encode() + b"\r\n")
    store = SettingsStore()
    store.update(game_log=str(log), character="TestMonk")
    # Ready-made passives, so the overlay does not start calculating them
    passives.save_cache(store.passives_path, xml, options())
    logbook.open_log(store.log_path)

    desktop, assistant = FakeDesktop(), FakeAssistant()
    coach = app.CoachApp(
        store,
        desktop=desktop,
        analyzer=Analyzer(builds, pob_engine),
        assistants=Selector("auto", [assistant]),
        tray_icon=False,
        position=(-3000, 100),
    )
    ui = coach.window

    def title() -> str:
        return ui.verdict["text"]

    def body() -> str:
        return ui.text["text"]

    def wait(condition, seconds: float = 20) -> None:
        end = time.time() + seconds
        while time.time() < end:
            coach.root.update()
            time.sleep(0.02)
            if condition():
                return
        raise SystemExit(f"never happened: {title()!r} {body()!r}")

    def settle(seconds: float = 1) -> None:
        end = time.time() + seconds
        wait(lambda: time.time() >= end, seconds + 5)

    def shot(name: str) -> None:
        folder = os.environ.get("COACH_TEST_SHOTS")
        if not folder:
            return
        import win32ui

        coach.root.update()
        handle = ctypes.windll.user32.GetParent(coach.root.winfo_id()) or coach.root.winfo_id()
        width, height = coach.root.winfo_width(), coach.root.winfo_height()
        window_dc = win32gui.GetWindowDC(handle)
        source = win32ui.CreateDCFromHandle(window_dc)
        memory = source.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source, width, height)
        memory.SelectObject(bitmap)
        ctypes.windll.user32.PrintWindow(handle, memory.GetSafeHdc(), 2)
        bitmap.SaveBitmapFile(memory, str(Path(folder) / f"{name}.bmp"))

    def append(text: str) -> None:
        with open(log, "ab") as handle:
            handle.write(text.encode() + b"\r\n")

    phrases = [rating.phrase for rating in Rating]

    wait(lambda: coach.level == level and coach.tasks.empty(), 40)
    assert coach.root.state() == "normal"

    desktop.copy("a-secret-password")
    settle()
    assert coach.item is None

    ring = item(
        "Rings", "Adds 1 to 60 Lightning damage to Attacks", "+130 to maximum Life",
        "+16% to all Elemental Resistances", "+40% to Fire Resistance", name="Test Loop", base="Amethyst Ring",
    )  # fmt: skip
    desktop.copy(ring)
    wait(lambda: title() in phrases)
    assert "Instead of" in body()
    shot("verdict")

    coach.open_price()
    coach.open_price()
    assert len(desktop.opened) == 1 and title() == strings.PRICE_TITLE
    assert desktop.opened[0].startswith("https://www.pathofexile.com/trade2/search/poe2/")
    coach.show_item()

    # Exiled Exchange's F2: its panel in front, and the advanced copy
    desktop.title = "Exiled Exchange 2"
    advanced = (
        "Item Class: Helmets\r\nRarity: Rare\r\nPhoenix Test\r\nCovert Hood\r\n--------\r\n"
        "Evasion Rating: 326 (augmented)\r\n--------\r\nRequires: Level 1\r\n--------\r\nItem Level: 58\r\n--------\r\n"
        "+10% to Lightning Resistance (rune)\r\n--------\r\n"
        '{ Prefix Modifier "Mamba\'s" (Tier: 3) — Mana, Defences, Evasion }\r\n25(21-26)% increased Evasion Rating\r\n'
        '+18(17-20) to maximum Mana\r\n{ Suffix Modifier "of the Fox" (Tier: 4) }\r\n+24(21-24) to Dexterity\r\n'
    )
    before = coach.item
    desktop.copy(advanced)
    wait(lambda: coach.item != before and "Phoenix Test" in body())
    assert coach.root.state() == "normal" and "{" not in coach.item and "(21" not in coach.item

    worn = build_xml.equipped_items(xml).get("Helmet")
    if worn:
        desktop.copy(advanced.replace("Phoenix Test", worn.name))
        wait(lambda: title() == strings.PHRASE_EQUIPPED)
    desktop.title = "Path of Exile 2"

    desktop.copy(ring)
    wait(lambda: "Test Loop" in body())
    coach.ask_why()
    wait(lambda: body() == "test answer", 60)
    assert ui.credit["text"] == "answered by Fake"
    assert "CHARACTER" in assistant.prompts[-1] and "Test Loop" in assistant.prompts[-1]
    shot("answer")

    append('2026/01/01 1 [DEBUG Client 1] Generating level 66 area "MapTest" with seed 1')
    append(line.format("SomeoneElse has been slain."))
    append(line.format("TestMonk has been slain."))
    wait(lambda: coach.deaths == 1, 5)
    asked = len(assistant.prompts)
    append(line.format("TestMonk has been slain."))
    wait(lambda: len(assistant.prompts) == asked + 1 and title() == strings.ASK_DEATHS_TITLE, 60)
    wait(lambda: not coach.asking)
    append(line.format("TestMonk has been slain."))  # too soon for another automatic one
    wait(lambda: coach.deaths == 3, 5)
    settle()
    assert len(assistant.prompts) == asked + 1 and store.load().auto_count == 1

    append(line.format(f"TestMonk (Martial Artist) is now level {level + 1}"))
    wait(lambda: coach.level == level + 1 and title() == strings.LEVEL_UP_TITLE.format(level=level + 1), 5)
    assert "Test Strike" in body() and f"level {level + 1}" in ui.header["text"]
    assert strings.STALE_BUILD.format(build=level, actual=level + 1) in body()
    shot("passives")

    desktop.copy("anything")
    coach.update_build()  # no Path of Building for the fake desktop: the build code way
    wait(lambda: title() == strings.UPDATE_TITLE, 10)
    assert desktop.opened[-1] == app.BUILD_CODE_URL and coach.waiting == "code"
    coach.update_build()
    wait(lambda: body() == strings.UPDATE_STOPPED, 10)

    coach.summoned_until = 0
    desktop.title = "Another window"
    wait(lambda: coach.root.state() == "withdrawn", 3)
    desktop.title = "Path of Exile 2"
    wait(lambda: coach.root.state() == "normal", 3)
    coach.hide()
    wait(lambda: coach.root.state() == "withdrawn", 3)
    wake(app.tray_class())  # what a second launch does
    wait(lambda: coach.root.state() == "normal", 3)

    coach.ui.put(lambda: 1 / 0)
    wait(lambda: title() == strings.ERROR_TITLE, 3)
    assert "ZeroDivisionError" in store.log_path.read_text(encoding="utf-8")
    coach.show("still alive", ["x"])
    wait(lambda: title() == "still alive", 3)

    def drag(widget) -> tuple[int, int]:
        start = ui.position
        x, y = widget.winfo_rootx() + 5, widget.winfo_rooty() + 5
        widget.event_generate("<Button-1>", x=5, y=5, rootx=x, rooty=y)
        widget.event_generate("<B1-Motion>", x=45, y=35, rootx=x + 40, rooty=y + 30)
        widget.event_generate("<ButtonRelease-1>", x=5, y=5, rootx=x + 40, rooty=y + 30)
        coach.root.update()
        return ui.position[0] - start[0], ui.position[1] - start[1]

    button = next(w for w in ui.toolbar.winfo_children() if w["text"] == strings.BUTTON_PASSIVES)
    coach.show("quiet", ["x"])
    coach.root.update()
    desktop.alt = True
    assert drag(ui.text) == (40, 30) and drag(button) == (40, 30) and title() == "quiet"
    desktop.alt = False
    assert drag(ui.text) == (0, 0)
    drag(button)
    assert title() == strings.PASSIVES_TITLE

    assert builds.read() == xml
    position = list(ui.position)
    coach.quit()
    assert not win32gui.FindWindow(app.tray_class(), None)
    assert store.load().window_position == position
    assert "closed by the player" in store.log_path.read_text(encoding="utf-8")
    pob_engine.shutdown()
    print("scenario ok")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
    sys.stdout.flush()
    os._exit(0)  # the background threads are still waiting

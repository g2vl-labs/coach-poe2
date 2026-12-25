from coach_poe2.watchers import (
    ClipboardWatcher,
    Died,
    LevelUp,
    LogParser,
    LogTail,
    ZoneEntered,
    should_show,
)
from coach_poe2.win32 import Desktop
from samples import item

LEVEL = "2026/01/01 1 [INFO Client 1] : TestMonk (Martial Artist) is now level {}"


def test_only_the_player_s_lines_count():
    parser = LogParser("TestMonk")
    assert parser.parse(LEVEL.format(12)) == LevelUp(12)
    assert parser.parse("x [INFO Client 1] : TestMonk has been slain.") == Died()
    assert parser.parse("x [INFO Client 1] : Somebody has been slain.") is None
    assert parser.parse('x Generating level 66 area "MapTest" with seed 1') == ZoneEntered("66", "MapTest")


def test_without_a_character_nothing_personal_is_followed():
    parser = LogParser("")
    assert parser.parse(LEVEL.format(12)) is None
    assert parser.parse("x [INFO Client 1] :  has been slain.") is None


def test_tail_reads_new_complete_lines_only(tmp_path):
    log = tmp_path / "Client.txt"
    log.write_bytes(LEVEL.format(5).encode() + b"\r\n")
    parser = LogParser("TestMonk")
    tail = LogTail(log, parser)
    assert tail.poll() == []
    half = LEVEL.format(6)
    with open(log, "ab") as handle:
        handle.write(half[:20].encode())
    assert tail.poll() == []
    with open(log, "ab") as handle:
        handle.write(half[20:].encode() + b"\r\n")
    assert tail.poll() == [LevelUp(6)]
    log.write_bytes(b"x [INFO Client 1] : TestMonk has been slain.\n")  # a new, shorter file
    assert tail.poll() == [Died()]
    assert parser.highest_level(log) == 0


class FakeDesktop(Desktop):
    def __init__(self):
        self.sequence, self.text, self.title, self.reads = 1, "", "Path of Exile 2", 0

    def foreground(self):
        return self.title, False

    def clipboard_sequence(self):
        return self.sequence

    def read_clipboard(self):
        self.reads += 1
        return self.text

    def copy(self, text):
        self.text, self.sequence = text, self.sequence + 1


def test_one_read_per_copy_and_only_over_the_game():
    desktop = FakeDesktop()
    watcher = ClipboardWatcher(desktop, settle_s=0)
    assert watcher.poll() is None and desktop.reads == 0
    desktop.copy(item("Rings", "+10(8-12) to maximum Life"))
    assert "+10 to maximum Life" in watcher.poll()
    assert watcher.poll() is None and desktop.reads == 1
    desktop.title = "Some other window"
    desktop.copy("a password")
    assert watcher.poll() is None and desktop.reads == 1
    desktop.title = "Exiled Exchange 2"
    desktop.copy("a password")
    assert watcher.poll() is None and desktop.reads == 2
    assert watcher.poll() is None and desktop.reads == 2


def test_while_waiting_the_wanted_text_is_taken_from_any_window():
    desktop = FakeDesktop()
    watcher = ClipboardWatcher(desktop, settle_s=0)
    desktop.title = "A browser"
    wanted = "a build code".__eq__
    desktop.copy("something else")
    assert watcher.poll(wanted) is None and desktop.reads == 1
    desktop.copy("a build code")
    assert watcher.poll(wanted) == "a build code"
    desktop.copy("a password")
    assert watcher.poll() is None and desktop.reads == 2  # not waiting any more: not even read


def test_visibility():
    assert should_show("Path of Exile 2", False, False, 0, 100)
    assert should_show("Exiled Exchange 2", False, False, 0, 100)
    assert should_show("Coach PoE2", True, False, 0, 100)
    assert should_show("Browser", False, False, 101, 100)
    assert not should_show("Browser", False, False, 99, 100)
    assert not should_show("Path of Exile 2", False, True, 200, 100)

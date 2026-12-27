"""The coach: connects the window with the game log, the clipboard, PoB2 and the assistant."""

from __future__ import annotations

import contextlib
import faulthandler
import logging
import queue
import threading
import time
import tkinter as tk
from collections.abc import Callable
from pathlib import Path

from . import (
    APP_NAME,
    __version__,
    build_xml,
    conversation,
    detect,
    import_check,
    item_text,
    launch,
    logbook,
    market,
    passives,
    strings,
    window,
)
from ._vendor.path_of_assistant.pob_engine import find_pob2_install, pob_engine
from .assistants import Selector, Status, create_assistants
from .build_store import BuildStore, decode_code, looks_like_code
from .engine import Analyzer, Conversion, Rating, Verdict
from .files import write_text
from .pob_character import PROGRAM, RESPONSE_FILE, Character, CharacterWatcher
from .settings import SettingsStore, instance_suffix
from .trade_stats import TradeStats
from .tray import Tray, wake
from .watchers import (
    GAME_WINDOWS,
    ClipboardWatcher,
    Died,
    Event,
    LevelUp,
    LogParser,
    LogTail,
    ZoneEntered,
    should_show,
)
from .win32 import Desktop, claim_single_instance, enable_dpi_awareness

logger = logging.getLogger(__name__)

SUMMON_S = 12  # how long it stays visible away from the game when summoned
PRICE_EVERY_S = 8  # the trade site cuts off whoever searches too often
UPDATE_WAIT_S = 180  # how long it waits for the character after "Update"
CHARACTER_POLL_S = 2.0
BUILD_CODE_URL = "https://app.solvedexile.com/poe2"

RATING_COLOURS = {
    Rating.YES: window.GREEN,
    Rating.KEEP: window.BLUE,
    Rating.DEPENDS: window.AMBER,
    Rating.UNSURE: window.GREY,
    Rating.EQUIPPED: window.GREY,
    Rating.NO: window.RED,
}


def mutex_name() -> str:
    return "CoachPoE2_SingleInstance" + instance_suffix()


def tray_class() -> str:
    return "CoachPoE2Tray" + instance_suffix()


def _plural(count: int) -> str:
    return "s" if count > 1 else ""


def _unread_lines(made: Conversion | None) -> list[str]:
    """What to say about the parts of the character that Path of Building could not read."""
    if not (made and made.unread):
        return []
    return [strings.POB_UNREAD.format(names=import_check.listed(made.unread))]


class CoachApp:
    def __init__(
        self,
        store: SettingsStore,
        desktop: Desktop | None = None,
        analyzer: Analyzer | None = None,
        assistants: Selector | None = None,
        tray_icon: bool = True,
        position: tuple[int, int] | None = None,
    ) -> None:
        """``position`` places the window exactly there, even outside the screen (used by tests)."""
        self.store = store
        settings = store.load()
        self.settings = settings
        strings.use(settings.language)
        self.desktop = desktop or Desktop()
        self.analyzer = analyzer or Analyzer(BuildStore(store.build_dir()), pob_engine)
        self.assistants = assistants or Selector("off", create_assistants("off", ""))
        self.assistant_problem = ""  # why the assistant stays off for the rest of this run
        self.apply_assistant_setting()
        self.parser = LogParser(settings.character)

        self.ui: queue.Queue[Callable[[], None]] = queue.Queue()
        self.tasks: queue.Queue[Callable[[], None]] = queue.Queue()
        self.item: str | None = None
        self.verdicts: list[Verdict] = []
        self.level = self.pending_points = self.deaths = 0
        self.deaths_by_zone: dict[str, int] = {}
        self.zone = ZoneEntered("", "")
        self.events: list[str] = []
        self.last_price = 0.0
        self.auto_limit = conversation.AutoLimit(store)
        self.asking = self.calculating = self.hidden_by_user = self.withdrawn = False
        self.summoned_until = time.time() + SUMMON_S
        self.waiting = ""  # after "Update": "pob" (PoB2's import) or "code" (a build code)
        self.waiting_until = 0.0
        self._loaded_from = ("", "")  # (the downloaded character, the build it became)
        self._declined: set[str] = set()
        self._imported: set[str] = set()  # builds taken from a code: the clipboard keeps them afterwards
        self.pob_install = self.desktop.path_of_building()
        build = self.analyzer.store.path
        self.characters = CharacterWatcher(
            self.pob_install / RESPONSE_FILE if self.pob_install else None,
            loaded_at=build.stat().st_mtime if build.is_file() else None,
        )
        self.foreground_title = ""
        self._visibility_error = ""
        self._stop = threading.Event()
        self._trade_stats: TradeStats | None = None

        actions = window.Actions(
            close=self.hide,
            moved=self.save_position,
            ask=self.ask_question,
            language=self.set_language,
            buttons=lambda: (
                (strings.BUTTON_IMPROVE, self.ask_improvement),
                (strings.BUTTON_PASSIVES, self.show_passives),
                (strings.BUTTON_UPDATE, self.update_build),
            ),
        )
        self.window = window.OverlayWindow(actions, self.desktop.alt_pressed)
        self.root = self.window.root
        self.root.report_callback_exception = lambda _type, value, _trace: self.error(value)
        self._show_with_problem(strings.READY_TITLE, list(strings.READY_LINES), window.GOLD)
        if position:
            self.window.place(0, 0)
            self.root.geometry(f"+{position[0]}+{position[1]}")
        else:
            self.window.place(*(settings.window_position or (None, None)))
        self.withdrawn = True

        threading.Thread(target=self._work, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()
        threading.Thread(target=self._watch_character, daemon=True).start()
        self.tray = Tray(
            lambda: self.ui.put(self.summon),
            lambda: self.ui.put(self.quit),
            tray_class(),
            launch.resource("assets", "icon.ico"),
            visible=tray_icon,
        )
        self.tasks.put(self._start)
        self._tick()

    # --- window -------------------------------------------------------------
    def show(self, *args, **kwargs) -> None:
        self.window.show(*args, **kwargs)

    def _show_with_problem(self, title: str, lines: list[str], colour: str) -> None:
        """For the cards seen on opening, which also have to say why the assistant is off."""
        if self.assistant_problem:
            lines, colour = [*lines, self.assistant_problem], window.AMBER
        self.show(title, lines, colour)

    def post(self, title: str, lines: list[str], colour: str = window.GOLD) -> None:
        """``show`` from a background thread."""
        self.ui.put(lambda: self.show(title, lines, colour))

    def save_position(self) -> None:
        self.store.update(window_position=list(self.window.position))

    def hide(self) -> None:
        self.hidden_by_user = True
        self.summoned_until = 0.0
        self._stop_waiting()

    def summon(self) -> None:
        """From the tray icon or a second launch: show even though the game is not in front."""
        self.hidden_by_user = False
        self.summoned_until = time.time() + SUMMON_S
        self.window.fold(False)

    def quit(self) -> None:
        try:
            self.save_position()
        except Exception:  # closing matters more than remembering where the window was
            logger.exception("could not save the window position")
        self._stop.set()
        self.tray.remove()
        logger.info("closed by the player")
        self.root.destroy()

    def set_language(self, language: str) -> None:
        if language == strings.language():
            return
        strings.use(language)
        if self.assistant_problem:
            self.assistant_problem = self.store.assistant_choice()[1] or self.assistant_problem
        self.window.translate()
        self.refresh_header()
        self._show_with_problem(strings.READY_TITLE, list(strings.READY_LINES), window.GOLD)
        if item := self.item:
            self.tasks.put(lambda: self.compare(item))  # its card again, in the new language
        elif not self.analyzer.store.exists():
            self.show_no_build()
        self.store.update(language=language)  # last: if it cannot be saved, the change still holds for this run

    def refresh_header(self) -> None:
        text = strings.HEADER_LEVEL.format(level=self.level) if self.level else strings.HEADER
        if points := self.pending_points:
            text += strings.HEADER_POINTS.format(count=points, s=_plural(points))
        if deaths := self.deaths:
            text += strings.HEADER_DEATHS.format(count=deaths, s=_plural(deaths))
        self.window.header.config(text=text)

    def _alive(self) -> bool:
        try:
            return bool(self.root.winfo_exists())
        except tk.TclError:
            return False  # already destroyed

    def _tick(self) -> None:
        # Only what was waiting when it started: an action that fails queues its error card for the next one
        for _ in range(self.ui.qsize()):
            if not self._alive():
                return
            action = self.ui.get_nowait()
            try:
                action()
            except Exception as error:
                if self._alive():
                    self.error(error)
        if not self._alive():
            return
        try:
            if self.waiting and time.time() > self.waiting_until:
                self._timed_out()
            self._update_visibility()
            self._visibility_error = ""
        except Exception as error:
            if not self._alive():
                return
            if str(error) != self._visibility_error:  # not ten times a second
                self._visibility_error = str(error)
                self.error(error)
        self.root.after(100, self._tick)

    def _update_visibility(self) -> None:
        title, own = self.desktop.foreground()
        summoned_until = max(self.summoned_until, self.waiting_until)  # in sight while it waits
        visible = should_show(title, own, self.hidden_by_user, summoned_until, time.time())
        if title != self.foreground_title:
            self.foreground_title = title
            if title in GAME_WINDOWS and not self.withdrawn:
                self.root.lift()  # so the price panel does not cover it
        if visible == self.withdrawn:
            self.withdrawn = not visible
            if visible:
                self.root.deiconify()
                self.root.attributes("-topmost", True)
            else:
                self.root.withdraw()

    # --- background work (a single thread uses PoB) ---------------------------
    def _work(self) -> None:
        while not self._stop.is_set():
            task = self.tasks.get()
            try:
                task()
            except Exception as error:
                self.error(error)

    def error(self, error: BaseException) -> None:
        message = f"{type(error).__name__}: {error}"
        logger.error(message, exc_info=error)
        self.post(strings.ERROR_TITLE, [message[:220]], window.RED)

    def _start(self) -> None:
        if not self.analyzer.store.exists():
            self.ui.put(self.show_no_build)
            return
        xml = self.analyzer.store.read()
        base = level = build_xml.level_of(xml)
        log = Path(self.settings.game_log) if self.settings.game_log else None
        if log and log.is_file():
            level = max(level, self.parser.highest_level(log))
        self.level, self.pending_points = level, level - base
        self.ui.put(self.refresh_header)
        if self._convert_again(xml):
            return
        self.analyzer.warm_up()
        if passives.load_cache(self.store.passives_path, xml) is None:
            self.calculate_passives()

    def _convert_again(self, xml: str) -> bool:
        """A character loaded by the version that lost the quest rewards is loaded again, once."""
        wanted = self.store.load().character
        character = self.characters.current()
        if not (wanted and character and character.name.casefold() == wanted.casefold()):
            return False
        if character.level < build_xml.level_of(xml):
            return False  # never back to an older character
        if not import_check.made_by_1_2_0(xml, self.analyzer.store.stamp(), character.response):
            return False
        return self.load_character(character, again=True)

    def show_no_build(self) -> None:
        self._show_with_problem(strings.NO_BUILD_TITLE, [strings.NO_BUILD_LINE], window.AMBER)

    def _watch(self) -> None:
        clipboard = ClipboardWatcher(self.desktop)
        tail: LogTail | None = None
        log = Path(self.settings.game_log) if self.settings.game_log else None
        next_look = 0.0
        while not self._stop.wait(0.25):
            try:
                if tail is None and log and time.monotonic() >= next_look:
                    next_look = time.monotonic() + 5
                    if log.is_file():
                        tail = LogTail(log, self.parser)
                for event in tail.poll() if tail else ():
                    self.ui.put(lambda event=event: self.handle(event))
                wanted = looks_like_code if self.waiting == "code" else None
                if text := clipboard.poll(wanted):
                    if looks_like_code(text):
                        self.ui.put(lambda text=text: self.copied_code(text))
                    else:
                        self.tasks.put(lambda text=text: self.compare(text))
            except Exception as error:
                self.error(error)
                self._stop.wait(5)

    def _watch_character(self) -> None:
        while not self._stop.wait(CHARACTER_POLL_S):
            try:
                if character := self.characters.poll():
                    self.ui.put(lambda character=character: self.character_arrived(character))
            except Exception as error:
                self.error(error)
                self._stop.wait(5)

    # --- items --------------------------------------------------------------
    def compare(self, text: str) -> None:
        if not self.analyzer.store.exists():
            self.ui.put(self.show_no_build)
            return
        verdicts = self.analyzer.compare(text, self.level)
        if verdicts or item_text.has_price(text):
            self.ui.put(lambda: self.present(text, verdicts))

    def present(self, text: str, verdicts: list[Verdict]) -> None:
        """Make a copied item the current one. Only the window's thread changes what is on screen."""
        self.item, self.verdicts = text, verdicts
        if verdicts:
            self.show_item()
            return
        buttons = [(strings.BUTTON_PRICE, self.open_price)]
        self.show(item_text.item_name(text), [strings.CANNOT_COMPARE], window.GOLD, buttons)

    def show_item(self) -> None:
        if self.item is None or not self.verdicts:
            return
        best, text = self.verdicts[0], self.item
        lines = [best.title, *best.detail]
        if len(self.verdicts) > 1:
            other = self.verdicts[1]
            lines.append(
                strings.OTHER_SLOT.format(name=other.replaced or strings.EMPTY_SLOT, phrase=other.rating.phrase.lower())
            )
        buttons: list[window.Button] = [(strings.BUTTON_WHY, self.ask_why)]
        if best.slot:
            buttons.append((strings.BUTTON_EQUIPPED, lambda: self.tasks.put(lambda: self.equip(text, best.slot))))
        if item_text.has_price(text):
            buttons.append((strings.BUTTON_PRICE, self.open_price))
        self.show(best.rating.phrase, lines, RATING_COLOURS[best.rating], buttons)

    def equip(self, text: str, slot: str) -> None:
        self.analyzer.equip(text, slot)
        self.calculate_passives()
        name = item_text.item_name(text)
        self.events.append(strings.EVENT_EQUIPPED.format(name=name))
        self.post(strings.NOTED_TITLE, [strings.NOTED_LINE.format(name=name)], window.GREEN)

    def trade_stats(self) -> TradeStats | None:
        if self._trade_stats is None and (install := find_pob2_install()):
            self._trade_stats = TradeStats.from_pob(install)
        return self._trade_stats

    def open_price(self) -> None:
        """One click opens one page of the trade site. No price is read here."""
        if self.item is None or time.time() - self.last_price < PRICE_EVERY_S:
            return
        try:
            search = market.build_search(self.item, self.trade_stats(), self.settings.league)
        except Exception as error:
            self.show(strings.PRICE_TITLE, [strings.PRICE_FAILED.format(reason=error)], window.AMBER)
            return
        self.last_price = time.time()
        self.desktop.open_url(search.url)
        lines = [
            strings.PRICE_OPENED.format(name=item_text.item_name(self.item)),
            strings.PRICE_SEARCHED.format(filters="; ".join(search.searched)[:330]),
            strings.PRICE_ADVICE,
        ]
        back = [(strings.BUTTON_BACK, self.show_item)] if self.verdicts else []
        self.show(strings.PRICE_TITLE, lines, window.GOLD, back)

    # --- game events ----------------------------------------------------------
    def handle(self, event: Event) -> None:
        match event:
            case ZoneEntered():
                if event.area != self.zone.area:
                    self.zone = event
                    if event.area.startswith("Map"):  # each map run is a new place
                        self.deaths_by_zone.pop(event.area, None)
                    self.deaths = self.deaths_by_zone.get(event.area, 0)
            case LevelUp():
                self.level = event.level
                self.pending_points += 1
                self.events.append(strings.EVENT_LEVEL.format(level=self.level))
                self.show_passives(strings.LEVEL_UP_TITLE.format(level=self.level))
            case Died():
                self.deaths += 1
                self.deaths_by_zone[self.zone.area] = self.deaths
                self.events.append(
                    strings.EVENT_DEATH.format(
                        zone=self.zone.area or strings.UNKNOWN_ZONE, level=self.zone.level or "?"
                    )
                )
                if self.deaths >= 2:
                    prompt = strings.ASK_DEATHS.format(count=self.deaths)
                    self.ask_assistant(prompt, strings.ASK_DEATHS_TITLE, auto=True)
        self.refresh_header()

    # --- the character --------------------------------------------------------
    def build_level(self) -> int:
        store = self.analyzer.store
        return build_xml.level_of(store.read()) if store.exists() else 0

    def stale_warning(self) -> str:
        """What every advice has to say while the loaded character is behind the real one."""
        build = self.build_level()
        return strings.STALE_BUILD.format(build=build, actual=self.level) if 0 < build < self.level else ""

    def update_build(self) -> None:
        """The Update button: take the build code just copied, or else help the player get the character."""
        if self.waiting:
            self._stop_waiting()
            self.show(strings.UPDATE_TITLE, [strings.UPDATE_STOPPED])
            return
        text = self.desktop.read_clipboard()  # one read per click
        problem: list[str] = []
        if looks_like_code(text):
            try:
                xml = decode_code(text)
            except ValueError as error:
                problem = [str(error)]
            else:
                if self._is_news(xml):
                    self.tasks.put(lambda: self.import_build(xml))
                    return
        program = self.pob_install / PROGRAM if self.pob_install else None
        if program is None or not program.is_file():
            self.wait_for_code()
            return
        try:
            self.desktop.show_path_of_building(program)
        except OSError as error:
            logger.warning("could not open Path of Building: %s", error)
            self.wait_for_code()
            return
        self._wait_for("pob")
        buttons = [(strings.BUTTON_USE_CODE, self.wait_for_code)]
        self.show(strings.UPDATE_TITLE, [*problem, *strings.POB_STEPS], window.GOLD, buttons)

    def _is_news(self, xml: str) -> bool:
        """Whether a code found on the clipboard is not an old one: taking it must never go backwards."""
        store = self.analyzer.store
        if xml in self._imported or (store.exists() and xml == store.read()):
            return False
        return build_xml.level_of(xml) >= self.build_level()

    def wait_for_code(self) -> None:
        """Open the page that gives build codes and take the first good one the player copies."""
        self._wait_for("code")
        self.desktop.open_url(BUILD_CODE_URL)
        self.show(strings.UPDATE_TITLE, list(strings.UPDATE_STEPS))

    def _wait_for(self, what: str) -> None:
        self.waiting, self.waiting_until = what, time.time() + UPDATE_WAIT_S
        self.hidden_by_user = False

    def _stop_waiting(self) -> None:
        self.waiting, self.waiting_until = "", 0.0

    def _timed_out(self) -> None:
        line = strings.UPDATE_TIMED_OUT
        if self.waiting == "pob":
            name = self.store.load().character
            line = strings.POB_TIMED_OUT.format(name=name) if name else strings.POB_TIMED_OUT_ANY
        self._stop_waiting()
        self.show(strings.UPDATE_TITLE, [line], window.AMBER)

    def copied_code(self, text: str) -> None:
        """Something like a build code was copied while waiting for one."""
        if self.waiting != "code":
            return
        try:
            xml = decode_code(text)
        except ValueError as error:
            lines = [strings.UPDATE_BAD_CODE.format(reason=error), *strings.UPDATE_STEPS]
            self.show(strings.UPDATE_TITLE, lines, window.AMBER)
            return
        self._stop_waiting()
        self.tasks.put(lambda: self.import_build(xml))

    def import_build(self, xml: str) -> None:
        try:
            level = self.analyzer.store.import_xml(xml)
        except Exception as error:
            self.post(strings.UPDATE_FAILED, [str(error)], window.AMBER)
            return
        self._imported.add(xml)
        self._loaded(level)

    def character_arrived(self, character: Character) -> None:
        """Path of Building downloaded a character: load it if it is the player's."""
        wanted = self.store.load().character
        if wanted:
            if wanted.casefold() == character.name.casefold():
                self.tasks.put(lambda: self.load_character(character))
            return
        if character.name.casefold() in self._declined:
            return
        buttons = [
            (strings.BUTTON_YES, lambda: self.accept_character(character)),
            (strings.BUTTON_NO, lambda: self.decline_character(character)),
        ]
        line = strings.POB_CHARACTER.format(name=character.name, level=character.level)
        self.summoned_until = time.time() + SUMMON_S
        self.show(strings.POB_TITLE, [line], window.GOLD, buttons)

    def accept_character(self, character: Character) -> None:
        self.store.update(character=character.name)
        self.parser.follow(character.name)  # level ups and deaths are followed from now on
        self.show(strings.POB_TITLE, [])
        self.tasks.put(lambda: self.load_character(character))

    def decline_character(self, character: Character) -> None:
        self._declined.add(character.name.casefold())
        self.show(strings.POB_TITLE, [strings.POB_DECLINED])

    def load_character(self, character: Character, again: bool = False) -> bool:
        """Make the build from a downloaded character. ``again`` replaces what an older version made of it."""
        store = self.analyzer.store
        previous = store.read() if store.exists() else ""
        stamp = store.stamp()
        made = None
        try:
            if (character.digest, previous) == self._loaded_from:
                xml = previous
            else:
                made = self.analyzer.import_character(character.response, previous)
                xml = made.xml
            if made and xml == previous:  # this converter makes what is already loaded: do not redo it at every start
                store.write_stamp(converted=True)
            if xml == previous:  # nothing new: only worth saying to someone who is waiting
                self._loaded_from = (character.digest, xml)
                if self.waiting:
                    line = strings.POB_SAME.format(level=build_xml.level_of(xml))
                    self.ui.put(self._stop_waiting)
                    self.post(strings.UPDATED_TITLE, [line, *_unread_lines(made)], window.GREEN)
                return False
            level = store.import_xml(xml, converted=True)
        except Exception as error:
            logger.warning("could not load the character from Path of Building: %s", str(error)[:200])
            told = stamp.get("failed") == character.digest
            with contextlib.suppress(OSError):
                store.mark_failed(character.digest)
            if self.waiting or not told:  # once per download, unless someone is waiting for it
                self.post(strings.UPDATE_FAILED, [str(error)[:220]], window.AMBER)
            return False
        self._loaded_from = (character.digest, xml)
        self._loaded(level, *([strings.POB_RECONVERTED] if again else []), *_unread_lines(made))
        return True

    def _loaded(self, level: int, *notes: str) -> None:
        self.level, self.pending_points = max(self.level, level), max(0, self.level - level)
        self.calculate_passives()

        def done() -> None:
            self._stop_waiting()
            self.summoned_until = max(self.summoned_until, time.time() + SUMMON_S)
            self.refresh_header()
            extra = [line for line in (*notes, self.stale_warning()) if line]
            self.show(strings.UPDATED_TITLE, [strings.UPDATED_LINE.format(level=level), *extra], window.GREEN)

        self.ui.put(done)

    # --- passives ---------------------------------------------------------------
    def calculate_passives(self) -> None:
        if self.calculating:
            return
        self.calculating = True

        def work() -> None:
            try:
                while not self._stop.is_set():
                    build = self.analyzer.store.read()
                    passives.run_in_background_process(self.analyzer.store.path, self.store.passives_path)
                    if self.analyzer.store.read() == build:  # it may have changed meanwhile
                        break
            except Exception as error:
                self.error(error)
            finally:
                self.calculating = False

        threading.Thread(target=work, daemon=True).start()

    def show_passives(self, title: str = "", kind: str = "") -> None:
        title = title or strings.PASSIVES_TITLE
        if not self.analyzer.store.exists():
            self.show_no_build()
            return
        xml = self.analyzer.store.read()
        warning = self.stale_warning()
        head, colour = ([warning], window.AMBER) if warning else ([], window.GOLD)
        buttons: list[window.Button] = [(strings.BUTTON_UPDATE, self.update_build)] if warning else []
        options = None if self.calculating else passives.load_cache(self.store.passives_path, xml)
        if options is None:
            line = strings.PASSIVES_BUSY if self.calculating else strings.PASSIVES_STARTED
            self.calculate_passives()
            self.show(title, [*head, line], colour, buttons)
            return
        picks = passives.picks(options)
        if not picks:
            self.show(title, [*head, strings.PASSIVES_NONE], colour, buttons)
            return
        kind = kind if kind in picks else next(iter(picks))
        option = picks[kind]
        labels = {"damage": strings.PASSIVES_DAMAGE, "defence": strings.PASSIVES_DEFENCE}
        label = labels[kind]
        for other, best in picks.items():
            if best == option and other != kind:
                label = strings.PASSIVES_BOTH
            elif best != option:
                text = strings.BUTTON_SEE_DAMAGE if other == "damage" else strings.BUTTON_SEE_DEFENCE
                buttons.insert(0, (text, lambda other=other: self.show_passives(title, other)))
        lines = [*head, *passives.describe(option, label), strings.PASSIVES_FOOTER]
        self.show(title, lines, colour, buttons)

    # --- assistant ------------------------------------------------------------
    def ask_improvement(self) -> None:
        self.ask_assistant(strings.ASK_IMPROVE, strings.ASK_IMPROVE_TITLE, note=self.stale_warning())

    def ask_why(self) -> None:
        if self.item is not None:
            self.ask_assistant(conversation.why_request(self.item, self.verdicts), strings.ASK_WHY_TITLE)

    def ask_question(self) -> None:
        question = self.window.entry.get().strip()
        if not question:
            return
        self.window.entry.delete(0, "end")
        self.ask_assistant(conversation.question_request(question, self.item), question[:38])

    def apply_assistant_setting(self) -> bool:
        """Read it from disk again, so "off" counts from the next query on. True when a problem is first found."""
        choice, problem = self.store.assistant_choice()
        found = bool(problem) and not self.assistant_problem
        if found:
            logger.warning(problem)
            self.assistant_problem = problem
        settings = self.store.load()
        choice = "off" if self.assistant_problem else choice
        self.assistants.use(choice, settings.model, settings.web_search)
        return found

    def ask_assistant(self, request: str, title: str, auto: bool = False, note: str = "") -> None:
        """``note`` is something the card must say whatever the assistant answers."""
        if self.asking:
            return
        new_problem = self.apply_assistant_setting()
        if (status := self.assistants.status) is not Status.READY:
            if not auto or new_problem:
                message = strings.ASSISTANT_OFF if status is Status.OFF else strings.ASSISTANT_MISSING
                self.show(title, [self.assistant_problem or message], window.AMBER)
            return
        if not self.analyzer.store.exists():
            if not auto:
                self.show_no_build()
            return
        if auto and not self.auto_limit.spend():
            return
        self.asking = True
        head = [note] if note else []
        thinking = strings.ASSISTANT_THINKING_WEB if self.assistants.searches else strings.ASSISTANT_THINKING
        self.show(title, [*head, thinking])
        events, zone = list(self.events), self.zone

        def prepare() -> None:
            try:
                prompt = self._context(request, events, zone)
            except Exception:
                self.asking = False
                raise
            threading.Thread(target=answer, args=(prompt,), daemon=True).start()

        def answer(prompt: str) -> None:
            credit = ""
            try:
                self.apply_assistant_setting()  # preparing the question takes a while
                reply, name = self.assistants.ask(prompt)
                ok, text = reply.ok, self.assistant_problem or reply.text
                if ok and conversation.is_off_topic(text):
                    text = strings.OFF_TOPIC_REPLY
                if name:
                    credit = strings.ASSISTANT_CREDIT.format(name=name)
            except Exception as error:
                ok, text = False, f"{type(error).__name__}: {error}"
            colour = window.GOLD if ok else window.RED

            def done() -> None:
                self.asking = False  # together with the card: a late answer must not cover a newer one
                self.show(title, [*head, conversation.clip(conversation.plain(text))], colour, credit=credit)

            self.ui.put(done)

        self.tasks.put(prepare)

    def _context(self, request: str, events: list[str], zone: ZoneEntered) -> str:
        notes = None
        if self.store.notes_path.is_file():
            notes = self.store.notes_path.read_text(encoding="utf-8-sig", errors="replace")
        summary = self.analyzer.summary()
        xml = self.analyzer.store.read()
        return conversation.build_prompt(
            request,
            character=summary,
            build_level=build_xml.level_of(xml),
            level=self.level,
            points=self.pending_points,
            league=self.store.load().league,
            taken=passives.taken_passives(xml),
            nearby=passives.load_cache(self.store.passives_path, xml) or [],
            notes=notes,
            zone=zone.area,
            zone_level=zone.level,
            events=events,
        )


def prepare_data(store: SettingsStore) -> None:
    """What the first run needs: settings file, detected paths and the notes template."""
    strings.use(store.load().language)
    if not store.path.exists():
        store.update()
    detect.detect_missing(store)
    if not store.notes_path.exists():
        write_text(store.notes_path, strings.NOTES_TEMPLATE)


def run() -> int:
    if not claim_single_instance(mutex_name()):
        wake(tray_class())  # already open: show it
        return 0
    store = SettingsStore()
    handler = logbook.open_log(store.log_path)
    faults = open(store.faults_path, "a", encoding="utf-8")  # noqa: SIM115 - open as long as the process
    faulthandler.enable(faults)  # if Python itself crashes, this says where
    logger.info("opened %s %s", APP_NAME, __version__)
    enable_dpi_awareness()
    try:
        prepare_data(store)
        app = CoachApp(store)
        app.root.mainloop()
    except Exception:
        logger.exception("crashed")
        return 1
    finally:
        pob_engine.shutdown()
        with contextlib.suppress(ValueError):
            faulthandler.disable()
        logbook.close_log(handler)
    return 0

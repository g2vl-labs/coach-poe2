import pytest

from coach_poe2 import conversation, strings
from coach_poe2.passives import Node
from coach_poe2.settings import SettingsStore
from samples import options


def test_automatic_calls_are_rationed(store, monkeypatch):
    now = [1_000_000.0]
    monkeypatch.setattr(conversation.time, "time", lambda: now[0])
    limit = conversation.AutoLimit(store)
    assert limit.spend()
    now[0] += 299
    assert not limit.spend()
    for _ in range(19):
        now[0] += 301
        assert limit.spend()
    now[0] += 301
    assert not limit.spend()
    assert store.load().auto_count == 20
    assert not conversation.AutoLimit(SettingsStore()).spend()  # the daily count survives a restart
    store.update(auto_day="2000-01-01")
    assert limit.spend() and store.load().auto_count == 1


def prompt(**changes) -> str:
    known = {
        "character": "CHARACTER",
        "build_level": 10,
        "level": 12,
        "points": 2,
        "league": "Test League",
        "taken": [Node("Test Ascendancy", True, True, False, ["+1 to Test", "another line"])],
        "nearby": options(),
        "notes": None,
        "zone": "",
        "zone_level": "",
        "events": [f"event {n}" for n in range(10)],
    }
    request = conversation.question_request("q" * 700, "i" * 4000)
    return conversation.build_prompt(request, **{**known, **changes})


def test_prompt_carries_the_context():
    text = prompt()
    assert "CHARACTER" in text and "Loaded character: level 10. Actual level: 12, 2 points" in text
    assert "WARNING: the loaded character is behind" in text and "LEAGUE: Test League" in text
    assert "- Test Ascendancy (ascendancy): +1 to Test; another line" in text
    assert "Test Dodge [12% increased Evasion Rating] → Shimmering [20% increased" in text
    assert "Evasion 100 → 150, ES 10 → 20; Estimated total defence 1000 → 1050" in text
    assert "count on: if you haven't been Hit Recently" in text and "Shimmering Mirage" in text
    assert "NOTES\nnone" in text and "ZONE: ? level ?" in text
    assert "event 2" in text and "event 1;" not in text
    assert "q" * 600 in text and "q" * 601 not in text
    assert "i" * 3000 in text and "i" * 3001 not in text


def test_an_up_to_date_character_carries_no_warning():
    text = prompt(build_level=12, points=0, taken=[], nearby=[])
    assert "WARNING" not in text
    assert "TAKEN (game text):\nnot available" in text and "estimates):\nnot calculated" in text


def test_the_context_is_bounded():
    many = [Node(f"Node {n}", False, True, False, ["x" * 200]) for n in range(100)]
    text = prompt(taken=many, nearby=options() * 40, notes="n" * 10_000)
    assert len(text) < 18_000
    assert "n" * 4000 in text and "n" * 4001 not in text


def test_the_prompt_in_spanish():
    strings.use("es")
    try:
        text = prompt()
    finally:
        strings.use("en")
    assert "defensa total estimada" in text.lower() and "Actual" not in text


@pytest.mark.parametrize("answer", ["OFF_TOPIC", " off_topic. ", '"OFF_TOPIC"', "**Off-Topic**", "OFF TOPIC!\n"])
def test_the_off_topic_word(answer):
    assert conversation.is_off_topic(answer)


@pytest.mark.parametrize(
    "answer", ["", "Off topic questions aside, take Shimmering.", "OFF_TOPIC, but here it is: 100"]
)
def test_a_real_answer_is_not_swallowed(answer):
    assert not conversation.is_off_topic(answer)


def test_markdown_is_not_shown():
    assert conversation.plain("## Take **Shimmering** (`2` points)\n- one") == "Take Shimmering (2 points)\n- one"


def test_a_long_answer_is_cut_between_words():
    text = "word " * 400
    cut = conversation.clip(text)
    assert len(cut) <= conversation.ANSWER_LIMIT + 1 and cut.endswith("word…")
    assert conversation.clip("short") == "short"

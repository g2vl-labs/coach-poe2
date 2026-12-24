from coach_poe2 import conversation
from coach_poe2.passives import PassiveOption
from coach_poe2.settings import SettingsStore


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


def test_prompt_carries_the_context():
    prompt = conversation.build_prompt(
        conversation.question_request("q" * 700, "i" * 4000),
        character="CHARACTER",
        level=12,
        points=2,
        notes=None,
        passives=[PassiveOption("Big Node", 2, 5.0, -1.0, [], [])],
        zone="",
        zone_level="",
        events=[f"event {n}" for n in range(10)],
    )
    assert "CHARACTER" in prompt and "Nivel real 12, 2 puntos" in prompt
    assert "Big Node (2 puntos: daño +5%, aguante -1%)" in prompt
    assert "NOTAS\nninguna" in prompt and "ZONA: ? nivel ?" in prompt
    assert "event 2" in prompt and "event 1;" not in prompt
    assert "q" * 600 in prompt and "q" * 601 not in prompt
    assert "i" * 3000 in prompt and "i" * 3001 not in prompt

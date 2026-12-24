from pathlib import Path

import pytest

from coach_poe2.settings import HOME_VARIABLE, SettingsStore


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """No test ever touches the real data folder."""
    folder = tmp_path / "home"
    monkeypatch.setenv(HOME_VARIABLE, str(folder))
    return folder


@pytest.fixture
def store(home: Path) -> SettingsStore:
    return SettingsStore()

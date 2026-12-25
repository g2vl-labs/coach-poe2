import re
from string import Formatter

import pytest

from coach_poe2 import strings
from coach_poe2.engine import Rating
from coach_poe2.strings import en, es


@pytest.fixture(autouse=True)
def default_language():
    yield
    strings.use(strings.DEFAULT_LANGUAGE)


def texts(module) -> dict[str, object]:
    return {name: value for name, value in vars(module).items() if name.isupper()}


def fields(text) -> set[str]:
    joined = "\n".join(text) if isinstance(text, tuple) else text
    return {name for _, name, _, _ in Formatter().parse(joined) if name}


def test_both_languages_have_the_same_texts_and_fields():
    assert texts(en).keys() == texts(es).keys()
    for name, text in texts(en).items():
        assert text and type(text) is type(texts(es)[name]), name
        assert fields(text) == fields(texts(es)[name]), name


def test_english_has_no_spanish_left():
    for name, text in texts(en).items():
        assert not re.search(r"[áéíóúñ¿¡]", str(text)), name


def test_the_instructions_survive_a_command_line():
    for module in (en, es):
        for prompt in (module.SYSTEM_PROMPT, module.SYSTEM_PROMPT_WEB):
            assert '"' not in prompt and "%VAR" not in prompt


def test_changing_language():
    assert strings.language() == "en" and Rating.YES.phrase == "EQUIP IT"
    strings.use("es")
    assert strings.BUTTON_PRICE == "Precio" and Rating.YES.phrase == "PONÉTELO"
    strings.use("xx")
    assert strings.language() == "en" and strings.BUTTON_PRICE == "Price"


def test_the_language_is_a_setting(store):
    assert store.load().language == "en"
    store.update(language="es")
    assert store.load().language == "es"

import base64
import secrets
import zlib

import pytest

from coach_poe2 import build_xml
from coach_poe2.build_store import CONVERTER, BuildStore, decode_code, looks_like_code
from samples import BUILD_XML
from samples import build_code as code


@pytest.fixture
def builds(tmp_path):
    return BuildStore(tmp_path / "build")


def test_import_saves_the_build(builds):
    assert builds.import_code("  " + code(BUILD_XML) + "\n") == 40
    assert "Old Loop" in builds.read()
    assert (builds.folder / "nv40.xml").is_file()


def test_import_keeps_the_previous_one(builds):
    builds.import_code(code(BUILD_XML))
    builds.import_code(code(BUILD_XML.replace('level="40"', 'level="41"')))
    assert 'level="40"' in (builds.folder / "actual_anterior.xml").read_text(encoding="utf-8")
    assert 'level="41"' in builds.read()


def test_another_class_is_rejected(builds):
    builds.import_code(code(BUILD_XML))
    with pytest.raises(ValueError, match="Witch"):
        builds.import_code(code(BUILD_XML.replace('className="Monk"', 'className="Witch"')))
    assert 'className="Monk"' in builds.read()


@pytest.mark.parametrize("bad", ["hola", "A" * 600, "not base64! " * 100, "B" * 400_001, code("<x>" * 100)])
def test_rubbish_is_rejected(builds, bad):
    with pytest.raises(ValueError):
        builds.import_code(bad)
    assert not builds.exists()


def untouched(builds: BuildStore) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in builds.folder.iterdir()}


def rejected(builds: BuildStore, bad: str, reason: str) -> None:
    builds.import_code(code(BUILD_XML))
    before = untouched(builds)
    with pytest.raises(ValueError, match=reason):
        builds.import_code(bad)
    assert untouched(builds) == before


@pytest.mark.parametrize("kept", [0.5, 0.9, -8, -5, -1])
def test_a_truncated_code_is_rejected(builds, kept):
    whole = code(BUILD_XML.replace('level="40"', 'level="90"')).rstrip("=")
    cut = whole[: kept if kept < 0 else int(len(whole) * kept)]
    rejected(builds, cut, "incomplete")


def test_an_oversize_code_is_rejected(builds):
    # The start alone already has a level, a class and a tree: cut at the limit it would look usable
    huge = BUILD_XML.replace('level="40"', 'level="90"').replace("</PathOfBuilding2>", " " * 8_000_000)
    rejected(builds, code(huge + "</PathOfBuilding2>"), "too big")


def test_an_unclosed_document_is_rejected(builds):
    unclosed = BUILD_XML.replace('level="40"', 'level="90"').replace("</PathOfBuilding2>", "")
    raw = base64.urlsafe_b64encode(zlib.compress((unclosed + " " * 2000 + secrets.token_hex(400)).encode()))
    rejected(builds, raw.decode(), "incomplete")


def test_what_looks_like_a_build_code():
    assert looks_like_code(f"  {code(BUILD_XML)}\n")
    assert not looks_like_code("hola") and not looks_like_code("a password with spaces " * 40)
    assert not looks_like_code("Item Class: Rings\n" + "x" * 900)
    assert 'level="40"' in decode_code(code(BUILD_XML))


def test_a_custom_modifier_goes_into_the_config_in_use():
    config = '<Config activeConfigSet="2"><ConfigSet id="1"></ConfigSet><ConfigSet id="2" title="b"></ConfigSet>'
    xml = BUILD_XML.replace("</PathOfBuilding2>", config + "</Config></PathOfBuilding2>")
    changed = build_xml.with_custom_modifier(xml, '10% increased "A" isn\'t <B>')
    assert changed is not None
    block = changed[changed.index('<ConfigSet id="2"') :]
    assert "<CustomModifierBlock" in block and '10% increased "A" isn\'t &lt;B&gt;' in block
    assert "CustomModifierBlock" not in changed[: changed.index('<ConfigSet id="2"')]
    assert build_xml.with_custom_modifier(BUILD_XML, "x") is None


def test_how_the_build_was_made_is_noted(builds):
    assert builds.stamp() == {}
    builds.import_xml(BUILD_XML, converted=True)
    assert builds.stamp() == {"converter": CONVERTER}
    builds.replace(BUILD_XML)  # equipping something keeps it
    assert builds.stamp()["converter"] == CONVERTER
    builds.import_code(code(BUILD_XML))  # a build code is not a converted character, and is marked as such
    assert builds.stamp() == {"converter": CONVERTER, "source": "code"}
    builds.mark_failed("abc")
    assert builds.stamp() == {"converter": CONVERTER, "source": "code", "failed": "abc"}

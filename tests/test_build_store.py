import base64
import secrets
import zlib

import pytest

from coach_poe2.build_store import BuildStore
from samples import BUILD_XML


def code(xml: str) -> str:
    padded = xml + "<!--" + secrets.token_hex(400) + "-->"  # real codes are long
    return base64.urlsafe_b64encode(zlib.compress(padded.encode())).decode()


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
    rejected(builds, cut, "incompleto")


def test_an_oversize_code_is_rejected(builds):
    # The start alone already has a level, a class and a tree: cut at the limit it would look usable
    huge = BUILD_XML.replace('level="40"', 'level="90"').replace("</PathOfBuilding2>", " " * 8_000_000)
    rejected(builds, code(huge + "</PathOfBuilding2>"), "demasiado grande")


def test_an_unclosed_document_is_rejected(builds):
    unclosed = BUILD_XML.replace('level="40"', 'level="90"').replace("</PathOfBuilding2>", "")
    raw = base64.urlsafe_b64encode(zlib.compress((unclosed + " " * 2000 + secrets.token_hex(400)).encode()))
    rejected(builds, raw.decode(), "incompleto")

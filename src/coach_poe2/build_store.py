"""The player's character: the build file and how a new one is imported."""

from __future__ import annotations

import base64
import binascii
import json
import re
import zlib
from pathlib import Path
from xml.etree import ElementTree

from . import build_xml, strings
from .files import read_json, write_text

# Noted with every build. One without the note is from 1.2.0 or before
CONVERTER = 2

_CODE_RE = re.compile(r"[A-Za-z0-9_\-+/=]{500,400000}")
_MAX_XML_BYTES = 8_000_000


def _decode(code: str) -> bytes:
    """The whole XML inside a build code. Anything short of whole must never replace the character."""
    standard = code.replace("-", "+").replace("_", "/") + "=" * (-len(code) % 4)
    inflater = zlib.decompressobj()
    try:
        data = inflater.decompress(base64.b64decode(standard), _MAX_XML_BYTES)
    except (binascii.Error, zlib.error) as error:
        raise ValueError(strings.CODE_DAMAGED) from error
    if inflater.unconsumed_tail or (not inflater.eof and len(data) >= _MAX_XML_BYTES):
        raise ValueError(strings.CODE_TOO_BIG)
    if not inflater.eof or inflater.unused_data:
        raise ValueError(strings.CODE_DAMAGED)
    _check_complete(data)
    return data


def _check_complete(data: bytes | str) -> None:
    try:
        ElementTree.fromstring(data)  # a document whose root is not closed does not parse
    except ElementTree.ParseError as error:
        raise ValueError(strings.CODE_DAMAGED) from error


def looks_like_code(text: str) -> bool:
    """Something that could be a build code. Anything else is never looked at further."""
    return bool(_CODE_RE.fullmatch(text.strip()))


def decode_code(code: str) -> str:
    """The build XML inside a whole, valid code; ValueError otherwise."""
    if not looks_like_code(code):
        raise ValueError(strings.NOT_A_CODE)
    xml = _decode(code.strip()).decode("utf-8")
    build_xml.level_of(xml)
    build_xml.class_of(xml)
    build_xml.allocated_nodes(xml)
    return xml


class BuildStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.path = folder / "actual.xml"
        self.stamp_path = folder / "character.json"

    def exists(self) -> bool:
        return self.path.is_file()

    def read(self) -> str:
        return self.path.read_text(encoding="utf-8")

    def stamp(self) -> dict:
        """How the current build was made when it came from a downloaded character, or {}."""
        stamp = read_json(self.stamp_path)
        return stamp if isinstance(stamp, dict) else {}

    def write_stamp(self, converted: bool) -> None:
        """How the current build came to be: ``converted`` from a downloaded character, or a build code the
        player brought, which no later version may redo."""
        made = {} if converted else {"source": "code"}
        write_text(self.stamp_path, json.dumps({"converter": CONVERTER, **made}))

    def mark_failed(self, digest: str) -> None:
        """Remember the download that could not be loaded. It says nothing about the current build."""
        write_text(self.stamp_path, json.dumps({**self.stamp(), "failed": digest}))

    def replace(self, xml: str, previous: str | None = None) -> None:
        """Save ``xml`` as the current build, keeping a copy of the one it replaces."""
        if previous is not None:
            write_text(self.folder / "actual_anterior.xml", previous)
        write_text(self.path, xml)

    def import_code(self, code: str) -> int:
        """A build code from Path of Building (or solvedexile) becomes the current build. Returns its level."""
        return self.import_xml(decode_code(code))

    def import_xml(self, xml: str, converted: bool = False) -> int:
        """A whole build document becomes the current one, if it is the same class. Returns its level.

        ``converted`` when the document was made from a downloaded character.
        """
        _check_complete(xml.encode("utf-8"))
        level = build_xml.level_of(xml)
        build_xml.allocated_nodes(xml)
        new_class = build_xml.class_of(xml)
        previous = None
        if self.exists():
            previous = self.read()
            old_class = build_xml.class_of(previous)
            if new_class != old_class:
                raise ValueError(strings.OTHER_CLASS.format(new=new_class, old=old_class, path=self.path))
        write_text(self.folder / f"nv{level}.xml", xml)
        self.replace(xml, previous)
        self.write_stamp(converted)
        return level

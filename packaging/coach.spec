# PyInstaller build: a folder with a windowed executable. Run through packaging/build.ps1.
import re
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
SOURCE = ROOT / "src"
VENDOR = "coach_poe2/_vendor/path_of_assistant"
ICON = ROOT / "assets" / "icon.ico"

VERSION = re.search(r'__version__ = "([^"]+)"', (SOURCE / "coach_poe2" / "__init__.py").read_text(encoding="utf-8"))[1]
NUMBERS = tuple(int(n) for n in re.findall(r"\d+", VERSION)[:3]) + (0,)

datas = [
    (str(SOURCE / VENDOR / "pob_engine" / "headless.lua"), f"{VENDOR}/pob_engine"),
    (str(SOURCE / VENDOR / "LICENSE"), VENDOR),
    (str(SOURCE / VENDOR / "NOTICE"), VENDOR),
]
if (ROOT / "LICENSE").is_file():
    datas.append((str(ROOT / "LICENSE"), "."))
if ICON.is_file():
    datas.append((str(ICON), "assets"))

strings = [
    StringStruct("CompanyName", "gastongv"),
    StringStruct("FileDescription", "Coach PoE2"),
    StringStruct("FileVersion", VERSION),
    StringStruct("InternalName", "CoachPoE2"),
    StringStruct("OriginalFilename", "CoachPoE2.exe"),
    StringStruct("ProductName", "Coach PoE2"),
    StringStruct("ProductVersion", VERSION),
]
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS),
    kids=[
        StringFileInfo([StringTable("040904B0", strings)]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(SOURCE)],
    datas=datas,
    hiddenimports=["coach_poe2._vendor.path_of_assistant.pob_engine.worker"],
    excludes=["pytest", "ruff", "setuptools", "pip"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CoachPoE2",
    console=False,
    disable_windowed_traceback=True,
    upx=False,
    icon=str(ICON) if ICON.is_file() else None,
    version=version_info,
)
COLLECT(exe, a.binaries, a.datas, name="CoachPoE2", upx=False)

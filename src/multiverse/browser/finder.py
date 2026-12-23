"""Find a genuine, installed Chrome or Edge.

Other Chromium browsers can register themselves under the name "chrome.exe",
so the publisher and product recorded in the file are always checked.
"""

from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from multiverse.errors import BrowserNotFoundError


class BrowserKind(str, Enum):
    CHROME = "chrome"
    EDGE = "edge"


@dataclass(frozen=True)
class BrowserInfo:
    kind: BrowserKind
    path: Path
    version: str


@dataclass(frozen=True)
class FileIdentity:
    company: str
    product: str
    version: str


_EXECUTABLE = {BrowserKind.CHROME: "chrome.exe", BrowserKind.EDGE: "msedge.exe"}
_IDENTITY = {
    BrowserKind.CHROME: ("Google LLC", "Google Chrome"),
    BrowserKind.EDGE: ("Microsoft Corporation", "Microsoft Edge"),
}
_INSTALL_FOLDER = {
    BrowserKind.CHROME: Path("Google/Chrome/Application"),
    BrowserKind.EDGE: Path("Microsoft/Edge/Application"),
}


def read_file_identity(path: Path) -> FileIdentity | None:
    """Read publisher, product and version from a Windows executable."""
    version_dll = ctypes.WinDLL("version", use_last_error=True)
    size = version_dll.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    if not version_dll.GetFileVersionInfoW(str(path), 0, size, data):
        return None

    def query(block: str) -> tuple[ctypes.c_void_p, int] | None:
        pointer, length = ctypes.c_void_p(), ctypes.c_uint()
        found = version_dll.VerQueryValueW(
            data, block, ctypes.byref(pointer), ctypes.byref(length)
        )
        return (pointer, length.value) if found and length.value else None

    translation = query("\\VarFileInfo\\Translation")
    if translation is None:
        return None
    language, codepage = ctypes.cast(
        translation[0], ctypes.POINTER(ctypes.c_ushort * 2)
    ).contents

    def text(field: str) -> str:
        value = query(f"\\StringFileInfo\\{language:04x}{codepage:04x}\\{field}")
        return ctypes.wstring_at(value[0]) if value else ""

    return FileIdentity(text("CompanyName"), text("ProductName"), text("ProductVersion"))


def inspect_browser(path: Path, kind: BrowserKind) -> BrowserInfo | None:
    """Return browser details, or None if the file is not the genuine browser."""
    if not path.is_file():
        return None
    identity = read_file_identity(path)
    if identity is None or (identity.company, identity.product) != _IDENTITY[kind]:
        return None
    return BrowserInfo(kind, path, identity.version)


def _registry_path(hive_name: str, executable: str) -> Path | None:
    import winreg

    key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{executable}"
    try:
        value = winreg.QueryValue(getattr(winreg, hive_name), key)
    except OSError:
        return None
    return Path(value.strip('"')) if value else None


def candidate_paths(kind: BrowserKind) -> Iterator[Path]:
    """Yield possible locations, machine-wide installations first."""
    executable = _EXECUTABLE[kind]
    machine = _registry_path("HKEY_LOCAL_MACHINE", executable)
    if machine:
        yield machine
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(variable)
        if base:
            yield Path(base) / _INSTALL_FOLDER[kind] / executable
    user = _registry_path("HKEY_CURRENT_USER", executable)
    if user:
        yield user


def find_browser(kind: BrowserKind | str | None = None) -> BrowserInfo:
    """Find one browser. Without a kind, prefer Chrome and then Edge."""
    if sys.platform != "win32":
        raise BrowserNotFoundError("Multiverse v1 supports Windows only.")
    kinds = [BrowserKind(kind)] if kind is not None else list(BrowserKind)
    for wanted in kinds:
        for path in candidate_paths(wanted):
            info = inspect_browser(path, wanted)
            if info:
                return info
    names = " or ".join(k.value.title() for k in kinds)
    raise BrowserNotFoundError(f"{names} is not installed on this computer.")

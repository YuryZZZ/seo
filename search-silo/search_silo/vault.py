"""Local credential vault for the desktop app.

One JSON document per user, outside the repository:
  Windows  %LOCALAPPDATA%\\SearchSilo\\vault.bin, encrypted with DPAPI (only this Windows user can read it)
  other    ~/.config/search-silo/vault.json, file mode 0600, NOT encrypted (`Vault.protection` says so)
SEARCH_SILO_HOME overrides the folder. Values never appear in names(), repr() or error text."""
from __future__ import annotations

import json
import os
import sys
import threading
from typing import Any


def home_dir() -> str:
    override = os.getenv("SEARCH_SILO_HOME")
    if override:
        return os.path.abspath(override)
    if sys.platform == "win32":
        return os.path.join(os.getenv("LOCALAPPDATA") or os.path.expanduser("~"), "SearchSilo")
    return os.path.join(os.path.expanduser("~"), ".config", "search-silo")


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    func = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    func.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                     ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    func.restype = wintypes.BOOL
    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    ui_forbidden = 0x1
    if not func(ctypes.byref(src), None, None, None, None, ui_forbidden, ctypes.byref(out)):
        raise OSError(f"Windows data protection failed (error {ctypes.get_last_error()})")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


class Vault:
    def __init__(self, folder: str | None = None) -> None:
        self.folder = folder or home_dir()
        self.encrypted = sys.platform == "win32"
        self.path = os.path.join(self.folder, "vault.bin" if self.encrypted else "vault.json")
        self._lock = threading.RLock()

    def __repr__(self) -> str:
        return f"<Vault {self.path}>"

    @property
    def protection(self) -> str:
        return ("Encrypted for your Windows account" if self.encrypted
                else "Stored in a file only your user can read (not encrypted)")

    def _read(self) -> dict[str, Any]:
        try:
            with open(self.path, "rb") as fh:
                raw = fh.read()
        except FileNotFoundError:
            return {}
        try:
            data = json.loads(_dpapi(raw, False) if self.encrypted else raw)
        except (OSError, ValueError):
            raise RuntimeError(f"The saved sign-ins in {self.path} cannot be read by this user. "
                               "Move that file away and connect again.") from None
        return data if isinstance(data, dict) else {}

    def _write(self, data: dict[str, Any]) -> None:
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        raw = json.dumps(data, allow_nan=False).encode("utf-8")
        if self.encrypted:
            raw = _dpapi(raw, True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        os.replace(tmp, self.path)

    def _bucket(self, data: dict[str, Any], section: str) -> dict[str, Any]:
        value = data.get(section)
        return value if isinstance(value, dict) else {}

    def get(self, section: str, name: str) -> Any:
        with self._lock:
            return self._bucket(self._read(), section).get(name)

    def section(self, section: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._bucket(self._read(), section))

    def names(self, section: str) -> list[str]:
        return sorted(self.section(section))

    def put(self, section: str, values: dict[str, Any]) -> None:
        with self._lock:
            data = self._read()
            bucket = self._bucket(data, section)
            bucket.update(values)
            data[section] = bucket
            self._write(data)

    def drop(self, section: str, names: list[str]) -> None:
        with self._lock:
            data = self._read()
            bucket = data.get(section)
            if isinstance(bucket, dict):
                for name in names:
                    bucket.pop(name, None)
                data[section] = bucket
            elif section in data:
                data[section] = {}
            self._write(data)

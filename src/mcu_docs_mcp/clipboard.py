"""Cross-platform native OS clipboard writer (zero external deps, 64-bit Win32 Unicode safe)."""

from __future__ import annotations

import ctypes
import shutil
import subprocess
import sys
import time


def _copy_windows(text: str) -> tuple[bool, str]:
    """Write UTF-16LE text directly to the Windows clipboard via 64-bit-safe Win32 ctypes."""
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    # Explicit 64-bit pointer prototypes prevent pointer truncation / access violations!
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p

    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = ctypes.c_int
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_int

    # Normalize newlines to CRLF for clean paste in Windows editors (Keil, Notepad, VS Code)
    normalized = text.replace("\r\n", "\n").replace("\n", "\r\n")
    encoded = normalized.encode("utf-16-le") + b"\x00\x00"

    opened = False
    for _ in range(15):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.02)
    if not opened:
        err_code = ctypes.get_last_error()
        return False, f"Win32 OpenClipboard failed (err={err_code})"

    hmem = None
    try:
        user32.EmptyClipboard()
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not hmem:
            return False, "Win32 GlobalAlloc failed"
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            kernel32.GlobalFree(hmem)
            hmem = None
            return False, "Win32 GlobalLock failed"
        try:
            ctypes.memmove(ptr, encoded, len(encoded))
        finally:
            kernel32.GlobalUnlock(hmem)

        if not user32.SetClipboardData(CF_UNICODETEXT, hmem):
            kernel32.GlobalFree(hmem)
            hmem = None
            return False, "Win32 SetClipboardData failed"
        # Clipboard now owns hmem; do NOT free it
        hmem = None
        return True, "win32"
    finally:
        if hmem is not None:
            kernel32.GlobalFree(hmem)
        user32.CloseClipboard()


def _read_windows() -> str | None:
    """Read UTF-16LE text from Windows clipboard (used in verification tests)."""
    CF_UNICODETEXT = 13
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_int
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int

    opened = False
    for _ in range(10):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.015)
    if not opened:
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def copy_to_os_clipboard(text: str) -> tuple[bool, str]:
    """Copy UTF-8 text to the host OS clipboard safely without external Python dependencies."""
    if not isinstance(text, str):
        text = str(text)

    if sys.platform == "win32":
        try:
            return _copy_windows(text)
        except Exception as exc:
            return False, f"win32 clipboard error: {exc}"

    if sys.platform == "darwin":
        if shutil.which("pbcopy"):
            try:
                subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True, timeout=3)
                return True, "pbcopy"
            except Exception as exc:
                return False, f"pbcopy failed: {exc}"
        return False, "pbcopy not found"

    # Linux / BSD (Wayland or X11)
    for cmd in (
        ["wl-copy"],
        ["xclip", "-selection", "clipboard"],
        ["xsel", "--clipboard", "--input"],
    ):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=text.encode("utf-8"), check=True, timeout=3)
                return True, cmd[0]
            except Exception:
                continue
    return False, "no clipboard utility found (wl-copy/xclip/xsel)"

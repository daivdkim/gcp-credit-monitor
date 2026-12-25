"""Windows startup registration and single-instance mutex helpers."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

from config import APP_DIR

STARTUP_FILENAME = "GCPCreditWidget.vbs"
DEFAULT_MUTEX_NAME = "Global\\GCPCreditWidget_Singleton"
ERROR_ALREADY_EXISTS = 183


def get_startup_path() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / STARTUP_FILENAME


def is_startup_enabled() -> bool:
    return get_startup_path().exists()


def set_startup_enabled(
    enable: bool,
    target_vbs: Path | None = None,
    lang: str = "ko",
) -> tuple[bool, str]:
    """Create or remove a hidden VBScript launcher in the Windows Startup folder."""
    is_en = str(lang or "ko").strip().lower() == "en"
    startup_path = get_startup_path()
    if not enable:
        try:
            if startup_path.exists():
                startup_path.unlink()
            return True, ("Removed from Windows startup." if is_en else "시작프로그램 등록을 해제했습니다.")
        except OSError as exc:
            return False, (
                f"Failed to remove startup entry: {exc}"
                if is_en
                else f"시작프로그램 해제 실패: {exc}"
            )

    if target_vbs is not None:
        target = Path(target_vbs)
    elif getattr(sys, "frozen", False):
        target = Path(sys.executable).resolve()
    else:
        target = APP_DIR / "start_widget.vbs"

    if not target.exists():
        return False, (
            f"Launch target not found: {target}"
            if is_en
            else f"실행 파일을 찾을 수 없습니다: {target}"
        )

    escaped_target = str(target).replace('"', '""')
    if target.suffix.lower() == ".exe":
        run_line = '  shell.Run """" & target & """", 0, False\r\n'
    else:
        run_line = '  shell.Run "wscript.exe //nologo """ & target & """", 0, False\r\n'
    vbs_content = (
        'Option Explicit\r\n'
        'Dim shell, fso, target\r\n'
        f'target = "{escaped_target}"\r\n'
        'Set fso = CreateObject("Scripting.FileSystemObject")\r\n'
        'If fso.FileExists(target) Then\r\n'
        '  Set shell = CreateObject("WScript.Shell")\r\n'
        f'{run_line}'
        'End If\r\n'
    )
    try:
        startup_path.parent.mkdir(parents=True, exist_ok=True)
        # UTF-16 LE with BOM ensures Windows Script Host reads Korean paths cleanly.
        startup_path.write_text(vbs_content, encoding="utf-16")
        return True, (
            "Added to Windows startup."
            if is_en
            else "Windows 시작 시 자동 실행되도록 등록했습니다."
        )
    except OSError as exc:
        return False, (
            f"Failed to register startup entry: {exc}"
            if is_en
            else f"시작프로그램 등록 실패: {exc}"
        )


class SingleInstanceMutex:
    """Windows named mutex preventing duplicate floating widgets."""

    def __init__(self, name: str = DEFAULT_MUTEX_NAME) -> None:
        self.name = name
        self._handle: int | None = None
        self.acquired = False

    def acquire(self) -> bool:
        if sys.platform != "win32":
            self.acquired = True
            return True

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_bool

        handle = kernel32.CreateMutexW(None, False, self.name)
        if not handle:
            # Fail open rather than preventing launch on unexpected API error.
            self.acquired = True
            return True
        last_err = ctypes.get_last_error()
        if last_err == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            self._handle = None
            self.acquired = False
            return False

        self._handle = handle
        self.acquired = True
        return True

    def release(self) -> None:
        if sys.platform != "win32" or not self._handle:
            self._handle = None
            self.acquired = False
            return
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_bool
            kernel32.CloseHandle(self._handle)
        except Exception:
            pass
        self._handle = None
        self.acquired = False


def acquire_single_instance_mutex(name: str = DEFAULT_MUTEX_NAME) -> SingleInstanceMutex:
    mutex = SingleInstanceMutex(name)
    mutex.acquire()
    return mutex

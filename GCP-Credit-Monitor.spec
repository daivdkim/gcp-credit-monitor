# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for GCP Credit Monitor standalone Windows executable."""

import ast
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)


def _read_app_version() -> str:
    """Read __version__ from version.py as the single source of truth."""
    version_file = Path(SPECPATH) / "version.py"
    tree = ast.parse(version_file.read_text(encoding="utf-8"), filename=str(version_file))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__version__":
                    return str(ast.literal_eval(node.value)).strip()
    raise RuntimeError(f"__version__ not found in {version_file}")


APP_VERSION = _read_app_version()
_ver_parts = [int(p) for p in re.findall(r"\d+", APP_VERSION)[:3]]
while len(_ver_parts) < 3:
    _ver_parts.append(0)
VERSION_TUPLE = (_ver_parts[0], _ver_parts[1], _ver_parts[2], 0)

version_info = VSVersionInfo(
    ffi=FixedFileInfo(
        filevers=VERSION_TUPLE,
        prodvers=VERSION_TUPLE,
        mask=0x3F,
        flags=0x0,
        OS=0x40004,
        fileType=0x1,
        subtype=0x0,
        date=(0, 0),
    ),
    kids=[
        StringFileInfo(
            [
                StringTable(
                    "040904B0",
                    [
                        StringStruct("CompanyName", "daivdkim"),
                        StringStruct("FileDescription", "GCP Credit Monitor"),
                        StringStruct("FileVersion", APP_VERSION),
                        StringStruct("InternalName", "GCP-Credit-Monitor"),
                        StringStruct("LegalCopyright", "Copyright (c) 2026 daivdkim (MIT License)"),
                        StringStruct("OriginalFilename", "GCP-Credit-Monitor.exe"),
                        StringStruct("ProductName", "GCP Credit Monitor"),
                        StringStruct("ProductVersion", APP_VERSION),
                    ],
                )
            ]
        ),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

# Bundle ONLY clean UI templates and original icon (never ui/fonts/, config.json, or SA keys).
datas = [
    ("ui/index.html", "ui"),
    ("ui/tokens.css", "ui"),
    ("gcp_icon.ico", "."),
]

# Keep x64 WebView2 assets only to minimize final executable size.
for src, dst in collect_data_files("webview"):
    norm = src.replace("\\", "/").lower()
    if any(skip in norm for skip in ("pywebview-android.jar", "/win-arm64/", "/win-x86/", "interop.x86")):
        continue
    datas.append((src, dst))

datas += collect_data_files("pythonnet")
datas += collect_data_files("clr_loader")

binaries = []
for src, dst in collect_dynamic_libs("webview"):
    norm = src.replace("\\", "/").lower()
    if any(skip in norm for skip in ("/win-arm64/", "/win-x86/", "interop.x86")):
        continue
    binaries.append((src, dst))

hiddenimports = [
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
    "pystray._win32",
    "clr",
    "clr_loader",
    "pythonnet",
]
hiddenimports += collect_submodules("clr_loader")

excludes = [
    "tkinter",
    "customtkinter",
    "pytest",
    "numpy",
    "pandas",
    "matplotlib",
    "scipy",
    "IPython",
]

a = Analysis(
    ["widget.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="GCP-Credit-Monitor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # Avoid Windows Defender false positives
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="gcp_icon.ico",
    version=version_info,
)

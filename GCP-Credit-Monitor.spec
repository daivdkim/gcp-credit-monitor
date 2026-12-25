# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for GCP Credit Monitor standalone Windows executable."""

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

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
)

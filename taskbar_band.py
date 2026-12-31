"""Native Windows 10 taskbar band strip rendered with GDI ClearType (TrafficMonitor-sharp)."""

from __future__ import annotations

import copy
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageFont

import icons

TASKBAR_AVAILABLE = sys.platform == "win32"

BAND_HEIGHT = 36
MIN_BAND_WIDTH = 166
MAX_BAND_WIDTH = 250
WINDOW_CLASS_NAME = "GcpCreditTaskbarBand"
TM_WINDOW_TITLE = "TrafficMonitorTaskbarWindow"

# Font search order for Pillow fallback/unit-test bitmap helper
_BOLD_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\malgunbd.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
)
_REG_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\malgun.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
)
_FONT_CACHE: dict[tuple[bool, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def _load_font(bold: bool, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    key = (bold, size)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    candidates = _BOLD_FONT_CANDIDATES if bold else _REG_FONT_CANDIDATES
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont | None = None
    for path in candidates:
        if Path(path).exists():
            try:
                font = ImageFont.truetype(path, size=size)
                break
            except Exception:
                continue
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def is_dark_taskbar() -> bool:
    """Return True when the Windows taskbar uses a dark theme."""
    if sys.platform != "win32":
        return True
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return int(val) == 0
    except Exception:
        return True


def compute_band_rect(
    rebar_rect: tuple[int, int, int, int],
    tm_rect: tuple[int, int, int, int] | None,
    band_w: int,
    band_h: int = BAND_HEIGHT,
) -> tuple[int, int, int, int]:
    """Compute (x, y, w, h) relative to ReBarWindow32, immediately left of TrafficMonitor."""
    rl, rt, rr, rb = rebar_rect
    rebar_w = max(1, rr - rl)
    rebar_h = max(band_h, rb - rt)
    w = max(1, int(band_w))
    h = max(1, int(band_h))
    y = max(0, (rebar_h - h) // 2)
    if tm_rect is not None:
        tm_left_rel = int(tm_rect[0]) - rl
        x = max(8, tm_left_rel - w - 8)
    else:
        x = max(8, rebar_w - w - 6)
    return x, y, w, h


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    c = hex_color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _rgb_to_colorref(r: int, g: int, b: int) -> int:
    return (b << 16) | (g << 8) | r


def _badge_info(state: dict[str, Any], dark: bool) -> tuple[str, str]:
    is_en = str(state.get("language") or "ko").strip().lower() == "en"
    if state.get("has_error"):
        return ("ERR" if is_en else "오류"), "#FC8181" if dark else "#C53030"
    if state.get("is_demo"):
        return "DEMO", "#9FA8F5" if dark else "#5E6AD2"
    pct = max(0.0, min(100.0, float(state.get("remaining_pct", 0.0))))
    level = str(state.get("remaining_level") or "")
    if level == "error":
        color = "#FC8181" if dark else "#C53030"
    elif level == "warn":
        color = "#F6AD55" if dark else "#B45309"
    else:
        color = "#6BE6A2" if dark else "#1E7A4B"
    return f"{pct:.1f}%", color


def _format_lines(state: dict[str, Any], dark: bool) -> tuple[str, str, str, str]:
    """Return (rem_text, badge_text, badge_hex, row2_text)."""
    s = state or {}
    is_en = str(s.get("language") or "ko").strip().lower() == "en"
    sym = str(s.get("currency_symbol") or ("$" if is_en else "₩"))
    zero_txt = f"{sym}0"
    rem_text = str(s.get("remaining_text") or zero_txt)
    badge_text, badge_hex = _badge_info(s, dark)
    if s.get("monitoring_enabled", True):
        v_today = str(s.get("vertex_today_cost_text") or f"~{zero_txt}")
        v_1h = str(s.get("vertex_1h_cost_text") or f"~{zero_txt}")
        row2_text = f"Today {v_today} · 1h {v_1h}" if is_en else f"오늘 {v_today} · 1시간 {v_1h}"
    else:
        used = s.get("today_bq_text") or zero_txt
        row2_text = f"Used {used}" if is_en else f"오늘 차감 {used}"
    return rem_text, badge_text, badge_hex, row2_text


def build_tooltip_text(state: dict[str, Any]) -> str:
    """Build concise multi-line tooltip with live status data only."""
    is_en = str(state.get("language") or "ko").strip().lower() == "en"
    sym = str(state.get("currency_symbol") or ("$" if is_en else "₩"))
    zero_txt = f"{sym}0"
    rem = str(state.get("remaining_text") or zero_txt)
    orig = str(state.get("original_text") or zero_txt)
    pct = max(0.0, min(100.0, float(state.get("remaining_pct", 0.0))))
    lines = [
        f"GCP Credits: {rem} / {orig} ({pct:.1f}%)"
        if is_en
        else f"GCP 크레딧: {rem} / {orig} ({pct:.1f}%)"
    ]
    if state.get("monitoring_enabled", True):
        v_today = str(state.get("vertex_today_cost_text") or f"~{zero_txt}")
        v_1h = str(state.get("vertex_1h_cost_text") or f"~{zero_txt}")
        lines.append(
            f"Vertex AI: Today {v_today} · 1h {v_1h}"
            if is_en
            else f"Vertex AI: 오늘 {v_today} · 1시간 {v_1h}"
        )
    else:
        used = state.get("today_bq_text") or zero_txt
        lines.append(f"Used today: {used}" if is_en else f"오늘 차감: {used}")
    if state.get("has_error") and state.get("error_text"):
        lines.append(f"Error: {state['error_text']}" if is_en else f"오류: {state['error_text']}")
    elif state.get("footer_text"):
        lines.append(str(state["footer_text"]))
    update_ver = str(state.get("update_version") or "").strip().lstrip("vV")
    if update_ver:
        lines.append(
            f"↑ Update available: v{update_ver}"
            if is_en
            else f"↑ 새 버전 v{update_ver} 출시"
        )
    if state.get("renewal_due"):
        ren_msg = str(state.get("renewal_message") or "").strip()
        if ren_msg:
            lines.append(f"↑ {ren_msg}")
    return "\n".join(lines)


def _draw_update_dot(img: Image.Image, icon_x: int, icon_y: int, icon_size: int, dark: bool) -> None:
    """Composite a subtle 6px orange notification dot with ring at the icon's top-right corner."""
    draw = ImageDraw.Draw(img)
    cx = icon_x + icon_size - 2
    cy = icon_y + 2
    ring = (27, 41, 54, 255) if dark else (240, 240, 242, 255)
    draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=ring)
    draw.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=(242, 153, 74, 255))


def render_taskbar_bitmap(
    state: dict[str, Any],
    dark: bool = True,
    hovered: bool = False,
    height: int = BAND_HEIGHT,
) -> Image.Image:
    """Pillow RGBA preview renderer (used by unit tests & non-Windows environments)."""
    s = state or {}
    h = max(24, int(height))
    rem_text, badge_text, badge_color, row2_text = _format_lines(s, dark)

    font_rem = _load_font(bold=True, size=12)
    font_badge = _load_font(bold=True, size=11)
    font_sub = _load_font(bold=False, size=11)

    probe = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    pd = ImageDraw.Draw(probe)

    def _text_w(text: str, font: Any) -> int:
        bb = pd.textbbox((0, 0), text, font=font)
        return max(0, int(bb[2] - bb[0]))

    rem_w = _text_w(rem_text, font_rem)
    badge_w = _text_w(badge_text, font_badge)
    row1_w = rem_w + 6 + badge_w
    row2_w = _text_w(row2_text, font_sub)

    left_pad = 6
    icon_size = 18
    icon_gap = 7
    right_pad = 8
    band_w = max(MIN_BAND_WIDTH, min(MAX_BAND_WIDTH, left_pad + icon_size + icon_gap + max(row1_w, row2_w) + right_pad))

    img = Image.new("RGBA", (band_w, h), (0, 0, 0, 1))
    draw = ImageDraw.Draw(img)
    if hovered:
        fill = (255, 255, 255, 28) if dark else (0, 0, 0, 18)
        draw.rounded_rectangle((1, 1, band_w - 2, h - 2), radius=4, fill=fill)

    gcp_mark = icons.draw_gcp_icon(
        size=icon_size,
        monochrome_color="#EB5757" if s.get("has_error") else None,
    )
    iy = (h - icon_size) // 2
    img.alpha_composite(gcp_mark, (left_pad, iy))
    if s.get("update_dot") or s.get("renewal_due"):
        _draw_update_dot(img, left_pad, iy, icon_size, dark)

    tx = left_pad + icon_size + icon_gap
    primary_color = "#FFFFFF" if dark else "#111113"
    secondary_color = "#D0DBE6" if dark else "#3F4046"

    draw.text((tx, 1), rem_text, font=font_rem, fill=primary_color)
    draw.text((tx + rem_w + 6, 2), badge_text, font=font_badge, fill=badge_color)
    draw.text((tx, 17), row2_text, font=font_sub, fill=secondary_color)
    return img


def _rgba_to_premultiplied_bgra_bytes(img: Image.Image) -> bytes:
    """Convert a Pillow RGBA image into premultiplied BGRA bytes."""
    pm = img.convert("RGBa")
    r, g, b, a = pm.split()
    return Image.merge("RGBA", (b, g, r, a)).tobytes()


def _median_channel(vals: list[int]) -> int:
    s = sorted(vals)
    return s[len(s) // 2]


def _color_dist(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))


if TASKBAR_AVAILABLE:
    import ctypes
    from ctypes import wintypes

    _LRESULT = ctypes.c_ssize_t
    _WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _comctl32 = ctypes.WinDLL("comctl32", use_last_error=True)

    _WS_POPUP = 0x80000000
    _WS_CLIPSIBLINGS = 0x04000000
    _WS_EX_LAYERED = 0x00080000
    _WS_EX_TOOLWINDOW = 0x00000080
    _WS_EX_NOACTIVATE = 0x08000000
    _WS_EX_TOPMOST = 0x00000008

    _WM_NULL = 0x0000
    _WM_CLOSE = 0x0010
    _WM_DESTROY = 0x0002
    _WM_ERASEBKGND = 0x0014
    _WM_PAINT = 0x000F
    _WM_TIMER = 0x0113
    _WM_MOUSEMOVE = 0x0200
    _WM_LBUTTONUP = 0x0202
    _WM_RBUTTONUP = 0x0205
    _WM_MOUSELEAVE = 0x02A3
    _WM_APP_UPDATE = 0x8001

    _SWP_NOACTIVATE = 0x0010
    _SWP_SHOWWINDOW = 0x0040
    _HWND_TOP = 0
    _ULW_ALPHA = 0x00000002
    _AC_SRC_OVER = 0x00
    _AC_SRC_ALPHA = 0x01
    _OPAQUE = 2
    _CLEARTYPE_QUALITY = 5
    _DEFAULT_CHARSET = 1
    _DT_SINGLELINE = 0x00000020
    _DT_VCENTER = 0x00000004
    _DT_LEFT = 0x00000000
    _DT_NOPREFIX = 0x00000800

    _TME_LEAVE = 0x00000002
    _TPM_RETURNCMD = 0x0100
    _TPM_RIGHTBUTTON = 0x0002
    _TPM_BOTTOMALIGN = 0x0020
    _TPM_LEFTALIGN = 0x0000
    _MF_STRING = 0x0000
    _MF_SEPARATOR = 0x0800

    _TTF_IDISHWND = 0x0001
    _TTF_SUBCLASS = 0x0010
    _TTM_ADDTOOLW = 0x0432
    _TTM_UPDATETIPTEXTW = 0x0439
    _TTM_SETMAXTIPWIDTH = 0x0418
    _TTS_ALWAYSTIP = 0x01
    _TTS_NOPREFIX = 0x02

    _IDC_ARROW = 32512
    _TIMER_ID = 1

    _CMD_TOGGLE = 1001
    _CMD_REFRESH = 1002
    _CMD_SETTINGS = 1003
    _CMD_CONSOLE = 1004
    _CMD_DISABLE = 1005
    _CMD_QUIT = 1006
    _CMD_UPDATE = 1007
    _CMD_RENEWAL = 1008
    _CMD_QUOTAS = 1009

    class _RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    class _POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class _SIZE(ctypes.Structure):
        _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

    class _BLENDFUNCTION(ctypes.Structure):
        _fields_ = [
            ("BlendOp", ctypes.c_ubyte),
            ("BlendFlags", ctypes.c_ubyte),
            ("SourceConstantAlpha", ctypes.c_ubyte),
            ("AlphaFormat", ctypes.c_ubyte),
        ]

    class _PAINTSTRUCT(ctypes.Structure):
        _fields_ = [
            ("hdc", wintypes.HDC),
            ("fErase", wintypes.BOOL),
            ("rcPaint", _RECT),
            ("fRestore", wintypes.BOOL),
            ("fIncUpdate", wintypes.BOOL),
            ("rgbReserved", ctypes.c_byte * 32),
        ]

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", ctypes.c_long),
            ("biHeight", ctypes.c_long),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", ctypes.c_long),
            ("biYPelsPerMeter", ctypes.c_long),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class _BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    class _TRACKMOUSEEVENT(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("hwndTrack", wintypes.HWND),
            ("dwHoverTime", wintypes.DWORD),
        ]

    class _WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", _WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    class _TOOLINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("hwnd", wintypes.HWND),
            ("uId", ctypes.c_size_t),
            ("rect", _RECT),
            ("hinst", wintypes.HINSTANCE),
            ("lpszText", wintypes.LPCWSTR),
            ("lParam", wintypes.LPARAM),
            ("lpReserved", ctypes.c_void_p),
        ]

    # Explicit 64-bit-safe signatures
    _u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _u32.DefWindowProcW.restype = _LRESULT
    _u32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
    _u32.RegisterClassExW.restype = wintypes.ATOM
    _u32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        ctypes.c_void_p,
    ]
    _u32.CreateWindowExW.restype = wintypes.HWND
    _u32.DestroyWindow.argtypes = [wintypes.HWND]
    _u32.DestroyWindow.restype = wintypes.BOOL
    _u32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _u32.FindWindowW.restype = wintypes.HWND
    _u32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    _u32.FindWindowExW.restype = wintypes.HWND
    _u32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    _u32.SetParent.restype = wintypes.HWND
    _u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
    _u32.GetWindowRect.restype = wintypes.BOOL
    _u32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _u32.SetWindowPos.restype = wintypes.BOOL
    _u32.IsWindowVisible.argtypes = [wintypes.HWND]
    _u32.IsWindowVisible.restype = wintypes.BOOL
    _u32.IsWindow.argtypes = [wintypes.HWND]
    _u32.IsWindow.restype = wintypes.BOOL
    _u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _u32.PostMessageW.restype = wintypes.BOOL
    _u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p]
    _u32.SendMessageW.restype = _LRESULT
    _u32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
    _u32.SetTimer.restype = ctypes.c_size_t
    _u32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
    _u32.KillTimer.restype = wintypes.BOOL
    _u32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT), wintypes.BOOL]
    _u32.InvalidateRect.restype = wintypes.BOOL
    _u32.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(_PAINTSTRUCT)]
    _u32.BeginPaint.restype = wintypes.HDC
    _u32.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(_PAINTSTRUCT)]
    _u32.EndPaint.restype = wintypes.BOOL
    _u32.GetDC.argtypes = [wintypes.HWND]
    _u32.GetDC.restype = wintypes.HDC
    _u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _u32.ReleaseDC.restype = ctypes.c_int
    _u32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND,
        wintypes.HDC,
        ctypes.POINTER(_POINT),
        ctypes.POINTER(_SIZE),
        wintypes.HDC,
        ctypes.POINTER(_POINT),
        wintypes.COLORREF,
        ctypes.POINTER(_BLENDFUNCTION),
        wintypes.DWORD,
    ]
    _u32.UpdateLayeredWindow.restype = wintypes.BOOL
    _u32.TrackMouseEvent.argtypes = [ctypes.POINTER(_TRACKMOUSEEVENT)]
    _u32.TrackMouseEvent.restype = wintypes.BOOL
    _u32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    _u32.LoadCursorW.restype = wintypes.HANDLE
    _u32.CreatePopupMenu.argtypes = []
    _u32.CreatePopupMenu.restype = wintypes.HMENU
    _u32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    _u32.AppendMenuW.restype = wintypes.BOOL
    _u32.DestroyMenu.argtypes = [wintypes.HMENU]
    _u32.DestroyMenu.restype = wintypes.BOOL
    _u32.TrackPopupMenuEx.argtypes = [
        wintypes.HMENU,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        ctypes.c_void_p,
    ]
    _u32.TrackPopupMenuEx.restype = wintypes.BOOL
    _u32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _u32.SetForegroundWindow.restype = wintypes.BOOL
    _u32.GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
    _u32.GetCursorPos.restype = wintypes.BOOL
    _u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    _u32.GetMessageW.restype = ctypes.c_int
    _u32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _u32.TranslateMessage.restype = wintypes.BOOL
    _u32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _u32.DispatchMessageW.restype = _LRESULT
    _u32.PostQuitMessage.argtypes = [ctypes.c_int]
    _u32.PostQuitMessage.restype = None
    _u32.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(_RECT), wintypes.UINT]
    _u32.DrawTextW.restype = ctypes.c_int

    _k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    _k32.GetModuleHandleW.restype = wintypes.HINSTANCE

    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]
    _gdi32.DeleteDC.restype = wintypes.BOOL
    _gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC,
        ctypes.POINTER(_BITMAPINFO),
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.HANDLE,
        wintypes.DWORD,
    ]
    _gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    _gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    _gdi32.SelectObject.restype = wintypes.HGDIOBJ
    _gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _gdi32.DeleteObject.restype = wintypes.BOOL
    _gdi32.BitBlt.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.DWORD,
    ]
    _gdi32.BitBlt.restype = wintypes.BOOL
    _gdi32.CreateFontW.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPCWSTR,
    ]
    _gdi32.CreateFontW.restype = wintypes.HFONT
    _gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
    _gdi32.SetBkMode.restype = ctypes.c_int
    _gdi32.SetBkColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
    _gdi32.SetBkColor.restype = wintypes.COLORREF
    _gdi32.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
    _gdi32.SetTextColor.restype = wintypes.COLORREF
    _gdi32.GetTextExtentPoint32W.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(_SIZE)]
    _gdi32.GetTextExtentPoint32W.restype = wintypes.BOOL
    _gdi32.GetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    _gdi32.GetPixel.restype = wintypes.COLORREF


class TaskbarBandController:
    """Thread-safe controller owning a native Win32 ClearType taskbar strip."""

    def __init__(
        self,
        on_toggle_visible: Callable[[], None],
        on_refresh: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_open_console: Callable[[], None],
        on_disable_taskbar: Callable[[], None],
        on_quit: Callable[[], None],
        on_open_update: Callable[[], None] | None = None,
        on_open_credits_console: Callable[[], None] | None = None,
        on_open_quotas: Callable[[], None] | None = None,
    ) -> None:
        self._on_toggle_visible = on_toggle_visible
        self._on_refresh = on_refresh
        self._on_open_settings = on_open_settings
        self._on_open_console = on_open_console
        self._on_disable_taskbar = on_disable_taskbar
        self._on_quit = on_quit
        self._on_open_update = on_open_update
        self._on_open_credits_console = on_open_credits_console
        self._on_open_quotas = on_open_quotas

        self._lock = threading.Lock()
        self._state: dict[str, Any] = {}
        self._thread: threading.Thread | None = None
        self._hwnd: int = 0
        self._tip_hwnd: int = 0
        self._rebar_hwnd: int = 0
        self._hovered: bool = False
        self._tracking_leave: bool = False
        self._last_dark: bool | None = None
        self._last_bg: tuple[int, int, int] = (30, 47, 63)
        self._last_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._last_tm_rect: tuple[int, int, int, int] | None = None
        self._last_tip_text: str = ""
        self._stop_flag = False
        self._wndproc_ref: Any = None
        self._class_registered = False

        # Native ClearType GDI fonts (created on UI thread)
        self._hfont_rem: int = 0
        self._hfont_badge: int = 0
        self._hfont_sub: int = 0

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, initial_state: dict[str, Any] | None = None) -> bool:
        if not TASKBAR_AVAILABLE or self.active:
            return False
        if initial_state:
            with self._lock:
                self._state = copy.deepcopy(initial_state)
        self._stop_flag = False
        self._thread = threading.Thread(target=self._run_loop, name="TaskbarBandThread", daemon=True)
        self._thread.start()
        return True

    def update_state(self, state: dict[str, Any]) -> None:
        with self._lock:
            self._state = copy.deepcopy(state)
        hwnd = self._hwnd
        if TASKBAR_AVAILABLE and hwnd:
            try:
                _u32.PostMessageW(hwnd, _WM_APP_UPDATE, 0, 0)
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_flag = True
        hwnd = self._hwnd
        thread = self._thread
        self._thread = None
        if TASKBAR_AVAILABLE and hwnd:
            try:
                _u32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
            except Exception:
                pass
        if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=1.5)

    def _dispatch(self, fn: Callable[[], None]) -> None:
        threading.Thread(target=fn, daemon=True).start()

    def _ensure_fonts(self) -> None:
        if self._hfont_rem:
            return
        # Option A: regular 2-line Segoe UI (-14/-13px @ 96 DPI, weight 400, ClearType).
        self._hfont_rem = int(
            _gdi32.CreateFontW(-14, 0, 0, 0, 400, 0, 0, 0, _DEFAULT_CHARSET, 0, 0, _CLEARTYPE_QUALITY, 0, "Segoe UI")
        )
        self._hfont_badge = int(
            _gdi32.CreateFontW(-13, 0, 0, 0, 400, 0, 0, 0, _DEFAULT_CHARSET, 0, 0, _CLEARTYPE_QUALITY, 0, "Segoe UI")
        )
        self._hfont_sub = int(
            _gdi32.CreateFontW(-13, 0, 0, 0, 400, 0, 0, 0, _DEFAULT_CHARSET, 0, 0, _CLEARTYPE_QUALITY, 0, "Segoe UI")
        )

    def _destroy_fonts(self) -> None:
        for attr in ("_hfont_rem", "_hfont_badge", "_hfont_sub"):
            hf = getattr(self, attr, 0)
            if hf:
                try:
                    _gdi32.DeleteObject(hf)
                except Exception:
                    pass
                setattr(self, attr, 0)

    def _measure_text_w(self, hdc: int, text: str, hfont: int) -> int:
        old = _gdi32.SelectObject(hdc, hfont)
        sz = _SIZE(0, 0)
        _gdi32.GetTextExtentPoint32W(hdc, text, len(text), ctypes.byref(sz))
        _gdi32.SelectObject(hdc, old)
        return int(sz.cx)

    def _get_win_rect(self, hwnd: int) -> tuple[int, int, int, int] | None:
        if not hwnd or not _u32.IsWindow(hwnd):
            return None
        r = _RECT()
        if not _u32.GetWindowRect(hwnd, ctypes.byref(r)):
            return None
        return int(r.left), int(r.top), int(r.right), int(r.bottom)

    def _find_rebar_and_tm(self) -> tuple[int, tuple[int, int, int, int] | None, tuple[int, int, int, int] | None]:
        shell = _u32.FindWindowW("Shell_TrayWnd", None)
        if not shell:
            return 0, None, None
        rebar = _u32.FindWindowExW(shell, None, "ReBarWindow32", None)
        if not rebar:
            return 0, None, None
        rebar_rect = self._get_win_rect(rebar)
        tm_hwnd = _u32.FindWindowExW(rebar, None, None, TM_WINDOW_TITLE)
        if not tm_hwnd:
            tm_hwnd = _u32.FindWindowExW(shell, None, None, TM_WINDOW_TITLE)
        tm_rect = None
        if tm_hwnd and _u32.IsWindowVisible(tm_hwnd):
            tm_rect = self._get_win_rect(tm_hwnd)
        return int(rebar), rebar_rect, tm_rect

    def _sample_taskbar_bg(
        self,
        rebar_rect: tuple[int, int, int, int],
        band_screen_left: int,
        band_screen_right: int,
        band_screen_top: int,
        dark: bool,
        tm_rect: tuple[int, int, int, int] | None = None,
    ) -> tuple[int, int, int]:
        """Sample adjacent taskbar pixels on both left & right edges to match acrylic color seamlessly."""
        fallback = (30, 47, 63) if dark else (238, 238, 238)
        dc = _u32.GetDC(None)
        if not dc:
            return fallback
        try:
            rl, _, rr, _ = rebar_rect
            xs = [
                max(rl + 2, band_screen_left - 6),
                max(rl + 2, band_screen_left - 3),
            ]
            right_limit = (tm_rect[0] - 2) if tm_rect is not None else (rr - 2)
            for offset in (3, 5):
                rx = band_screen_right + offset
                if rx < right_limit:
                    xs.append(rx)
            ys = (
                band_screen_top + 6,
                band_screen_top + 18,
                band_screen_top + 30,
            )
            rs, gs, bs = [], [], []
            for x in xs:
                for y in ys:
                    c = int(_gdi32.GetPixel(dc, x, y))
                    if c == -1 or c == 0xFFFFFFFF:
                        continue
                    rs.append(c & 0xFF)
                    gs.append((c >> 8) & 0xFF)
                    bs.append((c >> 16) & 0xFF)
            if not rs:
                return fallback
            return _median_channel(rs), _median_channel(gs), _median_channel(bs)
        except Exception:
            return fallback
        finally:
            _u32.ReleaseDC(None, dc)

    def _attach_to_rebar(self, hwnd: int, rebar: int) -> None:
        if not rebar or not hwnd:
            return
        try:
            _u32.SetParent(hwnd, rebar)
            self._rebar_hwnd = rebar
        except Exception:
            pass

    def _update_tooltip(self, state: dict[str, Any]) -> None:
        if not self._tip_hwnd or not self._hwnd:
            return
        text = build_tooltip_text(state)
        if text == self._last_tip_text:
            return
        self._last_tip_text = text
        try:
            ti = _TOOLINFOW()
            ti.cbSize = ctypes.sizeof(_TOOLINFOW)
            ti.uFlags = _TTF_IDISHWND | _TTF_SUBCLASS
            ti.hwnd = self._hwnd
            ti.uId = self._hwnd
            ti.lpszText = text
            _u32.SendMessageW(self._tip_hwnd, _TTM_UPDATETIPTEXTW, 0, ctypes.byref(ti))
        except Exception:
            pass

    def _measure_band_width(self, state: dict[str, Any], dark: bool) -> int:
        self._ensure_fonts()
        rem_text, badge_text, _, row2_text = _format_lines(state, dark)
        dc = _u32.GetDC(self._hwnd or None)
        try:
            rem_w = self._measure_text_w(dc, rem_text, self._hfont_rem)
            badge_w = self._measure_text_w(dc, badge_text, self._hfont_badge)
            row2_w = self._measure_text_w(dc, row2_text, self._hfont_sub)
        finally:
            _u32.ReleaseDC(self._hwnd or None, dc)
        row1_w = rem_w + 6 + badge_w
        return max(MIN_BAND_WIDTH, min(MAX_BAND_WIDTH, 6 + 18 + 7 + max(row1_w, row2_w) + 8))

    def _render_cleartype_text_layer(
        self,
        screen_dc: int,
        state: dict[str, Any],
        dark: bool,
        bw: int,
        bh: int,
        icon_size: int,
        text_bg: tuple[int, int, int],
    ) -> tuple[Image.Image, Image.Image]:
        """Render Option A OPAQUE GDI ClearType text onto text_bg and extract crisp glyph mask."""
        mem_dc = _gdi32.CreateCompatibleDC(screen_dc)
        dib = 0
        old_bmp = 0
        try:
            bmi = _BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = bw
            bmi.bmiHeader.biHeight = -bh
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = 0
            bits_ptr = ctypes.c_void_p()
            dib = _gdi32.CreateDIBSection(screen_dc, ctypes.byref(bmi), 0, ctypes.byref(bits_ptr), None, 0)
            if not dib or not bits_ptr.value:
                blank = Image.new("RGB", (bw, bh), text_bg)
                return blank, Image.new("L", (bw, bh), 0)

            solid = Image.new("RGBA", (bw, bh), (text_bg[0], text_bg[1], text_bg[2], 255))
            r, g, b, a = solid.split()
            bgra_init = Image.merge("RGBA", (b, g, r, a)).tobytes()
            ctypes.memmove(bits_ptr.value, bgra_init, len(bgra_init))
            old_bmp = _gdi32.SelectObject(mem_dc, dib)

            _gdi32.SetBkMode(mem_dc, _OPAQUE)
            _gdi32.SetBkColor(mem_dc, _rgb_to_colorref(*text_bg))
            rem_text, badge_text, badge_hex, row2_text = _format_lines(state, dark)
            tx = 6 + icon_size + 7

            rem_rgb = (255, 255, 255) if dark else (17, 17, 19)
            badge_rgb = _hex_to_rgb(badge_hex)
            sub_rgb = (216, 226, 236) if dark else (55, 56, 62)

            old_font = _gdi32.SelectObject(mem_dc, self._hfont_rem)
            _gdi32.SetTextColor(mem_dc, _rgb_to_colorref(*rem_rgb))
            rc1 = _RECT(tx, 1, bw - 4, 18)
            _u32.DrawTextW(mem_dc, rem_text, len(rem_text), ctypes.byref(rc1), _DT_LEFT | _DT_SINGLELINE | _DT_VCENTER | _DT_NOPREFIX)
            rem_w = self._measure_text_w(mem_dc, rem_text, self._hfont_rem)

            _gdi32.SelectObject(mem_dc, self._hfont_badge)
            _gdi32.SetTextColor(mem_dc, _rgb_to_colorref(*badge_rgb))
            rc_b = _RECT(tx + rem_w + 6, 1, bw - 4, 18)
            _u32.DrawTextW(mem_dc, badge_text, len(badge_text), ctypes.byref(rc_b), _DT_LEFT | _DT_SINGLELINE | _DT_VCENTER | _DT_NOPREFIX)

            _gdi32.SelectObject(mem_dc, self._hfont_sub)
            _gdi32.SetTextColor(mem_dc, _rgb_to_colorref(*sub_rgb))
            rc2 = _RECT(tx, 18, bw - 4, 35)
            _u32.DrawTextW(mem_dc, row2_text, len(row2_text), ctypes.byref(rc2), _DT_LEFT | _DT_SINGLELINE | _DT_VCENTER | _DT_NOPREFIX)
            _gdi32.SelectObject(mem_dc, old_font)

            raw = bytes((ctypes.c_ubyte * (bw * bh * 4)).from_address(bits_ptr.value))
            text_rgb = Image.frombytes("RGBA", (bw, bh), raw, "raw", "BGRA").convert("RGB")
            matte_img = Image.new("RGB", (bw, bh), text_bg)
            mask = ImageChops.difference(text_rgb, matte_img).convert("L").point(lambda v: 255 if v > 0 else 0)
            return text_rgb, mask
        finally:
            if old_bmp and mem_dc:
                _gdi32.SelectObject(mem_dc, old_bmp)
            if dib:
                _gdi32.DeleteObject(dib)
            if mem_dc:
                _gdi32.DeleteDC(mem_dc)

    def _paint_layered(self, force_place: bool = False) -> None:
        hwnd = self._hwnd
        if not hwnd:
            return
        rebar, rebar_rect, tm_rect = self._find_rebar_and_tm()
        if not rebar or not rebar_rect:
            return
        if rebar != self._rebar_hwnd:
            self._attach_to_rebar(hwnd, rebar)
            force_place = True

        dark = is_dark_taskbar()
        with self._lock:
            state = copy.deepcopy(self._state)

        self._ensure_fonts()
        bw = self._measure_band_width(state, dark)
        rel_x, rel_y, w, h = compute_band_rect(rebar_rect, tm_rect, bw, BAND_HEIGHT)
        new_rect = (rel_x, rel_y, w, h)
        sl = rebar_rect[0] + rel_x
        st = rebar_rect[1] + rel_y
        bg = self._sample_taskbar_bg(rebar_rect, sl, sl + w, st, dark, tm_rect=tm_rect)
        self._last_bg = bg
        self._last_dark = dark

        if force_place or new_rect != self._last_rect or tm_rect != self._last_tm_rect:
            _u32.SetWindowPos(hwnd, _HWND_TOP, rel_x, rel_y, w, h, _SWP_NOACTIVATE | _SWP_SHOWWINDOW)
            self._last_rect = new_rect
            self._last_tm_rect = tm_rect

        screen_dc = _u32.GetDC(None)
        if not screen_dc:
            return
        mem_dc = 0
        dib = 0
        old_bmp = 0
        try:
            if self._hovered:
                text_bg = (
                    (min(255, bg[0] + 22), min(255, bg[1] + 22), min(255, bg[2] + 22))
                    if dark
                    else (max(0, bg[0] - 16), max(0, bg[1] - 16), max(0, bg[2] - 16))
                )
            else:
                text_bg = bg

            icon_size = 18
            text_rgb, text_mask = self._render_cleartype_text_layer(screen_dc, state, dark, w, h, icon_size, text_bg)

            # True transparent canvas (alpha=1 keeps hit-testing active while letting real acrylic taskbar show through).
            out = Image.new("RGBA", (w, h), (0, 0, 0, 1))
            if self._hovered:
                fill = (255, 255, 255, 26) if dark else (0, 0, 0, 18)
                ImageDraw.Draw(out).rounded_rectangle((1, 1, w - 2, h - 2), radius=4, fill=fill)

            out.paste(text_rgb, (0, 0), text_mask)
            gcp_mark = icons.draw_gcp_icon(
                size=icon_size,
                monochrome_color="#EB5757" if state.get("has_error") else None,
            )
            iy = (h - icon_size) // 2
            out.alpha_composite(gcp_mark, (6, iy))
            if state.get("update_dot") or state.get("renewal_due"):
                _draw_update_dot(out, 6, iy, icon_size, dark)

            mem_dc = _gdi32.CreateCompatibleDC(screen_dc)
            bmi = _BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = w
            bmi.bmiHeader.biHeight = -h
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = 0
            bits_ptr = ctypes.c_void_p()
            dib = _gdi32.CreateDIBSection(screen_dc, ctypes.byref(bmi), 0, ctypes.byref(bits_ptr), None, 0)
            if not dib or not bits_ptr.value:
                return
            bgra = _rgba_to_premultiplied_bgra_bytes(out)
            ctypes.memmove(bits_ptr.value, bgra, len(bgra))
            old_bmp = _gdi32.SelectObject(mem_dc, dib)

            # Parent-relative pt_dst for SetParent'd child of ReBarWindow32.
            pt_dst = _POINT(rel_x, rel_y)
            pt_src = _POINT(0, 0)
            size_win = _SIZE(w, h)
            blend = _BLENDFUNCTION(_AC_SRC_OVER, 0, 255, _AC_SRC_ALPHA)
            _u32.UpdateLayeredWindow(
                hwnd,
                screen_dc,
                ctypes.byref(pt_dst),
                ctypes.byref(size_win),
                mem_dc,
                ctypes.byref(pt_src),
                0,
                ctypes.byref(blend),
                _ULW_ALPHA,
            )
        finally:
            if old_bmp and mem_dc:
                _gdi32.SelectObject(mem_dc, old_bmp)
            if dib:
                _gdi32.DeleteObject(dib)
            if mem_dc:
                _gdi32.DeleteDC(mem_dc)
            _u32.ReleaseDC(None, screen_dc)

        self._update_tooltip(state)

    def _show_context_menu(self, hwnd: int) -> None:
        menu = _u32.CreatePopupMenu()
        if not menu:
            return
        with self._lock:
            is_en = str((self._state or {}).get("language") or "ko").strip().lower() == "en"
            update_ver = str((self._state or {}).get("update_version") or "").strip().lstrip("vV")
            renewal_due = bool((self._state or {}).get("renewal_due"))
        try:
            top_added = False
            if update_ver and self._on_open_update is not None:
                _u32.AppendMenuW(
                    menu,
                    _MF_STRING,
                    _CMD_UPDATE,
                    f"Download Update (v{update_ver}) ↗" if is_en else f"새 버전 다운로드 (v{update_ver}) ↗",
                )
                top_added = True
            if renewal_due and self._on_open_credits_console is not None:
                _u32.AppendMenuW(
                    menu,
                    _MF_STRING,
                    _CMD_RENEWAL,
                    "Get Credits CSV (Renewal) ↗" if is_en else "크레딧 CSV 받기 (갱신 확인) ↗",
                )
                top_added = True
            if top_added:
                _u32.AppendMenuW(menu, _MF_SEPARATOR, 0, None)
            _u32.AppendMenuW(menu, _MF_STRING, _CMD_TOGGLE, "Show / Hide Widget" if is_en else "위젯 보이기/숨기기")
            _u32.AppendMenuW(menu, _MF_STRING, _CMD_REFRESH, "Refresh Now" if is_en else "지금 새로고침")
            _u32.AppendMenuW(menu, _MF_STRING, _CMD_SETTINGS, "Settings" if is_en else "설정")
            _u32.AppendMenuW(menu, _MF_STRING, _CMD_CONSOLE, "Open GCP Billing Console" if is_en else "GCP 결제 콘솔 열기")
            if self._on_open_quotas is not None:
                _u32.AppendMenuW(
                    menu,
                    _MF_STRING,
                    _CMD_QUOTAS,
                    "Check Vertex AI Quotas ↗" if is_en else "Vertex AI 한도(할당량) 확인 ↗",
                )
            _u32.AppendMenuW(menu, _MF_SEPARATOR, 0, None)
            _u32.AppendMenuW(menu, _MF_STRING, _CMD_QUIT, "Quit" if is_en else "종료")

            pt = _POINT()
            _u32.GetCursorPos(ctypes.byref(pt))
            _, rebar_rect, _ = self._find_rebar_and_tm()
            menu_y = rebar_rect[1] if rebar_rect is not None else pt.y
            _u32.SetForegroundWindow(hwnd)
            cmd = int(
                _u32.TrackPopupMenuEx(
                    menu,
                    _TPM_RETURNCMD | _TPM_RIGHTBUTTON | _TPM_BOTTOMALIGN | _TPM_LEFTALIGN,
                    pt.x,
                    menu_y,
                    hwnd,
                    None,
                )
            )
            _u32.PostMessageW(hwnd, _WM_NULL, 0, 0)
            if cmd == _CMD_UPDATE and self._on_open_update is not None:
                self._dispatch(self._on_open_update)
            elif cmd == _CMD_RENEWAL and self._on_open_credits_console is not None:
                self._dispatch(self._on_open_credits_console)
            elif cmd == _CMD_QUOTAS and self._on_open_quotas is not None:
                self._dispatch(self._on_open_quotas)
            elif cmd == _CMD_TOGGLE:
                self._dispatch(self._on_toggle_visible)
            elif cmd == _CMD_REFRESH:
                self._dispatch(self._on_refresh)
            elif cmd == _CMD_SETTINGS:
                self._dispatch(self._on_open_settings)
            elif cmd == _CMD_CONSOLE:
                self._dispatch(self._on_open_console)
            elif cmd == _CMD_QUIT:
                self._dispatch(self._on_quit)
        finally:
            _u32.DestroyMenu(menu)

    def _run_loop(self) -> None:
        hinst = _k32.GetModuleHandleW(None)

        def _wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            try:
                if msg == _WM_ERASEBKGND:
                    return 1
                if msg == _WM_APP_UPDATE:
                    self._paint_layered()
                    return 0
                if msg == _WM_TIMER:
                    rebar, rebar_rect, tm_rect = self._find_rebar_and_tm()
                    dark = is_dark_taskbar()
                    bg_changed = False
                    if rebar_rect and self._last_rect != (0, 0, 0, 0):
                        lx = rebar_rect[0] + self._last_rect[0]
                        ly = rebar_rect[1] + self._last_rect[1]
                        lw = self._last_rect[2]
                        new_bg = self._sample_taskbar_bg(rebar_rect, lx, lx + lw, ly, dark, tm_rect=tm_rect)
                        if _color_dist(new_bg, self._last_bg) >= 4:
                            bg_changed = True
                    if (
                        rebar != self._rebar_hwnd
                        or tm_rect != self._last_tm_rect
                        or dark != self._last_dark
                        or bg_changed
                        or (rebar_rect and self._last_rect == (0, 0, 0, 0))
                    ):
                        self._paint_layered(force_place=(rebar != self._rebar_hwnd))
                    return 0
                if msg == _WM_MOUSEMOVE:
                    if not self._hovered:
                        self._hovered = True
                        self._paint_layered()
                    if not self._tracking_leave:
                        tme = _TRACKMOUSEEVENT(ctypes.sizeof(_TRACKMOUSEEVENT), _TME_LEAVE, hwnd, 0)
                        _u32.TrackMouseEvent(ctypes.byref(tme))
                        self._tracking_leave = True
                    return 0
                if msg == _WM_MOUSELEAVE:
                    self._tracking_leave = False
                    if self._hovered:
                        self._hovered = False
                        self._paint_layered()
                    return 0
                if msg == _WM_LBUTTONUP:
                    self._dispatch(self._on_toggle_visible)
                    return 0
                if msg == _WM_RBUTTONUP:
                    self._show_context_menu(hwnd)
                    return 0
                if msg == _WM_CLOSE:
                    _u32.KillTimer(hwnd, _TIMER_ID)
                    if self._tip_hwnd:
                        _u32.DestroyWindow(self._tip_hwnd)
                        self._tip_hwnd = 0
                    _u32.DestroyWindow(hwnd)
                    return 0
                if msg == _WM_DESTROY:
                    self._destroy_fonts()
                    self._hwnd = 0
                    _u32.PostQuitMessage(0)
                    return 0
            except Exception:
                pass
            return int(_u32.DefWindowProcW(hwnd, msg, wparam, lparam))

        self._wndproc_ref = _WNDPROC(_wnd_proc)
        if not self._class_registered:
            wc = _WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinst
            wc.hCursor = _u32.LoadCursorW(None, ctypes.c_void_p(_IDC_ARROW))
            wc.lpszClassName = WINDOW_CLASS_NAME
            atom = _u32.RegisterClassExW(ctypes.byref(wc))
            if atom or ctypes.GetLastError() == 1410:
                self._class_registered = True

        hwnd = _u32.CreateWindowExW(
            _WS_EX_LAYERED | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE,
            WINDOW_CLASS_NAME,
            "GCP 크레딧 작업표시줄",
            _WS_POPUP | _WS_CLIPSIBLINGS,
            0,
            0,
            MIN_BAND_WIDTH,
            BAND_HEIGHT,
            None,
            None,
            hinst,
            None,
        )
        if not hwnd:
            return
        self._hwnd = int(hwnd)
        self._ensure_fonts()

        try:
            _comctl32.InitCommonControls()
            tip_hwnd = _u32.CreateWindowExW(
                _WS_EX_TOPMOST,
                "tooltips_class32",
                None,
                _WS_POPUP | _TTS_NOPREFIX | _TTS_ALWAYSTIP,
                0,
                0,
                0,
                0,
                hwnd,
                None,
                hinst,
                None,
            )
            if tip_hwnd:
                self._tip_hwnd = int(tip_hwnd)
                ti = _TOOLINFOW()
                ti.cbSize = ctypes.sizeof(_TOOLINFOW)
                ti.uFlags = _TTF_IDISHWND | _TTF_SUBCLASS
                ti.hwnd = hwnd
                ti.uId = hwnd
                ti.lpszText = "GCP 크레딧"
                _u32.SendMessageW(tip_hwnd, _TTM_ADDTOOLW, 0, ctypes.byref(ti))
                _u32.SendMessageW(tip_hwnd, _TTM_SETMAXTIPWIDTH, 0, ctypes.c_void_p(360))
        except Exception:
            self._tip_hwnd = 0

        rebar, _, _ = self._find_rebar_and_tm()
        if rebar:
            self._attach_to_rebar(self._hwnd, rebar)
        self._paint_layered(force_place=True)

        if self._stop_flag:
            _u32.PostMessageW(self._hwnd, _WM_CLOSE, 0, 0)
        _u32.SetTimer(self._hwnd, _TIMER_ID, 1500, None)

        msg = wintypes.MSG()
        while _u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            _u32.TranslateMessage(ctypes.byref(msg))
            _u32.DispatchMessageW(ctypes.byref(msg))

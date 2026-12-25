"""Optional Windows system tray integration using pystray and Pillow."""

from __future__ import annotations

from typing import Callable

from PIL import Image, ImageDraw

import icons

try:
    import pystray

    TRAY_AVAILABLE = True
except ImportError:
    pystray = None  # type: ignore[assignment]
    TRAY_AVAILABLE = False


def _status_color(remaining_pct: float | None, is_demo: bool, has_error: bool) -> str:
    if has_error:
        return "#EB5757"
    if is_demo or remaining_pct is None:
        return "#6D78D5"
    if remaining_pct >= 40.0:
        return "#4CB782"
    if remaining_pct >= 15.0:
        return "#F2994A"
    return "#EB5757"


def render_tray_icon(
    remaining_pct: float | None = None,
    is_demo: bool = False,
    has_error: bool = False,
) -> Image.Image:
    """Draw a crisp 64x64 Indigo Cloud Badge tray icon on a white squircle with status dot."""
    size = 64
    scale = 2
    px = size * scale
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Crisp white squircle base (matches Desktop icon & light widget)
    pad = 4 * scale
    radius = 15 * scale
    draw.rounded_rectangle(
        (pad, pad, px - pad, px - pad),
        radius=radius,
        fill="#FFFFFF",
        outline="#DEDEDE",
        width=2 * scale,
    )

    # Centered Indigo Cloud Badge mark (shifted slightly up so status dot stays clear)
    mark_size = int(round(px * 0.72))
    mark = icons.draw_gcp_icon(
        size=mark_size,
        monochrome_color="#EB5757" if has_error else None,
    )
    offset_x = (px - mark_size) // 2
    offset_y = (px - mark_size) // 2 - 2 * scale
    img.alpha_composite(mark, (offset_x, offset_y))

    # Compact bottom-right status indicator dot (with clean white halo cutout)
    dot_color = _status_color(remaining_pct, is_demo, has_error)
    dot_r = 6.5 * scale
    halo_r = 9.0 * scale
    cx = px - 10.5 * scale
    cy = px - 10.5 * scale
    draw.ellipse((cx - halo_r, cy - halo_r, cx + halo_r, cy + halo_r), fill="#FFFFFF")
    draw.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), fill=dot_color)

    return img.resize((size, size), Image.Resampling.LANCZOS)


class TrayController:
    """Thread-safe pystray wrapper marshaling all callbacks to the Tk main thread."""

    def __init__(
        self,
        ui_dispatch: Callable[[Callable[[], None]], None],
        on_toggle_visible: Callable[[], None],
        on_refresh: Callable[[], None],
        on_toggle_topmost: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_open_console: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._dispatch = ui_dispatch
        self._on_toggle_visible = on_toggle_visible
        self._on_refresh = on_refresh
        self._on_toggle_topmost = on_toggle_topmost
        self._on_open_settings = on_open_settings
        self._on_open_console = on_open_console
        self._on_quit = on_quit
        self._icon = None
        self._lang = "ko"

    def set_language(self, lang: str) -> None:
        self._lang = "en" if str(lang or "ko").strip().lower() == "en" else "ko"

    def _lbl(self, ko: str, en: str) -> str:
        return en if self._lang == "en" else ko

    @property
    def active(self) -> bool:
        return self._icon is not None

    def start(self, remaining_pct: float | None = None, is_demo: bool = True, lang: str = "ko") -> bool:
        if not TRAY_AVAILABLE or self._icon is not None:
            return False
        self.set_language(lang)

        menu = pystray.Menu(
            pystray.MenuItem(
                lambda _item: self._lbl("위젯 보이기/숨기기", "Show / Hide Widget"),
                lambda _icon, _item: self._dispatch(self._on_toggle_visible),
                default=True,
            ),
            pystray.MenuItem(
                lambda _item: self._lbl("지금 새로고침", "Refresh Now"),
                lambda _icon, _item: self._dispatch(self._on_refresh),
            ),
            pystray.MenuItem(
                lambda _item: self._lbl("항상 위 토글", "Toggle Always on Top"),
                lambda _icon, _item: self._dispatch(self._on_toggle_topmost),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda _item: self._lbl("설정", "Settings"),
                lambda _icon, _item: self._dispatch(self._on_open_settings),
            ),
            pystray.MenuItem(
                lambda _item: self._lbl("GCP 결제 콘솔 열기", "Open GCP Billing Console"),
                lambda _icon, _item: self._dispatch(self._on_open_console),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda _item: self._lbl("종료", "Quit"),
                lambda _icon, _item: self._dispatch(self._on_quit),
            ),
        )
        image = render_tray_icon(remaining_pct=remaining_pct, is_demo=is_demo, has_error=False)
        title = self._lbl("GCP 크레딧 모니터", "GCP Credit Monitor")
        self._icon = pystray.Icon("gcp_credit_widget", image, title, menu)
        self._icon.run_detached()
        return True

    def update_icon(
        self,
        remaining_pct: float | None,
        is_demo: bool = False,
        has_error: bool = False,
        tooltip: str | None = None,
        lang: str | None = None,
    ) -> None:
        if lang is not None:
            self.set_language(lang)
        if not self._icon:
            return
        try:
            self._icon.icon = render_tray_icon(remaining_pct, is_demo=is_demo, has_error=has_error)
            if tooltip:
                self._icon.title = tooltip[:120]
        except Exception:
            pass

    def stop(self) -> None:
        if not self._icon:
            return
        icon = self._icon
        self._icon = None
        try:
            icon.stop()
        except Exception:
            pass

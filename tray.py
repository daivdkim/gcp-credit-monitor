"""Optional Windows system tray integration using pystray and Pillow."""

from __future__ import annotations

from typing import Callable

from PIL import Image

import icons
from version import __version__

try:
    import pystray

    TRAY_AVAILABLE = True
except ImportError:
    pystray = None  # type: ignore[assignment]
    TRAY_AVAILABLE = False


def _status_color(remaining_pct: float | None, is_demo: bool, has_error: bool) -> str:
    if has_error:
        return "#FFD1D1"
    if is_demo or remaining_pct is None:
        return "#C7CEFF"
    if remaining_pct >= 40.0:
        return "#5CE09C"
    if remaining_pct >= 15.0:
        return "#F6AD55"
    return "#FCA5A5"


def render_tray_icon(
    remaining_pct: float | None = None,
    is_demo: bool = False,
    has_error: bool = False,
) -> Image.Image:
    """Render full-bleed 64x64 Indigo Cloud Badge with a single dynamic status pip."""
    return icons.draw_gcp_icon(
        size=64,
        monochrome_color="#EB5757" if has_error else None,
        pip_color=_status_color(remaining_pct, is_demo, has_error),
    )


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
        on_open_update: Callable[[], None] | None = None,
        on_open_credits_console: Callable[[], None] | None = None,
        on_open_quotas: Callable[[], None] | None = None,
    ) -> None:
        self._dispatch = ui_dispatch
        self._on_toggle_visible = on_toggle_visible
        self._on_refresh = on_refresh
        self._on_toggle_topmost = on_toggle_topmost
        self._on_open_settings = on_open_settings
        self._on_open_console = on_open_console
        self._on_quit = on_quit
        self._on_open_update = on_open_update
        self._on_open_credits_console = on_open_credits_console
        self._on_open_quotas = on_open_quotas
        self._icon = None
        self._lang = "ko"
        self._update_version = ""
        self._renewal_due = False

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
            pystray.MenuItem(f"GCP Credit Monitor v{__version__}", None, enabled=False),
            pystray.MenuItem(
                lambda _item: self._lbl(
                    f"새 버전 다운로드 (v{self._update_version}) ↗",
                    f"Download Update (v{self._update_version}) ↗",
                ),
                lambda _icon, _item: self._on_open_update and self._dispatch(self._on_open_update),
                visible=lambda _item: bool(self._update_version and self._on_open_update is not None),
            ),
            pystray.MenuItem(
                lambda _item: self._lbl("크레딧 CSV 받기 (갱신 확인) ↗", "Get Credits CSV (Renewal) ↗"),
                lambda _icon, _item: self._on_open_credits_console and self._dispatch(self._on_open_credits_console),
                visible=lambda _item: bool(self._renewal_due and self._on_open_credits_console is not None),
            ),
            pystray.Menu.SEPARATOR,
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
            pystray.MenuItem(
                lambda _item: self._lbl("Vertex AI 한도(할당량) 확인 ↗", "Check Vertex AI Quotas ↗"),
                lambda _icon, _item: self._on_open_quotas and self._dispatch(self._on_open_quotas),
                visible=lambda _item: self._on_open_quotas is not None,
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

    def set_update_version(self, version: str) -> None:
        new_ver = str(version or "").strip().lstrip("vV")
        changed = new_ver != self._update_version
        self._update_version = new_ver
        if changed and self._icon:
            try:
                self._icon.update_menu()
            except Exception:
                pass

    def notify_update(self, version: str, lang: str | None = None) -> bool:
        ver = str(version or "").strip().lstrip("vV")
        if not self._icon or not ver:
            return False
        if lang is not None:
            self.set_language(lang)
        title = "GCP Credit Monitor"
        body = (
            f"Version v{ver} is available — download from the tray menu or widget."
            if self._lang == "en"
            else f"새 버전 v{ver} 출시 — 트레이 메뉴나 위젯에서 다운로드할 수 있습니다."
        )
        try:
            self._icon.notify(body, title)
            return True
        except Exception:
            return False

    def set_renewal_due(self, due: bool) -> None:
        new_due = bool(due)
        changed = new_due != self._renewal_due
        self._renewal_due = new_due
        if changed and self._icon:
            try:
                self._icon.update_menu()
            except Exception:
                pass

    def notify_renewal(self, message: str, lang: str | None = None) -> bool:
        body = str(message or "").strip()
        if not self._icon or not body:
            return False
        if lang is not None:
            self.set_language(lang)
        title = "GCP Credit Monitor"
        try:
            self._icon.notify(body, title)
            return True
        except Exception:
            return False

    def stop(self) -> None:
        if not self._icon:
            return
        icon = self._icon
        self._icon = None
        try:
            icon.stop()
        except Exception:
            pass

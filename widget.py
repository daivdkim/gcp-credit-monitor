"""Windows Edge WebView2 (pywebview) desktop widget for GCP Credits & Vertex AI."""

from __future__ import annotations

import argparse
import copy
import ctypes
import json
import re
import shutil
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from config import (
    APP_DIR,
    BUNDLE_DIR,
    DATA_DIR,
    currency_symbol_for,
    format_money,
    load_config,
    normalize_currency_code,
    resolve_csv_watch_dir,
    save_config,
    validate_and_clamp_config,
)
from csv_watcher import (
    DownloadsCsvWatcher,
    decode_csv_bytes,
    file_sha256,
    parse_gcp_credits_table_text,
)
from gcp_client import (
    KST,
    BillingSnapshot,
    GcpClientError,
    ServiceAccountAuth,
    VertexTokenSnapshot,
    _normalize_credit_name,
    compute_monthly_renewal_reminder,
    discover_billing_table,
    fetch_billing_summary,
    fetch_vertex_tokens,
    is_builtin_demo_config,
    make_demo_snapshot,
    parse_gcp_credits_csv,
    test_connection,
)
from startup import acquire_single_instance_mutex, is_startup_enabled, set_startup_enabled
from taskbar_band import TASKBAR_AVAILABLE, TaskbarBandController
from tray import TRAY_AVAILABLE, TrayController
from updater import (
    GITHUB_RELEASES_URL,
    UPDATE_CHECK_INTERVAL_SECONDS,
    fetch_latest_release,
    sanitize_release_url,
)
from version import __version__

UI_INDEX_PATH = BUNDLE_DIR / "ui" / "index.html"
WEBVIEW_STORAGE_PATH = DATA_DIR / ".webview_cache"
APP_ICO_PATH = BUNDLE_DIR / "gcp_icon.ico"
CONSOLE_BILLING_URL = "https://console.cloud.google.com/billing"
CONSOLE_CREDITS_FALLBACK_URL = "https://console.cloud.google.com/billing/credits"
CONSOLE_QUOTAS_URL = "https://console.cloud.google.com/apis/api/aiplatform.googleapis.com/quotas"
BILLING_ID_RE = re.compile(r"_v1_([0-9A-Fa-f]{6})_([0-9A-Fa-f]{6})_([0-9A-Fa-f]{6})$")


def build_console_url(config: dict[str, Any], page: str = "billing") -> str:
    """Return direct GCP Console URL ('billing', 'credits', or 'quotas') with optional authuser."""
    cfg = config or {}
    authuser = str(cfg.get("console_authuser") or "").strip()
    page_key = str(page or "").strip().lower()
    if page_key == "quotas":
        project_id = str(cfg.get("project_id") or "").strip()
        if not project_id:
            bq_table = str(cfg.get("bq_table") or "").strip().strip("`")
            if bq_table.count(".") >= 2 and " " not in bq_table:
                candidate = bq_table.split(".", 1)[0].strip()
                if candidate and candidate != "your-project-id":
                    project_id = candidate
        params: list[str] = []
        if project_id:
            params.append(f"project={quote(project_id, safe='-')}")
        if authuser:
            params.append(f"authuser={quote(authuser, safe='@._+-')}")
        return f"{CONSOLE_QUOTAS_URL}?{'&'.join(params)}" if params else CONSOLE_QUOTAS_URL

    bq_table = str(cfg.get("bq_table") or "").strip().strip("`")
    match = BILLING_ID_RE.search(bq_table)
    is_credits = page_key == "credits"
    if match:
        g1, g2, g3 = (part.upper() for part in match.groups())
        base = f"https://console.cloud.google.com/billing/{g1}-{g2}-{g3}"
        url = f"{base}/credits" if is_credits else base
    else:
        url = CONSOLE_CREDITS_FALLBACK_URL if is_credits else CONSOLE_BILLING_URL
    if authuser:
        url = f"{url}?authuser={quote(authuser, safe='@._+-')}"
    return url


def build_console_credits_url(config: dict[str, Any]) -> str:
    """Return direct GCP Billing Credits URL using the billing account ID in bq_table when available."""
    return build_console_url(config, page="credits")

SHADOW_PAD = 12
MAIN_WIDTH = 384 + SHADOW_PAD * 2
INITIAL_HEIGHT = 406 + SHADOW_PAD * 2
COMPACT_HEIGHT = 86 + SHADOW_PAD * 2
SETTINGS_WIDTH = 468 + SHADOW_PAD * 2
SETTINGS_HEIGHT = 626 + SHADOW_PAD * 2


def format_krw(amount: float, symbol: str = "₩") -> str:
    val = float(amount)
    if abs(val) < 0.5:
        val = 0.0
    return f"{symbol}{val:,.0f}"


def format_tokens(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.2f}M"
    if count >= 1_000:
        return f"{count / 1_000:.1f}K"
    return str(count)


def format_bytes_mb(num_bytes: int) -> str:
    if num_bytes <= 0:
        return ""
    mb = num_bytes / (1024 * 1024)
    return f"{mb:.1f}MB" if mb < 10 else f"{mb:.0f}MB"


def shorten_model_name(model_id: str) -> str:
    name = model_id.rsplit("/", 1)[-1]
    return name[:22] + ".." if len(name) > 24 else name


def format_expiry_badge(expires_at: str, lang: str = "ko") -> tuple[str, str]:
    """Return (text, level) where level is '', 'warn', or 'error'."""
    text = (expires_at or "").strip()
    if not text:
        return "", ""
    try:
        exp_date = datetime.fromisoformat(text[:10]).date()
        today = datetime.now(KST).date()
        days = (exp_date - today).days
        short_date = exp_date.strftime("%y.%m.%d")
        if days < 0:
            prefix = "Exp" if str(lang or "ko").strip().lower() == "en" else "만료"
            return f"{prefix} {short_date}", "error"
        if days <= 14:
            return f"D-{days} · {short_date}", "warn"
        return f"~{short_date}", ""
    except ValueError:
        return text[:12], ""


def format_short_date(date_str: str) -> str:
    text = (date_str or "").strip()
    if not text:
        return ""
    try:
        return datetime.fromisoformat(text[:10]).date().strftime("%y.%m.%d")
    except ValueError:
        return text[:10]


def format_credit_period(start_date: str, expires_at: str) -> str:
    s = format_short_date(start_date)
    e = format_short_date(expires_at)
    if s and e:
        return f"{s} ~ {e}"
    if e:
        return f"~ {e}"
    if s:
        return f"{s} ~"
    return ""


def _match_bq_credit_id(credit_id: str, bq_id: str) -> bool:
    """Match a local credit ID (e.g. demo1234-2026-12) against a BigQuery credit UUID/ID."""
    local = str(credit_id or "").strip().lower()
    remote = str(bq_id or "").strip().lower()
    if not local or not remote:
        return False
    if local == remote:
        return True
    core = re.sub(r"-\d{4}-\d{2}(?:-\d{2})?$", "", local)
    if len(core) >= 6 and remote.startswith(core):
        return True
    return False


def resolve_active_currency(config: dict[str, Any], bq: BillingSnapshot) -> tuple[str, str]:
    """Resolve effective (ISO currency code, symbol) honoring explicit override, BQ, CSV, and locale."""
    explicit = normalize_currency_code(config.get("currency"), allow_auto=True)
    if explicit and explicit != "auto":
        return explicit, currency_symbol_for(explicit)

    if bq.has_data:
        bq_cur = normalize_currency_code(bq.currency, allow_auto=False)
        if bq_cur:
            return bq_cur, currency_symbol_for(bq_cur)

    detected = normalize_currency_code(config.get("detected_currency"), allow_auto=False)
    if detected:
        return detected, currency_symbol_for(detected)

    for c in config.get("credits") or []:
        if isinstance(c, dict):
            cc = normalize_currency_code(c.get("currency"), allow_auto=False)
            if cc:
                return cc, currency_symbol_for(cc)

    lang = str(config.get("language") or "ko").strip().lower()
    fallback_code = "USD" if lang == "en" else "KRW"
    return fallback_code, currency_symbol_for(fallback_code)


def _format_vertex_cost(usd_amount: float, cur_code: str, usd_to_krw: float) -> str:
    """Format Vertex AI estimated cost honestly without applying KRW FX to USD/EUR/etc."""
    if cur_code == "KRW":
        return f"~{format_money(usd_amount * usd_to_krw, 'KRW')}"
    return f"~{format_money(usd_amount, 'USD')}"


def _build_credits_payload(
    config: dict[str, Any],
    bq: BillingSnapshot,
    cur_code: str,
    sym: str,
) -> tuple[list[dict[str, Any]], int, int, float, float, list[dict[str, Any]]]:
    """Build UI-ready credits list using exact BigQuery credit.id deductions with FIFO fallback."""
    raw_list = config.get("credits")
    if not isinstance(raw_list, list) or not raw_list:
        credit_cfg = config.get("credit") or {}
        raw_list = [
            {
                "id": "primary-credit",
                "name": str(credit_cfg.get("name") or "GCP 크레딧"),
                "status": "active" if float(credit_cfg.get("baseline_remaining", 0.0)) > 0 else "used",
                "remaining_amount": float(credit_cfg.get("baseline_remaining", 0.0)),
                "original_amount": float(credit_cfg.get("original_amount", 0.0)),
                "start_date": "",
                "expires_at": str(credit_cfg.get("expires_at") or ""),
                "note": "월간 프로 혜택",
            }
        ]
    elif is_builtin_demo_config(config) and cur_code != "KRW":
        raw_list = [copy.deepcopy(raw_list[0])]
        raw_list[0]["remaining_amount"] = float(bq.remaining_amount)
        raw_list[0]["original_amount"] = float(bq.original_amount)

    # Sort active credits by earliest expiry (FIFO burn order matching GCP)
    active_raw = [copy.deepcopy(c) for c in raw_list if str(c.get("status") or "") == "active"]
    ended_raw = [copy.deepcopy(c) for c in raw_list if str(c.get("status") or "") != "active"]
    active_raw.sort(key=lambda c: str(c.get("expires_at") or "9999-99-99"))

    per_active_deduct = [0.0] * len(active_raw)
    unregistered_bq: list[dict[str, Any]] = []
    if bq.has_data:
        breakdown = dict(bq.credit_used_by_id or {})
        names_map = dict(bq.credit_names_by_id or {})
        matched_total = 0.0
        if breakdown:
            for bq_cid, used_val in breakdown.items():
                amt = max(0.0, float(used_val or 0.0))
                if amt <= 0.005:
                    continue
                target_idx = next(
                    (i for i, c in enumerate(active_raw) if _match_bq_credit_id(str(c.get("id") or ""), bq_cid)),
                    -1,
                )
                if target_idx < 0:
                    norm_bq_name = _normalize_credit_name(names_map.get(bq_cid) or bq_cid)
                    name_matches = [
                        i
                        for i, c in enumerate(active_raw)
                        if _normalize_credit_name(str(c.get("name") or "")) == norm_bq_name
                    ]
                    if len(name_matches) == 1:
                        target_idx = name_matches[0]
                if target_idx >= 0:
                    per_active_deduct[target_idx] += amt
                    matched_total += amt
                else:
                    matched_ended = any(
                        _match_bq_credit_id(str(c.get("id") or ""), bq_cid) for c in ended_raw
                    )
                    if not matched_ended:
                        disp_name = _normalize_credit_name(names_map.get(bq_cid) or bq_cid)
                        unregistered_bq.append(
                            {
                                "id": bq_cid,
                                "name": disp_name,
                                "used_amount": round(amt, 2),
                                "used_text": format_money(amt, cur_code, sym),
                            }
                        )
            fifo_left = max(0.0, float(bq.credit_used_since_baseline or 0.0) - matched_total)
        else:
            fifo_left = max(0.0, float(bq.credit_used_since_baseline or 0.0))
    else:
        fifo_left = 0.0

    items: list[dict[str, Any]] = []
    active_count = 0
    ended_count = 0
    active_rem_sum = 0.0
    active_orig_sum = 0.0

    for idx, c in enumerate(active_raw):
        orig = max(0.0, float(c.get("original_amount") or 0.0))
        base_rem = max(0.0, float(c.get("remaining_amount") or 0.0))
        direct_used = min(base_rem, per_active_deduct[idx])
        after_direct = max(0.0, base_rem - direct_used)
        fifo_used = min(after_direct, fifo_left)
        rem = max(0.0, after_direct - fifo_used)
        fifo_left = max(0.0, fifo_left - fifo_used)

        status = "active" if rem > 0.005 else "used"
        pct = min(max((rem / orig * 100.0) if orig > 0 else 0.0, 0.0), 100.0)
        level = "" if pct >= 40.0 else ("warn" if pct >= 15.0 else "error")
        if status == "active":
            active_count += 1
            active_rem_sum += rem
            active_orig_sum += orig
        else:
            ended_count += 1

        items.append(
            {
                "id": str(c.get("id") or ""),
                "name": str(c.get("name") or "GCP 크레딧"),
                "status": status,
                "remaining_amount": round(rem, 2),
                "remaining_text": format_money(rem, cur_code, sym),
                "original_amount": round(orig, 2),
                "original_text": format_money(orig, cur_code, sym),
                "remaining_pct": round(pct, 1),
                "level": level,
                "start_date": str(c.get("start_date") or ""),
                "expires_at": str(c.get("expires_at") or ""),
                "period_text": format_credit_period(
                    str(c.get("start_date") or ""), str(c.get("expires_at") or "")
                ),
                "note": str(c.get("note") or ""),
            }
        )

    for c in ended_raw:
        status = str(c.get("status") or "used")
        orig = max(0.0, float(c.get("original_amount") or 0.0))
        rem = max(0.0, float(c.get("remaining_amount") or 0.0))
        ended_count += 1
        items.append(
            {
                "id": str(c.get("id") or ""),
                "name": str(c.get("name") or "GCP 크레딧"),
                "status": status,
                "remaining_amount": round(rem, 2),
                "remaining_text": format_money(rem, cur_code, sym),
                "original_amount": round(orig, 2),
                "original_text": format_money(orig, cur_code, sym),
                "remaining_pct": 0.0,
                "level": "error" if status == "expired" else "",
                "start_date": str(c.get("start_date") or ""),
                "expires_at": str(c.get("expires_at") or ""),
                "period_text": format_credit_period(
                    str(c.get("start_date") or ""), str(c.get("expires_at") or "")
                ),
                "note": str(c.get("note") or ""),
            }
        )

    return items, active_count, ended_count, active_rem_sum, active_orig_sum, unregistered_bq


def _sync_primary_credit_from_list(cfg: dict[str, Any]) -> None:
    """Keep cfg['credit'] baseline synced with the active items in cfg['credits']."""
    credits_list = cfg.get("credits") or []
    active = [c for c in credits_list if str(c.get("status") or "") == "active"]
    active.sort(key=lambda c: str(c.get("expires_at") or "9999-99-99"))
    credit_cfg = cfg.setdefault("credit", {})
    now_iso = datetime.now(KST).replace(microsecond=0).isoformat()
    if active:
        credit_cfg["name"] = str(active[0].get("name") or credit_cfg.get("name") or "GCP 크레딧")
        credit_cfg["baseline_remaining"] = round(sum(float(c.get("remaining_amount") or 0.0) for c in active), 2)
        credit_cfg["original_amount"] = round(sum(float(c.get("original_amount") or 0.0) for c in active), 2)
        credit_cfg["expires_at"] = str(active[0].get("expires_at") or "")
        credit_cfg["baseline_since"] = now_iso
    else:
        credit_cfg["baseline_remaining"] = 0.0
        credit_cfg["baseline_since"] = now_iso


def build_state_payload(
    config: dict[str, Any],
    bq: BillingSnapshot,
    mon: VertexTokenSnapshot,
    last_bq_error: str = "",
    last_mon_error: str = "",
    bq_in_flight: bool = False,
    mon_in_flight: bool = False,
    startup_enabled: bool = False,
    csv_sync_notice: str = "",
    update_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pure serializer converting backend snapshots + config into the UI state dict."""
    lang = "en" if str(config.get("language") or "ko").strip().lower() == "en" else "ko"
    is_en = lang == "en"
    cur_code, sym = resolve_active_currency(config, bq)
    usd_to_krw = float(config.get("usd_to_krw", 1450.0))
    credit_cfg = config.get("credit") or {}
    win_cfg = config.get("window") or {}
    sa_path = str(config.get("service_account_path") or "").strip()
    is_demo = not bool(sa_path)
    has_error = bool(last_bq_error or last_mon_error)
    monitoring_enabled = bool(config.get("monitoring_enabled", True))

    pct = max(0.0, min(100.0, float(bq.remaining_pct)))
    if pct >= 40.0:
        level = ""
    elif pct >= 15.0:
        level = "warn"
    else:
        level = "error"

    expiry_text, expiry_level = format_expiry_badge(str(credit_cfg.get("expires_at") or ""), lang=lang)
    if bq.budget_limit > 0:
        month_net_text = (
            f"{format_money(bq.month_net_cost, cur_code, sym)} / "
            f"{format_money(bq.budget_limit, cur_code, sym)}"
        )
    else:
        month_net_text = format_money(bq.month_net_cost, cur_code, sym)

    cache_total = mon.today_cache_read_tokens + mon.today_cache_write_tokens
    top_model_name = ""
    top_model_meta = ""
    top_model_tooltip = "No active Vertex AI model" if is_en else "활성 Vertex AI 모델 없음"
    if not is_demo and monitoring_enabled and mon.models:
        top = mon.models[0]
        top_model_name = shorten_model_name(top.model_id)
        top_model_meta = (
            f"{format_tokens(top.input_tokens)}/{format_tokens(top.output_tokens)} "
            f"· {_format_vertex_cost(top.estimated_usd, cur_code, usd_to_krw)}"
        )
        top_model_tooltip = (
            f"{top.model_id}\n"
            f"IN {top.input_tokens:,} · OUT {top.output_tokens:,} "
            f"· CACHE {top.cache_read_tokens + top.cache_write_tokens:,}"
        )

    err_msg = (last_bq_error or last_mon_error).replace("\n", " ").strip()
    if len(err_msg) > 110:
        err_msg = err_msg[:107] + "..."

    bq_table_set = bool(str(config.get("bq_table") or "").strip())
    if is_demo:
        bq_part = "Billing --:--" if is_en else "결제 --:--"
    elif not bq_table_set and not bq.has_data:
        bq_part = "Billing pending" if is_en else "결제 대기"
    else:
        bq_part = (
            f"Billing {bq.fetched_at.strftime('%H:%M')}"
            if is_en
            else f"결제 {bq.fetched_at.strftime('%H:%M')}"
        )

    mon_ts = "--:--" if is_demo else mon.fetched_at.strftime("%H:%M")
    mon_part = f"Tokens {mon_ts}" if is_en else f"토큰 {mon_ts}"
    mb_str = format_bytes_mb(bq.bytes_billed)
    footer_parts = [bq_part]
    if mb_str:
        footer_parts.append(mb_str)
    footer_parts.append(mon_part)

    credits_items, active_cnt, ended_cnt, active_rem_sum, _, unregistered_bq = _build_credits_payload(
        config, bq, cur_code, sym
    )
    renewal_reminder = compute_monthly_renewal_reminder(config.get("credits") or [], lang=lang)
    renewal_due = bool(renewal_reminder.get("due"))
    renewal_msg = str(renewal_reminder.get("message") or "")
    credits_alert = bool(unregistered_bq or renewal_due)
    default_credit_title = "GCP Credits" if is_en else "GCP 크레딧"
    display_credit_name = str(credit_cfg.get("name") or default_credit_title)
    if active_cnt > 1:
        first_active = next((c["name"] for c in credits_items if c["status"] == "active"), display_credit_name)
        display_credit_name = (
            f"{first_active} +{active_cnt - 1} more"
            if is_en
            else f"{first_active} 외 {active_cnt - 1}건"
        )

    cs_cfg = config.get("csv_sync") or {}
    resolved_watch_dir = resolve_csv_watch_dir(cs_cfg.get("watch_dir"))
    watch_dir_missing = bool(cs_cfg.get("watch_downloads", True)) and not (
        resolved_watch_dir.exists() and resolved_watch_dir.is_dir()
    )

    uc_cfg = config.get("update_check") or {}
    update_enabled = bool(uc_cfg.get("enabled", True))
    raw_update_ver = str((update_info or {}).get("version") or "").strip().lstrip("vV")
    has_update = bool(update_enabled and update_info and update_info.get("has_update") and raw_update_ver)
    dismissed_ver = str(uc_cfg.get("dismissed_version") or "").strip().lstrip("vV")
    update_dismissed = bool(has_update and raw_update_ver == dismissed_ver)
    update_url = sanitize_release_url(str((update_info or {}).get("url") or GITHUB_RELEASES_URL))

    return {
        "language": lang,
        "currency_code": cur_code,
        "currency_symbol": sym,
        "is_demo": is_demo,
        "has_error": has_error,
        "bq_error": last_bq_error,
        "mon_error": last_mon_error,
        "error_text": err_msg,
        "is_refreshing": bool(bq_in_flight or mon_in_flight),
        "monitoring_enabled": monitoring_enabled,
        "startup_enabled": bool(startup_enabled),
        "credit_name": display_credit_name,
        "credits_list": credits_items,
        "active_credits_count": active_cnt,
        "ended_credits_count": ended_cnt,
        "total_credits_count": len(credits_items),
        "active_remaining_text": format_money(active_rem_sum, cur_code, sym),
        "unregistered_bq_credits": unregistered_bq,
        "renewal_reminder": renewal_reminder,
        "renewal_due": renewal_due,
        "renewal_message": renewal_msg,
        "credits_alert": credits_alert,
        "version": __version__,
        "update": {
            "enabled": update_enabled,
            "available": has_update,
            "version": raw_update_ver if has_update else "",
            "url": update_url,
            "dismissed": update_dismissed,
        },
        "update_version": raw_update_ver if has_update else "",
        "update_dot": bool(has_update and not update_dismissed),
        "csv_sync_notice": str(csv_sync_notice or ""),
        "default_watch_dir": str(Path.home() / "Downloads"),
        "watch_dir_missing": watch_dir_missing,
        "expiry_text": expiry_text,
        "expiry_level": expiry_level,
        "remaining_text": format_money(bq.remaining_amount, cur_code, sym),
        "original_text": format_money(bq.original_amount, cur_code, sym),
        "remaining_pct": round(pct, 2),
        "remaining_level": level,
        "month_net_text": month_net_text,
        "today_bq_text": format_money(bq.today_credit_used, cur_code, sym),
        "tok_in_text": format_tokens(mon.today_input_tokens),
        "tok_out_text": format_tokens(mon.today_output_tokens),
        "tok_cache_text": format_tokens(cache_total),
        "vertex_today_cost_text": _format_vertex_cost(mon.today_estimated_usd, cur_code, usd_to_krw),
        "vertex_1h_cost_text": _format_vertex_cost(mon.last_1h_estimated_usd, cur_code, usd_to_krw),
        "top_model_name": top_model_name,
        "top_model_meta": top_model_meta,
        "top_model_tooltip": top_model_tooltip,
        "footer_text": " · ".join(footer_parts),
        "window": {
            "always_on_top": bool(win_cfg.get("always_on_top", True)),
            "compact_mode": bool(win_cfg.get("compact_mode", False)),
            "locked": bool(win_cfg.get("locked", False)),
            "taskbar_mode": bool(win_cfg.get("taskbar_mode", True)),
            "opacity": float(win_cfg.get("opacity", 1.0)),
        },
        "config": copy.deepcopy(config),
    }


def _screen_size() -> tuple[int, int]:
    if sys.platform == "win32":
        try:
            u32 = ctypes.windll.user32
            return int(u32.GetSystemMetrics(0)), int(u32.GetSystemMetrics(1))
        except Exception:
            pass
    return 1920, 1080


def _work_area() -> tuple[int, int, int, int]:
    if sys.platform == "win32":
        try:
            class _RECT(ctypes.Structure):
                _fields_ = [
                    ("left", ctypes.c_long),
                    ("top", ctypes.c_long),
                    ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long),
                ]

            rect = _RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
                return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
        except Exception:
            pass
    sw, sh = _screen_size()
    return 0, 0, sw, max(100, sh - 44)


def _apply_win32_style(window: Any, opacity: float = 1.0) -> None:
    """Apply DirectComposition per-pixel transparent glass + WS_EX_TOOLWINDOW (no HWND recreate)."""
    if sys.platform != "win32":
        return
    try:
        form = getattr(window, "native", None)
        if form is None:
            return

        def _apply() -> None:
            try:
                hwnd = int(form.Handle.ToInt64())
                # Hide from taskbar using WS_EX_TOOLWINDOW without recreating the WinForms Handle
                # (mutating form.ShowInTaskbar calls RecreateHandle() and aborts WebView2 with E_ABORT).
                GWL_EXSTYLE = -20
                WS_EX_TOOLWINDOW = 0x00000080
                WS_EX_APPWINDOW = 0x00040000
                u32 = ctypes.WinDLL("user32", use_last_error=True)
                ex_style = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                new_ex = (ex_style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
                if new_ex != ex_style:
                    u32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_ex)
                    u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)

                import System.Drawing as SD  # type: ignore[import-not-found]

                form.BackColor = SD.Color.Black
                wv = getattr(form, "webview", None)
                if wv is not None:
                    wv.DefaultBackgroundColor = SD.Color.Transparent

                class _MARGINS(ctypes.Structure):
                    _fields_ = [
                        ("cxLeftWidth", ctypes.c_int),
                        ("cxRightWidth", ctypes.c_int),
                        ("cyTopHeight", ctypes.c_int),
                        ("cyBottomHeight", ctypes.c_int),
                    ]

                dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
                margins = _MARGINS(-1, -1, -1, -1)
                dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
            except Exception:
                pass
            try:
                raw_op = float(opacity)
                if raw_op > 0.0:
                    clamped = max(0.35, min(1.0, raw_op))
                    if clamped < 0.995:
                        form.Opacity = clamped
            except Exception:
                pass

        if getattr(form, "InvokeRequired", False):
            import System  # type: ignore[import-not-found]

            form.BeginInvoke(System.Action(_apply))
        else:
            _apply()
    except Exception:
        pass


def _set_win32_opacity(window: Any, opacity: float) -> None:
    if sys.platform != "win32":
        return
    try:
        form = getattr(window, "native", None)
        if form is None:
            return
        clamped = max(0.35, min(1.0, float(opacity)))
        val = 1.0 if clamped >= 0.995 else clamped

        def _apply() -> None:
            try:
                form.Opacity = val
            except Exception:
                pass

        if getattr(form, "InvokeRequired", False):
            import System  # type: ignore[import-not-found]

            form.BeginInvoke(System.Action(_apply))
        else:
            _apply()
    except Exception:
        pass


class WidgetApi:
    """JavaScript bridge exposed to ui/index.html via pywebview."""

    def __init__(self, app: GcpCreditWebViewApp, is_settings: bool = False) -> None:
        self._app = app
        self._is_settings = is_settings

    def get_window_role(self) -> str:
        return "settings" if self._is_settings else "main"

    def get_state(self) -> dict[str, Any]:
        return self._app.get_state_payload()

    def open_settings(self) -> None:
        self._app.open_settings_window()

    def close_settings(self, restore_opacity: bool = True) -> None:
        self._app.close_settings_window(bool(restore_opacity))

    def refresh_all(self) -> None:
        self._app.refresh_all()

    def toggle_topmost(self) -> None:
        self._app.toggle_topmost()

    def toggle_compact(self, compact: bool) -> None:
        self._app.toggle_compact(bool(compact))

    def toggle_locked(self, enabled: bool | None = None) -> dict[str, Any]:
        return self._app.toggle_locked(None if enabled is None else bool(enabled))

    def toggle_taskbar_mode(self, enabled: bool | None = None) -> None:
        self._app.toggle_taskbar_mode(enabled)

    def toggle_watch_downloads(self, enabled: bool) -> dict[str, Any]:
        return self._app.toggle_watch_downloads(bool(enabled))

    def browse_csv_watch_dir(self) -> str:
        return self._app.browse_csv_watch_dir()

    def set_csv_watch_dir(self, folder_path: str) -> dict[str, Any]:
        return self._app.set_csv_watch_dir(str(folder_path or ""))

    def set_language(self, lang: str) -> dict[str, Any]:
        return self._app.set_language(str(lang or "ko"))

    def set_opacity(self, value: float) -> None:
        self._app.set_opacity(float(value))

    def set_view_mode(self, mode: str) -> None:
        self._app.set_view_mode(str(mode))

    def resize_window(self, width: int, height: int, anchor_right: bool = False) -> None:
        self._app.resize_window(int(width), int(height), bool(anchor_right))

    def transition_view(self, mode: str, width: int, height: int, anchor_right: bool = False) -> None:
        self._app.transition_view(str(mode), int(width), int(height), bool(anchor_right))

    def open_console(self, page: str = "billing") -> None:
        self._app.open_console(str(page or "billing"))

    def open_update_url(self) -> None:
        self._app.open_update_url()

    def dismiss_update(self, version: str) -> dict[str, Any]:
        return self._app.dismiss_update(str(version or ""))

    def toggle_update_check(self, enabled: bool) -> dict[str, Any]:
        return self._app.toggle_update_check(bool(enabled))

    def hide_to_tray(self) -> None:
        self._app.hide_to_tray()

    def quit_app(self) -> None:
        self._app.quit_app()

    def browse_service_account(self) -> str:
        return self._app.browse_service_account()

    def test_gcp_connection(self, draft_cfg: dict[str, Any]) -> dict[str, Any]:
        return self._app.test_gcp_connection(draft_cfg)

    def save_settings(self, draft_cfg: dict[str, Any]) -> dict[str, Any]:
        return self._app.save_settings(draft_cfg)

    def toggle_startup(self, enabled: bool) -> dict[str, Any]:
        return self._app.toggle_startup(bool(enabled))

    def import_credits_csv(self) -> dict[str, Any]:
        return self._app.import_credits_csv()

    def import_credits_text(self, raw_text: str, source: str = "클립보드") -> dict[str, Any]:
        return self._app.import_credits_text(str(raw_text or ""), str(source or "클립보드"))

    def delete_credit(self, credit_id: str) -> dict[str, Any]:
        return self._app.delete_credit(str(credit_id))

    def restore_credit(self, credit_id: str) -> dict[str, Any]:
        return self._app.restore_credit(str(credit_id))


class GcpCreditWebViewApp:
    """Edge WebView2 host managing GCP polling, tray icon, positioning, and window lifecycle."""

    def __init__(self, smoke_test: bool = False) -> None:
        self.smoke_test = smoke_test
        self._lock = threading.Lock()
        self.app_config = load_config(create_if_missing=not smoke_test)
        self._auth: ServiceAccountAuth | None = None
        self._auth_key_path = ""

        self._bq_snapshot, self._mon_snapshot = make_demo_snapshot(self.app_config)
        self._last_bq_error = ""
        self._last_mon_error = ""
        self._bq_in_flight = False
        self._mon_in_flight = False

        self._stop_event = threading.Event()
        self._loaded_event = threading.Event()
        self._move_timer: threading.Timer | None = None
        self._view_mode = "main"
        self._resizing = False
        self._last_size = (0, 0)
        self._saved_main_pos: tuple[int, int] | None = None
        self._hidden = False
        self._closing = False
        self._next_bq_at = 0.0
        self._next_mon_at = 0.0
        self._next_update_at = 0.0
        self._update_info: dict[str, Any] | None = None
        self._update_in_flight = False
        self._smoke_exit_code = 0

        self._tray: TrayController | None = None
        self._taskbar: TaskbarBandController | None = None
        self._csv_watcher: DownloadsCsvWatcher | None = None
        self._csv_sync_notice = ""
        self._api = WidgetApi(self, is_settings=False)
        self._settings_api = WidgetApi(self, is_settings=True)
        self._window: Any = None
        self._settings_window: Any = None
        self._settings_loaded_event = threading.Event()
        self._settings_open = False

    def get_state_payload(self) -> dict[str, Any]:
        with self._lock:
            return build_state_payload(
                config=self.app_config,
                bq=self._bq_snapshot,
                mon=self._mon_snapshot,
                last_bq_error=self._last_bq_error,
                last_mon_error=self._last_mon_error,
                bq_in_flight=self._bq_in_flight,
                mon_in_flight=self._mon_in_flight,
                startup_enabled=is_startup_enabled(),
                csv_sync_notice=self._csv_sync_notice,
                update_info=self._update_info,
            )

    def _push_state(self) -> None:
        if self._closing or self._window is None or not self._loaded_event.is_set():
            return
        payload = self.get_state_payload()
        try:
            js = f"window.__onState && window.__onState({json.dumps(payload, ensure_ascii=False)});"
            self._window.evaluate_js(js)
        except Exception:
            pass
        self._update_tray(payload)
        self._sync_taskbar_band(payload)

    def _sync_taskbar_band(self, payload: dict[str, Any] | None = None) -> None:
        if self.smoke_test or not TASKBAR_AVAILABLE or self._closing:
            return
        s = payload or self.get_state_payload()
        enabled = bool((s.get("window") or {}).get("taskbar_mode", True))
        if enabled:
            if self._taskbar is None:
                self._taskbar = TaskbarBandController(
                    on_toggle_visible=self.toggle_visible,
                    on_refresh=self.refresh_all,
                    on_open_settings=self.open_settings_from_tray,
                    on_open_console=self.open_console,
                    on_disable_taskbar=lambda: self.toggle_taskbar_mode(False),
                    on_quit=self.quit_app,
                    on_open_update=self.open_update_url,
                    on_open_credits_console=lambda: self.open_console("credits"),
                    on_open_quotas=lambda: self.open_console("quotas"),
                )
            if not self._taskbar.active:
                self._taskbar.start(s)
            else:
                self._taskbar.update_state(s)
        elif self._taskbar is not None:
            tb = self._taskbar
            self._taskbar = None
            tb.stop()

    def _update_tray(self, payload: dict[str, Any] | None = None) -> None:
        if not self._tray:
            return
        s = payload or self.get_state_payload()
        lang = str(s.get("language") or "ko")
        prefix = "GCP Credits" if lang == "en" else "GCP 크레딧"
        tooltip = (
            f"{prefix} {s['remaining_text']} ({s['remaining_pct']:.1f}%)"
            + (" [DEMO]" if s["is_demo"] else "")
        )
        self._tray.update_icon(
            remaining_pct=float(s["remaining_pct"]),
            is_demo=bool(s["is_demo"]),
            has_error=bool(s["has_error"]),
            tooltip=tooltip,
            lang=lang,
        )
        self._tray.set_update_version(str(s.get("update_version") or ""))
        self._tray.set_renewal_due(bool(s.get("renewal_due")))
        self._maybe_notify_renewal(s)

    def _maybe_notify_renewal(self, payload: dict[str, Any] | None = None) -> None:
        if self.smoke_test or self._closing or self._tray is None:
            return
        with self._lock:
            if is_builtin_demo_config(self.app_config):
                return
            rem = (payload or {}).get("renewal_reminder") or {}
            if not bool(rem.get("due")):
                return
            expected_date = str(rem.get("expected_date") or "").strip()
            if not expected_date:
                return
            rr = self.app_config.setdefault("renewal_reminder", {})
            if expected_date == str(rr.get("notified_date") or "").strip():
                return
            rr["notified_date"] = expected_date
            save_config(self.app_config)
            msg = str(rem.get("message") or "").strip()
            lang = str(self.app_config.get("language") or "en")
        if msg:
            self._tray.notify_renewal(msg, lang=lang)

    def _get_auth(self) -> ServiceAccountAuth:
        with self._lock:
            sa_path = str(self.app_config.get("service_account_path") or "").strip()
            if not sa_path:
                raise GcpClientError("서비스 계정 JSON 키 경로가 설정되지 않았습니다.")
            if self._auth is None or self._auth_key_path != sa_path:
                self._auth = ServiceAccountAuth(sa_path)
                self._auth_key_path = sa_path
            return self._auth

    def _initial_position(self, width: int = MAIN_WIDTH, height: int = INITIAL_HEIGHT) -> tuple[int, int]:
        sw, sh = _screen_size()
        win_cfg = self.app_config.get("window") or {}
        x = win_cfg.get("x")
        y = win_cfg.get("y")
        if x is None or y is None:
            return max(20, sw - width - 28), max(20, 48)
        cx = max(0, min(int(x), max(0, sw - width)))
        cy = max(0, min(int(y), max(0, sh - 60)))
        return cx, cy

    def set_view_mode(self, mode: str) -> None:
        prev = self._view_mode
        self._view_mode = mode
        if prev == "main" and mode in ("settings", "credits") and self._window is not None:
            try:
                self._saved_main_pos = (int(self._window.x), int(self._window.y))
            except Exception:
                self._saved_main_pos = None

    def transition_view(self, mode: str, width: int, height: int, anchor_right: bool = False) -> None:
        self.set_view_mode(mode)
        self.resize_window(width, height, anchor_right)

    def resize_window(self, width: int, height: int, anchor_right: bool = False) -> None:
        if self._window is None or self._closing:
            return
        w = max(240, int(width))
        h = max(72, int(height))
        if (w, h) == self._last_size and not anchor_right:
            return

        sw, sh = _screen_size()
        self._resizing = True
        try:
            cur_x, cur_y = int(self._window.x), int(self._window.y)
            if self._view_mode == "settings":
                base_x, base_y = self._saved_main_pos or (cur_x, cur_y)
                x = base_x + MAIN_WIDTH - w if anchor_right else base_x
                y = base_y
                x = max(12, min(x, max(12, sw - w - 12)))
                y = max(12, min(y, max(12, sh - h - 52)))
            elif self._view_mode == "credits":
                # Keep the credits window anchored where it currently sits (never teleport to stale pos)
                x, y = cur_x, cur_y
                x = max(8, min(x, max(8, sw - w - 8)))
                y = max(8, min(y, max(8, sh - h - 48)))
            else:
                if self._saved_main_pos is not None:
                    x, y = self._saved_main_pos
                    self._saved_main_pos = None
                else:
                    x, y = cur_x, cur_y
                x = max(8, min(x, max(8, sw - w - 8)))
                y = max(8, min(y, max(8, sh - h - 48)))

            applied_atomic = False
            if sys.platform == "win32":
                form = getattr(self._window, "native", None)
                if form is not None:
                    try:
                        def _set_bounds() -> None:
                            form.SetBounds(x, y, w, h)

                        if getattr(form, "InvokeRequired", False):
                            import System  # type: ignore[import-not-found]

                            form.Invoke(System.Action(_set_bounds))
                        else:
                            _set_bounds()
                        applied_atomic = True
                    except Exception:
                        applied_atomic = False

            if not applied_atomic:
                self._window.resize(w, h)
                if x != cur_x or y != cur_y:
                    self._window.move(x, y)
            self._last_size = (w, h)
        except Exception:
            pass
        finally:
            threading.Timer(0.18, self._clear_resizing).start()

    def _clear_resizing(self) -> None:
        self._resizing = False

    def _on_moved(self, x: int, y: int) -> None:
        if self._closing or self._resizing or self.smoke_test:
            return
        if self._view_mode == "credits":
            # User moved the credits view itself; keep main view at this spot when returning
            self._saved_main_pos = (int(x), int(y))
            return
        if self._view_mode != "main":
            return
        if (self.app_config.get("window") or {}).get("locked", False):
            return
        if self._move_timer is not None:
            self._move_timer.cancel()
        self._move_timer = threading.Timer(0.45, self._persist_position, args=(int(x), int(y)))
        self._move_timer.daemon = True
        self._move_timer.start()

    def _persist_position(self, x: int, y: int) -> None:
        if self._closing or self._view_mode != "main":
            return
        with self._lock:
            win_cfg = self.app_config.setdefault("window", {})
            win_cfg["x"] = int(x)
            win_cfg["y"] = int(y)
            save_config(self.app_config)

    def toggle_topmost(self) -> None:
        with self._lock:
            win_cfg = self.app_config.setdefault("window", {})
            new_val = not bool(win_cfg.get("always_on_top", True))
            win_cfg["always_on_top"] = new_val
            if not self.smoke_test:
                save_config(self.app_config)
        for win in (self._window, self._settings_window):
            if win is not None:
                try:
                    win.on_top = new_val
                except Exception:
                    pass
        self._push_state()

    def toggle_compact(self, compact: bool) -> None:
        with self._lock:
            win_cfg = self.app_config.setdefault("window", {})
            win_cfg["compact_mode"] = bool(compact)
            if not self.smoke_test:
                save_config(self.app_config)
        self._push_state()

    def toggle_locked(self, enabled: bool | None = None) -> dict[str, Any]:
        with self._lock:
            win_cfg = self.app_config.setdefault("window", {})
            new_val = (not bool(win_cfg.get("locked", False))) if enabled is None else bool(enabled)
            win_cfg["locked"] = new_val
            if not self.smoke_test:
                save_config(self.app_config)
        self._push_state()
        if self._settings_open and self._settings_window is not None:
            try:
                self._settings_window.evaluate_js(
                    f"window.__syncLocked && window.__syncLocked({json.dumps(new_val)});"
                )
            except Exception:
                pass
        return {"ok": True, "locked": new_val}

    def toggle_taskbar_mode(self, enabled: bool | None = None) -> None:
        with self._lock:
            win_cfg = self.app_config.setdefault("window", {})
            new_val = (not bool(win_cfg.get("taskbar_mode", True))) if enabled is None else bool(enabled)
            win_cfg["taskbar_mode"] = new_val
            if not self.smoke_test:
                save_config(self.app_config)
        self._push_state()

    def toggle_watch_downloads(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            cs = self.app_config.setdefault("csv_sync", {})
            cs["watch_downloads"] = bool(enabled)
            if not self.smoke_test:
                save_config(self.app_config)
        self._sync_csv_watcher()
        self._push_state()
        return {"ok": True, "watch_downloads": bool(enabled)}

    def browse_csv_watch_dir(self) -> str:
        import webview

        target_win = self._settings_window if (self._settings_open and self._settings_window is not None) else self._window
        if target_win is None:
            return ""
        try:
            dialog_type = getattr(webview.FileDialog, "FOLDER", 20)
            with self._lock:
                cur_raw = (self.app_config.get("csv_sync") or {}).get("watch_dir")
            cur_dir = resolve_csv_watch_dir(cur_raw)
            kwargs: dict[str, Any] = {"allow_multiple": False}
            if cur_dir.exists():
                kwargs["directory"] = str(cur_dir)
            result = target_win.create_file_dialog(dialog_type, **kwargs)
            if result and len(result) > 0:
                return str(result[0])
        except Exception:
            pass
        return ""

    def set_csv_watch_dir(self, folder_path: str) -> dict[str, Any]:
        clean = str(folder_path or "").strip()
        with self._lock:
            cs = self.app_config.setdefault("csv_sync", {})
            cs["watch_dir"] = clean
            if not self.smoke_test:
                save_config(self.app_config)
        self._sync_csv_watcher(scan_existing_on_change=True)
        self._push_state()
        resolved = resolve_csv_watch_dir(clean)
        return {
            "ok": True,
            "watch_dir": clean,
            "resolved_dir": str(resolved),
            "exists": resolved.exists() and resolved.is_dir(),
        }

    def set_language(self, lang: str) -> dict[str, Any]:
        clean_lang = "en" if str(lang or "ko").strip().lower() == "en" else "ko"
        with self._lock:
            self.app_config["language"] = clean_lang
            if not str(self.app_config.get("service_account_path") or "").strip():
                self._bq_snapshot, self._mon_snapshot = make_demo_snapshot(self.app_config)
            if not self.smoke_test:
                save_config(self.app_config)
        self._push_state()
        if self._settings_open and self._settings_window is not None:
            try:
                self._settings_window.evaluate_js(
                    f"window.__setLanguage && window.__setLanguage({json.dumps(clean_lang)});"
                )
            except Exception:
                pass
        return {"ok": True, "language": clean_lang}

    def set_opacity(self, value: float) -> None:
        if self._window is not None:
            _set_win32_opacity(self._window, value)

    def open_console(self, page: str = "billing") -> None:
        try:
            with self._lock:
                url = build_console_url(self.app_config, page=page)
            webbrowser.open(url)
        except Exception:
            pass

    def open_update_url(self) -> None:
        try:
            with self._lock:
                raw_url = str((self._update_info or {}).get("url") or GITHUB_RELEASES_URL)
            webbrowser.open(sanitize_release_url(raw_url))
        except Exception:
            pass

    def dismiss_update(self, version: str) -> dict[str, Any]:
        ver = str(version or "").strip().lstrip("vV")
        with self._lock:
            uc = self.app_config.setdefault("update_check", {})
            if ver:
                uc["dismissed_version"] = ver
            if not self.smoke_test:
                save_config(self.app_config)
        self._push_state()
        return {"ok": True, "dismissed_version": ver}

    def toggle_update_check(self, enabled: bool) -> dict[str, Any]:
        en = bool(enabled)
        need_check = False
        with self._lock:
            uc = self.app_config.setdefault("update_check", {})
            uc["enabled"] = en
            if not self.smoke_test:
                save_config(self.app_config)
            need_check = en and self._update_info is None
        self._push_state()
        if self._settings_open and self._settings_window is not None:
            try:
                payload = self.get_state_payload()
                self._settings_window.evaluate_js(
                    f"window.__populateSettings && window.__populateSettings({json.dumps(payload, ensure_ascii=False)});"
                )
            except Exception:
                pass
        if need_check and not self.smoke_test:
            self._trigger_update_check()
        return {"ok": True, "enabled": en}

    def _trigger_update_check(self) -> None:
        if self.smoke_test or self._closing:
            return
        with self._lock:
            uc = self.app_config.get("update_check") or {}
            if not bool(uc.get("enabled", True)) or self._update_in_flight:
                return
            self._update_in_flight = True

        def _worker() -> None:
            info: dict[str, Any] | None = None
            should_notify = False
            notify_ver = ""
            notify_lang = "en"
            try:
                info = fetch_latest_release(__version__)
                if info is not None and not self._closing:
                    with self._lock:
                        self._update_info = info
                        uc = self.app_config.setdefault("update_check", {})
                        ver = str(info.get("version") or "").strip().lstrip("vV")
                        if (
                            bool(uc.get("enabled", True))
                            and bool(info.get("has_update"))
                            and ver
                            and ver != str(uc.get("notified_version") or "").strip().lstrip("vV")
                            and ver != str(uc.get("dismissed_version") or "").strip().lstrip("vV")
                        ):
                            uc["notified_version"] = ver
                            save_config(self.app_config)
                            should_notify = True
                            notify_ver = ver
                            notify_lang = str(self.app_config.get("language") or "en")
            finally:
                with self._lock:
                    self._update_in_flight = False
            if info is not None and not self._closing:
                payload = self.get_state_payload()
                self._push_state()
                if self._settings_open and self._settings_window is not None:
                    try:
                        self._settings_window.evaluate_js(
                            f"window.__populateSettings && window.__populateSettings({json.dumps(payload, ensure_ascii=False)});"
                        )
                    except Exception:
                        pass
                if should_notify and notify_ver and self._tray is not None:
                    self._tray.notify_update(notify_ver, lang=notify_lang)

        threading.Thread(target=_worker, name="UpdateCheckThread", daemon=True).start()

    def open_settings_from_tray(self) -> None:
        self.open_settings_window()

    def open_settings_window(self) -> None:
        if self._closing or self._settings_window is None:
            return
        if not self._settings_loaded_event.is_set():
            self._settings_loaded_event.wait(timeout=2.0)
        if self._closing or self._settings_window is None:
            return

        payload = self.get_state_payload()
        try:
            self._settings_window.evaluate_js(
                f"window.__populateSettings && window.__populateSettings({json.dumps(payload, ensure_ascii=False)});"
            )
        except Exception:
            pass

        wa_l, wa_t, wa_r, wa_b = _work_area()
        is_main_hidden = bool(self._hidden)
        if is_main_hidden:
            sx = wa_l + (wa_r - wa_l - SETTINGS_WIDTH) // 2
            sy = wa_t + (wa_b - wa_t - SETTINGS_HEIGHT) // 2
        else:
            try:
                mx, my = int(self._window.x), int(self._window.y)
                mw, mh = int(self._window.width), int(self._window.height)
            except Exception:
                mx, my, mw, mh = (wa_r - MAIN_WIDTH) // 2, (wa_b - INITIAL_HEIGHT) // 2, MAIN_WIDTH, INITIAL_HEIGHT
            sx = mx + (mw - SETTINGS_WIDTH) // 2
            sy = my + (mh - SETTINGS_HEIGHT) // 2
        sx = max(wa_l + 12, min(sx, wa_r - SETTINGS_WIDTH - 12))
        sy = max(wa_t + 12, min(sy, wa_b - SETTINGS_HEIGHT - 12))

        already_open = self._settings_open
        self._settings_open = True

        if sys.platform == "win32":
            settings_form = getattr(self._settings_window, "native", None)
            main_form = getattr(self._window, "native", None)
            if settings_form is not None:
                try:
                    def _show_owned() -> None:
                        try:
                            if is_main_hidden:
                                settings_form.Owner = None
                                settings_form.TopMost = bool(
                                    (self.app_config.get("window") or {}).get("always_on_top", True)
                                )
                            elif main_form is not None:
                                if settings_form.Owner != main_form:
                                    settings_form.Owner = main_form
                                settings_form.TopMost = bool(main_form.TopMost)
                        except Exception:
                            pass
                        if already_open:
                            settings_form.Activate()
                            return
                        settings_form.Opacity = 0.0
                        settings_form.SetBounds(sx, sy, SETTINGS_WIDTH, SETTINGS_HEIGHT)
                        settings_form.Show()
                        settings_form.Activate()

                    if getattr(settings_form, "InvokeRequired", False):
                        import System  # type: ignore[import-not-found]

                        settings_form.Invoke(System.Action(_show_owned))
                    else:
                        _show_owned()

                    if not already_open:
                        def _fade_in() -> None:
                            time.sleep(0.02)
                            for op in (0.35, 0.72, 1.0):
                                if not self._settings_open or self._closing:
                                    return
                                _set_win32_opacity(self._settings_window, op)
                                if op < 1.0:
                                    time.sleep(0.015)

                        threading.Thread(target=_fade_in, daemon=True).start()
                    return
                except Exception:
                    pass

        try:
            self._settings_window.move(sx, sy)
            self._settings_window.show()
        except Exception:
            pass

    def close_settings_window(self, restore_opacity: bool = True) -> None:
        self._settings_open = False
        if restore_opacity and not self._hidden:
            opacity = float((self.app_config.get("window") or {}).get("opacity", 1.0))
            self.set_opacity(opacity)
        if self._settings_window is None:
            return
        if sys.platform == "win32":
            settings_form = getattr(self._settings_window, "native", None)
            if settings_form is not None:
                try:
                    def _hide() -> None:
                        settings_form.Opacity = 0.0
                        settings_form.Hide()

                    if getattr(settings_form, "InvokeRequired", False):
                        import System  # type: ignore[import-not-found]

                        settings_form.BeginInvoke(System.Action(_hide))
                    else:
                        _hide()
                    return
                except Exception:
                    pass
        try:
            self._settings_window.hide()
        except Exception:
            pass

    def hide_to_tray(self) -> None:
        self.close_settings_window(restore_opacity=True)
        if self._window is not None:
            try:
                self._window.hide()
                self._hidden = True
            except Exception:
                pass

    def show_window(self) -> None:
        if self._window is not None:
            try:
                self._window.show()
                self._window.restore()
                self._hidden = False
                self._push_state()
            except Exception:
                pass

    def toggle_visible(self) -> None:
        if self._hidden:
            self.show_window()
        else:
            self.hide_to_tray()

    def browse_service_account(self) -> str:
        import webview

        target_win = self._settings_window if (self._settings_open and self._settings_window is not None) else self._window
        if target_win is None:
            return ""
        try:
            dialog_type = getattr(webview.FileDialog, "OPEN", 10)
            result = target_win.create_file_dialog(
                dialog_type,
                allow_multiple=False,
                file_types=("JSON Files (*.json)", "All files (*.*)"),
            )
            if result and len(result) > 0:
                return str(result[0])
        except Exception:
            pass
        return ""

    def _merge_draft_config(self, draft_cfg: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            merged = copy.deepcopy(self.app_config)
        for k in (
            "service_account_path",
            "project_id",
            "bq_dataset",
            "bq_table",
            "bq_location",
            "console_authuser",
            "language",
            "currency",
            "bq_refresh_minutes",
            "monitoring_enabled",
            "monitoring_refresh_seconds",
            "usd_to_krw",
        ):
            if k in draft_cfg:
                merged[k] = draft_cfg[k]
        if isinstance(draft_cfg.get("credit"), dict):
            merged.setdefault("credit", {}).update(draft_cfg["credit"])
        if isinstance(draft_cfg.get("window"), dict):
            win = merged.setdefault("window", {})
            for wk in ("opacity", "locked", "taskbar_mode"):
                if wk in draft_cfg["window"]:
                    win[wk] = draft_cfg["window"][wk]
        if isinstance(draft_cfg.get("csv_sync"), dict):
            cs = merged.setdefault("csv_sync", {})
            for ck in ("watch_downloads", "watch_dir", "auto_cleanup"):
                if ck in draft_cfg["csv_sync"]:
                    cs[ck] = draft_cfg["csv_sync"][ck]
        if isinstance(draft_cfg.get("update_check"), dict):
            uc = merged.setdefault("update_check", {})
            if "enabled" in draft_cfg["update_check"]:
                uc["enabled"] = bool(draft_cfg["update_check"]["enabled"])
        return validate_and_clamp_config(merged)

    def test_gcp_connection(self, draft_cfg: dict[str, Any]) -> dict[str, Any]:
        cfg = self._merge_draft_config(draft_cfg)
        is_en = str(cfg.get("language") or "ko").strip().lower() == "en"
        result = test_connection(cfg)
        lines = [f"{'OK' if s.ok else 'ERR'}  {s.name}: {s.message}" for s in result.steps]
        return {"all_ok": result.all_ok, "summary": "\n".join(lines) if lines else ("No result" if is_en else "결과 없음")}

    def save_settings(self, draft_cfg: dict[str, Any]) -> dict[str, Any]:
        # Hide Settings immediately once Python has received draft_cfg (zero close delay, zero race).
        if self._settings_open:
            self.close_settings_window(restore_opacity=False)
        clean = self._merge_draft_config(draft_cfg)
        with self._lock:
            self.app_config = clean
            self._auth = None
            self._auth_key_path = ""
            self._last_bq_error = ""
            self._last_mon_error = ""
            if not self.app_config.get("service_account_path"):
                self._bq_snapshot, self._mon_snapshot = make_demo_snapshot(self.app_config)
            else:
                self._bq_snapshot.is_demo = False
                self._mon_snapshot.is_demo = False
            opacity = float((self.app_config.get("window") or {}).get("opacity", 1.0))

        self.set_opacity(opacity)

        def _finish_save() -> None:
            with self._lock:
                prev_raw = str((self.app_config.get("csv_sync") or {}).get("watch_dir") or "").strip()
            if not self.smoke_test:
                saved = save_config(clean)
                with self._lock:
                    self.app_config = saved
            new_raw = str((clean.get("csv_sync") or {}).get("watch_dir") or "").strip()
            self._sync_csv_watcher(scan_existing_on_change=bool(new_raw and new_raw != prev_raw))
            if str(clean.get("service_account_path") or "").strip() and not self.smoke_test:
                self.refresh_all()
            else:
                self._push_state()

        if self.smoke_test:
            _finish_save()
        else:
            threading.Thread(target=_finish_save, daemon=True).start()
        return {"ok": True}

    def _sync_csv_watcher(self, scan_existing_on_change: bool = False) -> None:
        if self.smoke_test or self._closing:
            return
        with self._lock:
            cs = self.app_config.get("csv_sync") or {}
            enabled = bool(cs.get("watch_downloads", True))
            auto_cleanup = bool(cs.get("auto_cleanup", True))
            last_hash = str(cs.get("last_csv_hash") or "")
            raw_watch_dir = str(cs.get("watch_dir") or "").strip()
            target_dir = resolve_csv_watch_dir(raw_watch_dir)
        if enabled:
            dir_changed = self._csv_watcher is not None and self._csv_watcher.watch_dir != target_dir
            if dir_changed:
                old_w = self._csv_watcher
                self._csv_watcher = None
                old_w.stop()
            if self._csv_watcher is None:
                skip_existing = not (scan_existing_on_change and bool(raw_watch_dir))
                self._csv_watcher = DownloadsCsvWatcher(
                    on_imported=self._on_watcher_csv_imported,
                    watch_dir=target_dir,
                    auto_cleanup=auto_cleanup,
                    initial_hash=last_hash,
                    skip_existing=skip_existing,
                    on_dir_status=lambda _exists: self._push_state(),
                )
            else:
                self._csv_watcher.set_auto_cleanup(auto_cleanup)
                self._csv_watcher.set_last_hash(last_hash)
            if not self._csv_watcher.active:
                self._csv_watcher.start()
        elif self._csv_watcher is not None:
            w = self._csv_watcher
            self._csv_watcher = None
            w.stop()

    def _on_watcher_csv_imported(self, parsed: list[dict[str, Any]], path: Path, digest: str) -> bool:
        is_en = str(self.app_config.get("language") or "ko").strip().lower() == "en"
        res = self._apply_imported_credits(parsed, source_label="Auto-synced" if is_en else "자동 반영", csv_hash=digest)
        return bool((res or {}).get("ok"))

    def _apply_imported_credits(
        self,
        parsed: list[dict[str, Any]],
        source_label: str = "CSV",
        csv_hash: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            is_en = str(self.app_config.get("language") or "ko").strip().lower() == "en"
            merged = copy.deepcopy(self.app_config)
            merged["credits"] = parsed
            detected_cur = ""
            for entry in parsed:
                c_cur = normalize_currency_code(entry.get("currency"), allow_auto=False)
                if c_cur:
                    detected_cur = c_cur
                    break
            if detected_cur:
                merged["detected_currency"] = detected_cur
                merged["currency_symbol"] = currency_symbol_for(detected_cur)
            _sync_primary_credit_from_list(merged)
            cs = merged.setdefault("csv_sync", {})
            if csv_hash:
                cs["last_csv_hash"] = csv_hash
            cs["last_synced_at"] = datetime.now(KST).replace(microsecond=0).isoformat()
            self.app_config = save_config(merged)
            demo_bq, _ = make_demo_snapshot(self.app_config)
            demo_bq.is_demo = not bool(str(self.app_config.get("service_account_path") or "").strip())
            demo_bq.has_data = False
            self._bq_snapshot = demo_bq
            active_cnt = sum(1 for c in parsed if c.get("status") == "active")
            msg = (
                f"{source_label} ({len(parsed)} total · {active_cnt} active)"
                if is_en
                else f"{source_label} 완료 (전체 {len(parsed)}건 · 사용 가능 {active_cnt}건)"
            )
            self._csv_sync_notice = msg
        if self._csv_watcher is not None and csv_hash:
            self._csv_watcher.set_last_hash(csv_hash)
        self._push_state()
        if str(self.app_config.get("service_account_path") or "").strip() and not self.smoke_test:
            self._trigger_bq_refresh()
        return {"ok": True, "count": len(parsed), "active_count": active_cnt, "message": msg}

    def toggle_startup(self, enabled: bool) -> dict[str, Any]:
        lang = str(self.app_config.get("language") or "ko")
        ok, msg = set_startup_enabled(enabled, lang=lang)
        return {"ok": ok, "message": msg, "enabled": is_startup_enabled()}

    def import_credits_csv(self) -> dict[str, Any]:
        import webview

        is_en = str(self.app_config.get("language") or "ko").strip().lower() == "en"
        if self._window is None:
            return {"ok": False, "message": "Window is not ready." if is_en else "창이 준비되지 않았습니다."}
        try:
            dialog_type = getattr(webview.FileDialog, "OPEN", 10)
            result = self._window.create_file_dialog(
                dialog_type,
                allow_multiple=False,
                file_types=("CSV Files (*.csv)", "All files (*.*)"),
            )
            if not result:
                return {"ok": False, "cancelled": True, "message": ""}
            csv_path = Path(str(result[0]))
            digest = file_sha256(csv_path)
            raw_bytes = csv_path.read_bytes()
            parsed = parse_gcp_credits_csv(decode_csv_bytes(raw_bytes))
        except Exception as exc:
            return {"ok": False, "message": str(exc)}
        return self._apply_imported_credits(parsed, source_label="CSV imported" if is_en else "CSV 반영", csv_hash=digest)

    def import_credits_text(self, raw_text: str, source: str = "클립보드") -> dict[str, Any]:
        is_en = str(self.app_config.get("language") or "ko").strip().lower() == "en"
        try:
            parsed = parse_gcp_credits_table_text(raw_text)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}
        label = f"{source} imported" if is_en else f"{source} 반영"
        return self._apply_imported_credits(parsed, source_label=label)

    def delete_credit(self, credit_id: str) -> dict[str, Any]:
        is_en = str(self.app_config.get("language") or "ko").strip().lower() == "en"
        cid = str(credit_id or "").strip()
        if not cid:
            return {"ok": False, "message": "Item not found." if is_en else "처리할 항목을 찾지 못했습니다."}
        with self._lock:
            merged = copy.deepcopy(self.app_config)
            credits_list = list(merged.get("credits") or [])
            target_idx = next(
                (i for i, c in enumerate(credits_list) if str(c.get("id") or "") == cid),
                -1,
            )
            if target_idx < 0:
                return {"ok": False, "message": "Item not found." if is_en else "처리할 항목을 찾지 못했습니다."}

            prev_item = copy.deepcopy(credits_list[target_idx])
            if str(prev_item.get("status") or "") == "active":
                # Move active credit to "지난 크레딧" while preserving balance for restore
                archived = copy.deepcopy(prev_item)
                archived["archived_remaining"] = round(float(prev_item.get("remaining_amount") or 0.0), 2)
                archived["status"] = "used"
                archived["remaining_amount"] = 0.0
                credits_list[target_idx] = archived
                action = "archived"
                msg = "Removed" if is_en else "삭제됨"
            else:
                # Permanently remove an item that is already in "지난 크레딧"
                credits_list.pop(target_idx)
                action = "deleted"
                msg = "Deleted permanently" if is_en else "영구 삭제됨"

            merged["credits"] = credits_list
            _sync_primary_credit_from_list(merged)
            self.app_config = save_config(merged)
            demo_bq, _ = make_demo_snapshot(self.app_config)
            demo_bq.is_demo = not bool(str(self.app_config.get("service_account_path") or "").strip())
            demo_bq.has_data = False
            self._bq_snapshot = demo_bq
        self._push_state()
        return {"ok": True, "action": action, "message": msg}

    def restore_credit(self, credit_id: str) -> dict[str, Any]:
        is_en = str(self.app_config.get("language") or "ko").strip().lower() == "en"
        cid = str(credit_id or "").strip()
        if not cid:
            return {"ok": False, "message": "Item not found." if is_en else "복원할 항목을 찾지 못했습니다."}
        with self._lock:
            merged = copy.deepcopy(self.app_config)
            credits_list = list(merged.get("credits") or [])
            target_idx = next(
                (i for i, c in enumerate(credits_list) if str(c.get("id") or "") == cid),
                -1,
            )
            if target_idx < 0:
                return {"ok": False, "message": "Item not found." if is_en else "복원할 항목을 찾지 못했습니다."}

            item = copy.deepcopy(credits_list[target_idx])
            orig = max(0.0, float(item.get("original_amount") or 0.0))
            arch_rem = item.get("archived_remaining")
            cur_rem = float(item.get("remaining_amount") or 0.0)
            if arch_rem not in (None, ""):
                restored_rem = max(0.0, float(arch_rem))
            elif cur_rem > 0:
                restored_rem = cur_rem
            else:
                restored_rem = orig
            item["status"] = "active"
            item["remaining_amount"] = round(restored_rem, 2)
            item.pop("archived_remaining", None)
            credits_list[target_idx] = item

            merged["credits"] = credits_list
            _sync_primary_credit_from_list(merged)
            self.app_config = save_config(merged)
            demo_bq, _ = make_demo_snapshot(self.app_config)
            demo_bq.is_demo = not bool(str(self.app_config.get("service_account_path") or "").strip())
            demo_bq.has_data = False
            self._bq_snapshot = demo_bq
        self._push_state()
        return {"ok": True, "message": "Restored to active" if is_en else "사용 가능으로 복원됨"}

    def refresh_all(self) -> None:
        if self._closing or self.smoke_test:
            return
        with self._lock:
            sa_path = str(self.app_config.get("service_account_path") or "").strip()
            mon_on = bool(self.app_config.get("monitoring_enabled", True))
        if not sa_path:
            with self._lock:
                self._bq_snapshot, self._mon_snapshot = make_demo_snapshot(self.app_config)
            self._push_state()
            return
        self._trigger_bq_refresh()
        if mon_on:
            self._trigger_mon_refresh()

    def _trigger_bq_refresh(self) -> None:
        with self._lock:
            if self._bq_in_flight or self._closing:
                return
            self._bq_in_flight = True
            cfg_copy = copy.deepcopy(self.app_config)
        self._push_state()

        def _worker() -> None:
            discovered: tuple[str, str] | None = None
            snap: BillingSnapshot | None = None
            err = ""
            try:
                auth = self._get_auth()
                if not str(cfg_copy.get("bq_table") or "").strip():
                    discovered = discover_billing_table(auth, cfg_copy)
                    if discovered is None:
                        demo_bq, _ = make_demo_snapshot(cfg_copy)
                        demo_bq.is_demo = False
                        demo_bq.has_data = False
                        snap = demo_bq
                    else:
                        t_name, loc = discovered
                        cfg_copy["bq_table"] = t_name
                        if loc and not str(cfg_copy.get("bq_location") or "").strip():
                            cfg_copy["bq_location"] = loc
                        snap = fetch_billing_summary(auth, cfg_copy)
                else:
                    snap = fetch_billing_summary(auth, cfg_copy)
            except Exception as exc:
                err = str(exc)

            with self._lock:
                self._bq_in_flight = False
                cfg_changed = False
                if discovered is not None:
                    t_name, loc = discovered
                    self.app_config["bq_table"] = t_name
                    if loc and not str(self.app_config.get("bq_location") or "").strip():
                        self.app_config["bq_location"] = loc
                    cfg_changed = True
                if snap is not None:
                    if snap.has_data:
                        bq_cur = normalize_currency_code(snap.currency, allow_auto=False)
                        if bq_cur and self.app_config.get("detected_currency") != bq_cur:
                            self.app_config["detected_currency"] = bq_cur
                            self.app_config["currency_symbol"] = currency_symbol_for(bq_cur)
                            cfg_changed = True
                    self._bq_snapshot = snap
                    self._last_bq_error = ""
                else:
                    self._last_bq_error = err
                if cfg_changed and not self.smoke_test:
                    save_config(self.app_config)
            self._push_state()

        threading.Thread(target=_worker, daemon=True).start()

    def _trigger_mon_refresh(self) -> None:
        with self._lock:
            if self._mon_in_flight or self._closing or not self.app_config.get("monitoring_enabled", True):
                return
            self._mon_in_flight = True
            cfg_copy = copy.deepcopy(self.app_config)
        self._push_state()

        def _worker() -> None:
            snap: VertexTokenSnapshot | None = None
            err = ""
            try:
                auth = self._get_auth()
                snap = fetch_vertex_tokens(auth, cfg_copy)
            except Exception as exc:
                err = str(exc)

            with self._lock:
                self._mon_in_flight = False
                if snap is not None:
                    self._mon_snapshot = snap
                    self._last_mon_error = ""
                else:
                    self._last_mon_error = err
            self._push_state()

        threading.Thread(target=_worker, daemon=True).start()

    def _scheduler_loop(self) -> None:
        # Initial immediate fetch
        with self._lock:
            sa_path = str(self.app_config.get("service_account_path") or "").strip()
            bq_sec = max(5, int(self.app_config.get("bq_refresh_minutes", 15))) * 60
            mon_sec = max(60, int(self.app_config.get("monitoring_refresh_seconds", 180)))
        now = time.monotonic()
        if sa_path:
            self._bq_snapshot.is_demo = False
            self._mon_snapshot.is_demo = False
            self.refresh_all()
        self._next_bq_at = now + bq_sec
        self._next_mon_at = now + mon_sec
        self._next_update_at = now + 4.0

        while not self._stop_event.wait(timeout=1.0):
            if self._closing:
                break
            now = time.monotonic()
            with self._lock:
                sa_path = str(self.app_config.get("service_account_path") or "").strip()
                bq_sec = max(5, int(self.app_config.get("bq_refresh_minutes", 15))) * 60
                mon_sec = max(60, int(self.app_config.get("monitoring_refresh_seconds", 180)))
                mon_on = bool(self.app_config.get("monitoring_enabled", True))
                update_on = bool((self.app_config.get("update_check") or {}).get("enabled", True))
            if update_on and now >= self._next_update_at:
                self._next_update_at = now + UPDATE_CHECK_INTERVAL_SECONDS
                self._trigger_update_check()
            if not sa_path:
                continue
            if now >= self._next_bq_at:
                self._next_bq_at = now + bq_sec
                self._trigger_bq_refresh()
            if mon_on and now >= self._next_mon_at:
                self._next_mon_at = now + mon_sec
                self._trigger_mon_refresh()

    def quit_app(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._settings_open = False
        self._stop_event.set()
        if self._move_timer is not None:
            self._move_timer.cancel()
        if self._tray:
            self._tray.stop()
        if self._taskbar:
            tb = self._taskbar
            self._taskbar = None
            tb.stop()
        if self._csv_watcher:
            cw = self._csv_watcher
            self._csv_watcher = None
            cw.stop()
        for win in (self._settings_window, self._window):
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass

    def _on_shown(self) -> None:
        opacity = float((self.app_config.get("window") or {}).get("opacity", 1.0))
        _apply_win32_style(self._window, opacity=opacity)
        if not self.smoke_test and TRAY_AVAILABLE and self._tray is None:
            self._tray = TrayController(
                ui_dispatch=lambda fn: threading.Thread(target=fn, daemon=True).start(),
                on_toggle_visible=self.toggle_visible,
                on_refresh=self.refresh_all,
                on_toggle_topmost=self.toggle_topmost,
                on_open_settings=self.open_settings_from_tray,
                on_open_console=self.open_console,
                on_quit=self.quit_app,
                on_open_update=self.open_update_url,
                on_open_credits_console=lambda: self.open_console("credits"),
                on_open_quotas=lambda: self.open_console("quotas"),
            )
            is_demo = not bool(str(self.app_config.get("service_account_path") or "").strip())
            self._tray.start(
                remaining_pct=self._bq_snapshot.remaining_pct,
                is_demo=is_demo,
                lang=str(self.app_config.get("language") or "ko"),
            )
            self._update_tray()
        self._sync_taskbar_band()
        self._sync_csv_watcher()

    def _on_loaded(self) -> None:
        self._loaded_event.set()
        opacity = float((self.app_config.get("window") or {}).get("opacity", 1.0))
        _apply_win32_style(self._window, opacity=opacity)
        self._push_state()

    def _on_settings_loaded(self) -> None:
        self._settings_loaded_event.set()
        if sys.platform == "win32" and self._settings_window is not None:
            settings_form = getattr(self._settings_window, "native", None)
            main_form = getattr(self._window, "native", None) if self._window is not None else None
            if settings_form is not None:
                try:
                    def _init_owned() -> None:
                        if main_form is not None:
                            try:
                                settings_form.Owner = main_form
                            except Exception:
                                pass
                        settings_form.SetBounds(0, 0, SETTINGS_WIDTH, SETTINGS_HEIGHT)
                        settings_form.Opacity = 0.0

                    if getattr(settings_form, "InvokeRequired", False):
                        import System  # type: ignore[import-not-found]

                        settings_form.Invoke(System.Action(_init_owned))
                    else:
                        _init_owned()
                except Exception:
                    pass
        _apply_win32_style(self._settings_window, opacity=0.0)

    def _on_closed(self) -> None:
        self._closing = True
        self._settings_open = False
        self._stop_event.set()
        if self._move_timer is not None:
            self._move_timer.cancel()
        if self._tray:
            self._tray.stop()
        if self._taskbar:
            tb = self._taskbar
            self._taskbar = None
            tb.stop()
        if self._csv_watcher:
            cw = self._csv_watcher
            self._csv_watcher = None
            cw.stop()
        if self._settings_window is not None:
            try:
                self._settings_window.destroy()
            except Exception:
                pass

    def _run_smoke_driver(self) -> None:
        if not self._loaded_event.wait(timeout=12.0):
            print("SMOKE_ERROR: Main WebView2 page did not load within 12s", file=sys.stderr)
            self._smoke_exit_code = 1
            self.quit_app()
            return
        if not self._settings_loaded_event.wait(timeout=12.0):
            print("SMOKE_ERROR: Settings WebView2 page did not load within 12s", file=sys.stderr)
            self._smoke_exit_code = 1
            self.quit_app()
            return
        time.sleep(0.3)
        try:
            has_fonts = (BUNDLE_DIR / "ui" / "fonts" / "InterVariable.woff2").exists()
            req_js = json.dumps(has_fonts)
            res_main = self._window.evaluate_js(f"window.__smokeCheck && window.__smokeCheck({req_js});")
            res_settings = self._settings_window.evaluate_js(
                f"window.__smokeCheckSettings && window.__smokeCheckSettings({req_js});"
            )
            if res_main == "OK" and res_settings == "OK":
                print("SMOKE_RESULT: OK")
            else:
                print(f"SMOKE_RESULT: main={res_main},settings={res_settings}")
                self._smoke_exit_code = 1
        except Exception as exc:
            print(f"SMOKE_ERROR: {exc}", file=sys.stderr)
            self._smoke_exit_code = 1
        time.sleep(0.15)
        self.quit_app()

    def run(self) -> int:
        import webview

        if not UI_INDEX_PATH.exists():
            raise FileNotFoundError(f"UI 파일을 찾을 수 없습니다: {UI_INDEX_PATH}")

        win_cfg = self.app_config.get("window") or {}
        compact = bool(win_cfg.get("compact_mode", False))
        init_h = COMPACT_HEIGHT if compact else INITIAL_HEIGHT
        x, y = self._initial_position(MAIN_WIDTH, init_h)

        is_en = str(self.app_config.get("language") or "ko").strip().lower() == "en"
        self._window = webview.create_window(
            title="GCP Credit Monitor" if is_en else "GCP 크레딧 모니터",
            url=str(UI_INDEX_PATH),
            js_api=self._api,
            width=MAIN_WIDTH,
            height=init_h,
            x=x,
            y=y,
            min_size=(240, 72),
            resizable=False,
            frameless=True,
            easy_drag=False,
            shadow=False,
            transparent=False,
            on_top=bool(win_cfg.get("always_on_top", True)),
            background_color="#000000",
            text_select=False,
        )
        self._window.events.shown += self._on_shown
        self._window.events.loaded += self._on_loaded
        self._window.events.moved += self._on_moved
        self._window.events.closed += self._on_closed

        self._settings_window = webview.create_window(
            title="GCP Credit Monitor Settings" if is_en else "GCP 크레딧 설정",
            url=str(UI_INDEX_PATH),
            js_api=self._settings_api,
            width=SETTINGS_WIDTH,
            height=SETTINGS_HEIGHT,
            min_size=(SETTINGS_WIDTH, SETTINGS_HEIGHT),
            resizable=False,
            frameless=True,
            easy_drag=False,
            shadow=False,
            transparent=False,
            hidden=True,
            on_top=bool(win_cfg.get("always_on_top", True)),
            background_color="#000000",
            text_select=False,
        )
        self._settings_window.events.loaded += self._on_settings_loaded

        def _after_start() -> None:
            if self.smoke_test:
                self._run_smoke_driver()
            else:
                threading.Thread(target=self._scheduler_loop, daemon=True).start()

        if self.smoke_test:
            smoke_storage = Path(tempfile.mkdtemp(prefix="gcp_smoke_webview_"))
            storage_dir = smoke_storage
        else:
            smoke_storage = None
            WEBVIEW_STORAGE_PATH.mkdir(parents=True, exist_ok=True)
            # Clear Chromium HTTP disk cache so local ui/index.html & tokens.css edits always load fresh.
            shutil.rmtree(WEBVIEW_STORAGE_PATH / "EBWebView" / "Default" / "Cache", ignore_errors=True)
            storage_dir = WEBVIEW_STORAGE_PATH
        try:
            webview.start(
                func=_after_start,
                gui="edgechromium",
                http_server=True,
                storage_path=str(storage_dir),
                private_mode=False,
                debug=False,
                icon=str(APP_ICO_PATH) if APP_ICO_PATH.exists() else None,
            )
        finally:
            if smoke_storage is not None:
                shutil.rmtree(smoke_storage, ignore_errors=True)
        return self._smoke_exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GCP Credit Monitor — Windows Desktop Widget (WebView2)")
    parser.add_argument("--version", action="version", version=f"gcp-credit-monitor {__version__}")
    parser.add_argument("--smoke-test", action="store_true", help="Load UI, verify JS checks, and exit.")
    parser.add_argument("--allow-multiple", action="store_true", help="Bypass single-instance mutex.")
    args = parser.parse_args(argv)

    mutex = None
    if not args.smoke_test and not args.allow_multiple:
        mutex = acquire_single_instance_mutex()
        if not mutex.acquired:
            if sys.platform == "win32":
                try:
                    lang = str(load_config(create_if_missing=False).get("language") or "en").lower()
                    is_en = lang == "en"
                    msg = "GCP Credit Monitor is already running." if is_en else "이미 위젯이 실행 중입니다."
                    title = "GCP Credit Monitor" if is_en else "GCP 크레딧 모니터"
                    ctypes.windll.user32.MessageBoxW(0, msg, title, 0x40)
                except Exception:
                    pass
            return 0

    try:
        app = GcpCreditWebViewApp(smoke_test=args.smoke_test)
        return app.run()
    finally:
        if mutex:
            mutex.release()


if __name__ == "__main__":
    sys.exit(main())

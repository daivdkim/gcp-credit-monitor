"""Configuration loading, validation, and atomic persistence."""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any


def resolve_app_dirs(
    frozen: bool | None = None,
    executable: str | Path | None = None,
    meipass: str | Path | None = None,
    localappdata: str | None = None,
) -> tuple[Path, Path]:
    """Return (bundle_dir, data_dir) supporting both source and PyInstaller frozen runs."""
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
    if not is_frozen:
        root = Path(__file__).resolve().parent
        return root, root

    exe_dir = Path(executable or sys.executable).resolve().parent
    bundle_dir = Path(meipass) if meipass is not None else Path(getattr(sys, "_MEIPASS", exe_dir))
    if (exe_dir / "config.json").exists():
        return bundle_dir, exe_dir
    base_local = Path(localappdata or os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return bundle_dir, base_local / "GCPCreditMonitor"


BUNDLE_DIR, DATA_DIR = resolve_app_dirs()
APP_DIR = DATA_DIR
CONFIG_PATH = DATA_DIR / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "service_account_path": "",
    "project_id": "",
    "bq_dataset": "",
    "bq_table": "",
    "bq_location": "",
    "console_authuser": "",
    "language": "ko",
    "bq_refresh_minutes": 15,
    "monitoring_enabled": True,
    "monitoring_refresh_seconds": 180,
    "currency_symbol": "₩",
    "usd_to_krw": 1450.0,
    "credit": {
        "name": "Google Developer Program Monthly",
        "original_amount": 13436.0,
        "baseline_remaining": 10947.09,
        "baseline_since": "2026-12-23T00:00:00+09:00",
        "expires_at": "2027-12-18",
        "monthly_budget_limit": 1000.0,
    },
    "credits": [
        {
            "id": "demo-monthly-2026-12",
            "name": "Google Developer Program Monthly",
            "status": "active",
            "remaining_amount": 10947.09,
            "original_amount": 13436.0,
            "start_date": "2026-12-18",
            "expires_at": "2027-12-18",
            "note": "월간 프로 혜택",
        }
    ],
    "vertex_pricing_usd_per_1m": {
        "gemini-4-neon": {"input": 2.0, "output": 12.0, "cache_read": 0.2},
        "gemini-4-carbon": {"input": 3.5, "output": 18.0, "cache_read": 0.35},
        "gemini-4-hydrogen": {"input": 0.3, "output": 1.5, "cache_read": 0.03},
        "gemini-3.8-flash": {"input": 0.75, "output": 3.75, "cache_read": 0.075},
        "gemini-2.5-pro": {"input": 1.25, "output": 10.0, "cache_read": 0.125},
        "gemini-2.5-flash": {"input": 0.3, "output": 2.5, "cache_read": 0.03},
        "default": {"input": 1.5, "output": 10.0, "cache_read": 0.15},
    },
    "window": {
        "x": None,
        "y": None,
        "always_on_top": True,
        "opacity": 1.0,
        "compact_mode": False,
        "locked": False,
        "taskbar_mode": True,
    },
    "csv_sync": {
        "watch_downloads": True,
        "auto_cleanup": True,
        "last_csv_hash": "",
        "last_synced_at": "",
    },
}

MIN_BQ_REFRESH_MINUTES = 5
MAX_BQ_REFRESH_MINUTES = 1440
MIN_MONITORING_REFRESH_SECONDS = 60
MAX_MONITORING_REFRESH_SECONDS = 3600


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _as_float(value: Any, default: float, min_val: float | None = None, max_val: float | None = None) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        num = default
    if min_val is not None:
        num = max(min_val, num)
    if max_val is not None:
        num = min(max_val, num)
    return num


def _as_int(value: Any, default: int, min_val: int | None = None, max_val: int | None = None) -> int:
    try:
        num = int(float(value))
    except (TypeError, ValueError):
        num = default
    if min_val is not None:
        num = max(min_val, num)
    if max_val is not None:
        num = min(max_val, num)
    return num


def validate_and_clamp_config(raw: dict[str, Any]) -> dict[str, Any]:
    """Merge with defaults and enforce safe bounds (especially free-tier intervals)."""
    cfg = _deep_merge(DEFAULT_CONFIG, raw if isinstance(raw, dict) else {})

    cfg["service_account_path"] = str(cfg.get("service_account_path") or "").strip()
    cfg["project_id"] = str(cfg.get("project_id") or "").strip()
    cfg["bq_dataset"] = str(cfg.get("bq_dataset") or "").strip()
    cfg["bq_table"] = str(cfg.get("bq_table") or "").strip().strip("`")
    cfg["bq_location"] = str(cfg.get("bq_location") or "").strip()
    cfg["console_authuser"] = str(cfg.get("console_authuser") or "").strip()
    lang = str(cfg.get("language") or "ko").strip().lower()
    cfg["language"] = lang if lang in ("ko", "en") else "ko"
    cfg["currency_symbol"] = str(cfg.get("currency_symbol") or "₩").strip() or "₩"

    cfg["bq_refresh_minutes"] = _as_int(
        cfg.get("bq_refresh_minutes"),
        DEFAULT_CONFIG["bq_refresh_minutes"],
        MIN_BQ_REFRESH_MINUTES,
        MAX_BQ_REFRESH_MINUTES,
    )
    cfg["monitoring_enabled"] = bool(cfg.get("monitoring_enabled", True))
    cfg["monitoring_refresh_seconds"] = _as_int(
        cfg.get("monitoring_refresh_seconds"),
        DEFAULT_CONFIG["monitoring_refresh_seconds"],
        MIN_MONITORING_REFRESH_SECONDS,
        MAX_MONITORING_REFRESH_SECONDS,
    )
    cfg["usd_to_krw"] = _as_float(cfg.get("usd_to_krw"), DEFAULT_CONFIG["usd_to_krw"], 1.0, 100000.0)

    credit = cfg.setdefault("credit", {})
    default_credit = DEFAULT_CONFIG["credit"]
    credit["name"] = str(credit.get("name") or default_credit["name"]).strip()
    credit["original_amount"] = _as_float(credit.get("original_amount"), default_credit["original_amount"], 0.0)
    credit["baseline_remaining"] = _as_float(
        credit.get("baseline_remaining"), default_credit["baseline_remaining"], 0.0
    )
    credit["baseline_since"] = str(credit.get("baseline_since") or default_credit["baseline_since"]).strip()
    credit["expires_at"] = str(credit.get("expires_at") or "").strip()
    credit["monthly_budget_limit"] = _as_float(
        credit.get("monthly_budget_limit"), default_credit["monthly_budget_limit"], 0.0
    )

    raw_has_credits = isinstance(raw, dict) and "credits" in raw
    raw_credits = cfg.get("credits") if raw_has_credits else None
    clean_credits: list[dict[str, Any]] = []
    if isinstance(raw_credits, list):
        for idx, item in enumerate(raw_credits):
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "active").strip().lower()
            if status not in ("active", "used", "expired"):
                status = "active"
            orig = _as_float(item.get("original_amount"), 0.0, 0.0)
            rem = _as_float(item.get("remaining_amount"), 0.0 if status == "used" else orig, 0.0)
            cid = str(item.get("id") or f"credit-{idx + 1}").strip() or f"credit-{idx + 1}"
            cname = str(item.get("name") or "GCP 크레딧").strip() or "GCP 크레딧"
            entry: dict[str, Any] = {
                "id": cid,
                "name": cname,
                "status": status,
                "remaining_amount": rem,
                "original_amount": orig,
                "start_date": str(item.get("start_date") or "").strip(),
                "expires_at": str(item.get("expires_at") or "").strip(),
                "note": str(item.get("note") or "").strip(),
            }
            if item.get("archived_remaining") not in (None, ""):
                entry["archived_remaining"] = _as_float(item.get("archived_remaining"), 0.0, 0.0)
            clean_credits.append(entry)
    else:
        clean_credits = [
            {
                "id": "primary-credit",
                "name": credit["name"],
                "status": "active" if credit["baseline_remaining"] > 0 else "used",
                "remaining_amount": credit["baseline_remaining"],
                "original_amount": credit["original_amount"],
                "start_date": "",
                "expires_at": credit["expires_at"],
                "note": "월간 프로 혜택",
            }
        ]
    cfg["credits"] = clean_credits

    pricing = cfg.get("vertex_pricing_usd_per_1m")
    if not isinstance(pricing, dict) or not pricing:
        pricing = copy.deepcopy(DEFAULT_CONFIG["vertex_pricing_usd_per_1m"])
    clean_pricing: dict[str, dict[str, float]] = {}
    for model_key, rates in pricing.items():
        if not isinstance(rates, dict):
            continue
        k = str(model_key).strip().lower()
        if not k:
            continue
        clean_pricing[k] = {
            "input": _as_float(rates.get("input"), 1.5, 0.0),
            "output": _as_float(rates.get("output"), 10.0, 0.0),
            "cache_read": _as_float(rates.get("cache_read"), 0.15, 0.0),
        }
    if "default" not in clean_pricing:
        clean_pricing["default"] = copy.deepcopy(DEFAULT_CONFIG["vertex_pricing_usd_per_1m"]["default"])
    cfg["vertex_pricing_usd_per_1m"] = clean_pricing

    win = cfg.setdefault("window", {})
    for coord in ("x", "y"):
        val = win.get(coord)
        if val is None or val == "":
            win[coord] = None
        else:
            try:
                win[coord] = int(float(val))
            except (TypeError, ValueError):
                win[coord] = None
    win["always_on_top"] = bool(win.get("always_on_top", True))
    win["opacity"] = _as_float(win.get("opacity"), DEFAULT_CONFIG["window"]["opacity"], 0.35, 1.0)
    win["compact_mode"] = bool(win.get("compact_mode", False))
    win["locked"] = bool(win.get("locked", False))
    win["taskbar_mode"] = bool(win.get("taskbar_mode", True))

    csv_sync = cfg.setdefault("csv_sync", {})
    csv_sync["watch_downloads"] = bool(csv_sync.get("watch_downloads", True))
    csv_sync["auto_cleanup"] = bool(csv_sync.get("auto_cleanup", True))
    csv_sync["last_csv_hash"] = str(csv_sync.get("last_csv_hash") or "").strip()
    csv_sync["last_synced_at"] = str(csv_sync.get("last_synced_at") or "").strip()

    return cfg


def save_config(cfg: dict[str, Any], path: Path = CONFIG_PATH) -> dict[str, Any]:
    """Atomically write validated config JSON to disk."""
    clean = validate_and_clamp_config(cfg)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(clean, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".config_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            tmp_file.write(payload)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return clean


def load_config(path: Path = CONFIG_PATH, create_if_missing: bool = True) -> dict[str, Any]:
    """Load config JSON, creating a default file on first run if requested."""
    path = Path(path)
    if not path.exists():
        cfg = validate_and_clamp_config(DEFAULT_CONFIG)
        if create_if_missing:
            save_config(cfg, path)
        return cfg

    try:
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        return validate_and_clamp_config(DEFAULT_CONFIG)
    return validate_and_clamp_config(raw)

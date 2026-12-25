"""Lightweight pure-Python GCP REST client (OAuth2 JWT, BigQuery Billing, Cloud Monitoring)."""

from __future__ import annotations

import calendar
import csv
import io
import json
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import jwt

from config import detect_currency_from_text, normalize_currency_code

KST = timezone(timedelta(hours=9))
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPES = (
    "https://www.googleapis.com/auth/bigquery.readonly "
    "https://www.googleapis.com/auth/monitoring.read"
)
BQ_TABLE_RE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_]+\.[A-Za-z0-9_$-]+$")
MAX_BYTES_BILLED = "104857600"  # 100 MB safety cap per BigQuery query
MAX_MONITORING_PAGES = 10
IAM_ROLES_HINT = "BigQuery 데이터 뷰어, BigQuery 작업 사용자, 모니터링 뷰어"


class GcpClientError(RuntimeError):
    """User-friendly error raised when GCP auth or REST calls fail."""


@dataclass
class BillingSnapshot:
    currency: str = "KRW"
    credit_used_since_baseline: float = 0.0
    remaining_amount: float = 0.0
    original_amount: float = 0.0
    remaining_pct: float = 0.0
    month_gross_cost: float = 0.0
    month_credit_used: float = 0.0
    month_net_cost: float = 0.0
    today_gross_cost: float = 0.0
    today_credit_used: float = 0.0
    budget_limit: float = 0.0
    budget_pct: float = 0.0
    bytes_billed: int = 0
    credit_used_by_id: dict[str, float] = field(default_factory=dict)
    credit_names_by_id: dict[str, str] = field(default_factory=dict)
    latest_usage_time: datetime | None = None
    fetched_at: datetime = field(default_factory=lambda: datetime.now(KST))
    has_data: bool = False
    is_demo: bool = False


@dataclass
class ModelTokenUsage:
    model_id: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    last_1h_input_tokens: int = 0
    last_1h_output_tokens: int = 0
    last_1h_cache_read_tokens: int = 0
    last_1h_cache_write_tokens: int = 0
    estimated_usd: float = 0.0
    last_1h_estimated_usd: float = 0.0


@dataclass
class VertexTokenSnapshot:
    today_input_tokens: int = 0
    today_output_tokens: int = 0
    today_cache_read_tokens: int = 0
    today_cache_write_tokens: int = 0
    last_1h_input_tokens: int = 0
    last_1h_output_tokens: int = 0
    last_1h_cache_read_tokens: int = 0
    last_1h_cache_write_tokens: int = 0
    today_estimated_usd: float = 0.0
    today_estimated_krw: float = 0.0
    last_1h_estimated_usd: float = 0.0
    last_1h_estimated_krw: float = 0.0
    models: list[ModelTokenUsage] = field(default_factory=list)
    fetched_at: datetime = field(default_factory=lambda: datetime.now(KST))
    has_data: bool = False
    is_demo: bool = False


@dataclass
class StepResult:
    name: str
    ok: bool
    message: str


@dataclass
class ConnectionTestResult:
    steps: list[StepResult] = field(default_factory=list)

    @property
    def all_ok(self) -> bool:
        return bool(self.steps) and all(step.ok for step in self.steps)


def _to_float(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value: Any, default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def parse_bq_timestamp(value: Any) -> datetime | None:
    """Parse BigQuery TIMESTAMP field (Unix epoch seconds string/number or ISO string)."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc).astimezone(KST)
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromtimestamp(float(text), tz=timezone.utc).astimezone(KST)
    except ValueError:
        pass
    try:
        iso = text.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(KST)
    except ValueError:
        return None


def validate_bq_table(table: str) -> str:
    """Validate project.dataset.table identifier before SQL backtick interpolation."""
    cleaned = str(table or "").strip().strip("`")
    if not cleaned:
        raise GcpClientError("BigQuery 테이블 이름이 비어 있습니다. 설정에서 테이블 경로를 입력하세요.")
    if not BQ_TABLE_RE.match(cleaned):
        raise GcpClientError(
            "BigQuery 테이블 형식이 올바르지 않습니다.\n"
            "형식: project.dataset.gcp_billing_export_v1_XXXXXX_XXXXXX_XXXXXX"
        )
    return cleaned


def _format_http_error(service_name: str, response: httpx.Response) -> GcpClientError:
    status = response.status_code
    detail = ""
    try:
        payload = response.json()
        err = payload.get("error")
        if isinstance(err, dict):
            detail = str(err.get("message") or "").strip()
        elif isinstance(err, str):
            detail = err.strip()
        if not detail and payload.get("error_description"):
            detail = str(payload["error_description"]).strip()
    except Exception:
        detail = response.text.strip()[:200]

    if status in (401, 403):
        hint = f"권한 부족({status}) — 서비스 계정에 {IAM_ROLES_HINT} 역할을 부여했는지 확인하세요."
        return GcpClientError(f"[{service_name}] {hint}" + (f"\n({detail})" if detail else ""))
    if status == 404:
        return GcpClientError(
            f"[{service_name}] 대상 리소스를 찾을 수 없습니다(404). 프로젝트 ID 또는 테이블명을 확인하세요."
            + (f"\n({detail})" if detail else "")
        )
    return GcpClientError(
        f"[{service_name}] API 오류(HTTP {status})" + (f": {detail}" if detail else "")
    )


class ServiceAccountAuth:
    """Service account RS256 JWT assertion auth with thread-safe access token cache."""

    def __init__(self, key_path: str | Path, scope: str = SCOPES) -> None:
        self.key_path = Path(str(key_path).strip())
        self.scope = scope
        self._lock = threading.Lock()
        self._access_token: str | None = None
        self._expires_at: float = 0.0

        if not self.key_path.exists() or not self.key_path.is_file():
            raise GcpClientError(f"서비스 계정 JSON 키 파일을 찾을 수 없습니다: {self.key_path}")

        try:
            with self.key_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            raise GcpClientError(f"서비스 계정 JSON 키 파일을 읽지 못했습니다: {exc}") from exc

        self.client_email = str(data.get("client_email") or "").strip()
        self.private_key = str(data.get("private_key") or "").strip()
        self.token_uri = str(data.get("token_uri") or DEFAULT_TOKEN_URI).strip() or DEFAULT_TOKEN_URI
        self.project_id = str(data.get("project_id") or "").strip()

        if not self.client_email or not self.private_key:
            raise GcpClientError(
                "유효하지 않은 서비스 계정 JSON입니다(client_email 또는 private_key 누락)."
            )

    def build_jwt_assertion(self, now: int | None = None) -> str:
        iat = int(time.time()) if now is None else int(now)
        payload = {
            "iss": self.client_email,
            "scope": self.scope,
            "aud": self.token_uri,
            "iat": iat,
            "exp": iat + 3600,
        }
        try:
            token = jwt.encode(payload, self.private_key, algorithm="RS256")
        except Exception as exc:
            raise GcpClientError(f"JWT 서명 생성에 실패했습니다: {exc}") from exc
        return token if isinstance(token, str) else token.decode("utf-8")

    def get_access_token(self, client: httpx.Client | None = None) -> str:
        with self._lock:
            now = time.time()
            if self._access_token and now < self._expires_at - 120:
                return self._access_token

            assertion = self.build_jwt_assertion(now=int(now))
            owns_client = client is None
            http = client or httpx.Client(timeout=20.0)
            try:
                response = http.post(
                    self.token_uri,
                    data={
                        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                        "assertion": assertion,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            except httpx.HTTPError as exc:
                raise GcpClientError(f"[OAuth2] 네트워크 오류: {exc}") from exc
            finally:
                if owns_client:
                    http.close()

            if response.status_code != 200:
                raise _format_http_error("OAuth2", response)

            try:
                data = response.json()
            except ValueError as exc:
                raise GcpClientError("[OAuth2] 토큰 응답 JSON 파싱에 실패했습니다.") from exc

            access_token = str(data.get("access_token") or "").strip()
            if not access_token:
                raise GcpClientError("[OAuth2] 응답에 access_token이 없습니다.")
            expires_in = _to_int(data.get("expires_in"), 3600)
            self._access_token = access_token
            self._expires_at = now + max(expires_in, 180)
            return access_token


def _parse_money_amount(text: str) -> float:
    cleaned = re.sub(r"[^0-9.\-]", "", str(text or "").strip())
    if not cleaned or cleaned in ("-", ".", "-."):
        return 0.0
    try:
        return max(0.0, float(cleaned))
    except ValueError:
        return 0.0


def _parse_credit_date(text: str) -> str:
    raw = str(text or "").strip()
    if not raw or raw in ("—", "-"):
        return ""
    m_kr = re.search(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일?", raw)
    if m_kr:
        return f"{int(m_kr.group(1)):04d}-{int(m_kr.group(2)):02d}-{int(m_kr.group(3)):02d}"
    m_iso = re.search(r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})", raw)
    if m_iso:
        return f"{int(m_iso.group(1)):04d}-{int(m_iso.group(2)):02d}-{int(m_iso.group(3)):02d}"
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw[:10]


def _normalize_credit_name(name: str) -> str:
    cleaned = str(name or "").strip()
    if not cleaned:
        return "GCP 크레딧"
    if "Google Developer Program" in cleaned and "MONTHLY" in cleaned.upper():
        return "Google Developer Program Monthly"
    return cleaned


def _normalize_credit_status(raw_status: str, remaining: float) -> str:
    s = str(raw_status or "").strip().lower()
    if any(tok in s for tok in ("만료", "expired")):
        return "expired"
    if any(tok in s for tok in ("사용됨", "used", "depleted", "exhausted", "consumed")):
        return "used"
    if any(tok in s for tok in ("사용 가능", "available", "active", "open")):
        return "active"
    return "active" if remaining > 0 else "used"


def parse_gcp_credits_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parse GCP Console 'Billing > Credits' CSV export (Korean or English headers)."""
    text = str(csv_text or "").lstrip("\ufeff").strip()
    if not text:
        raise GcpClientError("CSV 파일이 비어 있습니다.")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise GcpClientError("CSV 헤더를 읽을 수 없습니다.")

    def _find_col(candidates: tuple[str, ...]) -> str | None:
        fields = [f.strip() for f in (reader.fieldnames or []) if f]
        for cand in candidates:
            for f in fields:
                if f.lower() == cand.lower():
                    return f
        for cand in candidates:
            for f in fields:
                if cand.lower() in f.lower():
                    return f
        return None

    col_name = _find_col(("크레딧 이름", "credit name", "name", "이름"))
    col_status = _find_col(("상태", "status"))
    col_rem = _find_col(("잔액", "remaining value", "remaining balance", "remaining", "balance"))
    col_orig = _find_col(("원래 값", "original value", "original amount", "original"))
    col_id = _find_col(("크레딧 id", "credit id", "id"))
    col_start = _find_col(("시작일", "start date", "start"))
    col_end = _find_col(("종료일", "end date", "expiration date", "expires"))
    col_type = _find_col(("유형", "type"))

    if not col_name and not col_rem and not col_orig:
        raise GcpClientError("GCP 크레딧 CSV 형식이 아닙니다. 결제 > 크레딧 > CSV 다운로드 파일을 선택하세요.")

    results: list[dict[str, Any]] = []
    for idx, row in enumerate(reader):
        if not row or not any(str(v or "").strip() for v in row.values()):
            continue
        raw_name = str(row.get(col_name or "") or "").strip()
        raw_orig = str(row.get(col_orig or "") or "")
        raw_rem = str(row.get(col_rem or "") or "")
        orig = _parse_money_amount(raw_orig)
        rem = _parse_money_amount(raw_rem)
        detected_cur = detect_currency_from_text(raw_rem) or detect_currency_from_text(raw_orig)
        status = _normalize_credit_status(row.get(col_status or "") or "", rem)
        start_date = _parse_credit_date(row.get(col_start or "") or "")
        expires_at = _parse_credit_date(row.get(col_end or "") or "")
        raw_id = str(row.get(col_id or "") or "").strip()
        cid = f"{raw_id}-{start_date or idx + 1}" if raw_id else f"csv-credit-{idx + 1}-{start_date}"
        norm_name = _normalize_credit_name(raw_name)
        note = ""
        if "Google Developer Program" in raw_name:
            note = "월간 프로 혜택"
        elif status == "expired":
            note = "만료 잔액"
        elif col_type and str(row.get(col_type) or "").strip():
            note = str(row.get(col_type) or "").strip()

        item_dict: dict[str, Any] = {
            "id": cid,
            "name": norm_name,
            "status": status,
            "remaining_amount": rem,
            "original_amount": orig,
            "start_date": start_date,
            "expires_at": expires_at,
            "note": note,
        }
        if detected_cur:
            item_dict["currency"] = detected_cur
        results.append(item_dict)

    if not results:
        raise GcpClientError("CSV에서 크레딧 항목을 찾지 못했습니다.")

    order = {"active": 0, "used": 1, "expired": 2}
    results.sort(key=lambda c: (order.get(c["status"], 9), c["expires_at"] or "9999-99-99"))
    return results


def resolve_project_id(config: dict[str, Any], auth: ServiceAccountAuth | None = None) -> str:
    pid = str(config.get("project_id") or "").strip()
    if pid:
        return pid
    if auth and auth.project_id:
        return auth.project_id
    raise GcpClientError("프로젝트 ID를 확인할 수 없습니다. 설정에서 Project ID를 입력하세요.")


def _build_billing_sql(table: str) -> str:
    return f"""
WITH base AS (
  SELECT
    currency,
    usage_start_time,
    cost,
    credits,
    IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0) AS all_credit_amount,
    IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c WHERE UPPER(IFNULL(c.type, 'PROMOTION')) = 'PROMOTION'), 0) AS promo_credit_amount
  FROM `{table}`
  WHERE usage_start_time >= TIMESTAMP_SUB(
    LEAST(TIMESTAMP_TRUNC(CURRENT_TIMESTAMP(), MONTH, 'Asia/Seoul'), TIMESTAMP(@baseline_since)),
    INTERVAL 1 DAY
  )
),
credit_breakdown AS (
  SELECT
    IFNULL(NULLIF(TRIM(c.id), ''), IFNULL(NULLIF(TRIM(c.full_name), ''), TRIM(c.name))) AS credit_id,
    ANY_VALUE(IFNULL(NULLIF(TRIM(c.full_name), ''), TRIM(c.name))) AS credit_name,
    SUM(-c.amount) AS used_amount
  FROM base, UNNEST(credits) AS c
  WHERE usage_start_time >= TIMESTAMP(@baseline_since)
    AND c.amount < 0
    AND UPPER(IFNULL(c.type, 'PROMOTION')) = 'PROMOTION'
  GROUP BY credit_id
)
SELECT
  ANY_VALUE(currency) AS currency,
  SUM(CASE WHEN usage_start_time >= TIMESTAMP(@baseline_since) THEN -promo_credit_amount ELSE 0 END) AS credit_used_since_baseline,
  SUM(CASE WHEN usage_start_time >= TIMESTAMP_TRUNC(CURRENT_TIMESTAMP(), MONTH, 'Asia/Seoul') THEN cost ELSE 0 END) AS month_gross_cost,
  SUM(CASE WHEN usage_start_time >= TIMESTAMP_TRUNC(CURRENT_TIMESTAMP(), MONTH, 'Asia/Seoul') THEN -promo_credit_amount ELSE 0 END) AS month_credit_used,
  SUM(CASE WHEN usage_start_time >= TIMESTAMP_TRUNC(CURRENT_TIMESTAMP(), MONTH, 'Asia/Seoul') THEN cost + all_credit_amount ELSE 0 END) AS month_net_cost,
  SUM(CASE WHEN usage_start_time >= TIMESTAMP_TRUNC(CURRENT_TIMESTAMP(), DAY, 'Asia/Seoul') THEN cost ELSE 0 END) AS today_gross_cost,
  SUM(CASE WHEN usage_start_time >= TIMESTAMP_TRUNC(CURRENT_TIMESTAMP(), DAY, 'Asia/Seoul') THEN -promo_credit_amount ELSE 0 END) AS today_credit_used,
  MAX(usage_start_time) AS latest_usage_time,
  (SELECT TO_JSON_STRING(ARRAY_AGG(STRUCT(credit_id, credit_name, used_amount))) FROM credit_breakdown) AS credits_breakdown_json
FROM base
""".strip()


def compute_monthly_renewal_reminder(
    credits_list: list[dict[str, Any]],
    now: datetime | None = None,
    lang: str = "ko",
) -> dict[str, Any]:
    """Return monthly Google Developer Program Pro credit renewal reminder status."""
    latest_start = None
    for item in credits_list or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        note = str(item.get("note") or "")
        if "Google Developer Program" not in name and note != "월간 프로 혜택":
            continue
        s_raw = str(item.get("start_date") or "").strip()
        if len(s_raw) < 10:
            continue
        try:
            dt = datetime.fromisoformat(s_raw[:10]).date()
        except ValueError:
            continue
        if latest_start is None or dt > latest_start:
            latest_start = dt

    if latest_start is None:
        return {"due": False, "expected_date": "", "message": ""}

    year = latest_start.year + (1 if latest_start.month == 12 else 0)
    month = 1 if latest_start.month == 12 else latest_start.month + 1
    day = min(latest_start.day, calendar.monthrange(year, month)[1])
    next_date = latest_start.replace(year=year, month=month, day=day)
    today = (now or datetime.now(KST)).date()
    if today >= next_date:
        is_en = str(lang or "ko").strip().lower() == "en"
        msg = (
            f"Check {next_date.strftime('%b')} Pro credit renewal"
            if is_en
            else f"{next_date.month}월 프로 크레딧 갱신 확인 필요"
        )
        return {
            "due": True,
            "expected_date": next_date.isoformat(),
            "message": msg,
        }
    return {"due": False, "expected_date": next_date.isoformat(), "message": ""}


def parse_billing_response(
    data: dict[str, Any],
    config: dict[str, Any],
    fetched_at: datetime | None = None,
) -> BillingSnapshot:
    """Parse BigQuery jobs.query JSON payload into a BillingSnapshot."""
    credit_cfg = config.get("credit") or {}
    original_amount = _to_float(credit_cfg.get("original_amount"), 0.0)
    baseline_remaining = _to_float(credit_cfg.get("baseline_remaining"), original_amount)
    budget_limit = _to_float(credit_cfg.get("monthly_budget_limit"), 0.0)
    bytes_billed = _to_int(data.get("totalBytesBilled") or data.get("totalBytesProcessed"), 0)

    snapshot = BillingSnapshot(
        currency="",
        original_amount=original_amount,
        remaining_amount=max(0.0, baseline_remaining),
        remaining_pct=(max(0.0, baseline_remaining) / original_amount * 100.0) if original_amount > 0 else 0.0,
        budget_limit=budget_limit,
        budget_pct=0.0,
        bytes_billed=bytes_billed,
        fetched_at=fetched_at or datetime.now(KST),
        has_data=False,
        is_demo=False,
    )

    rows = data.get("rows") or []
    if not rows:
        return snapshot

    fields = [f.get("name") for f in ((data.get("schema") or {}).get("fields") or [])]
    values = [cell.get("v") for cell in (rows[0].get("f") or [])]
    row_map: dict[str, Any] = {}
    if fields and len(fields) == len(values):
        row_map = dict(zip(fields, values))
    else:
        default_keys = [
            "currency",
            "credit_used_since_baseline",
            "month_gross_cost",
            "month_credit_used",
            "month_net_cost",
            "today_gross_cost",
            "today_credit_used",
            "latest_usage_time",
        ]
        row_map = dict(zip(default_keys, values))

    latest_usage = parse_bq_timestamp(row_map.get("latest_usage_time"))
    currency = row_map.get("currency")
    has_data = latest_usage is not None or currency is not None

    if not has_data:
        return snapshot

    credit_used_since_baseline = _to_float(row_map.get("credit_used_since_baseline"), 0.0)
    month_gross_cost = _to_float(row_map.get("month_gross_cost"), 0.0)
    month_credit_used = _to_float(row_map.get("month_credit_used"), 0.0)
    month_net_cost = _to_float(row_map.get("month_net_cost"), 0.0)
    today_gross_cost = _to_float(row_map.get("today_gross_cost"), 0.0)
    today_credit_used = _to_float(row_map.get("today_credit_used"), 0.0)

    remaining = max(0.0, baseline_remaining - credit_used_since_baseline)
    remaining_pct = (remaining / original_amount * 100.0) if original_amount > 0 else 0.0
    remaining_pct = min(max(remaining_pct, 0.0), 100.0)
    budget_pct = (max(0.0, month_net_cost) / budget_limit * 100.0) if budget_limit > 0 else 0.0

    credit_used_by_id: dict[str, float] = {}
    credit_names_by_id: dict[str, str] = {}
    raw_breakdown = row_map.get("credits_breakdown_json")
    if raw_breakdown:
        try:
            parsed_bd = json.loads(str(raw_breakdown))
            if isinstance(parsed_bd, list):
                for entry in parsed_bd:
                    if not isinstance(entry, dict):
                        continue
                    cid = str(entry.get("credit_id") or "").strip()
                    cname = str(entry.get("credit_name") or "").strip()
                    amt = _to_float(entry.get("used_amount"), 0.0)
                    if cid and amt > 0.0:
                        credit_used_by_id[cid] = credit_used_by_id.get(cid, 0.0) + amt
                        if cname:
                            credit_names_by_id[cid] = cname
        except (TypeError, ValueError):
            pass

    return BillingSnapshot(
        currency=normalize_currency_code(currency) or "KRW",
        credit_used_since_baseline=credit_used_since_baseline,
        remaining_amount=remaining,
        original_amount=original_amount,
        remaining_pct=remaining_pct,
        month_gross_cost=month_gross_cost,
        month_credit_used=month_credit_used,
        month_net_cost=month_net_cost,
        today_gross_cost=today_gross_cost,
        today_credit_used=today_credit_used,
        budget_limit=budget_limit,
        budget_pct=budget_pct,
        bytes_billed=bytes_billed,
        credit_used_by_id=credit_used_by_id,
        credit_names_by_id=credit_names_by_id,
        latest_usage_time=latest_usage,
        fetched_at=fetched_at or datetime.now(KST),
        has_data=True,
        is_demo=False,
    )


def discover_billing_table(
    auth: ServiceAccountAuth,
    config: dict[str, Any],
    client: httpx.Client | None = None,
) -> tuple[str, str] | None:
    """Discover a BigQuery billing export table (preferring standard v1 over resource v1)."""
    project_id = resolve_project_id(config, auth)
    bq_dataset = str(config.get("bq_dataset") or "").strip()
    default_loc = str(config.get("bq_location") or "").strip()
    token = auth.get_access_token(client=client)
    headers = {"Authorization": f"Bearer {token}"}
    base_url = f"https://bigquery.googleapis.com/bigquery/v2/projects/{project_id}"

    owns_client = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        datasets: list[tuple[str, str]] = []
        if bq_dataset:
            try:
                ds_resp = http.get(f"{base_url}/datasets/{bq_dataset}", headers=headers)
            except httpx.HTTPError as exc:
                raise GcpClientError(f"[BigQuery] 네트워크 오류: {exc}") from exc
            if ds_resp.status_code != 200:
                raise _format_http_error("BigQuery", ds_resp)
            ds_data = ds_resp.json()
            datasets.append((bq_dataset, str(ds_data.get("location") or default_loc)))
        else:
            try:
                list_resp = http.get(f"{base_url}/datasets", headers=headers)
            except httpx.HTTPError as exc:
                raise GcpClientError(f"[BigQuery] 네트워크 오류: {exc}") from exc
            if list_resp.status_code != 200:
                raise _format_http_error("BigQuery", list_resp)
            for ds in list_resp.json().get("datasets") or []:
                ref = ds.get("datasetReference") or {}
                ds_id = str(ref.get("datasetId") or "").strip()
                if ds_id:
                    datasets.append((ds_id, str(ds.get("location") or default_loc)))

        standard_match: tuple[str, str] | None = None
        resource_match: tuple[str, str] | None = None
        for ds_id, ds_loc in datasets:
            try:
                tbl_resp = http.get(f"{base_url}/datasets/{ds_id}/tables", headers=headers)
            except httpx.HTTPError as exc:
                raise GcpClientError(f"[BigQuery] 네트워크 오류: {exc}") from exc
            if tbl_resp.status_code != 200:
                raise _format_http_error("BigQuery", tbl_resp)
            for tbl in tbl_resp.json().get("tables") or []:
                ref = tbl.get("tableReference") or {}
                tbl_pid = str(ref.get("projectId") or project_id).strip()
                tbl_ds = str(ref.get("datasetId") or ds_id).strip()
                tbl_id = str(ref.get("tableId") or "").strip()
                if tbl_id.startswith("gcp_billing_export_v1_") and standard_match is None:
                    standard_match = (f"{tbl_pid}.{tbl_ds}.{tbl_id}", ds_loc)
                elif tbl_id.startswith("gcp_billing_export_resource_v1_") and resource_match is None:
                    resource_match = (f"{tbl_pid}.{tbl_ds}.{tbl_id}", ds_loc)

        return standard_match or resource_match
    finally:
        if owns_client:
            http.close()


def fetch_billing_summary(
    auth: ServiceAccountAuth,
    config: dict[str, Any],
    client: httpx.Client | None = None,
) -> BillingSnapshot:
    """Query BigQuery billing export table using strict byte cap and parameterized baseline."""
    project_id = resolve_project_id(config, auth)
    table = validate_bq_table(config.get("bq_table", ""))
    baseline_since = str((config.get("credit") or {}).get("baseline_since") or "2026-12-23T00:00:00+09:00").strip()
    bq_location = str(config.get("bq_location") or "").strip()

    body: dict[str, Any] = {
        "query": _build_billing_sql(table),
        "useLegacySql": False,
        "timeoutMs": 15000,
        "maximumBytesBilled": MAX_BYTES_BILLED,
        "parameterMode": "NAMED",
        "queryParameters": [
            {
                "name": "baseline_since",
                "parameterType": {"type": "STRING"},
                "parameterValue": {"value": baseline_since},
            }
        ],
    }
    if bq_location:
        body["location"] = bq_location

    token = auth.get_access_token(client=client)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    url = f"https://bigquery.googleapis.com/bigquery/v2/projects/{project_id}/queries"

    owns_client = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        try:
            response = http.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise GcpClientError(f"[BigQuery] 네트워크 오류: {exc}") from exc

        if response.status_code != 200:
            raise _format_http_error("BigQuery", response)

        data = response.json()
        if not data.get("jobComplete", True):
            job_ref = data.get("jobReference") or {}
            job_id = job_ref.get("jobId")
            if job_id:
                params: dict[str, Any] = {"timeoutMs": 15000}
                if job_ref.get("location") or bq_location:
                    params["location"] = job_ref.get("location") or bq_location
                poll_url = f"https://bigquery.googleapis.com/bigquery/v2/projects/{project_id}/queries/{job_id}"
                try:
                    poll_resp = http.get(poll_url, headers=headers, params=params)
                except httpx.HTTPError as exc:
                    raise GcpClientError(f"[BigQuery] 결과 조회 네트워크 오류: {exc}") from exc
                if poll_resp.status_code != 200:
                    raise _format_http_error("BigQuery", poll_resp)
                data = poll_resp.json()
    finally:
        if owns_client:
            http.close()

    return parse_billing_response(data, config)


def estimate_model_cost_usd(
    model_id: str,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int,
    cache_write_tokens: int,
    pricing_map: dict[str, dict[str, float]],
) -> float:
    """Estimate USD cost using longest substring match against pricing_map keys."""
    lower_id = (model_id or "").lower()
    matched_rates: dict[str, float] | None = None
    matched_len = -1

    for key, rates in (pricing_map or {}).items():
        lk = str(key).lower()
        if lk == "default" or not lk:
            continue
        if lk in lower_id and len(lk) > matched_len:
            matched_len = len(lk)
            matched_rates = rates

    if matched_rates is None:
        matched_rates = (pricing_map or {}).get("default") or {
            "input": 1.5,
            "output": 10.0,
            "cache_read": 0.15,
        }

    input_rate = _to_float(matched_rates.get("input"), 1.5)
    output_rate = _to_float(matched_rates.get("output"), 10.0)
    cache_read_rate = _to_float(matched_rates.get("cache_read"), input_rate * 0.1)
    cache_write_rate = _to_float(matched_rates.get("cache_write"), input_rate)

    return (
        input_tokens * input_rate
        + output_tokens * output_rate
        + cache_read_tokens * cache_read_rate
        + cache_write_tokens * cache_write_rate
    ) / 1_000_000.0


def _parse_rfc3339(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def parse_vertex_timeseries(
    pages: list[dict[str, Any]] | dict[str, Any],
    config: dict[str, Any],
    now: datetime | None = None,
) -> VertexTokenSnapshot:
    """Aggregate Cloud Monitoring token_count timeSeries pages into today & last-1h usage."""
    page_list = [pages] if isinstance(pages, dict) else list(pages or [])
    current_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff_1h = current_utc - timedelta(hours=1)
    usd_to_krw = _to_float(config.get("usd_to_krw"), 1450.0)
    pricing_map = config.get("vertex_pricing_usd_per_1m") or {}

    by_model: dict[str, ModelTokenUsage] = {}
    has_data = False

    for page in page_list:
        for ts in page.get("timeSeries") or []:
            res_labels = (ts.get("resource") or {}).get("labels") or {}
            metric_labels = (ts.get("metric") or {}).get("labels") or {}
            model_id = str(res_labels.get("model_user_id") or "unknown").strip() or "unknown"
            token_type = str(metric_labels.get("type") or "input").strip().lower()

            usage = by_model.setdefault(model_id, ModelTokenUsage(model_id=model_id))
            for pt in ts.get("points") or []:
                val_obj = pt.get("value") or {}
                if "int64Value" in val_obj:
                    count = _to_int(val_obj.get("int64Value"), 0)
                elif "doubleValue" in val_obj:
                    count = _to_int(val_obj.get("doubleValue"), 0)
                else:
                    continue
                if count <= 0:
                    continue

                has_data = True
                end_dt = _parse_rfc3339(((pt.get("interval") or {}).get("endTime")) or "")
                in_last_hour = bool(end_dt and end_dt >= cutoff_1h)

                if token_type == "output":
                    usage.output_tokens += count
                    if in_last_hour:
                        usage.last_1h_output_tokens += count
                elif token_type == "cache_read_input":
                    usage.cache_read_tokens += count
                    if in_last_hour:
                        usage.last_1h_cache_read_tokens += count
                elif token_type in ("cache_write_input", "cache_write_1h_input"):
                    usage.cache_write_tokens += count
                    if in_last_hour:
                        usage.last_1h_cache_write_tokens += count
                else:
                    usage.input_tokens += count
                    if in_last_hour:
                        usage.last_1h_input_tokens += count

    total_in = total_out = total_cr = total_cw = 0
    h1_in = h1_out = h1_cr = h1_cw = 0
    total_usd = h1_usd = 0.0

    for usage in by_model.values():
        usage.estimated_usd = estimate_model_cost_usd(
            usage.model_id,
            usage.input_tokens,
            usage.output_tokens,
            usage.cache_read_tokens,
            usage.cache_write_tokens,
            pricing_map,
        )
        usage.last_1h_estimated_usd = estimate_model_cost_usd(
            usage.model_id,
            usage.last_1h_input_tokens,
            usage.last_1h_output_tokens,
            usage.last_1h_cache_read_tokens,
            usage.last_1h_cache_write_tokens,
            pricing_map,
        )
        total_in += usage.input_tokens
        total_out += usage.output_tokens
        total_cr += usage.cache_read_tokens
        total_cw += usage.cache_write_tokens
        h1_in += usage.last_1h_input_tokens
        h1_out += usage.last_1h_output_tokens
        h1_cr += usage.last_1h_cache_read_tokens
        h1_cw += usage.last_1h_cache_write_tokens
        total_usd += usage.estimated_usd
        h1_usd += usage.last_1h_estimated_usd

    models_sorted = sorted(
        by_model.values(),
        key=lambda m: (m.estimated_usd, m.input_tokens + m.output_tokens),
        reverse=True,
    )

    return VertexTokenSnapshot(
        today_input_tokens=total_in,
        today_output_tokens=total_out,
        today_cache_read_tokens=total_cr,
        today_cache_write_tokens=total_cw,
        last_1h_input_tokens=h1_in,
        last_1h_output_tokens=h1_out,
        last_1h_cache_read_tokens=h1_cr,
        last_1h_cache_write_tokens=h1_cw,
        today_estimated_usd=total_usd,
        today_estimated_krw=total_usd * usd_to_krw,
        last_1h_estimated_usd=h1_usd,
        last_1h_estimated_krw=h1_usd * usd_to_krw,
        models=models_sorted,
        fetched_at=current_utc.astimezone(KST),
        has_data=has_data,
        is_demo=False,
    )


def fetch_vertex_tokens(
    auth: ServiceAccountAuth,
    config: dict[str, Any],
    client: httpx.Client | None = None,
    now: datetime | None = None,
) -> VertexTokenSnapshot:
    """Query Cloud Monitoring REST API for today's Vertex AI publisher token counts."""
    project_id = resolve_project_id(config, auth)
    current_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    kst_now = current_utc.astimezone(KST)
    kst_start = kst_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)

    token = auth.get_access_token(client=client)
    headers = {"Authorization": f"Bearer {token}"}
    url = f"https://monitoring.googleapis.com/v3/projects/{project_id}/timeSeries"
    base_params = {
        "filter": (
            'metric.type="aiplatform.googleapis.com/publisher/online_serving/token_count" '
            'AND resource.type="aiplatform.googleapis.com/PublisherModel"'
        ),
        "interval.startTime": kst_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "interval.endTime": current_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "aggregation.alignmentPeriod": "300s",
        "aggregation.perSeriesAligner": "ALIGN_SUM",
    }

    pages: list[dict[str, Any]] = []
    page_token = ""
    owns_client = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        for _ in range(MAX_MONITORING_PAGES):
            params = dict(base_params)
            if page_token:
                params["pageToken"] = page_token
            try:
                response = http.get(url, headers=headers, params=params)
            except httpx.HTTPError as exc:
                raise GcpClientError(f"[Monitoring] 네트워크 오류: {exc}") from exc

            if response.status_code != 200:
                raise _format_http_error("Monitoring", response)

            data = response.json()
            pages.append(data)
            page_token = str(data.get("nextPageToken") or "").strip()
            if not page_token:
                break
    finally:
        if owns_client:
            http.close()

    return parse_vertex_timeseries(pages, config, now=current_utc)


def test_connection(config: dict[str, Any]) -> ConnectionTestResult:
    """Run sequential checks for OAuth2 auth, BigQuery billing export, and Monitoring."""
    result = ConnectionTestResult()
    sa_path = str(config.get("service_account_path") or "").strip()
    if not sa_path:
        result.steps.append(StepResult("OAuth2 인증", False, "서비스 계정 JSON 경로가 비어 있습니다."))
        return result

    with httpx.Client(timeout=20.0) as http:
        try:
            auth = ServiceAccountAuth(sa_path)
            auth.get_access_token(client=http)
            pid = resolve_project_id(config, auth)
            result.steps.append(StepResult("OAuth2 인증", True, f"성공 ({pid})"))
        except GcpClientError as exc:
            result.steps.append(StepResult("OAuth2 인증", False, str(exc)))
            return result

        bq_table = str(config.get("bq_table") or "").strip()
        if bq_table:
            try:
                snap = fetch_billing_summary(auth, config, client=http)
                mb = snap.bytes_billed / (1024 * 1024)
                if snap.has_data:
                    result.steps.append(
                        StepResult(
                            "BigQuery 결제",
                            True,
                            f"연결됨 (스캔 {mb:.1f}MB · 잔액 {snap.remaining_amount:,.0f})",
                        )
                    )
                else:
                    result.steps.append(
                        StepResult(
                            "BigQuery 결제",
                            True,
                            f"테이블 정상 (아직 적재된 행 없음 · 스캔 {mb:.1f}MB)",
                        )
                    )
            except GcpClientError as exc:
                result.steps.append(StepResult("BigQuery 결제", False, str(exc)))
        else:
            try:
                discovered = discover_billing_table(auth, config, client=http)
                if discovered:
                    table_name, loc = discovered
                    probe_cfg = dict(config)
                    probe_cfg["bq_table"] = table_name
                    if loc and not str(probe_cfg.get("bq_location") or "").strip():
                        probe_cfg["bq_location"] = loc
                    snap = fetch_billing_summary(auth, probe_cfg, client=http)
                    mb = snap.bytes_billed / (1024 * 1024)
                    result.steps.append(
                        StepResult(
                            "BigQuery 결제",
                            True,
                            f"자동 감지됨: {table_name} (스캔 {mb:.1f}MB)",
                        )
                    )
                else:
                    ds_label = str(config.get("bq_dataset") or "전체 데이터세트").strip()
                    result.steps.append(
                        StepResult(
                            "BigQuery 결제",
                            True,
                            f"테이블 생성 대기 중 ({ds_label})",
                        )
                    )
            except GcpClientError as exc:
                result.steps.append(StepResult("BigQuery 결제", False, str(exc)))

        if config.get("monitoring_enabled", True):
            try:
                vsnap = fetch_vertex_tokens(auth, config, client=http)
                if vsnap.has_data:
                    total_tok = vsnap.today_input_tokens + vsnap.today_output_tokens
                    result.steps.append(
                        StepResult("Cloud Monitoring", True, f"연결됨 (오늘 {total_tok:,} 토큰)")
                    )
                else:
                    result.steps.append(
                        StepResult("Cloud Monitoring", True, "연결됨 (오늘 Vertex AI 토큰 없음)")
                    )
            except GcpClientError as exc:
                result.steps.append(StepResult("Cloud Monitoring", False, str(exc)))
        else:
            result.steps.append(StepResult("Cloud Monitoring", True, "비활성화 (건너뜀)"))

    return result


DEMO_AMOUNTS_BY_CURRENCY: dict[str, tuple[float, float, float]] = {
    "KRW": (13436.0, 10947.09, 1000.0),
    "USD": (300.0, 238.80, 10.0),
    "EUR": (300.0, 238.80, 10.0),
    "GBP": (250.0, 199.0, 10.0),
    "JPY": (45000.0, 35820.0, 1500.0),
}


def is_builtin_demo_config(config: dict[str, Any]) -> bool:
    """True only when no SA key is set and credits still hold the untouched built-in demo row."""
    if str(config.get("service_account_path") or "").strip():
        return False
    if str((config.get("csv_sync") or {}).get("last_synced_at") or "").strip():
        return False
    credits_list = config.get("credits") or []
    if len(credits_list) != 1 or not isinstance(credits_list[0], dict):
        return False
    c0 = credits_list[0]
    return (
        str(c0.get("id") or "") == "demo-monthly-2026-12"
        and abs(_to_float(c0.get("original_amount"), 0.0) - 13436.0) < 0.01
    )


def resolve_demo_currency(config: dict[str, Any]) -> str:
    explicit = normalize_currency_code(config.get("currency"), allow_auto=True)
    if explicit and explicit != "auto":
        return explicit
    detected = normalize_currency_code(config.get("detected_currency"), allow_auto=False)
    if detected:
        return detected
    for c in config.get("credits") or []:
        if isinstance(c, dict):
            cc = normalize_currency_code(c.get("currency"), allow_auto=False)
            if cc:
                return cc
    lang = str(config.get("language") or "ko").strip().lower()
    return "USD" if lang == "en" else "KRW"


def make_demo_snapshot(config: dict[str, Any]) -> tuple[BillingSnapshot, VertexTokenSnapshot]:
    """Build preview snapshots from configured baseline values when no key file is set."""
    credit_cfg = config.get("credit") or {}
    demo_cur = resolve_demo_currency(config)
    if is_builtin_demo_config(config) and demo_cur != "KRW":
        original, remaining, budget_limit = DEMO_AMOUNTS_BY_CURRENCY.get(demo_cur, DEMO_AMOUNTS_BY_CURRENCY["USD"])
    else:
        original = _to_float(credit_cfg.get("original_amount"), 13436.0)
        remaining = max(0.0, _to_float(credit_cfg.get("baseline_remaining"), 10947.09))
        budget_limit = _to_float(credit_cfg.get("monthly_budget_limit"), 1000.0)
    remaining_pct = min(max((remaining / original * 100.0) if original > 0 else 0.0, 0.0), 100.0)
    now_kst = datetime.now(KST)

    billing = BillingSnapshot(
        currency=demo_cur,
        credit_used_since_baseline=0.0,
        remaining_amount=remaining,
        original_amount=original,
        remaining_pct=remaining_pct,
        month_gross_cost=max(0.0, original - remaining),
        month_credit_used=max(0.0, original - remaining),
        month_net_cost=0.0,
        today_gross_cost=0.0,
        today_credit_used=0.0,
        budget_limit=budget_limit,
        budget_pct=0.0,
        bytes_billed=0,
        latest_usage_time=None,
        fetched_at=now_kst,
        has_data=False,
        is_demo=True,
    )
    vertex = VertexTokenSnapshot(
        fetched_at=now_kst,
        has_data=False,
        is_demo=True,
    )
    return billing, vertex

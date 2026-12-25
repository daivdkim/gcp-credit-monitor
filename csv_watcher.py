"""Semi-automated GCP Credits CSV watcher, TSV clipboard parser, and Recycle Bin cleanup."""

from __future__ import annotations

import csv
import hashlib
import io
import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from gcp_client import GcpClientError, parse_gcp_credits_csv

_HEADER_GROUPS: dict[str, tuple[str, ...]] = {
    "name": ("크레딧 이름", "credit name"),
    "remaining": ("잔액", "remaining value", "remaining balance", "remaining"),
    "original": ("원래 값", "original value", "original amount"),
    "id": ("크레딧 id", "credit id"),
    "status": ("상태", "status"),
}

_REQUIRED_ONE_OF = ("name", "remaining", "original")
_TEMP_SUFFIXES = (".crdownload", ".tmp", ".part")
_MIN_CSV_BYTES = 20
_MAX_CSV_BYTES = 5_000_000
_CANONICAL_HEADER = [
    "크레딧 이름",
    "상태",
    "남은 비율",
    "잔액",
    "원래 값",
    "유형",
    "크레딧 ID",
    "시작일",
    "종료일",
]


def decode_csv_bytes(raw_bytes: bytes) -> str:
    """Decode CSV bytes trying UTF-8-BOM, CP949, EUC-KR, and UTF-8."""
    for enc in ("utf-8-sig", "cp949", "euc-kr", "utf-8"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="ignore")


def is_gcp_credits_csv_header(text: str) -> bool:
    """Return True iff the first non-empty line matches a GCP Billing > Credits header."""
    cleaned = str(text or "").lstrip("\ufeff")
    first_line = ""
    for line in cleaned.splitlines():
        if line.strip():
            first_line = line.strip().lower()
            break
    if not first_line:
        return False

    matched: set[str] = set()
    for group_key, tokens in _HEADER_GROUPS.items():
        if any(tok in first_line for tok in tokens):
            matched.add(group_key)
    return len(matched) >= 2 and any(k in matched for k in _REQUIRED_ONE_OF)


def _looks_like_credits_data_row(cols: list[str]) -> bool:
    if len(cols) < 5:
        return False
    joined = " ".join(cols).lower()
    has_status = any(
        tok in joined
        for tok in ("사용 가능", "사용됨", "만료됨", "available", "used", "expired")
    )
    has_money = any(sym in joined for sym in ("₩", "$", "krw", "usd", "€"))
    return has_status and has_money


def parse_gcp_credits_table_text(text: str) -> list[dict[str, Any]]:
    """Parse GCP Credits data from either CSV text or browser-copied TSV table rows."""
    cleaned = str(text or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise GcpClientError("붙여넣거나 선택한 내용이 비어 있습니다.")

    lines = [ln for ln in cleaned.splitlines() if ln.strip()]
    if not lines:
        raise GcpClientError("붙여넣거나 선택한 내용이 비어 있습니다.")

    has_tabs = any("\t" in ln for ln in lines)
    if has_tabs:
        tsv_rows = list(csv.reader(io.StringIO(cleaned), delimiter="\t"))
        tsv_rows = [r for r in tsv_rows if any(c.strip() for c in r)]
        if not tsv_rows:
            raise GcpClientError("표 데이터를 읽을 수 없습니다.")

        buf = io.StringIO()
        writer = csv.writer(buf)
        if is_gcp_credits_csv_header("\t".join(tsv_rows[0])):
            writer.writerows(tsv_rows)
        elif _looks_like_credits_data_row(tsv_rows[0]):
            writer.writerow(_CANONICAL_HEADER)
            for row in tsv_rows:
                padded = list(row[: len(_CANONICAL_HEADER)])
                if len(padded) < len(_CANONICAL_HEADER):
                    padded.extend([""] * (len(_CANONICAL_HEADER) - len(padded)))
                writer.writerow(padded)
        else:
            raise GcpClientError(
                "GCP 크레딧 표 형식이 아닙니다. 결제 > 크레딧 표 전체를 복사하거나 CSV를 사용하세요."
            )
        return parse_gcp_credits_csv(buf.getvalue())

    return parse_gcp_credits_csv(cleaned)


def file_sha256(path: Path) -> str:
    """Return SHA-256 hex digest of a file streamed in 64KB chunks."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def move_to_recycle_bin(path: Path) -> bool:
    """Send a file safely to the Windows Recycle Bin using SHFileOperationW."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class _SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR),
                ("fFlags", wintypes.WORD),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR),
            ]

        FO_DELETE = 3
        FOF_ALLOWUNDO = 0x0040
        FOF_NOCONFIRMATION = 0x0010
        FOF_NOERRORUI = 0x0400
        FOF_SILENT = 0x0004
        flags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_SILENT

        target = str(path.resolve()) + "\0\0"
        op = _SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = FO_DELETE
        op.pFrom = target
        op.pTo = None
        op.fFlags = flags
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return res == 0 and not op.fAnyOperationsAborted
    except Exception:
        return False


class DownloadsCsvWatcher:
    """Background daemon polling Downloads for newly saved GCP Credits CSV exports."""

    def __init__(
        self,
        on_imported: Callable[[list[dict[str, Any]], Path, str], Any],
        watch_dir: Path | None = None,
        auto_cleanup: bool = True,
        initial_hash: str = "",
        poll_interval: float = 2.0,
        stable_wait: float = 0.5,
        skip_existing: bool = True,
        on_dir_status: Callable[[bool], None] | None = None,
    ) -> None:
        self._on_imported = on_imported
        self._on_dir_status = on_dir_status
        self.watch_dir = Path(watch_dir) if watch_dir is not None else (Path.home() / "Downloads")
        self._auto_cleanup = bool(auto_cleanup)
        self._skip_existing = bool(skip_existing)
        self._last_hash = str(initial_hash or "").strip()
        self._poll_interval = max(0.2, float(poll_interval))
        self._stable_wait = max(0.05, float(stable_wait))

        self._lock = threading.Lock()
        self._seen: set[tuple[str, int, int]] = set()
        self._dir_missing: bool | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def set_last_hash(self, digest: str) -> None:
        with self._lock:
            self._last_hash = str(digest or "").strip()

    def set_auto_cleanup(self, enabled: bool) -> None:
        with self._lock:
            self._auto_cleanup = bool(enabled)

    def _snapshot_existing(self) -> None:
        if not self.watch_dir.exists() or not self.watch_dir.is_dir():
            return
        try:
            with os.scandir(self.watch_dir) as it:
                for entry in it:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    low = entry.name.lower()
                    if not low.endswith(".csv") or any(low.endswith(s) for s in _TEMP_SUFFIXES):
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                        self._seen.add((entry.path, st.st_mtime_ns, st.st_size))
                    except OSError:
                        continue
        except OSError:
            pass

    def start(self) -> bool:
        if self.active:
            return False
        self._stop_event.clear()
        if self._skip_existing:
            self._snapshot_existing()
        self._thread = threading.Thread(target=self._loop, name="CsvDownloadsWatcher", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=1.5)

    def _loop(self) -> None:
        if not self._skip_existing:
            self._scan_once(latest_only=True)
        while not self._stop_event.wait(timeout=self._poll_interval):
            self._scan_once()

    def _scan_once(self, latest_only: bool = False) -> None:
        exists = self.watch_dir.exists() and self.watch_dir.is_dir()
        missing = not exists
        if self._dir_missing is None or missing != self._dir_missing:
            self._dir_missing = missing
            if self._on_dir_status is not None:
                try:
                    self._on_dir_status(exists)
                except Exception:
                    pass
        if not exists:
            return
        try:
            with os.scandir(self.watch_dir) as it:
                entries = list(it)
        except OSError:
            return

        candidates: list[tuple[int, str, os.stat_result]] = []
        for entry in entries:
            if self._stop_event.is_set():
                return
            low = entry.name.lower()
            if not low.endswith(".csv") or any(low.endswith(s) for s in _TEMP_SUFFIXES):
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                st1 = entry.stat(follow_symlinks=False)
            except OSError:
                continue

            if st1.st_size <= _MIN_CSV_BYTES or st1.st_size >= _MAX_CSV_BYTES:
                continue
            sig = (entry.path, st1.st_mtime_ns, st1.st_size)
            if sig in self._seen:
                continue
            candidates.append((st1.st_mtime_ns, entry.path, st1))

        # Initial scan of a newly chosen folder picks newest first; periodic polls process oldest first.
        candidates.sort(key=lambda c: (c[0], c[1]), reverse=latest_only)

        for idx, (_mtime, entry_path, st1) in enumerate(candidates):
            if self._stop_event.is_set():
                return

            if self._stop_event.wait(timeout=self._stable_wait):
                return
            path = Path(entry_path)
            try:
                st2 = path.stat()
            except OSError:
                continue
            if st2.st_size != st1.st_size or st2.st_mtime_ns != st1.st_mtime_ns:
                continue

            sig2 = (entry_path, st2.st_mtime_ns, st2.st_size)
            try:
                with path.open("rb") as f:
                    head = f.read(1024)
            except OSError:
                continue

            if not is_gcp_credits_csv_header(decode_csv_bytes(head)):
                self._seen.add(sig2)
                continue

            try:
                digest = file_sha256(path)
                with self._lock:
                    last_hash = self._last_hash
                    cleanup = self._auto_cleanup
                if digest and digest == last_hash:
                    self._seen.add(sig2)
                    if latest_only:
                        for _, rem_path, rem_st in candidates[idx + 1 :]:
                            self._seen.add((rem_path, rem_st.st_mtime_ns, rem_st.st_size))
                        return
                    continue
                raw_bytes = path.read_bytes()
                parsed = parse_gcp_credits_csv(decode_csv_bytes(raw_bytes))
            except Exception:
                self._seen.add(sig2)
                continue

            self._seen.add(sig2)
            succeeded = False
            try:
                result = self._on_imported(parsed, path, digest)
                if isinstance(result, dict):
                    succeeded = bool(result.get("ok"))
                elif result is None:
                    succeeded = True
                else:
                    succeeded = bool(result)
            except Exception:
                succeeded = False

            if succeeded:
                with self._lock:
                    self._last_hash = digest
                if cleanup:
                    move_to_recycle_bin(path)

            if latest_only:
                for _, rem_path, rem_st in candidates[idx + 1 :]:
                    self._seen.add((rem_path, rem_st.st_mtime_ns, rem_st.st_size))
                return

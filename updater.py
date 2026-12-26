"""Lightweight GitHub Releases update checker (notification only, never auto-installs)."""

from __future__ import annotations

import json
import re
import urllib.request
from typing import Any

from version import __version__

GITHUB_LATEST_RELEASE_API = "https://api.github.com/repos/daivdkim/gcp-credit-monitor/releases/latest"
GITHUB_RELEASES_URL = "https://github.com/daivdkim/gcp-credit-monitor/releases/latest"
ALLOWED_RELEASE_URL_PREFIX = "https://github.com/daivdkim/gcp-credit-monitor/"
UPDATE_CHECK_INTERVAL_SECONDS = 86400

_SEMVER_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:(-[0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


def parse_semver(version_str: str) -> tuple[int, int, int] | None:
    """Parse a semantic version string into (major, minor, patch) or None."""
    raw = str(version_str or "").strip()
    m = _SEMVER_RE.match(raw)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def _is_prerelease(version_str: str) -> bool:
    raw = str(version_str or "").strip()
    m = _SEMVER_RE.match(raw)
    return bool(m and m.group(4))


def is_newer_version(latest: str, current: str) -> bool:
    """Return True when latest is strictly newer than current (final > prerelease)."""
    latest_tuple = parse_semver(latest)
    current_tuple = parse_semver(current)
    if latest_tuple is None or current_tuple is None:
        return False
    if latest_tuple != current_tuple:
        return latest_tuple > current_tuple
    return _is_prerelease(current) and not _is_prerelease(latest)


def sanitize_release_url(url: str) -> str:
    """Allow only official repository URLs to prevent unsafe redirects."""
    raw = str(url or "").strip()
    if raw.startswith(ALLOWED_RELEASE_URL_PREFIX):
        return raw
    return GITHUB_RELEASES_URL


def fetch_latest_release(
    current_version: str = __version__,
    timeout: float = 5.0,
    api_url: str = GITHUB_LATEST_RELEASE_API,
) -> dict[str, Any] | None:
    """Fetch latest non-draft, non-prerelease GitHub release metadata. Returns None on any error."""
    try:
        req = urllib.request.Request(
            api_url,
            headers={
                "User-Agent": f"gcp-credit-monitor/{current_version}",
                "Accept": "application/vnd.github+json",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None
        if data.get("draft") or data.get("prerelease"):
            return None
        tag_name = str(data.get("tag_name") or "").strip()
        parsed = parse_semver(tag_name)
        if parsed is None or _is_prerelease(tag_name):
            return None
        latest_ver = f"{parsed[0]}.{parsed[1]}.{parsed[2]}"
        return {
            "version": latest_ver,
            "url": sanitize_release_url(str(data.get("html_url") or "")),
            "has_update": is_newer_version(latest_ver, current_version),
        }
    except Exception:
        return None

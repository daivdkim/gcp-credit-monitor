# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2026-12-25

### Added
- **Lightweight Desktop Widget** built on Edge WebView2 (`pywebview`) with `8px` DirectComposition per-pixel rounded corners and soft drop shadow on Windows 10/11.
- **BigQuery Billing Export Tracking**: auto-discovers `gcp_billing_export_v1_*` tables, calculates per-credit-ID `PROMOTION` deductions (avoiding double-counting `DISCOUNT` promos), and displays remaining balance, percentage, monthly net spend/budget, and today's usage.
- **Vertex AI Live Token & Cost Monitor**: polls Cloud Monitoring for today and last-1h `IN` / `OUT` / `CACHE` tokens and estimated costs (default 60s interval, free-tier clamped).
- **Credits List & Downloads Auto-Sync**: active credits card list, collapsible past credits (used/expired), safe archive-with-restore (`archived_remaining`), permanent delete confirmation, `Downloads` folder CSV watcher (2s poll, KR/EN header validation, SHA-256 deduplication, Recycle Bin auto-cleanup), drag-and-drop & `Ctrl+V` table paste, plus monthly renewal reminders and unregistered credit detection.
- **Standalone Windows Executable (`.exe`)**: PyInstaller single-file spec (`GCP-Credit-Monitor.spec`), build helper (`build_exe.ps1`), release workflow, and frozen-mode path support (`%LOCALAPPDATA%\GCPCreditMonitor` with portable `config.json` override and direct `.exe` startup registration).
- **Windows 10/11 Taskbar Strip**: native hybrid offscreen ClearType + `UpdateLayeredWindow` strip embedded left of TrafficMonitor with dynamic hover, tooltip, and right-click menu.
- **Pre-Warmed Owned Settings Popup**: instant open/close (`<50ms` save close), `GCP Connection` / `General` tabs, live connection tester, immediate toggle persistence (`locked`, `taskbar_mode`, `watch_downloads`, `language`), and startup registration.
- **Full Bilingual Support (`ko` / `en`)**: instant live language switching across main view, compact bar, credits list, settings popup, taskbar strip, system tray menu, and backend messages.
- **Open-Source Readiness**: Original trademark-safe Indigo Cloud Badge icon (`icons.py` pure Pillow, `gcp_icon.ico`, inline SVG), `version.py` (`--version`), MIT `LICENSE`, `requirements.txt`, `CONTRIBUTING.md`, GitHub Actions CI, English/Korean `README`s, and sanitized demo assets.

## Release Workflow

1. Record ongoing changes under `## [Unreleased]`.
2. Move items under a new `## [X.Y.Z] - YYYY-MM-DD` heading.
3. Update `__version__` in `version.py`.
4. Run verification checks:
   ```powershell
   python -m py_compile config.py csv_watcher.py gcp_client.py icons.py startup.py taskbar_band.py tray.py version.py widget.py tests\test_gcp_client.py
   python -m unittest discover -s tests -v
   python widget.py --smoke-test
   ```
5. Commit and tag:
   ```powershell
   git add -A
   git commit -m "release: vX.Y.Z"
   git tag -a vX.Y.Z -m "Release vX.Y.Z"
   git push --follow-tags
   ```
6. Create a GitHub Release from tag `vX.Y.Z` using the matching `CHANGELOG.md` notes.

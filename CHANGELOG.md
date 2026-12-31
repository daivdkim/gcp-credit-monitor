# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.2] - 2027-01-01

### Added
- **Monthly Credit Renewal Alerts (Tray & Taskbar)**: added a 1-time Windows toast notification via `pystray` (`renewal_reminder.notified_date` persisted in `config.json`), a subtle orange notification dot on the taskbar strip icon, a tooltip reminder line, and a dynamic `Get Credits CSV (Renewal) ↗` entry in both tray and taskbar right-click menus when renewal is due.
- **Vertex AI Quotas Link**: added `build_console_url(cfg, page="quotas")` (`project` + `authuser`, auto-derived from `bq_table` when `project_id` is empty), a compact `Quotas ↗` / `한도 ↗` button in the Vertex AI header, and matching tray/taskbar right-click menu items.

### Improved
- **96-DPI ClearType Sharpness**: switched Korean fallback from unhinted CFF `Noto Sans KR` to ClearType-hinted `Malgun Gothic` (`ui/tokens.css`), restored `-webkit-font-smoothing: auto`, converted fractional weights (`450`–`650`) to clean integers (`500`/`600`/`700`), strengthened secondary/link contrast (`#45464E` / `#2B2C32` / `#4550C4`), and bumped small labels and links to `12px` (`11.5px` footer).

## [1.2.1] - 2026-12-29

### Fixed
- **Installer UTF-16 LE Startup Entry Reading**: `installer/GCPCreditMonitor.iss` `ExtractStartupTarget` now detects the UTF-16 LE BOM (`FF FE`) and reads `GCPCreditWidget.vbs` in Unicode mode via `Scripting.FileSystemObject.OpenTextFile(..., 1, False, -1)` so paths written by `startup.py` (including Korean usernames/folders) are parsed reliably, while preserving UTF-8 and ANSI/CP949 compatibility via `LoadStringsFromFile`.

### Changed
- **Installer Startup Prompt Default**: changed the prompt asking whether to point an existing startup `.exe` entry to the newly installed executable to default to **Yes** (`MB_DEFBUTTON1`). Uninstall settings deletion still defaults to **Keep** (`MB_DEFBUTTON2`).

## [1.2.0] - 2026-12-26

### Added
- **Update Notifications (GitHub Releases)**: added lightweight release checker (`updater.py`) checking `releases/latest` at startup (4s delay) and every 24h — ignores drafts, prereleases, and offline errors, validates official repository URLs, and never auto-installs.
- **Main Widget Banner & Settings Toggle**: added a slim 1-line top update banner (`Download ↗` / `×` dismiss), Settings footer update link, and `Settings → General → Check for updates` toggle (`SETTINGS_CARD_HEIGHT` bumped to `626px` to fit cleanly in EN/KO).
- **Tray & Taskbar Integration**: added a 1-time native Windows notification via `pystray`, a subtle orange notification dot on the taskbar strip icon (0px layout change), a tooltip update line, and dynamic `Download Update (vX.Y.Z) ↗` entries in both the system tray and taskbar strip right-click menus.

### Changed
- **Isolated Smoke Test Storage**: `widget.py --smoke-test` now uses a temporary WebView2 storage directory cleaned up on exit, allowing smoke tests to run safely alongside an active widget.

## [1.1.2] - 2026-12-26

### Added
- **Windows Installer (`setup.exe`)**: added Inno Setup 6 installer (`installer/GCPCreditMonitor.iss`) and packaging script (`scripts/package-installer.ps1`) with per-user fixed path (`%LOCALAPPDATA%\Programs\GCPCreditMonitor`, no admin prompt, 64-bit Windows 10+), bilingual EN/KO UI, branded Indigo Cloud wizard graphics, running-instance mutex guard, safe startup-entry update prompt, upgrade settings preservation, and safe uninstall prompt (defaults to Keep; never deletes service account key files).
- **PE Version Metadata & In-App Version Display**: embedded `VSVersionInfo` (`FileVersion`, `ProductVersion`, `ProductName`) from `version.py` into `GCP-Credit-Monitor.exe` and added subtle version labels in the Settings footer and system tray menu header.

### Changed
- **Installation Docs**: updated `README.md` and `README.ko.md` to list `setup.exe` first, standalone `GCP-Credit-Monitor.exe` second (preserving `releases/latest/download/GCP-Credit-Monitor.exe`), and Python source third, including SmartScreen notes.

## [1.1.1] - 2026-12-26

### Changed
- **Release Workflow Cleanup**: removed the dead `if: github.event_name == 'release'` upload step from `.github/workflows/release.yml` so manual dispatch runs unit tests, PyInstaller build, archive TOC audit, and uploads the EXE as a workflow artifact cleanly.

### Fixed
- **Latest-Only Initial CSV Folder Scan**: when selecting a new custom watch folder containing multiple GCP Credits CSV files, only the most recently modified valid CSV is imported (and recycled on success); older CSVs are left untouched so they never overwrite newer balances.
- **Missing Watch Folder Alert**: added live missing-folder detection (`watch_dir_missing`) showing a red warning banner inside both Settings → General and the Credits List view (clickable to open Settings).
- **Dead Code Removal**: removed unused `detect_system_language()` helper and its unused `ctypes`/`locale` imports from `config.py`.

## [1.1.0] - 2026-12-26

### Added
- **Multi-Currency Support (`auto`, `KRW`, `USD`, `EUR`, `JPY`, `GBP`)**: auto-detects account currency from BigQuery billing data and downloaded GCP credits CSVs (with a currency selector in Settings and dynamic budget symbol). Vertex AI estimated costs stay in USD when appropriate instead of applying the KRW FX rate.
- **Custom CSV Auto-Sync Watch Folder (`csv_sync.watch_dir`)**: collapsible 1-line folder path bar directly under the `Auto-sync CSV` toggle in Settings → General (`Change` / `Default` buttons, immediate live watcher switching).
- **Locale-Matched 2× Retina Screenshots**: updated English README screenshots to USD (`$`) and added a matching Korean KRW (`₩`) taskbar strip preview.

### Changed
- **English Default on First Launch**: fresh installs without `config.json` now start cleanly in English (`$`), with instant live switching to Korean (`₩`) in Settings. Existing saved configs keep their chosen language.
- **Simplified Taskbar Right-Click Menu**: removed the redundant `Hide Taskbar Strip` item (already toggled inside Settings → General).
- **Settings Popup Height**: increased from `560px` to `592px` so the expanded CSV watch folder bar fits cleanly without scrolling in both Korean and English.

### Fixed
- **Tray → Settings Focus**: opening Settings while the widget is hidden in the system tray no longer resurfaces the main widget; Settings opens standalone centered in the work area.
- **Safe CSV Auto-Cleanup**: `DownloadsCsvWatcher` now updates its SHA-256 hash and sends processed CSV files to the Recycle Bin **strictly after a successful import**.
- **System Tray Icon**: removed the redundant white squircle frame and duplicate bottom-right status dot so the tray shows the clean full-bleed Indigo Cloud Badge with a single dynamic status pip.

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

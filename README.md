# GCP Credit Monitor

**English** | [한국어](README.ko.md)

[![Version](https://img.shields.io/badge/version-1.0.0-5E6AD2.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-4CB782.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0078D6.svg)](https://www.microsoft.com/windows)

A lightweight Windows desktop widget for tracking **Google Cloud (GCP) credit balances** via BigQuery Billing Export and **live Vertex AI token usage / estimated cost** via Cloud Monitoring — with zero extra cloud cost, no console window, and a native ClearType taskbar strip.

<p align="center">
  <img src="docs/screenshot-main-en.png" alt="GCP Credit Monitor (English)" width="428" />
</p>
<p align="center">
  <img src="docs/screenshot-taskbar-en.png" alt="Windows Taskbar Strip Preview" width="240" />
</p>

## Installing / Getting Started

### Prerequisites
- Windows 10 or Windows 11 (Microsoft Edge WebView2 Runtime is pre-installed on modern Windows)
- Python 3.11+ (with `pythonw.exe` or `pyw.exe`)

### Quick Start

```powershell
git clone https://github.com/daivdkim/gcp-credit-monitor.git
cd gcp-credit-monitor
pip install -r requirements.txt
```

Launch the widget without a console window:

```powershell
.\start_widget.vbs
```

Or run with live debug output:

```powershell
.\launch_debug.bat
```

Check installed version:

```powershell
python widget.py --version
# gcp-credit-monitor 1.0.0
```

On first launch without a service account key, the widget starts in **DEMO** mode so you can explore the interface immediately.

## Initial Configuration

Follow these one-time steps to connect your GCP account within the **free tier ($0 extra cost)**:

### 1. Enable BigQuery Billing Export
1. Open **Google Cloud Console → Billing → Billing export**.
2. Under **Standard usage cost**, click **Edit settings**, select a project and dataset (e.g., `billing_export`, region `asia-northeast3`), and save.
3. Once BigQuery creates `gcp_billing_export_v1_XXXXXX_XXXXXX_XXXXXX`, the widget detects it automatically.

### 2. Create a Service Account & Assign 3 IAM Roles
1. Go to **IAM & Admin → Service Accounts** and create a service account.
2. Grant these **3 read-only/job roles** on the project:
   - **BigQuery Data Viewer** (`roles/bigquery.dataViewer`)
   - **BigQuery Job User** (`roles/bigquery.jobUser`)
   - **Monitoring Viewer** (`roles/monitoring.viewer`)
3. Enable both **`BigQuery API`** and **`Cloud Monitoring API`**.
4. Create and download a **JSON key** to a safe local path (never commit it).

### 3. Connect Inside the Widget
1. Click the **Settings** button in the top-right toolbar.
2. In **GCP Connection**, browse for your JSON key, enter your **Dataset**, and click **Test Connection**.
3. Click **Save & Refresh**.
4. Open **List N › → Get CSV in GCP Console**, download the credits CSV, and the widget automatically imports it from `~/Downloads` (and moves the processed CSV to the Recycle Bin).

## Developing

```powershell
git clone https://github.com/daivdkim/gcp-credit-monitor.git
cd gcp-credit-monitor
pip install -r requirements.txt
```

Run syntax checks, unit tests, and the WebView2 UI smoke test:

```powershell
python -m py_compile config.py csv_watcher.py gcp_client.py icons.py startup.py taskbar_band.py tray.py version.py widget.py tests\test_gcp_client.py
python -m unittest discover -s tests -v
python widget.py --smoke-test
```

### Architecture Overview
| File | Responsibility |
| :--- | :--- |
| `widget.py` | `pywebview` (Edge WebView2) host, `WidgetApi` JS bridge, DirectComposition glass corners, scheduler |
| `ui/index.html` / `ui/tokens.css` | Minimal light UI, live `ko`/`en` i18n, credits list, pre-warmed Settings popup |
| `gcp_client.py` | Pure-Python RS256 OAuth2 JWT auth, BigQuery & Cloud Monitoring REST client, CSV parser |
| `csv_watcher.py` | `~/Downloads` 2s poller, KR/EN header validation, SHA-256 deduplication, Recycle Bin cleanup |
| `taskbar_band.py` | Native Win32 taskbar strip (hybrid offscreen ClearType + `UpdateLayeredWindow`) |
| `tray.py` / `icons.py` | Original Indigo Cloud Badge icon renderer (pure Pillow) and dynamic bilingual `pystray` tray menu |
| `config.py` / `startup.py` | Config validation/clamping, atomic writes, Windows startup registration, single-instance mutex |
| `version.py` | Single source of truth for `__version__` |

## Features

- **Credit Balance Tracking (BigQuery)** — Auto-detects `gcp_billing_export_v1_*` tables and computes per-credit-ID `PROMOTION` deductions (preventing double-deduction from `DISCOUNT` promos).
- **Live Vertex AI Token & Cost Monitor (Cloud Monitoring)** — Tracks today & last-1h `IN` / `OUT` / `CACHE` tokens and per-model estimated costs every 60s.
- **Credits List & Semi-Automated CSV Sync** — Active & past credits list, safe archive/restore, drag-and-drop & `Ctrl+V` table paste, `~/Downloads` auto-watcher, monthly renewal reminders, and unregistered credit detection.
- **Native Taskbar Strip & System Tray** — Crisp ClearType Windows taskbar strip with hover highlight, tooltip, and right-click menu.
- **Clean Desktop UX** — `8px` DirectComposition rounded corners with soft drop shadow on Windows 10/11, compact bar mode, position lock with clickable padlock badge, always-on-top pin, opacity slider, and instant-closing Settings popup (`~50ms`).
- **Bilingual UI (`ko` / `en`)** — Instant live switching across all views, taskbar strip, tray menu, and backend messages.
- **Free-Tier Guardrails** — BigQuery interval clamped to `>= 5 min` (default `15 min`), Monitoring interval `>= 60 s` (default `60 s`), `maximumBytesBilled = 100 MB` per query, date-partitioned scanning (~3% of the 1 TiB monthly free tier).

## Configuration

Settings are persisted locally in `config.json` (gitignored; copy from [`config.example.json`](config.example.json)).

| Key | Type | Default | Notes |
| :--- | :--- | :--- | :--- |
| `service_account_path` | `string` | `""` | Path to GCP Service Account JSON key (empty = DEMO mode) |
| `project_id` | `string` | `""` | Optional override (auto-read from JSON key) |
| `bq_dataset` | `string` | `"billing_export"` | BigQuery billing export dataset |
| `bq_table` | `string` | `""` | Auto-detected when empty (`project.dataset.gcp_billing_export_v1_*`) |
| `bq_location` | `string` | `""` | BigQuery dataset region (e.g., `asia-northeast3`) |
| `console_authuser` | `string` | `""` | Optional Google account email/index for `?authuser=` console links |
| `language` | `"ko" \| "en"` | `"ko"` | Live UI, taskbar, tray, and message language |
| `bq_refresh_minutes` | `int` | `15` | Clamped to `5..1440` |
| `monitoring_enabled` | `bool` | `true` | Enable/disable Vertex AI Cloud Monitoring polling |
| `monitoring_refresh_seconds` | `int` | `60` | Clamped to `60..3600` |
| `usd_to_krw` | `float` | `1450.0` | Exchange rate used for estimated token cost display |
| `window.opacity` | `float` | `1.0` | Clamped to `0.35..1.0` |
| `window.locked` | `bool` | `false` | Locks widget dragging across all views |
| `window.taskbar_mode` | `bool` | `true` | Shows native Windows taskbar strip |
| `csv_sync.watch_downloads` | `bool` | `true` | Auto-imports GCP Credits CSV from `~/Downloads` |
| `csv_sync.auto_cleanup` | `bool` | `true` | Sends imported CSV files to the Recycle Bin |

> Optional local fonts (`ui/fonts/InterVariable.woff2`, `ui/fonts/BerkeleyMonoVariable.woff2`) are gitignored; if absent, the widget cleanly falls back to system fonts (`Noto Sans KR`, `Segoe UI`, `Cascadia Mono`).

## Versioning & Releases

This project follows [Semantic Versioning](https://semver.org/) and documents every release in [CHANGELOG.md](CHANGELOG.md).

1. Update `[Unreleased]` → `[X.Y.Z] - YYYY-MM-DD` in `CHANGELOG.md`.
2. Bump `__version__` in `version.py`.
3. Commit, tag, and push:
   ```powershell
   git add -A
   git commit -m "release: vX.Y.Z"
   git tag -a vX.Y.Z -m "Release vX.Y.Z"
   git push --follow-tags
   ```

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## Licensing

The code in this project is licensed under the **MIT License** — see [LICENSE](LICENSE) for details.

*This project is an independent open-source tool and is not affiliated with, endorsed by, or sponsored by Google LLC or Google Cloud.*

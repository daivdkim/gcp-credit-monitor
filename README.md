# GCP Credit Monitor

**English** | [한국어](README.ko.md)

[![Version](https://img.shields.io/badge/version-1.2.0-5E6AD2.svg)](CHANGELOG.md)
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

### Option 1: Windows Installer (`setup.exe` · Recommended)

1. Download **`GCP-Credit-Monitor-v1.2.0-setup.exe`** from the [Releases page](https://github.com/daivdkim/gcp-credit-monitor/releases/latest).
2. Double-click the installer to install for your user account (no administrator rights required, fixed location `%LOCALAPPDATA%\Programs\GCPCreditMonitor`, 64-bit Windows 10/11).
   - If Windows SmartScreen appears, click **`More info` → `Run anyway`** (this unsigned open-source build is compiled directly from this repository).
   - Creates a **Start Menu** shortcut by default, with optional **Desktop** shortcut and **Launch on finish** checkboxes.
   - Upgrading by running a newer installer preserves your settings and data.
   - Uninstalling asks whether to remove `config.json` and cache (default: **Keep**) and never deletes service account key files.

### Option 2: Standalone `.exe` (No Installer · Portable-Friendly)

1. **[Download latest GCP-Credit-Monitor.exe](https://github.com/daivdkim/gcp-credit-monitor/releases/latest/download/GCP-Credit-Monitor.exe)** (or visit the [Releases page](https://github.com/daivdkim/gcp-credit-monitor/releases/latest)).
2. Double-click **`GCP-Credit-Monitor.exe`** to launch.
   - If Windows SmartScreen appears, click **`More info` → `Run anyway`** (this unsigned open-source build is compiled directly from this repository).
   - Without a key connected, it opens in **DEMO** mode so you can explore the UI right away.
   - Settings (`config.json`) and WebView cache are stored in **`%LOCALAPPDATA%\GCPCreditMonitor`**.  
     *(For portable mode, place a `config.json` file next to the `.exe` and data will stay in that folder.)*

### Option 3: Run from Source (Developers · Python 3.11+)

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
# gcp-credit-monitor 1.2.0
```

## Initial Configuration (Free Tier · Direct Links)

Follow these one-time steps using the direct Google Cloud Console links below:

### Step 1: Enable BigQuery Billing Export
1. Open the **[BigQuery Console](https://console.cloud.google.com/bigquery)** and create a dataset (e.g., `billing_export`, region `asia-northeast3`).
2. Open **[Billing → Billing export](https://console.cloud.google.com/billing/export)**.
3. Under **Standard usage cost**, click **Edit settings**, select your project and dataset, and save.
4. Once BigQuery creates `gcp_billing_export_v1_XXXXXX_XXXXXX_XXXXXX`, the widget detects it automatically.

### Step 2: Create a Service Account, Grant 3 Roles & Enable 2 APIs
1. Open **[IAM & Admin → Service Accounts](https://console.cloud.google.com/iam-admin/serviceaccounts)** and create a service account.
   - Open it → **Keys** tab → **Add key → Create new key → JSON** and save the file to a safe local folder *(never commit or share it)*.
2. Open **[IAM & Admin → IAM](https://console.cloud.google.com/iam-admin/iam)**, click **Grant access**, and assign these **3 roles** to the service account:
   - **BigQuery Data Viewer** (`roles/bigquery.dataViewer`)
   - **BigQuery Job User** (`roles/bigquery.jobUser`)
   - **Monitoring Viewer** (`roles/monitoring.viewer`)
3. Open both API pages below and click **Enable**:
   - **[Enable BigQuery API](https://console.cloud.google.com/apis/library/bigquery.googleapis.com)**
   - **[Enable Cloud Monitoring API](https://console.cloud.google.com/apis/library/monitoring.googleapis.com)**

### Step 3: Connect Inside the Widget
1. Click the **Settings** button in the top-right toolbar.
2. In **GCP Connection**, browse for your JSON key, enter your **Dataset** (e.g., `billing_export`), and click **Test Connection**.
3. Click **Save & Refresh**.

## One-Click Credit Sync (How It Works)

> **Why download a CSV?**  
> Google Cloud does not provide an API that returns remaining credit balances or expiration dates. You only need to grab the credit list **once at the start** (and once when a new monthly credit arrives). After that, daily deductions are tracked automatically via BigQuery.

**Just 2 clicks — no manual file picking:**
1. In the widget, click **`List N ›` → `Get CSV in GCP Console`** (or open **[Billing → Credits](https://console.cloud.google.com/billing/credits)** directly).
2. Click **Download CSV** on that page — **that's it.**
3. The widget watches your `Downloads` folder (or any custom folder set under **`Settings → General → Auto-sync CSV`**), automatically imports the updated balances & expiry dates within ~2 seconds, and sends the used CSV file to the Recycle Bin **only after a successful import**.

**Other easy ways:**
- **Drag and drop** any GCP credits CSV onto the Credits window, or
- Copy the credit table in GCP Console and press **`Ctrl+V`** inside the widget.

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

Build the standalone Windows executable and Inno Setup 6 installer locally:

```powershell
.\build_exe.ps1
# Output: dist\GCP-Credit-Monitor.exe

.\scripts\package-installer.ps1
# Output: dist\GCP-Credit-Monitor-vX.Y.Z-setup.exe
```

### Architecture Overview
| File | Responsibility |
| :--- | :--- |
| `widget.py` | `pywebview` (Edge WebView2) host, `WidgetApi` JS bridge, DirectComposition glass corners, scheduler |
| `ui/index.html` / `ui/tokens.css` | Minimal light UI, live `ko`/`en` i18n, credits list, pre-warmed Settings popup |
| `gcp_client.py` | Pure-Python RS256 OAuth2 JWT auth, BigQuery & Cloud Monitoring REST client, CSV parser |
| `csv_watcher.py` | Configurable watch folder 2s poller, KR/EN header validation, SHA-256 deduplication, success-only Recycle Bin cleanup |
| `taskbar_band.py` | Native Win32 taskbar strip (hybrid offscreen ClearType + `UpdateLayeredWindow`) |
| `tray.py` / `icons.py` | Original Indigo Cloud Badge icon renderer (pure Pillow) and dynamic bilingual `pystray` tray menu |
| `config.py` / `startup.py` | Config validation/path resolution (source & `.exe`), atomic writes, Windows startup registration, single-instance mutex |
| `GCP-Credit-Monitor.spec` / `build_exe.ps1` | PyInstaller single-file `.exe` spec and build script |
| `installer/GCPCreditMonitor.iss` / `scripts/package-installer.ps1` | Inno Setup 6 installer script and packaging script (SHA-256 + file audit) |
| `updater.py` | Lightweight GitHub Releases update checker (offline-safe, URL-allowlisted, never auto-installs) |
| `version.py` | Single source of truth for `__version__` |

## Features

- **Multi-Currency Support (`auto`, `KRW`, `USD`, `EUR`, `JPY`, `GBP`)** — Auto-detects currency from BigQuery billing data and downloaded GCP credits CSVs (formatting `KRW`/`JPY` with 0 decimals and `USD`/`EUR`/`GBP` with 2 decimals).
- **Credit Balance Tracking (BigQuery)** — Auto-detects `gcp_billing_export_v1_*` tables and computes per-credit-ID `PROMOTION` deductions (preventing double-deduction from `DISCOUNT` promos).
- **Live Vertex AI Token & Cost Monitor (Cloud Monitoring)** — Tracks today & last-1h `IN` / `OUT` / `CACHE` tokens and per-model estimated costs every 60s (kept in USD for non-KRW accounts).
- **Credits List & Folder Auto-Sync** — Just download the CSV from GCP Console into `Downloads` (or any custom folder picked in Settings) and the widget imports it automatically and moves it to the Recycle Bin **only on success**, plus drag-and-drop, `Ctrl+V` table paste, safe archive/restore, and monthly renewal reminders.
- **Native Taskbar Strip & System Tray** — Crisp ClearType Windows taskbar strip with hover highlight, tooltip, clean right-click menu, standalone tray Settings popup (keeps hidden main widget hidden), and full-bleed Indigo Cloud Badge tray icon.
- **Clean Desktop UX** — `8px` DirectComposition rounded corners with soft drop shadow on Windows 10/11, compact bar mode, position lock with clickable padlock badge, always-on-top pin, opacity slider, and instant-closing Settings popup (`~50ms`).
- **Bilingual UI (`ko` / `en`)** — Starts in English (`$`) on first launch with instant live switching to Korean (`₩`) across all views, taskbar strip, tray menu, and backend messages.
- **Update Notifications** — Quietly checks GitHub Releases once a day with a slim dismissible banner, Settings footer link, 1-time Windows toast, subtle taskbar dot + tooltip line, and tray/taskbar right-click download shortcut (never auto-installs; toggleable in Settings).
- **Free-Tier Guardrails** — BigQuery interval clamped to `>= 5 min` (default `15 min`), Monitoring interval `>= 60 s` (default `60 s`), `maximumBytesBilled = 100 MB` per query, date-partitioned scanning (~3% of the 1 TiB monthly free tier).

## Configuration

Settings are persisted locally in `config.json` (project folder when running from source, `%LOCALAPPDATA%\GCPCreditMonitor` for the `.exe`; copy from [`config.example.json`](config.example.json)).

| Key | Type | Default | Notes |
| :--- | :--- | :--- | :--- |
| `service_account_path` | `string` | `""` | Path to GCP Service Account JSON key (empty = DEMO mode) |
| `project_id` | `string` | `""` | Optional override (auto-read from JSON key) |
| `bq_dataset` | `string` | `"billing_export"` | BigQuery billing export dataset |
| `bq_table` | `string` | `""` | Auto-detected when empty (`project.dataset.gcp_billing_export_v1_*`) |
| `bq_location` | `string` | `""` | BigQuery dataset region (e.g., `asia-northeast3`) |
| `console_authuser` | `string` | `""` | Optional Google account email/index for `?authuser=` console links |
| `language` | `"ko" \| "en"` | `"en"` | First launch defaults to English; switch live to Korean in Settings |
| `currency` | `"auto" \| "KRW" \| "USD" \| "EUR" \| "JPY" \| "GBP"` | `"auto"` | Auto-detects from BigQuery/CSV (defaults to `USD` in EN / `KRW` in KO DEMO) |
| `bq_refresh_minutes` | `int` | `15` | Clamped to `5..1440` |
| `monitoring_enabled` | `bool` | `true` | Enable/disable Vertex AI Cloud Monitoring polling |
| `monitoring_refresh_seconds` | `int` | `60` | Clamped to `60..3600` |
| `usd_to_krw` | `float` | `1450.0` | Exchange rate used for estimated token cost display |
| `window.opacity` | `float` | `1.0` | Clamped to `0.35..1.0` |
| `window.locked` | `bool` | `false` | Locks widget dragging across all views |
| `window.taskbar_mode` | `bool` | `true` | Shows native Windows taskbar strip |
| `csv_sync.watch_downloads` | `bool` | `true` | Auto-imports GCP Credits CSV from the watch folder |
| `csv_sync.watch_dir` | `string` | `""` | Custom CSV watch folder path (empty = `~/Downloads`) |
| `csv_sync.auto_cleanup` | `bool` | `true` | Sends imported CSV files to the Recycle Bin |
| `update_check.enabled` | `bool` | `true` | Checks GitHub Releases for newer versions (notification only) |

> Optional local fonts (`ui/fonts/InterVariable.woff2`, `ui/fonts/BerkeleyMonoVariable.woff2`) are excluded from the repository and `.exe`; if absent, the widget cleanly falls back to system fonts (`Noto Sans KR`, `Segoe UI`, `Cascadia Mono`).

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

# GCP 크레딧 모니터 (GCP Credit Monitor)

[English](README.md) | **한국어**

[![Version](https://img.shields.io/badge/version-1.2.0-5E6AD2.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-4CB782.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0078D6.svg)](https://www.microsoft.com/windows)

BigQuery 결제 내보내기로 **Google Cloud(GCP) 크레딧 잔액**을, Cloud Monitoring으로 **Vertex AI 실시간 토큰 사용량·추정 비용**을 무료 한도 내에서 추적하는 초경량 Windows 데스크톱 위젯입니다. 콘솔 창 없이 실행되며, ClearType 작업 표시줄 스트립과 한국어/영어 실시간 전환을 지원합니다.

<p align="center">
  <img src="docs/screenshot-main-ko.png" alt="GCP 크레딧 모니터 (한국어)" width="428" />
</p>
<p align="center">
  <img src="docs/screenshot-taskbar-ko.png" alt="Windows 작업 표시줄 스트립 미리보기" width="240" />
</p>

## 설치 및 시작하기

### 방법 1: 설치 프로그램(`setup.exe`)으로 설치 (일반 사용자 추천)

1. [Releases 페이지](https://github.com/daivdkim/gcp-credit-monitor/releases/latest)에서 **`GCP-Credit-Monitor-v1.2.0-setup.exe`** 를 내려받습니다.
2. 설치 파일을 더블클릭하면 관리자 권한 없이 현재 사용자 계정의 `%LOCALAPPDATA%\Programs\GCPCreditMonitor` 경로에 설치됩니다(64비트 Windows 10/11 전용).
   - Windows SmartScreen 경고가 뜨면 **`추가 정보` → `실행`** 을 눌러 주세요. (오픈소스 무료 배포 파일이라 코드 서명이 없습니다.)
   - **시작 메뉴** 바로가기는 기본으로 만들어지며, **바탕화면 바로가기**와 **설치 후 바로 실행**은 선택할 수 있습니다.
   - 새 버전 설치 파일로 덮어 설치해도 설정과 데이터는 그대로 유지됩니다.
   - 삭제할 때는 설정(`config.json`)과 캐시 삭제 여부를 물어보며 기본값은 **남기기**입니다. 서비스 계정 키 파일은 어떤 경우에도 삭제하지 않습니다.

### 방법 2: 단일 실행 파일(`.exe`) 바로 받기 (설치 없이 실행 · 포터블 지원)

1. **[최신 GCP-Credit-Monitor.exe 바로 다운로드](https://github.com/daivdkim/gcp-credit-monitor/releases/latest/download/GCP-Credit-Monitor.exe)** (또는 [Releases 페이지](https://github.com/daivdkim/gcp-credit-monitor/releases/latest)에서 받기)
2. 받은 **`GCP-Credit-Monitor.exe`** 를 더블클릭하면 바로 실행됩니다.
   - Windows SmartScreen 경고가 뜨면 **`추가 정보` → `실행`** 을 눌러 주세요. (오픈소스 무료 배포 파일이라 코드 서명이 없습니다.)
   - 첫 실행 시 **DEMO** 모드로 열리므로, 계정 연결 전에 화면과 기능을 먼저 둘러볼 수 있습니다.
   - 설정 파일(`config.json`)과 캐시는 **`%LOCALAPPDATA%\GCPCreditMonitor`** 에 자동 저장됩니다.  
     *(포터블로 쓰고 싶다면 `.exe` 옆에 빈 `config.json` 파일을 두면 그 폴더에 저장됩니다.)*

### 방법 3: Python 소스로 실행 (개발자용 · Python 3.11+)

```powershell
git clone https://github.com/daivdkim/gcp-credit-monitor.git
cd gcp-credit-monitor
pip install -r requirements.txt
```

콘솔 창 없이 위젯 실행:

```powershell
.\start_widget.vbs
```

디버그 로그와 함께 실행:

```powershell
.\launch_debug.bat
```

현재 버전 확인:

```powershell
python widget.py --version
# gcp-credit-monitor 1.2.0
```

## 초기 설정 (추가 요금 ₩0 · 링크 바로가기)

무료 한도 내에서 계정을 연결하는 1회 설정입니다. 아래 링크를 순서대로 열어 진행하면 됩니다.

### 1단계: BigQuery 결제 내보내기 켜기
1. **[BigQuery 콘솔](https://console.cloud.google.com/bigquery)** 을 열어 데이터세트(예: `billing_export`, 리전 `asia-northeast3`)를 만듭니다.
2. **[결제 → 결제 내보내기](https://console.cloud.google.com/billing/export)** 로 이동합니다.
3. **표준 사용량 비용** 항목에서 **설정 수정**을 눌러 방금 만든 프로젝트와 데이터세트를 선택하고 저장합니다.
4. 잠시 후 `gcp_billing_export_v1_XXXXXX_XXXXXX_XXXXXX` 테이블이 생성되면 위젯이 자동으로 찾습니다.

### 2단계: 서비스 계정 만들기 · 권한 3개 · API 2개 켜기
1. **[IAM 및 관리자 → 서비스 계정](https://console.cloud.google.com/iam-admin/serviceaccounts)** 에서 새 서비스 계정을 만듭니다.
   - 만든 계정을 클릭 → **키** 탭 → **키 추가 → 새 키 만들기 → JSON** 으로 키 파일을 내려받아 안전한 폴더에 저장하세요. *(GitHub 등에 절대 올리지 마세요.)*
2. **[IAM 및 관리자 → IAM](https://console.cloud.google.com/iam-admin/iam)** 에서 **액세스 권한 부여**를 눌러 방금 만든 서비스 계정 이메일에 아래 **3개 역할**을 부여합니다.
   - **BigQuery 데이터 뷰어** (`roles/bigquery.dataViewer`)
   - **BigQuery 작업 사용자** (`roles/bigquery.jobUser`)
   - **모니터링 뷰어** (`roles/monitoring.viewer`)
3. 아래 API 두 개를 각각 열어 **`사용`** 버튼을 누릅니다.
   - **[BigQuery API 사용 설정](https://console.cloud.google.com/apis/library/bigquery.googleapis.com)**
   - **[Cloud Monitoring API 사용 설정](https://console.cloud.google.com/apis/library/monitoring.googleapis.com)**

### 3단계: 위젯에 연결하기
1. 위젯 우상단 **설정** 버튼을 엽니다.
2. **GCP 연결** 탭에서 **찾아보기**로 JSON 키 파일을 선택하고, **데이터세트**(예: `billing_export`)를 입력한 뒤 **연결 테스트**를 누릅니다.
3. 정상 확인 후 **저장 & 새로고침**을 누릅니다.

## 크레딧 목록 자동 가져오기 (클릭 2번으로 끝)

> **왜 CSV를 받아야 하나요?**  
> Google Cloud에는 **"크레딧이 얼마 남았고 언제 만료되는지"** 알려주는 API가 없습니다. 그래서 **처음 1번**(그리고 매달 새 크레딧이 들어올 때)만 크레딧 목록을 내려받으면, **매일 쓰는 금액은 BigQuery에서 자동으로 차감 계산**됩니다.

**사용 방법 (파일을 직접 고를 필요 없음):**
1. 위젯에서 **`목록 N ›` → `GCP 콘솔에서 CSV 받기`** 를 클릭합니다. *(또는 **[결제 → 크레딧](https://console.cloud.google.com/billing/credits)** 직접 이동)*
2. 열린 페이지에서 **`CSV 다운로드`** 버튼만 누르면 **끝입니다.**
3. 위젯이 `다운로드` 폴더(또는 **`설정 → 일반 → CSV 자동 반영`** 에서 지정한 폴더)를 지켜보고 있다가 **약 2초 안에 새 잔액과 만료일을 자동 반영**하고, **반영에 성공했을 때만** 다 쓴 CSV 파일을 **휴지통으로 깔끔하게 정리**해 줍니다.

**다른 방법도 가능합니다:**
- 크레딧 목록 창으로 CSV 파일을 **드래그 앤 드롭**하거나,
- GCP 콘솔의 크레딧 표를 마우스로 드래그해 복사한 뒤 위젯에서 **`Ctrl+V`** 해도 바로 반영됩니다.

## 개발 및 테스트

```powershell
git clone https://github.com/daivdkim/gcp-credit-monitor.git
cd gcp-credit-monitor
pip install -r requirements.txt
```

문법 검사, 단위 테스트, WebView2 UI 스모크 테스트 실행:

```powershell
python -m py_compile config.py csv_watcher.py gcp_client.py icons.py startup.py taskbar_band.py tray.py version.py widget.py tests\test_gcp_client.py
python -m unittest discover -s tests -v
python widget.py --smoke-test
```

단독 실행 파일(`.exe`) 및 Inno Setup 6 설치 파일 직접 빌드:

```powershell
.\build_exe.ps1
# 출력: dist\GCP-Credit-Monitor.exe

.\scripts\package-installer.ps1
# 출력: dist\GCP-Credit-Monitor-vX.Y.Z-setup.exe
```

### 파일 구성
| 파일 | 역할 |
| :--- | :--- |
| `widget.py` | `pywebview` (Edge WebView2) 호스트, `WidgetApi` JS 브리지, DirectComposition 라운드 창, 스케줄러 |
| `ui/index.html` / `ui/tokens.css` | 미니멀 라이트 UI, 한/영 실시간 전환, 크레딧 목록, 사전 워밍 설정 팝업 |
| `gcp_client.py` | 순수 Python RS256 OAuth2 JWT 인증, BigQuery/Cloud Monitoring REST 클라이언트, CSV 파서 |
| `csv_watcher.py` | 사용자 지정 감시 폴더 2초 감시, 한/영 헤더 검증, SHA-256 중복 방지, 성공 시에만 휴지통 정리 |
| `taskbar_band.py` | 네이티브 Win32 작업 표시줄 스트립 (오프스크린 ClearType + `UpdateLayeredWindow`) |
| `tray.py` / `icons.py` | 오리지널 인디고 클라우드 배지 아이콘 렌더링(순수 Pillow) 및 다국어 `pystray` 트레이 메뉴 |
| `config.py` / `startup.py` | 설정 검증·경로 해석(소스/`.exe` 겸용), 원자적 저장, Windows 시작프로그램 등록, 중복 실행 방지 뮤텍스 |
| `GCP-Credit-Monitor.spec` / `build_exe.ps1` | PyInstaller 단일 `.exe` 패키징 설정 및 빌드 스크립트 |
| `installer/GCPCreditMonitor.iss` / `scripts/package-installer.ps1` | Inno Setup 6 설치 스크립트 및 패키징 스크립트(SHA-256·파일 목록 점검) |
| `updater.py` | GitHub Releases 새 버전 확인(오프라인 안전·공식 URL 제한·자동 설치 없음) |
| `version.py` | `__version__` 단일 버전 소스 |

## 주요 기능

- **다중 통화 지원 (`auto`, `KRW`, `USD`, `EUR`, `JPY`, `GBP`)** — BigQuery 결제 데이터·크레딧 CSV에서 통화를 자동 감지(원화·엔화 0자리, 달러·유로·파운드 2자리 표시).
- **크레딧 잔액 추적 (BigQuery)** — `gcp_billing_export_v1_*` 테이블 자동 감지, 크레딧 ID별 `PROMOTION` 차감 계산(`DISCOUNT` 프로모션 중복 차감 방지).
- **Vertex AI 실시간 토큰 & 추정 비용 (Cloud Monitoring)** — 오늘 및 최근 1시간 `IN` / `OUT` / `CACHE` 토큰과 모델별 추정 비용을 60초 주기로 표시(비원화 계정은 달러 원가 그대로 표시).
- **크레딧 목록 & 감시 폴더 자동 반영** — `Downloads`(또는 설정에서 지정한 폴더)에 CSV만 받으면 자동 인식·**성공 시에만** 휴지통 정리, 드래그 앤 드롭·`Ctrl+V` 지원, 지난 크레딧 아카이브·복원, 매월 갱신 알림.
- **네이티브 작업 표시줄 스트립 & 시스템 트레이** — ClearType 스트립, 호버 효과, 툴팁, 간결한 우클릭 메뉴, 트레이에서 메인 창을 띄우지 않는 독립 설정 창, 풀블리드 인디고 클라우드 트레이 아이콘.
- **깔끔한 데스크톱 UX** — Windows 10에서도 깔끔한 `8px` 안티앨리어싱 둥근 모서리와 소프트 그림자, 컴팩트 바, 위치 고정(자물쇠 배지 클릭 해제), 항상 위 고정, 투명도 슬라이더, 즉시 닫히는 설정 팝업(`~50ms`).
- **영어 / 한국어 실시간 전환** — 최초 설치 시 영어(`$`)로 시작하며, 설정에서 UI 전체·작업 표시줄·트레이·알림을 한국어(`₩`)로 즉시 전환.
- **새 버전 업데이트 알림** — 하루 1회 GitHub Releases 최신 태그만 조용히 조회해 상단 슬림 배너, 설정 하단 링크, Windows 1회 알림, 작업 표시줄 알림 점·툴팁, 트레이·작업 표시줄 우클릭 메뉴로 안내(자동 설치 없음, 설정에서 끄기 가능).
- **무료 티어 안전장치** — BigQuery 최소 `5분`(기본 `15분`), Monitoring 최소 `60초`(기본 `60초`), 쿼리당 스캔 상한 `100 MB` (월 무료 1 TiB의 약 3% 수준).

## 설정 옵션

설정은 로컬 `config.json`에 저장됩니다(소스 실행 시 프로젝트 폴더, `.exe` 실행 시 `%LOCALAPPDATA%\GCPCreditMonitor`; [`config.example.json`](config.example.json) 참고).

| 키 | 타입 | 기본값 | 설명 |
| :--- | :--- | :--- | :--- |
| `service_account_path` | `string` | `""` | GCP 서비스 계정 JSON 키 경로 (비우면 DEMO 모드) |
| `project_id` | `string` | `""` | 선택 사항 (비우면 JSON 키에서 자동 추출) |
| `bq_dataset` | `string` | `"billing_export"` | BigQuery 결제 내보내기 데이터세트 |
| `bq_table` | `string` | `""` | 비우면 자동 감지 (`project.dataset.gcp_billing_export_v1_*`) |
| `bq_location` | `string` | `""` | BigQuery 리전 (예: `asia-northeast3`) |
| `console_authuser` | `string` | `""` | 콘솔 링크용 Google 계정 이메일/인덱스 (`?authuser=`) |
| `language` | `"ko" \| "en"` | `"en"` | 최초 실행 기본 영어; 설정에서 한국어로 즉시 전환 가능 |
| `currency` | `"auto" \| "KRW" \| "USD" \| "EUR" \| "JPY" \| "GBP"` | `"auto"` | BigQuery/CSV 통화 자동 감지 (DEMO 시 한국어 `₩` / 영어 `$`) |
| `bq_refresh_minutes` | `int` | `15` | `5..1440` 범위 강제 |
| `monitoring_enabled` | `bool` | `true` | Vertex AI Cloud Monitoring 조회 여부 |
| `monitoring_refresh_seconds` | `int` | `60` | `60..3600` 범위 강제 |
| `usd_to_krw` | `float` | `1450.0` | 추정 토큰 비용 환율 |
| `window.opacity` | `float` | `1.0` | `0.35..1.0` 범위 강제 |
| `window.locked` | `bool` | `false` | 위젯 위치 이동 잠금 |
| `window.taskbar_mode` | `bool` | `true` | 작업 표시줄 스트립 표시 여부 |
| `csv_sync.watch_downloads` | `bool` | `true` | 감시 폴더 CSV 자동 반영 여부 |
| `csv_sync.watch_dir` | `string` | `""` | CSV 감시 폴더 경로 (비우면 기본 `Downloads`) |
| `csv_sync.auto_cleanup` | `bool` | `true` | 반영된 CSV 휴지통 자동 이동 여부 |
| `update_check.enabled` | `bool` | `true` | GitHub Releases 새 버전 확인 알림 여부 |

> 로컬 폰트(`ui/fonts/InterVariable.woff2`, `ui/fonts/BerkeleyMonoVariable.woff2`)는 라이선스상 저장소와 `.exe`에 포함되지 않으며, 없으면 시스템 폰트(`Noto Sans KR`, `Segoe UI`, `Cascadia Mono`)로 자동 폴백됩니다.

## 버전 관리 및 릴리스

이 프로젝트는 [Semantic Versioning](https://semver.org/)과 [CHANGELOG.md](CHANGELOG.md) 규칙을 따릅니다.

1. `CHANGELOG.md`의 `[Unreleased]` 내용을 `[X.Y.Z] - YYYY-MM-DD`로 이동
2. `version.py`의 `__version__` 업데이트
3. 커밋 · 태그 · 푸시:
   ```powershell
   git add -A
   git commit -m "release: vX.Y.Z"
   git tag -a vX.Y.Z -m "Release vX.Y.Z"
   git push --follow-tags
   ```

## 기여하기

기여는 언제나 환영합니다! PR 전에 [CONTRIBUTING.md](CONTRIBUTING.md)를 확인해 주세요.

## 라이선스

이 프로젝트는 **MIT License**로 배포됩니다. 자세한 내용은 [LICENSE](LICENSE)를 참고하세요.

*이 프로젝트는 독립적인 오픈소스 도구이며 Google LLC 또는 Google Cloud와 공식적으로 제휴하거나 후원받지 않습니다.*

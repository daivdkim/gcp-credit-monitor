# GCP 크레딧 모니터 (GCP Credit Monitor)

[English](README.md) | **한국어**

[![Version](https://img.shields.io/badge/version-1.0.0-5E6AD2.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-4CB782.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0078D6.svg)](https://www.microsoft.com/windows)

BigQuery 결제 내보내기로 **Google Cloud(GCP) 크레딧 잔액**을, Cloud Monitoring으로 **Vertex AI 실시간 토큰 사용량·추정 비용**을 무료 한도 내에서 추적하는 초경량 Windows 데스크톱 위젯입니다. 콘솔 창 없이 실행되며, ClearType 작업 표시줄 스트립과 한국어/영어 실시간 전환을 지원합니다.

<p align="center">
  <img src="docs/screenshot-main-ko.png" alt="GCP 크레딧 모니터 (한국어)" width="428" />
</p>
<p align="center">
  <img src="docs/screenshot-taskbar-en.png" alt="Windows 작업 표시줄 스트립 미리보기" width="240" />
</p>

## 설치 및 시작하기

### 사전 요구사항
- Windows 10 또는 Windows 11 (Edge WebView2 런타임 기본 포함)
- Python 3.11 이상 (`pythonw.exe` 또는 `pyw.exe`)

### 빠른 시작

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
# gcp-credit-monitor 1.0.0
```

서비스 계정 키를 연결하기 전에는 **DEMO** 모드로 실행되어 화면과 기능을 바로 미리 볼 수 있습니다.

## 초기 설정 (추가 요금 ₩0)

### 1. BigQuery 결제 내보내기 활성화
1. **Google Cloud 콘솔 → 결제 → 결제 내보내기**로 이동합니다.
2. **표준 사용량 비용**에서 **설정 수정**을 눌러 프로젝트와 데이터세트(예: `billing_export`, 리전 `asia-northeast3`)를 지정해 저장합니다.
3. `gcp_billing_export_v1_XXXXXX_XXXXXX_XXXXXX` 테이블이 생성되면 위젯이 자동으로 감지합니다.

### 2. 서비스 계정 생성 및 IAM 역할 3개 부여
1. **IAM 및 관리자 → 서비스 계정**에서 새 서비스 계정을 생성합니다.
2. 프로젝트 IAM에 아래 **3개 역할**을 부여합니다.
   - **BigQuery 데이터 뷰어** (`roles/bigquery.dataViewer`)
   - **BigQuery 작업 사용자** (`roles/bigquery.jobUser`)
   - **모니터링 뷰어** (`roles/monitoring.viewer`)
3. **`BigQuery API`** 와 **`Cloud Monitoring API`** 를 활성화합니다.
4. 서비스 계정 **키 → JSON**을 다운로드해 안전한 로컬 경로에 저장합니다. (Git에 절대 올리지 마세요.)

### 3. 위젯 연결 및 크레딧 CSV 동기화
1. 우상단 **설정** 버튼을 엽니다.
2. **GCP 연결** 탭에서 JSON 키 경로와 **데이터세트**를 입력한 뒤 **연결 테스트**를 실행합니다.
3. **저장 & 새로고침**을 누릅니다.
4. **`목록 N ›` → `GCP 콘솔에서 CSV 받기`** 로 이동해 CSV를 다운로드하면 `다운로드` 폴더에서 자동 감지해 반영하고, 받은 파일은 휴지통으로 자동 정리합니다.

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

### 파일 구성
| 파일 | 역할 |
| :--- | :--- |
| `widget.py` | `pywebview` (Edge WebView2) 호스트, `WidgetApi` JS 브리지, DirectComposition 라운드 창, 스케줄러 |
| `ui/index.html` / `ui/tokens.css` | 미니멀 라이트 UI, 한/영 실시간 전환, 크레딧 목록, 사전 워밍 설정 팝업 |
| `gcp_client.py` | 순수 Python RS256 OAuth2 JWT 인증, BigQuery/Cloud Monitoring REST 클라이언트, CSV 파서 |
| `csv_watcher.py` | `Downloads` 폴더 2초 감시, 한/영 헤더 검증, SHA-256 중복 방지, 휴지통 자동 정리 |
| `taskbar_band.py` | 네이티브 Win32 작업 표시줄 스트립 (오프스크린 ClearType + `UpdateLayeredWindow`) |
| `tray.py` / `icons.py` | 오리지널 인디고 클라우드 배지 아이콘 렌더링(순수 Pillow) 및 다국어 `pystray` 트레이 메뉴 |
| `config.py` / `startup.py` | 설정 검증·범위 제한, 원자적 저장, Windows 시작프로그램 등록, 중복 실행 방지 뮤텍스 |
| `version.py` | `__version__` 단일 버전 소스 |

## 주요 기능

- **크레딧 잔액 추적 (BigQuery)** — `gcp_billing_export_v1_*` 테이블 자동 감지, 크레딧 ID별 `PROMOTION` 차감 계산(`DISCOUNT` 프로모션 중복 차감 방지).
- **Vertex AI 실시간 토큰 & 추정 비용 (Cloud Monitoring)** — 오늘 및 최근 1시간 `IN` / `OUT` / `CACHE` 토큰과 모델별 추정 비용(₩)을 60초 주기로 표시.
- **크레딧 목록 & CSV 반자동 동기화** — 사용 가능/지난 크레딧 관리, 안전한 아카이브·복원, 드래그 앤 드롭 및 `Ctrl+V` 붙여넣기, `Downloads` 자동 감지, 매월 갱신 알림 및 미등록 크레딧 감지.
- **네이티브 작업 표시줄 스트립 & 시스템 트레이** — Windows 10/11 작업 표시줄에 자연스럽게 녹아드는 ClearType 스트립, 호버 효과, 툴팁, 우클릭 메뉴.
- **깔끔한 데스크톱 UX** — Windows 10에서도 깔끔한 `8px` 안티앨리어싱 둥근 모서리와 소프트 그림자, 컴팩트 바, 위치 고정(자물쇠 배지 클릭 해제), 항상 위 고정, 투명도 슬라이더, 즉시 닫히는 설정 팝업(`~50ms`).
- **한국어 / English 실시간 전환** — UI 전체, 작업 표시줄, 트레이 메뉴, 백엔드 알림 메시지까지 즉시 반영.
- **무료 티어 안전장치** — BigQuery 최소 `5분`(기본 `15분`), Monitoring 최소 `60초`(기본 `60초`), 쿼리당 스캔 상한 `100 MB` (월 무료 1 TiB의 약 3% 수준).

## 설정 옵션

설정은 로컬 `config.json`에 저장됩니다(gitignored, [`config.example.json`](config.example.json) 참고).

| 키 | 타입 | 기본값 | 설명 |
| :--- | :--- | :--- | :--- |
| `service_account_path` | `string` | `""` | GCP 서비스 계정 JSON 키 경로 (비우면 DEMO 모드) |
| `project_id` | `string` | `""` | 선택 사항 (비우면 JSON 키에서 자동 추출) |
| `bq_dataset` | `string` | `"billing_export"` | BigQuery 결제 내보내기 데이터세트 |
| `bq_table` | `string` | `""` | 비우면 자동 감지 (`project.dataset.gcp_billing_export_v1_*`) |
| `bq_location` | `string` | `""` | BigQuery 리전 (예: `asia-northeast3`) |
| `console_authuser` | `string` | `""` | 콘솔 링크용 Google 계정 이메일/인덱스 (`?authuser=`) |
| `language` | `"ko" \| "en"` | `"ko"` | 위젯·작업 표시줄·트레이 표시 언어 |
| `bq_refresh_minutes` | `int` | `15` | `5..1440` 범위 강제 |
| `monitoring_enabled` | `bool` | `true` | Vertex AI Cloud Monitoring 조회 여부 |
| `monitoring_refresh_seconds` | `int` | `60` | `60..3600` 범위 강제 |
| `usd_to_krw` | `float` | `1450.0` | 추정 토큰 비용 환율 |
| `window.opacity` | `float` | `1.0` | `0.35..1.0` 범위 강제 |
| `window.locked` | `bool` | `false` | 위젯 위치 이동 잠금 |
| `window.taskbar_mode` | `bool` | `true` | 작업 표시줄 스트립 표시 여부 |
| `csv_sync.watch_downloads` | `bool` | `true` | `Downloads` 폴더 CSV 자동 반영 여부 |
| `csv_sync.auto_cleanup` | `bool` | `true` | 반영된 CSV 휴지통 자동 이동 여부 |

> 로컬 폰트(`ui/fonts/InterVariable.woff2`, `ui/fonts/BerkeleyMonoVariable.woff2`)는 라이선스상 저장소에 포함되지 않으며, 없으면 시스템 폰트(`Noto Sans KR`, `Segoe UI`, `Cascadia Mono`)로 자동 폴백됩니다.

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

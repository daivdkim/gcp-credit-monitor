"""Unit tests for config, GCP REST parsing, JWT signing, and demo snapshots."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config as cfg_mod  # noqa: E402
import csv_watcher  # noqa: E402
import gcp_client  # noqa: E402
import icons  # noqa: E402
import taskbar_band  # noqa: E402
import tray  # noqa: E402
import updater  # noqa: E402
import widget as widget_mod  # noqa: E402


class TestConfig(unittest.TestCase):
    def test_load_save_roundtrip_and_clamping(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "config.json"
            raw = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
            raw["bq_refresh_minutes"] = 1  # must clamp to >= 5
            raw["monitoring_refresh_seconds"] = 5  # must clamp to >= 60
            raw["window"]["opacity"] = 0.1  # must clamp to >= 0.35
            raw["project_id"] = "my-proj-123"
            raw["console_authuser"] = " user@example.com "
            raw["window"]["taskbar_mode"] = False
            raw["csv_sync"]["watch_downloads"] = False
            raw["csv_sync"]["last_csv_hash"] = "abc123"
            raw["credit"]["baseline_remaining"] = 10947.09

            saved = cfg_mod.save_config(raw, path=path)
            self.assertEqual(saved["bq_refresh_minutes"], 5)
            self.assertEqual(saved["monitoring_refresh_seconds"], 60)
            self.assertAlmostEqual(saved["window"]["opacity"], 0.35)
            self.assertEqual(saved["console_authuser"], "user@example.com")
            self.assertFalse(saved["window"]["taskbar_mode"])
            self.assertFalse(saved["csv_sync"]["watch_downloads"])
            self.assertEqual(saved["csv_sync"]["last_csv_hash"], "abc123")

            loaded = cfg_mod.load_config(path=path, create_if_missing=False)
            self.assertEqual(loaded["project_id"], "my-proj-123")
            self.assertEqual(loaded["console_authuser"], "user@example.com")
            self.assertFalse(loaded["window"]["taskbar_mode"])
            self.assertFalse(loaded["csv_sync"]["watch_downloads"])
            self.assertEqual(loaded["bq_refresh_minutes"], 5)
            self.assertEqual(loaded["monitoring_refresh_seconds"], 60)
            self.assertAlmostEqual(loaded["credit"]["baseline_remaining"], 10947.09)
            self.assertIn("default", loaded["vertex_pricing_usd_per_1m"])

    def test_load_missing_creates_file_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "missing.json"
            loaded = cfg_mod.load_config(path=path, create_if_missing=True)
            self.assertTrue(path.exists())
            self.assertEqual(loaded["bq_refresh_minutes"], 15)
            self.assertEqual(loaded["monitoring_refresh_seconds"], 180)

    def test_load_missing_defaults_to_english_and_preserves_saved_ko(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            new_path = Path(tmpdir) / "new_cfg.json"
            cfg_new = cfg_mod.load_config(path=new_path, create_if_missing=True)
            self.assertEqual(cfg_new["language"], "en")
            bq_en, _ = gcp_client.make_demo_snapshot(cfg_new)
            self.assertEqual(bq_en.currency, "USD")
            self.assertAlmostEqual(bq_en.original_amount, 300.0, places=2)

            ko_path = Path(tmpdir) / "ko_cfg.json"
            ko_cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
            ko_cfg["language"] = "ko"
            cfg_mod.save_config(ko_cfg, path=ko_path)
            reloaded = cfg_mod.load_config(path=ko_path, create_if_missing=False)
            self.assertEqual(reloaded["language"], "ko")
            bq_ko, _ = gcp_client.make_demo_snapshot(reloaded)
            self.assertEqual(bq_ko.currency, "KRW")
            self.assertAlmostEqual(bq_ko.original_amount, 13436.0, places=2)


class TestValidationAndParsing(unittest.TestCase):
    def test_validate_bq_table_valid_and_invalid(self) -> None:
        valid = "my-proj_1.billing_ds.gcp_billing_export_v1_01ABCD_02EFGH_03IJKL"
        self.assertEqual(gcp_client.validate_bq_table(valid), valid)
        self.assertEqual(gcp_client.validate_bq_table(f"`{valid}`"), valid)

        for bad in [
            "",
            "only_one_part",
            "two.parts",
            "proj.ds.tbl; DROP TABLE x;--",
            "proj.ds.tbl` UNION SELECT 1",
            "proj.ds-bad.tbl",
            "proj.ds.tbl with space",
        ]:
            with self.assertRaises(gcp_client.GcpClientError, msg=f"should reject: {bad}"):
                gcp_client.validate_bq_table(bad)

    def test_parse_billing_response_normal_and_clamp(self) -> None:
        cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg["credit"]["original_amount"] = 13436.0
        cfg["credit"]["baseline_remaining"] = 10947.09
        cfg["credit"]["monthly_budget_limit"] = 1000.0

        epoch = "1797960000.0"
        payload = {
            "totalBytesBilled": "10485760",
            "schema": {
                "fields": [
                    {"name": "currency"},
                    {"name": "credit_used_since_baseline"},
                    {"name": "month_gross_cost"},
                    {"name": "month_credit_used"},
                    {"name": "month_net_cost"},
                    {"name": "today_gross_cost"},
                    {"name": "today_credit_used"},
                    {"name": "latest_usage_time"},
                ]
            },
            "rows": [
                {
                    "f": [
                        {"v": "KRW"},
                        {"v": "947.09"},
                        {"v": "3436.0"},
                        {"v": "3436.0"},
                        {"v": "0.0"},
                        {"v": "500.0"},
                        {"v": "500.0"},
                        {"v": epoch},
                    ]
                }
            ],
        }
        snap = gcp_client.parse_billing_response(payload, cfg)
        self.assertTrue(snap.has_data)
        self.assertFalse(snap.is_demo)
        self.assertEqual(snap.currency, "KRW")
        self.assertAlmostEqual(snap.remaining_amount, 10000.0, places=2)
        self.assertAlmostEqual(snap.remaining_pct, 10000.0 / 13436.0 * 100.0, places=2)
        self.assertEqual(snap.bytes_billed, 10485760)
        self.assertIsNotNone(snap.latest_usage_time)

        # Overspent credit clamps remaining at 0
        payload_over = copy.deepcopy(payload)
        payload_over["rows"][0]["f"][1]["v"] = "99999.0"
        payload_over["rows"][0]["f"][7]["v"] = "2026-12-23T01:00:00Z"
        snap_over = gcp_client.parse_billing_response(payload_over, cfg)
        self.assertEqual(snap_over.remaining_amount, 0.0)
        self.assertEqual(snap_over.remaining_pct, 0.0)
        self.assertIsNotNone(snap_over.latest_usage_time)

    def test_parse_billing_response_empty_or_null(self) -> None:
        cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg["credit"]["baseline_remaining"] = 10947.09

        empty_payload = {"totalBytesBilled": "0", "rows": []}
        snap = gcp_client.parse_billing_response(empty_payload, cfg)
        self.assertFalse(snap.has_data)
        self.assertAlmostEqual(snap.remaining_amount, 10947.09, places=2)

        null_payload = {
            "totalBytesBilled": "10485760",
            "schema": {
                "fields": [
                    {"name": "currency"},
                    {"name": "credit_used_since_baseline"},
                    {"name": "month_gross_cost"},
                    {"name": "month_credit_used"},
                    {"name": "month_net_cost"},
                    {"name": "today_gross_cost"},
                    {"name": "today_credit_used"},
                    {"name": "latest_usage_time"},
                ]
            },
            "rows": [{"f": [{"v": None} for _ in range(8)]}],
        }
        snap_null = gcp_client.parse_billing_response(null_payload, cfg)
        self.assertFalse(snap_null.has_data)
        self.assertAlmostEqual(snap_null.remaining_amount, 10947.09, places=2)

    def test_parse_vertex_timeseries_bucketing_pricing_and_pagination(self) -> None:
        cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg["usd_to_krw"] = 1400.0
        now = datetime(2026, 12, 23, 6, 0, 0, tzinfo=timezone.utc)
        recent_ts = (now - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
        old_ts = (now - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")

        pages = [
            {
                "timeSeries": [
                    {
                        "resource": {"labels": {"model_user_id": "gemini-4-neon"}},
                        "metric": {"labels": {"type": "input"}},
                        "points": [
                            {"interval": {"endTime": recent_ts}, "value": {"int64Value": "100000"}},
                            {"interval": {"endTime": old_ts}, "value": {"int64Value": "200000"}},
                        ],
                    },
                    {
                        "resource": {"labels": {"model_user_id": "gemini-4-neon"}},
                        "metric": {"labels": {"type": "output"}},
                        "points": [
                            {"interval": {"endTime": recent_ts}, "value": {"int64Value": "50000"}},
                        ],
                    },
                ]
            },
            {
                "timeSeries": [
                    {
                        "resource": {"labels": {"model_user_id": "gemini-4-neon"}},
                        "metric": {"labels": {"type": "cache_read_input"}},
                        "points": [
                            {"interval": {"endTime": old_ts}, "value": {"doubleValue": 500000.0}},
                        ],
                    },
                    {
                        "resource": {"labels": {"model_user_id": "custom-unlisted-model"}},
                        "metric": {"labels": {"type": "input"}},
                        "points": [
                            {"interval": {"endTime": recent_ts}, "value": {"int64Value": "100000"}},
                        ],
                    },
                ]
            },
        ]

        snap = gcp_client.parse_vertex_timeseries(pages, cfg, now=now)
        self.assertTrue(snap.has_data)
        self.assertEqual(snap.today_input_tokens, 400000)
        self.assertEqual(snap.today_output_tokens, 50000)
        self.assertEqual(snap.today_cache_read_tokens, 500000)
        self.assertEqual(snap.last_1h_input_tokens, 200000)
        self.assertEqual(snap.last_1h_output_tokens, 50000)
        self.assertEqual(snap.last_1h_cache_read_tokens, 0)

        # gemini-4-neon: in 0.3M*$2=0.6, out 0.05M*$12=0.6, cache 0.5M*$0.2=0.1 -> $1.30
        # custom-unlisted-model (default): in 0.1M*$1.5=0.15 -> $0.15
        # Total = $1.45 -> ₩2,030
        self.assertAlmostEqual(snap.today_estimated_usd, 1.45, places=4)
        self.assertAlmostEqual(snap.today_estimated_krw, 1.45 * 1400.0, places=2)

        # Last 1h: neon in 0.1M*$2=0.2, out 0.05M*$12=0.6, custom in 0.1M*$1.5=0.15 -> $0.95
        self.assertAlmostEqual(snap.last_1h_estimated_usd, 0.95, places=4)
        self.assertAlmostEqual(snap.last_1h_estimated_krw, 0.95 * 1400.0, places=2)
        self.assertEqual(snap.models[0].model_id, "gemini-4-neon")

    def test_rs256_jwt_creation_and_verification(self) -> None:
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
        public_pem = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            key_path = Path(tmpdir) / "sa.json"
            key_path.write_text(
                json.dumps(
                    {
                        "type": "service_account",
                        "project_id": "demo-project",
                        "client_email": "widget@demo-project.iam.gserviceaccount.com",
                        "private_key": private_pem,
                        "token_uri": "https://oauth2.googleapis.com/token",
                    }
                ),
                encoding="utf-8",
            )
            auth = gcp_client.ServiceAccountAuth(key_path)
            now = 1797960000
            token = auth.build_jwt_assertion(now=now)
            decoded = jwt.decode(
                token,
                public_pem,
                algorithms=["RS256"],
                audience="https://oauth2.googleapis.com/token",
                options={"verify_exp": False},
            )
            self.assertEqual(decoded["iss"], "widget@demo-project.iam.gserviceaccount.com")
            self.assertEqual(decoded["scope"], gcp_client.SCOPES)
            self.assertEqual(decoded["aud"], "https://oauth2.googleapis.com/token")
            self.assertEqual(decoded["iat"], now)
            self.assertEqual(decoded["exp"], now + 3600)

    def test_make_demo_snapshot(self) -> None:
        cfg_en = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        bq_en, mon_en = gcp_client.make_demo_snapshot(cfg_en)
        self.assertTrue(bq_en.is_demo)
        self.assertTrue(mon_en.is_demo)
        self.assertEqual(bq_en.currency, "USD")
        self.assertAlmostEqual(bq_en.remaining_amount, 238.80, places=2)
        self.assertAlmostEqual(bq_en.original_amount, 300.00, places=2)
        self.assertAlmostEqual(bq_en.remaining_pct, 238.80 / 300.00 * 100.0, places=2)

        cfg_ko = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg_ko["language"] = "ko"
        bq_ko, mon_ko = gcp_client.make_demo_snapshot(cfg_ko)
        self.assertEqual(bq_ko.currency, "KRW")
        self.assertAlmostEqual(bq_ko.remaining_amount, 10947.09, places=2)
        self.assertAlmostEqual(bq_ko.original_amount, 13436.0, places=2)
        self.assertAlmostEqual(bq_ko.remaining_pct, 10947.09 / 13436.0 * 100.0, places=2)

    def test_gemini_38_flash_pricing_rate(self) -> None:
        pricing = cfg_mod.DEFAULT_CONFIG["vertex_pricing_usd_per_1m"]
        # 1M input ($0.75) + 1M output ($3.75) + 1M cache_read ($0.075) = $4.575
        cost = gcp_client.estimate_model_cost_usd(
            "gemini-3.8-flash",
            1_000_000,
            1_000_000,
            1_000_000,
            0,
            pricing,
        )
        self.assertAlmostEqual(cost, 4.575, places=5)

    def test_discover_billing_table_prefers_standard_over_resource(self) -> None:
        class DummyAuth:
            project_id = "my-proj"

            def get_access_token(self, client=None):
                return "dummy-token"

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/datasets/billing_export"):
                return httpx.Response(200, json={"location": "asia-northeast3"})
            if path.endswith("/datasets/billing_export/tables"):
                return httpx.Response(
                    200,
                    json={
                        "tables": [
                            {
                                "tableReference": {
                                    "projectId": "my-proj",
                                    "datasetId": "billing_export",
                                    "tableId": "gcp_billing_export_resource_v1_AAA",
                                }
                            },
                            {
                                "tableReference": {
                                    "projectId": "my-proj",
                                    "datasetId": "billing_export",
                                    "tableId": "gcp_billing_export_v1_BBB",
                                }
                            },
                        ]
                    },
                )
            return httpx.Response(404, json={"error": {"message": "not found"}})

        cfg = {"project_id": "my-proj", "bq_dataset": "billing_export", "bq_location": ""}
        with httpx.Client(transport=httpx.MockTransport(handler)) as http:
            found = gcp_client.discover_billing_table(DummyAuth(), cfg, client=http)
        self.assertEqual(found, ("my-proj.billing_export.gcp_billing_export_v1_BBB", "asia-northeast3"))

    def test_icons_and_tray_rendering(self) -> None:
        imgs = [
            (icons.draw_gcp_icon(size=16), (16, 16)),
            (icons.draw_gcp_icon(size=16, monochrome_color="#EB5757"), (16, 16)),
            (icons.draw_progress_ring(81.5, "#4CB782", "#DEDEDE", size=12), (12, 12)),
            (icons.draw_refresh(size=13), (13, 13)),
            (icons.draw_pin(filled=True, size=13), (13, 13)),
            (icons.draw_chevron("up", size=13), (13, 13)),
            (icons.draw_chevron("down", size=13), (13, 13)),
            (icons.draw_settings(size=13), (13, 13)),
            (icons.draw_minimize(size=13), (13, 13)),
            (icons.draw_close(size=13), (13, 13)),
            (icons.draw_external_link(size=11), (11, 11)),
            (icons.draw_sparkle(size=12), (12, 12)),
            (icons.draw_model_diamond(size=11), (11, 11)),
            (icons.draw_dot("#4CB782", size=8), (8, 8)),
            (icons.draw_app_icon(size=64), (64, 64)),
            (tray.render_tray_icon(81.5, is_demo=False, has_error=False), (64, 64)),
            (tray.render_tray_icon(10.0, is_demo=False, has_error=True), (64, 64)),
        ]
        for img, expected_size in imgs:
            self.assertEqual(img.mode, "RGBA")
            self.assertEqual(img.size, expected_size)

    def test_build_state_payload_demo_live_and_error(self) -> None:
        import version as version_mod

        cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg["language"] = "ko"
        bq_demo, mon_demo = gcp_client.make_demo_snapshot(cfg)
        demo_state = widget_mod.build_state_payload(cfg, bq_demo, mon_demo)
        self.assertEqual(demo_state["version"], version_mod.__version__)
        self.assertTrue(demo_state["is_demo"])
        self.assertFalse(demo_state["has_error"])
        self.assertEqual(demo_state["footer_text"], "결제 --:-- · 토큰 --:--")
        self.assertEqual(demo_state["remaining_level"], "")

        cfg_live = copy.deepcopy(cfg)
        cfg_live["service_account_path"] = "C:\\dummy\\sa.json"
        cfg_live["bq_dataset"] = "billing_export"
        cfg_live["bq_table"] = ""
        bq_live = gcp_client.BillingSnapshot(
            remaining_amount=10947.0,
            original_amount=13436.0,
            remaining_pct=81.47,
            has_data=False,
            is_demo=False,
        )
        mon_live = gcp_client.VertexTokenSnapshot(
            today_input_tokens=547585,
            today_output_tokens=70419,
            today_estimated_usd=0.6748,
            today_estimated_krw=978.4,
            last_1h_estimated_krw=201.9,
            models=[
                gcp_client.ModelTokenUsage(
                    model_id="gemini-3.8-flash",
                    input_tokens=547585,
                    output_tokens=70419,
                    estimated_usd=0.6748,
                )
            ],
            has_data=True,
            is_demo=False,
        )
        live_state = widget_mod.build_state_payload(
            cfg_live, bq_live, mon_live, last_bq_error="", last_mon_error="", bq_in_flight=False, mon_in_flight=True
        )
        self.assertFalse(live_state["is_demo"])
        self.assertTrue(live_state["is_refreshing"])
        self.assertIn("결제 대기", live_state["footer_text"])
        self.assertEqual(live_state["top_model_name"], "gemini-3.8-flash")
        self.assertEqual(live_state["tok_in_text"], "547.6K")
        self.assertEqual(live_state["tok_out_text"], "70.4K")

        err_state = widget_mod.build_state_payload(
            cfg_live, bq_live, mon_live, last_bq_error="권한 부족(403)"
        )
        self.assertTrue(err_state["has_error"])
        self.assertIn("권한 부족(403)", err_state["error_text"])

    def test_parse_gcp_credits_csv_korean_and_fifo_deduction(self) -> None:
        csv_text = "\ufeff" + "\n".join(
            [
                "크레딧 이름,상태,남은 비율,잔액,원래 값,유형,크레딧 ID,시작일,종료일",
                "Google Developer Program premium benefit - CREDIT_TYPE_MONTHLY,사용 가능,81%,₩10,947.09,₩13,436.00,일회성,demo1234,2026년 12월 18일,2027년 12월 18일",
                "가입 환영 크레딧,사용됨,0%,₩0.00,₩290,433.68,일회성,FreeTrialUpg,2026년 12월 4일,2027년 2월 2일",
                "가입 환영 크레딧,만료됨,—,₩290,433.68,₩402,977.00,일회성,FreeTrialCred,2026년 11월 2일,2026년 12월 4일",
            ]
        )
        # Note: values with commas in CSV must be quoted in real GCP CSV
        csv_quoted = "\ufeff" + "\n".join(
            [
                "크레딧 이름,상태,남은 비율,잔액,원래 값,유형,크레딧 ID,시작일,종료일",
                '"Google Developer Program premium benefit - CREDIT_TYPE_MONTHLY","사용 가능","81%","₩10,947.09","₩13,436.00","일회성","demo1234","2026년 12월 18일","2027년 12월 18일"',
                '"가입 환영 크레딧","사용됨","0%","₩0.00","₩290,433.68","일회성","FreeTrialUpg","2026년 12월 4일","2027년 2월 2일"',
                '"가입 환영 크레딧","만료됨","—","₩290,433.68","₩402,977.00","일회성","FreeTrialCred","2026년 11월 2일","2026년 12월 4일"',
            ]
        )
        parsed = gcp_client.parse_gcp_credits_csv(csv_quoted)
        self.assertEqual(len(parsed), 3)
        self.assertEqual(parsed[0]["status"], "active")
        self.assertEqual(parsed[0]["name"], "Google Developer Program Monthly")
        self.assertAlmostEqual(parsed[0]["remaining_amount"], 10947.09, places=2)
        self.assertAlmostEqual(parsed[0]["original_amount"], 13436.0, places=2)
        self.assertEqual(parsed[0]["start_date"], "2026-12-18")
        self.assertEqual(parsed[0]["expires_at"], "2027-12-18")
        self.assertEqual(parsed[1]["status"], "used")
        self.assertEqual(parsed[2]["status"], "expired")

        # Verify FIFO deduction across two active credits (earliest expiry deducted first)
        cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg["credits"] = [
            {
                "id": "jan",
                "name": "Google Developer Program Monthly",
                "status": "active",
                "remaining_amount": 13436.0,
                "original_amount": 13436.0,
                "start_date": "2027-01-18",
                "expires_at": "2028-01-18",
                "note": "월간 프로 혜택",
            },
            {
                "id": "dec",
                "name": "Google Developer Program Monthly",
                "status": "active",
                "remaining_amount": 5000.0,
                "original_amount": 13436.0,
                "start_date": "2026-12-18",
                "expires_at": "2027-12-18",
                "note": "월간 프로 혜택",
            },
        ]
        bq = gcp_client.BillingSnapshot(
            credit_used_since_baseline=6000.0,
            remaining_amount=12436.0,
            original_amount=26872.0,
            remaining_pct=46.28,
            has_data=True,
            is_demo=False,
        )
        mon = gcp_client.VertexTokenSnapshot()
        payload = widget_mod.build_state_payload(cfg, bq, mon)
        by_id = {c["id"]: c for c in payload["credits_list"]}
        self.assertEqual(by_id["dec"]["status"], "used")
        self.assertAlmostEqual(by_id["dec"]["remaining_amount"], 0.0, places=2)
        self.assertEqual(by_id["jan"]["status"], "active")
        self.assertAlmostEqual(by_id["jan"]["remaining_amount"], 12436.0, places=2)
        self.assertEqual(payload["active_credits_count"], 1)
        self.assertEqual(payload["ended_credits_count"], 1)

    def test_credit_archive_restore_and_permanent_delete(self) -> None:
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            init_cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
            init_cfg["credits"] = [
                {
                    "id": "active-1",
                    "name": "Google Developer Program Monthly",
                    "status": "active",
                    "remaining_amount": 10947.09,
                    "original_amount": 13436.0,
                    "start_date": "2026-12-18",
                    "expires_at": "2027-12-18",
                    "note": "월간 프로 혜택",
                }
            ]
            cfg_mod.save_config(init_cfg, cfg_path)

            with mock.patch.object(widget_mod, "save_config", side_effect=lambda c: cfg_mod.save_config(c, cfg_path)):
                with mock.patch.object(widget_mod, "load_config", side_effect=lambda create_if_missing=True: cfg_mod.load_config(cfg_path, create_if_missing)):
                    app = widget_mod.GcpCreditWebViewApp(smoke_test=True)
                    # 1. Dismissing an active credit moves it to 지난 크레딧 (archived)
                    res1 = app.delete_credit("active-1")
                    self.assertTrue(res1["ok"])
                    self.assertEqual(res1["action"], "archived")
                    item = app.app_config["credits"][0]
                    self.assertEqual(item["status"], "used")
                    self.assertEqual(item["remaining_amount"], 0.0)
                    self.assertAlmostEqual(item["archived_remaining"], 10947.09, places=2)

                    # 2. Restoring from 지난 크레딧 recovers original remaining_amount
                    res2 = app.restore_credit("active-1")
                    self.assertTrue(res2["ok"])
                    item2 = app.app_config["credits"][0]
                    self.assertEqual(item2["status"], "active")
                    self.assertAlmostEqual(item2["remaining_amount"], 10947.09, places=2)
                    self.assertNotIn("archived_remaining", item2)

                    # 3. Archive again, then permanent delete from 지난 크레딧
                    app.delete_credit("active-1")
                    res3 = app.delete_credit("active-1")
                    self.assertEqual(res3["action"], "deleted")
                    self.assertEqual(len(app.app_config["credits"]), 0)

    def test_build_console_credits_url(self) -> None:
        url = widget_mod.build_console_credits_url(
            {"bq_table": "my-gcp-project.billing_export.gcp_billing_export_v1_012345_abcdef_6789ab"}
        )
        self.assertEqual(url, "https://console.cloud.google.com/billing/012345-ABCDEF-6789AB/credits")
        self.assertEqual(
            widget_mod.build_console_credits_url(
                {
                    "bq_table": "my-gcp-project.billing_export.gcp_billing_export_v1_012345_abcdef_6789ab",
                    "console_authuser": "user@example.com",
                }
            ),
            "https://console.cloud.google.com/billing/012345-ABCDEF-6789AB/credits?authuser=user@example.com",
        )
        self.assertEqual(
            widget_mod.build_console_credits_url({"bq_table": "", "console_authuser": "user@example.com"}),
            "https://console.cloud.google.com/billing/credits?authuser=user@example.com",
        )
        self.assertEqual(
            widget_mod.build_console_credits_url({"bq_table": "", "console_authuser": "   "}),
            "https://console.cloud.google.com/billing/credits",
        )
        self.assertEqual(
            widget_mod.build_console_credits_url({"bq_table": "proj.ds.custom_table"}),
            "https://console.cloud.google.com/billing/credits",
        )
        self.assertEqual(
            widget_mod.build_console_url(
                {
                    "bq_table": "my-gcp-project.billing_export.gcp_billing_export_v1_012345_abcdef_6789ab",
                    "console_authuser": "user@example.com",
                },
                "billing",
            ),
            "https://console.cloud.google.com/billing/012345-ABCDEF-6789AB?authuser=user@example.com",
        )
        self.assertEqual(
            widget_mod.build_console_url({"bq_table": "", "console_authuser": "user@example.com"}, "billing"),
            "https://console.cloud.google.com/billing?authuser=user@example.com",
        )
        self.assertEqual(
            widget_mod.build_console_url({"bq_table": ""}, "billing"),
            "https://console.cloud.google.com/billing",
        )

    def test_format_krw_prevents_negative_zero(self) -> None:
        self.assertEqual(widget_mod.format_krw(-2.9999999995311555e-6), "₩0")
        self.assertEqual(widget_mod.format_krw(-0.4), "₩0")
        self.assertEqual(widget_mod.format_krw(0.0), "₩0")
        self.assertEqual(widget_mod.format_krw(10735.0), "₩10,735")
        self.assertEqual(widget_mod.format_krw(-100.0), "₩-100")

    def test_taskbar_band_render_and_layout(self) -> None:
        rebar = (94, 1040, 1621, 1080)
        tm = (1313, 1044, 1623, 1076)
        x, y, w, h = taskbar_band.compute_band_rect(rebar, tm, band_w=168, band_h=36)
        self.assertEqual((w, h), (168, 36))
        self.assertEqual(y, 2)
        # Screen right edge of band stays strictly left of TrafficMonitor left edge with 8px gap
        self.assertEqual(rebar[0] + x + w, tm[0] - 8)

        # Without TrafficMonitor: right-aligned inside ReBarWindow32
        x2, y2, w2, h2 = taskbar_band.compute_band_rect(rebar, None, band_w=168, band_h=36)
        self.assertEqual(y2, 2)
        self.assertEqual(x2, (rebar[2] - rebar[0]) - 168 - 6)

        base_state = {
            "remaining_text": "₩10,523",
            "original_text": "₩13,436",
            "remaining_pct": 78.3,
            "remaining_level": "",
            "monitoring_enabled": True,
            "vertex_today_cost_text": "~₩0",
            "vertex_1h_cost_text": "~₩0",
            "today_bq_text": "₩0",
            "has_error": False,
            "is_demo": False,
            "footer_text": "결제 02:23 · 토큰 02:32",
        }
        for variant in (
            dict(dark=True, hovered=False, st=base_state),
            dict(dark=True, hovered=True, st=base_state),
            dict(dark=False, hovered=False, st=base_state),
            dict(dark=True, hovered=False, st={**base_state, "is_demo": True}),
            dict(dark=True, hovered=False, st={**base_state, "has_error": True, "error_text": "403"}),
        ):
            img = taskbar_band.render_taskbar_bitmap(
                variant["st"], dark=variant["dark"], hovered=variant["hovered"]
            )
            self.assertEqual(img.mode, "RGBA")
            self.assertEqual(img.height, taskbar_band.BAND_HEIGHT)
            self.assertGreaterEqual(img.width, taskbar_band.MIN_BAND_WIDTH)
            self.assertLessEqual(img.width, taskbar_band.MAX_BAND_WIDTH)
            # Non-empty premultiplied BGRA bytes
            raw = taskbar_band._rgba_to_premultiplied_bgra_bytes(img)
            self.assertEqual(len(raw), img.width * img.height * 4)

        tip = taskbar_band.build_tooltip_text(base_state)
        self.assertIn("₩10,523", tip)
        self.assertIn("1시간", tip)
        self.assertNotIn("1h", tip)
        self.assertNotIn("클릭", tip)
        self.assertNotIn("숨기기", tip)

    def test_csv_watcher_header_tsv_paste_and_polling(self) -> None:
        import time

        self.assertTrue(
            csv_watcher.is_gcp_credits_csv_header("크레딧 이름,상태,남은 비율,잔액,원래 값,유형,크레딧 ID,시작일,종료일")
        )
        self.assertTrue(
            csv_watcher.is_gcp_credits_csv_header("Credit name,Status,Remaining value,Original value,Credit ID")
        )
        self.assertFalse(csv_watcher.is_gcp_credits_csv_header("date,open,high,low,close,volume"))

        # TSV paste with header
        tsv_with_header = "\n".join(
            [
                "크레딧 이름\t상태\t남은 비율\t잔액\t원래 값\t유형\t크레딧 ID\t시작일\t종료일",
                "Google Developer Program premium benefit - CREDIT_TYPE_MONTHLY\t사용 가능\t78%\t₩10,523.00\t₩13,436.00\t일회성\tdemo1234\t2026년 12월 18일\t2027년 12월 18일",
            ]
        )
        parsed_hdr = csv_watcher.parse_gcp_credits_table_text(tsv_with_header)
        self.assertEqual(len(parsed_hdr), 1)
        self.assertAlmostEqual(parsed_hdr[0]["remaining_amount"], 10523.0, places=2)

        # Headerless TSV paste
        tsv_no_header = (
            "Google Developer Program premium benefit - CREDIT_TYPE_MONTHLY\t사용 가능\t78%\t₩10,523.00\t₩13,436.00\t일회성\tdemo1234\t2026년 12월 18일\t2027년 12월 18일"
        )
        parsed_no_hdr = csv_watcher.parse_gcp_credits_table_text(tsv_no_header)
        self.assertEqual(len(parsed_no_hdr), 1)
        self.assertEqual(parsed_no_hdr[0]["status"], "active")

        # Polling watcher detects new GCP CSV once, skips duplicate hash, ignores unrelated CSV
        imported: list[tuple[int, str]] = []
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            watcher = csv_watcher.DownloadsCsvWatcher(
                on_imported=lambda rows, _p, digest: imported.append((len(rows), digest)),
                watch_dir=d,
                auto_cleanup=False,
                poll_interval=0.2,
                stable_wait=0.05,
            )
            watcher.start()
            try:
                (d / "other.csv").write_text("col1,col2,col3\n1,2,3\n", encoding="utf-8")
                gcp_csv = (
                    "크레딧 이름,상태,남은 비율,잔액,원래 값,유형,크레딧 ID,시작일,종료일\n"
                    '"Google Developer Program premium benefit - CREDIT_TYPE_MONTHLY","사용 가능","78%","₩10,523.00","₩13,436.00","일회성","demo1234","2026년 12월 18일","2027년 12월 18일"\n'
                )
                (d / "credits_1.csv").write_text(gcp_csv, encoding="utf-8-sig")
                (d / "credits_dup.csv").write_text(gcp_csv, encoding="utf-8-sig")
                deadline = time.monotonic() + 3.0
                while len(imported) == 0 and time.monotonic() < deadline:
                    time.sleep(0.05)
                time.sleep(0.4)
            finally:
                watcher.stop()
            self.assertEqual(len(imported), 1)
            self.assertEqual(imported[0][0], 1)

    def test_bq_credit_breakdown_promotion_filter_and_unregistered_detection(self) -> None:
        sql = gcp_client._build_billing_sql("proj.ds.gcp_billing_export_v1_AAA_BBB_CCC")
        self.assertIn("PROMOTION", sql)
        self.assertIn("all_credit_amount", sql)
        self.assertIn("promo_credit_amount", sql)
        self.assertIn("credits_breakdown_json", sql)

        cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg["credits"] = [
            {
                "id": "demo1234-2026-12",
                "name": "Google Developer Program Monthly",
                "status": "active",
                "remaining_amount": 10947.09,
                "original_amount": 13436.0,
                "start_date": "2026-12-18",
                "expires_at": "2027-12-18",
                "note": "월간 프로 혜택",
            }
        ]
        bd = json.dumps(
            [
                {
                    "credit_id": "demo1234-ed6b-4285-ac01-cd54111de155-CREDIT_TYPE_MONTHLY-e085",
                    "credit_name": "Google Developer Program premium benefit - CREDIT_TYPE_MONTHLY",
                    "used_amount": 212.09,
                },
                {
                    "credit_id": "newpromo-2027-01-uuid",
                    "credit_name": "New Bonus Credit",
                    "used_amount": 50.0,
                },
            ]
        )
        payload = {
            "totalBytesBilled": "10485760",
            "schema": {
                "fields": [
                    {"name": "currency"},
                    {"name": "credit_used_since_baseline"},
                    {"name": "month_gross_cost"},
                    {"name": "month_credit_used"},
                    {"name": "month_net_cost"},
                    {"name": "today_gross_cost"},
                    {"name": "today_credit_used"},
                    {"name": "latest_usage_time"},
                    {"name": "credits_breakdown_json"},
                ]
            },
            "rows": [
                {
                    "f": [
                        {"v": "KRW"},
                        {"v": "262.09"},
                        {"v": "524.18"},
                        {"v": "262.09"},
                        {"v": "0.0"},
                        {"v": "0.0"},
                        {"v": "0.0"},
                        {"v": "1798117200.0"},
                        {"v": bd},
                    ]
                }
            ],
        }
        snap = gcp_client.parse_billing_response(payload, cfg)
        self.assertIn("newpromo-2027-01-uuid", snap.credit_used_by_id)
        state = widget_mod.build_state_payload(cfg, snap, gcp_client.VertexTokenSnapshot())
        self.assertTrue(state["credits_alert"])
        self.assertEqual(len(state["unregistered_bq_credits"]), 1)
        self.assertEqual(state["unregistered_bq_credits"][0]["id"], "newpromo-2027-01-uuid")
        # Registered demo1234 credit deducted accurately by its UUID match (212.09), then fallback FIFO for unmatched 50.0
        self.assertAlmostEqual(state["credits_list"][0]["remaining_amount"], 10947.09 - 262.09, places=2)

        # Monthly renewal reminder: due on/after 2027-01-18
        not_due = gcp_client.compute_monthly_renewal_reminder(
            cfg["credits"], now=datetime(2027, 1, 17, 12, 0, tzinfo=gcp_client.KST)
        )
        due = gcp_client.compute_monthly_renewal_reminder(
            cfg["credits"], now=datetime(2027, 1, 18, 0, 1, tzinfo=gcp_client.KST)
        )
        self.assertFalse(not_due["due"])
        self.assertTrue(due["due"])
        self.assertEqual(due["expected_date"], "2027-01-18")

    def test_toggle_locked_and_watch_downloads(self) -> None:
        app = widget_mod.GcpCreditWebViewApp(smoke_test=True)
        # Explicit ON
        res_on = app.toggle_locked(True)
        self.assertTrue(res_on["ok"])
        self.assertTrue(res_on["locked"])
        self.assertTrue(app.app_config["window"]["locked"])
        state_on = widget_mod.build_state_payload(app.app_config, app._bq_snapshot, app._mon_snapshot)
        self.assertTrue(state_on["window"]["locked"])

        # Explicit OFF
        res_off = app.toggle_locked(False)
        self.assertTrue(res_off["ok"])
        self.assertFalse(res_off["locked"])
        self.assertFalse(app.app_config["window"]["locked"])

        # Toggle without argument: False -> True -> False
        self.assertTrue(app.toggle_locked()["locked"])
        self.assertFalse(app.toggle_locked()["locked"])

        # Immediate watch_downloads toggle
        res_w_off = app.toggle_watch_downloads(False)
        self.assertTrue(res_w_off["ok"])
        self.assertFalse(res_w_off["watch_downloads"])
        self.assertFalse(app.app_config["csv_sync"]["watch_downloads"])
        res_w_on = app.toggle_watch_downloads(True)
        self.assertTrue(res_w_on["ok"])
        self.assertTrue(res_w_on["watch_downloads"])
        self.assertTrue(app.app_config["csv_sync"]["watch_downloads"])

    def test_taskbar_band_does_not_mutate_global_windll(self) -> None:
        if sys.platform != "win32":
            return
        import ctypes
        import importlib
        import taskbar_band

        importlib.reload(taskbar_band)
        self.assertIsNone(ctypes.windll.user32.SetWindowPos.argtypes)

    def test_language_config_payload_and_taskbar(self) -> None:
        cfg_default = cfg_mod.validate_and_clamp_config({})
        self.assertEqual(cfg_default["language"], "en")
        cfg_ko_val = cfg_mod.validate_and_clamp_config({"language": "ko"})
        self.assertEqual(cfg_ko_val["language"], "ko")
        cfg_bad = cfg_mod.validate_and_clamp_config({"language": "fr"})
        self.assertEqual(cfg_bad["language"], "en")

        app = widget_mod.GcpCreditWebViewApp(smoke_test=True)
        res_en = app.set_language("en")
        self.assertTrue(res_en["ok"])
        self.assertEqual(res_en["language"], "en")
        state_en = widget_mod.build_state_payload(app.app_config, app._bq_snapshot, app._mon_snapshot)
        self.assertEqual(state_en["language"], "en")
        self.assertIn("Billing", state_en["footer_text"])
        self.assertIn("Tokens", state_en["footer_text"])
        self.assertEqual(state_en["top_model_tooltip"], "No active Vertex AI model")

        _, _, _, row2_en = taskbar_band._format_lines(state_en, dark=True)
        self.assertIn("Today", row2_en)
        self.assertIn("1h", row2_en)
        tip_en = taskbar_band.build_tooltip_text(state_en)
        self.assertIn("GCP Credits:", tip_en)

        res_ko = app.set_language("ko")
        self.assertEqual(res_ko["language"], "ko")
        state_ko = widget_mod.build_state_payload(app.app_config, app._bq_snapshot, app._mon_snapshot)
        self.assertEqual(state_ko["language"], "ko")
        self.assertIn("결제", state_ko["footer_text"])
        _, _, _, row2_ko = taskbar_band._format_lines(state_ko, dark=True)
        self.assertIn("오늘", row2_ko)
        self.assertIn("1시간", row2_ko)

    def test_open_settings_from_tray_does_not_show_hidden_main(self) -> None:
        from unittest import mock

        app = widget_mod.GcpCreditWebViewApp(smoke_test=True)
        app._hidden = True
        with mock.patch.object(app, "show_window") as mock_show, mock.patch.object(
            app, "open_settings_window"
        ) as mock_open:
            app.open_settings_from_tray()
            mock_show.assert_not_called()
            mock_open.assert_called_once()

    def test_csv_watch_dir_config_and_setter(self) -> None:
        self.assertEqual(cfg_mod.resolve_csv_watch_dir(""), Path.home() / "Downloads")
        self.assertEqual(cfg_mod.resolve_csv_watch_dir(None), Path.home() / "Downloads")

        with tempfile.TemporaryDirectory() as td:
            custom_dir = Path(td) / "csv_in"
            custom_dir.mkdir()
            self.assertEqual(cfg_mod.resolve_csv_watch_dir(str(custom_dir)), custom_dir)

            app = widget_mod.GcpCreditWebViewApp(smoke_test=True)
            res = app.set_csv_watch_dir(str(custom_dir))
            self.assertTrue(res["ok"])
            self.assertEqual(res["watch_dir"], str(custom_dir))
            self.assertEqual(res["resolved_dir"], str(custom_dir))
            self.assertEqual(app.app_config["csv_sync"]["watch_dir"], str(custom_dir))

            res_reset = app.set_csv_watch_dir("")
            self.assertTrue(res_reset["ok"])
            self.assertEqual(res_reset["watch_dir"], "")
            self.assertEqual(res_reset["resolved_dir"], str(Path.home() / "Downloads"))

            # Missing folder state payload flag
            missing_dir = Path(td) / "does_not_exist"
            cfg_miss = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
            cfg_miss["csv_sync"]["watch_downloads"] = True
            cfg_miss["csv_sync"]["watch_dir"] = str(missing_dir)
            bq_m, mon_m = gcp_client.make_demo_snapshot(cfg_miss)
            self.assertTrue(widget_mod.build_state_payload(cfg_miss, bq_m, mon_m)["watch_dir_missing"])
            cfg_miss["csv_sync"]["watch_downloads"] = False
            self.assertFalse(widget_mod.build_state_payload(cfg_miss, bq_m, mon_m)["watch_dir_missing"])

            # Existing CSV is imported immediately when skip_existing=False (newly picked custom folder)
            import time

            gcp_csv = (
                "Credit name,Status,Remaining value,Original value,Credit ID,Start date,End date\n"
                '"Free Trial","Available","$300.00","$300.00","trial-exist","Dec 1, 2026","Mar 1, 2027"\n'
            )
            (custom_dir / "already_here.csv").write_text(gcp_csv, encoding="utf-8-sig")
            got: list[int] = []
            watcher = csv_watcher.DownloadsCsvWatcher(
                on_imported=lambda rows, _p, _d: (got.append(len(rows)) or True),
                watch_dir=custom_dir,
                auto_cleanup=False,
                poll_interval=0.5,
                stable_wait=0.05,
                skip_existing=False,
            )
            watcher.start()
            try:
                deadline = time.monotonic() + 2.0
                while not got and time.monotonic() < deadline:
                    time.sleep(0.05)
            finally:
                watcher.stop()
            self.assertEqual(got, [1])

            # Missing -> restored dir status callback
            statuses: list[bool] = []
            sw = csv_watcher.DownloadsCsvWatcher(
                on_imported=lambda *_args: True,
                watch_dir=missing_dir,
                auto_cleanup=False,
                on_dir_status=statuses.append,
            )
            sw._scan_once()
            missing_dir.mkdir()
            sw._scan_once()
            self.assertEqual(statuses, [False, True])

    def test_csv_watcher_initial_scan_imports_only_newest_credit_csv(self) -> None:
        import os
        from unittest import mock

        old_csv = (
            "Credit name,Status,Remaining value,Original value,Credit ID,Start date,End date\n"
            '"Old Credit","Available","$100.00","$100.00","trial-old","Nov 1, 2026","Feb 1, 2027"\n'
        )
        new_csv = (
            "Credit name,Status,Remaining value,Original value,Credit ID,Start date,End date\n"
            '"New Credit","Available","$300.00","$300.00","trial-new","Dec 1, 2026","Mar 1, 2027"\n'
        )
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            p_old = d / "a_old.csv"
            p_new = d / "b_new.csv"
            p_other = d / "z_unrelated.csv"
            p_old.write_text(old_csv, encoding="utf-8-sig")
            p_new.write_text(new_csv, encoding="utf-8-sig")
            p_other.write_text("col1,col2,col3\n1,2,3\n", encoding="utf-8")

            os.utime(p_old, (1_700_000_100, 1_700_000_100))
            os.utime(p_new, (1_700_000_200, 1_700_000_200))
            os.utime(p_other, (1_700_000_300, 1_700_000_300))

            imported: list[tuple[str, float]] = []
            watcher = csv_watcher.DownloadsCsvWatcher(
                on_imported=lambda rows, path, _d: (imported.append((path.name, rows[0]["remaining_amount"])) or True),
                watch_dir=d,
                auto_cleanup=True,
                skip_existing=False,
                stable_wait=0.05,
            )
            with mock.patch.object(csv_watcher, "move_to_recycle_bin", return_value=True) as rec:
                watcher._scan_once(latest_only=True)
                # Subsequent normal poll must NOT pick up the older CSV
                watcher._scan_once()
                self.assertEqual(imported, [("b_new.csv", 300.0)])
                self.assertEqual(rec.call_count, 1)
                self.assertEqual(rec.call_args[0][0], p_new)
                self.assertTrue(p_old.exists())
                self.assertTrue(p_other.exists())

            # When newest CSV matches last_hash, neither newest nor older CSV is imported or recycled
            new_hash = csv_watcher.file_sha256(p_new)
            imported2: list[str] = []
            watcher2 = csv_watcher.DownloadsCsvWatcher(
                on_imported=lambda _rows, path, _d: (imported2.append(path.name) or True),
                watch_dir=d,
                auto_cleanup=True,
                initial_hash=new_hash,
                skip_existing=False,
                stable_wait=0.05,
            )
            with mock.patch.object(csv_watcher, "move_to_recycle_bin", return_value=True) as rec2:
                watcher2._scan_once(latest_only=True)
                watcher2._scan_once()
                self.assertEqual(imported2, [])
                self.assertEqual(rec2.call_count, 0)

    def test_resolve_app_dirs_source_frozen_and_portable(self) -> None:
        import tempfile

        src_bundle, src_data = cfg_mod.resolve_app_dirs(frozen=False)
        self.assertEqual(src_bundle, src_data)
        self.assertEqual(src_bundle, Path(cfg_mod.__file__).resolve().parent)

        with tempfile.TemporaryDirectory() as td:
            exe_dir = Path(td) / "bin"
            exe_dir.mkdir()
            exe_path = exe_dir / "GCP-Credit-Monitor.exe"
            meipass = Path(td) / "_meipass"
            local_app = Path(td) / "local"

            b1, d1 = cfg_mod.resolve_app_dirs(
                frozen=True, executable=exe_path, meipass=meipass, localappdata=str(local_app)
            )
            self.assertEqual(b1, meipass)
            self.assertEqual(d1, local_app / "GCPCreditMonitor")

            # Portable mode: config.json beside the .exe overrides data_dir
            (exe_dir / "config.json").write_text("{}", encoding="utf-8")
            b2, d2 = cfg_mod.resolve_app_dirs(
                frozen=True, executable=exe_path, meipass=meipass, localappdata=str(local_app)
            )
            self.assertEqual(b2, meipass)
            self.assertEqual(d2, exe_dir.resolve())

    def test_startup_vbs_for_exe_and_cleanup(self) -> None:
        import tempfile
        from unittest import mock
        import startup

        with tempfile.TemporaryDirectory() as td:
            fake_exe = Path(td) / "GCP-Credit-Monitor.exe"
            fake_exe.write_bytes(b"MZ")
            fake_startup_vbs = Path(td) / "Startup" / "GCPCreditWidget.vbs"
            with mock.patch.object(startup, "get_startup_path", return_value=fake_startup_vbs):
                ok, _ = startup.set_startup_enabled(True, target_vbs=fake_exe, lang="en")
                self.assertTrue(ok)
                self.assertTrue(fake_startup_vbs.exists())
                content = fake_startup_vbs.read_text(encoding="utf-16")
                self.assertIn('shell.Run """" & target & """", 0, False', content)
                self.assertNotIn("wscript.exe", content.lower())
                ok_off, _ = startup.set_startup_enabled(False, lang="en")
                self.assertTrue(ok_off)
                self.assertFalse(fake_startup_vbs.exists())

    def test_multi_currency_helpers_csv_bq_and_demo(self) -> None:
        # Helpers
        self.assertEqual(cfg_mod.detect_currency_from_text("$300.00"), "USD")
        self.assertEqual(cfg_mod.detect_currency_from_text("US$12.34"), "USD")
        self.assertEqual(cfg_mod.detect_currency_from_text("₩13,436"), "KRW")
        self.assertEqual(cfg_mod.detect_currency_from_text("€50.00"), "EUR")
        self.assertEqual(cfg_mod.detect_currency_from_text("£20.00"), "GBP")
        self.assertEqual(cfg_mod.detect_currency_from_text("¥45,000"), "JPY")
        self.assertEqual(cfg_mod.format_money(300.0, "USD"), "$300.00")
        self.assertEqual(cfg_mod.format_money(0.084, "USD"), "$0.08")
        self.assertEqual(cfg_mod.format_money(-0.001, "USD"), "$0.00")
        self.assertEqual(cfg_mod.format_money(10698.2, "KRW"), "₩10,698")
        self.assertEqual(cfg_mod.format_money(12.5, "EUR"), "€12.50")
        self.assertEqual(cfg_mod.format_money(1200.0, "JPY"), "¥1,200")

        # Backward compat migration: explicit non-KRW currency_symbol promotes to currency
        migrated = cfg_mod.validate_and_clamp_config({"currency_symbol": "$"})
        self.assertEqual(migrated["currency"], "USD")

        # USD CSV import -> parsed item carries currency='USD', payload shows $300.00 & Vertex in USD
        usd_csv = (
            "Credit name,Status,Remaining value,Original value,Credit ID,Start date,End date\n"
            '"Free Trial","Available","$300.00","$300.00","trial-usd-1","Dec 1, 2026","Mar 1, 2027"\n'
        )
        parsed = gcp_client.parse_gcp_credits_csv(usd_csv)
        self.assertEqual(parsed[0]["currency"], "USD")
        cfg_usd = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg_usd["service_account_path"] = "C:\\dummy\\sa.json"
        cfg_usd["credits"] = parsed
        cfg_usd["credit"] = {
            "name": "Free Trial",
            "original_amount": 300.0,
            "baseline_remaining": 300.0,
            "baseline_since": "2026-12-01T00:00:00+09:00",
            "expires_at": "2027-03-01",
            "monthly_budget_limit": 20.0,
        }
        bq_usd = gcp_client.BillingSnapshot(
            currency="USD",
            remaining_amount=300.0,
            original_amount=300.0,
            remaining_pct=100.0,
            budget_limit=20.0,
            has_data=True,
            is_demo=False,
        )
        mon_usd = gcp_client.VertexTokenSnapshot(
            today_estimated_usd=0.08,
            today_estimated_krw=116.0,
            last_1h_estimated_usd=0.02,
            last_1h_estimated_krw=29.0,
            models=[gcp_client.ModelTokenUsage(model_id="gemini-3.8-flash", input_tokens=1000, output_tokens=500, estimated_usd=0.08)],
            has_data=True,
            is_demo=False,
        )
        st_usd_ko = widget_mod.build_state_payload(cfg_usd, bq_usd, mon_usd)
        self.assertEqual(st_usd_ko["currency_code"], "USD")
        self.assertEqual(st_usd_ko["remaining_text"], "$300.00")
        self.assertEqual(st_usd_ko["original_text"], "$300.00")
        self.assertEqual(st_usd_ko["vertex_today_cost_text"], "~$0.08")
        self.assertEqual(st_usd_ko["vertex_1h_cost_text"], "~$0.02")
        self.assertIn("~$0.08", st_usd_ko["top_model_meta"])

        # Live KRW BQ keeps ₩ even when UI language is English
        cfg_krw_en = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg_krw_en["language"] = "en"
        cfg_krw_en["service_account_path"] = "C:\\dummy\\sa.json"
        bq_krw = gcp_client.BillingSnapshot(
            currency="KRW",
            remaining_amount=10698.0,
            original_amount=13436.0,
            remaining_pct=79.6,
            has_data=True,
            is_demo=False,
        )
        st_krw_en = widget_mod.build_state_payload(cfg_krw_en, bq_krw, mon_usd)
        self.assertEqual(st_krw_en["currency_code"], "KRW")
        self.assertEqual(st_krw_en["remaining_text"], "₩10,698")
        self.assertEqual(st_krw_en["vertex_today_cost_text"], "~₩116")

        # Built-in DEMO mode switches ₩ (ko) <-> $300.00 (en)
        cfg_demo_en = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg_demo_en["language"] = "en"
        bq_d, mon_d = gcp_client.make_demo_snapshot(cfg_demo_en)
        st_d = widget_mod.build_state_payload(cfg_demo_en, bq_d, mon_d)
        self.assertEqual(st_d["currency_code"], "USD")
        self.assertEqual(st_d["original_text"], "$300.00")
        self.assertEqual(st_d["credits_list"][0]["original_text"], "$300.00")

        # EUR account keeps Vertex AI cost honestly in USD rather than KRW FX
        cfg_eur = copy.deepcopy(cfg_usd)
        cfg_eur["currency"] = "EUR"
        bq_eur = gcp_client.BillingSnapshot(currency="EUR", remaining_amount=50.0, original_amount=100.0, remaining_pct=50.0, has_data=True)
        st_eur = widget_mod.build_state_payload(cfg_eur, bq_eur, mon_usd)
        self.assertEqual(st_eur["remaining_text"], "€50.00")
        self.assertEqual(st_eur["vertex_today_cost_text"], "~$0.08")

    def test_csv_watcher_cleanup_only_on_success(self) -> None:
        from unittest import mock

        gcp_csv = (
            "Credit name,Status,Remaining value,Original value,Credit ID,Start date,End date\n"
            '"Free Trial","Available","$300.00","$300.00","trial-1","Dec 1, 2026","Mar 1, 2027"\n'
        )
        with tempfile.TemporaryDirectory() as td:
            d1, d2, d3 = Path(td) / "c1", Path(td) / "c2", Path(td) / "c3"
            for sub in (d1, d2, d3):
                sub.mkdir()

            # Case 1: callback raises -> NO recycle, NO hash update, file remains
            p1 = d1 / "fail_exc.csv"
            p1.write_text(gcp_csv, encoding="utf-8-sig")
            w1 = csv_watcher.DownloadsCsvWatcher(
                on_imported=lambda *_args: (_ for _ in ()).throw(RuntimeError("save failed")),
                watch_dir=d1,
                auto_cleanup=True,
                poll_interval=0.1,
                stable_wait=0.05,
            )
            with mock.patch.object(csv_watcher, "move_to_recycle_bin", return_value=True) as rec:
                w1._scan_once()
                self.assertEqual(rec.call_count, 0)
                self.assertEqual(w1._last_hash, "")
                self.assertTrue(p1.exists())

            # Case 2: callback returns {"ok": False} -> NO recycle, NO hash update, file remains
            p2 = d2 / "fail_dict.csv"
            p2.write_text(gcp_csv, encoding="utf-8-sig")
            w2 = csv_watcher.DownloadsCsvWatcher(
                on_imported=lambda *_args: {"ok": False},
                watch_dir=d2,
                auto_cleanup=True,
                poll_interval=0.1,
                stable_wait=0.05,
            )
            with mock.patch.object(csv_watcher, "move_to_recycle_bin", return_value=True) as rec:
                w2._scan_once()
                self.assertEqual(rec.call_count, 0)
                self.assertEqual(w2._last_hash, "")
                self.assertTrue(p2.exists())

            # Case 3: callback returns {"ok": True} -> recycle CALLED, hash UPDATED
            p3 = d3 / "ok.csv"
            p3.write_text(gcp_csv, encoding="utf-8-sig")
            w3 = csv_watcher.DownloadsCsvWatcher(
                on_imported=lambda *_args: {"ok": True},
                watch_dir=d3,
                auto_cleanup=True,
                poll_interval=0.1,
                stable_wait=0.05,
            )
            with mock.patch.object(csv_watcher, "move_to_recycle_bin", return_value=True) as rec:
                w3._scan_once()
                self.assertEqual(rec.call_count, 1)
                self.assertEqual(rec.call_args[0][0], p3)
                self.assertNotEqual(w3._last_hash, "")

    def test_updater_semver_and_fetch_latest_release(self) -> None:
        from unittest import mock

        self.assertEqual(updater.parse_semver("v1.2.3"), (1, 2, 3))
        self.assertEqual(updater.parse_semver("1.0.0"), (1, 0, 0))
        self.assertEqual(updater.parse_semver("V2.10.4-rc.1"), (2, 10, 4))
        self.assertIsNone(updater.parse_semver("invalid"))
        self.assertIsNone(updater.parse_semver("1.2"))

        self.assertTrue(updater.is_newer_version("1.1.3", "1.1.2"))
        self.assertTrue(updater.is_newer_version("v1.2.0", "1.1.9"))
        self.assertTrue(updater.is_newer_version("2.0.0", "1.99.99"))
        self.assertFalse(updater.is_newer_version("1.1.2", "1.1.2"))
        self.assertFalse(updater.is_newer_version("1.1.1", "1.1.2"))
        self.assertTrue(updater.is_newer_version("1.2.0", "1.2.0-beta.1"))
        self.assertFalse(updater.is_newer_version("1.2.0-beta.1", "1.2.0"))
        self.assertFalse(updater.is_newer_version("bad", "1.1.2"))

        self.assertEqual(
            updater.sanitize_release_url("https://github.com/daivdkim/gcp-credit-monitor/releases/tag/v1.1.3"),
            "https://github.com/daivdkim/gcp-credit-monitor/releases/tag/v1.1.3",
        )
        self.assertEqual(
            updater.sanitize_release_url("https://evil.example.com/setup.exe"),
            updater.GITHUB_RELEASES_URL,
        )

        class _FakeResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *_args) -> bool:
                return False

        # Newer final release with unsafe URL falls back cleanly
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp({
            "tag_name": "v1.2.0",
            "html_url": "https://evil.example.com/bad",
            "draft": False,
            "prerelease": False,
        })):
            res = updater.fetch_latest_release("1.1.2")
            self.assertEqual(res, {"version": "1.2.0", "url": updater.GITHUB_RELEASES_URL, "has_update": True})

        # Same version
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp({
            "tag_name": "v1.1.2",
            "html_url": "https://github.com/daivdkim/gcp-credit-monitor/releases/tag/v1.1.2",
        })):
            res = updater.fetch_latest_release("1.1.2")
            self.assertIsNotNone(res)
            self.assertFalse(res["has_update"])

        # Draft & prerelease ignored
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp({"tag_name": "v9.9.9", "draft": True})):
            self.assertIsNone(updater.fetch_latest_release("1.1.2"))
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp({"tag_name": "v9.9.9", "prerelease": True})):
            self.assertIsNone(updater.fetch_latest_release("1.1.2"))

        # Offline error ignored silently
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertIsNone(updater.fetch_latest_release("1.1.2"))

    def test_update_config_payload_taskbar_and_tray(self) -> None:
        from unittest import mock

        raw = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        raw["update_check"] = {"enabled": True, "dismissed_version": "v1.1.3", "notified_version": "V1.1.3"}
        clean = cfg_mod.validate_and_clamp_config(raw)
        self.assertEqual(clean["update_check"], {"enabled": True, "dismissed_version": "1.1.3", "notified_version": "1.1.3"})

        bq, mon = gcp_client.make_demo_snapshot(clean)
        info_new = {"version": "1.1.4", "url": "https://github.com/daivdkim/gcp-credit-monitor/releases/tag/v1.1.4", "has_update": True}

        # Active & not dismissed -> banner + dot + tooltip + right-click version
        p_show = widget_mod.build_state_payload(clean, bq, mon, update_info=info_new)
        self.assertTrue(p_show["update"]["available"])
        self.assertFalse(p_show["update"]["dismissed"])
        self.assertEqual(p_show["update_version"], "1.1.4")
        self.assertTrue(p_show["update_dot"])

        tip_ko = taskbar_band.build_tooltip_text({**p_show, "language": "ko"})
        tip_en = taskbar_band.build_tooltip_text({**p_show, "language": "en"})
        self.assertIn("새 버전 v1.1.4 출시", tip_ko)
        self.assertIn("Update available: v1.1.4", tip_en)

        bmp_plain = taskbar_band.render_taskbar_bitmap({**p_show, "update_dot": False}, dark=True)
        bmp_dot = taskbar_band.render_taskbar_bitmap({**p_show, "update_dot": True}, dark=True)
        self.assertEqual(bmp_plain.size, bmp_dot.size)
        self.assertNotEqual(bmp_plain.tobytes(), bmp_dot.tobytes())

        # Dismissed version -> dot & banner hidden, menu/settings version kept
        info_dismissed = {"version": "1.1.3", "url": updater.GITHUB_RELEASES_URL, "has_update": True}
        p_dis = widget_mod.build_state_payload(clean, bq, mon, update_info=info_dismissed)
        self.assertTrue(p_dis["update"]["available"])
        self.assertTrue(p_dis["update"]["dismissed"])
        self.assertFalse(p_dis["update_dot"])
        self.assertEqual(p_dis["update_version"], "1.1.3")

        # Disabled -> hidden everywhere
        disabled_cfg = copy.deepcopy(clean)
        disabled_cfg["update_check"]["enabled"] = False
        p_off = widget_mod.build_state_payload(disabled_cfg, bq, mon, update_info=info_new)
        self.assertFalse(p_off["update"]["available"])
        self.assertFalse(p_off["update_dot"])
        self.assertEqual(p_off["update_version"], "")

        # TrayController update hooks
        tc = tray.TrayController(
            ui_dispatch=lambda fn: fn(),
            on_toggle_visible=lambda: None,
            on_refresh=lambda: None,
            on_toggle_topmost=lambda: None,
            on_open_settings=lambda: None,
            on_open_console=lambda: None,
            on_quit=lambda: None,
            on_open_update=lambda: None,
        )
        fake_icon = mock.MagicMock()
        tc._icon = fake_icon
        tc.set_update_version("v1.1.4")
        self.assertEqual(tc._update_version, "1.1.4")
        fake_icon.update_menu.assert_called_once()
        self.assertTrue(tc.notify_update("1.1.4", lang="ko"))
        fake_icon.notify.assert_called_once()
        self.assertIn("v1.1.4", fake_icon.notify.call_args[0][0])

    def test_quotas_url_and_renewal_tray_taskbar(self) -> None:
        from unittest import mock

        # build_console_url("quotas") cases
        self.assertEqual(
            widget_mod.build_console_url({}, page="quotas"),
            widget_mod.CONSOLE_QUOTAS_URL,
        )
        self.assertEqual(
            widget_mod.build_console_url({"project_id": "my-proj", "console_authuser": "me@example.com"}, page="quotas"),
            f"{widget_mod.CONSOLE_QUOTAS_URL}?project=my-proj&authuser=me@example.com",
        )
        self.assertEqual(
            widget_mod.build_console_url({"bq_table": "tbl-proj.billing_export.gcp_billing_export_v1_012345_ABCDEF_678901"}, page="quotas"),
            f"{widget_mod.CONSOLE_QUOTAS_URL}?project=tbl-proj",
        )
        self.assertEqual(
            widget_mod.build_console_url({"bq_table": "your-project-id.billing_export.gcp_billing_export_v1_012345_ABCDEF_678901"}, page="quotas"),
            widget_mod.CONSOLE_QUOTAS_URL,
        )

        # renewal_reminder config normalization
        raw = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        raw["renewal_reminder"] = {"notified_date": " 2027-01-18 "}
        clean = cfg_mod.validate_and_clamp_config(raw)
        self.assertEqual(clean["renewal_reminder"]["notified_date"], "2027-01-18")

        # Past start_date triggers renewal_due, tooltip line, and taskbar dot
        old_cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        old_cfg["credits"] = [
            {
                "id": "gdp-2026-01",
                "name": "Google Developer Program Monthly",
                "status": "active",
                "remaining_amount": 10000.0,
                "original_amount": 13436.0,
                "start_date": "2026-01-18",
                "expires_at": "2027-01-18",
                "note": "월간 프로 혜택",
            }
        ]
        bq, mon = gcp_client.make_demo_snapshot(old_cfg)
        p_due = widget_mod.build_state_payload(old_cfg, bq, mon)
        self.assertTrue(p_due["renewal_due"])
        self.assertTrue(p_due["renewal_message"])
        self.assertIn(p_due["renewal_message"], taskbar_band.build_tooltip_text(p_due))

        bmp_plain = taskbar_band.render_taskbar_bitmap({**p_due, "update_dot": False, "renewal_due": False}, dark=True)
        bmp_ren = taskbar_band.render_taskbar_bitmap({**p_due, "update_dot": False, "renewal_due": True}, dark=True)
        self.assertEqual(bmp_plain.size, bmp_ren.size)
        self.assertNotEqual(bmp_plain.tobytes(), bmp_ren.tobytes())

        # TrayController renewal hooks
        tc = tray.TrayController(
            ui_dispatch=lambda fn: fn(),
            on_toggle_visible=lambda: None,
            on_refresh=lambda: None,
            on_toggle_topmost=lambda: None,
            on_open_settings=lambda: None,
            on_open_console=lambda: None,
            on_quit=lambda: None,
            on_open_credits_console=lambda: None,
            on_open_quotas=lambda: None,
        )
        fake_icon = mock.MagicMock()
        tc._icon = fake_icon
        tc.set_renewal_due(True)
        self.assertTrue(tc._renewal_due)
        fake_icon.update_menu.assert_called_once()
        self.assertTrue(tc.notify_renewal("2월 프로 크레딧 갱신 확인 필요", lang="ko"))
        fake_icon.notify.assert_called_once()
        self.assertIn("2월 프로 크레딧", fake_icon.notify.call_args[0][0])


if __name__ == "__main__":
    unittest.main()

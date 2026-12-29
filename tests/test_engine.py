"""Unit tests for WoolRadar 3-mode engine (pure Python, LLM API, subscription AI hosting)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from radar.builder import build_dashboard
from radar.engine import (
    auto_promote_structured_leads,
    build_agent_inbox,
    compute_daily_diff,
    load_perks,
    merge_and_dedupe,
    refresh_expiration_statuses,
    render_daily_markdown_report,
)
from radar.llm_summarizer import summarize_and_extract
from radar.schema import Perk
from radar.sources import SOURCES

ROOT = Path(__file__).resolve().parent.parent


class TestWoolRadarThreeModes(unittest.TestCase):
    def test_catalog_validates_and_has_no_us_cards(self) -> None:
        perks = load_perks(ROOT / "data" / "perks.json")
        self.assertGreaterEqual(len(perks), 35)
        for p in perks:
            self.assertEqual(p.validate(), [], msg=f"Invalid perk {p.id}")
            self.assertNotIn("amex", p.id.lower())
            self.assertNotIn("chase", p.id.lower())

    def test_sources_count_and_no_us_cards(self) -> None:
        self.assertGreaterEqual(len(SOURCES), 24)
        for s in SOURCES:
            self.assertNotIn("doctorofcredit", s["url"].lower())
            self.assertNotIn("uscreditcardguide", s["url"].lower())

    def test_expiration_auto_promotion(self) -> None:
        sample = [
            Perk(
                id="p-soon",
                title="Soon",
                summary="s",
                category="ai_cloud",
                perk_type="limited_drop",
                regions=["global_us"],
                value_label="$10",
                estimated_value_usd=10.0,
                status="active",
                difficulty="easy",
                prerequisites=[],
                stack_triggers=[],
                claim_steps=[],
                anti_trap_warning="",
                expires_at="2026-12-30",
            ),
            Perk(
                id="p-past",
                title="Past",
                summary="s",
                category="ai_cloud",
                perk_type="limited_drop",
                regions=["global_us"],
                value_label="$10",
                estimated_value_usd=10.0,
                status="active",
                difficulty="easy",
                prerequisites=[],
                stack_triggers=[],
                claim_steps=[],
                anti_trap_warning="",
                expires_at="2026-12-20",
            ),
        ]
        refreshed = refresh_expiration_statuses(sample, today=date(2026, 12, 27), soon_days=7)
        by_id = {p.id: p for p in refreshed}
        self.assertEqual(by_id["p-soon"].status, "expiring_soon")
        self.assertEqual(by_id["p-past"].status, "expired")

    def test_pure_python_deterministic_epic_promoter(self) -> None:
        cands = [
            {
                "source_id": "epic_official_api",
                "title": "[Epic 当前免费] BrandNewMysteryGame",
                "url": "https://store.epicgames.com/zh-CN/p/brand-new-mystery",
                "snippet": "限时免费领",
                "value_hint": "原价 ¥128 → ¥0",
            }
        ]
        promoted = auto_promote_structured_leads(cands, [], "2026-12-27")
        self.assertEqual(len(promoted), 1)
        self.assertEqual(promoted[0].validate(), [])
        self.assertIn("BrandNewMysteryGame", promoted[0].title)

    def test_api_mode_fallback_without_key(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            res = summarize_and_extract([], [], today_str="2026-12-27")
            self.assertFalse(res["ok"])
            self.assertEqual(res["mode"], "python")

    def test_api_mode_extracts_summary_and_valid_perk(self) -> None:
        fake_reply = json.dumps(
            {
                "headline": "今日新增 1 条高价值测试羊毛",
                "bullets": ["测试要点 1", "测试要点 2"],
                "new_perks": [
                    {
                        "id": "api-extracted-demo-perk",
                        "title": "演示云服务免费 $50 额度",
                        "summary": "注册免绑卡送 $50。",
                        "category": "ai_cloud",
                        "perk_type": "free_credit",
                        "regions": ["global_us"],
                        "value_label": "$50 额度",
                        "estimated_value_usd": 50,
                        "difficulty": "easy",
                        "source_name": "Dev.to",
                        "source_url": "https://example.com/free50",
                    }
                ],
            },
            ensure_ascii=False,
        )
        with patch("radar.llm_summarizer._call_chat_completions", return_value=fake_reply):
            res = summarize_and_extract(
                [{"source_name": "Dev.to", "title": "Free $50", "url": "https://example.com/free50"}],
                [],
                today_str="2026-12-27",
                config={"api_key": "test", "base_url": "https://api.example.com/v1", "model": "demo-model"},
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "api")
        self.assertEqual(res["summary"]["headline"], "今日新增 1 条高价值测试羊毛")
        self.assertEqual(len(res["new_perks"]), 1)
        self.assertEqual(res["new_perks"][0].id, "api-extracted-demo-perk")

    def test_agent_mode_inbox_and_dashboard_modes(self) -> None:
        perks = load_perks(ROOT / "data" / "perks.json")
        diff = json.loads((ROOT / "data" / "daily_diff.json").read_text(encoding="utf-8"))
        leads = json.loads((ROOT / "data" / "raw_candidates.json").read_text(encoding="utf-8"))
        summary = json.loads((ROOT / "data" / "ai_summary.json").read_text(encoding="utf-8"))

        inbox = build_agent_inbox(perks, leads.get("candidates", []), "2026-12-27")
        self.assertIn("订阅制 AI 托管任务包", inbox)
        self.assertIn("严禁收录美国银行卡", inbox)

        with tempfile.TemporaryDirectory() as tmp:
            # Pure Python mode must omit ai_summary
            build_dashboard(ROOT / "web", Path(tmp), perks, diff, [], live_leads=leads, ai_summary=summary, run_mode="python")
            data_py = json.loads((Path(tmp) / "data.json").read_text(encoding="utf-8"))
            self.assertEqual(data_py["meta"]["run_mode"], "python")
            self.assertIsNone(data_py["ai_summary"])

            # Agent mode must include ai_summary and daily delta filters
            out_html = build_dashboard(ROOT / "web", Path(tmp), perks, diff, [], live_leads=leads, ai_summary=summary, run_mode="agent")
            data_ag = json.loads((Path(tmp) / "data.json").read_text(encoding="utf-8"))
            self.assertEqual(data_ag["meta"]["run_mode"], "agent")
            self.assertIsNotNone(data_ag["ai_summary"])
            html_txt = out_html.read_text(encoding="utf-8")
            self.assertIn('data-view="added_today"', html_txt)
            self.assertIn('data-view="expiring_today"', html_txt)
            self.assertIn("quick-filter-bar", html_txt)

    def test_daily_diff_and_report_modes(self) -> None:
        prev = load_perks(ROOT / "data" / "snapshots" / "2026-12-26.json")
        curr = refresh_expiration_statuses(load_perks(ROOT / "data" / "perks.json"), today=date(2026, 12, 27))
        diff = compute_daily_diff(prev, curr, "2026-12-26", "2026-12-27")
        md_py = render_daily_markdown_report(curr, diff, run_mode="python")
        self.assertIn("纯 Python 零成本模式", md_py)
        md_ag = render_daily_markdown_report(
            curr,
            diff,
            ai_summary={"generated_by": "agent:demo", "headline": "H", "bullets": ["B1"]},
            run_mode="agent",
        )
        self.assertIn("今日 AI 精编总结", md_ag)


if __name__ == "__main__":
    unittest.main()

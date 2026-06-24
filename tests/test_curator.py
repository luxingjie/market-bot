import unittest
from datetime import datetime

from gary_news_bot.curator import (
    _build_curation_prompt,
    _curation_instructions_for_report,
    _curation_token_budget,
    _load_json_payload,
    _parse_curation,
    _selection_weight_hint,
    _source_authority_hint,
)
from gary_news_bot.models import NewsItem


def parse_titles(content: str) -> list[str]:
    payload = _load_json_payload(content)
    curation = _parse_curation(payload, max_curated_items=10)
    return [item.title for item in curation.curated_items]


class CuratorJsonParsingTests(unittest.TestCase):
    def test_extracts_json_from_code_fence_and_extra_text(self) -> None:
        content = """Here is the JSON:
```json
{"curated_items":[{"title":"A"}],"discarded_titles":[],"notes":[]}
```
Done.
"""
        self.assertEqual(parse_titles(content), ["A"])

    def test_repairs_missing_commas_between_objects_fields_and_strings(self) -> None:
        content = """
{
  "curated_items": [
    {"title": "A"} {"title": "B"}
  ]
  "discarded_titles": ["x" "y"]
  "notes": ["n"]
}
"""
        payload = _load_json_payload(content)
        curation = _parse_curation(payload, max_curated_items=10)

        self.assertEqual([item.title for item in curation.curated_items], ["A", "B"])
        self.assertEqual(curation.discarded_titles, ["x", "y"])
        self.assertEqual(curation.notes, ["n"])

    def test_closes_truncated_response_after_complete_item(self) -> None:
        content = """
{
  "curated_items": [
    {
      "title": "A",
      "category": "markets",
      "importance": 8,
      "confidence": "high",
      "verification": "single source",
      "why_it_matters": "market relevance",
      "market_impact": "watch risk appetite",
      "related_assets": ["SPY"],
      "source_names": ["Reuters"],
      "source_links": ["https://example.com/a"]
    }
"""
        self.assertEqual(parse_titles(content), ["A"])

    def test_escapes_raw_newlines_inside_strings(self) -> None:
        content = '{"curated_items":[{"title":"Line one\nLine two"}],"discarded_titles":[],"notes":[]}'

        self.assertEqual(parse_titles(content), ["Line one\nLine two"])

    def test_preserves_new_energy_storage_and_auto_categories(self) -> None:
        content = """
{
  "curated_items": [
    {"title": "电力设备订单增长", "category": "new_energy"},
    {"title": "独立储能电站并网", "category": "storage"},
    {"title": "智能驾驶产业链催化", "category": "autos"}
  ],
  "discarded_titles": [],
  "notes": []
}
"""
        payload = _load_json_payload(content)
        curation = _parse_curation(payload, max_curated_items=10)

        self.assertEqual([item.category for item in curation.curated_items], ["new_energy", "storage", "autos"])

    def test_curation_token_budget_is_raised_for_larger_batches(self) -> None:
        self.assertEqual(_curation_token_budget(80), 18000)

    def test_source_authority_hint_prioritizes_official_and_major_news(self) -> None:
        official = NewsItem(
            title="Fed releases statement",
            link="https://www.federalreserve.gov/newsevents/pressreleases/a.htm",
            source="Federal Reserve",
            category="macro",
            published_at=None,
        )
        major_news = NewsItem(
            title="Reuters reports policy update",
            link="https://www.reuters.com/world/a",
            source="Reuters",
            category="geopolitics",
            published_at=None,
        )
        social = NewsItem(
            title="热榜讨论",
            link="https://example.com/a",
            source="NewsNow Weibo",
            category="front_page",
            published_at=None,
        )

        self.assertEqual(_source_authority_hint(official), "official_primary")
        self.assertEqual(_source_authority_hint(major_news), "major_news")
        self.assertEqual(_source_authority_hint(social), "social_or_community")

    def test_curation_prompt_includes_source_authority_hint(self) -> None:
        item = NewsItem(
            title="新华社发布产业政策",
            link="https://example.com/a",
            source="新华社",
            category="markets",
            published_at=None,
            summary="政策细节",
        )

        prompt = _build_curation_prompt(
            [item],
            report_date=datetime(2026, 5, 25),
            language="zh-CN",
            max_curated_items=80,
        )

        self.assertIn("source_authority=major_news", prompt)
        self.assertIn("source=新华社", prompt)

    def test_daily_curation_prompt_uses_original_foreign_and_ai_selection_weight(self) -> None:
        item = NewsItem(
            title="AI infrastructure spending accelerates",
            link="https://www.reuters.com/technology/a",
            source="Reuters",
            category="ai_technology",
            published_at=None,
            summary="Artificial intelligence data center demand rises.",
        )

        selection_weight, reasons = _selection_weight_hint(item)
        prompt = _build_curation_prompt(
            [item],
            report_date=datetime(2026, 5, 25),
            language="zh-CN",
            max_curated_items=80,
        )

        self.assertAlmostEqual(selection_weight, 1.3225)
        self.assertEqual(reasons, "foreign_news:+15%,ai_tag:+15%")
        self.assertIn("selection_weight=1.32x", prompt)
        self.assertIn("selection_boosts=foreign_news:+15%,ai_tag:+15%", prompt)
        self.assertNotIn("report_type: market_recap", prompt)

    def test_market_recap_curation_prompt_penalizes_foreign_news_and_boosts_ai(self) -> None:
        item = NewsItem(
            title="AI infrastructure spending accelerates",
            link="https://www.reuters.com/technology/a",
            source="Reuters",
            category="ai_technology",
            published_at=None,
            summary="Artificial intelligence data center demand rises.",
        )

        selection_weight, reasons = _selection_weight_hint(item, report_type="market_recap")
        prompt = _build_curation_prompt(
            [item],
            report_date=datetime(2026, 5, 25),
            language="zh-CN",
            max_curated_items=80,
            report_type="market_recap",
        )

        self.assertAlmostEqual(selection_weight, 0.9775)
        self.assertEqual(reasons, "foreign_news:-15%,ai_tag:+15%")
        self.assertIn("report_type: market_recap", prompt)
        self.assertIn("selection_weight=0.98x", prompt)
        self.assertIn("selection_boosts=foreign_news:-15%,ai_tag:+15%", prompt)

    def test_curation_prompt_boosts_storage_news(self) -> None:
        item = NewsItem(
            title="独立储能电站并网规模提升",
            link="https://example.com/storage",
            source="财联社",
            category="markets",
            published_at=None,
            summary="新型储能系统和电化学储能需求继续改善",
        )

        selection_weight, reasons = _selection_weight_hint(item)
        prompt = _build_curation_prompt(
            [item],
            report_date=datetime(2026, 5, 25),
            language="zh-CN",
            max_curated_items=80,
        )

        self.assertAlmostEqual(selection_weight, 1.2)
        self.assertEqual(reasons, "storage_tag:+20%")
        self.assertIn("selection_weight=1.20x", prompt)
        self.assertIn("selection_boosts=storage_tag:+20%", prompt)

    def test_market_recap_curation_does_not_apply_daily_storage_boost(self) -> None:
        item = NewsItem(
            title="独立储能电站并网规模提升",
            link="https://example.com/storage",
            source="财联社",
            category="markets",
            published_at=None,
            summary="新型储能系统和电化学储能需求继续改善",
        )

        selection_weight, reasons = _selection_weight_hint(item, report_type="market_recap")

        self.assertAlmostEqual(selection_weight, 1.0)
        self.assertEqual(reasons, "none")

    def test_curation_system_instructions_are_report_specific(self) -> None:
        daily = _curation_instructions_for_report("daily")
        market_recap = _curation_instructions_for_report("market_recap")

        self.assertIn("Foreign-language news and AI/artificial-intelligence tagged news each receive a +15%", daily)
        self.assertIn("energy-storage tagged news receives a +20%", daily)
        self.assertNotIn("De-prioritize US-equity-only stories", daily)
        self.assertIn("A-share and Hong Kong post-market review", market_recap)
        self.assertIn("Foreign-language news carries a -15%", market_recap)
        self.assertNotIn("energy-storage tagged news receives a +20%", market_recap)
        self.assertIn("De-prioritize US-equity-only stories", market_recap)
        self.assertIn("financials/banks/insurance/securities/brokerages", market_recap)

    def test_market_recap_curation_scope_keeps_combined_financial_sector(self) -> None:
        item = NewsItem(
            title="银行保险证券板块轮动走强",
            link="https://example.com/financials",
            source="财联社",
            category="markets",
            published_at=None,
            summary="券商与非银金融活跃，资金回流大金融方向",
        )

        prompt = _build_curation_prompt(
            [item],
            report_date=datetime(2026, 5, 25),
            language="zh-CN",
            max_curated_items=80,
            report_type="market_recap",
        )

        self.assertIn("combined 银行/保险/证券 sector", prompt)


if __name__ == "__main__":
    unittest.main()

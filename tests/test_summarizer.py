import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from gary_news_bot.models import CuratedNewsItem, MarketBriefing, NewsCuration, NewsItem
from gary_news_bot.summarizer import REPORT_TYPE_MARKET_RECAP, build_digest


def empty_market_briefing() -> MarketBriefing:
    return MarketBriefing(
        us_indices=[],
        china_indices=[],
        large_moves=[],
    )


class SummarizerStatusTests(unittest.TestCase):
    def test_build_digest_reports_deepseek_curation_and_generation_status(self) -> None:
        statuses = []
        calls = []
        fake_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kwargs: calls.append(kwargs)
                    or SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="digest"))])
                )
            )
        )
        curation = NewsCuration(
            curated_items=[
                CuratedNewsItem(
                    title="电力设备订单增长",
                    category="new_energy",
                    importance=8,
                    confidence="medium",
                    verification="single source",
                    why_it_matters="sector catalyst",
                    market_impact="watch equipment chain",
                    related_assets=["电力设备"],
                    source_names=["财联社"],
                    source_links=["https://example.com/a"],
                )
            ],
            discarded_titles=[],
            notes=[],
        )
        news = [
            NewsItem(
                title="电力设备订单增长",
                link="https://example.com/a",
                source="财联社",
                category="markets",
                published_at=None,
            )
        ]

        with (
            patch("gary_news_bot.summarizer.OpenAI", return_value=fake_client),
            patch("gary_news_bot.summarizer.curate_news_with_deepseek", return_value=curation) as curate_news,
        ):
            digest = build_digest(
                api_key="key",
                model="deepseek-v4-pro",
                base_url="https://api.deepseek.com",
                news_items=news,
                market_briefing=empty_market_briefing(),
                report_date=datetime(2026, 5, 25),
                language="zh-CN",
                curation_max_items=80,
                status_callback=statuses.append,
            )

        self.assertEqual(digest, "digest")
        self.assertEqual(curate_news.call_args.kwargs["report_type"], "daily")
        self.assertIn("Gary 策略晨报", calls[0]["messages"][0]["content"])
        self.assertNotIn("Gary 盘后报告", calls[0]["messages"][0]["content"])
        self.assertTrue(any("DeepSeek 新闻筛选完成：精选 1 条" in status for status in statuses))
        self.assertTrue(any("晨报生成完成" in status for status in statuses))

    def test_prompt_includes_market_validation_notes(self) -> None:
        from gary_news_bot.summarizer import _build_prompt

        briefing = MarketBriefing(
            us_indices=[],
            china_indices=[],
            large_moves=[],
            validation_notes=[
                "US equities are closed on 2026-05-25 for Memorial Day; US index quotes should be treated as the prior trading session close, not today's live session."
            ],
        )

        prompt = _build_prompt(
            [],
            briefing,
            report_date=datetime(2026, 5, 25),
            language="zh-CN",
        )

        self.assertIn("Market validation notes:", prompt)
        self.assertIn("Memorial Day", prompt)
        self.assertIn("prior trading session close", prompt)

    def test_prompt_treats_storage_as_dedicated_focus_and_keeps_professional_market_snapshot(self) -> None:
        from gary_news_bot.summarizer import _build_prompt

        prompt = _build_prompt(
            [],
            empty_market_briefing(),
            report_date=datetime(2026, 5, 25),
            language="zh-CN",
        )

        self.assertIn("储能/电池", prompt)
        self.assertIn("Do not cap storage to one incidental bullet", prompt)
        self.assertIn("risk appetite", prompt)
        self.assertIn("rates/FX transmission", prompt)
        self.assertIn("China-US divergence", prompt)
        self.assertIn("US market indices:", prompt)

    def test_prompt_makes_us_macro_indicators_conditional_on_news(self) -> None:
        from gary_news_bot.summarizer import _build_prompt

        prompt = _build_prompt(
            [],
            empty_market_briefing(),
            report_date=datetime(2026, 5, 25),
            language="zh-CN",
        )

        self.assertIn("US Treasury yields", prompt)
        self.assertIn("US CPI", prompt)
        self.assertIn("PCE", prompt)
        self.assertIn("only if the supplied news", prompt)
        self.assertIn("do not add generic CPI/PCE/yield filler", prompt)

    def test_prompt_avoids_normal_trading_day_schedule_filler(self) -> None:
        from gary_news_bot.summarizer import INSTRUCTIONS, _build_prompt

        prompt = _build_prompt(
            [],
            empty_market_briefing(),
            report_date=datetime(2026, 5, 26),
            language="zh-CN",
        )

        self.assertIn("do not add a generic \"normal trading day\" schedule sentence", INSTRUCTIONS)
        self.assertIn("Do not mention exchange schedule validation", prompt)

    def test_market_recap_prompt_focuses_a_hk_and_sector_rotation(self) -> None:
        from gary_news_bot.summarizer import _build_prompt

        prompt = _build_prompt(
            [],
            empty_market_briefing(),
            report_date=datetime(2026, 5, 26),
            language="zh-CN",
            report_type=REPORT_TYPE_MARKET_RECAP,
        )

        self.assertIn("report_type: market_recap", prompt)
        self.assertIn("focus on A-share and Hong Kong equities", prompt)
        self.assertIn("sector rotation", prompt)
        self.assertIn("银行/保险/证券", prompt)
        self.assertIn("one combined 银行/保险/证券 financial-sector bullet", prompt)
        self.assertIn("A/HK market indices", prompt)
        self.assertNotIn("US market indices:", prompt)

    def test_daily_prompt_keeps_original_scope_and_not_market_recap_scope(self) -> None:
        from gary_news_bot.summarizer import _build_prompt

        prompt = _build_prompt(
            [],
            empty_market_briefing(),
            report_date=datetime(2026, 5, 26),
            language="zh-CN",
        )

        self.assertIn("US market indices:", prompt)
        self.assertIn("China market indices:", prompt)
        self.assertIn("Large broad-index moves:", prompt)
        self.assertNotIn("report_type: market_recap", prompt)
        self.assertNotIn("A/HK market indices:", prompt)
        self.assertNotIn("银行/保险/证券", prompt)

    def test_build_digest_uses_market_recap_instructions(self) -> None:
        calls = []
        fake_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kwargs: calls.append(kwargs)
                    or SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="digest"))])
                )
            )
        )

        with (
            patch("gary_news_bot.summarizer.OpenAI", return_value=fake_client),
            patch("gary_news_bot.summarizer.curate_news_with_deepseek", return_value=NewsCuration([], [], [])) as curate_news,
        ):
            build_digest(
                api_key="key",
                model="deepseek-v4-pro",
                base_url="https://api.deepseek.com",
                news_items=[],
                market_briefing=empty_market_briefing(),
                report_date=datetime(2026, 5, 25),
                language="zh-CN",
                report_type=REPORT_TYPE_MARKET_RECAP,
            )

        self.assertEqual(curate_news.call_args.kwargs["report_type"], REPORT_TYPE_MARKET_RECAP)
        self.assertIn("盘后市场复盘", calls[0]["messages"][0]["content"])
        self.assertIn("Gary 盘后报告", calls[0]["messages"][0]["content"])
        self.assertIn("Output one bullet named 银行/保险/证券", calls[0]["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()

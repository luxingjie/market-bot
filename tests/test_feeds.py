import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from gary_news_bot.feeds import (
    ArticleFetchResult,
    IMPORTANT_TERMS,
    MARKET_RECAP_IMPORTANT_TERMS,
    SELECTION_PROFILE_MARKET_RECAP,
    collect_news,
    _dedupe,
    _fetch_article_excerpt,
    _fetch_source,
    _score_item,
    _selection_weight_multiplier,
)
from gary_news_bot.models import FeedSource, NewsItem


class NewsNowFeedTests(unittest.TestCase):
    def test_fetches_newsnow_items_as_news_items(self) -> None:
        source = FeedSource(
            name="NewsNow CLS Hot",
            category="markets",
            url="https://newsnow.busiyi.world/api/s?id=cls-hot&latest=1",
            weight=7,
        )
        payload = {
            "status": "success",
            "items": [
                {
                    "title": "A股算力概念走强",
                    "url": "https://example.com/a",
                    "mobileUrl": "https://m.example.com/a",
                    "hot": "1234",
                },
                {
                    "title": "半导体板块午后拉升",
                    "mobileUrl": "https://m.example.com/b",
                },
            ],
        }

        with patch("gary_news_bot.feeds.get_bytes", return_value=json.dumps(payload).encode("utf-8")):
            items = _fetch_source(source, cutoff=datetime(2026, 1, 1, tzinfo=timezone.utc))

        self.assertEqual([item.title for item in items], ["A股算力概念走强", "半导体板块午后拉升"])
        self.assertEqual(items[0].source, "NewsNow CLS Hot")
        self.assertEqual(items[0].category, "markets")
        self.assertEqual(items[0].source_weight, 7)
        self.assertIn("rank #1", items[0].summary)
        self.assertEqual(items[1].link, "https://m.example.com/b")

    def test_chinese_titles_do_not_collapse_to_one_dedupe_key(self) -> None:
        items = [
            NewsItem(
                title="A股算力概念走强",
                link="https://example.com/a",
                source="A",
                category="markets",
                published_at=None,
            ),
            NewsItem(
                title="半导体板块午后拉升",
                link="https://example.com/b",
                source="B",
                category="markets",
                published_at=None,
            ),
        ]

        self.assertEqual(len(_dedupe(items)), 2)

    def test_article_excerpt_extracts_readable_body_text(self) -> None:
        html = """
        <html>
          <head><style>.x{}</style><script>bad()</script></head>
          <body>
            <nav>Subscribe now</nav>
            <article>
              <h1>标题</h1>
              <p>这是第一段正文，包含足够多的信息用于摘要处理。</p>
              <p>这是第二段正文，继续描述数据中心和电网建设相关内容。</p>
            </article>
          </body>
        </html>
        """
        with patch("gary_news_bot.feeds.get_bytes", return_value=html.encode("utf-8")):
            excerpt = _fetch_article_excerpt("https://example.com/a", max_chars=80)

        self.assertIn("第一段正文", excerpt)
        self.assertIn("第二段正文", excerpt)
        self.assertNotIn("bad()", excerpt)
        self.assertNotIn("Subscribe", excerpt)

    def test_chinese_items_receive_score_bonus(self) -> None:
        chinese = NewsItem(
            title="数据中心电力设备需求升温",
            link="https://example.com/cn",
            source="NewsNow CLS Hot",
            category="markets",
            published_at=None,
            summary="",
        )
        english = NewsItem(
            title="General market update",
            link="https://example.com/en",
            source="Example",
            category="markets",
            published_at=None,
            summary="",
        )

        self.assertGreater(_score_item(chinese), _score_item(english))

    def test_new_energy_and_auto_items_receive_priority(self) -> None:
        new_energy_auto = NewsItem(
            title="新能源汽车与光伏逆变器订单超预期",
            link="https://example.com/sector",
            source="NewsNow CLS Hot",
            category="markets",
            published_at=None,
            summary="智能驾驶、锂电池和电力设备产业链资金面改善",
        )
        general = NewsItem(
            title="General business update",
            link="https://example.com/general",
            source="Example",
            category="markets",
            published_at=None,
            summary="",
        )

        self.assertGreater(_score_item(new_energy_auto), _score_item(general))

    def test_storage_items_receive_extra_priority(self) -> None:
        storage = NewsItem(
            title="独立储能电站并网规模提升",
            link="https://example.com/storage",
            source="财联社",
            category="markets",
            published_at=None,
            summary="新型储能系统和电化学储能需求继续改善",
        )
        general_new_energy = NewsItem(
            title="新能源项目建设进展更新",
            link="https://example.com/new-energy",
            source="财联社",
            category="markets",
            published_at=None,
            summary="光伏和风电项目保持推进",
        )

        self.assertGreater(_score_item(storage), _score_item(general_new_energy))
        self.assertAlmostEqual(_selection_weight_multiplier(storage), 1.2)

    def test_photovoltaic_keywords_are_lowered_without_changing_other_sector_weights(self) -> None:
        self.assertEqual(IMPORTANT_TERMS["solar"], 4)
        self.assertEqual(IMPORTANT_TERMS["photovoltaic"], 5)
        self.assertEqual(IMPORTANT_TERMS["光伏"], 6)

        self.assertEqual(IMPORTANT_TERMS["储能"], 12)
        self.assertEqual(IMPORTANT_TERMS["电力设备"], 9)
        self.assertEqual(IMPORTANT_TERMS["新能源汽车"], 9)
        self.assertEqual(IMPORTANT_TERMS["data center"], 8)
        self.assertGreater(IMPORTANT_TERMS["储能"], IMPORTANT_TERMS["光伏"])

    def test_market_recap_profile_keeps_prior_sector_weights(self) -> None:
        self.assertEqual(MARKET_RECAP_IMPORTANT_TERMS["solar"], 6)
        self.assertEqual(MARKET_RECAP_IMPORTANT_TERMS["photovoltaic"], 7)
        self.assertEqual(MARKET_RECAP_IMPORTANT_TERMS["光伏"], 8)
        self.assertEqual(MARKET_RECAP_IMPORTANT_TERMS["储能"], 8)
        self.assertEqual(MARKET_RECAP_IMPORTANT_TERMS["银行板块"], 8)
        self.assertEqual(MARKET_RECAP_IMPORTANT_TERMS["保险板块"], 8)
        self.assertEqual(MARKET_RECAP_IMPORTANT_TERMS["证券板块"], 8)
        self.assertEqual(MARKET_RECAP_IMPORTANT_TERMS["券商"], 8)
        self.assertNotIn("光模块", MARKET_RECAP_IMPORTANT_TERMS)
        self.assertNotIn("hbm", MARKET_RECAP_IMPORTANT_TERMS)
        self.assertNotIn("银行", IMPORTANT_TERMS)
        self.assertNotIn("银行", MARKET_RECAP_IMPORTANT_TERMS)
        self.assertNotIn("bank", MARKET_RECAP_IMPORTANT_TERMS)

        storage = NewsItem(
            title="独立储能电站并网规模提升",
            link="https://example.com/storage",
            source="财联社",
            category="markets",
            published_at=None,
            summary="新型储能系统和电化学储能需求继续改善",
        )

        self.assertAlmostEqual(_selection_weight_multiplier(storage), 1.2)
        self.assertAlmostEqual(
            _selection_weight_multiplier(storage, selection_profile=SELECTION_PROFILE_MARKET_RECAP),
            1.0,
        )

        financials = NewsItem(
            title="银行板块保险股证券板块轮动走强",
            link="https://example.com/financials",
            source="财联社",
            category="markets",
            published_at=None,
            summary="券商股与非银金融活跃，资金回流大金融方向",
        )

        self.assertGreater(
            _score_item(
                financials,
                foreign_language_policy="penalize",
                selection_profile=SELECTION_PROFILE_MARKET_RECAP,
            ),
            _score_item(financials),
        )

        central_bank = NewsItem(
            title="中国人民银行开展逆回购操作",
            link="https://example.com/pboc",
            source="央行",
            category="macro",
            published_at=None,
            summary="央行公开市场操作保持流动性合理充裕",
        )

        self.assertEqual(
            _score_item(
                central_bank,
                foreign_language_policy="penalize",
                selection_profile=SELECTION_PROFILE_MARKET_RECAP,
            ),
            _score_item(central_bank, foreign_language_policy="penalize"),
        )

    def test_daily_foreign_ai_items_keep_original_selection_weight_boosts(self) -> None:
        foreign_ai = NewsItem(
            title="AI infrastructure spending accelerates",
            link="https://example.com/ai",
            source="Reuters",
            category="ai_technology",
            published_at=None,
            summary="Artificial intelligence data center demand rises.",
        )
        chinese_general = NewsItem(
            title="市场消息更新",
            link="https://example.com/cn",
            source="财联社",
            category="markets",
            published_at=None,
            summary="",
        )

        self.assertAlmostEqual(_selection_weight_multiplier(foreign_ai), 1.3225)
        self.assertEqual(_selection_weight_multiplier(chinese_general), 1.0)

    def test_market_recap_foreign_ai_items_receive_ai_boost_after_foreign_penalty(self) -> None:
        foreign_ai = NewsItem(
            title="AI infrastructure spending accelerates",
            link="https://example.com/ai",
            source="Reuters",
            category="ai_technology",
            published_at=None,
            summary="Artificial intelligence data center demand rises.",
        )

        self.assertAlmostEqual(
            _selection_weight_multiplier(foreign_ai, foreign_language_policy="penalize"),
            0.9775,
        )

    def test_market_recap_scoring_boosts_a_hk_rotation_terms_without_changing_daily(self) -> None:
        item = NewsItem(
            title="A股板块轮动提速，港股恒生科技走强",
            link="https://example.com/ah",
            source="财联社",
            category="markets",
            published_at=None,
            summary="北向资金与南向资金均出现活跃线索",
        )

        self.assertGreater(
            _score_item(item, foreign_language_policy="penalize"),
            _score_item(item),
        )

    def test_collect_news_raises_when_all_sources_fail(self) -> None:
        sources = [
            FeedSource(name="Broken A", category="markets", url="https://example.com/a"),
            FeedSource(name="Broken B", category="markets", url="https://example.com/b"),
        ]

        with patch("gary_news_bot.feeds._fetch_source", side_effect=RuntimeError("network down")):
            with self.assertRaisesRegex(RuntimeError, "All 2 news sources failed"):
                collect_news(sources, lookback_hours=24, max_items=10)

    def test_collect_news_reports_source_and_article_progress(self) -> None:
        sources = [
            FeedSource(name=f"Source {idx}", category="markets", url=f"https://example.com/{idx}")
            for idx in range(6)
        ]
        statuses = []

        def fake_fetch_source(source, *, cutoff):
            return [
                NewsItem(
                    title=f"{source.name} 数据中心订单",
                    link=source.url,
                    source=source.name,
                    category=source.category,
                    published_at=None,
                )
            ]

        with (
            patch("gary_news_bot.feeds._fetch_source", side_effect=fake_fetch_source),
            patch(
                "gary_news_bot.feeds._fetch_article_excerpt_result",
                return_value=ArticleFetchResult(text="正文摘录"),
            ),
        ):
            items = collect_news(
                sources,
                lookback_hours=24,
                max_items=6,
                fetch_article_text=True,
                article_text_max_items=3,
                status_callback=statuses.append,
            )

        self.assertEqual(len(items), 6)
        self.assertTrue(any("开始逐个读取 6 个新闻源" in status for status in statuses))
        self.assertTrue(any("已处理 5/6 个" in status for status in statuses))
        self.assertTrue(any("已处理 6/6 个" in status for status in statuses))
        self.assertTrue(any("新闻源读取完成" in status for status in statuses))
        self.assertTrue(any("补全目标 3 条可直连公开网页正文" in status for status in statuses))
        self.assertTrue(any("尝试 3 条，成功 3 条，超时 0、被拦截 0、正文为空 0" in status for status in statuses))

    def test_article_enrichment_prioritizes_direct_links_over_google_news_links(self) -> None:
        source = FeedSource(name="Source", category="markets", url="https://example.com/feed")
        raw_items = [
            NewsItem(
                title="AI芯片与HBM需求升温",
                link="https://news.google.com/rss/articles/example?oc=5",
                source="Google News",
                category="ai_technology",
                published_at=None,
                source_weight=10,
            ),
            NewsItem(
                title="数据中心电力设备订单改善",
                link="https://example.com/direct",
                source="财联社",
                category="markets",
                published_at=None,
                source_weight=0,
            ),
        ]

        def fake_excerpt(link, *, max_chars):
            self.assertEqual(link, "https://example.com/direct")
            return ArticleFetchResult(text="直连网页正文")

        with (
            patch("gary_news_bot.feeds._fetch_source", return_value=raw_items),
            patch("gary_news_bot.feeds._fetch_article_excerpt_result", side_effect=fake_excerpt) as fetch_excerpt,
        ):
            collect_news(
                [source],
                lookback_hours=24,
                max_items=2,
                fetch_article_text=True,
                article_text_max_items=1,
            )

        self.assertEqual(fetch_excerpt.call_count, 1)

    def test_collect_news_rescores_after_article_excerpt(self) -> None:
        source = FeedSource(name="Source", category="markets", url="https://example.com/feed")
        statuses = []

        raw_items = [
            NewsItem(
                title="美股市场更新",
                link="https://example.com/market",
                source="High Weight Source",
                category="markets",
                published_at=None,
                source_weight=20,
            ),
            NewsItem(
                title="公司公告",
                link="https://example.com/storage",
                source="Low Weight Source",
                category="markets",
                published_at=None,
                source_weight=0,
            ),
        ]

        def fake_excerpt(link, *, max_chars):
            if link.endswith("/storage"):
                return ArticleFetchResult(
                    text="独立储能 储能系统 储能电站 电化学储能 energy storage battery storage grid battery BESS"
                )
            return ArticleFetchResult(reason="empty")

        with (
            patch("gary_news_bot.feeds._fetch_source", return_value=raw_items),
            patch("gary_news_bot.feeds._fetch_article_excerpt_result", side_effect=fake_excerpt),
        ):
            items = collect_news(
                [source],
                lookback_hours=24,
                max_items=1,
                fetch_article_text=True,
                article_text_max_items=2,
                status_callback=statuses.append,
            )

        self.assertEqual([item.title for item in items], ["公司公告"])
        self.assertIn("Article excerpt", items[0].summary)
        self.assertTrue(any("正文补全后重新评分" in status for status in statuses))

    def test_market_recap_can_enrich_without_article_rescore(self) -> None:
        source = FeedSource(name="Source", category="markets", url="https://example.com/feed")
        statuses = []
        raw_items = [
            NewsItem(
                title="A股板块轮动提速",
                link="https://example.com/rotation",
                source="财联社",
                category="markets",
                published_at=None,
                summary="沪深市场资金风险偏好改善",
                source_weight=20,
            ),
            NewsItem(
                title="公司公告",
                link="https://example.com/storage",
                source="Low Weight Source",
                category="markets",
                published_at=None,
                source_weight=0,
            ),
        ]

        def fake_excerpt(link, *, max_chars):
            if link.endswith("/storage"):
                return ArticleFetchResult(
                    text="独立储能 储能系统 储能电站 电化学储能 energy storage battery storage grid battery BESS"
                )
            return ArticleFetchResult(reason="empty")

        with (
            patch("gary_news_bot.feeds._fetch_source", return_value=raw_items),
            patch("gary_news_bot.feeds._fetch_article_excerpt_result", side_effect=fake_excerpt),
        ):
            items = collect_news(
                [source],
                lookback_hours=24,
                max_items=1,
                fetch_article_text=True,
                article_text_max_items=2,
                foreign_language_policy="penalize",
                selection_profile=SELECTION_PROFILE_MARKET_RECAP,
                rescore_after_article_text=False,
                status_callback=statuses.append,
            )

        self.assertEqual([item.title for item in items], ["A股板块轮动提速"])
        self.assertNotIn("Article excerpt", items[0].summary)
        self.assertTrue(any("不改变当前报告候选排序" in status for status in statuses))

    def test_article_failure_stats_are_reported(self) -> None:
        sources = [FeedSource(name="Source", category="markets", url="https://example.com/feed")]
        statuses = []
        raw_items = [
            NewsItem(
                title=f"数据中心订单 {idx}",
                link=f"https://example.com/{idx}",
                source="Source",
                category="markets",
                published_at=None,
            )
            for idx in range(4)
        ]
        results = [
            ArticleFetchResult(text="有效正文"),
            ArticleFetchResult(reason="timeout"),
            ArticleFetchResult(reason="blocked"),
            ArticleFetchResult(reason="empty"),
        ]

        with (
            patch("gary_news_bot.feeds._fetch_source", return_value=raw_items),
            patch("gary_news_bot.feeds._fetch_article_excerpt_result", side_effect=results),
        ):
            collect_news(
                sources,
                lookback_hours=24,
                max_items=4,
                fetch_article_text=True,
                article_text_max_items=4,
                status_callback=statuses.append,
            )

        self.assertTrue(
            any("尝试 4 条，成功 1 条，超时 1、被拦截 1、正文为空 1" in status for status in statuses)
        )

    def test_article_min_success_ratio_extends_attempts(self) -> None:
        sources = [FeedSource(name="Source", category="markets", url="https://example.com/feed")]
        statuses = []
        raw_items = [
            NewsItem(
                title=f"数据中心订单 {idx}",
                link=f"https://example.com/{idx}",
                source="Source",
                category="markets",
                published_at=None,
            )
            for idx in range(5)
        ]
        results = [
            ArticleFetchResult(text="有效正文 1"),
            ArticleFetchResult(reason="empty"),
            ArticleFetchResult(reason="empty"),
            ArticleFetchResult(text="有效正文 2"),
            ArticleFetchResult(text="不应继续尝试"),
        ]

        with (
            patch("gary_news_bot.feeds._fetch_source", return_value=raw_items),
            patch("gary_news_bot.feeds._fetch_article_excerpt_result", side_effect=results) as fetch_excerpt,
        ):
            collect_news(
                sources,
                lookback_hours=24,
                max_items=5,
                fetch_article_text=True,
                article_text_max_items=3,
                article_text_min_success_ratio=0.5,
                article_text_max_attempts=5,
                status_callback=statuses.append,
            )

        self.assertEqual(fetch_excerpt.call_count, 4)
        self.assertTrue(any("尝试 4 条，成功 2 条" in status for status in statuses))


if __name__ == "__main__":
    unittest.main()

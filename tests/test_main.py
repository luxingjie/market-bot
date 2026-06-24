import unittest
from types import SimpleNamespace
from unittest.mock import patch

from gary_news_bot import main


def settings() -> SimpleNamespace:
    return SimpleNamespace(
        telegram_bot_token="token",
        telegram_chat_ids=("123",),
        source_file="sources.json",
        news_time="08:00",
        market_recap_enabled=True,
        market_recap_time="16:30",
        market_recap_lookback_hours=8,
        notion_enabled=False,
        notion_api_key="",
        notion_parent_page_id="",
        notion_parent_page_title="Target Reports",
        notion_api_version="2026-03-11",
        notion_timeout_seconds=30,
        timezone="Asia/Shanghai",
        weekdays=(0, 1, 2, 3, 4),
        lookback_hours=36,
        max_items=240,
        fetch_article_text=True,
        article_text_max_items=50,
        article_text_max_chars=1600,
        article_text_min_success_ratio=0.30,
        article_text_max_attempts=80,
        market_move_threshold_pct=1.5,
        deepseek_api_key="key",
        deepseek_model="deepseek-v4-pro",
        deepseek_base_url="https://api.deepseek.com",
        deepseek_curate_news=True,
        deepseek_curation_max_items=80,
        deepseek_timeout_seconds=180,
        language="zh-CN",
    )


def update(text: str, *, update_id: int = 1, date=None) -> dict:
    message = {"chat": {"id": 123}, "text": text}
    if date is not None:
        message["date"] = date
    return {"update_id": update_id, "message": message}


class TelegramCommandThreadingTests(unittest.TestCase):
    def test_schedule_key_changes_when_runtime_schedule_changes(self) -> None:
        original = settings()
        changed = settings()
        changed.news_time = "09:30"

        self.assertNotEqual(main._schedule_key(original), main._schedule_key(changed))

    def test_handle_updates_uses_long_polling_timeout(self) -> None:
        with patch("gary_news_bot.main.get_updates", return_value=[]) as get_updates:
            update_offset = main._handle_updates(settings(), None)

        self.assertIsNone(update_offset)
        get_updates.assert_called_once_with(
            bot_token="token",
            offset=None,
            timeout=main.TELEGRAM_LONG_POLL_TIMEOUT_SECONDS,
            limit=20,
        )

    def test_poll_backoff_doubles_until_capped(self) -> None:
        self.assertEqual(main._increase_poll_backoff(5), 10)
        self.assertEqual(main._increase_poll_backoff(40), 60)
        self.assertEqual(main._increase_poll_backoff(60), 60)

    def test_handle_updates_skips_stale_startup_commands_and_advances_offset(self) -> None:
        stale_update = update("/help", update_id=41, date=100)
        fresh_update = update("/help", update_id=42, date=140)

        with (
            patch("gary_news_bot.main.get_updates", return_value=[stale_update, fresh_update]),
            patch("gary_news_bot.main.send_message") as send_message,
        ):
            update_offset = main._handle_updates(settings(), None, ignore_before_unix=130)

        self.assertEqual(update_offset, 43)
        send_message.assert_called_once()

    def test_market_command_starts_market_recap_job(self) -> None:
        with (
            patch("gary_news_bot.main._start_report_job", return_value=(True, "/market from chat 123")) as start_job,
            patch("gary_news_bot.main.send_message") as send_message,
            patch("gary_news_bot.main.run_once") as run_once,
        ):
            main._handle_update(settings(), update("/market"))

        start_job.assert_called_once()
        self.assertEqual(start_job.call_args.kwargs["report_type"], main.REPORT_TYPE_MARKET_RECAP)
        run_once.assert_not_called()
        send_message.assert_called_once_with(
            bot_token="token",
            chat_id="123",
            text="收到，盘后报告任务已启动；后续每个模块完成后我会更新状态。",
        )

    def test_aftermarket_alias_starts_market_recap_job(self) -> None:
        with (
            patch("gary_news_bot.main._start_report_job", return_value=(True, "/aftermarket from chat 123")) as start_job,
            patch("gary_news_bot.main.send_message"),
        ):
            main._handle_update(settings(), update("/aftermarket"))

        self.assertEqual(start_job.call_args.kwargs["report_type"], main.REPORT_TYPE_MARKET_RECAP)
        self.assertFalse(start_job.call_args.kwargs["fallback"])

    def test_schedule_command_lists_daily_and_market_recap(self) -> None:
        with patch("gary_news_bot.main.send_message") as send_message:
            main._handle_update(settings(), update("/schedule"))

        text = send_message.call_args.kwargs["text"]
        self.assertIn("策略晨报", text)
        self.assertIn("08:00", text)
        self.assertIn("盘后报告", text)
        self.assertIn("16:30", text)

    def test_news_command_starts_background_job_without_calling_run_once_inline(self) -> None:
        with (
            patch("gary_news_bot.main._start_report_job", return_value=(True, "/news from chat 123")) as start_job,
            patch("gary_news_bot.main.send_message") as send_message,
            patch("gary_news_bot.main.run_once") as run_once,
        ):
            main._handle_update(settings(), update("/news"))

        start_job.assert_called_once()
        self.assertEqual(start_job.call_args.kwargs["report_type"], main.REPORT_TYPE_DAILY)
        run_once.assert_not_called()
        send_message.assert_called_once_with(
            bot_token="token",
            chat_id="123",
            text="收到，晨报任务已启动；后续每个模块完成后我会更新状态。",
        )

    def test_morning_alias_starts_daily_job(self) -> None:
        with (
            patch("gary_news_bot.main._start_report_job", return_value=(True, "/morning from chat 123")) as start_job,
            patch("gary_news_bot.main.send_message"),
        ):
            main._handle_update(settings(), update("/morning"))

        self.assertEqual(start_job.call_args.kwargs["report_type"], main.REPORT_TYPE_DAILY)
        self.assertFalse(start_job.call_args.kwargs["fallback"])

    def test_rawnews_command_reports_active_job_instead_of_starting_duplicate(self) -> None:
        with (
            patch("gary_news_bot.main._start_report_job", return_value=(False, "/news from chat 123")) as start_job,
            patch("gary_news_bot.main.send_message") as send_message,
            patch("gary_news_bot.main.run_once") as run_once,
        ):
            main._handle_update(settings(), update("/rawnews"))

        start_job.assert_called_once()
        run_once.assert_not_called()
        sent_text = send_message.call_args.kwargs["text"]
        self.assertIn("已有报告任务正在运行", sent_text)
        self.assertIn("/news from chat 123", sent_text)

    def test_raw_commands_keep_fallback_paths_separate(self) -> None:
        with (
            patch("gary_news_bot.main._start_report_job", return_value=(True, "/rawnews from chat 123")) as start_job,
            patch("gary_news_bot.main.send_message"),
        ):
            main._handle_update(settings(), update("/rawnews"))

        self.assertTrue(start_job.call_args.kwargs["fallback"])
        self.assertEqual(start_job.call_args.kwargs["report_type"], main.REPORT_TYPE_DAILY)

        with (
            patch("gary_news_bot.main._start_report_job", return_value=(True, "/rawmarket from chat 123")) as start_job,
            patch("gary_news_bot.main.send_message"),
        ):
            main._handle_update(settings(), update("/rawmarket"))

        self.assertTrue(start_job.call_args.kwargs["fallback"])
        self.assertEqual(start_job.call_args.kwargs["report_type"], main.REPORT_TYPE_MARKET_RECAP)

    def test_run_once_reports_module_statuses(self) -> None:
        statuses = []
        fake_market = SimpleNamespace(large_moves=[object(), object()], validation_notes=[])

        with (
            patch("gary_news_bot.main.load_settings", return_value=settings()),
            patch("gary_news_bot.main.require_runtime_settings"),
            patch("gary_news_bot.main.load_sources", return_value=[object(), object(), object()]),
            patch("gary_news_bot.main.collect_news", return_value=[object(), object()]),
            patch("gary_news_bot.main.fetch_market_briefing", return_value=fake_market),
            patch("gary_news_bot.main.build_fallback_digest", return_value="digest"),
            patch("gary_news_bot.main._send_to_chat_ids") as send_to_chat_ids,
        ):
            digest = main.run_once(
                dry_run=False,
                fallback=True,
                chat_id="123",
                status_callback=statuses.append,
            )

        self.assertEqual(digest, "digest")
        self.assertTrue(any("任务开始" in status for status in statuses))
        self.assertTrue(any("新闻抓取完成" in status for status in statuses))
        self.assertTrue(any("大盘快照完成" in status for status in statuses))
        self.assertTrue(any("原始新闻摘要生成完成" in status for status in statuses))
        self.assertTrue(any("Telegram 推送完成" in status for status in statuses))
        send_to_chat_ids.assert_called_once_with(settings(), ("123",), "digest")

    def test_run_once_does_not_touch_notion_when_disabled(self) -> None:
        fake_market = SimpleNamespace(large_moves=[], validation_notes=[])

        with (
            patch("gary_news_bot.main.load_settings", return_value=settings()),
            patch("gary_news_bot.main.require_runtime_settings"),
            patch("gary_news_bot.main.load_sources", return_value=[]),
            patch("gary_news_bot.main.collect_news", return_value=[]),
            patch("gary_news_bot.main.fetch_market_briefing", return_value=fake_market),
            patch("gary_news_bot.main.build_fallback_digest", return_value="digest"),
            patch("gary_news_bot.main._send_to_chat_ids") as send_to_chat_ids,
            patch("gary_news_bot.main.publish_report") as publish_report,
        ):
            main.run_once(dry_run=False, fallback=True, chat_id="123")

        send_to_chat_ids.assert_called_once_with(settings(), ("123",), "digest")
        publish_report.assert_not_called()

    def test_run_once_keeps_telegram_success_when_notion_enabled_without_key(self) -> None:
        statuses = []
        enabled_settings = settings()
        enabled_settings.notion_enabled = True
        enabled_settings.notion_api_key = ""
        fake_market = SimpleNamespace(large_moves=[], validation_notes=[])

        with (
            patch("gary_news_bot.main.load_settings", return_value=enabled_settings),
            patch("gary_news_bot.main.require_runtime_settings"),
            patch("gary_news_bot.main.load_sources", return_value=[]),
            patch("gary_news_bot.main.collect_news", return_value=[]),
            patch("gary_news_bot.main.fetch_market_briefing", return_value=fake_market),
            patch("gary_news_bot.main.build_fallback_digest", return_value="digest"),
            patch("gary_news_bot.main._send_to_chat_ids") as send_to_chat_ids,
            patch("gary_news_bot.main.publish_report") as publish_report,
        ):
            digest = main.run_once(
                dry_run=False,
                fallback=True,
                chat_id="123",
                status_callback=statuses.append,
            )

        self.assertEqual(digest, "digest")
        send_to_chat_ids.assert_called_once_with(enabled_settings, ("123",), "digest")
        publish_report.assert_not_called()
        self.assertTrue(any("缺少 NOTION_API_KEY" in status for status in statuses))

    def test_run_once_dry_run_does_not_publish_to_telegram_or_notion(self) -> None:
        enabled_settings = settings()
        enabled_settings.notion_enabled = True
        enabled_settings.notion_api_key = "notion-secret"
        fake_market = SimpleNamespace(large_moves=[], validation_notes=[])

        with (
            patch("gary_news_bot.main.load_settings", return_value=enabled_settings),
            patch("gary_news_bot.main.require_runtime_settings"),
            patch("gary_news_bot.main.load_sources", return_value=[]),
            patch("gary_news_bot.main.collect_news", return_value=[]),
            patch("gary_news_bot.main.fetch_market_briefing", return_value=fake_market),
            patch("gary_news_bot.main.build_fallback_digest", return_value="digest"),
            patch("gary_news_bot.main._send_to_chat_ids") as send_to_chat_ids,
            patch("gary_news_bot.main.publish_report") as publish_report,
        ):
            digest = main.run_once(dry_run=True, fallback=True)

        self.assertEqual(digest, "digest")
        send_to_chat_ids.assert_not_called()
        publish_report.assert_not_called()

    def test_run_once_publishes_to_notion_after_telegram_when_enabled(self) -> None:
        statuses = []
        enabled_settings = settings()
        enabled_settings.notion_enabled = True
        enabled_settings.notion_api_key = "notion-secret"
        enabled_settings.notion_parent_page_id = "parent-id"
        fake_market = SimpleNamespace(large_moves=[], validation_notes=[])

        with (
            patch("gary_news_bot.main.load_settings", return_value=enabled_settings),
            patch("gary_news_bot.main.require_runtime_settings"),
            patch("gary_news_bot.main.load_sources", return_value=[]),
            patch("gary_news_bot.main.collect_news", return_value=[]),
            patch("gary_news_bot.main.fetch_market_briefing", return_value=fake_market),
            patch("gary_news_bot.main.build_fallback_digest", return_value="digest"),
            patch("gary_news_bot.main._send_to_chat_ids") as send_to_chat_ids,
            patch("gary_news_bot.main.publish_report") as publish_report,
        ):
            main.run_once(
                dry_run=False,
                fallback=True,
                chat_id="123",
                status_callback=statuses.append,
                report_type=main.REPORT_TYPE_MARKET_RECAP,
            )

        send_to_chat_ids.assert_called_once_with(enabled_settings, ("123",), "digest")
        publish_report.assert_called_once()
        self.assertTrue(publish_report.call_args.kwargs["title"].endswith("盘后报告"))
        self.assertEqual(publish_report.call_args.kwargs["parent_page_id"], "parent-id")
        self.assertTrue(any("Notion 写入完成" in status for status in statuses))

    def test_run_once_keeps_telegram_success_when_notion_fails(self) -> None:
        statuses = []
        enabled_settings = settings()
        enabled_settings.notion_enabled = True
        enabled_settings.notion_api_key = "notion-secret"
        fake_market = SimpleNamespace(large_moves=[], validation_notes=[])

        with (
            patch("gary_news_bot.main.load_settings", return_value=enabled_settings),
            patch("gary_news_bot.main.require_runtime_settings"),
            patch("gary_news_bot.main.load_sources", return_value=[]),
            patch("gary_news_bot.main.collect_news", return_value=[]),
            patch("gary_news_bot.main.fetch_market_briefing", return_value=fake_market),
            patch("gary_news_bot.main.build_fallback_digest", return_value="digest"),
            patch("gary_news_bot.main._send_to_chat_ids") as send_to_chat_ids,
            patch("gary_news_bot.main.publish_report", side_effect=RuntimeError("Notion HTTP 403")),
        ):
            digest = main.run_once(
                dry_run=False,
                fallback=True,
                chat_id="123",
                status_callback=statuses.append,
            )

        self.assertEqual(digest, "digest")
        send_to_chat_ids.assert_called_once()
        self.assertTrue(any("Notion 写入失败" in status for status in statuses))

    def test_daily_and_market_recap_use_separate_collection_and_market_scope(self) -> None:
        fake_market = SimpleNamespace(large_moves=[], validation_notes=[])

        with (
            patch("gary_news_bot.main.load_settings", return_value=settings()),
            patch("gary_news_bot.main.require_runtime_settings"),
            patch("gary_news_bot.main.load_sources", return_value=[]),
            patch("gary_news_bot.main.collect_news", return_value=[]) as collect_news,
            patch("gary_news_bot.main.fetch_market_briefing", return_value=fake_market) as fetch_market,
            patch("gary_news_bot.main.build_fallback_digest", return_value="digest"),
        ):
            main.run_once(dry_run=True, fallback=True, report_type=main.REPORT_TYPE_DAILY)
            main.run_once(dry_run=True, fallback=True, report_type=main.REPORT_TYPE_MARKET_RECAP)

        self.assertEqual(collect_news.call_args_list[0].kwargs["lookback_hours"], 36)
        self.assertEqual(collect_news.call_args_list[0].kwargs["foreign_language_policy"], "boost")
        self.assertEqual(collect_news.call_args_list[0].kwargs["selection_profile"], main.SELECTION_PROFILE_DAILY)
        self.assertTrue(collect_news.call_args_list[0].kwargs["rescore_after_article_text"])
        self.assertEqual(collect_news.call_args_list[0].kwargs["article_text_min_success_ratio"], 0.30)
        self.assertEqual(collect_news.call_args_list[0].kwargs["article_text_max_attempts"], 80)
        self.assertTrue(fetch_market.call_args_list[0].kwargs["include_us"])
        self.assertEqual(collect_news.call_args_list[1].kwargs["lookback_hours"], 8)
        self.assertEqual(collect_news.call_args_list[1].kwargs["foreign_language_policy"], "penalize")
        self.assertEqual(collect_news.call_args_list[1].kwargs["selection_profile"], main.SELECTION_PROFILE_MARKET_RECAP)
        self.assertFalse(collect_news.call_args_list[1].kwargs["rescore_after_article_text"])
        self.assertEqual(collect_news.call_args_list[1].kwargs["article_text_min_success_ratio"], 0.0)
        self.assertEqual(collect_news.call_args_list[1].kwargs["article_text_max_attempts"], 50)
        self.assertFalse(fetch_market.call_args_list[1].kwargs["include_us"])

    def test_scheduled_reports_keep_times_and_report_types_separate(self) -> None:
        reports = main._scheduled_reports(settings())

        self.assertEqual([report.label for report in reports], ["策略晨报", "盘后报告"])
        self.assertEqual([report.hhmm for report in reports], ["08:00", "16:30"])
        self.assertEqual([report.report_type for report in reports], [main.REPORT_TYPE_DAILY, main.REPORT_TYPE_MARKET_RECAP])


if __name__ == "__main__":
    unittest.main()

import unittest
from unittest.mock import patch

from gary_news_bot.notion import publish_report, telegram_html_to_markdown


class NotionPublishTests(unittest.TestCase):
    def test_converts_telegram_html_to_notion_markdown(self) -> None:
        markdown = telegram_html_to_markdown(
            '<b>Gary 策略晨报 | 2026-06-24</b>\n'
            '<code>+2.34%</code>\n'
            '<a href="https://example.com?a=1&amp;b=2">新闻&amp;来源</a>'
        )

        self.assertIn("**Gary 策略晨报 | 2026-06-24**", markdown)
        self.assertIn("`+2.34%`", markdown)
        self.assertIn("[新闻&来源](https://example.com?a=1&b=2)", markdown)

    def test_publish_uses_parent_page_id_when_provided(self) -> None:
        calls = []

        def fake_post(path, **kwargs):
            calls.append((path, kwargs["payload"]))
            return {"id": "child-page-id", "url": "https://notion.so/child"}

        with patch("gary_news_bot.notion._post_json", side_effect=fake_post):
            result = publish_report(
                api_key="secret",
                parent_page_id="https://notion.so/workspace/target-1234567890abcdef1234567890abcdef",
                parent_page_title="Target Reports",
                title="2026-06-24 晨报",
                report_text="<b>报告</b>",
            )

        self.assertEqual(result.url, "https://notion.so/child")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "/pages")
        self.assertEqual(calls[0][1]["parent"]["page_id"], "12345678-90ab-cdef-1234-567890abcdef")
        self.assertEqual(calls[0][1]["properties"]["title"]["title"][0]["text"]["content"], "2026-06-24 晨报")
        self.assertEqual(calls[0][1]["markdown"], "**报告**")

    def test_publish_searches_shared_parent_page_by_title(self) -> None:
        calls = []

        def fake_post(path, **kwargs):
            calls.append((path, kwargs["payload"]))
            if path == "/search":
                return {
                    "results": [
                        {
                            "object": "page",
                            "id": "parent-page-id",
                            "properties": {
                                "title": {
                                    "type": "title",
                                    "title": [{"plain_text": "Target Reports"}],
                                }
                            },
                        }
                    ]
                }
            return {"id": "child-page-id", "url": "https://notion.so/child"}

        with patch("gary_news_bot.notion._post_json", side_effect=fake_post):
            publish_report(
                api_key="secret",
                parent_page_title="Target Reports",
                title="2026-06-24 盘后报告",
                report_text="报告正文",
            )

        self.assertEqual(calls[0][0], "/search")
        self.assertEqual(calls[0][1]["query"], "Target Reports")
        self.assertEqual(calls[1][0], "/pages")
        self.assertEqual(calls[1][1]["parent"]["page_id"], "parent-page-id")

    def test_publish_raises_helpful_error_when_parent_page_not_found(self) -> None:
        with patch("gary_news_bot.notion._post_json", return_value={"results": []}):
            with self.assertRaisesRegex(RuntimeError, "NOTION_PARENT_PAGE_ID"):
                publish_report(
                    api_key="secret",
                    parent_page_title="Target Reports",
                    title="2026-06-24 晨报",
                    report_text="报告正文",
                )


if __name__ == "__main__":
    unittest.main()

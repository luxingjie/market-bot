import unittest
import json
from urllib.parse import parse_qs
from unittest.mock import patch

from gary_news_bot.telegram import get_updates, send_message, split_message


def decode_body(body: bytes) -> dict[str, str]:
    parsed = parse_qs(body.decode("utf-8"))
    return {key: values[0] for key, values in parsed.items()}


class TelegramHtmlTests(unittest.TestCase):
    def test_send_message_uses_html_parse_mode_by_default(self) -> None:
        with patch("gary_news_bot.telegram._post_form") as post_form:
            send_message(bot_token="token", chat_id="123", text="<b>Hello</b>")

        body = decode_body(post_form.call_args.args[1])
        self.assertEqual(body["parse_mode"], "HTML")
        self.assertEqual(body["text"], "<b>Hello</b>")

    def test_send_message_retries_without_html_when_telegram_rejects_markup(self) -> None:
        with patch("gary_news_bot.telegram._post_form", side_effect=[RuntimeError("Telegram HTTP 400"), None]) as post_form:
            send_message(bot_token="token", chat_id="123", text="bad <tag>")

        first = decode_body(post_form.call_args_list[0].args[1])
        second = decode_body(post_form.call_args_list[1].args[1])
        self.assertEqual(first["parse_mode"], "HTML")
        self.assertNotIn("parse_mode", second)
        self.assertEqual(second["text"], "bad <tag>")

    def test_get_updates_raises_on_telegram_not_ok_payload(self) -> None:
        payload = {"ok": False, "description": "Unauthorized"}

        with patch("gary_news_bot.telegram.get_bytes", return_value=json.dumps(payload).encode("utf-8")):
            with self.assertRaisesRegex(RuntimeError, "Unauthorized"):
                get_updates(bot_token="bad-token")

    def test_get_updates_extends_http_timeout_for_long_polling(self) -> None:
        payload = {"ok": True, "result": []}

        with patch("gary_news_bot.telegram.get_bytes", return_value=json.dumps(payload).encode("utf-8")) as get_bytes:
            updates = get_updates(bot_token="token", timeout=25)

        self.assertEqual(updates, [])
        self.assertEqual(get_bytes.call_args.kwargs["timeout"], 35)
        self.assertIn("timeout=25", get_bytes.call_args.args[0])

    def test_split_message_keeps_html_chunks_balanced(self) -> None:
        text = "\n".join(f"<b>Section {idx}</b>\n正文内容 {idx}" for idx in range(300))

        chunks = split_message(text)

        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 3800)
            self.assertEqual(chunk.count("<b>"), chunk.count("</b>"))


if __name__ == "__main__":
    unittest.main()

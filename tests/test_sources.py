import json
import unittest
from pathlib import Path


class SourceConfigTests(unittest.TestCase):
    def _source_weights(self) -> dict[str, float]:
        source_file = Path(__file__).resolve().parents[1] / "config" / "sources.json"
        payload = json.loads(source_file.read_text(encoding="utf-8"))
        return {item["name"]: item["weight"] for item in payload.get("feeds", [])}

    def test_removed_zhihu_and_autohome_sources(self) -> None:
        source_file = Path(__file__).resolve().parents[1] / "config" / "sources.json"
        payload = json.loads(source_file.read_text(encoding="utf-8"))
        names_and_urls = " ".join(
            f"{item.get('name', '')} {item.get('url', '')}" for item in payload.get("feeds", [])
        ).lower()

        self.assertNotIn("zhihu", names_and_urls)
        self.assertNotIn("知乎", names_and_urls)
        self.assertNotIn("autohome", names_and_urls)
        self.assertNotIn("汽车之家", names_and_urls)

    def test_morning_source_weights_match_current_gary_defaults(self) -> None:
        weights = self._source_weights()

        self.assertEqual(weights["Google News Top Stories"], 2)
        self.assertEqual(weights["Google News Data Center Power Search"], 4)
        self.assertEqual(weights["Google News AI Infrastructure Search"], 6)
        self.assertEqual(weights["Google News AI Optical HBM Search"], 7)
        self.assertEqual(weights["Google News China AI Optical HBM Search"], 8)
        self.assertEqual(weights["Google News Battery Storage Search"], 8)
        self.assertEqual(weights["Google News China New Energy Equipment Search"], 9)
        self.assertEqual(weights["Bloomberg Markets"], 8)
        self.assertEqual(weights["The Verge"], 4)


if __name__ == "__main__":
    unittest.main()

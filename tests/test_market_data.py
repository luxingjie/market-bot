import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch

from gary_news_bot import market_data
from gary_news_bot.models import MarketMove


class MarketDataScopeTests(unittest.TestCase):
    def test_market_briefing_fetches_us_and_china_indices_by_default(self) -> None:
        seen_groups = []

        def fake_fetch_group(instruments):
            group = tuple(instrument.symbol for instrument in instruments)
            seen_groups.append(group)
            return []

        with patch("gary_news_bot.market_data._fetch_group", side_effect=fake_fetch_group):
            briefing = market_data.fetch_market_briefing(threshold_pct=1.5)

        self.assertEqual(
            seen_groups,
            [
                tuple(instrument.symbol for instrument in market_data.US_INDICES),
                tuple(instrument.symbol for instrument in market_data.CHINA_INDICES),
            ],
        )
        self.assertEqual(briefing.us_indices, [])
        self.assertEqual(briefing.china_indices, [])

    def test_market_briefing_can_exclude_us_indices_for_market_recap(self) -> None:
        seen_groups = []

        def fake_fetch_group(instruments):
            group = tuple(instrument.symbol for instrument in instruments)
            seen_groups.append(group)
            return []

        with patch("gary_news_bot.market_data._fetch_group", side_effect=fake_fetch_group):
            briefing = market_data.fetch_market_briefing(threshold_pct=1.5, include_us=False)

        self.assertEqual(
            seen_groups,
            [
                tuple(instrument.symbol for instrument in market_data.CHINA_INDICES),
            ],
        )
        self.assertEqual(briefing.us_indices, [])
        self.assertEqual(briefing.china_indices, [])

    def test_memorial_day_marks_us_market_closed_and_excludes_us_large_moves(self) -> None:
        us_move = MarketMove(
            symbol="^GSPC",
            name="S&P 500",
            price=100.0,
            previous_close=90.0,
            percent_change=11.11,
            region="US",
            category="index",
        )
        china_move = MarketMove(
            symbol="000300.SS",
            name="CSI 300",
            price=100.0,
            previous_close=98.0,
            percent_change=2.04,
            region="China",
            category="index",
        )
        hk_move = MarketMove(
            symbol="^HSI",
            name="Hang Seng",
            price=100.0,
            previous_close=95.0,
            percent_change=5.26,
            region="China/HK",
            category="index",
        )

        def fake_fetch_group(instruments):
            symbols = tuple(instrument.symbol for instrument in instruments)
            if symbols == tuple(instrument.symbol for instrument in market_data.US_INDICES):
                return [us_move]
            return [china_move, hk_move]

        with patch("gary_news_bot.market_data._fetch_group", side_effect=fake_fetch_group):
            briefing = market_data.fetch_market_briefing(
                threshold_pct=1.5,
                as_of=datetime(2026, 5, 25, 22, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
                include_us=True,
            )

        self.assertEqual(briefing.us_indices, [us_move])
        self.assertEqual(briefing.china_indices, [china_move, hk_move])
        self.assertEqual(briefing.large_moves, [china_move])
        self.assertTrue(any("Memorial Day" in note for note in briefing.validation_notes))
        self.assertTrue(any("Birthday of the Buddha" in note for note in briefing.validation_notes))

    def test_a_share_holiday_excludes_a_share_large_moves_without_hk_note(self) -> None:
        a_share_move = MarketMove(
            symbol="000300.SS",
            name="CSI 300",
            price=100.0,
            previous_close=95.0,
            percent_change=5.26,
            region="China",
            category="index",
        )
        hk_move = MarketMove(
            symbol="^HSI",
            name="Hang Seng",
            price=100.0,
            previous_close=98.0,
            percent_change=2.04,
            region="China/HK",
            category="index",
        )

        def fake_fetch_group(instruments):
            symbols = tuple(instrument.symbol for instrument in instruments)
            if symbols == tuple(instrument.symbol for instrument in market_data.US_INDICES):
                return []
            return [a_share_move, hk_move]

        with patch("gary_news_bot.market_data._fetch_group", side_effect=fake_fetch_group):
            briefing = market_data.fetch_market_briefing(
                threshold_pct=1.5,
                as_of=datetime(2026, 5, 4, 16, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
            )

        self.assertEqual(briefing.large_moves, [hk_move])
        self.assertTrue(any("China A-share markets are closed" in note for note in briefing.validation_notes))
        self.assertFalse(any("Hong Kong equities are closed" in note for note in briefing.validation_notes))

    def test_normal_china_and_hk_trading_day_adds_no_china_notes(self) -> None:
        status = market_data._market_status(
            as_of=datetime(2026, 5, 26, 16, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        )

        self.assertFalse(status.china_a_shares_closed)
        self.assertFalse(status.hk_equities_closed)
        self.assertFalse(any("China A-share markets are closed" in note for note in status.validation_notes))
        self.assertFalse(any("Hong Kong equities are closed" in note for note in status.validation_notes))

    def test_us_market_holiday_detects_memorial_day_2026(self) -> None:
        self.assertEqual(
            market_data._us_equity_market_holiday(datetime(2026, 5, 25).date()),
            "Memorial Day",
        )

    def test_hk_market_holiday_detects_buddha_birthday_observed_2026(self) -> None:
        self.assertEqual(
            market_data._hk_equity_market_holiday(datetime(2026, 5, 25).date()),
            "The day following the Birthday of the Buddha",
        )


if __name__ == "__main__":
    unittest.main()

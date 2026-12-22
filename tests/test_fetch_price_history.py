from datetime import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import fetch_price_history as fph  # noqa: E402


def chart_payload(closes, start_ts=1_700_000_000):
    timestamps = [start_ts + i * 86_400 for i in range(len(closes))]
    return {
        "chart": {
            "result": [
                {
                    "meta": {"shortName": "Demo"},
                    "timestamp": timestamps,
                    "indicators": {
                        "quote": [
                            {
                                "open": closes,
                                "high": closes,
                                "low": closes,
                                "close": closes,
                                "volume": [1000] * len(closes),
                            }
                        ]
                    },
                }
            ],
            "error": None,
        }
    }


class ParseBuiltinStocksTest(unittest.TestCase):
    def test_reads_all_stocks_array_from_index_html(self):
        html = 'x;const ALL_STOCKS=[["0050","元大台灣50"],["2330","台積電"]];y'
        self.assertEqual(fph.parse_builtin_stocks(html), [("0050", "元大台灣50"), ("2330", "台積電")])

    def test_returns_empty_list_when_array_missing(self):
        self.assertEqual(fph.parse_builtin_stocks("<html></html>"), [])


class SelectSymbolsTest(unittest.TestCase):
    def test_merges_top_turnover_builtin_and_extras_without_duplicates(self):
        rows = [
            {"code": "2330", "name": "台積電", "market": "TW", "turnover": 900},
            {"code": "6488", "name": "環球晶", "market": "TWO", "turnover": 800},
            {"code": "1101", "name": "台泥", "market": "TW", "turnover": 1},
        ]
        builtin = [("2330", "台積電"), ("0050", "元大台灣50")]
        result = fph.select_symbols(rows, builtin, top_n=2, extras=[("^TWII", "加權指數")])
        self.assertEqual(
            [item["symbol"] for item in result],
            ["2330.TW", "6488.TWO", "0050.TW", "^TWII"],
        )

    def test_builtin_code_uses_universe_market_when_known(self):
        rows = [{"code": "6488", "name": "環球晶", "market": "TWO", "turnover": 1}]
        result = fph.select_symbols(rows, [("6488", "環球晶")], top_n=0, extras=[])
        self.assertEqual(result[0]["symbol"], "6488.TWO")


class ParseChartTest(unittest.TestCase):
    def test_drops_rows_without_close(self):
        payload = chart_payload([10.0, None, 12.0])
        series = fph.parse_chart(payload)
        self.assertEqual(series["c"], [10.0, 12.0])
        self.assertEqual(len(series["t"]), 2)

    def test_raises_on_api_error(self):
        with self.assertRaises(ValueError):
            fph.parse_chart({"chart": {"result": None, "error": {"code": "Not Found"}}})


class SummaryTest(unittest.TestCase):
    def test_moving_average_returns_none_when_too_short(self):
        self.assertIsNone(fph.moving_average([1.0, 2.0], 5))
        self.assertEqual(fph.moving_average([1.0, 2.0, 3.0], 3), 2.0)

    def test_summarize_reports_change_and_ma20_position(self):
        closes = [100.0] * 59 + [90.0]
        series = fph.parse_chart(chart_payload(closes))
        summary = fph.summarize("2330.TW", "台積電", series)
        self.assertEqual(summary["close"], 90.0)
        self.assertEqual(summary["changePct"], -10.0)
        self.assertEqual(summary["ma20"], 99.5)
        self.assertFalse(summary["aboveMa20"])
        self.assertEqual(summary["ma60"], 99.83)
        self.assertIsNone(fph.summarize("X", "", fph.parse_chart(chart_payload(closes[:30])))["ma60"])


class FreshnessTest(unittest.TestCase):
    # 2026-12-21 (Mon) 09:00 Taipei = 01:00 UTC, the timestamp Yahoo gives a Taiwan daily bar.
    BAR_1221 = 1_797_814_800
    BAR_1218 = BAR_1221 - 3 * 86_400

    def at(self, text):
        return datetime.fromisoformat(text)

    def series(self):
        return {"t": [self.BAR_1218, self.BAR_1221], "o": [1, 2], "h": [1, 2], "l": [1, 2], "c": [1.0, 2.0], "v": [1, 2]}

    def test_drops_todays_taiwan_bar_before_close_settles(self):
        result = fph.drop_intraday_bar("2330.TW", self.series(), self.at("2026-12-21T02:14:00+00:00"))
        self.assertEqual(result["c"], [1.0])
        self.assertEqual(len(result["t"]), 1)

    def test_keeps_todays_taiwan_bar_after_close(self):
        result = fph.drop_intraday_bar("^TWII", self.series(), self.at("2026-12-21T06:10:00+00:00"))
        self.assertEqual(result["c"], [1.0, 2.0])

    def test_keeps_us_symbols_untouched(self):
        result = fph.drop_intraday_bar("TSM", self.series(), self.at("2026-12-21T02:14:00+00:00"))
        self.assertEqual(result["c"], [1.0, 2.0])

    def test_keeps_previous_day_bar_when_run_is_next_morning(self):
        series = self.series()
        for key in series:
            series[key] = series[key][:1]
        result = fph.drop_intraday_bar("2330.TW", series, self.at("2026-12-21T02:14:00+00:00"))
        self.assertEqual(result["c"], [1.0])

    def test_already_fresh_when_taiwan_symbols_have_todays_date_after_close(self):
        now = self.at("2026-12-21T09:30:00+00:00")
        summary = lambda date: {"symbols": [{"symbol": "TSM", "date": "2026-12-18"}, {"symbol": "2330.TW", "date": "2026-12-21"}, {"symbol": "^TWII", "date": date}]}
        self.assertTrue(fph.already_fresh(summary("2026-12-21"), now))
        self.assertFalse(fph.already_fresh(summary("2026-12-18"), now))
        self.assertFalse(fph.already_fresh(summary("2026-12-21"), self.at("2026-12-21T04:00:00+00:00")))
        self.assertFalse(fph.already_fresh(None, now))

    def test_merge_keeps_newer_bars_from_previous_run(self):
        fetched = self.series()
        for key in ("t", "o", "h", "l", "c", "v"):
            fetched[key] = fetched[key][:1]  # Yahoo only returned up to 12/18
        previous = self.series()  # already published 12/18 and 12/21
        merged = fph.merge_with_previous(fetched, previous)
        self.assertEqual(merged["t"], [self.BAR_1218, self.BAR_1221])
        self.assertEqual(merged["c"], [1.0, 2.0])

    def test_merge_prefers_fresh_values_for_same_days(self):
        fetched = self.series()
        fetched["c"] = [1.5, 2.5]
        merged = fph.merge_with_previous(fetched, self.series())
        self.assertEqual(merged["c"], [1.5, 2.5])
        self.assertEqual(len(merged["t"]), 2)

    def test_merge_without_previous_is_unchanged(self):
        self.assertEqual(fph.merge_with_previous(self.series(), None)["c"], [1.0, 2.0])

if __name__ == "__main__":
    unittest.main()

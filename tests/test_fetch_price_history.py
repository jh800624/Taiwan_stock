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


if __name__ == "__main__":
    unittest.main()

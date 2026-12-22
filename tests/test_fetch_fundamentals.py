import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import fetch_fundamentals as ff  # noqa: E402


class FundamentalsTest(unittest.TestCase):
    def test_year_range_uses_last_52_weeks(self):
        day = 86_400
        history = {"t": [0, 200 * day, 400 * day], "h": [999.0, 50.0, 60.0], "l": [1.0, 40.0, 45.0]}
        self.assertEqual(ff.year_range(history), {"fiftyTwoWeekHigh": 60.0, "fiftyTwoWeekLow": 40.0})
        self.assertEqual(ff.year_range(None), {})

    def test_build_combines_official_ratios_and_range(self):
        history = {"t": [0], "h": [10.0], "l": [8.0]}
        data = ff.build("2330.TW", {"pe": 25.0, "pb": None, "dy": 0.01}, history)
        self.assertEqual(data["summaryDetail"], {"trailingPE": 25.0, "dividendYield": 0.01, "fiftyTwoWeekHigh": 10.0, "fiftyTwoWeekLow": 8.0})
        self.assertNotIn("defaultKeyStatistics", data)

    def test_parse_official_ratios_for_both_exchanges(self):
        twse = [{"Code": "2330", "Name": "台積電", "PEratio": "25.31", "DividendYield": "1.05", "PBratio": "7.80"}]
        tpex = [{"SecuritiesCompanyCode": "6488", "PriceEarningRatio": "N/A", "YieldRatio": "2.00", "PriceBookRatio": "3.1"}]
        ratios = {**ff.parse_official_ratios(twse, "TW"), **ff.parse_official_ratios(tpex, "TWO")}
        self.assertEqual(ratios["2330.TW"], {"pe": 25.31, "pb": 7.8, "dy": 0.0105})
        self.assertEqual(ratios["6488.TWO"], {"pe": None, "pb": 3.1, "dy": 0.02})

    def test_official_ratios_fill_only_missing_values(self):
        data = {"summaryDetail": {"trailingPE": 20.0}}
        merged = ff.apply_official(data, {"pe": 25.0, "pb": 7.8, "dy": 0.01})
        self.assertEqual(merged["summaryDetail"], {"trailingPE": 20.0, "dividendYield": 0.01})
        self.assertEqual(merged["defaultKeyStatistics"], {"priceToBook": 7.8})

    def test_skips_symbols_without_fundamentals(self):
        self.assertEqual([s for s in ["^TWII", "2330.TW", "CL=F", "DX-Y.NYB", "TSM"] if ff.wanted(s)], ["2330.TW", "TSM"])


if __name__ == "__main__":
    unittest.main()

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import refresh_builtin_stocks as rbs  # noqa: E402

HTML = 'a;const ALL_STOCKS=[["2330","台積"],["2888","新光金"],["2883","開發金"],["2330","台積電"]];b'
ROWS = [
    {"code": "2330", "name": "台積電"},
    {"code": "2883", "name": "凱基金"},
]


class RefreshBuiltinStocksTest(unittest.TestCase):
    def test_uses_official_names_drops_missing_and_duplicates(self):
        new_html, report = rbs.refresh(HTML, ROWS, min_universe=1, max_removed_ratio=0.5)
        self.assertIn('const ALL_STOCKS=[["2330","台積電"],["2883","凱基金"]];', new_html)
        self.assertEqual(report["removed"], [["2888", "新光金"]])
        self.assertEqual(report["renamed"], [["2330", "台積", "台積電"], ["2883", "開發金", "凱基金"]])
        self.assertEqual(report["before"], 4)
        self.assertEqual(report["after"], 2)

    def test_keeps_text_outside_the_array(self):
        new_html, _ = rbs.refresh(HTML, ROWS, min_universe=1, max_removed_ratio=0.5)
        self.assertTrue(new_html.startswith("a;const ALL_STOCKS="))
        self.assertTrue(new_html.endswith(";b"))

    def test_refuses_when_universe_is_too_small(self):
        with self.assertRaises(ValueError):
            rbs.refresh(HTML, [], min_universe=1)

    def test_refuses_when_too_many_would_be_removed(self):
        with self.assertRaises(ValueError):
            rbs.refresh(HTML, [{"code": "9999", "name": "X"}], max_removed_ratio=0.5)

    def test_raises_when_array_missing(self):
        with self.assertRaises(ValueError):
            rbs.refresh("<html></html>", ROWS)


if __name__ == "__main__":
    unittest.main()

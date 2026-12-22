#!/usr/bin/env python3
"""Build per-symbol valuation data for the site's 基本面概覽 box, so the page needs no CORS proxy.

The page used to call Yahoo's quoteSummary through public CORS proxies, which no
longer works. This uses the official TWSE/TPEx open data instead (daily P/E,
P/B and dividend yield) plus the 52-week high and low from our own daily history.

Output: <out>/fundamentals/<symbol>.json, shaped like the quoteSummary modules
the page reads (summaryDetail, defaultKeyStatistics). Files from the previous run
are copied first, so a symbol missing today keeps its last data.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
from urllib.request import Request, urlopen

TWSE_RATIOS = "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL"
TPEX_RATIOS = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis"
YEAR_SECONDS = 365 * 86_400


def safe_filename(symbol):
    return re.sub(r"[^A-Za-z0-9._=-]", "_", symbol) + ".json"


def wanted(symbol):
    """Stocks and ETFs only; indices, futures, FX and the dollar index have no fundamentals."""
    return not (symbol.startswith("^") or "=" in symbol or symbol.startswith("DX-"))


def number(value):
    try:
        text = str(value).replace(",", "").strip()
        if text in ("", "-", "--", "N/A"):
            return None
        result = float(text)
        return result if result > 0 else None
    except (TypeError, ValueError):
        return None


def first(row, *keys):
    for key in keys:
        if row.get(key) not in (None, ""):
            return row.get(key)
    return None


def parse_official_ratios(rows, market):
    """TWSE/TPEx daily P/E, P/B, dividend yield (yield is in percent there)."""
    ratios = {}
    for row in rows or []:
        code = str(first(row, "Code", "SecuritiesCompanyCode", "證券代號") or "").strip()
        if not code:
            continue
        dy = number(first(row, "DividendYield", "YieldRatio", "殖利率(%)"))
        ratios[f"{code}.{market}"] = {
            "pe": number(first(row, "PEratio", "PriceEarningRatio", "本益比")),
            "pb": number(first(row, "PBratio", "PriceBookRatio", "股價淨值比")),
            "dy": dy / 100 if dy is not None else None,
        }
    return ratios


def apply_official(data, official):
    """Fill P/E, P/B and yield from the exchange data."""
    if not official:
        return data
    sd = data.setdefault("summaryDetail", {})
    ks = data.setdefault("defaultKeyStatistics", {})
    if sd.get("trailingPE") is None and official.get("pe") is not None:
        sd["trailingPE"] = official["pe"]
    if ks.get("priceToBook") is None and official.get("pb") is not None:
        ks["priceToBook"] = official["pb"]
    if sd.get("dividendYield") is None and official.get("dy") is not None:
        sd["dividendYield"] = official["dy"]
    return {module: values for module, values in data.items() if values}


def get_json(url):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "Taiwan-stock-pages-updater/1.0"})
    with urlopen(request, timeout=45) as response:
        return json.load(response)


def year_range(history):
    """52-week high and low from our own daily bars."""
    if not history or not history.get("t"):
        return {}
    cutoff = history["t"][-1] - YEAR_SECONDS
    idx = [i for i, ts in enumerate(history["t"]) if ts >= cutoff]
    highs = [history["h"][i] for i in idx if history["h"][i] is not None]
    lows = [history["l"][i] for i in idx if history["l"][i] is not None]
    if not highs or not lows:
        return {}
    return {"fiftyTwoWeekHigh": max(highs), "fiftyTwoWeekLow": min(lows)}


def build(symbol, official, history):
    data = apply_official({}, official)
    rng = year_range(history)
    if rng:
        data.setdefault("summaryDetail", {}).update(rng)
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="out", help="market-data folder that already holds summary.json and history/")
    parser.add_argument("--previous", metavar="DIR", help="copy of the current market-data branch")
    args = parser.parse_args()

    root = Path(args.out)
    out = root / "fundamentals"
    out.mkdir(parents=True, exist_ok=True)
    if args.previous and (Path(args.previous) / "fundamentals").is_dir():
        for path in (Path(args.previous) / "fundamentals").glob("*.json"):
            shutil.copy2(path, out / path.name)

    summary = json.loads((root / "summary.json").read_text(encoding="utf-8"))
    symbols = [row["symbol"] for row in summary.get("symbols", []) if wanted(row["symbol"])]

    official = {}
    for url, market in ((TWSE_RATIOS, "TW"), (TPEX_RATIOS, "TWO")):
        try:
            official.update(parse_official_ratios(get_json(url), market))
        except Exception as error:
            print(f"official ratios {market} failed: {error}")
    print(f"official ratios: {len(official)} symbols")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    written = 0
    for symbol in symbols:
        history_path = root / "history" / safe_filename(symbol)
        try:
            history = json.loads(history_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            history = None
        data = build(symbol, official.get(symbol), history)
        if not data:
            continue
        source = "證交所／櫃買中心（本益比、股價淨值比、殖利率）、日線資料（52週高低）" if symbol in official else "日線資料（52週高低）"
        payload = {"symbol": symbol, "updatedAt": now, "source": source, **data}
        (out / safe_filename(symbol)).write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        written += 1
    print(f"fundamentals: wrote {written}/{len(symbols)}")


if __name__ == "__main__":
    main()

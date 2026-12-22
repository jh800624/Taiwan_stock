#!/usr/bin/env python3
"""Download fundamentals for the symbols in summary.json, so the site needs no CORS proxy.

Yahoo's quoteSummary needs a cookie and a crumb, which public CORS proxies can't
supply, so the browser could never load it. This runs in GitHub Actions instead.
For Taiwan stocks the official TWSE/TPEx P/E, P/B and dividend yield fill any
gaps Yahoo leaves.

Output: <out>/fundamentals/<symbol>.json, shaped like the quoteSummary modules
the page reads (summaryDetail, defaultKeyStatistics, financialData, assetProfile).
Files from the previous run are copied first, so a failed symbol keeps its last data.
"""

import argparse
from datetime import datetime, timezone
from http.cookiejar import CookieJar
import json
from pathlib import Path
import re
import shutil
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPCookieProcessor, Request, build_opener

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MODULES = "summaryDetail,defaultKeyStatistics,financialData,assetProfile"
SUMMARY_URL = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/{symbol}?modules={modules}&crumb={crumb}"
CRUMB_URL = "https://query2.finance.yahoo.com/v1/test/getcrumb"
COOKIE_URLS = ["https://fc.yahoo.com", "https://finance.yahoo.com/"]
TWSE_RATIOS = "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL"
TPEX_RATIOS = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis"
REQUEST_PAUSE_SECONDS = 0.3
TIMEOUT = 20

# Only the fields the page shows; everything else Yahoo sends is dropped.
KEEP = {
    "summaryDetail": ["trailingPE", "forwardPE", "dividendYield", "marketCap", "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "beta"],
    "defaultKeyStatistics": ["priceToBook", "trailingEps", "enterpriseToEbitda", "sharesShortPriorMonth", "shortRatio"],
    "financialData": [
        "returnOnEquity", "returnOnAssets", "grossMargins", "profitMargins", "debtToEquity",
        "currentRatio", "revenueGrowth", "earningsGrowth",
    ],
    "assetProfile": ["sector", "industry"],
}


def safe_filename(symbol):
    return re.sub(r"[^A-Za-z0-9._=-]", "_", symbol) + ".json"


def wanted(symbol):
    """Stocks and ETFs only; indices, futures, FX and the dollar index have no fundamentals."""
    return not (symbol.startswith("^") or "=" in symbol or symbol.startswith("DX-"))


def plain(value):
    if isinstance(value, dict):
        return value.get("raw")
    return value


def trim(result):
    out = {}
    for module, keys in KEEP.items():
        block = (result or {}).get(module) or {}
        values = {key: plain(block.get(key)) for key in keys}
        values = {key: value for key, value in values.items() if value not in (None, "", {})}
        if values:
            out[module] = values
    return out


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
    """Fill P/E, P/B and yield from the exchange when Yahoo has none."""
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


class Yahoo:
    def __init__(self):
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self.crumb = None

    def get(self, url):
        request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
        with self.opener.open(request, timeout=TIMEOUT) as response:
            return response.read()

    def login(self):
        for url in COOKIE_URLS:
            try:
                self.get(url)
            except HTTPError:
                pass  # fc.yahoo.com answers 404 but still sets the cookie
            except Exception as error:
                print(f"cookie page {url} failed: {error}")
            try:
                crumb = self.get(CRUMB_URL).decode("utf-8").strip()
            except Exception as error:
                print(f"crumb after {url} failed: {error}")
                continue
            if crumb and "<" not in crumb and len(crumb) < 64:
                self.crumb = crumb
                return True
        return False

    def summary(self, symbol):
        url = SUMMARY_URL.format(symbol=quote(symbol), modules=MODULES, crumb=quote(self.crumb or ""))
        payload = json.loads(self.get(url))
        results = (payload.get("quoteSummary") or {}).get("result") or []
        return results[0] if results else None


def get_json(url):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "Taiwan-stock-pages-updater/1.0"})
    with build_opener().open(request, timeout=45) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="out", help="market-data folder that already holds summary.json")
    parser.add_argument("--previous", metavar="DIR", help="copy of the current market-data branch")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    out = Path(args.out) / "fundamentals"
    out.mkdir(parents=True, exist_ok=True)
    if args.previous and (Path(args.previous) / "fundamentals").is_dir():
        for path in (Path(args.previous) / "fundamentals").glob("*.json"):
            shutil.copy2(path, out / path.name)

    summary = json.loads((Path(args.out) / "summary.json").read_text(encoding="utf-8"))
    symbols = [row["symbol"] for row in summary.get("symbols", []) if wanted(row["symbol"])]
    if args.limit:
        symbols = symbols[: args.limit]

    official = {}
    for url, market in ((TWSE_RATIOS, "TW"), (TPEX_RATIOS, "TWO")):
        try:
            official.update(parse_official_ratios(get_json(url), market))
        except Exception as error:
            print(f"official ratios {market} failed: {error}")
    print(f"official ratios: {len(official)} symbols")

    yahoo = Yahoo()
    has_yahoo = yahoo.login()
    if not has_yahoo:
        print("Yahoo crumb unavailable; using official ratios only")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    written, kept = 0, 0
    for symbol in symbols:
        data = {}
        if has_yahoo:
            try:
                data = trim(yahoo.summary(symbol))
            except Exception as error:
                print(f"{symbol} quoteSummary failed: {error}")
            time.sleep(REQUEST_PAUSE_SECONDS)
        data = apply_official(data, official.get(symbol))
        if not data:
            kept += (out / safe_filename(symbol)).exists()
            continue
        sources = (["Yahoo Finance"] if has_yahoo and any(k in data for k in ("financialData", "assetProfile")) else []) + (
            ["證交所／櫃買中心"] if symbol in official else []
        )
        payload = {"symbol": symbol, "updatedAt": now, "source": "、".join(sources) or "Yahoo Finance", **data}
        (out / safe_filename(symbol)).write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        written += 1
    print(f"fundamentals: wrote {written}/{len(symbols)}, kept {kept} from previous run")


if __name__ == "__main__":
    main()

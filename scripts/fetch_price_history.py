#!/usr/bin/env python3
"""Download daily price history for GitHub Pages so the site needs no CORS proxy.

Output (written to --out, published to the `market-data` branch by the workflow):
  history/<symbol>.json  compact daily OHLCV, about two years
  summary.json           latest close, change and moving averages per symbol
"""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_FILE = ROOT / "data" / "market-universe.json"
INDEX_FILE = ROOT / "index.html"
CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=2y&includePrePost=false"
TOP_N_BY_TURNOVER = 300
REQUEST_PAUSE_SECONDS = 0.25
REQUEST_TIMEOUT_SECONDS = 20
MIN_SUCCESS_RATIO = 0.5
TAIPEI = timezone(timedelta(hours=8))
# 台股 13:30 收盤；13:45 之後的資料才當作當日收盤，之前抓到的是盤中價。
TW_CLOSE_SETTLED = (13, 45)
EXTRA_SYMBOLS = [
    ("00770.TW", "國泰北美科技"),  # 持股，常不在成交值前 300
    ("^TWII", "加權指數"),
    ("^GSPC", "S&P 500"),
    ("^IXIC", "Nasdaq"),
    ("^SOX", "費城半導體"),
    ("^VIX", "VIX"),
    ("^TNX", "美國10年債殖利率"),
    ("DX-Y.NYB", "美元指數"),
    ("CL=F", "WTI原油"),
    ("BZ=F", "Brent原油"),
    ("TSM", "台積電ADR"),
    ("NVDA", "NVIDIA"),
    ("AMD", "AMD"),
    ("AVGO", "Broadcom"),
    ("MU", "Micron"),
    ("TWD=X", "美元兌新台幣"),
]


def parse_builtin_stocks(html: str):
    match = re.search(r"const ALL_STOCKS=(\[.*?\]\]);", html, re.S)
    if not match:
        return []
    return [(str(code), str(name)) for code, name in json.loads(match.group(1))]


def select_symbols(rows, builtin, top_n, extras):
    market_of = {row["code"]: row.get("market", "TW") for row in rows}
    ranked = sorted(rows, key=lambda row: row.get("turnover", 0), reverse=True)[:top_n]
    candidates = [(row["code"], row["name"]) for row in ranked] + list(builtin)
    selected, seen = [], set()
    for code, name in candidates:
        symbol = f"{code}.{market_of.get(code, 'TW')}"
        if symbol not in seen:
            seen.add(symbol)
            selected.append({"symbol": symbol, "name": name})
    for symbol, name in extras:
        if symbol not in seen:
            seen.add(symbol)
            selected.append({"symbol": symbol, "name": name})
    return selected


def parse_chart(payload):
    chart = payload.get("chart") or {}
    results = chart.get("result")
    if not results:
        raise ValueError(f"no chart result: {chart.get('error')}")
    result = results[0]
    quote_block = (result.get("indicators") or {}).get("quote") or [{}]
    q = quote_block[0]
    series = {"t": [], "o": [], "h": [], "l": [], "c": [], "v": []}
    for i, ts in enumerate(result.get("timestamp") or []):
        close = q.get("close", [None])[i] if i < len(q.get("close", [])) else None
        if close is None:
            continue
        pick = lambda key: q.get(key, [None])[i] if i < len(q.get(key, [])) else None  # noqa: E731
        series["t"].append(ts)
        series["o"].append(round(pick("open") or close, 4))
        series["h"].append(round(pick("high") or close, 4))
        series["l"].append(round(pick("low") or close, 4))
        series["c"].append(round(close, 4))
        series["v"].append(int(pick("volume") or 0))
    meta = result.get("meta") or {}
    series["name"] = meta.get("longName") or meta.get("shortName") or ""
    return series


def moving_average(closes, n):
    if len(closes) < n:
        return None
    return round(sum(closes[-n:]) / n, 2)


def summarize(symbol, name, series):
    closes = series["c"]
    close = closes[-1]
    prev = closes[-2] if len(closes) > 1 else None
    ma20 = moving_average(closes, 20)
    return {
        "symbol": symbol,
        "name": name or series.get("name", ""),
        "date": datetime.fromtimestamp(series["t"][-1], timezone.utc).strftime("%Y-%m-%d"),
        "close": close,
        "change": round(close - prev, 4) if prev else None,
        "changePct": round((close - prev) / prev * 100, 2) if prev else None,
        "ma5": moving_average(closes, 5),
        "ma20": ma20,
        "ma60": moving_average(closes, 60),
        "aboveMa20": None if ma20 is None else close >= ma20,
    }


def is_taiwan_symbol(symbol):
    return symbol.endswith(".TW") or symbol.endswith(".TWO") or symbol == "^TWII"


def after_tw_close(moment):
    local = moment.astimezone(TAIPEI)
    return (local.hour, local.minute) >= TW_CLOSE_SETTLED


def drop_intraday_bar(symbol, series, now):
    """排程延遲到隔天盤中才跑時，台股最後一根是盤中價，先拿掉，只留確定的收盤。"""
    if not is_taiwan_symbol(symbol) or not series["t"] or after_tw_close(now):
        return series
    today = now.astimezone(TAIPEI).date()
    last = datetime.fromtimestamp(series["t"][-1], timezone.utc).astimezone(TAIPEI).date()
    if last != today:
        return series
    for key in ("t", "o", "h", "l", "c", "v"):
        series[key] = series[key][:-1]
    return series


def bar_date(ts):
    return datetime.fromtimestamp(ts, timezone.utc).date()


def merge_with_previous(series, previous):
    """Yahoo 有時回傳少了最近幾天的日線（例如半夜跑時），不能讓較舊的資料蓋掉已發佈的較新資料。
    以這次抓到的為主，再把舊檔裡比這次最後一天更新的 K 棒接回去。"""
    if not previous or not previous.get("t"):
        return series
    if not series["t"]:
        last = None
    else:
        last = bar_date(series["t"][-1])
    keys = ("t", "o", "h", "l", "c", "v")
    for i, ts in enumerate(previous["t"]):
        if last is None or bar_date(ts) > last:
            for key in keys:
                series[key].append(previous[key][i])
    return series


def already_fresh(summary, now, min_ratio=0.95):
    """market-data 的台股大多已經是今天收盤，就不用再跑（給多個排程時段用）。
    用資料日期判斷，不用產生時間：Yahoo 偶爾晚給當天資料（常見是部分 ETF），這時後面的時段要再試。"""
    if not summary or not after_tw_close(now):
        return False
    today = now.astimezone(TAIPEI).date().isoformat()
    rows = [row for row in summary.get("symbols", []) if is_taiwan_symbol(row.get("symbol", ""))]
    if not rows:
        return False
    current = sum(1 for row in rows if row.get("date") == today)
    return current >= len(rows) * min_ratio


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def fetch_chart(symbol):
    request = Request(CHART_URL.format(symbol=quote(symbol)), headers={"User-Agent": "Mozilla/5.0 Taiwan-stock-pages-updater/1.0"})
    with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return json.load(response)


def safe_filename(symbol):
    return re.sub(r"[^A-Za-z0-9._=-]", "_", symbol) + ".json"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="out")
    parser.add_argument("--limit", type=int, default=0, help="only fetch the first N symbols (testing)")
    parser.add_argument("--previous", metavar="DIR", help="copy of the current market-data branch; newer bars there are kept")
    parser.add_argument("--skip-if-fresh", action="store_true", help="exit early if --previous already holds today's Taiwan close")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    previous_dir = Path(args.previous) if args.previous else None

    if args.skip_if_fresh and previous_dir:
        summary = load_json(previous_dir / "summary.json")
        if already_fresh(summary, now):
            print(f"market-data already has today's close (generated {summary.get('generatedAt')}); skipping.")
            Path(args.out).mkdir(parents=True, exist_ok=True)
            (Path(args.out) / ".skip").write_text("fresh\n", encoding="utf-8")
            return

    universe = json.loads(UNIVERSE_FILE.read_text(encoding="utf-8")).get("rows", [])
    builtin = parse_builtin_stocks(INDEX_FILE.read_text(encoding="utf-8"))
    symbols = select_symbols(universe, builtin, TOP_N_BY_TURNOVER, EXTRA_SYMBOLS)
    if args.limit:
        symbols = symbols[: args.limit]

    out = Path(args.out)
    (out / "history").mkdir(parents=True, exist_ok=True)
    summaries, failed, kept_from_previous = [], [], []
    for item in symbols:
        symbol = item["symbol"]
        previous = load_json(previous_dir / "history" / safe_filename(symbol)) if previous_dir else None
        try:
            try:
                series = drop_intraday_bar(symbol, parse_chart(fetch_chart(symbol)), now)
            except Exception as error:
                if not previous:
                    raise
                print(f"{symbol} fetch failed ({error}); keeping previous history")
                failed.append(symbol)
                series = {"t": [], "o": [], "h": [], "l": [], "c": [], "v": [], "name": previous.get("name", "")}
            before = bar_date(series["t"][-1]) if series["t"] else None
            series = merge_with_previous(series, previous)
            if series["t"] and before and bar_date(series["t"][-1]) > before:
                kept_from_previous.append(symbol)
            if not series["c"]:
                raise ValueError("empty series")
            (out / "history" / safe_filename(symbol)).write_text(json.dumps({"symbol": symbol, **series}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            summaries.append(summarize(symbol, item["name"], series))
        except Exception as error:  # keep going; one bad symbol must not stop the run
            print(f"{symbol} failed: {error}")
            if symbol not in failed:
                failed.append(symbol)
        time.sleep(REQUEST_PAUSE_SECONDS)

    if kept_from_previous:
        print(f"Yahoo returned older data for {len(kept_from_previous)} symbols; kept newer bars from previous run: {', '.join(kept_from_previous[:20])}")
    if len(summaries) - len(failed) < len(symbols) * MIN_SUCCESS_RATIO:
        raise RuntimeError(f"Only {len(summaries)}/{len(symbols)} symbols succeeded; not publishing.")

    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "Yahoo Finance chart API (daily, 2y)",
        "count": len(summaries),
        "failed": failed,
        "keptFromPrevious": kept_from_previous,
        "symbols": summaries,
    }
    (out / "summary.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {len(summaries)} symbols ({len(failed)} failed) to {out}")


if __name__ == "__main__":
    main()

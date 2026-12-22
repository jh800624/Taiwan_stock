// 選股網站專用的即時行情代理（Cloudflare Worker）。
// 只轉發 Yahoo 日線／週線與證交所 MIS 即時報價，參數白名單，不是開放代理。
// 網站呼叫方式：
//   GET https://<你的 Worker 網址>/chart/2330.TW?interval=1d&range=6mo
//   GET https://<你的 Worker 網址>/quotes?codes=tse_2330,otc_3105（一次最多 100 檔）

const ALLOWED_ORIGINS = ["https://jh800624.github.io"];
const INTERVALS = new Set(["1d", "1wk", "1mo"]);
const RANGES = new Set(["5d", "1mo", "3mo", "6mo", "1y", "2y", "5y"]);
const SYMBOL = /^[A-Za-z0-9.^=\-]{1,20}$/;
const UPSTREAM = "https://query1.finance.yahoo.com/v8/finance/chart/";
const QUOTE_CODE = /^(tse|otc)_[0-9A-Z]{4,6}$/;
const MAX_QUOTES = 100; // MIS 一次查太多檔會回「參數不足」
const MIS = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp?json=1&delay=0&ex_ch=";

function corsHeaders(origin) {
  return {
    "Access-Control-Allow-Origin": ALLOWED_ORIGINS.includes(origin) ? origin : ALLOWED_ORIGINS[0],
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "Access-Control-Max-Age": "86400",
    Vary: "Origin",
  };
}

function reply(status, body, origin, extra = {}) {
  return new Response(typeof body === "string" ? body : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", ...corsHeaders(origin), ...extra },
  });
}

async function forward(target, cacheTtl, origin) {
  try {
    const upstream = await fetch(target, {
      headers: { "User-Agent": "Mozilla/5.0 (Taiwan-stock site proxy)", Accept: "application/json" },
      cf: { cacheTtl, cacheEverything: true }, // 短時間內共用結果，省額度
    });
    const body = await upstream.text();
    return reply(upstream.status, body, origin, { "Cache-Control": `public, max-age=${cacheTtl}` });
  } catch (error) {
    return reply(502, { error: "upstream fetch failed" }, origin);
  }
}

export default {
  async fetch(request) {
    const origin = request.headers.get("Origin") || "";
    // 瀏覽器從其他網站呼叫時一律拒絕，避免被別人拿去用。
    if (origin && !ALLOWED_ORIGINS.includes(origin)) return reply(403, { error: "origin not allowed" }, origin);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders(origin) });
    if (request.method !== "GET") return reply(405, { error: "method not allowed" }, origin);

    const url = new URL(request.url);
    if (url.pathname === "/quotes") {
      const codes = (url.searchParams.get("codes") || "").split(",");
      if (codes.length > MAX_QUOTES || !codes.every((code) => QUOTE_CODE.test(code))) {
        return reply(400, { error: "use /quotes?codes=tse_2330,otc_3105 (max 100)" }, origin);
      }
      return forward(MIS + encodeURIComponent(codes.map((code) => `${code}.tw`).join("|")), 20, origin);
    }
    const match = url.pathname.match(/^\/chart\/([^/]+)$/);
    const symbol = match ? decodeURIComponent(match[1]) : "";
    const interval = url.searchParams.get("interval") || "1d";
    const range = url.searchParams.get("range") || "6mo";
    if (!SYMBOL.test(symbol) || !INTERVALS.has(interval) || !RANGES.has(range)) {
      return reply(400, { error: "use /chart/{symbol}?interval=1d|1wk|1mo&range=5d..5y" }, origin);
    }

    return forward(`${UPSTREAM}${encodeURIComponent(symbol)}?interval=${interval}&range=${range}&includePrePost=false`, 60, origin);
  },
};

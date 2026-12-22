// 選股網站專用的 Yahoo Finance 即時行情代理（Cloudflare Worker）。
// 只轉發 Yahoo 的日線／週線 chart 資料，參數白名單，不是開放代理。
// 網站呼叫方式：GET https://<你的 Worker 網址>/chart/2330.TW?interval=1d&range=6mo

const ALLOWED_ORIGINS = ["https://jh800624.github.io"];
const INTERVALS = new Set(["1d", "1wk", "1mo"]);
const RANGES = new Set(["5d", "1mo", "3mo", "6mo", "1y", "2y", "5y"]);
const SYMBOL = /^[A-Za-z0-9.^=\-]{1,20}$/;
const UPSTREAM = "https://query1.finance.yahoo.com/v8/finance/chart/";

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

export default {
  async fetch(request) {
    const origin = request.headers.get("Origin") || "";
    // 瀏覽器從其他網站呼叫時一律拒絕，避免被別人拿去用。
    if (origin && !ALLOWED_ORIGINS.includes(origin)) return reply(403, { error: "origin not allowed" }, origin);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders(origin) });
    if (request.method !== "GET") return reply(405, { error: "method not allowed" }, origin);

    const url = new URL(request.url);
    const match = url.pathname.match(/^\/chart\/([^/]+)$/);
    const symbol = match ? decodeURIComponent(match[1]) : "";
    const interval = url.searchParams.get("interval") || "1d";
    const range = url.searchParams.get("range") || "6mo";
    if (!SYMBOL.test(symbol) || !INTERVALS.has(interval) || !RANGES.has(range)) {
      return reply(400, { error: "use /chart/{symbol}?interval=1d|1wk|1mo&range=5d..5y" }, origin);
    }

    const target = `${UPSTREAM}${encodeURIComponent(symbol)}?interval=${interval}&range=${range}&includePrePost=false`;
    try {
      const upstream = await fetch(target, {
        headers: { "User-Agent": "Mozilla/5.0 (Taiwan-stock site proxy)", Accept: "application/json" },
        cf: { cacheTtl: 60, cacheEverything: true }, // 同一檔 60 秒內共用結果，省額度
      });
      const body = await upstream.text();
      return reply(upstream.status, body, origin, { "Cache-Control": "public, max-age=60" });
    } catch (error) {
      return reply(502, { error: "upstream fetch failed" }, origin);
    }
  },
};

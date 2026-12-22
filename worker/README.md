# Yahoo 即時行情代理（Cloudflare Worker）

網站的「即時資料」經這個 Worker 抓 Yahoo Finance 日線／週線。全市場掃描的候選池經 `/quotes?codes=tse_2330,otc_3105`（一次最多 100 檔）抓證交所 MIS 即時報價。只允許這兩個路徑與固定的參數格式，瀏覽器端只接受 https://jh800624.github.io 呼叫。

部署（擇一）：
- Cloudflare 儀表板：Workers & Pages → Create application → Hello World 範本 → 名稱填 `tw-stock-proxy` → Deploy → Edit code，貼上 `yahoo-proxy.js` 全部內容 → Deploy。
- 指令列：在這個資料夾執行 `npx wrangler login`，再 `npx wrangler deploy`。

部署後把網址（例如 `https://tw-stock-proxy.<你的子網域>.workers.dev`）填進 `index.html` 的 `LIVE_PROXY_BASE`。沒填時網站直接讀每日資料檔。

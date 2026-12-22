# Yahoo 即時行情代理（Cloudflare Worker）

網站的「即時資料」經這個 Worker 抓 Yahoo Finance 日線／週線。只允許 `/chart/{代號}`、固定的 interval 與 range，瀏覽器端只接受 https://jh800624.github.io 呼叫。

部署（擇一）：
- Cloudflare 儀表板：Workers & Pages → Create application → Hello World 範本 → 名稱填 `tw-stock-proxy` → Deploy → Edit code，貼上 `yahoo-proxy.js` 全部內容 → Deploy。
- 指令列：在這個資料夾執行 `npx wrangler login`，再 `npx wrangler deploy`。

部署後把網址（例如 `https://tw-stock-proxy.<你的子網域>.workers.dev`）填進 `index.html` 的 `LIVE_PROXY_BASE`。沒填時網站直接讀每日資料檔。

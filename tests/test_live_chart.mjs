// 執行：node --test tests/test_live_chart.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
const code=html.slice(html.indexOf('const DATA_BASE='),html.indexOf('// 說明目前畫面用的是即時資料'))
  +html.slice(html.indexOf('function parseYahoo('),html.indexOf('function buildWeekly('));
const at=s=>Date.parse(s)/1000;
const chart=(bars,meta)=>({chart:{result:[{meta,timestamp:bars.map(b=>at(b[0])),indicators:{quote:[{
  open:bars.map(b=>b[1]),high:bars.map(b=>b[2]),low:bars.map(b=>b[3]),close:bars.map(b=>b[4]),volume:bars.map(b=>b[5])}]}}]}});
const run=(live,daily)=>new Function('fetch','LIVE_PROXY_BASE',code+';return {yahooFetch,parseYahoo};')(
  async url=>url.includes('/chart/')?{ok:true,status:200,json:async()=>live}:{ok:!!daily,json:async()=>daily},'https://proxy.test');
const bars=[['2026-12-23T09:00:00+08:00',2125,2135,2060,2065,10],['2026-12-24T09:00:00+08:00',2100,2140,2095,null,5]];
const meta={gmtoffset:28800,regularMarketTime:at('2026-12-24T13:30:06+08:00')};

test('fills a missing latest close from the quote of the same day',async()=>{
  const {yahooFetch,parseYahoo}=run(chart(bars,{...meta,regularMarketPrice:2120}));
  const r=await yahooFetch('2330.TW','1d','6mo');
  assert.equal(r.__live,true);
  assert.deepEqual(parseYahoo(r).candles.map(c=>c.close),[2065,2120]);
});

test('uses the exchange day, so a US session past Taipei midnight still matches',async()=>{
  const us=[['2026-12-23T09:30:00-05:00',342,344,340,342,10],['2026-12-24T09:30:00-05:00',343,345,342,null,5]];
  const {yahooFetch,parseYahoo}=run(chart(us,{gmtoffset:-18000,regularMarketTime:at('2026-12-24T12:00:00-05:00'),regularMarketPrice:344.5}));
  assert.equal(parseYahoo(await yahooFetch('AAPL','1d','6mo')).candles.at(-1).close,344.5);
});

test('does not put an older quote on a newer bar',async()=>{
  const {yahooFetch,parseYahoo}=run(chart(bars,{...meta,regularMarketTime:at('2026-12-23T13:30:00+08:00'),regularMarketPrice:2065}));
  assert.deepEqual(parseYahoo(await yahooFetch('2330.TW','1d','6mo')).candles.map(c=>c.close),[2065]);
});

test('falls back to the daily file when the latest close cannot be filled',async()=>{
  const t=Math.floor(Date.now()/1000)-86400;
  const {yahooFetch}=run(chart(bars,meta),{symbol:'2330.TW',name:'台積電',t:[t],o:[1],h:[3],l:[1],c:[2],v:[9]});
  const r=await yahooFetch('2330.TW','1d','6mo');
  assert.equal(r.__static,true);
  assert.match(r.__liveError,/收盤價/);
});

test('merges the separate bar for today into the current week',async()=>{
  const weekly=[['2026-12-14T00:00:00+08:00',2045,2165,1960,2125,9],['2026-12-21T00:00:00+08:00',2160,2200,2060,2065,7],['2026-12-24T13:30:06+08:00',2100,2140,2050,2120,1]];
  const {yahooFetch,parseYahoo}=run(chart(weekly,{...meta,regularMarketPrice:2120}));
  const c=parseYahoo(await yahooFetch('2330.TW','1wk','2y')).candles;
  assert.equal(c.length,2);
  assert.deepEqual([c[1].open,c[1].high,c[1].low,c[1].close],[2160,2200,2050,2120]);
});

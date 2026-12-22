// 執行：node --test tests/test_live_universe.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
const workerSource=readFileSync(new URL('../worker/yahoo-proxy.js',import.meta.url),'utf8');
const worker=(await import('data:text/javascript;base64,'+Buffer.from(workerSource).toString('base64'))).default;
const code=html.slice(html.indexOf('// 候選池用證交所 MIS'),html.indexOf('(function tick(){'));
const load=(fetch,published)=>new Function('fetch','LIVE_PROXY_BASE','fetchPublishedUniverse','console',
  code+';return {applyQuote,fetchOnlineUniverse};')(fetch,'https://proxy.test',async()=>({rows:published}),{warn(){}});
const row=(code,market='TW')=>({code,name:code,market,close:10,volume:5000000,turnover:50000000});
const quote=(ex,c,extra={})=>({ex,c,d:'20261222',t:'10:00:00',z:'20',v:'100',y:'10',...extra});
const ok=msgArray=>({ok:true,json:async()=>({msgArray})});

test('uses live price and turnover, and skips warrants',async()=>{
  const urls=[];
  const {fetchOnlineUniverse}=load(async u=>{urls.push(u);return ok([quote('tse','2330'),quote('otc','3105')]);},
    [row('2330'),row('3105','TWO'),row('712345','TWO')]);
  const r=await fetchOnlineUniverse();
  assert.equal(r.source,'live');
  assert.equal(r.quoteTime,'2026/12/22 10:00');
  assert.deepEqual(r.rows.map(x=>[x.code,x.close,x.turnover]),[['2330',20,2000000],['3105',20,2000000]]);
  assert.match(urls[0],/codes=tse_2330,otc_3105$/);
});

test('falls back to bid price and keeps the larger of today and previous volume',()=>{
  const r=load().applyQuote(row('2330'),quote('tse','2330',{z:'-',pz:'-',b:'19.5_19_',v:'100'}));
  assert.equal(r.close,19.5);
  assert.equal(r.volume,5000000);
});

test('uses the whole daily file when a batch keeps failing or nothing has traded',async()=>{
  const published=Array.from({length:150},(_,i)=>row(String(1000+i)));
  const failing=load(async u=>u.includes('tse_1100')?{ok:false,status:502}:ok([quote('tse','1000')]),published);
  const r=await failing.fetchOnlineUniverse();
  assert.equal(r.source,'github');
  assert.equal(r.rows,published);
  assert.match(r.liveError,/1\/2 .*502/);
  const preopen=load(async()=>ok([quote('tse','1000',{z:'-',v:'0'})]),[row('1000')]);
  assert.equal((await preopen.fetchOnlineUniverse()).source,'github');
});

test('worker rejects bad or oversized quote requests',async()=>{
  const status=async codes=>(await worker.fetch(new Request('https://x.test/quotes?codes='+codes))).status;
  assert.equal(await status(''),400);
  assert.equal(await status('tse_2330.tw|evil'),400);
  assert.equal(await status(Array(101).fill('tse_2330').join(',')),400);
});

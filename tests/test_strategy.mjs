// 執行：node --test tests/test_strategy.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
const code=html.slice(html.indexOf('function calcMAs('),html.indexOf('function showS('));
const {analyze,scoreStock,getAction,classifyBar}=new Function(code+';return{analyze,scoreStock,getAction,classifyBar};')();
const bar=(open,high,low,close,volume=1000)=>({date:'d',open,high,low,close,volume});
// 每根漲跌 step、實體很小，不會被當成長／中 K 棒
const trend=(n,from,step)=>Array.from({length:n},(_,i)=>{const c=from+step*i;return bar(c-step/10,c+Math.abs(step),c-Math.abs(step),c);});
const heads=r=>r.sigs.map(s=>s.h);

test('classifies bars by amplitude and body',()=>{
  assert.equal(classifyBar(bar(100,107,100,107)).long,true);
  assert.equal(classifyBar(bar(100,103,100,103)).mid,true);
  const small=classifyBar(bar(100,100.5,100,100.5));
  assert.equal(small.long||small.mid,false);
  assert.equal(classifyBar(bar(100,110,95,101)).long,false);
});

test('a long red bar stays the key level for days, not only the next bar',()=>{
  const up=trend(70,100,0.5),base=up.at(-1).close;
  const red=bar(base,base*1.07,base,base*1.07),hold=[1,2,3].map(()=>bar(base*1.05,base*1.055,base*1.045,base*1.051));
  const held=analyze([...up,red,...hold]);
  assert.ok(heads(held).includes('在長紅低點之上'));
  assert.equal(held.dir,'bull');
  assert.ok(held.sltp.some(s=>s.tag==='多單停損'&&s.txt.includes(String(base))));
  const broken=analyze([...up,red,...hold,bar(base,base,base*.985,base*.99)]);
  assert.ok(heads(broken).includes('跌破長紅低點'));
  assert.notEqual(broken.dir,'bull');
});

test('the newest key bar wins over an older one',()=>{
  const flat=trend(20,100,0.01);
  const r=analyze([...flat,bar(100,107,100,107),bar(107,107,100,100),bar(103,103.5,102.5,103.1)]);
  assert.ok(heads(r).includes('在長黑高點之下'));
});

test('never goes long under a bearish MA order, nor short above a bullish one',()=>{
  const down=trend(80,200,-1),b=down.at(-1).close;
  const bounce=[...down,bar(b,b,b*.93,b*.93),bar(b*.94,b*1.01,b*.94,b*1.01)];
  const r=analyze(bounce);
  assert.ok(r.bull>r.bear&&r.bull>=3);
  assert.equal(r.noLong,true);
  assert.equal(r.dir,'neut');
  assert.equal(getAction(r,analyze(trend(80,100,1),true)).cls,'ab-hold');
});

test('unordered MAs mean no trade everywhere, including the action badge',()=>{
  const c=[...trend(60,100,1),...trend(12,158,-2.5)];
  const r=analyze(c),w=analyze(trend(80,100,1),true);
  assert.equal(r.maTangle,true);
  assert.equal(r.dir,'neut');
  assert.equal(getAction(r,w).action,'— 均線糾結');
  assert.equal(scoreStock(r,w,0).reasons.some(x=>x.s.includes('雙週期')),false);
});

test('bearish stops are phrased as breaking upward',()=>{
  const r=analyze(trend(80,200,-1));
  assert.equal(r.dir,'bear');
  assert.match(r.sltp.find(s=>s.tag==='均線停損').txt,/漲破MA20/);
  assert.equal(r.sltp.some(s=>s.txt.includes('跌破')),false);
});

test('weekly uses MA5/10/20',()=>{
  const r=analyze(trend(30,100,1),true);
  assert.ok(heads(r).includes('站上MA20'));
  assert.equal(r.dir,'bull');
});

test('long shadows are neutral and tiny ones on a doji do not count',()=>{
  const up=trend(70,100,0.5);
  const s=analyze([...up,bar(135,140,134.8,135.5)]);
  assert.equal(s.sigs.find(x=>x.h==='長上引線').t,'neut');
  assert.equal(heads(analyze([...up,bar(135,135.1,133,135)])).includes('長上引線'),false);
});

test('flags volume at twice the 20-bar average',()=>{
  const up=trend(70,100,0.5);
  assert.ok(heads(analyze([...up,bar(135,135.5,134.5,135.1,2000)])).includes('爆量'));
  assert.equal(heads(analyze([...up,bar(135,135.5,134.5,135.1,1900)])).includes('爆量'),false);
});

test('scanner compares the 5-day average volume in shares, not lots',()=>{
  assert.match(html,/r\.avgVol<minVol\*1000/);
});

test('does not suggest entering when the MA20 stop is already hit',()=>{
  const r=analyze([...trend(80,100,1),bar(164,165,162,163)]);
  assert.equal(r.maTangle,false);
  assert.ok(r.cur.c<r.mas.ma20&&r.cur.c>r.mas.ma60&&r.bull>=3);
  assert.equal(r.dir,'neut');
  assert.match(r.vSub,/跌破MA20/);
});

test('signal text has no raw "<" that the browser would swallow as a tag',()=>{
  assert.equal(analyze(trend(80,200,-1)).sigs.some(s=>s.b.includes('<')),false);
});

// 執行：node --test tests/test_build_signals.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {buildSignal} from '../scripts/build_signals.mjs';

const now=Math.floor(Date.now()/1000),n=300;
const history=(count,step)=>{
  const c=Array.from({length:count},(_,i)=>500+step*i);
  return{symbol:'1234.TW',name:'測試',t:c.map((_,i)=>now-(count-i)*86400),o:c.map(x=>x-step/10),h:c.map(x=>x+1),l:c.map(x=>x-1),c,v:c.map(()=>4e6)};
};
test('publishes direction, key level and volume in lots without order wording',()=>{
  const s=buildSignal(history(n,-1));
  assert.equal(s.close,201);
  assert.equal(s.avgVolume5Lots,4000);
  assert.equal(s.daily.direction,'偏空');
  assert.equal(s.weekly.direction,'偏空');
  assert.deepEqual(Object.keys(s.weekly.ma),['ma5','ma10','ma20']);
  const text=JSON.stringify(s);
  assert.doesNotMatch(text,/考慮買進|考慮放空|加碼|&lt;|<span/);
});
test('skips symbols with too little history',()=>assert.equal(buildSignal(history(5,1)),null));

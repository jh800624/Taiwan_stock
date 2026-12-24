// 用網站（index.html）同一套規則，替每檔台股算出收盤訊號：signals/<代號>.json。
// 執行：node scripts/build_signals.mjs <market-data 資料夾>
process.env.TZ='Asia/Taipei'; // parseYahoo 用本地時區產生日期
import {mkdirSync,readFileSync,readdirSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
const between=(a,b)=>{
  const i=html.indexOf(a),j=html.indexOf(b,i);
  if(i<0||j<0)throw new Error(`index.html 找不到 ${a} 或 ${b}`);
  return html.slice(i,j);
};
const rules=new Function(between('const RANGE_DAYS=','function staticFileName(')+between('function weekKey(','// Yahoo 的台股日線')
  +between('function parseYahoo(','function buildWeekly(')+between('function calcMAs(','// 台股成交量單位')
  +';return{staticToYahoo,parseYahoo,analyze,findKeyBar};')();

const plain=s=>s.replace(/&lt;/g,'<');
function view(candles,isWeekly){
  const r=rules.analyze(candles,isWeekly);
  if(!r)return null;
  const key=rules.findKeyBar(candles),{ma5,ma10,ma20,ma60}=r.mas;
  return{direction:{bull:'偏多',bear:'偏空',neut:'觀望'}[r.dir],reason:r.vSub,
    signals:r.sigs.map(s=>`${s.h}：${plain(s.b)}`),
    keyBar:key&&{name:key.name,level:key.level,date:key.date,closeIsAbove:r.cur.c>=key.level},
    ma:isWeekly?{ma5,ma10,ma20}:{ma5,ma20,ma60},noLong:r.noLong,noShort:r.noShort};
}
export function buildSignal(history){
  const candles=interval=>rules.parseYahoo(rules.staticToYahoo(history,interval,'2y')).candles;
  const daily=candles('1d');
  if(daily.length<10)return null;
  const last=daily.at(-1),prev=daily.at(-2),vol=daily.slice(-5).reduce((a,c)=>a+c.volume,0)/5;
  return{symbol:history.symbol,name:history.name,date:last.date,close:last.close,
    changePct:Math.round((last.close/prev.close-1)*10000)/100,avgVolume5Lots:Math.round(vol/1000),
    daily:view(daily,false),weekly:view(candles('1wk'),true)};
}

if(import.meta.url===pathToFileURL(process.argv[1]||'').href){
  const root=process.argv[2];
  // 指數不算：長紅長黑的 6% 是個股標準
  const files=readdirSync(join(root,'history')).filter(f=>/\.TWO?\.json$/.test(f));
  mkdirSync(join(root,'signals'),{recursive:true});
  let done=0;
  for(const f of files){
    const signal=buildSignal(JSON.parse(readFileSync(join(root,'history',f),'utf8')));
    if(!signal){console.log(`${f}：資料不足，略過`);continue;}
    writeFileSync(join(root,'signals',f),JSON.stringify(signal,null,1));done++;
  }
  if(!done)throw new Error('沒有算出任何訊號');
  console.log(`寫入 ${done}/${files.length} 檔訊號`);
}

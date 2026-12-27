'use strict';
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
const base='http://127.0.0.1:'+process.env.BP_POLISH_PORT,out=process.env.BP_POLISH_OUT;
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base)&&out);
const time='2026-12-25T02:00:01Z',codes=['000001.SH','000300.SH','399006.SZ'];
const index={synthetic:false,kind:'index_snapshot',market:'CN_A_INDEX',source:'Tencent Quote',provider_batch_at:time,received_at:time,items:codes.map((c,i)=>({thscode:c,venue:i===2?'XSHE':'XSHG',status:'reported',last_price:'3821.567',price_change:'-56.12',price_change_ratio_pct:'-1.45',volume:'1234567890',turnover:'1234567890',...(i===0?{cache_previous:true,cache_received_at:time,cache_batch_at:time}:{})}))};
const btc={synthetic:false,source:'OKX_PUBLIC',venue:'OKX',product:'SPOT',instrument:'BTC-USDT',currency:'USDT',kind:'ticker',last_price:'105237.98',open_24h:'97000',volume_24h_btc:'123',turnover_24h_usdt:'23456789',ticker_generated_at:time,retrieved_at:time,freshness:'stale',market_alert_check:'unavailable'};
const entries={index:{state:'failed',data:index},btc:{state:'stale',data:btc},macro:{state:'disabled',data:null}};
for(const [i,c] of codes.entries())entries['daily:'+c]={state:'failed',data:{synthetic:false,kind:'index_daily',source:'Tencent Quote',market:'CN_A_INDEX',thscode:c,venue:i===2?'XSHE':'XSHG',interval:'1d',received_at:time,items:[{trading_date:'2026-12-24',open:'3800',high:'3900',low:'3750',close:'3821.56'}]}};
const rows=Array.from({length:16},(_,i)=>({id:(i+1).toString(16).padStart(32,'0'),symbol:'GENERAL',question:'Synthetic historical question '+i,answer:'# Executive summary\nSynthetic historical text '+i,evidence:[],model:'fixture-model',created_at:new Date(Date.parse(time)+i*1000).toISOString(),report_mode:i===15?'report':'brief',quality_meta:{mode:i===15?'institutional_report':'brief'},incomplete:i===15,review_saved_at:null,conversation_id:'1'.padStart(32,'0'),...(i?{parent_id:i.toString(16).padStart(32,'0')}:{})}));
const results=[];
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
 try{
  for(const [width,lang] of [[390,'en-US'],[390,'zh-CN'],[1440,'en-US'],[1440,'zh-CN']]){
   const cx=await browser.newContext({viewport:{width,height:920},serviceWorkers:'block'});
   await cx.addInitScript(lang=>{localStorage.setItem('beyondprice.display.v1',JSON.stringify({language:lang,zone:'Asia/Shanghai'}));localStorage.setItem('beyondprice.real-workbench.preferences.v1',JSON.stringify({tier:'desk'}));window.__micOpened=false;if(navigator.mediaDevices)Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:()=>{window.__micOpened=true;throw Error('No microphone allowed in fixture');}});},lang);
   const page=await cx.newPage(),external=[],errors=[],failures=[];let modelPosts=0;page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/*',r=>{const u=new URL(r.request().url());if(u.origin!==base){external.push(u.origin);return r.abort();}if(u.pathname==='/api/v1/market-cache')return r.fulfill({json:{version:1,entries}});if(u.pathname==='/api/v1/ai-voice/status')return r.fulfill({json:{available:false,stream_available:false}});if(u.pathname==='/api/v1/ai-research/history')return r.fulfill({json:{items:[rows.at(-1)]}});if(u.pathname==='/api/v1/ai-research/conversation')return r.fulfill({json:{items:rows,has_earlier:true}});if(u.pathname==='/api/v1/live/query'){const q=r.request().postDataJSON();if(q.action==='btc_ticker')return r.fulfill({json:btc});if(q.action==='btc_spot')return r.fulfill({json:{synthetic:false,source:'OKX_PUBLIC',venue:'OKX',product:'SPOT',instrument:'BTC-USDT',currency:'USDT',interval:'1H',bars:[]}});if(q.action==='a_quote')return r.fulfill({json:{synthetic:false,source:'Galaxy AmazingData',fallback_source:'provider_failover',fallback_reason:'HITHINK_RATE_LIMIT',market:'CN_A',venue:'XSHG',instrument_id:q.symbol,currency:'CNY',kind:'quote',quote_state:'reported',freshness:'source_timestamp_validated',last_price:'1234.56',symbol_time:time,received_at:time}});if(q.action==='a_daily')return r.fulfill({json:{synthetic:false,source:'HiThink Financial-API',market:'CN_A',venue:'XSHG',instrument_id:q.symbol,currency:'CNY',kind:'daily',interval:'1d',adjust:'none',items:[]}});return r.fulfill({status:503,json:{code:'FIXTURE_UNAVAILABLE'}});}if(u.pathname==='/api/v1/ai-research/stream'){modelPosts++;return r.abort();}return r.continue();});
   async function go(key){if(await page.locator('#brandbar [data-fold]').getAttribute('aria-expanded')==='false')await page.locator('#brandbar [data-fold]').click();await page.locator('#rail [data-page="'+key+'"]').click();}
   await page.goto(base+'/workbench/');await page.locator('.bp-chat-empty').waitFor();assert.equal(await page.locator('.bp-chat-history-range').isVisible(),false);
   await page.locator('.bp-voice-button').click();await page.locator('.bp-voice-status:not(:empty)').waitFor();
   await page.getByText(lang==='zh-CN'?'本机语音输入不可用，请检查语音配置。麦克风未开启。':'Voice input is unavailable. Check the local setup. The microphone was not opened.',{exact:true}).waitFor();
   await go('market');await page.locator('.bp-terminal-quote-table tbody tr').first().locator('.bp-terminal-source-time:not(:empty)').waitFor();
   // Text-range geometry, not only parent box or document scrollWidth. Compare source/status and adjacent cell text, including long cached error strings.
   const layout=await page.evaluate(()=>{
    const rects=n=>{const r=document.createRange();r.selectNodeContents(n);return [...r.getClientRects()].filter(b=>b.width&&b.height).map(b=>({l:b.left,r:b.right,t:b.top,b:b.bottom}));};
    const overlap=(a,b)=>Math.min(a.r,b.r)-Math.max(a.l,b.l)>0.8&&Math.min(a.b,b.b)-Math.max(a.t,b.t)>0.8;
    const issues=[],pairs=[];
    for(const [a,b] of [['.bp-terminal-header p','.bp-terminal-header-actions .bp-terminal-tag'],['.bp-terminal-summary-meta p','.bp-terminal-summary-meta .bp-terminal-tag'],['.bp-terminal-plot-source','.bp-terminal-plot-heading .bp-terminal-mode']]){const x=document.querySelector(a),y=document.querySelector(b);if(x&&y)pairs.push([x,y]);}
    for(const row of document.querySelectorAll('.bp-terminal-quote-table tbody tr')){const state=row.querySelector('.bp-terminal-source-state'),src=row.querySelector('.bp-terminal-source-time');pairs.push([state,src]);for(const x of row.querySelectorAll('.bp-board-last,.bp-board-delta'))pairs.push([x,state],[x,src]);}
    for(const [a,b] of pairs){if(rects(a).some(x=>rects(b).some(y=>overlap(x,y))))issues.push([a.className||a.tagName,b.className||b.tagName,a.textContent,b.textContent]);}
    const outside=[];
    for(const n of document.querySelectorAll('.bp-terminal-quote-table td,.bp-terminal-quote-table th,.bp-terminal-source-state,.bp-terminal-source-time')){if(!n.getClientRects().length)continue;const parent=n.closest('td,th'),c=parent?.getBoundingClientRect();if(c&&rects(n).some(x=>x.l<c.left-.8||x.r>c.right+.8))outside.push([n.className,n.textContent]);}
    return {issues,outside,width:document.documentElement.scrollWidth};
   });
   await page.screenshot({path:path.join(out,width+'-'+lang+'-market.png')});
   if(layout.issues.length||layout.outside.length||layout.width>width)failures.push('market geometry');
   console.log('LAYOUT',width,lang,JSON.stringify(layout));
   await go('chat');await page.locator('.bp-voice-status').waitFor({state:'attached'});const stale=await page.locator('.bp-voice-status').textContent();if(stale)failures.push('voice stale notice');assert.equal(await page.evaluate(()=>window.__micOpened),false);
   console.log('VOICE',width,lang,JSON.stringify({stale}));
   let resolveStatus;const lateStatus=new Promise(resolve=>{resolveStatus=resolve;});
   const delayRoute=async route=>{await lateStatus;await route.fulfill({json:{available:false,stream_available:false}}).catch(()=>{});};
   await page.route(base+'/api/v1/ai-voice/status',delayRoute);
   await page.locator('.bp-voice-button').click();await page.locator('.bp-voice[data-state=starting]').waitFor();
   await go('market');resolveStatus();await go('chat');await page.waitForTimeout(100);
   assert.equal(await page.locator('.bp-voice-status').textContent(),'');assert.equal(await page.evaluate(()=>window.__micOpened),false);
   await page.unroute(base+'/api/v1/ai-voice/status',delayRoute);
   await go('market');await page.locator('[data-board-btc]').waitFor();await page.locator('[data-board-btc]').click();await page.locator('.bp-spot-ticker .bp-quote-state').waitFor();
   async function quoteLayout(name){
    const result=await page.evaluate(()=>{const q=document.querySelector('.bp-quote-professional'),state=q.querySelector('.bp-quote-state'),rect=n=>{const r=document.createRange();r.selectNodeContents(n);return [...r.getClientRects()].filter(x=>x.width&&x.height);},a=rect(state),issues=[];for(const n of q.querySelectorAll('p.sub,p.official-warn,.bp-quote-price')){for(const x of rect(n))if(a.some(y=>Math.min(x.right,y.right)-Math.max(x.left,y.left)>.8&&Math.min(x.bottom,y.bottom)-Math.max(x.top,y.top)>.8))issues.push(n.textContent);}const box=q.getBoundingClientRect();const outside=rect(state).filter(x=>x.left<box.left-.8||x.right>box.right+.8).length;return {issues,outside,width:document.documentElement.scrollWidth,state:state.textContent};});
    console.log('QUOTE_LAYOUT',width,lang,name,JSON.stringify(result));if(result.issues.length||result.outside||result.width>width)failures.push(name+' geometry');await page.screenshot({path:path.join(out,width+'-'+lang+'-'+name+'.png')});
   }
   await quoteLayout('btc-instrument');
   await page.locator('[data-official="stock"]').click();await page.locator('#official-symbol').fill('600519.SH');await page.locator('#official-stock-form button[type=submit]').click();await page.locator('.bp-quote-professional:not(.bp-spot-ticker) .bp-quote-state').waitFor();await quoteLayout('ashare-instrument');
   await go('chat');
   await page.locator('#brandbar [data-research-header="history"]').click();await page.locator('.bp-ai-history-item').first().click();
   const card=page.locator('[data-research-id="'+rows.at(-1).id+'"]');await card.waitFor();
   const warning=card.locator('.bp-research-incomplete');const visible=await warning.isVisible();if(!visible)failures.push('hidden incomplete deep report');
   const inline=card.locator('.bp-report-inline-body');assert.equal(await inline.evaluate(n=>n.open),false);
   const historyRange=page.locator('.bp-chat-history-range');const rangeVisible=await historyRange.isVisible();if(!rangeVisible)failures.push('history range lacks visible entry');
   else{const bounds=await historyRange.boundingBox();assert(bounds&&bounds.x>=0&&bounds.x+bounds.width<=width+1&&bounds.y>=0&&bounds.y+bounds.height<=920+1);assert.match(await historyRange.innerText(),lang==='zh-CN'?/最近 16 轮/:/most recent 16 turns/i);await historyRange.getByRole('button').click();await page.locator('.bp-ai-history[open]').waitFor();await page.locator('.bp-ai-history-head button').click();}
   await page.screenshot({path:path.join(out,width+'-'+lang+'-history.png')});
   await page.locator('#brandbar [data-research-header=\"new\"]').click();await page.locator('.bp-chat-empty').waitFor();assert.equal(await page.locator('.bp-chat-history-range').isVisible(),false);
   assert.deepEqual(errors,[]);assert.deepEqual(external,[]);assert.equal(modelPosts,0);
   const result={width,lang,failures,stale,visible,rangeVisible};console.log("CASE",JSON.stringify(result));results.push(result);await cx.close();
  }
 }finally{await browser.close();}
 console.log('POLISH_RESULTS',JSON.stringify(results));assert(results.every(x=>x.failures.length===0));
})().catch(e=>{console.error(e);process.exitCode=1;});
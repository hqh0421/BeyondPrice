"use strict";
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
const base='http://127.0.0.1:'+process.env.BP_COPY_QA_PORT,out=process.env.BP_COPY_QA_DIR;
const width=Number(process.env.BP_COPY_QA_WIDTH),lang=process.env.BP_COPY_QA_LANG;
assert(new URL(base).protocol==='http:'&&new URL(base).hostname==='127.0.0.1'&&new URL(base).port&&out&&[390,1440].includes(width));
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
 try{
  const cx=await browser.newContext({viewport:{width,height:920},serviceWorkers:'block'});
  await cx.addInitScript(lang=>{localStorage.setItem('beyondprice.display.v1',JSON.stringify({language:lang,zone:'Asia/Shanghai'}));localStorage.setItem('beyondprice.real-workbench.preferences.v1',JSON.stringify({tier:'desk'}));},lang);
  const page=await cx.newPage(),external=[],errors=[];page.setDefaultTimeout(12000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{const req=route.request(),url=new URL(req.url());if(url.origin!==base){external.push(url.origin);return route.abort();}if(url.pathname==='/api/v1/factors'&&req.method()==='GET')return route.fulfill({status:422,json:{error:{message:'RAW_DEBUG_FIELD confidential fixture'}}});return route.continue();});
  await page.goto(base+'/workbench/');
  await page.locator('.bp-chat-empty').waitFor();
  assert.equal(await page.locator('html').getAttribute('lang'),lang);
  assert.equal(await page.locator('.bp-chat-context-note').count(),0);
  assert(!/推理策略|Reasoning strategy|最近三轮|three recent turns/.test(await page.locator('.bp-chat-foot').innerText()));
  await page.screenshot({path:path.join(out,width+'-chat.png')});
  assert.equal(await page.locator('.bp-voice-status').innerText(),'');
  await page.route(base+'/api/v1/ai-voice/status',route=>route.fulfill({status:200,json:{available:false,stream_available:false}}));
  await page.evaluate(()=>{window.__copyMicOpened=false;if(navigator.mediaDevices)Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:()=>{window.__copyMicOpened=true;throw Error('microphone should stay closed');}});});
  await page.locator('.bp-voice-button').click();
  await page.getByText(lang==='zh-CN'?'语音输入暂未设置，麦克风未开启。':'Voice input is not set up. The microphone was not opened.',{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>window.__copyMicOpened),false);

  async function go(key,label){
   const n=page.locator('#rail [data-page="'+key+'"]');
   if(await page.locator('#brandbar [data-fold]').getAttribute('aria-expanded')==='false')await page.locator('#brandbar [data-fold]').click();
   await n.click();
   await page.locator('#body').getByText(label,{exact:false}).first().waitFor();
   assert(!/RAW_DEBUG_FIELD|Qianzhi Harness|推理策略|Reasoning strategy/.test(await page.locator('#body').innerText()));
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.screenshot({path:path.join(out,width+'-'+key+'.png')});console.log(width,lang,key,'PASS');
  }
  const zh=lang==='zh-CN';
  await go('market',zh?'行情':'Market');
  await go('watch',zh?'观察清单':'Watchlist');
  await go('journal',zh?'投研复盘':'Research reviews');
  await go('lab',zh?'暂无可用披露资料':'No filings available');
  await go('backtest',zh?'暂无回测记录':'No backtests yet');
  await go('strategy',zh?'内置因子模板':'Factor templates');
  await page.locator('#body').getByText(zh?'输入无效或缺少必要资料。':'Invalid input or required data is missing.',{exact:true}).waitFor();
  await go('portfolio',zh?'资产总览':'Portfolio Overview');
  await go('preferences',zh?'工作台布局':'Workspace layout');
  for(const [tab,needle] of [['sources',zh?'行情来源':'Data sources'],['models',zh?'模型':'Model'],['notifications',zh?'消息提醒':'Notifications'],['marketAlerts',zh?'自选行情提醒':'Watchlist alerts'],['backup',zh?'本机工作区备份':'Local workspace backup']]){
   await page.locator('[data-settings-tab="'+tab+'"]').click();
   await page.locator('#bp-settings-panel').getByText(needle,{exact:false}).first().waitFor();
   assert(!/RAW_DEBUG_FIELD|Qianzhi Harness|推理策略|Reasoning strategy/.test(await page.locator('#bp-settings-panel').innerText()));
   await page.screenshot({path:path.join(out,width+'-settings-'+tab+'.png')});console.log(width,lang,tab,'PASS');
  }
  await go('usage',zh?'词元用量':'Token usage');
  assert(!/未接入模型|not connected to a model/.test(await page.locator('#body').innerText()));
  await go('chat',zh?'今天想研究什么？':'What would you like to research?');
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  await cx.close();
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

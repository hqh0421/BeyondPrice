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
  let factorErrorSeen=false;
  await page.route('**/*',route=>{const req=route.request(),url=new URL(req.url());if(url.origin!==base){external.push(url.origin);return route.abort();}if(url.pathname==='/api/v1/factors'&&req.method()==='GET'&&!factorErrorSeen){factorErrorSeen=true;return route.fulfill({status:422,json:{error:{message:'RAW_DEBUG_FIELD confidential fixture'}}});}return route.continue();});
  await page.goto(base+'/workbench/');
  await page.locator('.bp-chat-empty').waitFor();
  assert.equal(await page.locator('html').getAttribute('lang'),lang);
  assert.equal(await page.locator('.bp-chat-context-note').count(),0);
  assert(!/推理策略|Reasoning strategy|最近三轮|three recent turns/.test(await page.locator('.bp-chat-foot').innerText()));
  await page.locator('.bp-chat-setup').waitFor();
  await page.screenshot({path:path.join(out,width+'-'+lang+'-initial.png')});
  const labels=page.getByRole('button',{name:/添加草稿标签|Add draft labels/});
  await labels.click();await page.locator('.bp-ai-tools-popup').waitFor();
  assert(!/MCP|Skill/.test(await page.locator('.bp-ai-tools-popup').innerText()));
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('.bp-voice-status').innerText(),'');
  await page.route(base+'/api/v1/ai-voice/status',route=>route.fulfill({status:200,json:{available:false,stream_available:false}}));
  await page.evaluate(()=>{window.__copyMicOpened=false;if(navigator.mediaDevices)Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:()=>{window.__copyMicOpened=true;throw Error('microphone should stay closed');}});});
  await page.locator('.bp-voice-button').click();
  await page.getByText(lang==='zh-CN'?'本机语音输入不可用，请检查语音配置。麦克风未开启。':'Voice input is unavailable. Check the local setup. The microphone was not opened.',{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>window.__copyMicOpened),false);

  async function go(key,label){
   const n=page.locator('#rail [data-page="'+key+'"]');
   if(await page.locator('#brandbar [data-fold]').getAttribute('aria-expanded')==='false')await page.locator('#brandbar [data-fold]').click();
   await n.click();
   await page.locator('#body').getByText(label,{exact:false}).first().waitFor();
   assert(!/RAW_DEBUG_FIELD|Qianzhi Harness|推理策略|Reasoning strategy/.test(await page.locator('#body').innerText()));
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.screenshot({path:path.join(out,width+'-'+lang+'-'+key+'.png')});console.log(width,lang,key,'PASS');
  }
  const zh=lang==='zh-CN';
  await go('market',zh?'行情':'Market');
  await go('chat',zh?'今天想研究什么？':'What would you like to research?');
  assert.equal(await page.locator('.bp-voice-status').innerText(),'');
  await page.route(base+'/api/v1/ai-voice/status',r=>r.fulfill({status:503,json:{message:'RAW_DEBUG_FIELD'}}),{times:1});
  await page.locator('.bp-voice-button').click();
  await page.getByText(/暂时无法检查语音输入|Could not check voice input/).waitFor();
  assert.equal(await page.evaluate(()=>window.__copyMicOpened),false);
  await go('watch',zh?'观察清单':'Watchlist');
  await go('journal',zh?'投研复盘':'Research reviews');
  await go('lab',zh?'暂无可用披露资料':'No filings available');
  await go('backtest',zh?'暂无回测记录':'No backtests yet');
  await go('strategy',zh?'内置因子模板':'Factor templates');
  await page.locator('#body').getByText(zh?'输入无效或缺少必要资料。':'Invalid input or required data is missing.',{exact:true}).waitFor();
  const single=page.locator('.bp-fp-card').nth(1);
  const fields=single.locator('input');
  for(const [i,value] of ['local_check','Local factor','Momentum','roc(close, 10)','Historical comparison'].entries())await fields.nth(i).fill(value);
  const add=single.getByRole('button',{name:/保存并验证|Save & Validate/});
  await add.click();
  await page.getByText(/因子已保存。验证需要授权|Factor saved. Validation requires authorized/).waitFor();
  await add.click();
  await page.getByText(/因子编码已存在|factor code is already in use/).waitFor();
  assert(!/FACTOR_|RAW_DEBUG_FIELD/.test(await page.locator('#body').innerText()));
  await page.screenshot({path:path.join(out,width+'-'+lang+'-factor-duplicate.png')});
  await go('portfolio',zh?'资产总览':'Portfolio Overview');
  await page.locator('[data-account-target="hithink"]').click();
  await page.locator('[data-conn-provider=okx]').click();
  await page.getByRole('button',{name:/添加账户|Add account/}).first().click();
  const editor=page.locator('[data-conn-editor]');
  await editor.waitFor();assert.match(await editor.innerText(),/不会执行交易、划转或提现|cannot trade, transfer or withdraw/);
  assert.equal(await editor.locator('input[type=password]').count(),3);
  await page.screenshot({path:path.join(out,width+'-'+lang+'-connections.png')});
  await go('preferences',zh?'工作台布局':'Workspace layout');
  for(const [tab,needle] of [['sources',zh?'行情来源':'Data sources'],['models',zh?'模型':'Model'],['notifications',zh?'消息提醒':'Notifications'],['marketAlerts',zh?'自选行情提醒':'Watchlist alerts'],['backup',zh?'本机工作区备份':'Local workspace backup']]){
   await page.locator('[data-settings-tab="'+tab+'"]').click();
   await page.locator('#bp-settings-panel').getByText(needle,{exact:false}).first().waitFor();
   assert(!/RAW_DEBUG_FIELD|Qianzhi Harness|推理策略|Reasoning strategy/.test(await page.locator('#bp-settings-panel').innerText()));
   if(tab==='sources'){
    await page.locator('[data-pref-origin=public_ashare][data-on]').waitFor();
    assert(await page.locator('.bp-pref-identity').evaluateAll(nodes=>nodes.every(n=>n.scrollWidth<=n.clientWidth+1)));
    await page.locator('[data-pref-open=public_ashare]').click();
    await page.locator('form[data-pref-form=public_ashare]').waitFor();
    if(!zh)assert(!/[一-龥]/.test(await page.locator('#bp-settings-panel').innerText()));
   }
   await page.screenshot({path:path.join(out,width+'-'+lang+'-settings-'+tab+'.png')});console.log(width,lang,tab,'PASS');
  }
  await go('usage',zh?'词元用量':'Token usage');
  assert(!/未接入模型|not connected to a model/.test(await page.locator('#body').innerText()));
  await go('chat',zh?'今天想研究什么？':'What would you like to research?');
  assert.equal(await page.locator('.bp-voice-status').innerText(),'');
  const history={id:'d'.repeat(32),symbol:'GENERAL',question:zh?'历史问题':'Previous question',answer:zh?'部分回答':'Partial answer',evidence:[],model:'Local 40K QA',incomplete:true,report_mode:'report',quality_meta:{studio_review:{status:'missing'}}};
  for(const suffix of ['history','conversation?tail_id='+history.id]){
   await page.route(base+'/api/v1/ai-research/'+suffix,r=>r.fulfill({json:{items:[history]}}));
  }
  await page.locator('[data-research-header=history]').click();
  await page.locator('.bp-ai-history-item').first().click();
  const report=page.locator('[data-research-id="'+history.id+'"]');
  await report.locator('.bp-research-incomplete').waitFor();
  assert.equal(await report.locator('.bp-report-inline-body').evaluate(n=>n.open),false);
  assert.match(await report.innerText(),/审核发现缺项|Review found gaps/);
  assert.match(await report.innerText(),/不构成投资建议|Not investment advice/);
  await page.screenshot({path:path.join(out,width+'-'+lang+'-history.png')});
  await page.route(base+'/api/v1/models/settings',r=>r.fulfill({status:503,json:{message:'RAW_DEBUG_FIELD'}}));
  await page.reload();
  await page.getByText(/暂时无法加载模型|Models are temporarily unavailable/).waitFor();
  assert(!/RAW_DEBUG_FIELD/.test(await page.locator('#body').innerText()));
  assert(await page.locator('[form="bp-chat-question-form"]').isDisabled());
  await page.screenshot({path:path.join(out,width+'-'+lang+'-model-failure.png')});
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  await cx.close();
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

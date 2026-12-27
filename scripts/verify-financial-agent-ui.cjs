'use strict';
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
const base='http://127.0.0.1:'+process.env.BP_STUDIO_QA_PORT,out=process.env.BP_STUDIO_QA_DIR;
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base)&&out);
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
 try{for(const [width,lang] of [[1440,'zh-CN'],[390,'en-US']]){
  for(const [value,mode] of [['quick','fast'],['brief','standard'],['report','deep'],['auto',width===1440?'fast':'deep']]){
   const cx=await browser.newContext({viewport:{width,height:920},serviceWorkers:'block'});
   await cx.addInitScript(lang=>localStorage.setItem('beyondprice.display.v1',JSON.stringify({language:lang,zone:'Asia/Shanghai'})),lang);
   const page=await cx.newPage(),external=[],errors=[];let sent=0,turnId=null;page.setDefaultTimeout(20000);
   page.on('dialog',d=>d.accept());page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/*',route=>{const req=route.request(),url=new URL(req.url());if(url.origin!==base){external.push(url.origin);return route.abort();}if(url.pathname==='/api/v1/ai-research/stream'){const data=req.postDataJSON();assert.equal(data.agent_mode,mode);assert.equal(data.profile_id,process.env.BP_STUDIO_QA_MODEL);assert(!Object.hasOwn(data,'context_limit'));assert(!Object.hasOwn(data,'reasoning_effort'));assert(/^[a-f0-9]{32}$/.test(data.model_revision));turnId=data.turn_id;sent++;}return route.continue();});
   await page.goto(base+'/workbench/');
   const capability=await page.request.get(base+'/api/v1/ai-research/capabilities');assert.equal(capability.status(),200, await capability.text());assert.equal((await capability.json()).deep,true);
   await page.locator('#bp-research-model-trigger').waitFor();
   assert.equal(await page.locator('#bp-research-context').count(),0);
   assert.equal(await page.locator('#bp-research-model').isVisible(),false);
   assert.equal(await page.locator('#bp-research-mode').isVisible(),false);
   const modelTrigger=page.locator('#bp-research-model-trigger'),modelList=page.locator('#bp-research-model-menu');
   await modelTrigger.click();await modelList.waitFor();
   assert.equal(await modelList.locator('[role=option]').count(),2);
   const rect=await modelList.boundingBox();assert(rect.x>=0 && rect.x+rect.width<=width+1);
   if(value==='quick')await page.screenshot({path:path.join(out,width+'-model-menu.png')});
   await modelList.locator('[data-value="'+process.env.BP_STUDIO_QA_ALT+'"]').click();
   assert.equal(await page.locator('.bp-chat-context-note').count(),0);
   await modelTrigger.focus();await page.keyboard.press('ArrowDown');await modelList.waitFor();
   await page.keyboard.press('Escape');assert.equal(await modelList.isVisible(),false);assert.equal(await modelTrigger.evaluate(e=>e===document.activeElement),true);
   await modelTrigger.click();await modelList.locator('[data-value="'+process.env.BP_STUDIO_QA_MODEL+'"]').click();
   assert.equal(await page.locator('.bp-chat-context-note').count(),0);
   const foot=page.locator('.bp-chat-foot');assert(!/40[,]?960|8[,]?192|Reasoning strategy|推理策略|向所选模型发送问题/.test(await foot.innerText()));
   const privacy=page.locator('.bp-chat-privacy-trigger'), privacyDialog=page.locator('.bp-chat-privacy-dialog');
   assert.equal(await privacyDialog.isVisible(),false);
   await privacy.click();await privacyDialog.waitFor();
   assert.match(await privacyDialog.innerText(),lang==='zh-CN'?/最近三轮.*摘要片段/s:/three recent turns/s);
   assert.match(await privacyDialog.innerText(),lang==='zh-CN'?/账户信息不会发送给模型/:/account information are not sent to the model/);
   await privacyDialog.getByRole('button',{name:lang==='zh-CN'?'关闭':'Close'}).click();assert.equal(await privacyDialog.isVisible(),false);
   assert.equal(await privacy.evaluate(e=>e===document.activeElement),true);

   await page.locator('#bp-research-mode-trigger').click();
   const modeList=page.locator('#bp-research-mode-menu');await modeList.waitFor();assert.equal(await modeList.locator('[role=option]').count(),4);
   const mr=await modeList.boundingBox();assert(mr.x>=0&&mr.x+mr.width<=width+1);
   if(value==='quick')await page.screenshot({path:path.join(out,width+'-mode-menu.png')});
   await modeList.locator('[data-value="'+value+'"]').click();

   const question=value==='auto'?(mode==='fast'?'AAPL revenue':'AAPL deep research annual financials quarterly 10-Q filings'):(mode==='fast'?'AAPL 10-Q quarterly revenue':'AAPL annual financials quarterly 10-Q filings');
   await page.locator('#bp-research-question').fill(question);
   await page.locator('[form="bp-chat-question-form"]').click();
   const answer=page.locator('.bp-research-turn').filter({hasText:question}).last().locator('.bp-research-report');
   await answer.getByText(/Synthetic mock report/).first().waitFor();
   assert(/^[a-f0-9]{32}$/.test(turnId));
   const response=await page.request.get(base+'/api/v1/ai-research/turn?turn_id='+turnId);assert.equal(response.status(),200);const result=await response.json();assert.equal(result.state,'completed');
   assert.equal(result.item.quality_meta.agent_mode,mode);assert.equal(result.item.generation_limits.context_window,40960);assert.equal(result.item.generation_limits.requested_output_tokens,mode==='fast'?1536:4096);
   if(mode==='deep'){const b=result.item.quality_meta.agent_budget;assert.equal(b.rounds,2);assert.equal(b.tools_attempted,3);assert.equal(b.model_plans,2);}
   const diagnostics=answer.locator('.bp-research-diagnostics');assert.equal(await diagnostics.count(),1);
   assert.equal(await diagnostics.evaluate(n=>n.open),false);
   assert(!/Qianzhi Harness|智枢 · 流式|Zhishu · Streaming|40[,]?960/.test(await answer.locator('.bp-chat-response-meta').innerText()));
   assert.match(await answer.locator('.bp-report-risk').innerText(),lang==='zh-CN'?/不构成投资建议/:/Not investment advice/);
   await diagnostics.locator('summary').click();assert.match(await diagnostics.innerText(),/40[,]?960/);
   await diagnostics.locator('summary').click();
   assert.equal(sent,1);await page.locator('.bp-research-turn').filter({hasText:question}).last().waitFor();
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
   await page.screenshot({path:path.join(out,width+'-'+value+'-'+mode+'.png')});await cx.close();console.log(width,lang,value,mode,'PASS');
  }
 }}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

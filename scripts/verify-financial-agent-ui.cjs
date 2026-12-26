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
   await page.route('**/*',route=>{const req=route.request(),url=new URL(req.url());if(url.origin!==base){external.push(url.origin);return route.abort();}if(url.pathname==='/api/v1/ai-research/stream'){const data=req.postDataJSON();assert.equal(data.agent_mode,mode);turnId=data.turn_id;sent++;}return route.continue();});
   await page.goto(base+'/workbench/');
   const capability=await page.request.get(base+'/api/v1/ai-research/capabilities');assert.equal(capability.status(),200, await capability.text());assert.equal((await capability.json()).deep,true);
   await page.locator('#bp-research-mode').selectOption(value);
   const question=value==='auto'?(mode==='fast'?'AAPL revenue':'AAPL deep research annual financials quarterly 10-Q filings'):(mode==='fast'?'AAPL 10-Q quarterly revenue':'AAPL annual financials quarterly 10-Q filings');
   await page.locator('#bp-research-question').fill(question);
   await page.locator('[form="bp-chat-question-form"]').click();
   const answer=page.locator('.bp-research-turn').filter({hasText:question}).last().locator('.bp-research-report');
   await answer.getByText(/Synthetic mock report/).first().waitFor();
   assert(/^[a-f0-9]{32}$/.test(turnId));
   const response=await page.request.get(base+'/api/v1/ai-research/turn?turn_id='+turnId);assert.equal(response.status(),200);const result=await response.json();assert.equal(result.state,'completed');
   assert.equal(result.item.quality_meta.agent_mode,mode);
   if(mode==='deep'){const b=result.item.quality_meta.agent_budget;assert.equal(b.rounds,2);assert.equal(b.tools_attempted,3);assert.equal(b.model_plans,2);}
   assert.equal(sent,1);await page.locator('.bp-research-turn').filter({hasText:question}).last().waitFor();
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
   await page.screenshot({path:path.join(out,width+'-'+value+'-'+mode+'.png')});await cx.close();console.log(width,lang,value,mode,'PASS');
  }
 }}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

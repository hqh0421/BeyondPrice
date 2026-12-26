'use strict';
// Actual product HTTP; all origins except the temporary fixture are blocked.
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs');
const base='http://127.0.0.1:'+process.env.BP_STUDIO_QA_PORT;
const id=process.env.BP_STUDIO_QA_DRAFT,profile=process.env.BP_STUDIO_QA_PROFILE,out=process.env.BP_STUDIO_QA_DIR;
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base)&&out&&/^[a-f0-9]{32}$/.test(id)&&/^[a-f0-9]{32}$/.test(profile));
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
 try{
  for(const [width,language] of [[1440,'zh-CN'],[390,'en-US']]){
   const context=await browser.newContext({viewport:{width,height:920},acceptDownloads:true,serviceWorkers:'block'});
   await context.addInitScript(language=>localStorage.setItem('beyondprice.display.v1',JSON.stringify({language,zone:'Asia/Shanghai'})),language);
   const page=await context.newPage(),errors=[],external=[];let sent=0;
   page.on('pageerror',error=>errors.push(error.message)); page.on('dialog',dialog=>dialog.accept());
   page.setDefaultTimeout(15000);
   await page.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==base){external.push(url.origin);return route.abort();}
    if(url.pathname==='/api/v1/ai-research/stream'){
      const body=req.postDataJSON();assert.equal(body.mode,'report');assert.equal(body.research_draft_id,id);assert.equal(body.research_consent,true);assert.equal(body.profile_id,profile);sent++;
    }
    return route.continue();
   });
   await page.goto(base+'/workbench/research-studio.html?draft='+id);
   assert.equal(new URL(page.url()).pathname,'/workbench/');
   assert.equal(new URL(page.url()).searchParams.get('research_draft'),id);
   // Deep research is a conversation mode; legacy links must not recreate a separate module.
   await page.locator('#rail [data-page="chat"]').waitFor({state:"attached"});
   await page.locator('#bp-research-mode').waitFor({state:"attached"});
   const nav=await page.locator('#rail [data-page]').evaluateAll(nodes=>nodes.map(n=>({id:n.dataset.page,label:n.getAttribute('aria-label')||n.innerText})));
   assert(nav.some(n=>n.id==='chat')&&nav.some(n=>n.id==='journal'));
   assert(!nav.some(n=>/report|studio|深度研报/i.test(n.id+' '+n.label)));
   assert.deepEqual(await page.locator('#bp-research-mode option').evaluateAll(nodes=>nodes.map(n=>n.value)),['auto','quick','brief','report']);
   const preview=page.locator('.bp-chat-report-preview');await preview.waitFor();
   assert.match(await page.locator('.bp-report-preview-content').innerText(),/600519\.SH/);
   await page.locator('.bp-report-preview-size summary').click();
   const slider=page.locator('.bp-report-preview-size input').first();const old=Number(await slider.inputValue());await slider.press('ArrowRight');assert(Number(await slider.inputValue())>old);
   await page.locator('.bp-report-preview-toolbar button').click();
   await page.locator('#bp-research-mode').selectOption('report');
   const question='Please analyze cash flow using the selected evidence ('+width+').';await page.locator('#bp-research-question').fill(question);
   await page.locator('[form="bp-chat-question-form"]').click();
   const turn=page.locator('.bp-research-turn').filter({hasText:question}).last();await turn.locator('.bp-report-conclusion').waitFor();
   assert.match(await turn.locator('.bp-report-conclusion').innerText(),/Synthetic mock report/);assert.equal(sent,1);
   const card=turn.locator('.bp-report-attachment');await card.locator('button[aria-expanded]').click();
   assert.match(await page.locator('.bp-report-preview-content').innerText(),/Synthetic mock report/);
   const bounds=await preview.boundingBox();assert(bounds.x>=0&&bounds.x+bounds.width<=width+1);
   await page.locator('.bp-report-preview-toolbar button').click();
   const wait=page.waitForEvent('download');await card.getByRole('button',{name:/Word/}).click();const word=await wait;
   assert.match(word.suggestedFilename(),/600519/);const file=path.join(out,width+'.docx');await word.saveAs(file);assert(fs.readFileSync(file).subarray(0,2).equals(Buffer.from('PK')));
   assert.deepEqual(errors,[]);assert.deepEqual(external,[]);assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.screenshot({path:path.join(out,width+'.png')});await context.close();
   console.log(width,language,'legacy redirect, saved evidence, actual mock stream, preview sizing, Word passed');
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

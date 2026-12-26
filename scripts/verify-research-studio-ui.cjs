'use strict';
// Actual product HTTP fixture, never a real market/model call. Run via verify-research-studio-ui.py.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),base='http://127.0.0.1:'+process.env.BP_STUDIO_QA_PORT;
const out=process.env.BP_STUDIO_QA_DIR;
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base)&&out&&/^[a-f0-9]{32}$/.test(process.env.BP_STUDIO_QA_PROFILE||''),'Use the isolated Python fixture launcher.');
const html=fs.readFileSync(path.join(root,'frontend/workbench/research-studio.html'),'utf8');
const js=fs.readFileSync(path.join(root,'frontend/workbench/research-studio.js'),'utf8');
const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
const refs=[...js.matchAll(/\$\(\s*['"]([^'"]+)['"]\s*\)/g)].map(m=>m[1]);
assert.equal(ids.length,new Set(ids).size);
assert.deepEqual([...new Set(refs)].filter(x=>!ids.includes(x)),[]);
assert(!/\.innerHTML\s*=|insertAdjacentHTML|document\.write\(/.test(js));
assert(!/\son[a-z]+=/i.test(html));
const sec={cik:12345,entityName:'Synthetic UI fixture',facts:{'us-gaap':{
 RevenueFromContractWithCustomerExcludingAssessedTax:{units:{USD:[{start:'2024-01-01',end:'2024-12-31',filed:'2025-03-01',accn:'0000012345-25-000001',fy:2024,fp:'FY',form:'10-K',val:1000}]}},
 NetIncomeLoss:{units:{USD:[{start:'2024-01-01',end:'2024-12-31',filed:'2025-03-01',accn:'0000012345-25-000001',fy:2024,fp:'FY',form:'10-K',val:100}]}}
}}};
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
 let totalWrites=0;
 try{
  for(const width of [1440,390]){
   const ctx=await browser.newContext({viewport:{width,height:900},timezoneId:'America/Los_Angeles',serviceWorkers:'block',acceptDownloads:true});
   const locale=width===390?'en-US':'zh-CN';
   await ctx.addInitScript(l=>{localStorage.setItem('beyondprice.display.v1',JSON.stringify({language:l,zone:'Asia/Shanghai'}));},locale);
   const page=await ctx.newPage(),errors=[],external=[],actions=[];
   page.setDefaultTimeout(12000);
   page.on('dialog',d=>d.accept());
   page.on('pageerror',e=>errors.push(e.stack||e.message));
   page.on('request',r=>{if(r.url()===base+'/api/v1/research-studio'&&r.method()==='POST'){const a=r.postDataJSON()?.action;actions.push(a);if(a==='write')totalWrites++;}});
   await page.route('**/*',route=>{if(new URL(route.request().url()).origin===base)return route.continue();external.push(route.request().url());return route.abort();});
   const loc=id=>page.locator('#'+id);
   async function idle(){await page.waitForFunction(()=>document.querySelector('.results').getAttribute('aria-busy')==='false');}
   async function action(kind,trigger){
    const wait=page.waitForResponse(r=>r.url()===base+'/api/v1/research-studio'&&r.request().method()==='POST'&&r.request().postDataJSON()?.action===kind);
    const [res]=await Promise.all([wait,trigger()]);
    const data=await res.json();assert.equal(res.status(),200,JSON.stringify(data).slice(0,400));await idle();return data;
   }
   async function layout(name){const size=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth}));assert(size.scroll<=size.width+1,JSON.stringify(size));await page.screenshot({path:path.join(out,width+'-'+name+'.png')});}
   async function history(id){await loc('history-picker').locator('option[value="'+id+'"]').waitFor({state:'attached'});await loc('history-picker').selectOption(id);return action('get',()=>loc('history-open').click());}
   try{
    const nav=await page.goto(base+'/workbench/research-studio.html');assert.equal(nav.status(),200,await page.locator('body').innerText());await loc('history-note').waitFor({state:'attached'});await page.waitForFunction(()=>{const t=document.getElementById('history-note')?.textContent||'';return !/正在读取|Reading local|等待读取|Waiting for local/.test(t);});
    assert.equal(await page.locator('html').getAttribute('lang'),locale);assert(actions.every(x=>x==='history'),'Unexpected initial network action: '+actions.join(','));
    await loc('industry').selectOption('consumer');const demo=await action('example',()=>loc('load-demo').click());assert.equal(demo.draft.synthetic,true);assert.equal(demo.result.symbol,'DEMO');
    await loc('report-view').waitFor({state:'visible'});assert(/DEMO/.test(await loc('report-title').textContent()));const utc8=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(new Date(demo.created_at))+' UTC+8';assert((await loc('report-meta').textContent()).includes(utc8),'creation timestamp should not follow browser timezone');assert(await loc('write-ai').isDisabled());
    await loc('tab-value').click();assert(await loc('panel-value').isVisible());assert(await loc('valuation-content').locator('table').count()>=4);await layout('valuation');
    await loc('tab-evidence').click();assert(await loc('company-evidence').locator('li').count()>0);assert.equal(await loc('company-evidence').locator('a[href^="https:"]').count(),0);
    if(width===390){await layout('evidence');assert.equal(totalWrites,1);continue;}
    // Editing real form inputs invalidates stale exports and creates a new immutable scenario.
    const input=loc('assumption-inputs').locator('input[type=number]').first();await input.waitFor({state:'visible'});
    const current=Number(await input.inputValue()), ceiling=Number(await input.getAttribute('max')),floor=Number(await input.getAttribute('min'));
    const candidate=Number.isFinite(current)?Math.min(ceiling,Math.max(floor,current+(current<ceiling?0.001:-0.001))):0.01;
    await input.fill(String(candidate));assert(await loc('stale-result').isVisible());assert(await loc('export-report').isDisabled());
    const recalc=await action('evaluate',()=>loc('evaluate').click());assert.notEqual(recalc.draft_id,demo.draft_id);assert.equal(recalc.draft.synthetic,true);assert(await loc('write-ai').isDisabled());
    // Actual endpoint reads a patched synthetic public source, only after explicit click.
    await loc('symbol').fill('600519.SH');await loc('industry').selectOption('consumer');
    const company=await action('company',()=>loc('company-submit').click());assert.equal(company.source_kind,'public_cn');assert.equal(company.result.history[0].revenue,'100000000');
    assert(await loc('company-evidence').locator('li').count()>0);
    const sourceAnchor=loc('report-body').locator('a[href^="#evidence-"]').first();
    if(await sourceAnchor.count()){await sourceAnchor.click();assert(await loc('panel-evidence').isVisible());}
    else await loc('tab-evidence').click();
    await action('macro',()=>loc('load-macro').click());assert(await loc('macro-evidence').isVisible());
    // Local SEC file selection must not implicitly send anything.
    await loc('symbol').fill('EXAMPLE');await loc('industry').selectOption('software');
    await page.locator('.setup-detail summary').click();
    let n=actions.filter(a=>a==='sec_import').length;
    await loc('sec-json').setInputFiles({name:'synthetic-companyfacts.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(sec))});
    assert.equal(actions.filter(a=>a==='sec_import').length,n);
    const imported=await action('sec_import',()=>loc('load-sec').click());assert.equal(imported.source_kind,'sec_import');assert.equal(imported.result.history[0].revenue,'1000');
    // Manual inputs, missing valuation, local audit and unsafe text treated literally.
    await loc('symbol').fill('EXAMPLE');await loc('start-manual').click();
    for(const id of ['history-details','profile-details']){if(!await loc(id).evaluate(el=>el.open))await loc(id).locator('summary').click();}
    const historyField=label=>loc('history-inputs').locator('label').filter({hasText:label}).locator('input').first();
    await historyField('营业收入').fill('100000000');await historyField('营业利润').fill('15000000');await historyField('净利润').fill('10000000');await historyField('经营现金流').fill('11000000');await historyField('资本开支').fill('5000000');await historyField('人工补录依据').fill('UI-LOCAL-SYNTHETIC-NOTE');
    const manual=await action('evaluate',()=>loc('evaluate').click());assert.equal(manual.source_kind,'manual');assert.equal(manual.result.valuation.absolute.base.status,'blocked');
    await loc('tab-review').click();await loc('panel-review').locator('details.no-print summary').click();
    await loc('review-text').fill('<img src=https://invalid.example/onerror> Wrong [E999]');
    const review=await action('review',()=>loc('run-review').click());assert.equal(review.review.status,'blocked');assert.equal(await loc('reviewed-text').locator('img').count(),0);
    // Explicit AI confirmation, exactly one dispatch to the mock endpoint.
    await loc('tab-brief').click();n=totalWrites;await loc('write-ai').click();await page.waitForFunction(()=>!document.getElementById('confirm-write').disabled);assert.equal(totalWrites,n);
    await loc('write-profile').selectOption(process.env.BP_STUDIO_QA_PROFILE);
    const ai=await action('write',()=>loc('confirm-write').click());assert.equal(ai.draft_id,manual.draft_id);assert.equal(totalWrites,n+1);assert(await loc('ai-write-details').isVisible());assert(/Synthetic mock report/.test(await loc('ai-draft').textContent()));await layout('report');
    const dl=page.waitForEvent('download');await loc('export-report').click();const download=await dl;assert(download.suggestedFilename().includes('EXAMPLE'));
    await history(demo.draft_id);assert(await loc('write-ai').isDisabled());assert(/DEMO/.test(await loc('report-title').textContent()));
    // Reopen the immutable draft after browser refresh; persisted AI output is retrieved without another call.
    await page.reload();await history(manual.draft_id);assert(await loc('ai-write-details').isVisible());assert(/Synthetic mock report/.test(await loc('ai-draft').textContent()));assert.equal(totalWrites,1);
   }catch(error){console.error('Scenario failure',width,actions,error);throw error;}finally{console.log('Runtime diagnostics',width,actions,errors);assert.deepEqual(errors,[],'Browser runtime errors');assert.deepEqual(external,[],'External browser requests');console.log(width,locale,'PASS; actions',actions.join(','));await ctx.close();}
  }
  assert.equal(totalWrites,1);
  console.log('Static',ids.length,'HTML IDs /',new Set(refs).size,'JS refs; Edge desktop+narrow local-only acceptance PASS');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1});

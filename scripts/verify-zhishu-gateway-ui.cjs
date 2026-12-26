'use strict';
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
const base='http://127.0.0.1:'+process.env.BP_GATEWAY_QA_PORT,out=process.env.BP_GATEWAY_QA_DIR;assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base)&&out);
(async()=>{const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
try{for(const [width,language] of [[1440,'zh-CN'],[390,'en-US']]){
 const cx=await browser.newContext({viewport:{width,height:920},serviceWorkers:'block'});await cx.addInitScript(l=>localStorage.setItem('beyondprice.display.v1',JSON.stringify({language:l,zone:'Asia/Shanghai'})),language);
 const page=await cx.newPage(),errors=[],external=[];page.setDefaultTimeout(20000);page.on('pageerror',e=>errors.push(e.message));await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external.push(r.request().url());return r.abort();}return r.continue();});
 await page.goto(base+'/workbench/#model-settings');await page.locator('[data-model-zhishu]').click();
 assert.equal(await page.locator('input[name="endpoint"]').inputValue(),'http://127.0.0.1:18887/v1');
 await page.locator('input[name="model"]').fill('deepseek-v4.1-flash-1214');await page.locator('select[name="credential"]').selectOption('session');await page.locator('input[name="api_key"]').fill('zsk_'+'a'.repeat(64));
 await page.locator('[data-model-form] button[type="submit"]').click();
 await page.locator('[data-model-list]').getByText(/393216 tokens/).last().waitFor();
 assert.equal(await page.locator('input[name="api_key"]').inputValue(),'');
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.screenshot({path:path.join(out,width+'.png')});await cx.close();console.log(width,language,'gateway preset, credential masked, catalog output/stream PASS');
}}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});

// Mock-only browser regression. Run from the repository: node scripts/verify-turn-rail.cjs
const fs=require('node:fs');
const {createServer}=require('node:http');
const {spawn}=require('node:child_process');
const {join}=require('node:path');
const {tmpdir}=require('node:os');
const chrome=process.env.CHROME_PATH??'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const rows=Array.from({length:5},(_,i)=>({
 id:(i+1).toString(16).padStart(32,'0'),symbol:'GENERAL',model:'mock',evidence:[],
 question:'问题 '+(i+1),answer:('回答 '+(i+1)+'。这是一条供验证滚动定位的示例。\n').repeat(120),
}));
const files=['styles.css','inline-market.css','turn-rail.css','ai-history.css','turn-rail.js','ai-history.js','ai-research.js'];
const server=createServer((req,res)=>{
 const url=new URL(req.url,'http://127.0.0.1'),path=url.pathname;
 if(req.method!=='GET'){res.writeHead(405).end();return;}
 if(path==='/'){
  res.setHeader('content-type','text/html; charset=utf-8');
  return res.end('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'+
    files.filter(f=>f.endsWith('.css')).map(f=>'<link rel="stylesheet" href="/'+f+'">').join('')+
    '<style>body{margin:0}#body{height:calc(100vh - 40px);overflow:auto;padding:8px;box-sizing:border-box}@media(min-width:841px){body{padding-left:216px}}body:has(meta[name=compact-fixture]){max-width:390px;margin-inline:auto}</style>'+
    '<body>'+(url.searchParams.has('compact')?'<meta name="compact-fixture">':'')+'<button id="hist">历史对话</button><main id="body"><div class="bp-chat-workspace"></div></main>'+
    files.filter(f=>f.endsWith('.js')).map(f=>'<script src="/'+f+'"></script>').join('')+'<script src="/run.js"></script></body></html>');
 }
 if(files.includes(path.slice(1))){
  res.setHeader('content-type',path.endsWith('.js')?'text/javascript; charset=utf-8':'text/css; charset=utf-8');
  return res.end(fs.readFileSync(join(__dirname,'../frontend/workbench',path.slice(1))));
 }
 if(path==='/run.js'){
  res.setHeader('content-type','text/javascript; charset=utf-8');
  return res.end(`window.addEventListener('error',e=>{document.documentElement.dataset.result='FAIL: '+e.message+' at '+e.lineno;});window.BPDisplay={tr:(a,b)=>a,time:x=>x};
const host=document.querySelector('.bp-chat-workspace'),app=MakeAIResearch(),h=document.querySelector('#hist');
app.mount(host);
const q=s=>document.querySelector(s);
const invariant=(value,label)=>{if(!value)throw Error(label);};
const wait=async (check,label)=>{for(let i=0;i<150;i++){if(check())return;await new Promise(r=>setTimeout(r,30));}throw Error('timeout: '+label);};
(async()=>{
 invariant(q('.bp-turn-rail').hidden,'blank rail should be hidden');
 app.action('history',h);
 await wait(()=>q('.bp-ai-history-rows button'),'history list');q('.bp-ai-history-rows button').click();
 const turns=Number(new URL(location.href).searchParams.get('turns')||2);
 const single=turns===1;
 await wait(()=>q('.bp-chat-transcript').querySelectorAll('article').length===turns,'conversation turns');
 await wait(()=>q('#bp-research-model')?.options.length>0,'model choice ready');
 invariant(!q('#bp-research-context'),'context picker removed');
 const area0=q('.bp-chat-transcript'),composer0=q('.bp-chat-composer');
 const bounds=el=>{const v=el.getBoundingClientRect();return [v.left,v.top,v.width,v.height].map(x=>Math.round(x*100)/100);};
 document.documentElement.dataset.geometry=JSON.stringify([bounds(area0),bounds(composer0)]);
 const noFrame=()=>{
  for(const region of ['.bp-chat-reading','.bp-chat-transcript','.bp-ai-research']){
   const c=getComputedStyle(q(region));
   invariant([c.borderTopWidth,c.borderRightWidth,c.borderBottomWidth,c.borderLeftWidth,c.borderTopLeftRadius].every(v=>v==='0px')&&c.boxShadow==='none','no outer reading frame: '+region);
  }
  const c=getComputedStyle(area0);invariant(c.outlineStyle==='none'||c.outlineWidth==='0px','focused transcript has no outline frame');
  const entry=getComputedStyle(q('.bp-chat-entry'));invariant(entry.borderTopWidth==='1px'&&entry.borderTopLeftRadius!=='0px','input box retains boundary');
 };
 area0.focus({preventScroll:true});
 invariant(document.activeElement===area0,'transcript remains focusable');
 noFrame();
 if(single){
  invariant(q('.bp-turn-rail').hidden,'one turn has no redundant navigation');
  document.documentElement.dataset.result='PASS';
  return;
 }
 await wait(()=>q('.bp-turn-rail-tick')&&q('.bp-turn-rail-tick[aria-current]'),'initial rail');
 const nav=q('.bp-turn-rail'),ticks=[...nav.querySelectorAll('button')],select=nav.querySelector('select'),area=q('.bp-chat-transcript');
 invariant(ticks.length===turns&&select.options.length===turns,'exact loaded turns');
 const mobile=new URL(location.href).searchParams.has('mobile');
 invariant(mobile===(getComputedStyle(select).display!=='none'),'mobile mode');
 const composer=q('.bp-chat-composer'),section=q('.bp-ai-research');
 if(!mobile){
  invariant(area.scrollHeight>area.clientHeight,'desktop transcript has a real scrollbar');
  const thumb=getComputedStyle(area,'::-webkit-scrollbar-thumb');
  invariant(thumb.backgroundColor==='rgb(215, 219, 216)','scrollbar thumb rests in pale gray');
  const rules=[...document.styleSheets].flatMap(sheet=>[...sheet.cssRules]).flatMap(rule=>rule.cssRules?[...rule.cssRules]:[rule]);
  invariant(rules.some(rule=>rule.selectorText==='.bp-chat-transcript::-webkit-scrollbar-thumb:hover'&&rule.style.backgroundColor.includes('--bp-chat-thumb-hover')),'thumb hover has a distinct darker token');
  invariant(rules.some(rule=>rule.selectorText==='.bp-chat-transcript::-webkit-scrollbar-thumb:active'&&rule.style.backgroundColor.includes('--bp-chat-thumb-active')),'thumb drag has a distinct active token');
 }
 if(mobile){
  invariant(nav.getBoundingClientRect().bottom<=area.getBoundingClientRect().top+1,'chooser stays above the transcript');
 }else{
  const r=nav.getBoundingClientRect(),a=area.getBoundingClientRect(),w=section.getBoundingClientRect();
  invariant(Math.abs(r.left-w.left)<2,'rail is aligned with the workspace left edge');
  invariant(r.right+12<a.left,'rail leaves space before the transcript');
  invariant(Math.abs((r.top+r.bottom-w.top-w.bottom)/2)<2,'rail is centered on the workspace height');
  invariant(Math.abs(a.left-composer.getBoundingClientRect().left)<2,'transcript and composer stay aligned');
 }
 if(mobile){select.value='0';select.dispatchEvent(new Event('change'));}else{
  ticks[1].focus();
  invariant(q('.bp-turn-rail-preview strong').textContent==='问题 2','question preview');
  invariant(q('.bp-turn-rail-preview span').textContent.startsWith('回答 2'),'reply preview');
  ticks[1].dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp',bubbles:true}));
  invariant(document.activeElement===ticks[0],'keyboard up');
  document.activeElement.click();
 }
 invariant(document.activeElement.dataset.researchId==='00000000000000000000000000000001','jump focuses first turn');
 invariant(ticks[0].getAttribute('aria-current')==='location','jump highlights first');
 invariant(area.scrollTop<100,'jump scrolled top');
 if(mobile){select.value='1';select.dispatchEvent(new Event('change'));}else{ticks[1].click();}
 invariant(document.activeElement.dataset.researchId==='00000000000000000000000000000002','jump focuses second turn');
 invariant(select.value==='1'&&ticks[1].hasAttribute('aria-current'),'second turn state synchronized');
 if(turns===5){
  const third=area.querySelectorAll('article')[2];
  area.scrollTop+=third.getBoundingClientRect().top-area.getBoundingClientRect().top;
  area.dispatchEvent(new Event('scroll'));
  await wait(()=>ticks[2].hasAttribute('aria-current'),'manual scroll sync');
  invariant(select.value==='2','manual scroll state synchronized');
 }
 if(mobile){select.value='0';select.dispatchEvent(new Event('change'));}else{ticks[0].click();}
 const latest=q('.bp-chat-latest');
 await wait(()=>!latest.hidden,'back to latest visible');
 latest.click();
 await wait(()=>area.scrollHeight-area.clientHeight-area.scrollTop<=44,'back to latest scroll');
 invariant(document.activeElement===area,'back to latest focus remains in transcript');
 noFrame();
 await wait(()=>ticks.at(-1).hasAttribute('aria-current'),'back to latest rail sync');
 invariant(document.documentElement.scrollWidth<=innerWidth,'no page width overflow');
 if(!new URL(location.href).searchParams.has('shot')){app.action('new');invariant(q('.bp-turn-rail').hidden,'new conversation resets rail');}
 document.documentElement.dataset.result='PASS';
})().catch(e=>{document.documentElement.dataset.result='FAIL: '+e.message;});`);
 }
 const referer=new URL(req.headers.referer??'http://127.0.0.1');
 const turns=Number(referer.searchParams.get('turns'));
 const selected=rows.slice(0,[1,2,5].includes(turns)?turns:2);
 const profile={id:'synthetic-profile',model:'mock',label:'Synthetic profile',credential:'none',context_window:65536,max_output_tokens:4096,model_revision:'a'.repeat(32)};
 const mocks={'/api/v1/ai-research/history':{items:[selected.at(-1)]},'/api/v1/ai-research/conversation':{items:selected},'/api/v1/models/settings':{profiles:[profile],default_id:profile.id}};
 if(mocks[path]){res.setHeader('content-type','application/json');return res.end(JSON.stringify(mocks[path]));}
 res.writeHead(404).end();
});
function run(port,size,mobile,turns){
 return new Promise((ok,fail)=>{
  const profile=fs.mkdtempSync(join(tmpdir(),'bp-turnrail-'));
  const shot=process.env.BP_TEST_SCREENSHOT_DIR;
  const child=spawn(chrome,['--headless','--no-first-run','--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--user-data-dir='+profile,
   '--window-size='+size,...(shot?['--screenshot='+join(shot,size.replace(',','x')+'-'+turns+'-turns.png')]:[]),'--virtual-time-budget=8500','--dump-dom','http://127.0.0.1:'+port+'/'+'?'+new URLSearchParams({...(mobile?{mobile:1}:{}),...(size.startsWith('390,')?{compact:1}:{}),turns,...(shot?{shot:1}:{})})],{windowsHide:true});
  let out='';child.stdout.on('data',b=>out+=b);child.stderr.resume();child.on('error',fail);
  child.on('exit',()=>{
   const result=out.match(/<html[^>]+data-result="([^"]+)"/)?.[1];
   if(result==='PASS'){const geometry=out.match(/data-geometry="([^"]+)"/)?.[1]?.replaceAll('&quot;','"');if(!geometry)return fail(Error(size+' missing geometry'));ok(geometry);}else fail(Error(size+' '+(result??out.slice(-1000))));
  });
 });
}
server.listen(0,'127.0.0.1',async()=>{
 try{
  const {port}=server.address();
  for(const [size,mobile] of [['1440,900',false],['1024,760',true],['390,760',true]]){
   const single=await run(port,size,mobile,1),multi=await run(port,size,mobile,2);
   if(single!==multi)throw Error(size+' layout moved from '+single+' to '+multi);
   console.log(size,'PASS one and two turns, same transcript and composer geometry',multi);
  }
  await run(port,'1440,900',false,5);
  console.log('PASS five turns and manual scroll synchronization; focus frame and input boundary assertions');
 }
 catch(e){console.error(e);process.exitCode=1;}finally{server.close();}
});

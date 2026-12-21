// Mock-only browser regression. Run from the repository: node scripts/verify-turn-rail.cjs
const fs=require('node:fs');
const {createServer}=require('node:http');
const {spawn}=require('node:child_process');
const {join}=require('node:path');
const {tmpdir}=require('node:os');
const chrome=process.env.CHROME_PATH??'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const rows=Array.from({length:5},(_,i)=>({
 id:(i+1).toString(16).padStart(32,'0'),symbol:'GENERAL',model:'mock',evidence:[],
 question:'问题 '+(i+1),answer:('回答 '+(i+1)+'。这是一条供验证滚动定位的示例。\n').repeat(35),
}));
const files=['styles.css','inline-market.css','turn-rail.css','ai-history.css','turn-rail.js','ai-history.js','ai-research.js'];
const server=createServer((req,res)=>{
 const path=new URL(req.url,'http://127.0.0.1').pathname;
 if(path==='/'){
  res.setHeader('content-type','text/html; charset=utf-8');
  return res.end('<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'+
    files.filter(f=>f.endsWith('.css')).map(f=>'<link rel="stylesheet" href="/'+f+'">').join('')+
    '<style>body{margin:0}#body{height:calc(100vh - 40px);overflow:auto;padding:8px;box-sizing:border-box}@media(min-width:841px){body{padding-left:216px}}</style>'+
    '<body><button id="hist">历史对话</button><main id="body"><div class="bp-chat-workspace"></div></main>'+
    files.filter(f=>f.endsWith('.js')).map(f=>'<script src="/'+f+'"></script>').join('')+'<script src="/run.js"></script></body></html>');
 }
 if(files.includes(path.slice(1))){
  res.setHeader('content-type',path.endsWith('.js')?'text/javascript; charset=utf-8':'text/css; charset=utf-8');
  return res.end(fs.readFileSync(join(__dirname,'../frontend/workbench',path.slice(1))));
 }
 if(path==='/run.js'){
  res.setHeader('content-type','text/javascript; charset=utf-8');
  return res.end(`window.BPDisplay={tr:(a,b)=>a,time:x=>x};
const host=document.querySelector('.bp-chat-workspace'),app=MakeAIResearch(),h=document.querySelector('#hist');
app.mount(host);
const q=s=>document.querySelector(s);
const invariant=(value,label)=>{if(!value)throw Error(label);};
const wait=async (check,label)=>{for(let i=0;i<150;i++){if(check())return;await new Promise(r=>setTimeout(r,30));}throw Error('timeout: '+label);};
(async()=>{
 invariant(q('.bp-turn-rail').hidden,'blank rail should be hidden');
 app.action('history',h);
 await wait(()=>q('.bp-ai-history-rows button'),'history list');q('.bp-ai-history-rows button').click();
 await wait(()=>q('.bp-turn-rail-tick')&&q('.bp-turn-rail-tick[aria-current]'),'initial rail');
 const nav=q('.bp-turn-rail'),ticks=[...nav.querySelectorAll('button')],select=nav.querySelector('select'),area=q('.bp-chat-transcript');
 invariant(ticks.length===5&&select.options.length===5,'exact loaded turns');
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
 const third=area.querySelectorAll('article')[2];
 area.scrollTop+=third.getBoundingClientRect().top-area.getBoundingClientRect().top+20;
 area.dispatchEvent(new Event('scroll'));
 await wait(()=>ticks[2].hasAttribute('aria-current'),'scroll highlight');
 invariant(select.value==='2','scroll state synchronized');
 invariant(document.documentElement.scrollWidth<=innerWidth,'no page width overflow');
 app.action('new');
 invariant(q('.bp-turn-rail').hidden,'new conversation resets rail');
 document.documentElement.dataset.result='PASS';
})().catch(e=>{document.documentElement.dataset.result='FAIL: '+e.message;});`);
 }
 const mocks={'/api/v1/ai-research/history':{items:[rows.at(-1)]},'/api/v1/ai-research/conversation':{items:rows},'/api/v1/models/settings':{profiles:[]}};
 if(mocks[path]){res.setHeader('content-type','application/json');return res.end(JSON.stringify(mocks[path]));}
 res.writeHead(404).end();
});
function run(port,size,mobile){
 return new Promise((ok,fail)=>{
  const profile=fs.mkdtempSync(join(tmpdir(),'bp-turnrail-'));
  const child=spawn(chrome,['--headless','--no-first-run','--disable-background-networking','--user-data-dir='+profile,
   '--window-size='+size,'--virtual-time-budget=8500','--dump-dom','http://127.0.0.1:'+port+'/'+(mobile?'?mobile':'')],{windowsHide:true});
  let out='';child.stdout.on('data',b=>out+=b);child.stderr.resume();child.on('error',fail);
  child.on('exit',()=>{
   const result=out.match(/<html[^>]+data-result="([^"]+)"/)?.[1];
   if(result==='PASS'){console.log(size,result);ok();}else fail(Error(size+' '+(result??out.slice(-1000))));
  });
 });
}
server.listen(0,'127.0.0.1',async()=>{
 try{const {port}=server.address();await run(port,'1440,900',false);await run(port,'1024,760',true);await run(port,'390,760',true);}
 catch(e){console.error(e);process.exitCode=1;}finally{server.close();}
});
